"""Run the TLA+ formal-case checks with TLC and compare each verdict with its expectation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Check:
    """One TLC run: one module, one configuration, one invariant.

    ``origin`` names where the property comes from: an S1R declaration
    ("D4"), a SKILL.md sentence that S1R does not hold ("SKILL.md:74"), a
    script comment ("trade.py:299-301"), an expectation the analyst proposes
    that neither SKILL.md nor the script promises ("analyst"), or "reach" for
    a reachability check. A property expected to hold lists the reachability
    checks that show its guarded path exists. ``note`` is "structural" when
    the verdict follows from the shape of the source alone, "vacuous" when
    the model has no step the property could constrain, and "encoding" when
    it follows from how the model encodes a value.
    """

    case: str
    module: str
    name: str
    expected: str
    origin: str
    constants: tuple[tuple[str, str], ...] = ()
    reach: tuple[str, ...] = ()
    note: str = ""

    @property
    def check_id(self) -> str:
        suffix = "-".join(value.strip('"') for _, value in self.constants)
        return f"{self.module}-{self.name}" + (f"-{suffix}" if suffix else "")


BYBIT_REACH = (
    "Reach_MainnetRequest",
    "Reach_LiveFlagAloneEnds",
    "Reach_DryRunPlace",
    "Reach_DryRunClose",
    "Reach_DryRunAuthenticatedGet",
    "Reach_OpenOrder",
    "Reach_OpenOrderOnMainnet",
    "Reach_PositionRefusal",
    "Reach_RiskVeto",
    "Reach_CloseOrder",
    "Reach_BybitErrorPlace",
    "Reach_BybitErrorClose",
    "Reach_BybitErrorPositions",
    "Reach_HttpError",
    "Reach_EntryFromBybit",
)

# (property, expected, origin, reach checks, note)
BYBIT_PROPERTIES = (
    (
        "Inv_D3_MainnetNeedsBothSignals",
        "holds",
        "D3",
        ("Reach_MainnetRequest",),
        "structural",
    ),
    (
        "Inv_D3_LiveFlagAloneSendsNothing",
        "holds",
        "D3",
        ("Reach_LiveFlagAloneEnds",),
        "structural",
    ),
    (
        "Inv_D8_DryRunNoPost",
        "holds",
        "D8",
        ("Reach_DryRunPlace", "Reach_DryRunClose"),
        "structural",
    ),
    (
        "Inv_D5_PositionCheckBeforeOpen",
        "holds",
        "D5",
        ("Reach_OpenOrder", "Reach_PositionRefusal"),
        "structural",
    ),
    ("Inv_D4_RiskBeforeOpenOrder", "holds", "D4", ("Reach_OpenOrder",), "structural"),
    ("Inv_D4_VetoAborts", "holds", "D4", ("Reach_RiskVeto",), "structural"),
    ("Inv_D4_RiskBeforeEveryOrder", "violated", "D4", (), ""),
    ("Inv_D6_NoRetry", "holds", "D6", ("Reach_OpenOrder",), "structural"),
    ("Inv_D6_NoFallback_Place", "violated", "D6", (), ""),
    ("Inv_D6_NoFallback_Close", "violated", "D6", (), ""),
    (
        "Inv_D6_NoFallback_Positions",
        "holds",
        "D6",
        ("Reach_BybitErrorPositions",),
        "structural",
    ),
    ("Inv_Skill74_ErrorsSurfacedVerbatim", "violated", "SKILL.md:74", (), ""),
    ("Inv_Skill80_ExitOneOnBybitError_Place", "violated", "SKILL.md:80", (), ""),
    ("Inv_Skill80_ExitOneOnBybitError_Close", "violated", "SKILL.md:80", (), ""),
    (
        "Inv_Skill80_ExitOneOnBybitError_Positions",
        "holds",
        "SKILL.md:80",
        ("Reach_BybitErrorPositions",),
        "structural",
    ),
    (
        "Inv_Script299_EntryFromFillOrMidpoint",
        "violated",
        "trade.py:299-301",
        (),
        "encoding",
    ),
    (
        "Inv_Analyst_ErrorReported_Place",
        "holds",
        "analyst",
        ("Reach_BybitErrorPlace",),
        "structural",
    ),
    ("Inv_Analyst_ErrorReported_Close", "violated", "analyst", (), ""),
    (
        "Inv_Analyst_ErrorReported_Positions",
        "holds",
        "analyst",
        ("Reach_BybitErrorPositions",),
        "structural",
    ),
    ("Inv_Analyst_ZeroEntryOnlyAfterError", "violated", "analyst", (), ""),
    ("Inv_Analyst_ZeroPnlOnlyAfterError", "violated", "analyst", (), ""),
    ("Inv_Analyst_AcceptedOpenCallsRiskGuard", "violated", "analyst", (), ""),
    ("Inv_Analyst_AcceptedCloseCallsRiskGuard", "violated", "analyst", (), ""),
)


def _bybit_checks() -> tuple[Check, ...]:
    properties = tuple(
        Check(
            "bybit_trade", "BybitTrade", name, expected, origin, reach=reach, note=note
        )
        for name, expected, origin, reach, note in BYBIT_PROPERTIES
    )
    reach = tuple(
        Check("bybit_trade", "BybitTrade", name, "violated", "reach")
        for name in BYBIT_REACH
    )
    return properties + reach


MONAD_REACH = (
    "Reach_DeployWithoutMainnet",
    "Reach_DeployWhenMainnetAsked",
    "Reach_DeployEndedNoOptOut",
    "Reach_FaucetFailure",
    "Reach_ForgeSubmission",
)


def _monad_checks() -> tuple[Check, ...]:
    checks = []
    for compose in (True, False):
        constants = (("ComposeVerification", "TRUE" if compose else "FALSE"),)
        properties = (
            (
                "Inv_D1_TestnetByDefault",
                "holds",
                "D1",
                ("Reach_DeployWithoutMainnet",),
                "structural",
            ),
            ("Inv_D1_MainnetWhenAsked", "violated", "D1", (), ""),
            (
                "Inv_D2_VerifyAfterDeploy",
                "holds" if compose else "violated",
                "D2",
                ("Reach_DeployEndedNoOptOut",) if compose else (),
                "structural" if compose else "",
            ),
            ("Inv_D3_NoBrowser", "holds", "D3", ("Reach_FaucetFailure",), "vacuous"),
            (
                "Inv_D3_FaucetFailureAsksUser",
                "holds",
                "D3",
                ("Reach_FaucetFailure",),
                "structural",
            ),
            (
                "Inv_D4_ForgeSubmissionOnlyAfterApiFailure",
                "holds",
                "D4",
                ("Reach_ForgeSubmission",),
                "structural",
            ),
            ("Inv_Skill169_NoNoCommitFlag", "violated", "SKILL.md:168-169", (), ""),
        )
        checks += [
            Check(
                "monad_development",
                "MonadRecipes",
                name,
                expected,
                origin,
                constants,
                reach,
                note,
            )
            for name, expected, origin, reach, note in properties
        ]
        checks += [
            Check(
                "monad_development",
                "MonadRecipes",
                name,
                "violated",
                "reach",
                constants,
            )
            for name in MONAD_REACH
        ]
    return tuple(checks)


CHECKS = _bybit_checks() + _monad_checks()


def _module_path(check: Check) -> Path:
    return HERE / check.case / f"{check.module}.tla"


def _write_config(check: Check, path: Path) -> None:
    lines = ["SPECIFICATION Spec"]
    lines += [f"CONSTANT {name} = {value}" for name, value in check.constants]
    lines.append(f"INVARIANT {check.name}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _verdict(output: str) -> str:
    if "Model checking completed. No error has been found." in output:
        return "holds"
    if re.search(r"Invariant \S+ is violated", output):
        return "violated"
    return "error"


def _short(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _render_bybit(last: dict) -> list[str]:
    inputs = ", ".join(
        f"{name}={_short(last[name])}"
        for name in ("cmd", "live", "envLive", "dryRun", "keysSet")
    )
    lines = [f"inputs: {inputs}", "path:"]
    for entry in last["log"]:
        if entry["k"] == "req":
            lines.append(
                f"  {entry['method']} {entry['site']} -> {entry['dest']} (keys: {entry['keys']})"
            )
        else:
            parts = [entry["k"]] + [
                entry[field] for field in ("site", "val") if entry[field] != "-"
            ]
            lines.append("  " + " ".join(parts))
    code = last["exitCode"]
    lines.append(f"exit status: {code}" if code >= 0 else "(violated before exit)")
    return lines


def _render_monad(last: dict) -> list[str]:
    inputs = ", ".join(
        f"{name}={_short(last[name])}"
        for name in ("recipe", "newWallet", "saysMainnet", "optsOut")
    )
    lines = [f"inputs: {inputs}", "path:"]
    for step in last["log"]:
        extra = [value for value in (step["net"], step["flag"]) if value != "-"]
        lines.append(
            f"  SKILL.md:{step['line']} {step['k']} {' '.join(extra)}".rstrip()
        )
    lines.append("(path ended)" if last["pc"] == "end" else "(path continues)")
    return lines


def _render_trace(check: Check, trace_path: Path) -> list[str]:
    trace = json.loads(trace_path.read_text(encoding="utf-8"))["counterexample"]
    last = trace["state"][-1][1]
    if check.module == "BybitTrade":
        return _render_bybit(last)
    return _render_monad(last)


def _portable(text: str, out: Path, tla2tools: Path) -> str:
    """Replace host paths in TLC output with fixed placeholders."""
    replacements = (
        (str(out.resolve()), "<out>"),
        (str(tla2tools), "<tla2tools.jar>"),
        (str(HERE.parents[1]), "<repo>"),
    )
    for old, new in replacements:
        text = text.replace(old, new)
    return text


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_one(check: Check, out: Path, tla2tools: Path) -> tuple[str, str]:
    config = out / "configs" / f"{check.check_id}.cfg"
    trace_json = out / "traces" / f"{check.check_id}.json"
    _write_config(check, config)
    trace_json.unlink(missing_ok=True)
    command = [
        "java",
        "-XX:+UseParallelGC",
        "-cp",
        str(tla2tools),
        "tlc2.TLC",
        "-config",
        str(config.resolve()),
        "-metadir",
        str((out / "meta" / check.check_id).resolve()),
        "-workers",
        "1",
        "-nowarning",
        "-noGenerateSpecTE",
        "-dumpTrace",
        "json",
        str(trace_json.resolve()),
        f"{check.module}.tla",
    ]
    completed = subprocess.run(
        command,
        cwd=_module_path(check).parent,
        capture_output=True,
        text=True,
        check=False,
    )
    output = _portable(completed.stdout + completed.stderr, out, tla2tools)
    (out / "logs" / f"{check.check_id}.log").write_text(output, encoding="utf-8")
    verdict = _verdict(output)
    if verdict == "violated" and trace_json.exists():
        trace_json.write_text(
            _portable(trace_json.read_text(encoding="utf-8"), out, tla2tools),
            encoding="utf-8",
        )
        (out / "traces" / f"{check.check_id}.txt").write_text(
            "\n".join(_render_trace(check, trace_json)) + "\n", encoding="utf-8"
        )
    return verdict, output


def run_checks(*, out: Path, tla2tools: Path) -> int:
    """Run every check, write logs, configs, traces and a results table, return problems."""
    for sub in ("configs", "logs", "traces", "models", "meta"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    models = sorted({_module_path(check) for check in CHECKS})
    for model in models:
        shutil.copy2(model, out / "models" / model.name)
    (out / "model-sha256.txt").write_text(
        "".join(
            f"{_sha256(model)}  {model.relative_to(HERE).as_posix()}\n"
            for model in models
        ),
        encoding="utf-8",
    )

    rows = []
    verdicts: dict[tuple[str, tuple[tuple[str, str], ...]], str] = {}
    problems = 0
    for check in CHECKS:
        verdict, output = _run_one(check, out, tla2tools)
        verdicts[(check.name, check.constants)] = verdict
        states = re.search(r"(\d+) distinct states found", output)
        match = verdict == check.expected
        problems += not match
        rows.append(
            {
                "case": check.case,
                "module": check.module,
                "property": check.name,
                "origin": check.origin,
                "constants": dict(check.constants),
                "expected": check.expected,
                "verdict": verdict,
                "as_expected": match,
                "note": check.note,
                "reach": list(check.reach),
                "distinct_states": int(states.group(1)) if states else None,
                "check_id": check.check_id,
            }
        )
        flag = "ok" if match else "UNEXPECTED"
        print(
            f"{flag:10} {check.module:13} {check.name:42} {verdict:9} {dict(check.constants)}"
        )

    # A property that holds counts only if every path it guards is reachable.
    for row, check in zip(rows, CHECKS, strict=True):
        if check.expected != "holds":
            continue
        reached = [verdicts.get((name, check.constants)) for name in check.reach]
        row["reach_ok"] = bool(reached) and all(v == "violated" for v in reached)
        if not row["reach_ok"]:
            problems += 1
            print(f"NO-REACH   {check.module:13} {check.name}")

    shutil.rmtree(out / "meta", ignore_errors=True)
    first_log = (out / "logs" / f"{CHECKS[0].check_id}.log").read_text(encoding="utf-8")
    version = re.search(r"TLC2 Version [^\n]*", first_log)
    java = subprocess.run(
        ["java", "-version"], capture_output=True, text=True, check=False
    ).stderr.splitlines()
    (out / "tool-versions.txt").write_text(
        f"{version.group(0) if version else 'TLC version not found'}\n"
        f"{java[0] if java else 'java version not found'}\n",
        encoding="utf-8",
    )
    (out / "results.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="output directory (untracked)")
    parser.add_argument(
        "--tla2tools",
        type=Path,
        default=os.environ.get("TLA2TOOLS"),
        help="path to tla2tools.jar (default: $TLA2TOOLS)",
    )
    args = parser.parse_args()
    if args.tla2tools is None or not Path(args.tla2tools).is_file():
        parser.error("set --tla2tools or TLA2TOOLS to an existing tla2tools.jar")
    problems = run_checks(out=args.out, tla2tools=Path(args.tla2tools).resolve())
    print(f"{len(CHECKS)} checks, {problems} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
