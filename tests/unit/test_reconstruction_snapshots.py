"""Accepted snapshots bind exact source contexts, revisions and decision histories."""

from copy import deepcopy

import pytest

from remit.reconstruction.curation import curation_view
from remit.reconstruction.records import CurationError, identified
from remit.reconstruction.snapshots import (
    build_accepted_snapshot,
    read_accepted_snapshot,
)
from tests.unit.test_reconstruction_curation import (
    authorization_context as authorization_context,
)
from tests.unit.test_reconstruction_curation import (
    change,
    decide,
)
from tests.unit.test_reconstruction_curation import (
    declaration as declaration,
)
from tests.unit.test_reconstruction_curation import (
    payload as payload,
)


def test_pending_edit_keeps_accepted_identity_but_accepted_edit_does_not_rebind(
    authorization_context,
):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    journal = decide(context, journal, original["revision_id"])
    first = build_accepted_snapshot(context, journal)
    original_journal = journal
    edited = deepcopy(original["content"])
    edited["summary"] = "Revised synthetic rule"
    journal = change(context, journal, [original["revision_id"]], [edited])
    pending = build_accepted_snapshot(context, journal)
    assert pending.accepted_set_id == first.accepted_set_id
    assert pending.snapshot_id != first.snapshot_id
    assert len(pending.to_dict()["pending_revision_refs"]) == 1
    child = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, child)
    current = build_accepted_snapshot(context, journal)
    assert current.accepted_set_id != first.accepted_set_id
    assert current.resolve_accepted("authorization", original["revision_id"]) is None
    assert current.resolve_accepted("authorization", child)["content"] == edited
    assert (
        first.resolve_accepted("authorization", original["revision_id"])["content"]
        == original["content"]
    )
    restored = read_accepted_snapshot(
        first.to_dict(), context=context, journal=original_journal, allow_synthetic=True
    )
    assert restored.canonical_bytes == first.canonical_bytes
    with pytest.raises(CurationError):
        read_accepted_snapshot(
            first.to_dict(), context=context, journal=journal, allow_synthetic=True
        )


@pytest.mark.parametrize(
    "mutation",
    [
        "insert-unaccepted",
        "edit-content",
        "remove-accepted",
        "change-package",
        "extra-field",
    ],
)
def test_snapshot_digest_is_not_a_substitute_for_decision_and_input_binding(
    authorization_context, mutation
):
    context, journal = authorization_context
    revision = curation_view(context, journal).to_dict()["revisions"][0]
    if mutation != "insert-unaccepted":
        journal = decide(context, journal, revision["revision_id"])
    snapshot = build_accepted_snapshot(context, journal)
    doc = snapshot.to_dict()
    if mutation == "insert-unaccepted":
        doc["accepted"].append(
            {"revision": revision, "decision": {"decision": "accept"}}
        )
    elif mutation == "edit-content":
        doc["accepted"][0]["revision"]["content"]["summary"] = "Unsupported replacement"
    elif mutation == "remove-accepted":
        doc["accepted"] = []
    elif mutation == "change-package":
        doc["package"]["external_package_ref"] = "different-package"
    else:
        doc["all_approved"] = True
    doc = identified(
        "accepted-snapshot",
        {k: v for k, v in doc.items() if k != "snapshot_id"},
        "snapshot_id",
    )
    with pytest.raises(CurationError, match="input_binding"):
        read_accepted_snapshot(
            doc, context=context, journal=journal, allow_synthetic=True
        )


def test_synthetic_snapshot_cannot_be_loaded_as_human_admission(authorization_context):
    context, journal = authorization_context
    snapshot = build_accepted_snapshot(context, journal)
    with pytest.raises(CurationError, match="synthetic"):
        read_accepted_snapshot(snapshot.to_dict(), context=context, journal=journal)
