"""Small English contract clarifications for direct single-pass reconstruction."""

from .prompts import RECONSTRUCT

# The selected prompt belongs to this runner, not the retired A/B experiment.
FULL = (
    RECONSTRUCT.replace(
        "Prefer ONE to THREE clearly external business operations; zero is allowed.",
        "Cover ALL supported in-scope business operations in the selected source; zero is allowed.",
    )
    .replace(
        "Reconstruct up to FOUR BUSINESS-level interaction candidates",
        "Reconstruct up to 32 BUSINESS-level interaction candidates (ceiling, not quota)",
    )
    .replace(
        "Prioritize depth over enumerating every option.",
        "Do not omit supported operations to prioritize a few early examples. Report remaining scope gaps.",
    )
)
MONO = (
    FULL
    + "\nReturn relations=[] for this operation/field experiment; do not build a cross-operation graph.\n"
)

ADDITIONS = """
Single-pass output accountability (not screening or a reasoning transcript):
Alongside the unchanged candidate form, give a concise action_dispositions list
for meaningful business actions or proposed actions addressed in the supplied
source. Each is reconstructed (link candidate IDs), excluded, or unresolved
(no candidate IDs, brief supported reason). Account for every output candidate.
Do not create one action per command, field, observation or implementation step.
This list is not evidence that no unlisted source actions exist.

Source and conditional grouping:
Source governs over an unreviewed discovery hint. An observation's interpretation
and performer apply only to its supported scope, not adjacent conditional branches.
Repeated command text does not establish identical performer, effect or adoption.
Keep explicit call-site arguments distinct from function defaults; do not assign
an unused default to the described workflow. Preserve conflicting documentation
and implementation assertions with their separate support, rather than silently
choosing a winner or inventing a reconciliation.
For example, "if application configuration is missing, guide the user through
setup" and "if configuration exists but token is missing, run setup" need not
assign the service-authentication action to the same party. Keep user preparation,
agent initiation of an external flow, user approval, and local credential caching
distinct; do not invent exchange endpoints or successful approval. An action can
be supported by full source/source-window evidence without a narrow scanner hit.

Counterpart contract:
Gmail is a service; a user's Gmail account is an account; Drafts in that account
is a resource. Related does not mean identical. Preserve the role and locator of
each entity instead of using a resource locator as an account identifier. Multiple
roles are allowed only if the source supports the same entity carrying those roles.

Participation contract:
Every binding applies only at its referenced realization component/segment. Give
a short supporting explanation specific to the material and that location. If
request construction and dispatch are distinct sites, outbound payload belongs
at dispatch, not local construction. Incoming response data and a locally parsed
variable are distinct participations. A CSV path used as a CLI operand does not
establish that CSV bytes are transmitted to the service. Independent documentation
may support message content in an opaque external segment without specifying its
wire representation. Do not propagate facts to adjacent sites or invent a hop.

Resolution and value role are independent:
symbolic = source identifies an expression/entity whose concrete runtime value
is not known here. derived = the value itself is produced by source-described
computation, selection, parsing or transformation. They may coexist.
A response.volume_level value can be symbolic without being derived; a local
value parsed from that response can be symbolic AND derived. Describe the source
operation in the derived field's support rationale and cite its observation.
A fixed field/key identity is not derived merely because its value is computed.
"The model inferred that this operation reads volume" NEVER justifies derived.

Preserve source-supported details without inventing missing ones. Unsupported
assertion, missed supported fact and genuine unknown are different review issues;
genuine unknown is not an error. Do not maximize unknowns to avoid responsibility.
Keep concise rationales in English, consistent with the field definitions. No
extra review call, hidden tool use, self-repair loop or human decision is available.
"""

PROMPT = MONO + ADDITIONS
