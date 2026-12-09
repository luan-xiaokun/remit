"""Accepted native revisions read only against their exact source and review basis."""

from __future__ import annotations

from dataclasses import dataclass

from remit.reconstruction.curation import CurationContext, curation_view
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    identified,
)
from remit.storage.serialization import canonical_json_bytes


def _document(context, journal):
    view = curation_view(context, journal).to_dict()
    revisions = {r["revision_id"]: r for r in view["revisions"]}
    accepted = [
        {"revision": revisions[r], "decision": view["decisions"][r]}
        for r in view["current_accepted"]
    ]
    basis = context.to_dict()
    projection = {
        "schema": "reconstructed-spec-accepted-set/1",
        "kind": basis["kind"],
        "package_id": context.sources.package_id,
        "members": [
            {
                "revision_id": row["revision"]["revision_id"],
                "decision_id": row["decision"]["event_id"],
            }
            for row in accepted
        ],
        "synthetic": basis["synthetic"],
    }
    accepted_set = identified("accepted-set", projection, "accepted_set_id")
    # Pending content affects audit identity, not the current accepted endpoint
    # set. Future relationship freshness compares exact accepted endpoints.
    return identified(
        "accepted-snapshot",
        {
            "schema": "reconstructed-spec-accepted-snapshot/1",
            "kind": basis["kind"],
            "package": context.sources.to_dict()["package"],
            "source_set_id": context.sources.source_set_id,
            "context_id": context.context_id,
            "journal_id": view["journal_id"],
            "accepted_set_id": accepted_set["accepted_set_id"],
            "accepted": accepted,
            "pending_revision_refs": view["unreviewed"],
            "deferred_revision_refs": view["deferred"],
            "synthetic": basis["synthetic"],
        },
        "snapshot_id",
    )


@dataclass(frozen=True, slots=True)
class AcceptedSnapshot(JsonRecord):
    """Verified historical/current-for-that-journal snapshot, not a global current pointer."""

    context: CurationContext
    journal: JsonRecord

    def __post_init__(self):
        JsonRecord.__post_init__(self)
        if not isinstance(self.context, CurationContext) or not isinstance(
            self.journal, JsonRecord
        ):
            raise CurationError("snapshot.basis")
        expected = _document(self.context, self.journal)
        if canonical_json_bytes(expected) != self.canonical_bytes:
            raise CurationError("snapshot.input_binding")

    @property
    def snapshot_id(self):
        return self.to_dict()["snapshot_id"]

    @property
    def accepted_set_id(self):
        return self.to_dict()["accepted_set_id"]

    def resolve_accepted(self, kind, revision_ref):
        """Return that exact accepted revision or None; never substitute a successor."""
        doc = self.to_dict()
        if kind != doc["kind"]:
            return None
        return next(
            (
                row["revision"]
                for row in doc["accepted"]
                if row["revision"]["revision_id"] == revision_ref
            ),
            None,
        )


def build_accepted_snapshot(context, journal):
    """Build one endpoint kind; candidates/rejections/history remain in the journal."""
    data = _document(context, journal)
    journal_record = (
        journal
        if isinstance(journal, JsonRecord)
        else JsonRecord(canonical_json_bytes(checked_json(journal)))
    )
    return AcceptedSnapshot(canonical_json_bytes(data), context, journal_record)


def read_accepted_snapshot(document, *, context, journal, allow_synthetic=False):
    """Replay exact decisions, not just a supplied digest or accepted flag."""
    value = checked_json(document)
    journal_record = (
        journal
        if isinstance(journal, JsonRecord)
        else JsonRecord(canonical_json_bytes(checked_json(journal)))
    )
    result = AcceptedSnapshot(canonical_json_bytes(value), context, journal_record)
    if result.to_dict()["synthetic"] and allow_synthetic is not True:
        raise CurationError("snapshot.synthetic_not_human")
    return result


__all__ = ["AcceptedSnapshot", "build_accepted_snapshot", "read_accepted_snapshot"]
