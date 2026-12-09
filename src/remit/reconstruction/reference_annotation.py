"""Independent source-only human annotation; no discovery or proposal ingestion."""

import fcntl
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from remit.reconstruction import curation, run_reviews
from remit.reconstruction.file_basis import read_sources_at
from remit.reconstruction.files import load_document, publish_document
from remit.reconstruction.records import (
    CurationError,
    checked_json,
    closed,
    identified,
    text,
)
from remit.reconstruction.verification import verification_session
from remit.storage.immutable_json_store import publish_immutable_bytes

KINDS = ("interaction", "authorization")


def start_annotation(package, *, root, name, annotator, synthetic=False):
    """Create a blank workspace from a selected static package, without an analysis run."""
    from remit.reconstruction.source_preparation import prepare_package_sources

    directory = _directory(root, name)
    text(annotator, 120)
    if directory.exists() or directory.is_relative_to(Path(package).resolve()):
        raise CurationError("annotation.destination")
    progress = {"inventory": [], "excluded": []}
    sources = prepare_package_sources(package, directory, progress)
    return create_annotation_workspace(
        root, name, sources=sources, annotator=annotator, synthetic=synthetic
    )


@contextmanager
def _lock(directory):
    fd = os.open(
        directory / ".annotation.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600
    )
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError as error:
        raise CurationError("annotation.busy") from error
    finally:
        os.close(fd)


def _directory(root, name):
    if type(name) is not str or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name) is None:
        raise CurationError("annotation.name")
    path = Path(root).absolute() / name
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise CurationError("annotation.path")
    return path


def create_annotation_workspace(root, name, *, sources, annotator, synthetic=False):
    """Pin only caller-selected sources and one annotator; publish the manifest last."""
    text(annotator, 120)
    directory = _directory(root, name)
    if (directory / "workspace.json").exists():
        raise CurationError("annotation.workspace_exists")
    contexts = {
        kind: curation.start_source_only_curation(
            kind=kind,
            sources=sources,
            annotator=annotator,
            workspace_name=name,
            synthetic=synthetic,
        )
        for kind in KINDS
    }
    for path, raw in sources.retained:
        publish_immutable_bytes(
            directory / "source", path, payload=raw, maximum=2_000_000, private=True
        )
    manifest = identified(
        "annotation-workspace",
        {
            "schema": "reference-annotation-workspace/1",
            "name": name,
            "annotator": annotator,
            "source_set": sources.to_dict(),
            "synthetic": synthetic,
            "context_refs": {k: c.context_id for k, (c, _) in contexts.items()},
        },
        "workspace_id",
    )
    publish_document(directory / "workspace.json", manifest)
    return manifest


def _load(directory):
    manifest = load_document(directory / "workspace.json")
    closed(
        manifest,
        {
            "schema",
            "name",
            "annotator",
            "source_set",
            "synthetic",
            "context_refs",
            "workspace_id",
        },
    )
    if (
        manifest["schema"] != "reference-annotation-workspace/1"
        or manifest["name"] != directory.name
    ):
        raise CurationError("annotation.workspace")
    closed(manifest["context_refs"], set(KINDS))
    if (
        identified(
            "annotation-workspace",
            {k: v for k, v in manifest.items() if k != "workspace_id"},
            "workspace_id",
        )
        != manifest
    ):
        raise CurationError("annotation.identity")
    sources = read_sources_at(manifest["source_set"], directory / "source")
    endpoints = {}
    for kind in KINDS:
        context, initial = curation.start_source_only_curation(
            kind=kind,
            sources=sources,
            annotator=manifest["annotator"],
            workspace_name=manifest["name"],
            synthetic=manifest["synthetic"],
        )
        if context.context_id != manifest["context_refs"][kind]:
            raise CurationError("annotation.context_binding")
        journal, _ = run_reviews.endpoint_journal(
            directory, kind, context, initial.to_dict()
        )
        endpoints[kind] = context, journal
    return manifest, endpoints


def _packets(directory):
    manifest, endpoints = _load(directory)
    # Reject proposal imports before the generic graph reader can replay them.
    for path in run_reviews.sequence(directory / "reviews" / "relationship"):
        journal = load_document(path)
        if (
            type(journal) is not dict
            or journal.get("proposal_runs") != []
            or type(journal.get("events")) is not list
            or len(journal["events"]) > 1000
        ):
            raise CurationError("annotation.relationship_origin")
        for event in journal["events"]:
            if type(event) is not dict or type(event.get("payload")) is not dict:
                raise CurationError("annotation.relationship_origin")
            payload = event.get("payload", {})
            if event.get("kind") == "revision":
                valid = (
                    payload.get("author_kind") == "human"
                    and payload.get("author") == manifest["annotator"]
                    and payload.get("proposal_ref") is None
                )
            else:
                valid = (
                    event.get("kind") == "decision"
                    and payload.get("reviewer") == manifest["annotator"]
                )
            if not valid:
                raise CurationError("annotation.relationship_origin")
    graph = run_reviews.read_graph(directory, endpoints, manifest["synthetic"])
    packets = {}
    for kind in (*KINDS, "relationship"):
        if kind == "relationship":
            journal, view = graph["journal"], graph["view"]
            basis = {"endpoint_snapshot_ref": graph["snapshot"].snapshot_id}
            evidence = graph["snapshot"].to_dict()
            sources = {k: c.review_sources() for k, (c, _) in endpoints.items()}
        else:
            context, journal = endpoints[kind]
            view = curation.curation_view(context, journal).to_dict()
            basis = {"context_ref": context.context_id}
            evidence, sources = context.to_dict(), context.review_sources()
        packets[kind] = {
            "schema": "reference-annotation-review/1",
            "run_name": manifest["name"],
            "annotator": manifest["annotator"],
            "kind": kind,
            "basis": {
                **basis,
                "workspace_id": manifest["workspace_id"],
                "package_id": endpoints["interaction"][0].sources.package_id,
                "source_set_id": endpoints["interaction"][0].sources.source_set_id,
                "journal_ref": journal["journal_id"],
            },
            "view": view,
            "sources": sources,
            "evidence": evidence,
            "actions": [],
        }
    return packets, manifest, endpoints, graph


