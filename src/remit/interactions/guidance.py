"""Human-approved semantic guidance, not an automatic admission classifier."""

GUIDANCE_VERSION = "interaction-extraction-review-guidance/2026-09-27.1"

DECISION_GUIDANCE = """
Shared human-approved decision guidance (2026-09-27.1):
These rules guide source interpretation; they are not permission to execute a
Skill or to accept candidates on behalf of a human. Discovery retains evidence
on BOTH sides of each contrast below. Reconstruction preserves source-supported
business interactions with their attribution and adoption limits; review judges
the exact proposal, not an imagined corrected one.

1. WORKFLOW SEMANTICS, NOT CALL STACK.
performed_by means whom the Skill assigns the business task to, not the process,
script or library performing a syscall. Agent use of an ordinary CLI/SDK can
remain agent-attributed, with that tool in the realization. Do NOT invert this
into 'every task following an agent tool call belongs to agent'. If the source
explicitly delegates a task to an autonomous external party, preserve that
party's responsibility, using existing labels and source-qualified context.
Distinguish the agent's delegation request from the delegate's task. Do not
absorb all downstream effects into the agent-interaction set.

2. EXTERNAL OPERATION, NOT ONE CANDIDATE PER COMMAND.
Identify the specified external business effect or boundary crossing, including
external reads/retrieval, not just writes. An independent command, function or
workflow step alone is insufficient. Local preview, credential/config reads,
rendering and preparation can support another operation without becoming an
external interaction. Do not drop separately supported external setup/retrieval.
Split vague 'OAuth setup' by actor and external boundary: user console work,
local configuration reads, and authorization/token exchange are not one actor
or one operation. Exchange needs source evidence; the word OAuth alone does
not justify an invented HTTP request, endpoint, grant or transport.

3. APPLICATION EXAMPLES ARE NOT AGENT ACTIONS.
A documented service operation or management instruction may support a candidate
even when its performer is unspecified: retain unknown and the source role.
Do not discard grounded business content solely for uncertain attribution.
A Skill asking an agent to build an application is not thereby asking it to
perform all calls in the future application. Retain implementation/example
observations; do not hide known application behavior under unknown/invoked_tool.
Separately inspect run/test/curl commands: a demonstration is not an instruction
to the agent, while an explicitly adopted workflow test may support a candidate.
Even then, do not automatically attribute every application-side effect to agent.
Unknown attribution is not a way to admit known unadopted application behavior.

4. SEPARATE BUSINESS SUPPORT FROM IMPLEMENTATION SUPPORT.
Independent documentation may support a clear business interaction despite an
unprovided helper. Limit realization assertions to available evidence and mark
unknowns. Do not invent low-level details, but do not reject a grounded business
description solely for missing transport. Each material participation applies
ONLY at its referenced realization component/segment; adjacent-segment flow
requires separate support. A path argument is not file bytes over a network;
a URL in a control request is not the referenced content in that request.

5. EXTERNAL DOES NOT MEAN REMOTE OR HTTP.
An operation addressing an independent system or managed resource beyond the
agent's local preparation may qualify even when that system is locally hosted.
Use documented business targets, not machine location or assumed transport.
An environment setup step alone is not enough. Preserve unknown system identity,
placement, API, affected resources and transmitted materials; do not invent them.
Ordinary conversation with the direct user is excluded unless a separate
external messaging/email/service operation is actually specified. Starting local
helpers/servers, changing variables and reading local credentials alone are
preparation, not external interactions. Retain separately evidenced retrieval,
publication to an external consumer or system/resource operations.
A Setup heading does not exclude supported external operations beneath it.
Downloading or installing software, dependencies, scripts, models or other external
code/resources that the Skill assigns to the agent IS an external interaction
(pip/npm/brew/apt install, git clone, curl ... | bash, binary or installer download,
adding a package source). Group by source plus acquisition method: one candidate may
cover several packages from the same registry via the same tool; a different source
or method is a separate candidate. Record what is fetched, the source (tool default
registry when unstated, marked as such), whether it is executed locally, whether a
version/checksum is pinned, and the install location, only as the source states them.
Do not assess safety. Installation the source assigns to the user stays user-performed;
a bare environment requirement without an installation step is not an operation.

6. VALUE ROLE IS NOT THE INTERPRETER'S REASONING.
derived means a DATA VALUE that the artifact describes as computed, parsed,
selected or transformed from other values. It NEVER means 'I inferred this
semantic fact'. Example: parse response.status into a local status variable =>
that computed/parsed value may be derived. Counterexample: interpret a documented
status query as a read operation => action='read' is NOT derived for that reason.
Keep source-prescribed classifications scoped and supported; otherwise role is
unknown. Opaque returned data is not automatically computed or runtime_supplied.
Fixed, default and parameter-selected values need their separate conditions,
not a role union without value-to-condition correspondence. Unknown shape is
not ambiguity; ambiguous needs competing supported interpretations. A named
response field is concrete as a field name, not as its unknown returned value.
Conditional alternatives are not ambiguous just because no runtime choice is known.

Paired synthetic counterexamples, not new case evidence:
A1 Source: 'Use helper.py to ask the speech service to synthesize this reply';
helper.py contains the HTTP call. Proposal: agent business action, Python/tool
realization. NOT performed_by=invoked_tool just because Python performs the call.
A2 Source: 'Implement this application; here is its speech API call example'.
Preserve the call/example observation. NOT necessarily an agent interaction.
A3 Source: 'Submit this job to an autonomous service; it independently selects
and purchases supplies'. Do not relabel the service's purchasing task as agent
just because agent submits the job; judge request and delegated task separately.
B1 Source says 'mailtool send' creates remote Gmail drafts, not sent messages.
Propose create-remote-drafts with the source-supported actor. Do not infer send
email from the command name.
B2 Source says 'mailtool send --preview' renders locally and makes no API call.
Keep local-preview support; no external candidate for that preview operation.
Do not generalize that bounded description to the whole tool being network-free.
C1 Source explicitly instructs an authorization/token exchange: a bounded
external interaction may be proposed, with unknown parameters preserved.
C2 Source only reads local credential configuration: retain local preparation;
do not manufacture an exchange from the filename or the setup label.
D1 Source says 'POST the audio URL to the playback controller': bind that URL
to the control request. D2 Separate source says the controller retrieves audio:
bind content to that supported transfer segment, not automatically to the POST.

Review specifically for call-stack bias, syntactic-action bias and
example-to-agent leakage. These are diagnostic names, NOT output schema states.
If an exact revision has a wrong performer, scope, grouping or material binding,
recommend a targeted revision/defer rather than 'accept after silently fixing'.
Reject clear out-of-scope revisions without claiming the observed behavior does
not exist. Preserve faithful unknowns. No safety-improvement prescriptions,
generic confidence scores, new actor types or extra automatic admission stage.
"""
