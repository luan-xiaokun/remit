"""Development prototype: grade answers against the key and extract blind adjudication items.

Usage: grade.py <package-e2-dir> <fact-table.json> <model-name> [<model-name> ...]
Reads <dir>/questions.json and <dir>/ans-<model>/answers.json. List answers are
normalized to key ids by one blind matching call (answer sources hidden).
Writes grades.json, adjudication-sheet.json (blind) and adjudication-key.json.
"""

import json
import os
import random
import sys
from pathlib import Path

from openai import OpenAI

MATCH_TASK = """You normalize free-text answers to reference ids. You get the reference
declarations (D*) and actions (F*) of one Skill, and a list of answers. Each
answer has a kind: "rules" items must be matched only to D* ids, "actions" items
only to F* ids. For each answer item, return the id it denotes, or, if it
denotes nothing of that kind in the reference, "NEW: <label>" where <label> is a
short canonical English description. Items from different answers that mean the
same thing must get exactly the same label. Match by meaning, not wording; a
partial or narrower statement of the same rule still matches. Return JSON
{"<answer id>": ["D1", "NEW: <label>", ...], ...} with one entry per item, in order."""


def normalize_lists(table, items, out):
    if not items:
        return {}
    reference = {
        "declarations": [
            {"id": d["id"], "statement": d["statement"], "target": d["target"]}
            for d in table["declarations"]
        ],
        "actions": [
            {"id": a["id"], "action": a["action"], "counterpart": a["counterpart"]}
            for a in table["actions"]
        ],
    }
    payload = {"reference": reference, "answers": items}
    client = OpenAI(
        api_key=os.environ["DEEPSEEK_API_KEY"], base_url="https://api.deepseek.com"
    )
    request = {
        "model": "deepseek-v4-pro",
        "response_format": {"type": "json_object"},
        # 32000 unless overridden for one run (supplement package 21, 2026-10-10).
        "max_tokens": int(os.environ.get("GRADE_MATCH_MAX_TOKENS", "32000")),
        "messages": [
            {"role": "system", "content": MATCH_TASK},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    }
    response = client.chat.completions.create(**request)
    (out / "match-request.json").write_text(
        json.dumps(request, ensure_ascii=False, indent=1)
    )
    (out / "match-response.json").write_text(response.model_dump_json(indent=1))
    return json.loads(response.choices[0].message.content)


def main():
    folder, table = Path(sys.argv[1]), json.load(open(sys.argv[2]))
    models = sys.argv[3:]
    questions = json.load(open(folder / "questions.json"))
    answers = {m: json.load(open(folder / f"ans-{m}" / "answers.json")) for m in models}
    rng = random.Random(20260928)

    # Blind list normalization: collect all list answers under random ids.
    items, owner = {}, {}
    for q in questions:
        if q["answer_type"] == "enum":
            continue
        for m in models:
            a = answers[m].get(q["id"], {}).get("answer")
            if isinstance(a, list) and a:
                rid = f"r{len(items) + 1}"
                items[rid] = {
                    "kind": "rules" if q["answer_type"] == "rule_list" else "actions",
                    "items": [x.get("rule") if isinstance(x, dict) else x for x in a],
                }
                owner[(q["id"], m)] = rid
    order = list(items)
    rng.shuffle(order)
    matched = normalize_lists(table, [{"id": r, **items[r]} for r in order], folder)

    def norm(q, m):
        a = answers[m].get(q["id"], {}).get("answer")
        if q["answer_type"] == "enum":
            return a
        if isinstance(a, list):
            rid = owner.get((q["id"], m))
            ids = matched.get(rid, [])
            raw = items[rid]["items"] if rid else []
            named = {i for i in ids if not i.startswith("NEW")}
            # same-meaning extra items share the matcher's label, so they form one candidate
            named |= {
                i if i.startswith("NEW:") else f"NEW: {t}"
                for i, t in zip(ids, raw)
                if i.startswith("NEW")
            }
            return sorted(named) if a else "none"
        return a  # 'none', 'not_determined', 'not_in_model'

    def expected(q):
        if q["answer_type"] == "enum":
            return q["expected"]
        if q["answer_type"] == "rule_list":
            ids = sorted(r["declaration"] for r in q["expected"]["rules"])
        else:
            ids = sorted(x["fact"] for x in q["expected"])
        return [ids if ids else "none"]

    grades, sheet, hidden = [], [], {}
    for q in questions:
        exp = expected(q)
        row = {"id": q["id"], "template": q["template"], "expected": exp, "answers": {}}
        candidates = {json.dumps(exp[0], ensure_ascii=False): ["key"]}
        for m in models:
            n = norm(q, m)
            verdict = (
                "agree"
                if n in exp
                else (
                    "absent"
                    if n == "not_in_model"
                    # question type outside what the object covers (B3 scanners)
                    else ("not_applicable" if n == "not_applicable" else "disagree")
                )
            )
            row["answers"][m] = {"normalized": n, "verdict": verdict}
            if verdict == "disagree":
                candidates.setdefault(json.dumps(n, ensure_ascii=False), []).append(m)
        grades.append(row)
        if len(candidates) > 1:
            labels = list(candidates)
            rng.shuffle(labels)
            item_id = f"{folder.name}:{q['id']}"
            sheet.append(
                {
                    "item": item_id,
                    "question": q["text"],
                    "options": q.get("options"),
                    "candidates": {
                        chr(65 + i): json.loads(v) for i, v in enumerate(labels)
                    },
                }
            )
            hidden[item_id] = {chr(65 + i): candidates[v] for i, v in enumerate(labels)}
    summary = {}
    for m in models:
        counts = {}
        for row in grades:
            v = row["answers"][m]["verdict"]
            counts[v] = counts.get(v, 0) + 1
        summary[m] = counts
    for name, value in (
        ("grades.json", grades),
        ("adjudication-sheet.json", sheet),
        ("adjudication-key.json", hidden),
    ):
        (folder / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=1) + "\n"
        )
    print(
        json.dumps(
            {
                "package": folder.name,
                "questions": len(questions),
                "summary": summary,
                "adjudication_items": len(sheet),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
