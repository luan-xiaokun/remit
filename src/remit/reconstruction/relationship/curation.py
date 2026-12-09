"""Exact Relationship revisions and human decisions; no endpoint journal access."""

from __future__ import annotations

from remit.reconstruction.linking_views import EndpointSnapshot
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    closed,
    identified,
    text,
)
from remit.reconstruction.relationship.model import (
    CONTENT_SCHEMA,
    read_relationship_content,
)
from remit.reconstruction.relationship.propose import MAX_CALLS, read_link_run
from remit.reconstruction.relationship.worklist import build_worklist
from remit.reconstruction.verification import (
    fast_copy,
    reuse_verified,
    verification_session,
)
from remit.storage.serialization import canonical_json_bytes


def _record(body):
    return JsonRecord(canonical_json_bytes(body))


def _snapshots(values):
    if type(values) not in (list, tuple) or not values:
        raise CurationError("relationship.snapshot_collection")
    result = {}
    for value in values:
        if type(value) is not EndpointSnapshot:
            raise CurationError("relationship.endpoint_snapshot")
        result[value.snapshot_id] = value
    return result


def _history(snapshot, history):
    if type(history) not in (list, tuple):
        raise CurationError("relationship.snapshot_collection")
    values = (snapshot, *history)
    _snapshots(values)
    return values


def _authority(doc, reviewer):
    """Who stands behind a decision: a person, or an automatic step of the method
    (reviewer names starting with "auto:"), or a synthetic test."""
    if doc["synthetic"]:
        return "synthetic-test"
    return "automatic" if str(reviewer).startswith("auto:") else "human-attested"


def _journal(base, events):
    return identified("relationship-journal", {**base, "events": events}, "journal_id")


def start_relationship_curation(snapshot):
    """Start an empty journal; neither the worklist nor a proposal confers admission."""
    snapshot = _snapshots((snapshot,))[snapshot.snapshot_id]
    return _record(
        _journal(
            {
                "schema": "reconstructed-spec-relationship-journal/1",
                "initial_snapshot_ref": snapshot.snapshot_id,
                "package_id": snapshot.package_id,
                "synthetic": snapshot.to_dict()["synthetic"],
                "proposal_runs": [],
            },
            [],
        )
    )


def _revision(
    snapshot, content, parent, author, author_kind, reason, proposal_ref=None
):
    content = read_relationship_content(content, snapshot=snapshot).to_dict()
    text(author)
    text(reason)
    if type(author_kind) is not str or author_kind not in {
        "assistant",
        "human",
        "model",
    }:
        raise CurationError("relationship.author_kind")
    if proposal_ref is not None:
        text(proposal_ref, 160)
    if (author_kind == "model") != (proposal_ref is not None):
        raise CurationError("relationship.proposal_origin")
    return identified(
        "relationship-revision",
        {
            "schema": "reconstructed-spec-relationship-revision/1",
            "endpoint_snapshot_ref": snapshot.snapshot_id,
            "content": content,
            "parent_revision_ref": parent,
            "author": author,
            "author_kind": author_kind,
            "reason": reason,
            "proposal_ref": proposal_ref,
        },
        "revision_id",
    )


def _selection(revisions, decisions):
    accepted = {r for r, d in decisions.items() if d["decision"] == "accept"}

    def ancestors(ref):
        found = set()
        while (ref := revisions[ref]["parent_revision_ref"]) is not None:
            found.add(ref)
        return found

    superseded = {p for r in accepted for p in ancestors(r)}
    current = accepted - superseded
    consumed = [p for r in current for p in ancestors(r)]
    if len(consumed) != len(set(consumed)):
        raise CurationError("relationship.competing_replacement")
    return sorted(current), sorted(superseded)


def _read(document, snapshots):
    bases = _snapshots(snapshots)
    doc = checked_json(
        document.to_dict() if isinstance(document, JsonRecord) else document
    )
    key = (
        "relationship-journal",
        canonical_json_bytes(doc),
        tuple(s.canonical_bytes for s in bases.values()),
    )
    return reuse_verified(
        key,
        lambda: _read_uncached(doc, bases),
        lambda result: (*fast_copy(result[:3]), result[3].copy()),
    )


