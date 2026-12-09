"""Experimental proposal forms, not production contracts or semantic validators."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SourceRef(Form):
    source: str
    start_line: int = Field(ge=1, le=100000)
    end_line: int = Field(ge=1, le=100000)


class Clue(Form):
    kind: Literal[
        "call-site",
        "command-site",
        "argument-binding",
        "documentation-span",
        "step-proposal",
        "guard-structure",
    ]
    sources: list[SourceRef] = Field(min_length=1)
    reported_structure: str
    interpretation_proposal: str


class Discovery(Form):
    clues: list[Clue]
    limitations: list[str]


class Support(Form):
    observation_refs: list[str]
    rationale: str


class SemanticField(Form):
    presence: Literal["present", "absent", "inapplicable", "unchecked"]
    resolution: Literal["concrete", "symbolic", "ambiguous", "unknown"] | None
    value: str | list[str] | None
    value_role: list[
        Literal["fixed", "default", "example", "runtime_supplied", "derived", "unknown"]
    ]
    support: Support

    @model_validator(mode="after")
    def check_axes(self):
        if self.presence in {"absent", "inapplicable"}:
            if self.resolution is not None or self.value is not None or self.value_role:
                raise ValueError("valueless_presence")
        elif self.presence == "unchecked":
            if self.resolution != "unknown" or self.value is not None:
                raise ValueError("unchecked_value")
        elif self.resolution is None:
            raise ValueError("present_resolution")
        if len(set(self.value_role)) != len(self.value_role):
            raise ValueError("duplicate_role")
        if "unknown" in self.value_role and len(self.value_role) != 1:
            raise ValueError("unknown_role_mix")
        return self


class PerformerField(SemanticField):
    value: Literal["agent", "user", "invoked_tool", "external_party", "unknown"] | None


class DirectionField(SemanticField):
    value: Literal["outbound", "inbound", "local-only", "unknown"] | None


class PurposesField(SemanticField):
    value: (
        list[
            Literal[
                "payload",
                "authentication",
                "routing",
                "control",
                "configuration",
                "result",
            ]
        ]
        | None
    )


class ReferenceListField(SemanticField):
    value: list[str] | None


class Operation(Form):
    description: SemanticField
    performed_by: PerformerField
    action: SemanticField | None
    direction: SemanticField | None
    scope: SemanticField | None


class Counterpart(Form):
    local_id: str
    roles: SemanticField
    entity: SemanticField
    locator: SemanticField


class Site(Form):
    local_id: str
    kind: str
    observation_refs: list[str]
    support: Support


class Mediation(Form):
    intermediary: SemanticField
    counterpart_refs: list[str]
    support: Support


class Realization(Form):
    local_id: str
    form: SemanticField
    components: list[Site]
    segments: list[Site]
    entry: SemanticField
    counterpart_refs: ReferenceListField
    mediation: list[Mediation]
    protocol: SemanticField | None
    method: SemanticField | None


class Material(Form):
    local_id: str
    item: SemanticField
    identity_basis: SemanticField
    origin: SemanticField


class AtRef(Form):
    kind: Literal["component", "segment"]
    local_id: str


class Binding(Form):
    local_id: str
    material_ref: str
    realization_ref: str
    at_ref: AtRef
    direction: DirectionField
    purposes: PurposesField
    channel: SemanticField
    value: SemanticField
    counterpart_ref: str | None
    support: Support


class Qualifier(Form):
    subject: str
    description: str
    support: Support


class SourceRole(Form):
    observation_refs: list[str]
    role: Literal[
        "workflow-instruction",
        "implementation-code",
        "example",
        "tutorial",
        "documentation-mention",
    ]
    support: Support


class Relevance(Form):
    subject: str
    observation_refs: list[str]
    relation: Literal[
        "instructed",
        "implementation-supported",
        "example-only",
        "mentioned-only",
        "unknown",
    ]
    support: Support


class Context(Form):
    source_roles: list[SourceRole]
    behavioral_relevance: list[Relevance]
    qualifiers: list[Qualifier]


class RealizationRelation(Form):
    source_ref: str
    target_ref: str
    relation: Literal["alternative_to"]
    support: Support


class Candidate(Form):
    local_id: str
    grouping: Support
    operation: Operation
    counterparts: list[Counterpart]
    realizations: list[Realization]
    materials: list[Material]
    bindings: list[Binding]
    context: Context
    realization_relations: list[RealizationRelation]
    open_questions: list[str]


class InteractionRelation(Form):
    local_id: str
    source_ref: str
    target_ref: str
    relation: Literal["precedes", "depends_on", "alternative_to"]
    qualifiers: list[Qualifier]
    support: Support


class ObservationDisposition(Form):
    observation_refs: list[str]
    reason: Literal[
        "example-background",
        "user-only",
        "local-support",
        "unresolved-grouping",
        "outside-bounded-focus",
        "insufficient-evidence",
    ]
    rationale: str


class Reconstruction(Form):
    candidates: list[Candidate]
    relations: list[InteractionRelation]
    observation_dispositions: list[ObservationDisposition]
    open_questions: list[str]
