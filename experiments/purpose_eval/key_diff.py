"""Development prototype: mechanical diff of two fact-table samples of one package.

Aligns actions and declarations by overlap of cited source lines. Prints items
present in only one sample and field differences of aligned items.
Usage: key_diff.py <a/fact-table.json> <b/fact-table.json>
"""

import json
import re
import sys

SPAN = re.compile(r"^(.+):(\d+)(?:-(\d+))?$")


def lines(refs):
    out = set()
    for ref in refs:
        m = SPAN.match(ref)
        if m:
            out |= {(m[1], n) for n in range(int(m[2]), int(m[3] or m[2]) + 1)}
    return out


def align(xs, ys):
    pairs, used = {}, set()
    scored = []
    for x in xs:
        for y in ys:
            a, b = lines(x["evidence"]), lines(y["evidence"])
            if a & b:
                scored.append((len(a & b) / len(a | b), x["id"], y["id"]))
    for score, x, y in sorted(scored, reverse=True):
        if x not in pairs and y not in used:
            pairs[x] = y
            used.add(y)
    return pairs


def main():
    a, b = (json.load(open(p)) for p in sys.argv[1:3])
    dmap = align(a["declarations"], b["declarations"])
    amap = align(a["actions"], b["actions"])
    ba = {x["id"]: x for x in b["actions"]}
    for d in a["declarations"]:
        if d["id"] not in dmap:
            print(f"only A: {d['id']} {d['statement']}")
    for d in b["declarations"]:
        if d["id"] not in dmap.values():
            print(f"only B: {d['id']} {d['statement']}")
    for x in a["actions"]:
        if x["id"] not in amap:
            print(
                f"only A: {x['id']} [{x['performer']}] {x['action']} ({x['counterpart']})"
            )
            continue
        y = ba[amap[x["id"]]]
        for f in ("performer", "effect_class", "counterpart_resolution"):
            if x[f] != y[f]:
                print(f"differ {x['id']}~{y['id']} {f}: A={x[f]} B={y[f]}")
        ga = {
            dmap.get(g["declaration"], "?" + g["declaration"]) for g in x["governance"]
        }
        gb = {g["declaration"] for g in y["governance"]}
        if ga != gb:
            print(
                f"differ {x['id']}~{y['id']} governance: A={sorted(ga)} B={sorted(gb)} (B ids)"
            )
    for y in b["actions"]:
        if y["id"] not in amap.values():
            print(
                f"only B: {y['id']} [{y['performer']}] {y['action']} ({y['counterpart']})"
            )


if __name__ == "__main__":
    main()
