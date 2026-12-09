"""Development prototype: project an exported reconstructed specification for answering.

Removes audit identifiers and source anchors; keeps endpoint content,
relationships (with short aliases) and unexamined pairs.
Usage: spec_view.py <specification.json> <out.json>
"""

import json
import sys

STRIP = {
    "derivation_refs",
    "observation_refs",
    "grouping_derivation_refs",
    "examination_ref",
    "support",
    "primary_support",
    "source_ref",
    "support_refs",
}


def strip(value):
    if type(value) is dict:
        return {k: strip(v) for k, v in value.items() if k not in STRIP}
    if type(value) is list:
        return [strip(v) for v in value]
    return value


def main():
    spec = json.load(open(sys.argv[1]))
    alias = {}
    view = {
        "interactions": [],
        "authorizations": [],
        "relationships": [],
        "unexamined_pairs": [],
    }
    for kind, prefix in (("interactions", "I"), ("authorizations", "A")):
        for n, e in enumerate(spec[kind], 1):
            alias[e["revision_ref"]] = f"{prefix}{n}"
            view[kind].append({"id": f"{prefix}{n}", **strip(e["content"])})
    for r in spec["relationships"]:
        c = r["content"]
        view["relationships"].append(
            {
                "authorization": alias[c["authorization_ref"]],
                "interaction": alias[c["interaction_ref"]],
                "applicability": c["applicability"],
                "target_scope": c["target_scope"].get("constraints", []),
                "rationale": c["rationale"],
            }
        )
    for p in spec["review_work"]["pairs"]:
        if not p["accepted_revision_refs"]:
            view["unexamined_pairs"].append(
                [alias[p["authorization_ref"]], alias[p["interaction_ref"]]]
            )
    view["note"] = (
        "Relationships list every examined (declaration, interaction) pair. "
        "does_not_apply means a reviewer confirmed the declaration does not target the interaction. "
        "Pairs in unexamined_pairs were never examined."
    )
    with open(sys.argv[2], "w") as out:
        json.dump(view, out, ensure_ascii=False, indent=1)
        out.write("\n")
    print(len(json.dumps(view, ensure_ascii=False)), "chars")


if __name__ == "__main__":
    main()
