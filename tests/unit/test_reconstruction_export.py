"""Current specification is a bound accepted view, never implicit permission."""

from copy import deepcopy

import pytest

from remit.reconstruction.curation import curation_view
from remit.reconstruction.records import CurationError, identified
from remit.reconstruction.relationship.curation import start_relationship_curation
from remit.reconstruction.specification import (
    ReconstructedSpecification,
    build_reconstructed_specification,
)
from remit.storage.serialization import canonical_json_bytes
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
from tests.unit.test_reconstruction_relationships import (
    proposed,
    relationship_content,
    reviewed,
)


def test_direct_export_constructor_rejects_mutable_audit_basis(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = reviewed(proposed(snapshot), snapshot)
    result = build_reconstructed_specification(snapshot, journal)
    with pytest.raises(CurationError, match="specification.basis"):
        ReconstructedSpecification(
            result.canonical_bytes, snapshot, journal.to_dict(), ()
        )
    with pytest.raises(CurationError, match="specification.basis"):
        ReconstructedSpecification(result.canonical_bytes, snapshot, journal, [])


def test_export_retains_reviewed_negative_and_exact_accepted_content(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = reviewed(
        proposed(snapshot, content=relationship_content(snapshot, "does_not_apply")),
        snapshot,
    )
    result = build_reconstructed_specification(snapshot, journal)
    doc = result.to_dict()
    assert doc["package"] == snapshot.to_dict()["package"]
    for kind in ("interactions", "authorizations"):
        assert doc[kind][0]["content"] == snapshot.to_dict()[kind][0]["content"]
        assert (
            doc[kind][0]["revision_ref"] == snapshot.to_dict()[kind][0]["revision_ref"]
        )
    assert doc["relationships"][0]["content"]["applicability"] == "does_not_apply"
    assert doc["review_work"]["complete"] is True
    assert doc["unresolved_items"] == []
    assert (
        ReconstructedSpecification(
            canonical_json_bytes(doc), snapshot, journal, ()
        ).canonical_bytes
        == result.canonical_bytes
    )


@pytest.mark.parametrize(
    "mode", ["unexamined", "pending", "deferred", "rejected", "unresolved"]
)
def test_review_work_is_not_a_negative_or_permission_judgment(endpoint_contexts, mode):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = start_relationship_curation(snapshot)
    if mode != "unexamined":
        journal = proposed(
            snapshot, content=relationship_content(snapshot, "unresolved")
        )
    if mode in {"deferred", "rejected", "unresolved"}:
        journal = reviewed(
            journal,
            snapshot,
            {"deferred": "defer", "rejected": "reject", "unresolved": "accept"}[mode],
        )
    doc = build_reconstructed_specification(snapshot, journal).to_dict()
    assert len(doc["relationships"]) == (1 if mode == "unresolved" else 0)
    assert len(doc["unresolved_items"]) == (1 if mode == "unresolved" else 0)
    assert doc["review_work"]["complete"] == (mode == "unresolved")


def test_pending_endpoint_stays_current_but_accepted_replacement_excludes_stale_relation(
    endpoint_contexts,
):
    original = joint_snapshot(endpoint_contexts)
    journal = reviewed(proposed(original), original)
    frozen = journal.canonical_bytes
    (context, endpoint_journal), authorization = endpoint_contexts
    parent = curation_view(context, endpoint_journal).to_dict()["revisions"][0]
    replacement = deepcopy(parent["content"])
    replacement["operation"]["description"]["value"] = (
        "More precise synthetic operation."
    )
    endpoint_journal = change(
        context, endpoint_journal, [parent["revision_id"]], [replacement]
    )
    pending = joint_snapshot(((context, endpoint_journal), authorization))
    doc = build_reconstructed_specification(
        pending, journal, history=(original,)
    ).to_dict()
    assert (
        doc["interactions"][0]["content"]
        == original.to_dict()["interactions"][0]["content"]
    )
    assert len(doc["relationships"]) == 1
    assert not doc["review_work"]["complete"]
    child = endpoint_journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    endpoint_journal = decide(context, endpoint_journal, child)
    current = joint_snapshot(((context, endpoint_journal), authorization))
    doc = build_reconstructed_specification(
        current, journal, history=(original,)
    ).to_dict()
    assert (
        doc["interactions"][0]["content"]
        == current.to_dict()["interactions"][0]["content"]
    )
    assert (
        doc["interactions"][0]["content"]["operation"]["description"]["value"]
        == "More precise synthetic operation."
    )
    assert doc["relationships"] == []
    assert doc["review_work"]["stale_relationships"][0]["reasons"] == [
        "interaction_endpoint_superseded"
    ]
    assert doc["review_work"]["pairs"][0]["status"] == "unexamined"
    assert journal.canonical_bytes == frozen


@pytest.mark.parametrize(
    "mutation", ["content", "relation", "review", "extra", "basis"]
)
def test_rehashing_export_cannot_change_accepted_facts_or_review_accounting(
    endpoint_contexts, mutation
):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = reviewed(proposed(snapshot), snapshot)
    doc = build_reconstructed_specification(snapshot, journal).to_dict()
    if mutation == "content":
        doc["interactions"][0]["content"]["operation"]["description"]["value"] = (
            "Invented action."
        )
    elif mutation == "relation":
        doc["relationships"][0]["content"]["applicability"] = "does_not_apply"
    elif mutation == "review":
        doc["review_work"]["pairs"] = []
    elif mutation == "basis":
        doc["audit_basis"]["relationship_journal_ref"] = "forged"
    else:
        doc["permission_granted"] = True
    doc = identified(
        "reconstructed-specification",
        {k: v for k, v in doc.items() if k != "specification_id"},
        "specification_id",
    )
    with pytest.raises(CurationError, match="specification.input_binding"):
        ReconstructedSpecification(canonical_json_bytes(doc), snapshot, journal, ())
