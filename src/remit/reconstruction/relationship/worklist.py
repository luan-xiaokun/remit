"""Explicit complete pairing; no retrieval, applicability inference or review authority."""

from __future__ import annotations

from remit.reconstruction.linking_views import EndpointSnapshot
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    identified,
)
from remit.storage.serialization import canonical_json_bytes

MAX_PAIRS = 10_000


def build_worklist(snapshot):
    """Enumerate every exact accepted pair or fail before allocating an oversized product."""
    if type(snapshot) is not EndpointSnapshot:
        raise CurationError("relationship.endpoint_snapshot")
    doc = snapshot.to_dict()
    if len(doc["interactions"]) * len(doc["authorizations"]) > MAX_PAIRS:
        raise CurationError("relationship.pair_limit")
    pairs = [
        identified(
            "link-pair",
            {
                "interaction_ref": i["revision_ref"],
                "authorization_ref": a["revision_ref"],
            },
            "pair_id",
        )
        for i in doc["interactions"]
        for a in doc["authorizations"]
    ]
    body = identified(
        "link-worklist",
        {
            "schema": "reconstructed-spec-link-worklist/1",
            "endpoint_snapshot_ref": snapshot.snapshot_id,
            "package_id": snapshot.package_id,
            "pairs": sorted(
                pairs, key=lambda p: (p["interaction_ref"], p["authorization_ref"])
            ),
        },
        "worklist_id",
    )
    return JsonRecord(canonical_json_bytes(body))


def read_worklist(document, *, snapshot):
    """Recompute the full universe; a omitted pair is not an implicit negative."""
    expected = build_worklist(snapshot)
    if canonical_json_bytes(checked_json(document)) != expected.canonical_bytes:
        raise CurationError("relationship.worklist_binding")
    return expected


__all__ = ["MAX_PAIRS", "build_worklist", "read_worklist"]
