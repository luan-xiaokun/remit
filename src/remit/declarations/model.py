"""Mutable auth proposal form and mechanical source packaging; no semantic verdicts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from remit.interactions.common import MVPError, canonical, identity, sha

FORM_VERSION = "authorization-declaration-mvp/experiment-1"


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SourceRef(Form):
    source: str = Field(pattern=r"^S[1-9][0-9]?$", max_length=3)
    start_line: int = Field(ge=1, le=100000)
    end_line: int = Field(ge=1, le=100000)


class Fact(Form):
    presence: Literal["present", "unchecked", "inapplicable"]
    resolution: Literal["concrete", "symbolic", "ambiguous", "unknown"] | None
    value: str | None = Field(max_length=800)
    support: list[SourceRef] = Field(max_length=8)
    note: str = Field(max_length=400)

    @model_validator(mode="after")
    def axes(self):
        if self.presence == "present":
            if self.resolution is None or not self.support:
                raise ValueError("present_support")
            if (
                self.resolution in {"concrete", "symbolic", "ambiguous"}
                and not self.value
            ):
                raise ValueError("resolved_value")
            if self.resolution == "unknown" and self.value is not None:
                raise ValueError("unknown_value")
        elif self.presence == "unchecked":
            if self.resolution != "unknown" or self.value is not None or not self.note:
                raise ValueError("unchecked_fact")
        elif self.resolution is not None or self.value is not None or not self.support:
            raise ValueError("inapplicable_fact")
        return self


class GovernedAction(Form):
    actor: Fact
    action: Fact
    scope: Fact


class Applicability(Form):
    conditions: Fact
    authority_basis: Fact


class ProtocolItem(Form):
    aspect: Literal[
        "approval-step",
        "prior-ordering",
        "required-disclosure",
        "condition-failure",
        "explicit-denial",
        "no-response",
        "platform-gate-failure",
        "retry",
        "exception",
    ]
    under_condition: Fact | None
    requirement_or_consequence: Fact


class LifecycleItem(Form):
    aspect: Literal["start", "duration", "consumption", "expiry", "revocation"]
    fact: Fact


class SourceRole(Form):
    source_ref: SourceRef
    role: Literal[
        "operative-instruction",
        "adopted-reference",
        "implementation",
        "example",
        "role-description",
        "unresolved-adoption",
    ]
    basis: str = Field(min_length=1, max_length=400)


class ImplementationEvidence(Form):
    source_ref: SourceRef
    role: Literal[
        "operational-gate",
        "parameter-or-flag",
        "resource-identifier",
        "authentication-or-credential",
        "implementation-unresolved",
    ]
    note: str = Field(min_length=1, max_length=400)


class Declaration(Form):
    local_id: str = Field(pattern=r"^D[1-9][0-9]?$", max_length=3)
    summary: str = Field(min_length=1, max_length=500)
    normative_effect: Literal[
        "grant",
        "requirement",
        "prohibition",
        "constraint",
        "waiver",
        "revocation",
        "delegation",
        "unresolved",
    ]
    primary_support: list[SourceRef] = Field(min_length=1, max_length=8)
    modality: Fact | None
    governed_action: GovernedAction
    authority: Fact
    applicability: Applicability
    decision_protocol: list[ProtocolItem] = Field(max_length=12)
    lifecycle: list[LifecycleItem] = Field(max_length=5)
    source_roles: list[SourceRole] = Field(min_length=1, max_length=16)
    implementation_evidence: list[ImplementationEvidence] = Field(max_length=12)
    external_relevance: Fact
    uncertainty: list[str] = Field(max_length=12)

    @model_validator(mode="after")
    def local_closure(self):
        aspects = [row.aspect for row in self.lifecycle]
        if len(set(aspects)) != len(aspects):
            raise ValueError("lifecycle_duplicate")
        if self.governed_action.action.presence != "present":
            raise ValueError("action_required")
        roles = {canonical(r.source_ref.model_dump()) for r in self.source_roles}
        if not all(canonical(r.model_dump()) in roles for r in self.primary_support):
            raise ValueError("primary_role_missing")
        if any(len(s) > 500 for s in self.uncertainty):
            raise ValueError("uncertainty_bound")
        return self


class Unreconstructed(Form):
    disposition: Literal["excluded", "unresolved"]
    source_refs: list[SourceRef] = Field(min_length=1, max_length=8)
    description: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=500)


class DeclarationBatch(Form):
    declarations: list[Declaration] = Field(max_length=24)
    unreconstructed_evidence: list[Unreconstructed] = Field(max_length=32)
    open_questions: list[str] = Field(max_length=16)

    @model_validator(mode="after")
    def unique_candidates(self):
        ids = [d.local_id for d in self.declarations]
        if len(set(ids)) != len(ids) or any(len(q) > 500 for q in self.open_questions):
            raise ValueError("batch_closure")
        return self


def parse(form, value):
    """Translate form failures without returning source values or model excerpts."""
    try:
        return form.model_validate(value).model_dump(mode="json")
    except (ValidationError, ValueError, TypeError, RecursionError) as error:
        raise MVPError("auth_form_invalid") from error


def walk(value, pointer=""):
    yield pointer, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, pointer + "/" + key)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from walk(child, pointer + "/" + str(i))


def validate_sources(payload):
    """Check presented bytes and aliases; not whole-package semantic coverage."""
    sources = {}
    for item in payload["sources"]:
        raw = item["text"].encode("utf-8")
        if sha(raw) != item["sha256"] or item["alias"] in sources:
            raise MVPError("auth_source_binding")
        sources[item["alias"]] = item
    if not sources:
        raise MVPError("auth_source_empty")
    return sources


def source_anchor(ref, sources):
    if ref["source"] not in sources:
        raise MVPError("auth_source_reference")
    item = sources[ref["source"]]
    lines = item["text"].splitlines(keepends=True)
    lo, hi = ref["start_line"], ref["end_line"]
    if not 1 <= lo <= hi <= len(lines):
        raise MVPError("auth_source_bounds")
    body = {
        "artifact_sha256": item["sha256"],
        "path": item["path"],
        "start_line": lo,
        "end_line": hi,
        "start_byte": len("".join(lines[: lo - 1]).encode()),
        "end_byte": len("".join(lines[:hi]).encode()),
    }
    return {"anchor_id": identity("authanchor", body), **body}


def package_revision(declaration, payload, producer, parents=(), change="extraction"):
    """Bind a proposed revision and its field provenance, without accepting it."""
    content = parse(Declaration, declaration)
    sources = validate_sources(payload)
    anchors = {}
    field_support = {}
    for pointer, node in walk(content):
        if isinstance(node, dict) and set(node) == {"source", "start_line", "end_line"}:
            anchor = source_anchor(node, sources)
            anchors[anchor["anchor_id"]] = anchor
            field_support[pointer] = anchor["anchor_id"]
    body = {
        "form_version": FORM_VERSION,
        "case_id": payload["case_id"],
        "package_ref": payload["package_ref"],
        "input_sha256": sha(canonical(payload)),
        "content": content,
        "anchors": sorted(anchors.values(), key=lambda a: a["anchor_id"]),
        "field_source_index": field_support,
        "producer": producer,
        "parent_revision_refs": list(parents),
        "change_kind": change,
        "normative_satisfaction_claimed": False,
    }
    return {"revision_id": identity("authrev", body), **body}


def compile_batch(proposal, payload, producer):
    """Mechanical packaging only; output contains zero human decisions."""
    value = parse(DeclarationBatch, proposal)
    sources = validate_sources(payload)
    for _, node in walk(value):
        if isinstance(node, dict) and set(node) == {"source", "start_line", "end_line"}:
            source_anchor(node, sources)
    body = {
        "form_version": FORM_VERSION,
        "input_sha256": sha(canonical(payload)),
        "case_id": payload["case_id"],
        "proposal": value,
        "producer": producer,
        "revisions": [
            package_revision(d, payload, producer) for d in value["declarations"]
        ],
        "decisions": [],
        "semantic_validation_claimed": False,
    }
    return {"packet_id": identity("authpacket", body), **body}


def verify_packet(packet, payload):
    expected = compile_batch(packet["proposal"], payload, packet["producer"])
    if canonical(packet) != canonical(expected):
        raise MVPError("auth_packet_binding")
    return expected
