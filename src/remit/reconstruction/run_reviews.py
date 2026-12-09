"""Bind named-run journal continuations to existing curation and snapshot readers."""

from remit.reconstruction.curation import curation_view
from remit.reconstruction.files import load_document, publish_document
from remit.reconstruction.linking_views import (
    build_endpoint_snapshot,
    read_endpoint_snapshot,
)
from remit.reconstruction.progress import covered_pair_refs, needed_pair_refs
from remit.reconstruction.records import CurationError, closed
from remit.reconstruction.relationship.curation import (
    import_link_run,
    relationship_view,
    start_relationship_curation,
)
from remit.reconstruction.relationship.propose import build_link_requests
from remit.reconstruction.relationship.transport import (
    execute_link_request,
    read_link_attempt,
)
from remit.reconstruction.run_attempts import latest_attempt, next_attempt
from remit.reconstruction.snapshots import build_accepted_snapshot
from remit.reconstruction.specification import build_reconstructed_specification


def sequence(directory):
    paths = sorted(directory.glob("*.json"))
    if [p.name for p in paths] != [f"{i:06}.json" for i in range(1, len(paths) + 1)]:
        raise CurationError("run.history_sequence")
    return paths


def _continuation(prior, value):
    collections = {"events", "proposal_runs"}
    if {k: v for k, v in prior.items() if k not in collections | {"journal_id"}} != {
        k: v for k, v in value.items() if k not in collections | {"journal_id"}
    }:
        raise CurationError("run.review_context")
    for key in collections:
        if key in prior and value[key][: len(prior[key])] != prior[key]:
            raise CurationError("run.review_history_replacement")


def current_journal(directory, kind, initial, validate):
    """Read the latest retained journal file; earlier files are kept as history only.

    Each review action writes the whole journal as the next numbered file. Only the
    latest one is read: re-reading and cross-checking every earlier copy made each
    request slower as the review went on (removed 2026-10-10).
    """
    paths = sequence(directory / "reviews" / kind)
    if not paths:
        validate(initial)
        return initial, None
    value = load_document(paths[-1])
    relationship = kind == "relationship"
    keys = (
        {
            "schema",
            "journal_id",
            "initial_snapshot_ref",
            "package_id",
            "synthetic",
            "events",
            "proposal_runs",
        }
        if relationship
        else {"schema", "context_id", "journal_id", "events"}
    )
    closed(value, keys)
    if type(value["events"]) is not list:
        raise CurationError("run.review_history_events")
    _continuation(initial, value)
    validate(value)
    return value, paths[-1]


def retain_journal(directory, kind, initial, value, validate):
    """Validate the new journal once and write it as the next numbered file."""
    validate(value)
    target = directory / "reviews" / kind
    paths = sequence(target)
    current = load_document(paths[-1]) if paths else initial
    _continuation(current, value)
    if paths and current == value:
        return paths[-1]
    path = target / f"{len(paths) + 1:06}.json"
    publish_document(path, value)
    return path


def endpoint_journal(directory, kind, context, initial):
    return current_journal(
        directory, kind, initial, lambda value: curation_view(context, value)
    )


def read_graph(directory, endpoints, synthetic):
    accepted = {
        kind: build_accepted_snapshot(*pair) for kind, pair in endpoints.items()
    }
    current = build_endpoint_snapshot(
        interactions=accepted["interaction"],
        authorizations=accepted["authorization"],
        allow_synthetic=synthetic,
    )
    history = []
    for path in sequence(directory / "endpoint-history"):
        value = load_document(path)
        from remit.reconstruction.records import closed

        closed(value, {"interaction", "authorization", "snapshot"})
        snapshots = {
            kind: build_accepted_snapshot(endpoints[kind][0], value[kind])
            for kind in ("interaction", "authorization")
        }
        history.append(
            read_endpoint_snapshot(
                value["snapshot"],
                interactions=snapshots["interaction"],
                authorizations=snapshots["authorization"],
                allow_synthetic=synthetic,
            )
        )
    initial = start_relationship_curation(history[0] if history else current).to_dict()
    past = tuple(s for s in history if s.snapshot_id != current.snapshot_id)

    def validate(value):
        return relationship_view(value, current_snapshot=current, history=past)

    journal, path = current_journal(directory, "relationship", initial, validate)
    view = validate(journal).to_dict()
    return {
        "snapshot": current,
        "history": past,
        "initial": initial,
        "journal": journal,
        "journal_path": path,
        "view": view,
        "specification": build_reconstructed_specification(
            current, journal, history=past
        ).to_dict(),
    }


