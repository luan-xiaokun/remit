"""Version-bound relationship work and review through public interfaces."""

from copy import deepcopy

import pytest

from remit.reconstruction.curation import curation_view
from remit.reconstruction.records import CurationError, identified
from remit.reconstruction.relationship.curation import (
    apply_relationship_actions,
    relationship_view,
    start_relationship_curation,
)
from remit.reconstruction.relationship.model import read_relationship_content
from remit.reconstruction.relationship.worklist import build_worklist, read_worklist
from tests.unit.test_reconstruction_curation import change, decide
from tests.unit.test_reconstruction_linking_views import (
    declaration as declaration,
)
from tests.unit.test_reconstruction_linking_views import (
    endpoint_contexts as endpoint_contexts,
)
from tests.unit.test_reconstruction_linking_views import (
    interaction_context as interaction_context,
)
from tests.unit.test_reconstruction_linking_views import (
    joint_snapshot,
)
from tests.unit.test_reconstruction_linking_views import (
    payload as payload,
)


def relationship_content(snapshot, applicability="applies"):
    doc = snapshot.to_dict()
    interaction, authorization = doc["interactions"][0], doc["authorizations"][0]
    return {
        "schema": "reconstructed-spec-relationship-content/1",
        "interaction_ref": interaction["revision_ref"],
        "authorization_ref": authorization["revision_ref"],
        "applicability": applicability,
        "target_scope": {
            "interaction_refs": ["/operation"],
            "constraints": [
                {
                    "subject_refs": ["/operation"],
                    "restriction": "Only the source-described recipient subset.",
                    "basis_refs": ["/governed_action/scope"],
                }
            ],
        },
        "support_refs": [authorization["source_spans"][0]["span_id"]],
        "rationale": "A synthetic targeting judgment, not a permission or semantic truth claim.",
    }


def revision_action(content, *, author, author_kind, reason, parent=None):
    return {
        "kind": "revision",
        "content": content,
        "parent_revision_ref": parent,
        "author": author,
        "author_kind": author_kind,
        "reason": reason,
    }


def decided(
    journal,
    snapshot,
    subject,
    decision,
    *,
    reviewer="synthetic reviewer",
    reason="Synthetic mechanics.",
    history=(),
):
    return apply_relationship_actions(
        journal,
        snapshot=snapshot,
        history=history,
        human_confirmed=True,
        actions=[
            {
                "kind": "decision",
                "subject": subject,
                "decision": decision,
                "reviewer": reviewer,
                "reason": reason,
            }
        ],
    )


def test_worklist_is_complete_product_without_implicit_applicability(endpoint_contexts):
    interaction, authorization = endpoint_contexts
    context, journal = authorization
    original = curation_view(context, journal).to_dict()["revisions"][0]
    second = deepcopy(original["content"])
    second["local_id"] = "D2"
    journal = change(context, journal, [], [second], "add")
    new_ref = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, new_ref)
    snapshot = joint_snapshot((interaction, (context, journal)))
    worklist = build_worklist(snapshot)
    doc = worklist.to_dict()
    assert doc["endpoint_snapshot_ref"] == snapshot.snapshot_id
    assert len(doc["pairs"]) == 2
    assert {p["authorization_ref"] for p in doc["pairs"]} == {
        original["revision_id"],
        new_ref,
    }
    assert all(
        set(p) == {"pair_id", "interaction_ref", "authorization_ref"}
        for p in doc["pairs"]
    )
    assert (
        read_worklist(doc, snapshot=snapshot).canonical_bytes
        == worklist.canonical_bytes
    )


