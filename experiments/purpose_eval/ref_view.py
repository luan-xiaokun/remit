"""Development prototype: project a core-semantic-reference export for answering.

Usage: ref_view.py <reference-export.json> <out.json>
"""

import json
import sys


def main():
    ref = json.load(open(sys.argv[1]))["reference"]
    view = {
        "interactions": [],
        "authorizations": [],
        "relationships": [],
        "unexamined_pairs": ref["pair_status"]["unexamined"],
    }
    for e in ref["entries"]:
        if not e["active"] or e["kind"] == "probe":
            continue
        fields = {k: v for k, v in e["fields"].items() if k != "sources"}
        if e["kind"] == "relationship":
            view["relationships"].append(
                {
                    "authorization": fields.pop("authorization_id"),
                    "interaction": fields.pop("interaction_id"),
                    **fields,
                }
            )
        else:
            view[e["kind"] + "s"].append({"id": e["id"], **fields})
    view["note"] = (
        "Human-written reconstructed specification. Relationships list examined "
        "(declaration, interaction) pairs; does_not_apply means the declaration does "
        "not target the interaction. Pairs in unexamined_pairs were never examined."
    )
    with open(sys.argv[2], "w") as out:
        json.dump(view, out, ensure_ascii=False, indent=1)
        out.write("\n")


if __name__ == "__main__":
    main()