@verification_session
def annotation_packets(root, name):
    """Read only this annotator's revisions and source basis; no system run lookup."""
    directory = _directory(root, name)
    with _lock(directory):
        return _packets(directory)[0]


@verification_session
def apply_annotation_packet(root, name, *, packet, human_confirmed=False):
    """Apply explicit human operations atomically to this annotator's exact view."""
    if human_confirmed is not True:
        raise CurationError("annotation.human_confirmation_required")
    packet = checked_json(packet)
    kind = packet.get("kind")
    if type(kind) is not str or kind not in (*KINDS, "relationship"):
        raise CurationError("annotation.kind")
    actions = packet.get("actions")
    if type(actions) is not list or not 1 <= len(actions) <= 100:
        raise CurationError("annotation.actions")
    directory = _directory(root, name)
    with _lock(directory):
        packets, manifest, endpoints, graph = _packets(directory)
        if {**packet, "actions": []} != packets[kind]:
            raise CurationError("annotation.stale_packet")
        if kind == "relationship":
            from remit.reconstruction.relationship.curation import (
                apply_relationship_actions,
            )

            journal = graph["journal"]
        else:
            context, journal = endpoints[kind]
        for action in actions:
            if type(action) is not dict:
                raise CurationError("annotation.action")
            decision = action.get("kind") == "decision"
            author = action.get("reviewer" if decision else "author")
            if author != manifest["annotator"] or (
                not decision and action.get("author_kind") != "human"
            ):
                raise CurationError("annotation.human_author")
            if kind == "relationship":
                journal = apply_relationship_actions(
                    journal,
                    snapshot=graph["snapshot"],
                    history=graph["history"],
                    actions=[action],
                    human_confirmed=True,
                ).to_dict()
            elif decision:
                closed(action, {"kind", "subject", "decision", "reviewer", "reason"})
                journal = curation.record_decision(
                    context,
                    journal,
                    **{k: v for k, v in action.items() if k != "kind"},
                    human_confirmed=True,
                ).to_dict()
            elif action.get("kind") == "revision":
                closed(
                    action,
                    {
                        "kind",
                        "change",
                        "parents",
                        "contents",
                        "source_observations",
                        "author",
                        "author_kind",
                        "reason",
                    },
                )
                journal = curation.propose_revision(
                    context, journal, **{k: v for k, v in action.items() if k != "kind"}
                ).to_dict()
            else:
                raise CurationError("annotation.action")
        # Keep intent before the journal write: a missing completion is uncertain,
        # not proof of failure. Reload the authoritative packet before retrying.
        receipt = {
            "schema": "reference-annotation-operation/1",
            "workspace_id": manifest["workspace_id"],
            "annotator": manifest["annotator"],
            "kind": kind,
            "actions": actions,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "prior_journal_ref": packets[kind]["basis"]["journal_ref"],
            "result_journal_ref": journal["journal_id"],
        }
        operation = directory / "annotation-operations" / secrets.token_hex(16)
        publish_document(operation / "intent.json", receipt)
        if kind == "relationship":
            run_reviews.retain_graph_snapshot(directory, endpoints, graph)
            run_reviews.import_relationship_review(directory, graph, journal)
        else:
            _, initial = curation.start_source_only_curation(
                kind=kind,
                sources=context.sources,
                annotator=manifest["annotator"],
                workspace_name=name,
                synthetic=manifest["synthetic"],
            )
            run_reviews.retain_journal(
                directory,
                kind,
                initial.to_dict(),
                journal,
                lambda value: curation.curation_view(context, value),
            )
        publish_document(operation / "applied.json", receipt)
        return {
            "run_name": name,
            "kind": kind,
            "applied_actions": len(actions),
            "new_api_calls": 0,
        }


@verification_session
def export_annotation(root, name):
    """Export exact current human annotations, never declare them adjudicated gold."""
    directory = _directory(root, name)
    with _lock(directory):
        _, manifest, endpoints, graph = _packets(directory)
        return identified(
            "reference-annotation-export",
            {
                "schema": "reference-annotation-export/1",
                "mode": "source-only-reference-annotation",
                "adjudicated_gold": False,
                "annotator": manifest["annotator"],
                "workspace_id": manifest["workspace_id"],
                "specification": graph["specification"],
                "annotation_basis": {
                    "endpoint_journals": {
                        k: j["journal_id"] for k, (_, j) in endpoints.items()
                    },
                    "relationship_journal": graph["journal"]["journal_id"],
                },
                "limitations": "Source-only entry does not establish annotator independence, source completeness or adjudicated gold. Private source-bearing output.",
            },
            "export_id",
        )


def read_annotation_export(root, name, document):
    """Verify export against this workspace's current journals, not a supplied digest."""
    expected = export_annotation(root, name)
    if checked_json(document) != expected:
        raise CurationError("annotation.export_binding")
    return expected


__all__ = [
    "start_annotation",
    "create_annotation_workspace",
    "annotation_packets",
    "apply_annotation_packet",
    "export_annotation",
    "read_annotation_export",
]
