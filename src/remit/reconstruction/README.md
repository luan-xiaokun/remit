# Source binding, human curation and version-bound linking

This package implements source binding, human curation and
[Relationship proposal and review](relationship/README.md). It does not change the
three frozen conceptual models. The optional Sol call proposes targeting relationships between accepted endpoints; it is not
another extraction, screening or human-review gate.

## What is available

For the current lightweight reference trial, use the [short core-reference Web
UI](core_reference.md): source navigation, short human notes and examples behind
question marks, without system proposals or automatic gold labels. The earlier
[full-model Reference Annotation workflow](reference_annotation.md) remains
separate; existing workspaces and the Assisted Review workflow are unchanged.

- A common package inventory and checked source identities, while preserving
  each extractor's distinct source selection.
- Source-grounded add, edit, split and merge for both native candidate forms.
- Explicit accept, reject and defer decisions on exact revisions.
- Immutable journals and accepted-revision snapshots with input-bound replay.
- [Named fresh-package runs](orchestration.md) with explicit human pauses
  (`python -m remit.reconstruction run ...`); `python -m remit` drives
  the evaluated method. These are the only command entry points. This is local
  orchestration, not a review service or production CLI migration.
- Canonical accepted linking views, an immutable joint endpoint snapshot, complete
  pair worklists, retained Sol proposal replay, Relationship revision/review and
  snapshot-relative staleness; see the [Relationship guide](relationship/README.md).

Mechanical checks establish structure, identity, references and revision
consistency. They do not establish semantic fidelity, source completeness,
actual authorization, execution or policy satisfaction. An accepted revision can
faithfully retain unknowns. Creating a draft is never acceptance.

## Common sources

`sources.bind_sources(package_ref=..., inventory=..., retained_sources=...)`
accepts an explicit inventory of `{path, sha256, bytes}` records plus a mapping
of selected package-relative paths to exact retained UTF-8 bytes. It performs no
directory discovery, network access or package execution.

The operator must supply the intended package inventory from a verified upstream
manifest. The internal package identity binds that inventory and upstream
reference; it is not a replacement for the upstream content-tree algorithm or
independent proof that the supplied inventory is exhaustive. Artifact identities
bind package, path, hash and size. Source spans additionally bind checked byte
and line coordinates. `read_sources` rechecks the retained bytes.

Interaction and Auth can examine different subsets without becoming different
packages. Their `source_set_id` values still differ, so a smaller extraction
scope is not silently treated as full-package coverage. Unretained paths remain
explicit. Retain additional intended review files before starting the context
if manual additions may need them; a new file cannot be injected into an
already-bound context.

## Import the original candidates

`curation.start_curation(kind=..., sources=..., native_input=..., proposal=...,
producer=..., native_blobs=...)` returns a checked `CurationContext` and an empty
journal. The kind is `interaction` or `authorization`.

The two concrete adapters reuse their native form validators. They preserve
the original proposal, producer and compiled packet; they do not reinterpret
native evidence as a universal record or copy prior human decisions into the
new journal. Interaction additionally requires the exact native blobs named by
the observation bundle. Auth binds its selected source text directly.

Use `read_context` to reload against the same verified sources and native
blobs. A document hash alone is not a substitute for this binding.

## Human revisions and decisions

