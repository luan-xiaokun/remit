# Formal case study with TLA+

Two hand-written TLA+ models are checked with TLC against properties taken from reviewed specifications (S1R). Each state machine is taken from source: the bybit model from the control flow of the packaged `trade.py`, and the monad model from the procedures in SKILL.md. The properties come from S1R declarations, from SKILL.md sentences that S1R does not hold, from a script comment, or from expectations the analyst proposes. Each model element denotes a fact of the static specification, not an observed runtime event. A verdict states whether the specification or its packaged script contains a path, within the model and under its stated reading.

| File | Role |
| --- | --- |
| `bybit_trade/BybitTrade.tla` | Package 18-bybit-trade, declarations checked against a script. The state machine is the control flow of the packaged `trade.py`, read as a source artifact. Properties come from S1R declarations D3-D8, from SKILL.md sentences that S1R does not hold, from a script comment, or from analyst expectations. |
| `monad_development/MonadRecipes.tla` | Package 16-monad-development, used as boundary material rather than a standalone case. The state machine covers the wallet set-up, the Deployment Workflow section, the ERC20 example and the verification recipe. Properties come from S1R declarations D1-D4 and one SKILL.md sentence. |
| `run_case.py` | Writes one TLC configuration per check, runs TLC, and compares each verdict with its expectation. It requires every property expected to hold to name reachability checks that are reachable. It also renders counterexample traces. |

`run_case.py` and the model comments label every property with its origin. A note marks a verdict that follows from the shape of the source alone (structural), from the absence of any step the property could constrain (vacuous), or from how a value is encoded (encoding).

Reproduce with Java and `tla2tools.jar` (TLC 2026.05.26 was used):

```sh
TLA2TOOLS=/path/to/tla2tools.jar python3 experiments/formal_case/run_case.py outputs/formal-case-v3-20261012
```

The output directory gets, for every check, its config, log and trace. It also gets copies of the models, their hashes, `results.json` and the tool versions. The script exits with status 1 if any verdict differs from its expectation, or if any expected-to-hold property lacks a reachable guarded path.