def _read_uncached(doc, bases):
    closed(
        doc,
        {
            "schema",
            "journal_id",
            "initial_snapshot_ref",
            "package_id",
            "synthetic",
            "events",
            "proposal_runs",
        },
    )
    if (
        doc["schema"] != "reconstructed-spec-relationship-journal/1"
        or type(doc["synthetic"]) is not bool
    ):
        raise CurationError("relationship.journal")
    text(doc["initial_snapshot_ref"], 160)
    initial = bases.get(doc["initial_snapshot_ref"])
    if (
        initial is None
        or initial.package_id != doc["package_id"]
        or initial.to_dict()["synthetic"] != doc["synthetic"]
    ):
        raise CurationError("relationship.journal_basis")
    if type(doc["events"]) is not list:
        raise CurationError("relationship.events")
    if type(doc["proposal_runs"]) is not list or len(doc["proposal_runs"]) > MAX_CALLS:
        raise CurationError("relationship.run_limit")
    proposals, runs = {}, set()
    for retained in doc["proposal_runs"]:
        closed(retained, {"request", "response", "run"})
        request = retained["request"]
        if type(request) is not dict:
            raise CurationError("relationship.run_basis")
        ref = request.get("endpoint_snapshot_ref")
        text(ref, 160)
        snapshot = bases.get(ref)
        if (
            snapshot is None
            or snapshot.package_id != doc["package_id"]
            or snapshot.to_dict()["synthetic"] != doc["synthetic"]
        ):
            raise CurationError("relationship.run_basis")
        run = read_link_run(
            retained["run"],
            snapshot=snapshot,
            request=request,
            response=retained["response"],
        ).to_dict()
        if run["run_id"] in runs:
            raise CurationError("relationship.duplicate_run")
        runs.add(run["run_id"])
        for proposal in run["proposals"]:
            if proposal["proposal_id"] in proposals:
                raise CurationError("relationship.duplicate_proposal")
            proposals[proposal["proposal_id"]] = (ref, proposal)
    base = {k: v for k, v in doc.items() if k not in {"events", "journal_id"}}
    if _journal(base, doc["events"]) != doc:
        raise CurationError("relationship.journal_identity")
    revisions, decisions = {}, {}
    used_proposals = set()
    previous = None
    for event in doc["events"]:
        closed(event, {"event_id", "previous_event_ref", "kind", "payload"})
        body = {k: v for k, v in event.items() if k != "event_id"}
        if (
            identified("relationship-event", body, "event_id") != event
            or event["previous_event_ref"] != previous
        ):
            raise CurationError("relationship.event_identity")
        value = event["payload"]
        if event["kind"] == "revision":
            closed(
                value,
                {
                    "schema",
                    "revision_id",
                    "endpoint_snapshot_ref",
                    "content",
                    "parent_revision_ref",
                    "author",
                    "author_kind",
                    "reason",
                    "proposal_ref",
                },
            )
            text(value["endpoint_snapshot_ref"], 160)
            snapshot = bases.get(value["endpoint_snapshot_ref"])
            if (
                snapshot is None
                or snapshot.package_id != doc["package_id"]
                or snapshot.to_dict()["synthetic"] != doc["synthetic"]
            ):
                raise CurationError("relationship.revision_basis")
            parent = value["parent_revision_ref"]
            if parent is not None:
                text(parent, 160)
                if parent not in revisions:
                    raise CurationError("relationship.revision_parent")
            expected = _revision(
                snapshot,
                value["content"],
                parent,
                value["author"],
                value["author_kind"],
                value["reason"],
                value["proposal_ref"],
            )
            if value["proposal_ref"] is not None:
                origin = proposals.get(value["proposal_ref"])
                if (
                    origin is None
                    or origin[0] != value["endpoint_snapshot_ref"]
                    or origin[1]["content"] != value["content"]
                ):
                    raise CurationError("relationship.proposal_binding")
                if value["proposal_ref"] in used_proposals:
                    raise CurationError("relationship.proposal_totality")
                used_proposals.add(value["proposal_ref"])
            if expected != value or value["revision_id"] in revisions:
                raise CurationError("relationship.revision_identity")
            revisions[value["revision_id"]] = value
        elif event["kind"] == "decision":
            keys = {"subject", "decision", "reviewer", "reason", "authority"}
            closed(value, keys | ({"corrects_event_ref"} & set(value)))
            for key in ("subject", "reviewer", "reason"):
                text(value[key])
            if (
                value["subject"] not in revisions
                or type(value["decision"]) is not str
                or value["decision"] not in {"accept", "reject", "defer"}
            ):
                raise CurationError("relationship.decision")
            if value["authority"] != _authority(doc, value["reviewer"]) and not (
                not doc["synthetic"] and value["authority"] == "human-attested"
            ):
                raise CurationError("relationship.decision_authority")
            prior = decisions.get(value["subject"])
            # A decided revision can be changed by a decision that names the decision
            # event it corrects (2026-10-10); without that, a second decision is refused.
            if (
                prior is not None
                and prior["decision"] != "defer"
                and value.get("corrects_event_ref") != prior["event_ref"]
            ):
                raise CurationError("relationship.final_decision")
            decisions[value["subject"]] = {**value, "event_ref": event["event_id"]}
        else:
            raise CurationError("relationship.event_kind")
        _selection(revisions, decisions)
        previous = event["event_id"]
    if used_proposals != set(proposals):
        raise CurationError("relationship.proposal_totality")
    return doc, revisions, decisions, bases