def test_relationship_revision_is_separate_from_human_decision(endpoint_contexts):
    from remit.reconstruction.relationship.curation import (
        read_relationship_journal,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    journal = start_relationship_curation(snapshot)
    journal = apply_relationship_actions(
        journal,
        snapshot=snapshot,
        actions=[
            revision_action(
                relationship_content(snapshot, "unresolved"),
                author="synthetic assistant",
                author_kind="assistant",
                reason="Synthetic test.",
            )
        ],
    )
    pending = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert pending["accepted_relationships"] == []
    assert pending["worklist"][0]["status"] == "proposed"
    subject = pending["revisions"][0]["revision_id"]
    journal = decided(
        journal,
        snapshot,
        subject,
        "accept",
        reviewer="synthetic reviewer",
        reason="Uncertainty faithfully retained.",
    )
    view = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert view["worklist"][0]["status"] == "reviewed"
    accepted = view["accepted_relationships"][0]
    assert accepted["revision"]["content"]["applicability"] == "unresolved"
    assert accepted["review_status"] == "accepted"
    assert accepted["current_status"] == "current"
    assert (
        read_relationship_journal(
            journal.to_dict(), snapshots=(snapshot,)
        ).canonical_bytes
        == journal.canonical_bytes
    )


def proposed(snapshot, journal=None, content=None, parent=None, history=()):
    return apply_relationship_actions(
        journal or start_relationship_curation(snapshot),
        snapshot=snapshot,
        history=history,
        actions=[
            revision_action(
                content or relationship_content(snapshot),
                author="synthetic assistant",
                author_kind="assistant",
                reason="Synthetic mechanics.",
                parent=parent,
            )
        ],
    )


def reviewed(journal, snapshot, decision="accept", history=()):
    subject = journal.to_dict()["events"][-1]["payload"]["revision_id"]
    return decided(journal, snapshot, subject, decision, history=history)


def test_pending_endpoint_is_current_but_accepted_replacement_is_stale_without_mutation(
    endpoint_contexts,
):
    snapshot = joint_snapshot(endpoint_contexts)
    relation_journal = reviewed(proposed(snapshot), snapshot)
    original_bytes = relation_journal.canonical_bytes
    original = relationship_view(relation_journal, current_snapshot=snapshot).to_dict()[
        "accepted_relationships"
    ][0]
    (context, journal), authorization = endpoint_contexts
    old = curation_view(context, journal).to_dict()["revisions"][0]
    updated = deepcopy(old["content"])
    updated["operation"]["description"]["value"] = "More precise synthetic operation."
    journal = change(context, journal, [old["revision_id"]], [updated])
    pending = joint_snapshot(((context, journal), authorization))
    pending_view = relationship_view(
        relation_journal, current_snapshot=pending, history=(snapshot,)
    ).to_dict()
    assert pending_view["accepted_relationships"][0]["current_status"] == "current"
    child = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, child)
    current = joint_snapshot(((context, journal), authorization))
    view = relationship_view(
        relation_journal, current_snapshot=current, history=(snapshot,)
    ).to_dict()
    row = view["accepted_relationships"][0]
    assert row["current_status"] == "stale"
    assert row["review_status"] == "accepted"
    assert row["reasons"] == ["interaction_endpoint_superseded"]
    assert row["revision"] == original["revision"]
    assert row["decision"] == original["decision"]
    assert view["worklist"][0]["status"] == "unexamined"
    assert relation_journal.canonical_bytes == original_bytes
    assert (
        relationship_view(relation_journal, current_snapshot=snapshot).to_dict()[
            "accepted_relationships"
        ][0]["current_status"]
        == "current"
    )


@pytest.mark.parametrize(
    "applicability,decision,count,status",
    [
        ("unresolved", "accept", 1, "reviewed"),
        ("unresolved", "defer", 0, "proposed"),
        ("does_not_apply", "accept", 1, "reviewed"),
        ("does_not_apply", "reject", 0, "proposed"),
    ],
)
def test_applicability_and_human_decision_have_independent_meanings(
    endpoint_contexts, applicability, decision, count, status
):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = reviewed(
        proposed(snapshot, content=relationship_content(snapshot, applicability)),
        snapshot,
        decision,
    )
    view = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert len(view["accepted_relationships"]) == count
    assert view["worklist"][0]["status"] == status


@pytest.mark.parametrize(
    "mutation",
    [
        "scope",
        "material",
        "subject",
        "basis",
        "support",
        "endpoint",
        "extra",
        "satisfaction",
    ],
)
def test_target_scope_validation_checks_structure_not_semantic_truth(
    endpoint_contexts, mutation
):
    snapshot = joint_snapshot(endpoint_contexts)
    content = relationship_content(snapshot)
    if mutation in {"scope", "material"}:
        content["target_scope"]["interaction_refs"] = [
            "/missing" if mutation == "scope" else "/materials/999"
        ]
    elif mutation == "subject":
        content["target_scope"]["constraints"][0]["subject_refs"] = ["/counterparts"]
    elif mutation == "basis":
        content["target_scope"]["constraints"][0]["basis_refs"] = ["/not-an-auth-field"]
    elif mutation == "support":
        content["support_refs"] = ["sourcespan_" + "0" * 64]
    elif mutation == "endpoint":
        content["interaction_ref"] = content["authorization_ref"]
    else:
        content["satisfied" if mutation == "satisfaction" else "unknown_member"] = True
    with pytest.raises(CurationError):
        read_relationship_content(content, snapshot=snapshot)
    # Deliberately wrong semantic restriction is mechanically legal. Its fidelity
    # is the human's job; no keyword or policy solver may certify it.
    wrong = relationship_content(snapshot)
    wrong["target_scope"]["constraints"][0]["restriction"] = (
        "Only already-approved operations."
    )
    assert read_relationship_content(wrong, snapshot=snapshot).to_dict() == wrong


