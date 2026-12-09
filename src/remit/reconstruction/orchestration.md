# Named package reconstruction runs

Named runs compose the Interaction, Declaration and Relationship steps.
It adds no extraction method, model field, automatic review or policy analysis.
These `run` commands and `python -m remit` are the only entry points;
the former retained-input `run --plan` / `verify-run` runner was removed.

## Start, inspect, review, resume

From this checkout, with the locked Python environment:

```sh
python -m remit.reconstruction run start /path/to/package \
  --name mail-skill-01 --runs-dir outputs/reconstruction-runs \
  --tooling /path/to/existing/tooling
python -m remit.reconstruction run resume mail-skill-01 \
  --runs-dir outputs/reconstruction-runs --confirm-api-call
python -m remit.reconstruction run status mail-skill-01 \
  --runs-dir outputs/reconstruction-runs
```

`start` pins sources but makes no API call unless `--confirm-api-call` is also
supplied. The readable name is an operator locator, not a content identity.
`--json` prints private detailed status; it is not a source-free public export.

The tooling directory is the local scanner installation:
`semgrep-venv/bin/semgrep`, `codeql/codeql`, their pinned dependencies and caches.
The runner does not install tools or run package commands. It scans inert
physical/fenced code views using the existing rules; unsupported views and tool
failures remain visible. Discovery independently sees the retained source scope.
Discovery, direct Interaction reconstruction, independent Authorization
reconstruction and Relationship proposal all use `gpt-5.6-sol` with `xhigh`
reasoning. Discovery was switched from Mini by user instruction; historical
run records retain their original model identity. Prompts, schemas, scanner rules
and existing request limits are unchanged. All model calls require the existing
`OPENAI_API_KEY` and explicit invocation; no automatic model retry occurs.

The subsequent [small prompt alignment](prompt-adjustments-20260921.md) records
the human-adjudication-informed guidance update separately from the model switch.

Status identifies each side's checked context, native/source roots and journal.
Use the existing [curation change and decision commands](README.md) to add,
edit, split, merge, reject, defer or accept exact revisions. Import the resulting
journal continuation explicitly:

```sh
python -m remit.reconstruction run resume mail-skill-01 \
  --runs-dir outputs/reconstruction-runs \
  --interaction-journal /path/to/reviewed-interactions.json \
  --authorization-journal /path/to/reviewed-authorizations.json
```

The imported event chain must extend the current journal; it cannot replace
earlier decisions. Both sides must finish their human review before relationship
calls. An empty extraction still pauses for an explicit reviewed journal import;
it does not certify that the source has no in-scope actions or declarations.

Another `resume --confirm-api-call` proposes relationships against the exact
accepted snapshot and full linking view. Import reviewed relationship journals
using `--relationship-journal`. Accepted unresolved applicability is a reviewed
result, not defer; accepted non-applicability is not rejection. No stage treats
applicability as permission or compliance.

Once review is complete, resume publishes a numbered private specification.
It never accepts proposals to reach that state. A pending endpoint edit leaves
its old accepted endpoint and relationships current. Accepting the replacement
makes old relationships stale. A human must explicitly revise/rebind and accept
the relevant relationship revision; historical decisions are never rewritten.

## Run-scoped batch review

Normal review need not assemble context, snapshot, native-root or history paths:

```sh
python -m remit.reconstruction run review-packet mail-skill-01 \
  --kind interaction --output outputs/interaction-review.json
python -m remit.reconstruction run apply-review mail-skill-01 \
  --packet outputs/interaction-review-completed.json --human-confirmed
python -m remit.reconstruction run resume mail-skill-01
```

Use `--kind authorization` or `--kind relationship` for the other sets. Packets
contain full private evidence and an empty `actions` list. Keep all other members
unchanged and save a separate completed packet. Changed journal/endpoint bases
reject old packets. Neither command calls models. Invalid actions reject the
whole batch before publication; decisions are never inferred from edits.

Decision actions contain `kind: "decision"`, `subject` (exact revision),
`decision` (`accept`/`reject`/`defer`), `reviewer`, and `reason`.
Endpoint revision actions contain `kind: "revision"`, `change`
(`add`/`edit`/`split`/`merge`), `parents`, `contents`, `author`, `author_kind`,
`reason`, and `source_observations` (possibly empty).
Relationship revision actions contain `kind: "revision"`, `content`,
`parent_revision_ref` (possibly null), `author`, `author_kind`, and `reason`.
After edits, export another packet to inspect and decide the new exact revision
IDs. Empty endpoint action lists can confirm review of empty extraction, without
claiming no declarations/interactions exist. Packets must remain private.

## Source binding

