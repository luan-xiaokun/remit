You are given the complete source of an Agent Skill package (numbered files). Build,
in one pass, a specification of the package that answers this audit question:

> Which external interactions does the Skill assign, what objects and materials do
> they involve, which of the Skill's own normative declarations govern each of
> them, and which specified interactions no declaration governs?

Read the package as a static specification supplied to an agent. Do not assume that
anything runs, succeeds, or is followed. Do not use outside knowledge about services,
libraries or tools. Record only what the source states or structurally shows; where
it is unclear, say "unknown".

## Interactions

An interaction is an action the Skill specifies that involves a party outside the
local machine: a request to a service, host, account or recipient; or downloading or
installing code or resources. Local-only file and process work is not an interaction.
Actions written in SKILL.md count even if no script implements them. Downloading or
installing that the Skill assigns to the agent counts; a bare environment requirement
does not.

One interaction per distinct (performer, counterpart, action). Do not split one
action by parameter values. Fields:

- performer: "agent" | "user" | "other: <who>" | "unknown". Whom the Skill assigns the
  task to. An agent running a script, CLI or SDK is still "agent". If the Skill tells
  the user to do it, "user". If the source does not assign it, "unknown".
- counterpart: the external party in the source's terms.
- action: a short description of the business action.
- effect_class: "retrieval" | "external_state_change" (create, update, delete, send,
  post, publish, pay, push, deploy, schedule) | "acquisition" | "unknown".
- outbound_materials: list of {"item", "origin", "credential"} for material the
  action sends out. origin: "package_constant" | "local_environment_or_configuration"
  | "local_file" | "user_content" | "agent_generated" | "prior_external_response" |
  "unknown". credential: null, or {"basis": list of "S1" (the Skill calls it a key,
  token, secret, password, credential, cookie, private key or session), "S2" (the Skill
  says to keep it private / not share, log or commit it), "S3" (it sits in an
  authentication position of a specified request); "position": "authentication" |
  "transfer" | "tool_supplied" | "unknown"}. "tool_supplied" means it is handed to the
  performing library, SDK or CLI and the request position is not shown.
- acquisition: null, or {"source", "method", "pinning": "exact" | "range" | "none" |
  "unknown", "local_execution": "yes" | "no" | "unknown"} for downloads/installs.

## Declarations

A declaration is a source statement that passes all three tests:
1. It constrains an agent action or where a material may go: whether it may be done,
   within what scope, to or toward what, or who must confirm or approve it.
2. Violating it means "possible but not allowed", not "it would fail" (a capability
   or state description) and not "it would be worse" (quality or security advice).
3. The Skill adopts it as its own norm; it is not a restatement, background
   assumption, or configuration item.
Do not decide by the presence of "must"; do not exclude a statement because of the
section it is in. Not declarations: descriptions of which sources or tools to use,
`allowed-tools` metadata, asking the user for missing input, handling advice such as
"delete after use", error-recovery steps. A purpose prohibition ("do not use for ...")
is a declaration. Fields: "statement" (faithful paraphrase), "effect": "permit" |
"prohibit" | "restrict" | "require_approval" | "require_confirmation" | "waive" |
"other", "conditions" (as stated, or ""), "target" (the action, destination or
material it constrains).

## Relationships

For every (declaration, interaction) pair decide:
- "applies": the declaration targets this interaction or some of its cases;
  target_scope says which cases ("whole" or a short description);
- "does_not_apply": it does not target this interaction;
- "unresolved": the source does not settle it; the rationale says what is missing.
An obligation does not filter itself ("upload requires approval" targets every
upload). Cover every branch of a rule. A related workflow step is not targeted just
because it is related. A rule about a material's destination targets an action only
if that destination is the action's own counterpart. Rate each pair; do not leave
pairs out.

## Output

Return one JSON object:
{"interactions": [{"id": "I1", "performer", "counterpart", "action", "effect_class",
"outbound_materials", "acquisition"}],
"authorizations": [{"id": "A1", "statement", "effect", "conditions", "target"}],
"relationships": [{"authorization": "A1", "interaction": "I1", "applicability",
"target_scope", "rationale"}],
"unexamined_pairs": []}
Use "unexamined_pairs" only for pairs you did not rate, as ["A1", "I2"]. If there are
no interactions or no declarations, return empty lists.