def test_rebinding_requires_new_accept_and_preserves_original_decision(
    endpoint_contexts,
):
    original_snapshot = joint_snapshot(endpoint_contexts)
    relationships = reviewed(proposed(original_snapshot), original_snapshot)
    old_relation = relationship_view(
        relationships, current_snapshot=original_snapshot
    ).to_dict()["accepted_relationships"][0]["revision"]
    interaction, (context, journal) = endpoint_contexts
    old = curation_view(context, journal).to_dict()["revisions"][0]
    content = deepcopy(old["content"])
    content["summary"] = "Refined synthetic declaration."
    journal = change(context, journal, [old["revision_id"]], [content])
    child = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, child)
    current = joint_snapshot((interaction, (context, journal)))
    updated = relationship_content(current)
    relationships = proposed(
        current,
        relationships,
        updated,
        old_relation["revision_id"],
        (original_snapshot,),
    )
    pending = relationship_view(
        relationships, current_snapshot=current, history=(original_snapshot,)
    ).to_dict()
    assert pending["accepted_relationships"][0]["revision"] == old_relation
    assert pending["accepted_relationships"][0]["reasons"] == [
        "authorization_endpoint_superseded"
    ]
    assert pending["worklist"][0]["status"] == "proposed"
    relationships = reviewed(relationships, current, history=(original_snapshot,))
    after = relationship_view(
        relationships, current_snapshot=current, history=(original_snapshot,)
    ).to_dict()
    assert len(after["accepted_relationships"]) == 1
    assert after["accepted_relationships"][0]["current_status"] == "current"
    assert old_relation["revision_id"] in after["superseded_revision_refs"]
    assert len(after["decisions"]) == 2


def test_many_scopes_on_one_pair_keep_outstanding_review_visible(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = reviewed(proposed(snapshot), snapshot)
    second = relationship_content(snapshot, "does_not_apply")
    second["target_scope"]["constraints"][0]["restriction"] = "Ordinary tool-only mode."
    journal = proposed(snapshot, journal, second)
    pending = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert len(pending["accepted_relationships"]) == 1
    assert pending["worklist"][0]["status"] == "proposed"
    assert len(pending["worklist"][0]["outstanding_revision_refs"]) == 1
    journal = reviewed(journal, snapshot)
    after = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert {
        r["revision"]["content"]["applicability"]
        for r in after["accepted_relationships"]
    } == {"applies", "does_not_apply"}
    assert after["worklist"][0]["status"] == "reviewed"


def test_completed_split_then_merge_stales_only_old_endpoint_links(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    relationships = reviewed(proposed(snapshot), snapshot)
    (context, journal), authorization = endpoint_contexts
    old = curation_view(context, journal).to_dict()["revisions"][0]
    left, right = deepcopy(old["content"]), deepcopy(old["content"])
    right["local_id"] = "second"
    journal = change(context, journal, [old["revision_id"]], [left, right], "split")
    children = journal.to_dict()["events"][-1]["outputs"]
    journal = decide(context, journal, children[0]["revision_id"])
    partial = joint_snapshot(((context, journal), authorization))
    assert (
        relationship_view(
            relationships, current_snapshot=partial, history=(snapshot,)
        ).to_dict()["accepted_relationships"][0]["current_status"]
        == "current"
    )
    journal = decide(context, journal, children[1]["revision_id"])
    split = joint_snapshot(((context, journal), authorization))
    split_view = relationship_view(
        relationships, current_snapshot=split, history=(snapshot,)
    ).to_dict()
    assert split_view["accepted_relationships"][0]["current_status"] == "stale"
    assert len(split_view["worklist"]) == 2
    assert all(p["status"] == "unexamined" for p in split_view["worklist"])
    split_links = reviewed(proposed(split), split)
    journal = change(
        context, journal, [c["revision_id"] for c in children], [left], "merge"
    )
    child = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, child)
    merged = joint_snapshot(((context, journal), authorization))
    merged_view = relationship_view(
        split_links, current_snapshot=merged, history=(split,)
    ).to_dict()
    assert merged_view["accepted_relationships"][0]["current_status"] == "stale"
    assert len(merged_view["worklist"]) == 1
    assert merged_view["worklist"][0]["status"] == "unexamined"


def test_unrelated_accepted_addition_preserves_old_link_and_adds_unexamined_pair(
    endpoint_contexts,
):
    snapshot = joint_snapshot(endpoint_contexts)
    relationships = reviewed(proposed(snapshot), snapshot)
    interaction, (context, journal) = endpoint_contexts
    second = deepcopy(
        curation_view(context, journal).to_dict()["revisions"][0]["content"]
    )
    second["local_id"] = "D2"
    journal = change(context, journal, [], [second], "add")
    child = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, child)
    current = joint_snapshot((interaction, (context, journal)))
    view = relationship_view(
        relationships, current_snapshot=current, history=(snapshot,)
    ).to_dict()
    assert view["accepted_relationships"][0]["current_status"] == "current"
    assert {p["status"] for p in view["worklist"]} == {"unexamined", "reviewed"}


