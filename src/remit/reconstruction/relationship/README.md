# Version-bound Relationship proposal and review

This module proposes and reviews Relationships. It leaves the frozen
Interaction v0.2, Authorization v0.1 and Relationship v0.1 conceptual models
and their extractors unchanged.

Relationship content answers targeting only: `applies`, `does_not_apply` or
`unresolved`, with a supported `target_scope`, endpoint refs, support and rationale.
Auth owns normative force and adoption. Satisfaction, priority and conflict are
not linker outputs. A conditional target does not add facts to its Interaction.

## Interfaces and boundaries

- `../linking_views.py` owns the two endpoint adapters. `build_endpoint_snapshot`
  takes actual input-verified Interaction and Authorization `AcceptedSnapshot`
  records. `read_endpoint_snapshot` replays those exact upstream bases. It never
  trusts an accepted flag or a newly calculated document digest.
- A canonical linking view carries exact curation revision, original native
  revision provenance, full native semantic content, field support, heterogeneous
  supporting records, checked spans and acceptance. Address spaces are versioned
  as `interaction-v0.2-linking/1` and `authorization-v0.1-linking/1`. They currently
  expose the frozen native content fields without a lossy summary. Journal storage
  is not an interface to the linker.
- The joint snapshot includes both source manifests and acceptance bases. Same
  package inventory is required; equal examined subsets are not. The union of
  retained sources is not a claim of complete discovery.
- `worklist.build_worklist` makes the complete selected Interaction × Auth product.
  `read_worklist` recomputes it, rejecting rehashed omissions. Empty accepted sides
  give an empty worklist, not a conclusion about absent policy or permission.
- `model.read_relationship_content` validates exact endpoint membership, closed
  scope shapes, JSON Pointers and pair-bound support. Scope refs resolve relative
  to Interaction content; constraint basis refs resolve relative to Auth content.
  The empty pointer denotes the root. Restrictions remain descriptions, not
  executable predicates. Mechanically accepted text can still be semantically
  wrong and must be reviewed by a human.

## Proposal runs

### Positive-only semantic requests (`relationship-targeting/4`)

User-approved 2026-09-27. `build_link_requests(snapshot)` builds
`reconstructed-spec-link-request/3` requests from the semantic linking input
(`semantic_input.py`): each retained source file once with line numbers, every
accepted endpoint's content without audit identifiers (derivation/observation
refs removed; JSON Pointers unchanged), short IDs (`I1`, `A1`) and short evidence
aliases (`A1.e2`). Local bindings map aliases back to exact accepted revisions
and existing checked support records; the input is recomputed from the audit
snapshot on replay, so the model never copies a long identifier.

- One request carries all declarations and all Interactions when it fits.
  Otherwise declarations are grouped, and every request still carries every
  Interaction; if one declaration with all Interactions does not fit, planning
  fails with `relationship.request_byte_limit` rather than slicing.
- Bounds: input at most 176,000 tokens, so input plus the 96,000-token output
  ceiling stays within the 272K long-context pricing threshold; offline planning
  uses 352,000 canonical UTF-8 bytes (a conservative 2.0 bytes/token; the
  semantic input measured about 4.2 on a real package); a real send
  first obtains the provider's exact input-token count and refuses a larger
  request before creating an attempt. `max_output_tokens` is 96,000 because
  reasoning tokens count toward it; incomplete responses fail closed.
- The model reports only `applies` and `unresolved` entries, at most four per
  pair; an empty list is valid. Omission is not a judgment. A covered pair
  without a proposal stays `unexamined` and is not re-proposed.
- Humans review the proposals, may add missing ones, and then record a
  **declaration closure** (`{"kind": "closure", "authorization_ref",
  "interaction_refs", "reviewer", "reason"}`) for that declaration's open pairs:
  each listed pair receives a human-authored whole-Interaction `does_not_apply`
  revision and an accept decision, atomically. Only pairs with neither a current
  accepted revision nor an outstanding revision can be closed; reject pending
  proposals first (possibly in the same batch). Unlisted pairs stay unexamined.
  The Web matrix shows a **Close remaining** button per declaration.

Prompt versions 1-3, their pair batching and the full/compact input views
(`model_input.py`) were removed on 2026-10-10. Every retained run uses version 4,
and `read_link_request` accepts only version-4 requests. The removed code is in
the git history before that date.

### Request, replay and transport

Requests use the explicitly selected `gpt-5.6-sol` and `xhigh` effort, Responses
structured output, `store=false`, no tools and no automatic retries. No model
substitution is made. The interface follows the Responses `text.format` contract
and treats refusal/incomplete output separately from parsed proposals; see the
[official Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs).
The Sol identifier is retained from this project's working configuration, not
inferred from the public guide's example model.

`replay_link_response` binds the request to the full worklist, then reconstructs
the retained response. Each entry must name a requested declaration/Interaction
pair and cite only that pair's evidence, with at most four entries per pair.
Unknown endpoints, foreign evidence, duplicate proposals, invalid scope, refusal,
unexpected tools, incomplete output or an incompatible response model fail
closed. These failures do not become `unresolved` or negative relationships.
`read_link_run` checks an alleged run against this complete replay, not just its ID.

`transport.execute_link_request` makes at most one call into a fresh attempt
directory. It writes the request, joint snapshot and complete worklist before
the call, retains a bounded response, then publishes the run and receipt. Transport
and response failures retain failure receipts; interrupted processes may leave
only the pre-call files and must not be treated as successful attempts.
`read_link_attempt` rechecks the snapshot, worklist, request, response, run and
receipt. It refuses failed attempts. A failure's receipt still names all attempted
pairs; those pairs have no semantic judgment merely because they were attempted.

