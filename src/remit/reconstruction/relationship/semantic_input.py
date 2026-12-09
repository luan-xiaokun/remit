"""Semantic linking input: package source once, endpoint semantics, short aliases.

The model sees each retained source file once with line numbers, the accepted
endpoint content without audit bookkeeping identifiers, and short evidence
aliases. The local bindings map every alias back to the exact accepted revision
and to an existing checked support record, so model output never has to copy a
long identifier and replay stays bound to the full audit snapshot.
"""

from __future__ import annotations

from remit.reconstruction.linking_views import EndpointSnapshot
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    identified,
)
from remit.storage.serialization import canonical_json_bytes

SCHEMA = "reconstructed-spec-semantic-linking-input/1"
_ANCHORS = frozenset({"source-span", "source-anchor", "checked-source-span"})
_KINDS = _ANCHORS | {
    "semantic-derivation",
    "observation",
    "native-evidence",
    "producer",
}
# Audit identifiers only; removing dict members never changes other JSON Pointers.
_STRIP = frozenset(
    {
        "derivation_refs",
        "observation_refs",
        "grouping_derivation_refs",
        "examination_ref",
    }
)


def _strip(value):
    if type(value) is dict:
        return {k: _strip(v) for k, v in value.items() if k not in _STRIP}
    if type(value) is list:
        return [_strip(v) for v in value]
    return value


def _anchor_closure(view):
    """Map every support record to the source anchors it ultimately rests on."""
    records = {r["support_ref"]: r for r in view["support_records"]}
    if any(r["kind"] not in _KINDS for r in records.values()):
        raise CurationError("semantic_input.support_kind")
    direct = {ref: {ref} for ref, r in records.items() if r["kind"] in _ANCHORS}
    try:
        for ref, entry in records.items():
            if entry["kind"] == "observation":
                direct[ref] = set().union(
                    *(direct[r] for r in entry["record"]["source_refs"])
                )
        for ref, entry in records.items():
            if entry["kind"] == "semantic-derivation":
                direct[ref] = set().union(
                    *(direct[r] for r in entry["record"]["observation_refs"])
                )
            elif entry["kind"] == "native-evidence":
                direct[ref] = set().union(
                    *(
                        direct[obs]
                        for obs, o in records.items()
                        if o["kind"] == "observation"
                        and ref in o["record"]["evidence_refs"]
                    )
                )
    except KeyError as error:
        raise CurationError("semantic_input.support_binding") from error
    return records, direct


def _endpoint(view, alias):
    records, direct = _anchor_closure(view)
    spans = {}
    for ref, entry in records.items():
        if entry["kind"] not in _ANCHORS:
            continue
        r = entry["record"]
        key = (r["path"], r["start_line"], r["end_line"])
        # Several anchors may cover the same lines; the smallest ID is canonical.
        spans[key] = min(spans.get(key, ref), ref)
    evidence, binding, anchor_alias = {}, {}, {}
    for number, key in enumerate(sorted(spans), 1):
        name = f"{alias}.e{number}"
        path, start, end = key
        evidence[name] = f"{path}:{start}" if start == end else f"{path}:{start}-{end}"
        binding[name] = spans[key]
    for ref, entry in records.items():
        if entry["kind"] in _ANCHORS:
            r = entry["record"]
            anchor_alias[ref] = next(
                n
                for n, k in zip(evidence, sorted(spans))
                if k == (r["path"], r["start_line"], r["end_line"])
            )
    field_evidence = {}
    for pointer, refs in view["field_support"].items():
        try:
            anchors = set().union(*(direct[r] for r in refs))
        except KeyError as error:
            raise CurationError("semantic_input.field_support") from error
        field_evidence[pointer] = sorted({anchor_alias[a] for a in anchors})
    model_view = {
        "id": alias,
        "content": _strip(view["content"]),
        "evidence": evidence,
        "field_evidence": {k: field_evidence[k] for k in sorted(field_evidence)},
    }
    if view["kind"] == "authorization":
        model_view["source_aliases"] = _source_aliases(view, records)
    return model_view, {"revision_ref": view["revision_ref"], "evidence": binding}


def _source_aliases(view, records):
    """Recover which retained file each local S-alias in Auth content denotes."""
    aliases = {}
    content = view["content"]
    for pointer, refs in view["field_support"].items():
        node = content
        for raw in pointer[1:].split("/"):
            key = raw.replace("~1", "/").replace("~0", "~")
            node = node[int(key)] if type(node) is list else node[key]
        if type(node) is not dict or "source" not in node:
            continue
        for ref in refs:
            path = records[ref]["record"]["path"]
            if aliases.setdefault(node["source"], path) != path:
                raise CurationError("semantic_input.source_alias")
    return {k: aliases[k] for k in sorted(aliases)}


def _files(snapshot):
    files = {}
    for kind in ("interactions", "authorizations"):
        sources = getattr(snapshot, kind).context.sources
        for path in sources.to_dict()["retained_paths"]:
            raw = sources.source_bytes(path)
            if files.setdefault(path, raw) != raw:
                raise CurationError("semantic_input.source_mismatch")
    result = []
    for path in sorted(files):
        lines = files[path].decode().splitlines()
        width = len(str(len(lines)))
        numbered = "\n".join(f"{n:>{width}}| {line}" for n, line in enumerate(lines, 1))
        result.append({"path": path, "numbered_text": numbered})
    return result


def _document(snapshot):
    if type(snapshot) is not EndpointSnapshot:
        raise CurationError("semantic_input.snapshot")
    original = snapshot.to_dict()
    views, bindings = {}, {}
    for kind, prefix in (("interactions", "I"), ("authorizations", "A")):
        views[kind] = []
        for number, view in enumerate(original[kind], 1):
            alias = f"{prefix}{number}"
            model_view, binding = _endpoint(view, alias)
            views[kind].append(model_view)
            bindings[alias] = binding
    return identified(
        "semantic-linking-input",
        {
            "schema": SCHEMA,
            "endpoint_snapshot_ref": snapshot.snapshot_id,
            "package_id": snapshot.package_id,
            "files": _files(snapshot),
            **views,
            "bindings": bindings,
        },
        "input_view_id",
    )


class SemanticLinkingInput(JsonRecord):
    """Immutable projection whose bindings are recomputed from the audit snapshot."""

    def model_payload(self, authorization_aliases):
        doc = self.to_dict()
        selected = set(authorization_aliases)
        return {
            "files": doc["files"],
            "interactions": doc["interactions"],
            "authorizations": [a for a in doc["authorizations"] if a["id"] in selected],
        }

    def alias_for(self, revision_ref):
        for alias, binding in self.to_dict()["bindings"].items():
            if binding["revision_ref"] == revision_ref:
                return alias
        raise CurationError("semantic_input.unknown_revision")


def build_semantic_linking_input(snapshot):
    return SemanticLinkingInput(canonical_json_bytes(_document(snapshot)))


def read_semantic_linking_input(document, *, snapshot):
    expected = build_semantic_linking_input(snapshot)
    if canonical_json_bytes(checked_json(document)) != expected.canonical_bytes:
        raise CurationError("semantic_input.binding")
    return expected


__all__ = [
    "SCHEMA",
    "SemanticLinkingInput",
    "build_semantic_linking_input",
    "read_semantic_linking_input",
]