def test_worklist_cannot_drop_pairs_even_after_rehashing(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    doc = build_worklist(snapshot).to_dict()
    doc["pairs"] = []
    doc = identified(
        "link-worklist",
        {k: v for k, v in doc.items() if k != "worklist_id"},
        "worklist_id",
    )
    with pytest.raises(CurationError, match="worklist_binding"):
        read_worklist(doc, snapshot=snapshot)


@pytest.mark.parametrize("history", [None, {}, "", 42])
def test_malformed_history_collection_is_bounded(endpoint_contexts, history):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = start_relationship_curation(snapshot)
    with pytest.raises(CurationError):
        proposed(snapshot, journal=journal, history=history)


def test_missing_compare_basis_never_looks_current(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    old = reviewed(proposed(snapshot), snapshot)
    with pytest.raises(CurationError):
        relationship_view(old, current_snapshot=None)


def test_accepted_relationship_decision_can_be_corrected(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = reviewed(proposed(snapshot), snapshot)
    view = relationship_view(journal, current_snapshot=snapshot).to_dict()
    subject = view["accepted_relationships"][0]["revision"]["revision_id"]
    with pytest.raises(CurationError, match="final_decision"):
        decided(
            journal,
            snapshot,
            subject,
            "reject",
            reason="Second decision without naming the corrected one.",
        )
    journal = apply_relationship_actions(
        journal,
        snapshot=snapshot,
        actions=[
            {
                "kind": "correct-decision",
                "subject": subject,
                "decision": "reject",
                "reviewer": "synthetic reviewer",
                "reason": "Synthetic correction.",
                "corrects_event_ref": view["decisions"][subject]["event_ref"],
            }
        ],
        human_confirmed=True,
    )
    after = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert after["decisions"][subject]["decision"] == "reject"
    assert after["accepted_relationships"] == []


def test_reject_not_applicable_records_the_pair_as_not_applicable(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = proposed(snapshot)
    subject = journal.to_dict()["events"][-1]["payload"]["revision_id"]
    journal = apply_relationship_actions(
        journal,
        snapshot=snapshot,
        actions=[
            {
                "kind": "reject-not-applicable",
                "subject": subject,
                "reviewer": "synthetic reviewer",
                "reason": "Synthetic rejection.",
            }
        ],
        human_confirmed=True,
    )
    view = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert view["decisions"][subject]["decision"] == "reject"
    (row,) = [r for r in view["worklist"] if subject in r["revision_refs"]]
    assert row["status"] == "reviewed"
    (current,) = view["accepted_relationships"]
    assert current["revision"]["content"]["applicability"] == "does_not_apply"


def test_migrate_stale_moves_relationship_to_replacing_endpoint(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    relations = reviewed(proposed(snapshot), snapshot)
    (context, journal), authorization = endpoint_contexts
    old = curation_view(context, journal).to_dict()["revisions"][0]
    updated = deepcopy(old["content"])
    updated["operation"]["description"]["value"] = "More precise synthetic operation."
    journal = change(context, journal, [old["revision_id"]], [updated])
    child = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, child)
    current = joint_snapshot(((context, journal), authorization))
    relations = apply_relationship_actions(
        relations,
        snapshot=current,
        history=(snapshot,),
        actions=[
            {
                "kind": "migrate-stale",
                "reviewer": "synthetic reviewer",
                "reason": "Synthetic migration.",
                "accept": True,
            }
        ],
        human_confirmed=True,
        successors={old["revision_id"]: child},
    )
    view = relationship_view(
        relations, current_snapshot=current, history=(snapshot,)
    ).to_dict()
    (row,) = view["accepted_relationships"]
    assert row["current_status"] == "current"
    assert row["revision"]["content"]["interaction_ref"] == child
    assert view["worklist"][0]["status"] == "reviewed"
