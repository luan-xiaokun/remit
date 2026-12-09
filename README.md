# Remit: reconstructed Skill specifications

Remit treats a complete agent Skill package as a static behavioral
specification and reconstructs, with model calls and human review, a
source-anchored description of:

- the external interactions the Skill specifies (Interactions);
- the Skill's own declared rules, such as approval requirements, prohibitions
  and waivers (called Authorization Declarations in the code);
- which declared rules apply to which interactions (Relationships), giving
  declared-rule coverage for each specified interaction.

Results describe what the Skill specifies, omits or leaves ambiguous. They do
not claim that an agent will follow the Skill, that a user will approve, or that
a platform enforces anything.

## Setup

```console
uv sync --locked
```

Model calls use the OpenAI API and need `OPENAI_API_KEY`. Scanning uses
Semgrep/CodeQL when they are available in the tooling directory.

## Method

```console
remit extract PACKAGE --name NAME [--runs-dir DIR]
remit automatic NAME [--runs-dir DIR] [--automatic-dir DIR]
remit review NAME [--runs-dir DIR] [--reviewer R] [--port P]
remit link NAME [--runs-dir DIR]
remit export NAME --out FILE [--runs-dir DIR]
```

`extract` starts a named run and extracts Interaction and Declaration
candidates. `automatic` builds the automatic result on a fork of the run.
`review` opens the guided review page (round 1: endpoints; round 2, after
`link`: Relationships). `link` proposes Relationships between reviewed
endpoints. `export` writes the reviewed specification with the field rules and
the reviewer's field judgments applied. The default runs directory is
`outputs/reconstruction-runs`. From a checkout, run the commands as `uv run remit ...`.

## Named runs

```console
python -m remit.reconstruction run start PACKAGE --name NAME [--runs-dir DIR] [--confirm-api-call]
python -m remit.reconstruction run status NAME [--runs-dir DIR]
python -m remit.reconstruction run resume NAME [--runs-dir DIR]
python -m remit.reconstruction run review-packet NAME --kind KIND --output FILE
python -m remit.reconstruction run apply-review NAME --packet FILE [--human-confirmed]
python -m remit.reconstruction run export NAME --out FILE [--runs-dir DIR]
```

See `src/remit/reconstruction/orchestration.md` for run stages and pauses.

## Model settings

`src/remit/settings.py` sets the model, reasoning effort, timeout and output
limits for every model call. Retained requests are checked against these values
when a run is resumed, so a change applies to new runs.

## Layout

| Module | Role |
| --- | --- |
| `remit.cli` | The `remit` command: the five method steps above. |
| `remit.automatic` | The automatic result on a fork of a run, and the suggestions shown in guided review. |
| `remit.reconstruction` | Named runs, source binding, curation journals, accepted snapshots, the review pages, Relationship proposal and review (`relationship/`), and specification export. |
| `remit.interactions` | Source views, Semgrep/CodeQL scanning (`rules/`) and single-pass Interaction reconstruction. |
| `remit.declarations` | Authorization Declaration form, prompt and transport. |
| `remit.guided_review` | The guided review page on top of the automatic result, and the reviewed-specification export. |
| `remit.field_rules` | Deterministic field rules applied to a specification. |
| `remit.declaration_check` | An independent keep/drop check over declaration candidates. |
| `remit.storage` | Canonical JSON and write-once record storage. |
| `remit.settings` | Model, reasoning effort, timeout and output limits for every model call. |

Imports point one way: `cli` uses `automatic` and `guided_review`; these use
`field_rules`, `declaration_check` and `reconstruction`; `reconstruction` uses
`declarations` and `interactions`; `storage` and `settings` sit at the bottom.
`experiments/` holds the evaluation tools used for the paper; it is not part of
the installed package.

## Tests

```console
uv run pytest -q
uv run ruff check src tests experiments
uv run ruff format --check .
```

Tests use synthetic fixtures and make no model calls. The browser checks under
`tests/browser/` need Node.js and a local Playwright Chromium; they run only
when `PLAYWRIGHT_MODULE` is set.

## Formal case

`experiments/formal_case/` holds two hand-written TLA+ models that project parts of
reviewed specifications and are checked with TLC; see its README.

## Local-only material

This repository contains code and synthetic test fixtures only. Skill packages,
run data under `outputs/` (which may contain complete source text), reference
annotations under `eval/cases/`, `eval/gold/`, `eval/manifests/` and
`eval/results/`, and `config/*.local.yaml` stay local and are ignored by Git.

The Skill packages used in the evaluation are listed, with their upstream
locations and file hashes, in `packages/README.md`.

## License

MIT; see `LICENSE`.
