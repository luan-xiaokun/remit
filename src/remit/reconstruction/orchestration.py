"""Named local package runs composing the existing reconstruction and review interfaces."""

from __future__ import annotations

import fcntl
import hashlib
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

from remit.reconstruction.curation import curation_view
from remit.reconstruction.file_basis import read_curation_file_basis, read_sources_at
from remit.reconstruction.files import load_document, publish_document
from remit.reconstruction.progress import covered_pair_refs, review_progress
from remit.reconstruction.records import CurationError, closed
from remit.reconstruction.run_attempts import latest_attempt, next_attempt
from remit.reconstruction.sources import relative_path
from remit.reconstruction.verification import verification_session
from remit.storage.immutable_json_store import load_immutable_bytes
from remit.storage.serialization import canonical_sha256

STAGES = (
    "static_discovery",
    "interaction_discovery",
    "interaction_reconstruction",
    "authorization_reconstruction",
)


@contextmanager
def _lock(directory):
    fd = os.open(directory / ".run.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError as error:
        raise CurationError("run.busy") from error
    finally:
        os.close(fd)


def _stage_directory(directory, stage):
    return latest_attempt(directory / "stages" / stage)


def _intent(directory, stage, sources):
    dependencies = {}
    if stage == "interaction_reconstruction":
        for prerequisite in ("static_discovery", "interaction_discovery"):
            path = _stage_directory(directory, prerequisite) / "receipt.json"
            dependencies[prerequisite] = {
                "path": path.relative_to(directory).as_posix(),
                "sha256": hashlib.sha256(
                    load_immutable_bytes(
                        directory, path.relative_to(directory), maximum=16_000_000
                    )
                ).hexdigest(),
            }
    return {
        "stage": stage,
        "source_set_id": sources.source_set_id,
        "run_manifest_ref": canonical_sha256(load_document(directory / "run.json")),
        "dependencies": dependencies,
    }


def _products(attempt, *, persist=False):
    result = []
    for path in sorted(attempt.rglob("*")):
        parts = path.relative_to(attempt)
        if (
            "database" in parts.parts
            or path.suffix == ".bqrs"
            or path.name == ".budget.lock"
        ):
            continue
        if path.is_file() and parts.as_posix() != "receipt.json":
            raw = load_immutable_bytes(attempt, parts, maximum=32_000_000)
            if persist:
                path.chmod(0o600)
                with path.open("rb") as stream:
                    os.fsync(stream.fileno())
            result.append(
                {
                    "path": parts.as_posix(),
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
    return result


def _stage_status(directory, stage, sources):
    attempt = _stage_directory(directory, stage)
    if not attempt.exists():
        return {"status": "not_started"}
    intent = load_document(attempt / "intent.json")
    if intent != _intent(directory, stage, sources):
        raise CurationError("run.stage_input_binding")
    if not (attempt / "receipt.json").exists():
        return {
            "status": "interrupted",
            "error": "unfinished_attempt_requires_recovery",
        }
    receipt = load_document(attempt / "receipt.json")
    closed(
        receipt,
        {
            "status",
            "stage",
            "source_set_id",
            "error",
            "details",
            "products",
            "elapsed_milliseconds",
        },
    )
    if (
        receipt["stage"] != stage
        or receipt["source_set_id"] != sources.source_set_id
        or receipt["status"] not in {"succeeded", "failed"}
    ):
        raise CurationError("run.stage_receipt")
    for member in receipt["products"]:
        closed(member, {"path", "bytes", "sha256"})
        raw = load_immutable_bytes(
            attempt, relative_path(member["path"]), maximum=32_000_000
        )
        if (
            len(raw) != member["bytes"]
            or hashlib.sha256(raw).hexdigest() != member["sha256"]
        ):
            raise CurationError("run.stage_product_binding")
    if receipt["products"] != _products(attempt):
        raise CurationError("run.stage_product_totality")
    return receipt


def _execute(directory, stage, sources, operation, *, retry=False):
    if (
        _stage_status(directory, stage, sources)["status"] != "not_started"
        and not retry
    ):
        return
    attempt = next_attempt(directory / "stages" / stage)
    publish_document(attempt / "intent.json", _intent(directory, stage, sources))
    started, error, details = time.monotonic(), None, {}
    mask = os.umask(0o077)
    try:
        details = operation(attempt)
    except Exception as caught:
        # External exceptions may contain provider/source material. Only retain
        # stable code-shaped messages from the existing MVP/domain errors.
        message = str(caught)
        error = (
            message
            if type(caught).__name__ in {"MVPError", "CurationError"}
            and re.fullmatch(r"[a-z0-9_.: -]{1,180}", message)
            else type(caught).__name__
        )
    finally:
        os.umask(mask)
    publish_document(
        attempt / "receipt.json",
        {
            "stage": stage,
            "source_set_id": sources.source_set_id,
            "status": "failed" if error else "succeeded",
            "error": error,
            "details": details,
            "products": _products(attempt, persist=True),
            "elapsed_milliseconds": round((time.monotonic() - started) * 1000),
        },
    )


def _directory(runs_root, name):
    if type(name) is not str or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name) is None:
        raise CurationError("run.name")
    # External tools change cwd; all private filesystem locators must be absolute.
    root = Path(runs_root).absolute()
    if root.is_symlink() or (root / name).is_symlink():
        raise CurationError("run.path")
    return root / name


def _prepare(package, destination, progress):
    from remit.reconstruction.source_preparation import prepare_package_sources

    return prepare_package_sources(package, destination, progress)


def start_run(package, *, runs_root, name, tooling=None, synthetic=False):
    """Pin one local package under a readable name; no API call or human decision."""
    directory = _directory(runs_root, name)
    if directory.resolve().is_relative_to(Path(package).resolve()):
        raise CurationError("run.output_inside_package")
    if type(synthetic) is not bool:
        raise CurationError("run.synthetic")
    try:
        directory.mkdir(parents=True, mode=0o700, exist_ok=False)
    except FileExistsError as error:
        raise CurationError("run.exists") from error
    publish_document(
        directory / "start.json",
        {"run_name": name, "input_view": "full", "synthetic": synthetic},
    )
    progress = {"inventory": [], "excluded": [], "current_path": None}
    try:
        sources = _prepare(package, directory, progress)
    except Exception as error:
        publish_document(
            directory / "source-preparation.json",
            {
                "status": "failed",
                "error_type": type(error).__name__,
                **progress,
                "inventory_complete": False,
                "analysis_completeness_claimed": False,
            },
        )
        return run_status(runs_root, name)
    publish_document(
        directory / "run.json",
        {
            "schema": "reconstructed-spec-local-run/1",
            "run_name": name,
            "package_id": sources.package_id,
            "source_set_id": sources.source_set_id,
            "input_view": "full",
            "tooling": str(Path(tooling).absolute()) if tooling is not None else None,
            "synthetic": synthetic,
        },
    )
    return run_status(runs_root, name)


def _endpoints(directory, stages):
    from remit.reconstruction.run_reviews import endpoint_journal

    endpoints, files, waiting = {}, {}, []
    for kind in ("interaction", "authorization"):
        stage = kind + "_reconstruction"
        if stages[stage]["status"] != "succeeded":
            continue
        attempt = _stage_directory(directory, stage)
        context = read_curation_file_basis(
            context=attempt / "context.json",
            source_root=directory / "source",
            native_root=attempt / "work",
        )
        if context.sources.source_set_id != stages[stage]["source_set_id"]:
            raise CurationError("run.endpoint_source_binding")
        initial = load_document(attempt / "journal.json")
        journal, imported_path = endpoint_journal(directory, kind, context, initial)
        endpoints[kind] = (context, journal)
        view = curation_view(context, journal).to_dict()
        if imported_path is None or view["unreviewed"] or view["deferred"]:
            waiting.append(kind)
        files[kind] = {
            "context": (attempt / "context.json").relative_to(directory).as_posix(),
            "journal": (imported_path or attempt / "journal.json")
            .relative_to(directory)
            .as_posix(),
            "source_root": "source",
            "native_root": (attempt / "work").relative_to(directory).as_posix(),
        }
    return endpoints, files, waiting


def _read_status(runs_root, name):
    """Read and verify retained source identity without reopening the input directory."""
    directory = _directory(runs_root, name)
    if not (directory / "run.json").exists():
        start = load_document(directory / "start.json")
        closed(start, {"run_name", "input_view", "synthetic"})
        if (
            start["run_name"] != name
            or start["input_view"] != "full"
            or type(start["synthetic"]) is not bool
        ):
            raise CurationError("run.start_binding")
        preparation = (
            load_document(directory / "source-preparation.json")
            if (directory / "source-preparation.json").exists()
            else {"status": "interrupted", "inventory_complete": False}
        )
        return {
            **start,
            "status": "failed",
            "sources": None,
            "waiting_reviews": [],
            "review_files": {},
            "endpoints": {},
            "relationships": None,
            "specification": None,
            "stages": {"source_preparation": preparation},
        }
    manifest, sources, preparation, stages = _read_run_inputs(directory, name)
    return _complete_status(directory, manifest, sources, preparation, stages)


def _read_run_inputs(directory, name):
    """Shared checked input basis; does not construct downstream relationship views."""
    manifest = load_document(directory / "run.json")
    # Runs made before 2026-10-10 also carry "execution_ref" (a retired code
    # fingerprint); it is accepted and ignored.
    closed(
        {k: v for k, v in manifest.items() if k != "execution_ref"},
        {
            "schema",
            "run_name",
            "package_id",
            "source_set_id",
            "input_view",
            "tooling",
            "synthetic",
        },
    )
    sources = read_sources_at(
        load_document(directory / "sources.json"), directory / "source"
    )
    if (
        manifest["schema"] != "reconstructed-spec-local-run/1"
        or manifest["run_name"] != name
        or manifest["package_id"] != sources.package_id
        or manifest["source_set_id"] != sources.source_set_id
        or manifest["input_view"] != "full"
        or type(manifest["synthetic"]) is not bool
        or (manifest["tooling"] is not None and type(manifest["tooling"]) is not str)
    ):
        raise CurationError("run.source_binding")
    preparation = load_document(directory / "source-preparation.json")
    if (
        preparation.get("source_set_id") != sources.source_set_id
        or preparation.get("package_id") != sources.package_id
    ):
        raise CurationError("run.preparation_binding")
    stages = {stage: _stage_status(directory, stage, sources) for stage in STAGES}
    return manifest, sources, preparation, stages


def _complete_status(directory, manifest, sources, preparation, stages):
    endpoints, files, waiting = _endpoints(directory, stages)
    status = waiting[0] + "_waiting_review" if waiting else "awaiting_api_confirmation"
    graph = None
    specification_file = None
    if len(endpoints) == 2:
        from remit.reconstruction.run_reviews import (
            current_export,
            proposal_status,
            read_graph,
        )

        graph = read_graph(directory, endpoints, manifest["synthetic"])
        specification_file = current_export(directory, graph)
        stages["relationship_proposal"] = proposal_status(directory, graph)
        if graph["journal_path"] is not None:
            files["relationship"] = {
                "journal": graph["journal_path"].relative_to(directory).as_posix()
            }
        if not waiting:
            progress = review_progress(
                graph["specification"], covered_pair_refs(graph["journal"])
            )
            if progress == "complete":
                status = "completed" if specification_file else "ready_to_export"
            elif progress == "awaiting-relationship-proposals":
                status = "awaiting_relationship_proposals"
            else:
                status = "relationship_waiting_review"
                waiting = ["relationship"]
    if any(row["status"] in {"failed", "interrupted"} for row in stages.values()):
        status = "failed"
    return {
        **manifest,
        "status": status,
        "waiting_reviews": waiting,
        "sources": sources.to_dict(),
        "stages": {"source_preparation": preparation, **stages},
        "endpoints": {
            kind: curation_view(*pair).to_dict() for kind, pair in endpoints.items()
        },
        "review_files": files,
        "relationships": graph["view"] if graph else None,
        "specification_file": specification_file,
        "specification": graph["specification"] if status == "completed" else None,
    }


@verification_session
def export_specification(runs_root, name, *, allow_incomplete=False):
    """The run's current reconstructed specification (2026-10-10).

    Requires every interaction and declaration candidate to be decided. Unless
    allow_incomplete, every declaration-interaction pair must also be reviewed; an
    incomplete export reports the open pairs in review_work, as before.
    """
    from remit.reconstruction.run_reviews import read_graph

    directory = _directory(runs_root, name)
    manifest, _, _, stages = _read_run_inputs(directory, name)
    endpoints, _, waiting = _endpoints(directory, stages)
    if waiting or len(endpoints) != 2:
        raise CurationError("run.export_before_endpoint_review")
    spec = read_graph(directory, endpoints, manifest["synthetic"])["specification"]
    if not allow_incomplete and not spec["review_work"]["complete"]:
        raise CurationError("run.export_incomplete_relationships")
    return spec


def run_status(runs_root, name):
    """Read checked durable progress, distinguishing an active writer from a crash."""
    directory = _directory(runs_root, name)
    active = False
    try:
        fd = os.open(directory / ".run.lock", os.O_RDWR | os.O_NOFOLLOW)
    except FileNotFoundError:
        fd = None
    if fd is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            active = True
        finally:
            os.close(fd)
    result = _read_status(runs_root, name)
    if active:
        result["status"] = "running"
        for stage in result["stages"].values():
            if stage["status"] == "interrupted":
                stage["status"] = "unfinished-while-run-active"
                stage["error"] = None
    return result


@verification_session
def resume_run(
    runs_root,
    name,
    *,
    confirm_api_call=False,
    interaction_journal=None,
    authorization_journal=None,
    relationship_journal=None,
    retry_stage=None,
    recover_stage=None,
):
    """Resume only from verified retained inputs, without implicit paid calls."""
    from remit.reconstruction import upstream

    directory = _directory(runs_root, name)
    with _lock(directory):
        status = _read_status(runs_root, name)
        if status["sources"] is None:
            return status
        sources = read_sources_at(status["sources"], directory / "source")
        if recover_stage is not None:
            if (
                type(recover_stage) is not str
                or recover_stage
                not in {"interaction_reconstruction", "authorization_reconstruction"}
                or retry_stage is not None
                or status["stages"][recover_stage]["status"] != "interrupted"
            ):
                raise CurationError("run.recovery_stage")
            attempt = _stage_directory(directory, recover_stage)
            details = upstream.replay_endpoint(
                attempt, sources, recover_stage.removesuffix("_reconstruction")
            )
            publish_document(
                attempt / "receipt.json",
                {
                    "stage": recover_stage,
                    "source_set_id": sources.source_set_id,
                    "status": "succeeded",
                    "error": None,
                    "details": details,
                    "products": _products(attempt, persist=True),
                    "elapsed_milliseconds": 0,
                },
            )
            status = _read_status(runs_root, name)
        if retry_stage is not None:
            if confirm_api_call is not True:
                raise CurationError("run.retry_confirmation")
            if (
                type(retry_stage) is not str
                or retry_stage not in (*STAGES, "relationship_proposal")
                or status["stages"].get(retry_stage, {}).get("status")
                not in {"failed", "interrupted"}
            ):
                raise CurationError("run.retry_stage")
            if (
                retry_stage in {"static_discovery", "interaction_discovery"}
                and status["stages"]["interaction_reconstruction"]["status"]
                != "not_started"
            ):
                raise CurationError("run.retry_has_downstream")
        if confirm_api_call and status["tooling"] is None:
            raise CurationError("run.tooling_required")
        if confirm_api_call:
            _execute(
                directory,
                "static_discovery",
                sources,
                lambda attempt: upstream.scan_sources(
                    attempt, sources, Path(status["tooling"])
                ),
                retry=retry_stage == "static_discovery",
            )
            _execute(
                directory,
                "interaction_discovery",
                sources,
                lambda attempt: upstream.discover_sources(attempt, sources),
                retry=retry_stage == "interaction_discovery",
            )
            if all(
                _stage_status(directory, stage, sources)["status"] == "succeeded"
                for stage in ("static_discovery", "interaction_discovery")
            ):
                _execute(
                    directory,
                    "interaction_reconstruction",
                    sources,
                    lambda attempt: upstream.reconstruct_interaction(
                        attempt,
                        sources,
                        _stage_directory(directory, "static_discovery"),
                        _stage_directory(directory, "interaction_discovery"),
                        status["synthetic"],
                    ),
                    retry=retry_stage == "interaction_reconstruction",
                )
            _execute(
                directory,
                "authorization_reconstruction",
                sources,
                lambda attempt: upstream.reconstruct_authorization(
                    attempt, sources, status["synthetic"]
                ),
                retry=retry_stage == "authorization_reconstruction",
            )
        from remit.reconstruction import run_reviews

        stages = {stage: _stage_status(directory, stage, sources) for stage in STAGES}
        endpoints, _, waiting = _endpoints(directory, stages)
        for kind, path in (
            ("interaction", interaction_journal),
            ("authorization", authorization_journal),
        ):
            if path is not None:
                if kind not in endpoints:
                    raise CurationError("run.review_before_reconstruction")
                context = endpoints[kind][0]
                initial = load_document(
                    _stage_directory(directory, kind + "_reconstruction")
                    / "journal.json"
                )
                run_reviews.retain_journal(
                    directory,
                    kind,
                    initial,
                    load_document(path),
                    lambda value: curation_view(context, value),
                )
        endpoints, _, waiting = _endpoints(directory, stages)
        if len(endpoints) == 2:
            graph = run_reviews.read_graph(directory, endpoints, status["synthetic"])
            if relationship_journal is not None:
                run_reviews.import_relationship_review(
                    directory, graph, load_document(relationship_journal)
                )
                graph = run_reviews.read_graph(
                    directory, endpoints, status["synthetic"]
                )
            if not waiting:
                changed = run_reviews.advance_relationships(
                    directory,
                    endpoints,
                    graph,
                    confirm_api_call,
                    retry_failed=retry_stage == "relationship_proposal",
                )
                if changed:
                    graph = run_reviews.read_graph(
                        directory, endpoints, status["synthetic"]
                    )
                run_reviews.export_current(directory, graph)
        return _read_status(runs_root, name)


__all__ = ["start_run", "run_status", "resume_run"]