def _append(doc, kind, payload):
    event = identified(
        "relationship-event",
        {
            "previous_event_ref": doc["events"][-1]["event_id"]
            if doc["events"]
            else None,
            "kind": kind,
            "payload": payload,
        },
        "event_id",
    )
    base = {k: v for k, v in doc.items() if k not in {"journal_id", "events"}}
    return _journal(base, [*doc["events"], event])


@verification_session
def apply_relationship_actions(
    journal, *, snapshot, actions, history=(), human_confirmed=False, successors=None
):
    """Apply explicit edits/decisions atomically; validate the final chain once.

    successors maps a superseded endpoint revision ref to the accepted revision that
    replaced it; "migrate-stale" uses it to carry stale relationships forward.
    """
    snapshots = _history(snapshot, history)
    doc, _, _, _ = _read(journal, snapshots)
    if type(actions) is not list or not actions:
        raise CurationError("relationship.action_collection")
    actions = checked_json(actions)
    for action in actions:
        if type(action) is not dict:
            raise CurationError("relationship.action")
        if action.get("kind") == "decision":
            closed(action, {"kind", "subject", "decision", "reviewer", "reason"})
            doc = _append(
                doc,
                "decision",
                {
                    **{k: v for k, v in action.items() if k != "kind"},
                    "authority": _authority(doc, action["reviewer"]),
                },
            )
        elif action.get("kind") == "revision":
            closed(
                action,
                {
                    "kind",
                    "content",
                    "parent_revision_ref",
                    "author",
                    "author_kind",
                    "reason",
                },
            )
            revision = _revision(
                snapshot,
                action["content"],
                action["parent_revision_ref"],
                action["author"],
                action["author_kind"],
                action["reason"],
            )
            doc = _append(doc, "revision", revision)
        elif action.get("kind") == "correct-decision":
            closed(
                action,
                {
                    "kind",
                    "subject",
                    "decision",
                    "reviewer",
                    "reason",
                    "corrects_event_ref",
                },
            )
            doc = _append(
                doc,
                "decision",
                {
                    **{k: v for k, v in action.items() if k != "kind"},
                    "authority": _authority(doc, action["reviewer"]),
                },
            )
        elif action.get("kind") == "reject-not-applicable":
            closed(action, {"kind", "subject", "reviewer", "reason"})
            doc = _reject_not_applicable(doc, snapshot, history, action)
        elif action.get("kind") == "migrate-stale":
            closed(action, {"kind", "reviewer", "reason", "accept"})
            doc = _migrate_stale(doc, snapshot, history, action, successors or {})
        elif action.get("kind") == "closure":
            closed(
                action,
                {"kind", "authorization_ref", "interaction_refs", "reviewer", "reason"},
            )
            doc = _close_declaration(doc, snapshot, history, action)
        else:
            raise CurationError("relationship.action")
    return read_relationship_journal(doc, snapshots=snapshots)


