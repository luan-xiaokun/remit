"""Display-only source citations from already verified endpoint review packets.

No discovery, semantic validation or coverage inference occurs here. Native
checked revision spans determine membership; field pointers add navigation only.
"""


def candidate_citations(pages):
    by_path = {}
    for kind in ("interaction", "authorization"):
        if kind not in pages:
            continue
        page = pages[kind]
        packet, view = page["packet"], page["packet"]["view"]
        source = packet["sources"]
        aliases = {s["alias"]: s["path"] for s in source.get("sources", [])}
        observations = {}
        spans = {s["id"]: s for s in source.get("source_spans", [])}
        for observation in source.get("observations", []):
            resolved = [spans[ref] for ref in observation["source_refs"]]
            observations[observation["alias"]] = resolved
            observations[observation["id"]] = resolved
        for row in view["revisions"]:
            fields = {}

            def add(span, pointer):
                key = (span["path"], span["start_line"], span["end_line"])
                fields.setdefault(key, set()).add(pointer or "/")

            manual = {s["alias"]: [s] for s in row["source_observations"]}

            def visit(node, pointer):
                if type(node) is list:
                    for index, child in enumerate(node):
                        visit(child, f"{pointer}/{index}")
                elif type(node) is dict:
                    if kind == "interaction":
                        for ref in node.get("observation_refs", []):
                            for span in manual.get(ref, observations.get(ref, [])):
                                add(span, pointer)
                    elif {"source", "start_line", "end_line"} <= node.keys():
                        path = aliases.get(node["source"])
                        if path is not None:
                            add({**node, "path": path}, pointer)
                    for name, child in node.items():
                        escaped = name.replace("~", "~0").replace("/", "~1")
                        visit(child, pointer + "/" + escaped)

            visit(row["content"], "")
            ref = row["revision_id"]
            decision = view["decisions"].get(ref, {}).get("decision")
            status = (
                "accepted"
                if ref in view["current_accepted"]
                else "superseded"
                if ref in view["superseded"]
                else {"reject": "rejected", "defer": "deferred"}.get(
                    decision, "pending"
                )
            )
            description = (
                row["content"]["operation"]["description"]["value"]
                if kind == "interaction"
                else row["content"]["summary"]
            )
            # Never paint an unreferenced observation or a containing whole file.
            for span in row["source_spans"]:
                key = (span["path"], span["start_line"], span["end_line"])
                by_path.setdefault(span["path"], []).append(
                    {
                        "kind": kind,
                        "revision_ref": ref,
                        "review_basis": page["basis"],
                        "description": description,
                        "status": status,
                        "change_kind": row["change_kind"],
                        "start_line": span["start_line"],
                        "end_line": span["end_line"],
                        "fields": sorted(fields.get(key, [])),
                    }
                )
    return by_path
