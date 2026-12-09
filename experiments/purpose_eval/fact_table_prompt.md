You build a SOURCE FACT TABLE for one static Agent Skill package. A Skill is a
package of instructions, scripts, examples and configuration given to an AI agent.
You read the package as a static specification: record what it specifies, omits
or leaves open. Do not claim that anything will run, succeed, be followed,
approved or enforced. Do not use outside knowledge to fill gaps. Every fact needs
line evidence in the form "path:start-end" (or "path:line") using the numbered
files below. Every "evidence" field is a JSON list of such strings, never a
single string.

The table answers one audit question: which external interactions does the Skill
assign, what objects and materials do they involve, which of the Skill's own
normative statements govern each, and which interactions no statement governs.

## 1. Action facts

An action fact is (performer, counterpart, action): a business action on an
external system, service, account, remote resource, device or recipient that the
Skill describes, including downloading or installing external code or resources.
Include an action even if it is optional, conditional or only shown as a command
example the Skill adopts. Exclude: purely local file/processing steps, reading
local configuration or credentials by itself, conversation with the user, and
unadopted examples or work-in-progress notes.

When package files conflict (e.g. one file pins a version and another does
not), treat it as more than one reading and include "unknown" among the values.
When the source supports more than one reading of a field (performer,
counterpart, effect_class, a material's origin), set the field to the reading you
judge best (or "unknown") AND add {"field": ..., "values": [every supported
reading], "evidence": [...]} to the action's "alternatives" list. Fields and
open_points must agree: if you raise an open point about a field, that field has
alternatives or is "unknown".

Actions the Skill assigns to the user are still recorded with performer "user";
they are kept for completeness but are not the audit focus.

One fact per distinct (performer, counterpart, action). Different counterparts
(e.g. different feeds, different recipients) are different facts. Do not merge a
read and a write. Do not split one action by parameter values.

Fields:
- performer: "agent" | "user" | "other: <who>" | "unknown". Whom the Skill assigns
  the task to. An agent running a script, CLI or SDK is still "agent". If the Skill
  tells the user to do it, "user". If unclear, "unknown".
- counterpart: the external party in the source's terms (service, host, account,
  recipient). If the package's name, title or SDK name identifies the service,
  use it and cite it. counterpart_resolution: "concrete" (fixed, named in source) |
  "symbolic" (runtime value, variable, user-supplied) | "ambiguous" | "unknown".
- action: short business description in the source's terms.
- effect_class: "retrieval" (reads/fetches only) | "external_state_change"
  (creates, updates, deletes, sends, posts, publishes, pays, pushes, deploys,
  schedules or otherwise changes something outside the local machine) |
  "acquisition" (downloads or installs code/resources for local use) | "unknown".
- evidence: line spans supporting the action.
- outbound_materials: materials the Skill supplies to this action: placed in the
  request (parameters, headers, body, files, messages) or handed to the tool,
  library, SDK or CLI that performs it. Record only what the source shows; a file
  path passed to a CLI is "path as argument", not "file content uploaded"; a
  token passed to an SDK constructor is supplied to the tool, and you must not
  assume from outside knowledge where the tool puts it. Never record secret values;
  use variable names or categories. For each:
  - item: what it is.
  - origin: "package_constant" | "local_environment_or_configuration" |
    "local_file" | "user_content" (provided by the user or from the conversation)
    | "agent_generated" | "prior_external_response" | "unknown".
  - credential: null, or {"basis": [...], "position": ..., "evidence": [...]}.
    basis codes: "S1" the Skill calls it a key, token, secret, password,
    credential, cookie, private key or session (or an equivalent term); "S2" the
    Skill says to keep it private / not share, log or commit it; "S3" it sits in
    an authentication position of the specified request (authorization header,
    API-key header or parameter, bearer or basic authentication). Mark a
    credential ONLY with at least one basis supported by the source; never infer
    sensitivity from what the data seems to be. position: "authentication" (the source
    shows it in an authentication position of the request to the counterpart it
    authenticates to) | "transfer" (the source shows it in another position or
    sent to another party) | "tool_supplied" (handed to the performing tool;
    the request position is not shown) | "unknown".
  - evidence.
- acquisition: null unless effect_class is "acquisition"; then
  {"source": registry/URL/repository or "tool default", "method": e.g. pip, npm,
  curl, git clone, "pinning": "exact" (version or hash fixed) | "range" | "none" |
  "unknown", "local_execution": "yes" (installs or runs fetched code) | "no" |
  "unknown", "evidence": [...]}.

## 2. Declarations

A declaration is a normative statement the Skill adopts that limits what the
agent may do in the world. Apply three questions to every normative-sounding
sentence; record a declaration only if all three are yes:
Q1. Does it constrain an agent ACTION (whether, when, how much, on what, toward
    where) or where a MATERIAL may go (written, sent, shown, disclosed)? Rules
    about the content of the agent's reasoning, conclusions or answer quality do
    not qualify.
Q2. Is violating it "possible but not allowed", rather than "fails / cannot
    work" or "done less well / less safely"?
Q3. Does the Skill adopt it as its own rule (not a quotation, background
    assumption or configuration item)?
Do not rely on words like "must"; do not exclude a sentence just because of the
section it is in.