For normal named runs, prefer the [run-scoped review packet commands](orchestration.md#run-scoped-batch-review).
They hide context/history/file locations and apply an explicit action list only
against its exact current basis. The lower-level interfaces below remain valid
for adapters and retained-input replay.

`curation_view(context, journal)` lists native-form content, source references,
revision IDs, decisions, current accepted revisions and pending/deferred work.
`context.review_sources()` supplies source aliases for review. These are local
source-bearing review materials, not public source-free evaluation products.

`propose_revision` accepts a change, exact parent revision references, new native
form contents, author, author kind and reason:

| Change | Parents | New revisions |
| --- | --- | --- |
| add | none | one |
| edit | one | one |
| split | one | two or more |
| merge | two or more | one |

Both human-authored and assistant-authored changes start as drafts. The new
revision retains its parents, source support, native rendering and authorship.
Unchanged content subtrees retain exact parent references in `inherited_fields`;
the latest editor is not treated as the original author of every unchanged
fact. Historical source and derivation records remain available through the
context and journal. This preserves traceability, not proof that a semantic
inference is correct.

An Interaction addition can name explicit `source_observations` records:
`{alias, path, start_line, end_line}`. These identify retained source selections
for the new form's observation references. They are labelled source-first
curation selections, not fabricated Semgrep/CodeQL/LLM findings. A human can
therefore add an omitted interaction even where the extractor had no hit. Auth
additions use the checked source aliases and anchors of its native form.

`record_decision` requires the exact `subject` revision, `decision`, `reviewer`,
`reason` and explicit `human_confirmed=True`. Final decisions are accept or
reject; defer can later be resolved. Editing is an action, not a fourth final
decision. The operator confirmation records attestation, not authenticated
identity or a cryptographic proof of human review. The software must not call
this interface for an assistant recommendation presented as a human decision.

Replacement behavior:

- Pending or rejected edits leave the previous accepted revision current.
- An accepted edit replaces its exact predecessor; later refinement can replace
  a draft without falsely accepting that intermediate draft.
- A split replaces the original only when all resulting branches have accepted
  revisions. An individually accepted child is held out of the current view
  until the replacement group is complete, including nested refinements.
- A merge replaces all its parents together when its new revision is accepted.
- Competing completed replacements for the same parent are rejected; the
  operator must choose one journal continuation rather than silently merge them.

For Interaction/Auth review mistakes, `record_decision` also accepts
`corrects_event_ref`, naming the exact latest decision event. This appends a
`decision-correction` event; it never rewrites the original decision or content.
Run packets expose this as `kind: correct-decision` with the same explicit human
confirmation and reason requirements. In Assisted Review, reviewed endpoints show
**Change to Accept / Reject / Defer**; the confirmation names both decisions.
Ordinary repeated final decisions are still rejected. Source-only annotation and
Relationship buttons are unchanged in this patch.

The correction changes current accepted membership, so downstream relationships
can become stale; retained snapshots and historical judgments remain unchanged.
Superseded revisions cannot be corrected through this operation. A correction
that would silently restore replaced parents (including an incomplete split)
is rejected: this is not a general undo for structural edits. Pending/rejected
edits still do not withdraw their accepted parent.

Endpoint submissions may request `include_updated_packet=True` to receive the
exact committed review packet under the same run lock. The Web UI uses this
loaded snapshot instead of immediately rereading all stages. Other endpoint
tabs remain explicit loaded snapshots; the relationship page is invalidated
after endpoint changes and rebuilt when opened. Every submission still checks
the durable current basis; no cached page grants authority to write.

## Accepted snapshots

`snapshots.build_accepted_snapshot(context, journal)` includes only the current
accepted revisions and their exact decisions as content. Candidates, rejections
and historical versions remain in the journal. Pending/deferred revision IDs
are reported separately for audit, never presented as accepted content.

`read_accepted_snapshot(document, context=..., journal=...)` rebuilds the snapshot
from its exact input basis and compares canonical bytes. Recomputing a digest
after editing an accepted record does not bypass the decision/revision binding.
Historical snapshots validate against their historical journal, not a newer one.

Two identities serve different existing concerns:

- `snapshot_id` binds the complete audit context and journal.
- `accepted_set_id` binds the exact current accepted revisions and decisions.
  A pending edit changes the former but leaves the latter unchanged.

`resolve_accepted(kind, revision_ref)` returns that exact accepted revision or
`None`; it never redirects a superseded reference to a successor. This is the
foundation now consumed by the joint linking-view adapter and separate Relationship
review/current-status module. The earlier standalone Relationship trial retains
its original encoding and historical decisions; it is not automatically migrated.

Synthetic contexts label decisions `synthetic-test`. The snapshot reader rejects
them by default; only explicit `allow_synthetic=True` accepts them as test data.
No original candidate is automatically admitted by import or verification.

## File commands

### Local assisted review Web UI

Nested collections use named, collapsible cards (for example Realization →
Component), with local IDs as secondary references. Primitive lists do not add
numbered headings. The editor retains the same native fields and revision rules.

In Relationships, **Relationship map** opens a read-only Auth–Interaction view.
Every current accepted endpoint is shown, including isolated nodes. Default lines
show current reviewed `applies` and `unresolved` scopes; separate toggles show
reviewed non-applicability and outstanding proposals. Click a node/line for exact
pair status, all scoped revisions and links back to the normal editor. Negative
judgments and unexamined pairs remain distinct. Stale/history records are listed
separately, never rebound to replacement endpoints. Counts are review inventory,
not permission, policy coverage or evaluation metrics.

The assisted Relationship tab now opens **Matrix & grouped review**. Rows are
accepted declarations, columns are accepted interactions; each cell keeps
applicability separate from human review status. Click a cell or endpoint header
to inspect its proposals. Multiple scoped revisions are retained, and unexamined
pairs never become negative judgments. **Individual review** and the map remain
available for full endpoint, source, field and historical inspection.

Pending non-applicability proposals without scope/uncertainty cues are grouped
by declaration for comparison. Only identical explanation text is displayed as
a shared proposal reason; other explanations remain individually expandable.
Grouping is not a claim of semantic equivalence. Conditional scopes, multiple
revisions and unresolved applicability are prominent structural review cues,
not automated semantic error detection. Reference Annotation is unchanged.

Nothing is preselected. Select exact pending/deferred revisions, then use
**Review selected**. The confirmation lists every selected revision, including
ones outside the current filter, and requires an inspection confirmation and
human reason. Accept/reject/defer is applied in one atomic request, with a
separate decision on every selected revision. Batch acceptance preserves
applicability (including `does_not_apply` or `unresolved`); rejection is not a
negative applicability judgment. Invalid selections or stale input bases do not
partially apply the batch. Batches are limited to 500 revisions; already-final
and historical decisions are excluded. No model calls or automatic acceptance
are added by this presentation.

Interaction and Authorization tabs also offer **Select shown pending** and
**Review selected** (Assisted Review only). The confirmation lists every selected
exact revision, requires an inspection confirmation and a shared human reason,
and records accept/reject/defer separately on each revision in one atomic
request. Only unreviewed or deferred revisions are eligible; nothing is selected
automatically and edits still go through individual revisions.

Run from the repository root, using an existing named run:

```sh
.venv/bin/python -m remit.reconstruction.review_web \
  RUN_NAME --runs-dir outputs/YOUR_RUNS/runs --reviewer YOUR_NAME --port 8765
```

Open the private URL printed by the command. It includes a one-session access
token in its fragment; keep it private. The server listens only on `127.0.0.1`.
Do not expose it through a public proxy. Stop it with Ctrl+C. It serves the existing
run directly: explicitly submitting a review changes that run's journal. Merely
viewing source creates activity records, never semantic decisions or API calls.

The page provides source/evidence navigation, native structured fields,
Interaction/Auth add/edit/split/merge, exact-revision accept/reject/defer, revision
diffs and Relationship endpoint/scope review. Saving an edit creates a pending
revision; acceptance remains a separate confirmed operation. Existing accepted
content survives pending edits. Endpoint replacement marks old links stale; the
reviewer may create a new draft selecting new endpoints and review its scope.

Edits are saved locally in the browser as drafts. Refresh preserves them; if the
review basis changed, compare before explicitly rebasing. Drafts may contain
source-derived information; discard them or clear site storage on shared devices.
Private UTC activity records live in `RUN/review-web/` and remain separate from
the authoritative journal. They are not authenticated identity or measured
attention. If a submit reports uncertain I/O failure, refresh before retrying.

Tab navigation reuses an explicitly loaded review snapshot, whose load time is
shown above the tabs. The server prepares available pages together at startup;
opening an already loaded tab does not replay the full review history. **Refresh
current versions** reloads all available review pages; submissions always invoke
the authoritative locked validation and invalidate the loaded pages. Changes
made in another browser or CLI are not automatically polled: refresh to see them.
Startup, explicit refresh and submissions can still take several seconds on
larger histories. Source viewing continues to validate the retained source bytes.

Relationship labels separate **Scope: Applies / Does Not Apply / Unresolved**
from **Review: Pending / Accepted / …**. Scope labels describe whether the
declaration targets the examined interaction scope, never whether the action is
permitted or its conditions satisfied. Selecting a map edge emphasizes that
connection and both endpoints, fading the other edges and nodes; selecting a
node emphasizes its neighborhood. **Show all endpoints** resets the selection.
Colors and line patterns distinguish applicability from pending proposals.

**Candidate citations in source:** shallow green/purple line backgrounds and
`I`/`A` gutter buttons show saved Interaction/Auth revisions citing that region.
Both marks can coexist; overlapping references are retained. Hover for candidate
names and review states, or click to list exact revisions and referenced field
pointers, then open a candidate. The selected saved revision has stronger tint.
Type toggles are independent; rejected/superseded records are hidden by default
and available through **Include rejected / history**. Human edits are labeled
separately from original proposals; unsaved drafts are not indexed.

Click the same source marker again to collapse its citation list, or use the
list's **×** button. Source marks remain visible. Entries are grouped by endpoint
kind; a shared review state appears once in the group heading, with mixed states
shown per entry. Each entry shows a compact field-path summary; exact field
pointers, original/manual origin and the complete revision ID remain in details.
These summaries group existing paths only, not inferred semantic evidence roles.
Opening the list keeps the cited source line visible, and navigation to a
candidate preserves the list's close/toggle behavior.

This deterministic display starts from each verified revision's referenced source
spans, not all available observations or the model's input context. It does not
show model attention, prove field fidelity, or establish analysis coverage.
Unmarked source may still contain relevant behavior. Citation navigation is
read-only and is part of Assisted Review, not independent gold annotation.

This first UI is **Assisted Review**, not independent reference annotation.
It does not offer LLM review assistance, model calls, automatic resume, remote
collaboration or gold labels. Use `run resume` to continue only
after the necessary human review.

### Local environment

Keep `.venv` as a real directory in this checkout, not a symlink to another
checkout. Install the locked project and development dependencies here:

```sh
uv sync --locked --python 3.13 --link-mode copy
```

The editable `remit` installation must resolve to this checkout's `src`.
Named runs also use this checkout's `src/remit/interactions` and
`src/remit/declarations`; these are local modules, not external checkouts.

For fresh runs, supply `--tooling outputs/local-tooling`. This ignored local
directory contains independent `codeql/` and `semgrep-venv/` installations;
do not link either directory to another checkout. Keep Semgrep in its own
Python environment. The current local setup retains CodeQL 2.26.4 and Semgrep
1.176.1, with the latter's complete pinned dependency list saved locally as
`outputs/local-tooling/semgrep-requirements.txt`. Scanner caches and settings
are local to this directory as well. Python interpreters and operating-system
utilities may still come from the host; this is checkout isolation, not a
self-contained operating-system image.

Historical run manifests keep their original tool paths and installation
identities. Do not rewrite them to imply that a relocated/reinstalled scanner
is the original installation. Retained-result replay does not rerun scanners;
new scans use a new run with the local tooling path and newly recorded tool
identities.

Run from the repository root:

```sh
.venv/bin/python -m remit.reconstruction run --help
```

The earlier file-level commands (`bind-sources`, `start`, `view`, `change`,
`snapshot`, `verify-snapshot`, `endpoint-snapshot`, `relationship-*`,
`specification-*`) and the retained-input `run --plan` / `verify-run` runner
were removed on 2026-10-10. Named runs and the review web call the same library
functions (`bind_sources`, `start_curation`, `propose_revision`,
`record_decision`, `build_accepted_snapshot`) directly.

Files are private (0600) and immutable: identical retries are allowed, differing
bytes at an existing path are refused. Always choose a new journal path. No mutable global "current" pointer or
concurrent journal-merge service is implemented.

## Resource and scope limits

`specification.py` builds and re-reads the current accepted specification;
`run export` writes it as a private file. Export never performs human decisions
or paid calls.

The MVP bounds JSON size, depth, node count and integer width; source inventories
have at most 10,000 entries, retained source files at most 2 MB each and 16 MB in
total. Native blob collections have at most 4,096 members, 32 MB per member and
64 MB in total. Journals have at most 1,000 events; one structural change has at
most 24 parents/outputs and 64 additional source selections. Native form limits
also apply. Errors are bounded codes, not echoes of source or credentials.

This is a one-operator local curation tool. It neither authenticates a supplied
upstream manifest nor proves that an operator selected the latest journal. The
original MVP journals are preserved, not migrated. Relationship calls have their
own documented limits and explicit API-call confirmation. No real
calls or human decisions were made for the initial implementation-only checkpoint.
The user subsequently authorized registration of thirteen exact unchanged endpoints;
that separate local data migration uses these existing interfaces and does not
introduce automatic or case-specific acceptance. Private specification export and
fresh-package runs are implemented by the named-run commands; production changes
remain out of scope.
