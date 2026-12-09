"""Run-scoped private review packets and atomic, explicit human action batches."""

from remit.reconstruction import curation, run_reviews
from remit.reconstruction.files import load_document
from remit.reconstruction.records import CurationError, checked_json, closed
from remit.reconstruction.relationship.curation import (
    apply_relationship_actions,
    relationship_view,
)
from remit.reconstruction.verification import verification_session


def _review_inputs(runs_root, name):
    from remit.reconstruction.orchestration import (
        _directory,
        _endpoints,
        _read_run_inputs,
    )

    directory = _directory(runs_root, name)
    if not (directory / "run.json").exists():
        raise CurationError("run.review_before_reconstruction")
    manifest, sources, _, stages = _read_run_inputs(directory, name)
    endpoints, _, _ = _endpoints(directory, stages)
    return directory, {**manifest, "sources": sources.to_dict()}, endpoints


def _workspace(runs_root, name, kind, *, loaded=None):
    if type(kind) is not str or kind not in {
        "interaction",
        "authorization",
        "relationship",
    }:
        raise CurationError("run.review_kind")
    if loaded is None:
        directory, status, endpoints = _review_inputs(runs_root, name)
    else:
        directory, status, endpoints = loaded
    if status["sources"] is None:
        raise CurationError("run.review_before_reconstruction")
    graph = None
    if kind == "relationship":
        # Pending edits do not hide the already accepted endpoint snapshot.
        # The graph reader includes only accepted revisions, even if empty.
        # Proposal execution remains separately gated by orchestration.
        if len(endpoints) != 2:
            raise CurationError("run.review_before_endpoint_admission")
        graph = run_reviews.read_graph(directory, endpoints, status["synthetic"])
        journal, view = graph["journal"], graph["view"]
        basis = {"endpoint_snapshot_ref": graph["snapshot"].snapshot_id}
        sources = {k: c.review_sources() for k, (c, _) in endpoints.items()}
        evidence = graph["snapshot"].to_dict()
    else:
        if kind not in endpoints:
            raise CurationError("run.review_before_reconstruction")
        context, journal = endpoints[kind]
        view = curation.curation_view(context, journal).to_dict()
        basis = {"context_ref": context.context_id}
        sources, evidence = context.review_sources(), context.to_dict()
    packet = {
        "schema": "reconstructed-spec-run-review/1",
        "run_name": name,
        "kind": kind,
        "basis": {
            **basis,
            "package_id": status["package_id"],
            "source_set_id": status["source_set_id"],
            "journal_ref": journal["journal_id"],
        },
        "view": view,
        "sources": sources,
        "evidence": evidence,
        "actions": [],
    }
    return packet, directory, endpoints, graph


def endpoint_successors(endpoints):
    """Map each replaced endpoint revision to the single accepted revision derived
    from it by editing; a revision split into several accepted ones is left out."""
    result = {}
    for context, journal in endpoints.values():
        view = curation.curation_view(context, journal).to_dict()
        parents = {
            r["revision_id"]: r.get("parent_revision_refs") or []
            for r in view["revisions"]
        }
        found = {}
        for current in view["current_accepted"]:
            todo, seen = list(parents.get(current, [])), set()
            while todo:
                ref = todo.pop()
                if ref in seen:
                    continue
                seen.add(ref)
                found.setdefault(ref, set()).add(current)
                todo.extend(parents.get(ref, []))
        result.update({ref: next(iter(c)) for ref, c in found.items() if len(c) == 1})
    return result


@verification_session
def build_run_review_packets(runs_root, name):
    """Load available review pages together under one run lock and verification pass.

    These are explicit loaded views, not a persistent current-state cache.
    Submission still reconstructs its authoritative basis independently.
    """
    from remit.reconstruction.orchestration import (
        _directory,
        _lock,
    )

    directory = _directory(runs_root, name)
    with _lock(directory):
        if not (directory / "run.json").exists():
            return {}
        directory, status, endpoints = _review_inputs(runs_root, name)
        kinds = [*endpoints]
        if len(endpoints) == 2:
            kinds.append("relationship")
        return {
            kind: _workspace(
                runs_root, name, kind, loaded=(directory, status, endpoints)
            )[0]
            for kind in kinds
        }


