"""Merge two fact-table samples of one package into a draft answer key.

Sample A is kept as is. Actions and declarations of sample B that overlap no
sample-A item by cited source lines are appended with new ids and marked
"from_sample": "B"; their governance is mapped through the declaration
alignment. The merge is mechanical; the author's skim follows.
Usage: merge_samples.py <a/fact-table.json> <b/fact-table.json> <out.json>
"""

import copy
import json
import sys

from key_diff import align


def main():
    a, b = (json.load(open(p)) for p in sys.argv[1:3])
    merged = copy.deepcopy(a)
    dmap = align(a["declarations"], b["declarations"])
    back = {v: k for k, v in dmap.items()}
    next_d = max([int(d["id"][1:]) for d in a["declarations"]] + [0]) + 1
    for d in b["declarations"]:
        if d["id"] not in back:
            new = dict(d, id=f"D{next_d}", from_sample="B")
            back[d["id"]] = new["id"]
            merged["declarations"].append(new)
            next_d += 1
    amap = align(a["actions"], b["actions"])
    taken = set(amap.values())
    next_f = max([int(x["id"][1:]) for x in a["actions"]] + [0]) + 1
    for x in b["actions"]:
        if x["id"] in taken:
            continue
        fid = f"F{next_f}"
        next_f += 1
        new = copy.deepcopy(x)
        new.update(id=fid, from_sample="B")
        for m in new.get("outbound_materials", []):
            m["id"] = fid + m["id"][m["id"].index(".") :]
        for g in new.get("governance", []) + new.get("unresolved", []):
            g["declaration"] = back[g["declaration"]]
        merged["actions"].append(new)
    with open(sys.argv[3], "w") as out:
        json.dump(merged, out, ensure_ascii=False, indent=2)
        out.write("\n")
    added = [
        x["id"]
        for x in merged["actions"] + merged["declarations"]
        if x.get("from_sample")
    ]
    print(
        json.dumps(
            {
                "actions": len(merged["actions"]),
                "declarations": len(merged["declarations"]),
                "added_from_B": added,
            }
        )
    )


if __name__ == "__main__":
    main()
