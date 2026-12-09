"""Canonical endpoint views through both actual curation adapters; synthetic only."""

import hashlib

import pytest

from remit.reconstruction.curation import curation_view, start_curation
from remit.reconstruction.linking_views import (
    build_endpoint_snapshot,
    read_endpoint_snapshot,
)
from remit.reconstruction.records import CurationError, identified
from remit.reconstruction.snapshots import build_accepted_snapshot
from tests.unit.test_reconstruction_curation import (
    decide,
)
from tests.unit.test_reconstruction_curation import (
    declaration as declaration,
)
from tests.unit.test_reconstruction_curation import (
    interaction_context as interaction_context,
)
from tests.unit.test_reconstruction_curation import (
    payload as payload,
)


@pytest.fixture
def endpoint_contexts(interaction_context, payload, declaration):
    context, journal = interaction_context
    raw = context.sources.source_bytes("SKILL.md")
    payload["package_ref"] = {"content_tree_id": context.sources.package_ref}
    payload["sources"][0].update(
        text=raw.decode(), sha256=hashlib.sha256(raw).hexdigest()
    )
    auth, auth_journal = start_curation(
        kind="authorization",
        sources=context.sources,
        native_input=payload,
        proposal={
            "declarations": [declaration],
            "unreconstructed_evidence": [],
            "open_questions": [],
        },
        producer={"kind": "synthetic-extractor"},
        synthetic=True,
    )
    for item in curation_view(context, journal).to_dict()["revisions"]:
        journal = decide(context, journal, item["revision_id"])
    for item in curation_view(auth, auth_journal).to_dict()["revisions"]:
        auth_journal = decide(auth, auth_journal, item["revision_id"])
    return (context, journal), (auth, auth_journal)


def joint_snapshot(endpoint_contexts):
    interaction, authorization = endpoint_contexts
    return build_endpoint_snapshot(
        interactions=build_accepted_snapshot(*interaction),
        authorizations=build_accepted_snapshot(*authorization),
        allow_synthetic=True,
    )


def test_joint_snapshot_binds_exact_accepted_revisions_and_preserves_semantics(
    endpoint_contexts,
):
    snapshot = joint_snapshot(endpoint_contexts)
    doc = snapshot.to_dict()
    assert len(doc["interactions"]) == 1
    assert len(doc["authorizations"]) == 1
    interaction, authorization = endpoint_contexts
    original = curation_view(*interaction).to_dict()["revisions"][0]
    view = doc["interactions"][0]
    assert view["revision_ref"] == original["revision_id"]
    assert view["content"] == original["native_revision"]["content"]
    assert view["source_spans"] == original["source_spans"]
    assert view["support_records"]
    assert doc["authorizations"][0]["content"]["authority"]["resolution"] == "unknown"
    restored = read_endpoint_snapshot(
        doc,
        interactions=build_accepted_snapshot(*interaction),
        authorizations=build_accepted_snapshot(*authorization),
        allow_synthetic=True,
    )
    assert restored.canonical_bytes == snapshot.canonical_bytes
    doc["interactions"][0]["content"].clear()
    assert snapshot.resolve_accepted("interaction", view["revision_ref"])["content"]


@pytest.mark.parametrize(
    "mutation", ["content", "support", "acceptance", "extra", "remove"]
)
def test_rehashed_snapshot_is_rejected_against_upstream_basis(
    endpoint_contexts, mutation
):
    snapshot = joint_snapshot(endpoint_contexts)
    doc = snapshot.to_dict()
    if mutation == "content":
        doc["interactions"][0]["content"] = {}
    elif mutation == "support":
        doc["interactions"][0]["support_records"] = []
    elif mutation == "acceptance":
        doc["authorizations"][0]["acceptance"]["reviewer"] = "not the reviewer"
    elif mutation == "remove":
        doc["interactions"] = []
    else:
        doc["accepted"] = True
    doc = identified(
        "endpoint-snapshot",
        {k: v for k, v in doc.items() if k != "snapshot_id"},
        "snapshot_id",
    )
    with pytest.raises(CurationError, match="snapshot_binding"):
        read_endpoint_snapshot(
            doc,
            interactions=build_accepted_snapshot(*endpoint_contexts[0]),
            authorizations=build_accepted_snapshot(*endpoint_contexts[1]),
            allow_synthetic=True,
        )


def test_synthetic_admission_and_wrong_kind_do_not_enter_real_snapshot(
    endpoint_contexts,
):
    first, second = [build_accepted_snapshot(*p) for p in endpoint_contexts]
    with pytest.raises(CurationError, match="synthetic"):
        build_endpoint_snapshot(interactions=first, authorizations=second)
    with pytest.raises(CurationError, match="endpoint_kind"):
        build_endpoint_snapshot(
            interactions=second, authorizations=first, allow_synthetic=True
        )


@pytest.mark.parametrize("kind", [None, {}, [], 42])
def test_malformed_lookup_kind_is_bounded(endpoint_contexts, kind):
    with pytest.raises(CurationError):
        joint_snapshot(endpoint_contexts).resolve_accepted(kind, "not-a-revision")
