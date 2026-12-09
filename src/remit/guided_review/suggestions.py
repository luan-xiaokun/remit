"""Review suggestions from the automatic result, keyed by the run's revision ids.

The automatic result and the run under human review share the same extraction, so a declaration
candidate and an interaction candidate have the same revision id in both. The review
page shows, per declaration, the declaration check's keep/drop verdict, and per
interaction, every field the deterministic field rules set.

Field rules are split by how often the author overruled them on the formal packages
(confirmation rounds 1-2 of the reviewed result): O5, P1, O1 and O2 are shown as "check" (decide each);
O4, O3, E1 and A1 are shown as "default" (adopted unless the reviewer marks one wrong).
Usage: suggestions.py <automatic-spec-with-field-rules.json> <declaration-check-dir> <out.json> [--all-check]
(--all-check: every rule-set field is shown for a decision, none adopted by default.)
"""

import json
import sys
from pathlib import Path

CHECK = {"O5", "P1", "O1", "O2"}
FIELD = {"P1": "执行者", "E1": "动作类别", "A1": "版本锁定"}


def value(field):
    return field.get("value") if isinstance(field, dict) else field


def build(spec, check_dir, *, all_check=False):
    declarations = {}
    verdicts = Path(check_dir) / "verdicts.json"
    if verdicts.exists():
        for v in json.loads(verdicts.read_text())["verdicts"]:
            declarations[v["revision_id"]] = {
                "keep": v["keep"],
                "failed_test": v["failed_test"],
                "reason": v["reason"],
                "local_id": v["local_id"],
            }
    fields = {}
    for it in spec["interactions"]:
        c = it["content"]
        mats = {
            m["local_id"]: str(value(m.get("item"))) for m in c.get("materials", [])
        }
        rows = []
        for r in c.get("field_rules", []):
            if r["previous"] == r["value"]:
                continue
            if r["rule"].startswith("O"):
                mid = r["field"].split("/")[1].split(".")[0]
                label = f"材料来源（{mats.get(mid, mid)}）"
            else:
                label = FIELD[r["rule"]]
            rows.append(
                {
                    "rule": r["rule"],
                    "field": r["field"],
                    "label": label,
                    "previous": r["previous"],
                    "value": r["value"],
                    "basis": r["basis"],
                    "confidence": "check"
                    if all_check or r["rule"] in CHECK
                    else "default",
                }
            )
        if rows:
            fields[it["acceptance"]["subject"]] = rows
    return {
        "schema": "guided-review-suggestions/1",
        "declarations": declarations,
        "fields": fields,
    }


if __name__ == "__main__":
    spec = json.loads(Path(sys.argv[1]).read_text())
    out = build(spec, sys.argv[2], all_check="--all-check" in sys.argv[4:])
    Path(sys.argv[3]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(
        "declarations",
        len(out["declarations"]),
        "interactions with rule fields",
        len(out["fields"]),
        "fields",
        sum(len(v) for v in out["fields"].values()),
    )