CLOSURE_RATIONALE = (
    "Declaration closure: after reviewing the targeting proposals, the human "
    "reviewer confirmed that this declaration does not target this interaction."
)


def _closure_support(snapshot, authorization_ref):
    view = snapshot.resolve_accepted("authorization", authorization_ref)
    if view is None:
        raise CurationError("relationship.endpoint_membership")
    ranked = sorted(
        view["support_records"],
        key=lambda r: (r["kind"] != "checked-source-span", r["support_ref"]),
    )
    if not ranked:
        raise CurationError("relationship.support_reference")
    return ranked[0]["support_ref"]


def _close_declaration(doc, snapshot, history, action):
    """Explicit human non-applicability for an exact list of still-open pairs.

    Only pairs with neither a current accepted revision nor an outstanding
    revision can be closed; pending proposals must be decided first. Each
    listed pair receives a human-authored does_not_apply revision and an accept
    decision in this same atomic batch. Unlisted pairs stay unexamined.
    """
    authorization_ref = action["authorization_ref"]
    refs = action["interaction_refs"]
    text(authorization_ref, 160)
    text(action["reviewer"])
    text(action["reason"])
    if (
        type(refs) is not list
        or not refs
        or len(set(refs)) != len(refs)
        or any(type(r) is not str for r in refs)
    ):
        raise CurationError("relationship.closure_list")
    view = relationship_view(
        _record(doc), current_snapshot=snapshot, history=history
    ).to_dict()
    rows = {
        row["interaction_ref"]: row
        for row in view["worklist"]
        if row["authorization_ref"] == authorization_ref
    }
    if not rows:
        raise CurationError("relationship.endpoint_membership")
    for ref in refs:
        row = rows.get(ref)
        if row is None:
            raise CurationError("relationship.endpoint_membership")
        if row["accepted_revision_refs"] or row["outstanding_revision_refs"]:
            raise CurationError("relationship.closure_pair_not_open")
    support = _closure_support(snapshot, authorization_ref)
    for ref in refs:
        revision = _revision(
            snapshot,
            {
                "schema": CONTENT_SCHEMA,
                "interaction_ref": ref,
                "authorization_ref": authorization_ref,
                "applicability": "does_not_apply",
                "target_scope": {"interaction_refs": [""], "constraints": []},
                "support_refs": [support],
                "rationale": CLOSURE_RATIONALE,
            },
            None,
            action["reviewer"],
            "human",
            "declaration-closure: " + action["reason"],
        )
        doc = _append(doc, "revision", revision)
        doc = _append(
            doc,
            "decision",
            {
                "subject": revision["revision_id"],
                "decision": "accept",
                "reviewer": action["reviewer"],
                "reason": "declaration-closure: " + action["reason"],
                "authority": _authority(doc, action["reviewer"]),
            },
        )
    return doc


def _decide(doc, snapshots, subject, decision, reviewer, reason):
    """Record a decision, or correct the subject's earlier final decision."""
    _, _, decisions, _ = _read(doc, snapshots)
    prior = decisions.get(subject)
    payload = {
        "subject": subject,
        "decision": decision,
        "reviewer": reviewer,
        "reason": reason,
        "authority": _authority(doc, reviewer),
    }
    if prior is not None and prior["decision"] != "defer":
        if prior["decision"] == decision:
            return doc
        payload["corrects_event_ref"] = prior["event_ref"]
    return _append(doc, "decision", payload)


