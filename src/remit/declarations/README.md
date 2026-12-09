# Authorization Declarations

Isolated research prototype with experimental encoding. The
Authorization Declaration conceptual model v0.1
is user-frozen as of 2026-09-10; this does not freeze the Python/JSON form, prompt
or API, admit proposals, or enable a production route, interaction linkage or
policy solver. See the freeze record
and the historical experiment plan.

## Responsibilities

- `model.py`: compact proposal form; hashes and exact field/source anchor binding.
- `instructions.py`: single-response discovery and grounded filling, in English.
- `transport.py`: one official Responses call per case; fixed Sol xhigh, no tools,
  no retries, no stored response; retained request/native response/usage evidence.
- `tests/unit/test_declarations.py`: synthetic examples, mechanical mutations and
  transport replay.

The standalone `run.py` command line and the `curation.py` journal were removed
on 2026-10-10. Named runs (`python -m remit.reconstruction run ...`) call
`transport.py` and `model.py` directly, and human curation uses
[the common curation package](../reconstruction/README.md).

No production schema/catalog registration: these Python forms are an experiment
encoding, not public contract versions. Source text and provider responses remain
in ignored `outputs/`; no whole-package coverage claim follows from a selected
file manifest. Files are analyzed as data, never executed. The credential-shaped
preflight is deliberately narrow and does not classify all secrets.

## Form semantics

| Group | Minimal content | Important boundary |
| --- | --- | --- |
| Normative effect | grant, requirement, prohibition, constraint, waiver, revocation, delegation or unresolved; optional modality | A grant is not automatically a waiver; no automatic effect correctness. |
| Governed action | actor, action, scope | Actor is the specified business performer; no prior interaction required. |
| Authority | source-supported decision/approval/revocation authority | Do not assume user or sample owner without support. |
| Applicability | conditions and authority basis | Source-local applicability, not linking or computed precedence; authority basis is not operational rationale or provenance. |
| Decision protocol | sparse aspect/condition/consequence entries | Denial, silence, failed condition and failed platform gate remain separate. |
| Lifecycle | sparse start, duration, consumption, expiry, revocation facts | Every omitted aspect remains unchecked; never infer permanent validity. |
| Evidence/uncertainty | primary normative spans, field supports, source role, separate implementation evidence | A flag or identifier does not prove consent or normative satisfaction. |

Each fact has orthogonal presence/resolution axes, a concise value, support and
note. `unchecked` is not source absence; `inapplicable` needs positive source
support. `present/unknown` can preserve a source-supported unresolved value.
Producer-native text is retained separately. Mechanical anchor checks establish
that the referenced bytes/lines exist, **not** that they justify the interpretation.

Primary support grounds the effect and summary. Semantic fields cite their own
spans. The packaged `field_source_index` and hashed anchors mechanically bind
those references to the selected artifact identity. `unreconstructed_evidence`
retains important excluded/unresolved passages, not a complete source census.

### Human-adjudicated failure-aspect semantics

The adjudication guidance
records the user's 2026-09-10 field clarifications. These do not alter the
original run's prompt or add schema fields.

An unmet operational prerequisite or capability limitation is not, by itself,
an authorization-gate failure:

| Semantic category | Source-supported meaning | Counterexample / boundary |
| --- | --- | --- |
| Operational condition failure | An object/parameter is missing or an operational prerequisite is unmet. | An empty file listing is not proof that a permission gate rejected access; it can be a normal empty result. |
| Capability limitation | A channel/platform lacks a described capability. | Inability to play voice is not proof of a policy-based refusal. |
| Authorization-gate failure | The source identifies a permission/authorization/policy gate as blocking the action. | Unavailability alone does not establish this reason; platform refusal and user denial also remain distinct. |

Ask whether the reason concerns technical ability to proceed or normative
permission to proceed. This is a human semantic check. These category names are
not new enum members. For the two reviewed draft corrections, the existing
`condition-failure` and `exception` aspects retain the exact operational
condition and capability-driven fallback respectively. Do not infer that either
whole candidate is in Auth merely because the form can retain those details.
Both candidates still require separate scope/admission decisions.

### Authority basis versus rationale and source support

The user-approved U4b clarification asks what stated authorization arrangement,
delegation, policy or prior approval grounds the permission, restriction,
requirement or decision authority. It does not ask why an API is convenient,
why an implementation is sensible, or which source span supports an extraction.
Do not use "the Skill says so" to automatically populate authority_basis.

For the reviewed CH05 D1/D2/D3 examples, unread tracking, avoidance of repeated
processing, and ordered thread retrieval remain explanatory source evidence,
not authority basis. Missing authority basis remains unknown; it does not
disqualify an otherwise explicit prohibition/requirement. Conversely, clearing
the field does not establish that a workflow rule belongs to Auth.

## Local commands

The first-round consolidation
indexes current human journals and all 60 original candidate roots. It separates
human decisions from assistant recommendations and records U5 scope refinements:
user statements need not exercise authority; existing-resource choice and input
parameters are not automatically authorization; normative content and strength
remain distinct. The form and original extraction prompt are unchanged. The
consolidation is not a model freeze or a completed accepted dataset.

The first-round commands (`run.py prepare|run|replay|cards|review`) are
historical; use the code at a commit before 2026-10-10 to replay those roots.
Offline tests:

```sh
uv run pytest tests/unit/test_declarations.py -q
```

## First run status

The first six-case attempt stopped with GS01 incomplete at its output-token cap;
five completed cases have 60 unadmitted proposals. `replay` remains a full-batch
gate and is not claimed to pass for this root. Its retained `offline_audit.py`
audits the five completed members and the explicit incomplete member, and creates
worksheets only for completed cases. See the
first-run report.
