# Interactions

This package contains source/evidence support and the selected
[direct single-pass reconstruction](#direct-single-pass-reconstruction).
Current human add/edit/split/merge, decisions and accepted snapshots use
[the common curation package](../reconstruction/README.md).
The three conceptual models remain frozen.

## What remains here

- `prepare.py`: byte-faithful code views (`views_for`) used by named runs.
- `native.py` and `rules/`: Semgrep/CodeQL scanning and deterministic normalization
  into source-bound evidence and observations, called by named runs. No package
  code is executed.
- `common.py`, `schema.py`, `semantics.py`: native record validation, canonical
  identity, provenance and exact-revision checks, used by named runs.
- `guidance.py` and `prompts.py`: existing discovery and shared reconstruction
  guidance. `instructions.py` owns the selected full-scope reconstruction prompt.
- `contract.py`: result accounting around the unchanged v0.2 candidate form.
- `single_pass.py`: the selected reconstruction request (`request_for`, `PROMPT`,
  `Reconstruction`). Named runs (`src/remit/reconstruction/upstream.py`) send and
  replay it. `tests/unit/test_interactions_contract.py` covers result accounting.
- `provider.py`: bounded single-attempt calls and exact request/response loading.
  Synthetic tests retain model/effort isolation, budgets and no-retry behavior.
- `cli.py` and `report.py` (discovery, packet replay/render, one-candidate
  edit/decide/materialize, reports) and the standalone freeze/run/replay helpers
  in `single_pass.py` were removed on 2026-10-10. Named runs perform discovery
  and reconstruction; `upstream.reconstruction_payload` builds the payload.

Native tool reports stay heterogeneous. Adapters normalize; model/reviewer
interpretations retain their own provenance. Mechanical checks validate shape,
identity and references, not business meaning, complete extraction, runtime
execution or safety. No recommendation grants human admission.

## Direct single-pass reconstruction

`single_pass.request_for(payload)` builds the exact request; named runs send it
once and replay it from the retained request/response.

One Sol/xhigh call receives source and observations. It returns the ordinary
v0.2 candidate form plus concise `action_dispositions`: reconstructed, excluded
or unresolved, with candidate/observation references. This is output accounting,
not screening, another human gate or proof that every source action was found.

`contract.compile_result()` checks declared-action/candidate accounting, valid
references and existing component-local material participation. Derived-valued
facts need a represented nonempty value and observation support. These checks
do not prove semantic fidelity. `review_obligations` surfaces field questions,
not errors or human decisions. Replay recompiles the result from its original
proposal and observations.

The English prompt keeps conditional branches, service/account/resource roles,
symbolic values, source-described computation and participation locations distinct.
It prescribes no screening sequence, extra review call or automatic repair loop.
Migration into this directory preserves prompt, request and compiled-result bytes.

Historical manifests bind old code paths; the code changes here do not
authorize rewriting them. Use the original checkout for old runs. Human curation
and accepted snapshots remain in `src/remit/reconstruction/`.

## Removed methods

The separate screening/expansion implementation, same-model comparison runner,
and single-call hierarchical treatment are removed with their dedicated tests.
The original `propose`, `assist` and `repair_encoding` generation functions and
the unused review-generation prompt are also removed. Calling an old command
is rejected; it is not silently redirected to a different method or model.
Discovery remains available through named runs, but no new LLM-review or
repair call is part of the selected reconstruction path.

The historical advice form (`schema.ReviewAssistance`), the native packet
review state machine (`semantics.review_state`, `materialize`,
`revise_candidate`), the four-case `prepare.prepare` selection and the
standalone `native.py`/`prepare.py` scripts were removed on 2026-10-10 with
their tests; named runs never called them.

Use each run's exact original code for replay; do not rewrite its manifest
after a code change.

## Commands

Scanning and reconstruction run only through named runs
(`python -m remit.reconstruction run ...`). The former
`cli.py discover|replay|render|edit|decide|materialize` commands and the
standalone scanning script are removed.

## Offline verification and evidence boundary

```sh
uv run pytest -q tests/unit/test_interactions.py tests/unit/test_interactions_contract.py
uv run ruff check src/remit/interactions
uv run ruff format --check src/remit/interactions
```

The test command in the top-level README runs the combined suite.
Tests use synthetic source/transport/review fixtures, not live model calls or
research-case decisions. Raw reports, selected source, responses and journals
stay under ignored `outputs/`; never stage them as portable design material.
Source and credential checks are bounded guards, not proof that arbitrary
input is safe to publish. No new study run or human admission is implied.