def _reject_not_applicable(doc, snapshot, history, action):
    """Reject a revision and record the pair as not applicable in one step.

    The pair gets the same human does_not_apply revision a declaration closure
    writes, unless another revision on the pair is still current or pending.
    """
    text(action["reviewer"])
    text(action["reason"])
    snapshots = _history(snapshot, history)
    _, revisions, _, _ = _read(doc, snapshots)
    revision = revisions.get(action["subject"])
    if revision is None:
        raise CurationError("relationship.decision")
    doc = _decide(
        doc,
        snapshots,
        action["subject"],
        "reject",
        action["reviewer"],
        action["reason"],
    )
    content = revision["content"]
    view = relationship_view(
        _record(doc), current_snapshot=snapshot, history=history
    ).to_dict()
    row = next(
        (
            r
            for r in view["worklist"]
            if r["authorization_ref"] == content["authorization_ref"]
            and r["interaction_ref"] == content["interaction_ref"]
        ),
        None,
    )
    if row is None or row["accepted_revision_refs"] or row["outstanding_revision_refs"]:
        return doc
    return _close_declaration(
        doc,
        snapshot,
        history,
        {
            "authorization_ref": content["authorization_ref"],
            "interaction_refs": [content["interaction_ref"]],
            "reviewer": action["reviewer"],
            "reason": "rejected as not applicable: " + action["reason"],
        },
    )


def _migrate_stale(doc, snapshot, history, action, successors):
    """Carry each stale accepted relationship to the endpoints that replaced it.

    A copy of the stale revision is written against the current snapshot with the
    replaced endpoint refs (parent = the stale revision). Scope pointers and support
    refs that no longer resolve fall back to the whole object and the endpoints'
    own support. With "accept", each copy is accepted in the same batch.
    """
    text(action["reviewer"])
    text(action["reason"])
    if type(action["accept"]) is not bool:
        raise CurationError("relationship.migration")
    view = relationship_view(
        _record(doc), current_snapshot=snapshot, history=history
    ).to_dict()
    for row in view["accepted_relationships"]:
        if row["current_status"] != "stale":
            continue
        old = row["revision"]
        content = dict(old["content"])
        moved = False
        for kind in ("interaction", "authorization"):
            ref = content[kind + "_ref"]
            if snapshot.resolve_accepted(kind, ref) is None:
                if ref not in successors:
                    break
                content[kind + "_ref"] = successors[ref]
                moved = True
        else:
            if not moved:
                continue
            revision = None
            for attempt in (content, _whole_scope(content, snapshot)):
                try:
                    revision = _revision(
                        snapshot,
                        attempt,
                        old["revision_id"],
                        action["reviewer"],
                        "human",
                        "migrated to the replacing endpoint revision: "
                        + action["reason"],
                    )
                    break
                except CurationError:
                    continue
            if revision is None:
                continue
            doc = _append(doc, "revision", revision)
            if action["accept"]:
                doc = _append(
                    doc,
                    "decision",
                    {
                        "subject": revision["revision_id"],
                        "decision": "accept",
                        "reviewer": action["reviewer"],
                        "reason": "migration: " + action["reason"],
                        "authority": _authority(doc, action["reviewer"]),
                    },
                )
    return doc


def _whole_scope(content, snapshot):
    support = []
    for kind in ("authorization", "interaction"):
        view = snapshot.resolve_accepted(kind, content[kind + "_ref"])
        if view and view["support_records"]:
            ranked = sorted(
                view["support_records"],
                key=lambda r: (r["kind"] != "checked-source-span", r["support_ref"]),
            )
            support.append(ranked[0]["support_ref"])
    return {
        **content,
        "target_scope": {"interaction_refs": [""], "constraints": []},
        "support_refs": support,
    }


def read_relationship_journal(document, *, snapshots):
    """Replay the complete chain against its historical verified endpoint snapshots."""
    doc, _, _, _ = _read(document, snapshots)
    return _record(doc)


