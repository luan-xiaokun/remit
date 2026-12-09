# Evaluation experiments

Tools used to evaluate Remit for the paper. They are not part of the installed
`remit` package and do not import it.

| Path | Role |
| --- | --- |
| `purpose_eval/` | Purpose-based evaluation instruments: reference fact tables and adjudication pages, questions, answering, grading, and the one-step baseline. |
| `formal_case/` | Two hand-written TLA+ models of reviewed specifications, checked with TLC. |

Each directory has its own README. Inputs and results stay under the ignored
`outputs/` directory; local research assets under `eval/cases/`, `eval/gold/`,
`eval/manifests/` and `eval/results/` are ignored as well.
