# Purpose-based evaluation instruments (v1, frozen 2026-10-06)

Prototype instruments for the purpose-based evaluation of reconstructed
specifications. They were iterated on the five development packages only.

| File | Role |
| --- | --- |
| `fact_table_prompt.md` | Instruction for drafting a source fact table from package source only |
| `run_fact_table.py` | Calls DeepSeek (no tools, source text only) and validates evidence spans and enums |
| `merge_samples.py`, `key_diff.py` | Merge two samples by cited source lines; show sample differences |
| `questions.py` | Mechanical question templates and expected answers from a fact table |
| `spec_view.py`, `ref_view.py` | Answering views of a system export and of a human core reference |
| `answer.py` | Answer from one model view (DeepSeek) or from source (baseline, GPT) |
| `grade.py` | Grade against the fact table, blind list matching, blind adjudication sheet |
| `adjudication_page.py`, `adjudication_rules.py` | Local blind adjudication page with plain-language rules |

Scripts expect to run from this directory with `DEEPSEEK_API_KEY` /
`OPENAI_API_KEY` set; outputs belong under the ignored `outputs/` tree.

## Revision after freeze (2026-10-08)

Empty-model calibration on the formal packages, before any scored object was
answered, showed DeepSeek answering "none" to 81 of 387 list questions about
elements absent from an empty specification. The model-view instruction now
states that list questions about absent elements are answered "not_in_model".
After the change the empty model answers "not_in_model" to all 387 questions.
The grader already scores "not_in_model" as absent; questions and keys are unchanged.

## Scanner baselines (2026-10-08)

`answer.py report|report2` answers from a scanner report (findings F1, F2, ...)
with the same rules as a model view. The scanners report neither external state
change nor the presence of normative rules, so they are asked only T-MAT, T-CRED
and T-ACQ; the grader scores other templates `not_applicable`, outside the
adjudication sheet.