One checked `sources.json` governs both extractors, source views, native evidence,
curation contexts, endpoint snapshots and export. The local package reference
uses the existing common binder and the enumerated file inventory, not the run
name. It is not the study repository's content-tree algorithm. For an externally
manifested package, verify/materialize the manifest's package-source boundary
first and keep its origin receipt separately; registry-generated/transport
records must not be silently treated as normative package source.

The input directory is never reopened during resume. UTF-8 sources have a
2 MB per-file and 16 MB combined retention limit; inventory reads are bounded
to 32 MB per regular file and 10,000 files. Skipped symlinks/version-control
directories and unretained files are recorded. Read/non-regular/inventory
failures do not establish a complete canonical package. Run output inside the
input package is rejected to avoid self-ingestion.

Stage intents bind the run manifest, source set and upstream receipts before
work starts. Existing source/context readers still verify replay, rather than
trusting a status flag. (The per-file code fingerprint `execution.json` and the
refusal to resume a run after a code change were removed on 2026-10-10; older
runs keep the file, and it is ignored.)

Stage attempts retain requests, responses, usage, native reports, elapsed time
and exact product digests. Results and private journals use the shared immutable
store. A local lock prevents concurrent resume writers. These operational
records do not include experiment denominators, reference labels, comparisons
or performance metrics; those belong in a separate evaluation harness.

### Scanner versions and attempted scope

Static attempts retain the version-command output of both tools, in addition to
rule/query/pack-lock identities. A missing version makes the scan account partial;
it is not replaced by an assumed current version. (Hashing the tool installation
directories and refusing a retry after a tool change were removed on 2026-10-10.)

The per-source/view scan account distinguishes selection from tools reporting
that they scanned/extracted that view. Reported parser errors, missing scan
reports and unsupported preparation remain visible even after exit zero. A
source with no code views is listed too. This does not certify interaction
absence or a hermetic execution environment.

### Current limits, not evaluation eligibility rules

| Operation | Request UTF-8 bytes | Output-token ceiling | Existing call-account scope |
| --- | ---: | ---: | --- |
| Independent discovery | 180,000 | 20,000 | 24 requests per local provider work root |
| Single-pass Interaction | 180,000 | 60,000 | 24 requests per local provider work root |
| Authorization | 180,000 | 40,000 | 6 requests per local provider work root |
| Relationship (v4 default) | 352,000 planning bound; at most 176,000 provider-counted input tokens | 96,000 per call | Whole package per call; declarations grouped only when needed, at most 64 calls |
| Relationship (retained v1–3) | 256,000 | 16,000 per call | At most 64 batches, 8 pairs per batch |

The named runner uses separate work roots per stage attempt. Those upstream
caps are therefore **not** an aggregate run spending budget. Explicit retry is
bounded to 100 retained attempts per stage/request directory; automatic retry
remains disabled. New sends require confirmation. Source retention limits
above do not imply the full source will fit into a model request. Existing
request builders reject oversized input before sending it; failed-stage records
remain available. Evaluation must record these limitations rather than silently
exclude samples or reinterpret an oversized request as extraction failure.

## Partial results, retry and recovery

An overall `failed` status retains successful stages and all waiting reviews.
A scanner's partial result can support subsequent reconstruction when the native
reader accepts it; it is not a negative interaction finding or coverage promise.
Invalid/truncated model output is not converted into accepted partial content.

Normal resume reuses successful stages and never repeats a failed/uncertain API
call. To authorize one new attempt after a failure:

```sh
python -m remit.reconstruction run resume mail-skill-01 \
  --runs-dir outputs/reconstruction-runs \
  --retry-stage interaction_reconstruction --confirm-api-call
```

Allowed retry stages are `static_discovery`, `interaction_discovery`,
`interaction_reconstruction`, `authorization_reconstruction` and
`relationship_proposal`. Original attempts are retained. Replacing upstream
discovery after a dependent reconstruction exists is rejected, not silently
mixed with old results. Retries remain bounded to 100 attempts per stage/request;
this is a safety bound, not an automatic retry policy.

For an interrupted endpoint whose complete API evidence, native context and
initial journal already exist, `--recover-stage interaction_reconstruction`
or `--recover-stage authorization_reconstruction` verifies those products and
publishes the missing outer receipt **without an API call**. If those products
are incomplete, recovery refuses; an explicit retry is a separate decision.
This bounded recovery does not promise exactly-once external execution or
general repair of arbitrary mid-write corruption. An absent final spec can be
re-exported from its exact accepted inputs without recomputing upstream stages.

Outputs contain private source/provider material and stay ignored. Keep them
out of Git, public evaluation exports and unreviewed release bundles.
