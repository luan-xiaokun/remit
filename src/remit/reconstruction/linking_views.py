"""Canonical accepted endpoint adapters; internal curation stays on this side."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from types import MappingProxyType

from remit.reconstruction import native
from remit.reconstruction.curation import curation_view
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    identified,
)
from remit.reconstruction.snapshots import AcceptedSnapshot, read_accepted_snapshot
from remit.storage.serialization import canonical_json_bytes


def _view(snapshot, row):
    revision = row["revision"]
    kind = revision["kind"]
    context = snapshot.context
    basis = context.to_dict()
    record = revision["native_revision"]
    support = native.linking_support(
        kind,
        record,
        basis["native_input"],
        context.sources,
        revision["source_observations"],
    )
    records = {r["support_ref"]: r for r in support["records"]}
    for span in revision["source_spans"]:
        records[span["span_id"]] = {
            "support_ref": span["span_id"],
            "kind": "checked-source-span",
            "record": span,
        }
    return identified(
        "linking-view",
        {
            "schema": "reconstructed-spec-linking-view/1",
            "kind": kind,
            "revision_ref": revision["revision_id"],
            "native_revision_ref": record["revision_id"],
            "package_id": context.sources.package_id,
            "content": record["content"],
            "content_format": "interaction-v0.2-linking/1"
            if kind == "interaction"
            else "authorization-v0.1-linking/1",
            "acceptance": row["decision"],
            "source_spans": revision["source_spans"],
            "field_support": support["field_support"],
            "support_records": [records[k] for k in sorted(records)],
            "inherited_fields": revision["inherited_fields"],
        },
        "view_id",
    )


def _document(interactions, authorizations, allow_synthetic):
    if type(allow_synthetic) is not bool:
        raise CurationError("linking.synthetic")
    docs, checked = [], []
    for kind, snapshot in (
        ("interaction", interactions),
        ("authorization", authorizations),
    ):
        if type(snapshot) is not AcceptedSnapshot:
            raise CurationError("linking.accepted_snapshot")
        verified = read_accepted_snapshot(
            snapshot.to_dict(),
            context=snapshot.context,
            journal=snapshot.journal,
            allow_synthetic=allow_synthetic,
        )
        doc = verified.to_dict()
        if doc["kind"] != kind:
            raise CurationError("linking.endpoint_kind")
        docs.append(doc)
        checked.append(verified)
    if docs[0]["package"] != docs[1]["package"]:
        raise CurationError("linking.package_binding")
    return identified(
        "endpoint-snapshot",
        {
            "schema": "reconstructed-spec-endpoint-snapshot/1",
            "package": docs[0]["package"],
            "interactions": [_view(checked[0], r) for r in docs[0]["accepted"]],
            "authorizations": [_view(checked[1], r) for r in docs[1]["accepted"]],
            "upstream_snapshots": {d["kind"]: d["snapshot_id"] for d in docs},
            "acceptance_basis": {
                d["kind"]: {
                    "context_ref": s.context.context_id,
                    "journal_event_refs": [
                        e["event_id"] for e in s.journal.to_dict()["events"]
                    ],
                    "superseded_revision_refs": curation_view(
                        s.context, s.journal
                    ).to_dict()["superseded"],
                }
                for d, s in zip(docs, checked, strict=True)
            },
            "source_manifests": {
                d["kind"]: s.context.sources.to_dict()
                for d, s in zip(docs, checked, strict=True)
            },
            "synthetic": any(d["synthetic"] for d in docs),
        },
        "snapshot_id",
    )


@dataclass(frozen=True, slots=True)
class EndpointSnapshot(JsonRecord):
    """Immutable joint input with verified acceptance basis, not a global current pointer."""

    interactions: AcceptedSnapshot
    authorizations: AcceptedSnapshot
    allow_synthetic: bool = False
    _lookup: object = field(init=False, repr=False, compare=False)
    _support: object = field(init=False, repr=False, compare=False)
    _metadata: bytes = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        JsonRecord.__post_init__(self)
        expected = _document(
            self.interactions, self.authorizations, self.allow_synthetic
        )
        if canonical_json_bytes(expected) != self.canonical_bytes:
            raise CurationError("linking.snapshot_binding")
        lookup, support = {}, {}
        for kind, key in (
            ("interaction", "interactions"),
            ("authorization", "authorizations"),
        ):
            for row in expected[key]:
                ref = (kind, row["revision_ref"])
                lookup[ref] = canonical_json_bytes(row)
                support[ref] = frozenset(
                    r["support_ref"] for r in row["support_records"]
                )
        object.__setattr__(self, "_lookup", MappingProxyType(lookup))
        object.__setattr__(self, "_support", MappingProxyType(support))
        object.__setattr__(
            self,
            "_metadata",
            canonical_json_bytes(
                {
                    k: expected[k]
                    for k in ("snapshot_id", "package", "synthetic", "acceptance_basis")
                }
            ),
        )

    @property
    def snapshot_id(self):
        return json.loads(self._metadata)["snapshot_id"]

    @property
    def package_id(self):
        return json.loads(self._metadata)["package"]["package_id"]

    def resolve_accepted(self, kind, revision_ref):
        """Resolve an exact accepted view, never a successor or a draft."""
        if type(kind) is not str or type(revision_ref) is not str:
            raise CurationError("linking.lookup")
        key = {"interaction": "interactions", "authorization": "authorizations"}.get(
            kind
        )
        if key is None:
            return None
        raw = self._lookup.get((kind, revision_ref))
        return json.loads(raw) if raw is not None else None

    def supports(self, ref, authorization_ref, interaction_ref):
        """Check pair-bound support membership, not semantic sufficiency."""
        if any(
            type(value) is not str
            for value in (ref, authorization_ref, interaction_ref)
        ):
            raise CurationError("linking.lookup")
        authorization = self._support.get(("authorization", authorization_ref))
        interaction = self._support.get(("interaction", interaction_ref))
        return (
            authorization is not None
            and interaction is not None
            and (ref in authorization or ref in interaction)
        )

    def endpoint_currency(self, *, prior_snapshot, kind, revision_ref):
        """Compare exact accepted bases; unknown/forked histories are not supersession."""
        if type(prior_snapshot) is not EndpointSnapshot or kind not in (
            "interaction",
            "authorization",
        ):
            raise CurationError("linking.comparison_basis")
        prior, current = (
            json.loads(prior_snapshot._metadata),
            json.loads(self._metadata),
        )
        if (
            prior["package"] != current["package"]
            or prior["synthetic"] != current["synthetic"]
        ):
            raise CurationError("linking.comparison_basis")
        before, after = (
            prior["acceptance_basis"][kind],
            current["acceptance_basis"][kind],
        )
        events = before["journal_event_refs"]
        if (
            before["context_ref"] != after["context_ref"]
            or events != after["journal_event_refs"][: len(events)]
        ):
            raise CurationError("linking.comparison_history")
        original = prior_snapshot.resolve_accepted(kind, revision_ref)
        if original is None:
            raise CurationError("linking.comparison_endpoint")
        now = self.resolve_accepted(kind, revision_ref)
        if now is not None:
            if now != original:
                if {
                    k: v for k, v in now.items() if k not in {"acceptance", "view_id"}
                } == {
                    k: v
                    for k, v in original.items()
                    if k not in {"acceptance", "view_id"}
                }:
                    return "decision_changed"
                raise CurationError("linking.comparison_binding")
            return "current"
        if revision_ref in after["superseded_revision_refs"]:
            return "superseded"
        endpoint = self.interactions if kind == "interaction" else self.authorizations
        decision = (
            curation_view(endpoint.context, endpoint.journal)
            .to_dict()["decisions"]
            .get(revision_ref)
        )
        if (
            decision
            and decision["kind"] == "decision-correction"
            and decision["decision"] != "accept"
        ):
            return "acceptance_withdrawn"
        raise CurationError("linking.comparison_unavailable")


def build_endpoint_snapshot(*, interactions, authorizations, allow_synthetic=False):
    """Build the joint artifact from both exact, verified accepted snapshots."""
    doc = _document(interactions, authorizations, allow_synthetic)
    return EndpointSnapshot(
        canonical_json_bytes(doc), interactions, authorizations, allow_synthetic
    )


def read_endpoint_snapshot(
    document, *, interactions, authorizations, allow_synthetic=False
):
    """Rebuild from pinned upstream bases; a recalculated digest cannot confer acceptance."""
    return EndpointSnapshot(
        canonical_json_bytes(checked_json(document)),
        interactions,
        authorizations,
        allow_synthetic,
    )


__all__ = ["EndpointSnapshot", "build_endpoint_snapshot", "read_endpoint_snapshot"]