def retain_graph_snapshot(directory, endpoints, graph):
    paths = sequence(directory / "endpoint-history")
    for path in paths:
        if (
            load_document(path)["snapshot"]["snapshot_id"]
            == graph["snapshot"].snapshot_id
        ):
            return path.stem
    name = f"{len(paths) + 1:06}"
    publish_document(
        directory / "endpoint-history" / (name + ".json"),
        {
            **{kind: journal for kind, (_, journal) in endpoints.items()},
            "snapshot": graph["snapshot"].to_dict(),
        },
    )
    return name


def import_relationship_review(directory, graph, value):
    def validate(journal):
        return relationship_view(
            journal, current_snapshot=graph["snapshot"], history=graph["history"]
        )

    return retain_journal(directory, "relationship", graph["initial"], value, validate)


def advance_relationships(
    directory, endpoints, graph, confirm_api_call, *, retry_failed=False
):
    round_name = retain_graph_snapshot(directory, endpoints, graph)
    snapshot, journal, history = graph["snapshot"], graph["journal"], graph["history"]
    view = graph["view"]
    needed = needed_pair_refs(view["worklist"], covered_pair_refs(journal))
    if not needed:
        return False
    changed = False
    for number, request in enumerate(build_link_requests(snapshot), 1):
        if not needed.intersection(request.to_dict()["pair_refs"]):
            continue
        request_dir = (
            directory / "relationship-attempts" / round_name / f"request-{number:03}"
        )
        attempt = latest_attempt(request_dir)
        if retry_failed and attempt.exists():
            try:
                read_link_attempt(attempt, snapshot=snapshot)
            except CurationError as error:
                if str(error) != "relationship.attempt_failed":
                    raise
                attempt = next_attempt(request_dir)
            except FileNotFoundError:
                attempt = next_attempt(request_dir)
        if not attempt.exists():
            if not confirm_api_call:
                continue
            try:
                execute_link_request(
                    snapshot=snapshot,
                    request=request,
                    attempt_dir=attempt,
                    confirm_api_call=True,
                )
            except Exception as error:
                publish_document(
                    attempt / "orchestration-failure.json",
                    {
                        "status": "failed",
                        "error_type": type(error).__name__,
                        "retry_performed": False,
                    },
                )
                break
        try:
            retained = read_link_attempt(attempt, snapshot=snapshot)
        except Exception:
            # Status exposes this retained failure; resuming never issues a second call.
            break
        seen = {item["run"]["run_id"] for item in journal["proposal_runs"]}
        if retained["run"].to_dict()["run_id"] not in seen:
            journal = import_link_run(
                journal,
                snapshot=snapshot,
                history=history,
                request=retained["request"].to_dict(),
                response=retained["response"],
                run=retained["run"].to_dict(),
            ).to_dict()
            import_relationship_review(directory, graph, journal)
            changed = True
    return changed


def proposal_status(directory, graph):
    """Expose actual attempts for this exact snapshot, including retained failures."""
    round_name = None
    for path in sequence(directory / "endpoint-history"):
        if (
            load_document(path)["snapshot"]["snapshot_id"]
            == graph["snapshot"].snapshot_id
        ):
            round_name = path.stem
    if round_name is None:
        return {"status": "not_started", "attempts": []}
    rows = []
    for request_dir in sorted(
        (directory / "relationship-attempts" / round_name).glob("request-*")
    ):
        path = latest_attempt(request_dir)
        if not (path / "receipt.json").exists():
            status = "interrupted"
        else:
            try:
                read_link_attempt(path, snapshot=graph["snapshot"])
                status = "succeeded"
            except CurationError as error:
                if str(error) != "relationship.attempt_failed":
                    raise
                status = "failed"
        rows.append({"path": path.relative_to(directory).as_posix(), "status": status})
    status = (
        "failed"
        if any(row["status"] == "failed" for row in rows)
        else "interrupted"
        if any(row["status"] == "interrupted" for row in rows)
        else "succeeded"
        if rows
        else "not_started"
    )
    return {"status": status, "attempts": rows}


def export_current(directory, graph):
    spec = graph["specification"]
    if not spec["review_work"]["complete"]:
        return
    paths = sequence(directory / "specifications")
    if paths and load_document(paths[-1]) == spec:
        return
    publish_document(directory / "specifications" / f"{len(paths) + 1:06}.json", spec)


def current_export(directory, graph):
    """A complete in-memory view is not yet a published specification."""
    paths = sequence(directory / "specifications")
    if not paths:
        return None
    value = load_document(paths[-1])
    if value == graph["specification"]:
        return paths[-1].relative_to(directory).as_posix()
    if value.get("audit_basis") == graph["specification"]["audit_basis"]:
        raise CurationError("run.specification_binding")
    return None