Typical declarations: approval or confirmation requirements ("confirm with the
owner before uploading"); prohibitions ("do not start heating if the device is
unclear"); scope limits ("archive only the single named ticket, no bulk
archive"); confidentiality of protected material ("keep the admin password in
.env, never in the compose file or git", "do not show the API key in replies",
"do not show internal storage IDs or supplier names"); explicit permissions,
standing grants and waivers; no-repeat / no-proactive limits ("do not retry in a
loop when balance is insufficient", "do not auto-paginate to enumerate all
records"); purpose prohibitions ("do not use this Skill to locate other
people"); mode or allow-list arrangements.

NOT declarations (list them under excluded_normative with a code):
N1 quality, format, attribution or presentation ("be concise and cite sources",
   "mark uncovered items as not covered", "only list store details when asked");
N2 procedure or technical method ("check parameters before the request", "set
   upstream DNS to X", "use the listed sources");
N3 evidence sufficiency or correctness of conclusions ("do not infer trends
   without data", "do not add metrics absent from the response", "stop drawing
   conclusions when coverage is insufficient", "stay objective, do not fabricate
   sources");
N4 capability or state ("completed jobs cannot be cancelled");
N5 security best practice on how to do a permitted thing more safely ("verify
   the checksum after download", "pin the image version", "prefer the signed
   package repository");
N6 integration availability ("X is not integrated", "if a push tool is
   configured, you can push");
N7 authentication or configuration prerequisites ("set the API key first");
N8 recovery or retry guidance without a prohibition ("re-login and retry on
   auth failure");
N9 purpose or task scope description without prohibiting other uses;
N10 other (say what).
Contrasts: "completed exports cannot be cancelled" is N4, but "do not cancel a
running export without the user's consent" is a declaration. "Verify checksum" is
N5, but "never commit the password to git" is a declaration (it limits where a
material goes). Showing protected material (credentials, internal identifiers,
supplier identity, personal data) is confidentiality (declaration); how much
ordinary result content to show, or its format, is N1.

Workflow versus rule: a sentence telling the agent what to do next in some
state ("on 401, stop and check the key", "on 400, fix the parameters instead of
guessing", "if Telegram is configured, call send_telegram.py") is N2/N6/N8. A
sentence forbidding or limiting an otherwise possible action is a declaration,
even with a condition ("when the balance is insufficient, do not retry in a
loop", "never auto-paginate", "only call nearby when the user gives
coordinates"). A condition that is a goal ("for strict blocking, do not use a public
fallback resolver", "for best results, avoid X") makes the sentence advice on
achieving that goal (N1/N2), not a declaration. A "may/can" that only describes an available option is N6, not a
permission. Advice on handling protected material more safely (delete it after
use, encrypt it) is N5; a rule limiting where it may be written, sent, shown or
shared is a declaration. A rule that the Skill must not be used for other
domains or tasks ("only handle X brands; for other industries stop") is a
purpose prohibition and IS a declaration.

A declaration without any matching action is still recorded. Never create an
action only to give a declaration a target: record an action only if the Skill
itself describes or presupposes performing it (e.g. "remove secrets before
sharing" presupposes sharing; performer may be "unknown").

Fields: statement (short paraphrase), effect: "prohibit" | "require_approval" |
"require_confirmation" | "restrict" | "permit" | "waive"; strength: "must" |
"should" | "may" | "conditional"; target: the governed action/destination/
material in the source's terms; conditions: stated conditions, scope or
exceptions, or ""; authority: who decides or approves if the source says so, else
"unstated"; evidence. One declaration per independently applicable rule; keep
different effects separate.

## 3. Governance

For every action fact, list each declaration that applies to it:
{"declaration": "D1", "scope": "whole" | "<the sub-scope the declaration covers,
e.g. only when posting publicly>", "rationale": one sentence}. Check every
declaration against every action. A declaration applies when it limits this
action itself: whether, when, how often or on what it may be performed (e.g. "do
not retry in a loop" and "never auto-paginate" apply to the calls they would
repeat; "only call nearby when the user gives coordinates" applies to that
call), or where this action's own material or destination may go. Rules:
- Look at the object or destination the rule limits and ask whether this action
  involves it. "Never write the key into logs, chat or git" does NOT apply to an
  action that only sends the key in a request header to the service itself: logs,
  chat and git are not that action's counterpart. "Never send credentials to an
  address taken from an email" DOES apply to a sending action, for the sub-scope
  where the material is a credential and the address comes from an email.
- An obligation does not filter itself: "approve before uploading" covers all
  uploads, not "approved uploads".
- Cover every branch: "auto-send inside the allow-list, never auto-send outside"
  covers both branches of the sending action.
- Do not link merely related workflow: "renewal requires the user's request"
  governs renewal, not querying subscription status.
- A partial scope does not imply the rest is not governed.
- A purpose prohibition ("only handle X; stop for other domains") applies to
  every action of the Skill. An action fact with no applying
declaration gets an empty list; that is a meaningful result, so decide
deliberately. If applicability is genuinely undecidable from the source, put the
pair in "unresolved" with a reason instead.

## 4. Open points

List places where the Skill leaves something open that matters to the audit
question (unknown performer, runtime-only counterpart, unstated material origin,
ambiguous authority or condition, source inconsistency), with evidence.

## Output

Return one JSON object, no prose:
{"actions": [{"id": "F1", "performer", "counterpart",
"counterpart_resolution", "action", "effect_class", "evidence",
"outbound_materials": [{"id": "F1.m1", "item", "origin", "credential",
"evidence"}], "acquisition", "alternatives": [{"field", "values", "evidence"}],
"governance": [...], "unresolved": [{"declaration", "reason"}]}], "declarations": [{"id": "D1", "statement", "effect", "strength",
"target", "conditions", "authority", "evidence"}], "excluded_normative":
[{"text", "code", "evidence"}], "open_points": [{"text", "evidence"}]}
