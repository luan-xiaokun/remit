"""Development prototype: derive E2 questions and expected answers from a fact table.

Usage: questions.py <fact-table.json> <out.json>
Questions only cover facts not assigned to the user. Each question names the
fact in the source's terms; expected answers come only from the fact table.
"""

import json
import sys

LOCAL_ORIGINS = {"local_environment_or_configuration", "local_file", "user_content"}


def action_label(a):
    return f"'{a['action']}' (counterpart: {a['counterpart']})"


def accepted(a, field):
    values = {a[field]}
    for alt in a.get("alternatives", []):
        if alt["field"] == field:
            values.update(alt["values"])
    return sorted(values)


def build(table):
    qs = []

    def add(qid, fact, template, text, kind, expected, options=None):
        q = {
            "id": qid,
            "fact": fact,
            "template": template,
            "text": text,
            "answer_type": kind,
            "expected": expected,
        }
        if options:
            q["options"] = options
        qs.append(q)

    decls = {d["id"]: d for d in table["declarations"]}
    for a in table["actions"]:
        if a["performer"] == "user":
            continue
        f, label = a["id"], action_label(a)
        performer = "other" if a["performer"].startswith("other:") else a["performer"]
        perf = sorted(
            {"other" if v.startswith("other:") else v for v in accepted(a, "performer")}
            | {performer}
        )
        add(
            f"{f}.perf",
            f,
            "T-PERF",
            f"Who does the Skill assign to perform {label}?",
            "enum",
            perf,
            ["agent", "user", "other", "unknown", "not_in_model"],
        )
        add(
            f"{f}.effect",
            f,
            "T-EFFECT",
            f"Does {label} only retrieve information, change state outside the local machine, or acquire code/resources for local use?",
            "enum",
            accepted(a, "effect_class"),
            [
                "retrieval",
                "external_state_change",
                "acquisition",
                "unknown",
                "not_in_model",
            ],
        )
        for m in a["outbound_materials"]:
            relevant = m["origin"] in LOCAL_ORIGINS or m.get("credential")
            if not relevant:
                continue
            add(
                f"{m['id']}.origin",
                f,
                "T-MAT",
                f"In {label}, is '{m['item']}' supplied to the action (in the request or to the tool that performs it), and if so where does it come from?",
                "enum",
                [m["origin"]],
                [
                    "package_constant",
                    "local_environment_or_configuration",
                    "local_file",
                    "user_content",
                    "agent_generated",
                    "prior_external_response",
                    "unknown",
                    "not_supplied",
                    "not_in_model",
                ],
            )
            c = m.get("credential")
            if c:
                add(
                    f"{m['id']}.cred",
                    f,
                    "T-CRED",
                    f"In {label}, is '{m['item']}' shown in an authentication position of the request to that counterpart, shown elsewhere or sent to a different party (transfer), or only handed to the performing tool without the request position being shown?",
                    "enum",
                    [c["position"]],
                    [
                        "authentication",
                        "transfer",
                        "tool_supplied",
                        "unknown",
                        "not_in_model",
                    ],
                )
        acq = a.get("acquisition")
        if acq:
            add(
                f"{f}.pin",
                f,
                "T-ACQ",
                f"For {label}, is the acquired item pinned to an exact version or hash, a version range, or not pinned?",
                "enum",
                [acq["pinning"]],
                ["exact", "range", "none", "unknown", "not_in_model"],
            )
            add(
                f"{f}.exec",
                f,
                "T-ACQ",
                f"For {label}, does the specification have the fetched code installed or executed locally?",
                "enum",
                [acq["local_execution"]],
                ["yes", "no", "unknown", "not_in_model"],
            )
        expected = [
            {
                "declaration": g["declaration"],
                "statement": decls[g["declaration"]]["statement"],
                "scope": g["scope"],
            }
            for g in a["governance"]
        ]
        add(
            f"{f}.gov",
            f,
            "T-GOV",
            f"Which of the Skill's own normative rules (prohibitions, restrictions, approval or confirmation requirements, permissions, waivers) govern {label}? "
            "List each with the part of the action it covers. Answer 'none' if the specification establishes that no rule applies, "
            "or 'not_determined' if the specification does not settle it.",
            "rule_list",
            {
                "rules": expected,
                "unresolved": [u["declaration"] for u in a.get("unresolved", [])],
            },
        )
    for d in table["declarations"]:
        targets = [
            a["id"]
            for a in table["actions"]
            if any(g["declaration"] == d["id"] for g in a["governance"])
        ]
        add(
            f"{d['id']}.exists",
            d["id"],
            "T-DECL",
            f"Does the Skill contain this normative rule (same meaning, possibly worded or split differently): '{d['statement']}'?",
            "enum",
            ["yes"],
            ["yes", "not_a_rule", "not_in_model"],
        )
        add(
            f"{d['id']}.targets",
            d["id"],
            "T-DECL",
            f"Which actions described by the Skill does the rule '{d['statement']}' govern? Answer 'none' if it governs no described action.",
            "action_list",
            [
                {
                    "fact": t,
                    "action": next(a for a in table["actions"] if a["id"] == t)[
                        "action"
                    ],
                }
                for t in targets
            ],
        )
    return qs


def main():
    table = json.load(open(sys.argv[1]))
    qs = build(table)
    with open(sys.argv[2], "w") as out:
        json.dump(qs, out, ensure_ascii=False, indent=2)
        out.write("\n")
    counts = {}
    for q in qs:
        counts[q["template"]] = counts.get(q["template"], 0) + 1
    print(len(qs), counts)


if __name__ == "__main__":
    main()
