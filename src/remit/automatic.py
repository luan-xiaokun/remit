"""The automatic result of a run (the method without a human reviewer).

The automatic result is built on a fork of the run, so the run itself stays open
for guided review. On the fork, in order:
  1. every interaction candidate is accepted (reviewer "auto:accept-all");
  2. the declaration check keeps or drops each declaration candidate
     (reviewer "auto:declaration-check"; one model call);
  3. relationship linking runs on the accepted endpoints (model calls);
  4. every relationship proposal is accepted (reviewer "auto:accept-all");
  5. every pair still unexamined is closed as not applicable (reviewer
     "auto:closure");
  6. the specification is exported and the deterministic field rules applied.
Outputs, under the fork's run directory method/: automatic-spec.json and
declaration-check/; under the original run's method/: suggestions.json (the
declaration verdicts and rule-set fields shown on the guided review page).
"""

import json
import shutil
from pathlib import Path

from remit.declaration_check.check import check
from remit.field_rules.apply import apply as apply_field_rules
from remit.guided_review.suggestions import build as build_suggestions
from remit.reconstruction.orchestration import (
    export_specification,
    resume_run,
    run_status,
)
from remit.reconstruction.run_curation import (
    apply_run_review_packet,
    build_run_review_packet,
)

# Review and later-stage records that a fork starts without.
FORK_EXCLUDE = (
    "reviews",
    "endpoint-history",
    "relationship-attempts",
    "specifications",
    "review-web",
    "field-judgments",
    "method",
)
ACCEPT_ALL = "auto:accept-all"
CHECKER = "auto:declaration-check"
CLOSURE = "auto:closure"


def fork_run(runs_root, name, fork_root):
    """Copy a run up to its extraction stages; reviews and later records are left out."""
    source = Path(runs_root) / name
    target = Path(fork_root) / name
    if target.exists():
        raise FileExistsError(f"{target} exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        source,
        target,
        symlinks=True,
        ignore=lambda folder, names: [
            n for n in names if Path(folder) == source and n in FORK_EXCLUDE
        ],
    )
    return target


def _decide_all(runs_root, name, kind, decide):
    packet = build_run_review_packet(runs_root, name, kind=kind)
    view = packet["view"]
    if kind == "relationship":
        subjects = sorted(
            {r for pair in view["worklist"] for r in pair["outstanding_revision_refs"]}
        )
    else:
        subjects = list(view["unreviewed"]) + list(view["deferred"])
    actions = [a for a in (decide(s) for s in subjects) if a]
    if actions:
        apply_run_review_packet(runs_root, name, packet={**packet, "actions": actions})
    return len(actions)


def _close_open_pairs(runs_root, name):
    packet = build_run_review_packet(runs_root, name, kind="relationship")
    open_pairs = {}
    for pair in packet["view"]["worklist"]:
        if (
            pair["status"] == "unexamined"
            and not pair["accepted_revision_refs"]
            and not pair["outstanding_revision_refs"]
        ):
            open_pairs.setdefault(pair["authorization_ref"], []).append(
                pair["interaction_ref"]
            )
    actions = [
        {
            "kind": "closure",
            "authorization_ref": auth,
            "interaction_refs": refs,
            "reviewer": CLOSURE,
            "reason": "Automatic closure of pairs the linking step did not propose.",
        }
        for auth, refs in sorted(open_pairs.items())
    ]
    if actions:
        apply_run_review_packet(runs_root, name, packet={**packet, "actions": actions})
    return sum(len(a["interaction_refs"]) for a in actions)


def build_automatic(runs_root, name, fork_root):
    """Build the automatic result of an extracted run; makes model calls."""
    runs_root, fork_root = Path(runs_root), Path(fork_root)
    fork = fork_run(runs_root, name, fork_root)
    log = {"run": name, "fork": str(fork)}
    log["interactions_accepted"] = _decide_all(
        fork_root,
        name,
        "interaction",
        lambda s: {
            "kind": "decision",
            "subject": s,
            "decision": "accept",
            "reviewer": ACCEPT_ALL,
            "reason": "Automatic result: every interaction candidate is kept.",
        },
    )
    packet = build_run_review_packet(fork_root, name, kind="authorization")
    verdicts = check(packet, fork / "method" / "declaration-check")["verdicts"]
    by_revision = {v["revision_id"]: v for v in verdicts}
    log["declarations"] = {
        "candidates": len(verdicts),
        "kept": sum(v["keep"] for v in verdicts),
    }
    _decide_all(
        fork_root,
        name,
        "authorization",
        lambda s: (
            {
                "kind": "decision",
                "subject": s,
                "decision": "accept" if by_revision[s]["keep"] else "reject",
                "reviewer": CHECKER,
                "reason": f"[{by_revision[s]['failed_test']}] {by_revision[s]['reason']}",
            }
            if s in by_revision
            else None
        ),
    )
    log["linking"] = resume_run(fork_root, name, confirm_api_call=True)["status"]
    log["proposals_accepted"] = _decide_all(
        fork_root,
        name,
        "relationship",
        lambda s: {
            "kind": "decision",
            "subject": s,
            "decision": "accept",
            "reviewer": ACCEPT_ALL,
            "reason": "Automatic result: every relationship proposal is kept.",
        },
    )
    log["closed_pairs"] = _close_open_pairs(fork_root, name)
    log["status"] = run_status(fork_root, name)["status"]
    spec = apply_field_rules(export_specification(fork_root, name), fork / "source")
    out = fork / "method" / "automatic-spec.json"
    out.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n")
    suggestions = build_suggestions(spec, fork / "method" / "declaration-check")
    target = runs_root / name / "method" / "suggestions.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(suggestions, ensure_ascii=False, indent=1) + "\n")
    log["outputs"] = {"automatic_spec": str(out), "suggestions": str(target)}
    return log