Injected providers are permitted only for synthetic snapshots. A real call needs
explicit `confirm_api_call=True` (`run resume --confirm-api-call`) and the existing local
`OPENAI_API_KEY`. Keys are not written to artifacts. A narrow credential-shaped
input check is reused; it is not a general secret classifier or permission to
publish these local source-bearing views.

Replay determinism means identical retained inputs and response yield identical
requests, proposals and imported revisions. It does not predict repeat live model
output. Token usage is retained as provider metadata; no price or accuracy metric
is inferred by the generic module. The initial implementation checkpoint was offline;
the subsequently authorized full-view baseline
retains seven real calls and 22 model drafts. Two explicit user approvals complete
the review of all twenty pairs and twenty-two proposed scopes. The current set
contains 7 applies, 12 does_not_apply and 3 unresolved judgments; six edited
revisions across both reviews retain original model parents. Raw runs and the
pre-review packet are unchanged. The new instruction has not been tested in new
live calls; replay is not evidence of improved semantic output.

## Revision and human decision

The user-approved applicability guidance
preserves a crucial interpretation rule: a relationship establishes scope
relevance, not a normative consequence. Read the relevant Auth clause/condition,
including any condition-failure meaning, rather than propagating its top-level
`normative_effect` across an applies edge. Existing scope `basis_refs` provide
navigation/support, not an evaluated branch selector. No aspect field, permission
calculator or semantic validator is added. The same guidance supplies the
human checklist for distinguishing genuine conditional scope from a rationale
that incorrectly imports a different action into the Interaction.

`curation.start_relationship_curation` starts an empty journal.
`apply_relationship_actions` applies an ordered batch atomically. A `revision`
action adds a draft, or creates an edit with one exact parent.
An edit may select new endpoint refs in a newly verified snapshot; it never inherits
its parent's acceptance. Multiple separately reviewed scopes per pair are allowed.

`import_link_run` replays and retains the exact request/response/run basis before
creating model-authored drafts. Each imported proposal is consumed exactly once.
Journal reading rejects omitted, duplicated or altered imported proposals even
when wrapper identities were recomputed. Subsequent human/assistant edits retain
their parent lineage rather than claiming that edited text was model output.

A `decision` action records accept/reject/defer on the exact revision
with explicit human confirmation; `correct-decision` replaces an earlier final
decision by naming the decision event it corrects. `accept(unresolved)` is an accepted faithful
uncertainty statement, while defer means its review remains incomplete.
`accept(does_not_apply)` is a reviewed negative judgment; rejection is not.
The local human-confirmation flag is operator attestation, not authentication.

`relationship_view` returns all revisions and decisions, selected accepted
relationships, model-run-to-revision references and explicit worklist progress.
An unexamined pair has no negative edge. Pending/deferred leaf scopes remain
outstanding. Rejected-only work stays proposed rather than claiming targeting is
resolved. Reviewed means registered work is decided, not that every conceivable
sub-scope has been discovered. Rejection alone is never negative applicability.

## Current and stale

Currency is calculated against an explicit current endpoint snapshot. The
Relationship revision and its historical decision are never rewritten.

- Pending endpoint edits, and incomplete split groups, leave old accepted endpoints
  in place and do not stale relationships.
- Accepted replacements, including completed split/merge, stale only relationships
  that reference those replaced endpoints. New endpoints appear as unexamined pairs.
- Unrelated endpoint additions preserve unchanged relationships.
- Rebinding creates a new draft and needs a new human decision. A pending rebinding
  does not replace the old historical accepted relationship.
- Historical status can be queried against historical snapshots. Comparison across
  an unavailable, backwards or forked acceptance history fails rather than guessing.

The endpoint adapter checks ancestry. Relationship itself does not traverse the
Interaction/Auth journals. There is no implicit global latest snapshot, automatic
semantic-equivalence shortcut or mutable `needs-review` flag on old content.

## Commands

Relationship work runs inside [named runs](../orchestration.md): `run resume
--confirm-api-call` plans and sends the requests, `run review-packet --kind
relationship` / `run apply-review` and the review web record human decisions and
declaration closures, and `run export` writes the specification. The earlier
file-level `endpoint-snapshot` and `relationship-*` commands were removed on
2026-10-10. All published files are immutable and private (0600); an attempt
directory is single-use even if a call failed, and no retry is automatic.

## Bounds and remaining gate

The explicit worklist supports at most 10,000 pairs; request planning supports at
most 64 requests and fails before any call if larger. Request size and the
provider's input-token count are checked before creating an attempt or calling a
provider, independently of replay. Retained
request records have a separate 2,000,000-byte defensive parsing bound, so today's
sending limit does not retroactively invalidate historical records. Native
response JSON is bounded to 4 MB canonical bytes. A
journal supports 1,000 events, 64 retained proposal runs and 64 historical joint
snapshots. Scope/reference/constraint collections are bounded to 32, individual
content to 64 KiB. Shared JSON depth/count/int and native source limits still apply.
There is no silent clipping to fit these limits.

This batch has no polished UI, database workflow, policy solver, automated human
review, final reconstructed-specification export or unified extraction runner.
The separately approved real CH05/CH08 registration preserves thirteen native
records and binds their exact accepted revisions. Real proposal runs and the
completed selected Relationship decisions were recorded with the since-removed
file commands. All currently proposed scopes are reviewed, without claiming discovery
of every possible scope. Historical trial accepts have not silently become new
journal decisions, and raw model drafts remain auditable.
