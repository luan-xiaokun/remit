"""Explicit batch review preserves the exact sequential journal and human gate."""

from copy import deepcopy

import pytest

from remit.reconstruction.records import CurationError
from remit.reconstruction.relationship.curation import (
    apply_relationship_actions,
    relationship_view,
    start_relationship_curation,
)
from tests.unit.test_reconstruction_relationships import (
    declaration as declaration,
)
from tests.unit.test_reconstruction_relationships import (
    endpoint_contexts as endpoint_contexts,
)
from tests.unit.test_reconstruction_relationships import (
    interaction_context as interaction_context,
)
from tests.unit.test_reconstruction_relationships import (
    joint_snapshot,
    proposed,
    relationship_content,
    revision_action,
)
from tests.unit.test_reconstruction_relationships import (
    payload as payload,
)


def test_batch_decision_matches_sequential_journal(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    journal = proposed(snapshot)
    subject = relationship_view(journal, current_snapshot=snapshot).to_dict()[
        "revisions"
    ][0]["revision_id"]
    decision = dict(
        subject=subject,
        decision="accept",
        reviewer="human",
        reason="Approved exact revision.",
    )
    revision = revision_action(
        relationship_content(snapshot),
        author="synthetic assistant",
        author_kind="assistant",
        reason="Synthetic mechanics.",
    )
    expected = apply_relationship_actions(
        journal,
        snapshot=snapshot,
        actions=[{"kind": "decision", **decision}],
        human_confirmed=True,
    )
    batch = apply_relationship_actions(
        start_relationship_curation(snapshot),
        snapshot=snapshot,
        actions=[revision, {"kind": "decision", **decision}],
        human_confirmed=True,
    )
    assert batch.canonical_bytes == expected.canonical_bytes
    assert (
        relationship_view(journal, current_snapshot=snapshot).to_dict()[
            "accepted_relationships"
        ]
        == []
    )
    with pytest.raises(CurationError, match="final_decision"):
        apply_relationship_actions(
            journal,
            snapshot=snapshot,
            actions=[{"kind": "decision", **decision}] * 2,
            human_confirmed=True,
        )


def test_snapshot_lookup_returns_isolated_content(endpoint_contexts):
    snapshot = joint_snapshot(endpoint_contexts)
    row = snapshot.to_dict()["interactions"][0]
    found = snapshot.resolve_accepted("interaction", row["revision_ref"])
    original = deepcopy(found)
    found["content"].clear()
    assert snapshot.resolve_accepted("interaction", row["revision_ref"]) == original
