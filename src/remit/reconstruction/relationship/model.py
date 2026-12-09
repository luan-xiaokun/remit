"""Thin targeting-content reader against canonical accepted endpoint views."""

from __future__ import annotations

import re

from remit.reconstruction.linking_views import EndpointSnapshot
from remit.reconstruction.records import (
    CurationError,
    JsonRecord,
    checked_json,
    closed,
    text,
)
from remit.storage.serialization import canonical_json_bytes

CONTENT_SCHEMA = "reconstructed-spec-relationship-content/1"
APPLICABILITY = frozenset({"applies", "does_not_apply", "unresolved"})


def _refs(value):
    if type(value) is not list or not 1 <= len(value) <= 32:
        raise CurationError("relationship.references")
    for ref in value:
        if type(ref) is not str or len(ref) > 2048:
            raise CurationError("relationship.reference")
    if len(set(value)) != len(value):
        raise CurationError("relationship.duplicate_reference")


def _resolve(content, pointer):
    if pointer == "":
        return
    if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
        raise CurationError("relationship.pointer")
    node = content
    for raw in pointer[1:].split("/"):
        key = raw.replace("~1", "/").replace("~0", "~")
        if type(node) is dict and key in node:
            node = node[key]
        elif (
            type(node) is list
            and re.fullmatch(r"0|[1-9][0-9]{0,5}", key)
            and int(key) < len(node)
        ):
            node = node[int(key)]
        else:
            raise CurationError("relationship.pointer")


def read_relationship_content(document, *, snapshot):
    """Check bindings and scope shape only; never evaluate targeting or satisfaction."""
    if type(snapshot) is not EndpointSnapshot:
        raise CurationError("relationship.endpoint_snapshot")
    doc = checked_json(document, limit=65_536)
    closed(
        doc,
        {
            "schema",
            "interaction_ref",
            "authorization_ref",
            "applicability",
            "target_scope",
            "support_refs",
            "rationale",
        },
    )
    if (
        doc["schema"] != CONTENT_SCHEMA
        or type(doc["applicability"]) is not str
        or doc["applicability"] not in APPLICABILITY
    ):
        raise CurationError("relationship.content")
    endpoints = {}
    for kind in ("interaction", "authorization"):
        ref = doc[kind + "_ref"]
        text(ref, 160)
        endpoints[kind] = snapshot.resolve_accepted(kind, ref)
        if endpoints[kind] is None:
            raise CurationError("relationship.endpoint_membership")
    scope = doc["target_scope"]
    closed(scope, {"interaction_refs", "constraints"})
    _refs(scope["interaction_refs"])
    for pointer in scope["interaction_refs"]:
        _resolve(endpoints["interaction"]["content"], pointer)
    if type(scope["constraints"]) is not list or len(scope["constraints"]) > 32:
        raise CurationError("relationship.constraints")
    seen = set()
    for constraint in scope["constraints"]:
        closed(constraint, {"subject_refs", "restriction", "basis_refs"})
        _refs(constraint["subject_refs"])
        _refs(constraint["basis_refs"])
        text(constraint["restriction"], 2048)
        if not set(constraint["subject_refs"]) <= set(scope["interaction_refs"]):
            raise CurationError("relationship.subject_reference")
        for ref in constraint["basis_refs"]:
            _resolve(endpoints["authorization"]["content"], ref)
        raw = canonical_json_bytes(constraint)
        if raw in seen:
            raise CurationError("relationship.duplicate_constraint")
        seen.add(raw)
    _refs(doc["support_refs"])
    for ref in doc["support_refs"]:
        if not snapshot.supports(ref, doc["authorization_ref"], doc["interaction_ref"]):
            raise CurationError("relationship.support_reference")
    text(doc["rationale"], 2048)
    return JsonRecord(canonical_json_bytes(doc))


__all__ = ["CONTENT_SCHEMA", "APPLICABILITY", "read_relationship_content"]