@verification_session
def build_run_review_packet(runs_root, name, *, kind):
    """Expose pending and accepted revisions with their full private review basis."""
    from remit.reconstruction.orchestration import _directory, _lock

    with _lock(_directory(runs_root, name)):
        return _workspace(runs_root, name, kind)[0]


@verification_session
def apply_run_review_packet(
    runs_root, name, *, packet, human_confirmed=False, include_updated_packet=False
):
    """Publish against the exact basis; optionally return the committed endpoint view."""
    from remit.reconstruction.orchestration import (
        _directory,
        _lock,
        _stage_directory,
    )

    packet = checked_json(packet)
    closed(
        packet,
        {
            "schema",
            "run_name",
            "kind",
            "basis",
            "view",
            "sources",
            "evidence",
            "actions",
        },
    )
    if type(include_updated_packet) is not bool:
        raise CurationError("run.updated_packet_flag")
    actions = packet["actions"]
    if type(actions) is not list:
        raise CurationError("run.review_actions")
    with _lock(_directory(runs_root, name)):
        expected, directory, endpoints, graph = _workspace(
            runs_root, name, packet["kind"]
        )
        if {**packet, "actions": []} != expected:
            raise CurationError("run.stale_review_packet")
        kind = packet["kind"]
        journal = graph["journal"] if kind == "relationship" else None
        if kind == "relationship":
            if actions:
                journal = apply_relationship_actions(
                    graph["journal"],
                    snapshot=graph["snapshot"],
                    history=graph["history"],
                    actions=actions,
                    human_confirmed=True,
                    successors=endpoint_successors(endpoints)
                    if any(
                        type(a) is dict and a.get("kind") == "migrate-stale"
                        for a in actions
                    )
                    else None,
                ).to_dict()
                # Manual revisions need the same durable snapshot basis as model
                # proposals, before any later endpoint journal can change it.
                run_reviews.retain_graph_snapshot(directory, endpoints, graph)
                run_reviews.import_relationship_review(directory, graph, journal)
        else:
            context, journal = endpoints[kind]
            for action in actions:
                if type(action) is not dict:
                    raise CurationError("run.review_action")
                if action.get("kind") in ("decision", "correct-decision"):
                    closed(
                        action,
                        {"kind", "subject", "decision", "reviewer", "reason"}
                        | (
                            {"corrects_event_ref"}
                            if action["kind"] == "correct-decision"
                            else set()
                        ),
                    )
                    if (
                        action["kind"] == "correct-decision"
                        and type(action["corrects_event_ref"]) is not str
                    ):
                        raise CurationError("curation.stale_decision_correction")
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
                            "author",
                            "author_kind",
                            "reason",
                            "source_observations",
                        },
                    )
                    journal = curation.propose_revision(
                        context,
                        journal,
                        **{k: v for k, v in action.items() if k != "kind"},
                    ).to_dict()
                else:
                    raise CurationError("run.review_action")
            initial = load_document(
                _stage_directory(directory, kind + "_reconstruction") / "journal.json"
            )
            run_reviews.retain_journal(
                directory,
                kind,
                initial,
                journal,
                lambda value: curation.curation_view(context, value),
            )
        result = {
            "run_name": name,
            "kind": kind,
            "applied_actions": len(actions),
            "new_api_calls": 0,
        }
        if include_updated_packet:
            # The updated page is derived from the journal just written; the endpoint
            # snapshot, sources and evidence are unchanged by a review action.
            view = (
                relationship_view(
                    journal,
                    current_snapshot=graph["snapshot"],
                    history=graph["history"],
                )
                if kind == "relationship"
                else curation.curation_view(context, journal)
            )
            result["review_packet"] = {
                **expected,
                "basis": {**expected["basis"], "journal_ref": journal["journal_id"]},
                "view": view.to_dict(),
            }
        return result


__all__ = ["build_run_review_packet", "apply_run_review_packet"]