def import_link_run(journal, *, snapshot, request, response, run, history=()):
    """Import an input-bound model run as drafts, retaining its exact replay basis."""
    snapshots = _history(snapshot, history)
    doc, _, _, _ = _read(journal, snapshots)
    verified = read_link_run(
        run, snapshot=snapshot, request=request, response=response
    ).to_dict()
    if any(
        item["run"]["run_id"] == verified["run_id"] for item in doc["proposal_runs"]
    ):
        raise CurationError("relationship.duplicate_run")
    if len(doc["proposal_runs"]) >= MAX_CALLS:
        raise CurationError("relationship.run_limit")
    base = {k: v for k, v in doc.items() if k not in {"journal_id", "events"}}
    request_doc = request.to_dict() if isinstance(request, JsonRecord) else request
    base["proposal_runs"] = [
        *base["proposal_runs"],
        {
            "run": verified,
            "request": checked_json(request_doc),
            "response": checked_json(response),
        },
    ]
    doc = _journal(base, doc["events"])
    for proposal in verified["proposals"]:
        revision = _revision(
            snapshot,
            proposal["content"],
            None,
            verified["response_model"],
            "model",
            "Retained model proposal; human review required.",
            proposal["proposal_id"],
        )
        doc = _append(doc, "revision", revision)
    return read_relationship_journal(doc, snapshots=snapshots)


@verification_session
def relationship_view(journal, *, current_snapshot, history=()):
    """Show current accepted revisions and explicit per-pair review work."""
    doc, revisions, decisions, bases = _read(
        journal, _history(current_snapshot, history)
    )
    selected, superseded = _selection(revisions, decisions)
    if current_snapshot.package_id != doc["package_id"]:
        raise CurationError("relationship.comparison_package")
    accepted = []
    for ref in selected:
        revision = revisions[ref]
        prior = bases[revision["endpoint_snapshot_ref"]]
        reasons = []
        for kind in ("interaction", "authorization"):
            currency = current_snapshot.endpoint_currency(
                prior_snapshot=prior,
                kind=kind,
                revision_ref=revision["content"][kind + "_ref"],
            )
            if currency != "current":
                reasons.append(kind + "_endpoint_" + currency)
        accepted.append(
            {
                "revision": revision,
                "decision": decisions[ref],
                "review_status": "accepted",
                "current_status": "stale" if reasons else "current",
                "reasons": reasons,
            }
        )
    work = []
    current_refs = {
        row["revision"]["revision_id"]
        for row in accepted
        if row["current_status"] == "current"
    }
    parent_refs = {r["parent_revision_ref"] for r in revisions.values()}
    for pair in build_worklist(current_snapshot).to_dict()["pairs"]:
        refs = [
            r
            for r, value in revisions.items()
            if all(
                value["content"][k] == pair[k]
                for k in ("interaction_ref", "authorization_ref")
            )
        ]
        leaves = [r for r in refs if r not in parent_refs]
        pending = [
            r
            for r in leaves
            if r not in decisions or decisions[r]["decision"] == "defer"
        ]
        accepted_refs = [r for r in refs if r in current_refs]
        status = (
            "unexamined"
            if not refs
            else "proposed"
            if pending or not accepted_refs
            else "reviewed"
        )
        work.append(
            {
                **pair,
                "status": status,
                "revision_refs": refs,
                "accepted_revision_refs": accepted_refs,
                "outstanding_revision_refs": pending,
            }
        )
    return _record(
        identified(
            "relationship-view",
            {
                "schema": "reconstructed-spec-relationship-view/1",
                "journal_ref": doc["journal_id"],
                "current_snapshot_ref": current_snapshot.snapshot_id,
                "revisions": list(revisions.values()),
                "decisions": decisions,
                "accepted_relationships": accepted,
                "superseded_revision_refs": superseded,
                "worklist": work,
                "proposal_runs": [
                    {
                        "run_ref": item["run"]["run_id"],
                        "request_ref": item["run"]["request_ref"],
                        "pair_refs": item["run"]["pair_refs"],
                        "usage": item["run"]["usage"],
                        "revision_refs": [
                            r
                            for r, value in revisions.items()
                            if value["proposal_ref"]
                            in {p["proposal_id"] for p in item["run"]["proposals"]}
                        ],
                    }
                    for item in doc["proposal_runs"]
                ],
            },
            "view_id",
        )
    )


__all__ = [
    "start_relationship_curation",
    "apply_relationship_actions",
    "read_relationship_journal",
    "relationship_view",
    "import_link_run",
]
