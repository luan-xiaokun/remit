"""Private, input-bound export of currently accepted static specification content."""

from __future__ import annotations

from dataclasses import dataclass

from remit.reconstruction.linking_views import EndpointSnapshot
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    identified,
)
from remit.reconstruction.relationship.curation import relationship_view
from remit.reconstruction.verification import verification_session
from remit.storage.serialization import canonical_json_bytes


def _document(snapshot, journal, history):
    if type(snapshot) is not EndpointSnapshot:
        raise CurationError("specification.snapshot")
    relations = relationship_view(
        journal, current_snapshot=snapshot, history=history
    ).to_dict()
    endpoints = snapshot.to_dict()
    accepted, unresolved, stale = [], [], []
    for row in relations["accepted_relationships"]:
        revision = row["revision"]
        if row["current_status"] == "stale":
            stale.append(
                {"revision_ref": revision["revision_id"], "reasons": row["reasons"]}
            )
            continue
        accepted.append(
            {
                "revision_ref": revision["revision_id"],
                "endpoint_snapshot_ref": revision["endpoint_snapshot_ref"],
                "content": revision["content"],
                "acceptance": row["decision"],
            }
        )
        if revision["content"]["applicability"] == "unresolved":
            unresolved.append(
                {
                    "kind": "reviewed-applicability",
                    "revision_ref": revision["revision_id"],
                }
            )
    pending = {}
    for kind in ("interactions", "authorizations"):
        basis = getattr(snapshot, kind).to_dict()
        pending[kind] = {
            "pending_revision_refs": basis["pending_revision_refs"],
            "deferred_revision_refs": basis["deferred_revision_refs"],
        }
    complete = (
        not stale
        and all(not refs for item in pending.values() for refs in item.values())
        and all(p["status"] == "reviewed" for p in relations["worklist"])
    )
    return identified(
        "reconstructed-specification",
        {
            "schema": "reconstructed-specification/1",
            "package": endpoints["package"],
            "synthetic": endpoints["synthetic"],
            "interpretation": "Static Skill specification; applicability is relevance, not permission or satisfaction. Normative consequences remain in the full Authorization content. Review completeness covers this pinned worklist, not source discovery completeness.",
            **{
                kind: [
                    {
                        "kind": row["kind"],
                        "revision_ref": row["revision_ref"],
                        "content_format": row["content_format"],
                        "content": row["content"],
                        "acceptance": row["acceptance"],
                        "audit_view_ref": row["view_id"],
                        "source_spans": row["source_spans"],
                        "field_support": row["field_support"],
                    }
                    for row in endpoints[kind]
                ]
                for kind in ("interactions", "authorizations")
            },
            "relationships": accepted,
            "unresolved_items": unresolved,
            "review_work": {
                "complete": complete,
                "endpoints": pending,
                "pairs": relations["worklist"],
                "stale_relationships": stale,
            },
            "audit_basis": {
                "endpoint_snapshot_ref": snapshot.snapshot_id,
                "relationship_journal_ref": relations["journal_ref"],
                "relationship_view_ref": relations["view_id"],
                "history_snapshot_refs": sorted({item.snapshot_id for item in history}),
                "source_manifests": endpoints["source_manifests"],
            },
        },
        "specification_id",
    )


@dataclass(frozen=True, slots=True)
class ReconstructedSpecification(JsonRecord):
    """Current accepted contents; audit history stays in the immutable dependencies."""

    snapshot: EndpointSnapshot
    journal: JsonRecord
    history: tuple[EndpointSnapshot, ...]

    def __post_init__(self):
        JsonRecord.__post_init__(self)
        if type(self.journal) is not JsonRecord or type(self.history) is not tuple:
            raise CurationError("specification.basis")
        if (
            canonical_json_bytes(_document(self.snapshot, self.journal, self.history))
            != self.canonical_bytes
        ):
            raise CurationError("specification.input_binding")


@verification_session
def build_reconstructed_specification(snapshot, journal, *, history=()):
    """Export accepted revisions, retaining explicit negative and unresolved judgments."""
    document = _document(snapshot, journal, history)
    record = (
        journal
        if isinstance(journal, JsonRecord)
        else JsonRecord(canonical_json_bytes(checked_json(journal)))
    )
    return ReconstructedSpecification(
        canonical_json_bytes(document), snapshot, record, tuple(history)
    )


__all__ = [
    "ReconstructedSpecification",
    "build_reconstructed_specification",
]
