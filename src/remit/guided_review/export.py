"""Export a reviewed specification: the reviewed run, the deterministic field rules, and
the reviewer's field judgments from the guided review page.

Returns the number of corrections and the judgments that applied to no field
(listed, never dropped silently). A judgment "ok" keeps the rule value. A judgment "wrong" sets the field to the value the
reviewer wrote ("false" on a material origin marks the material as not sent out); with
no value written, the field returns to the model reading before the rule. Judgments recorded on an interaction revision also apply to a revision the
reviewer derived from it by editing, when the same field path exists there.
Usage: python -m remit.guided_review.export <run-dir> <out.json>
"""

import json
import sys
from pathlib import Path

from remit.field_rules import apply as rules
from remit.guided_review.review import judgments
from remit.reconstruction import orchestration
from remit.reconstruction.run_curation import build_run_review_packet


def specification(run_dir):
    return orchestration.export_specification(run_dir.parent, run_dir.name)


def lineage_index(run_dir):
    """Parent refs and content of every interaction revision of the run."""
    packet = build_run_review_packet(run_dir.parent, run_dir.name, kind="interaction")
    parents, contents = {}, {}
    for r in packet["view"]["revisions"]:
        refs = (
            r.get("parent_revision_refs")
            or r.get("parents")
            or [r.get("parent_revision_ref")]
        )
        parents[r["revision_id"]] = [p for p in refs if p]
        contents[r["revision_id"]] = r["content"]
    return parents, contents


def root_content(ref, parents, contents):
    """Content of the extracted candidate a revision descends from (first parent)."""
    while parents.get(ref):
        ref = parents[ref][0]
    return contents.get(ref)


def reviewer_edited(field, current, original):
    """Did the reviewer change this field by editing the interaction? Only fields
    that exist in the candidate content (performer, material origin) can be edited."""
    if original is None:
        return False
    if field == "operation.performed_by":
        pick = lambda c: c["operation"]["performed_by"].get("value")  # noqa: E731
    elif field.startswith("materials/") and field.endswith(".origin"):
        mid = field.split("/")[1].split(".")[0]

        def pick(c):
            m = next((m for m in c.get("materials", []) if m["local_id"] == mid), None)
            return None if m is None else (m.get("origin") or {}).get("value")
    else:
        return False
    return pick(current) != pick(original)


def set_field(content, field, new):
    if field == "operation.performed_by":
        content["operation"]["performed_by"]["value"] = new
    elif field == "effect_class":
        content["effect_class"] = {"value": new, "basis": "reviewer"}
    elif field == "acquisition_pinning":
        content["acquisition_pinning"] = new
    elif field.startswith("materials/"):
        mid, key = field.split("/")[1].split(".")
        m = next(m for m in content["materials"] if m["local_id"] == mid)
        if key == "sent_out":
            # Marked "not sent out" wrongly: the material is sent out; a given
            # origin category replaces the model reading.
            if new in ("false", False):
                m["sent_out"] = False
            else:
                m.pop("sent_out", None)
                if new not in ("", "true", "True", True, None):
                    m["origin"]["value"] = new
        elif new in ("false", "没有发出去"):
            m["sent_out"] = False
        else:
            m["origin"]["value"] = new


def export(run_dir, out):
    run_dir = Path(run_dir).resolve()
    spec = specification(run_dir)
    source = run_dir / "source"
    result = rules.apply(spec, source)
    judged = judgments(run_dir)
    parents, contents = lineage_index(run_dir)
    # A field the reviewer changed by editing the interaction keeps the reviewer's
    # value: in the method the reviewer edits on top of the rule results.
    kept = 0
    for before, it in zip(spec["interactions"], result["interactions"]):
        original = root_content(it["revision_ref"], parents, contents)
        for r in it["content"].get("field_rules", []):
            if r["previous"] != r["value"] and reviewer_edited(
                r["field"], before["content"], original
            ):
                set_field(it["content"], r["field"], r["previous"])
                r["reviewer_edit_kept"] = True
                kept += 1
    applied, used = 0, set()
    for it in result["interactions"]:
        lineage, todo = [], [it["revision_ref"]]
        while todo:
            ref = todo.pop()
            lineage.append(ref)
            todo.extend(parents.get(ref, []))
        c = it["content"]
        for r in c.get("field_rules", []):
            key = next(
                (
                    f"{ref}|{r['field']}"
                    for ref in lineage
                    if f"{ref}|{r['field']}" in judged
                ),
                None,
            )
            if key is None:
                continue
            used.add(key)
            doc = judged[key]
            r["review"] = {
                "verdict": doc["verdict"],
                "value": doc["value"],
                "reviewer": doc["reviewer"],
            }
            if doc["verdict"] == "wrong":
                set_field(
                    c, r["field"], doc["value"] if doc["value"] else r["previous"]
                )
                applied += 1
    Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    # Judgments that found no rule-set field in the exported specification, e.g.
    # the interaction was rejected or edited so the field no longer exists.
    unapplied = sorted(set(judged) - used)
    return {"corrections": applied, "reviewer_edits_kept": kept, "unapplied": unapplied}


if __name__ == "__main__":
    print(json.dumps(export(sys.argv[1], sys.argv[2])))
