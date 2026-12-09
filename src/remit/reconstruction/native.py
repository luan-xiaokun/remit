"""Two concrete native-form adapters; no new semantic inference or admission."""

from __future__ import annotations

import hashlib

from remit.declarations import model as authorization
from remit.interactions import contract as single_pass
from remit.interactions import semantics as interaction
from remit.interactions.common import identity
from remit.reconstruction.records import CurationError, checked_json, closed
from remit.reconstruction.sources import relative_path


def source_only_input(kind, sources):
    """Expose retained files, without discovery records or a model proposal."""
    if kind not in ("interaction", "authorization"):
        raise CurationError("curation.kind")
    rows = []
    for index, (path, raw) in enumerate(sources.retained, 1):
        rows.append(
            {
                "alias": f"S{index}",
                "path": path,
                "sha256": hashlib.sha256(raw).hexdigest(),
                **(
                    {"text": raw.decode("utf-8")}
                    if kind == "authorization"
                    else {"bytes": len(raw), "lines": len(raw.splitlines())}
                ),
            }
        )
    case = {
        "case_id": sources.package_ref,
        "package_ref": sources.package_ref,
        "sources": rows,
    }
    if kind == "authorization":
        return case
    return {
        "schema": "interaction-mvp-observations/1",
        "case": case,
        "producers": [],
        "source_spans": [],
        "evidence": [],
        "observations": [],
    }


def check_input(kind, native_input, sources, native_blobs):
    if kind not in ("authorization", "interaction"):
        raise CurationError("curation.kind")
    basis = native_input if kind == "authorization" else native_input["case"]
    package_ref = basis["package_ref"]
    if isinstance(package_ref, dict):
        package_ref = package_ref["content_tree_id"]
    if package_ref != sources.package_ref:
        raise CurationError("curation.package_binding")
    aliases, paths = set(), set()
    for item in basis["sources"]:
        raw = sources.source_bytes(item["path"])
        if (
            item["alias"] in aliases
            or item["path"] in paths
            or hashlib.sha256(raw).hexdigest() != item["sha256"]
            or (kind == "authorization" and item["text"].encode("utf-8") != raw)
            or (
                kind == "interaction"
                and (
                    item["bytes"] != len(raw) or item["lines"] != len(raw.splitlines())
                )
            )
        ):
            raise CurationError("curation.source_binding")
        aliases.add(item["alias"])
        paths.add(item["path"])
    if not aliases:
        raise CurationError("curation.source_binding")
    if kind == "interaction":
        _check_observations(native_input, sources, native_blobs)
    elif native_blobs:
        raise CurationError("curation.native_blobs")


def _index(rows, prefix, *, alias=False):
    found, aliases = {}, set()
    for row in rows:
        body = {
            k: v
            for k, v in row.items()
            if k not in ({"id", "alias"} if alias else {"id"})
        }
        if row["id"] != identity(prefix, body) or row["id"] in found:
            raise CurationError("curation.native_identity")
        if alias:
            if (
                type(row["alias"]) is not str
                or not row["alias"]
                or row["alias"] in aliases
            ):
                raise CurationError("curation.observation_alias")
            aliases.add(row["alias"])
        found[row["id"]] = row
    return found


def _check_observations(bundle, sources, native_blobs):
    if bundle["schema"] != "interaction-mvp-observations/1":
        raise CurationError("curation.observation_schema")
    producers = _index(bundle["producers"], "producer")
    spans = _index(bundle["source_spans"], "span")
    evidence = _index(bundle["evidence"], "evidence")
    observations = _index(bundle["observations"], "obs", alias=True)
    source_aliases = {s["alias"]: s["path"] for s in bundle["case"]["sources"]}
    for span in spans.values():
        expected = sources.span(span["path"], span["start_line"], span["end_line"])
        if (
            source_aliases.get(span["source_alias"]) != span["path"]
            or span["package_ref"] != sources.package_ref
            or any(
                span[k] != expected[k]
                for k in ("artifact_sha256", "start_byte", "end_byte")
            )
            or span["precision"] != "whole-source-lines"
        ):
            raise CurationError("curation.span_binding")
    required_blobs = {e["native_path"] for e in evidence.values()}
    if set(native_blobs) != required_blobs:
        raise CurationError("curation.native_blobs")
    for item in evidence.values():
        path = relative_path(item["native_path"])
        raw = native_blobs[path]
        if (
            type(raw) is not bytes
            or len(raw) > 32_000_000
            or hashlib.sha256(raw).hexdigest() != item["native_sha256"]
            or item["producer_ref"] not in producers
        ):
            raise CurationError("curation.evidence_binding")
    for item in observations.values():
        if (
            item["package_ref"] != sources.package_ref
            or not item["source_refs"]
            or not set(item["source_refs"]) <= set(spans)
            or not item["evidence_refs"]
            or not set(item["evidence_refs"]) <= set(evidence)
        ):
            raise CurationError("curation.observation_binding")


def compile_initial(kind, native_input, proposal, producer):
    if kind == "authorization":
        return authorization.compile_batch(proposal, native_input, producer)
    if kind == "interaction":
        if "action_dispositions" in proposal:
            return single_pass.compile_result(proposal, native_input, producer)
        return interaction.compile_packet(
            proposal, native_input, producer, candidate_limit=32
        )
    raise CurationError("curation.kind")


def initial_forms(kind, packet, proposal):
    if kind == "interaction":
        value = packet["packet"] if "packet" in packet else packet
        return list(
            zip(proposal["candidates"], value["candidate_revisions"], strict=True)
        )
    return list(zip(proposal["declarations"], packet["revisions"], strict=True))


def review_input(kind, native_input, sources):
    value = checked_json(native_input)
    if kind == "interaction":
        return value
    paths = {s["path"] for s in value["sources"]}
    aliases = {s["alias"] for s in value["sources"]}
    for path, raw in sources.retained:
        if path not in paths:
            alias = next(
                (f"S{i}" for i in range(1, len(aliases) + 2) if f"S{i}" not in aliases),
                None,
            )
            if alias is None:
                raise CurationError("curation.source_alias_limit")
            value["sources"].append(
                {
                    "alias": alias,
                    "path": path,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "text": raw.decode("utf-8"),
                }
            )
            aliases.add(alias)
    return value


def compile_revision(
    kind,
    content,
    native_input,
    sources,
    producer,
    parent_records,
    change,
    source_observations,
):
    if kind == "interaction":
        bundle = _with_source_observations(native_input, sources, source_observations)
        packet = interaction.compile_packet(
            {
                "candidates": [content],
                "relations": [],
                "observation_dispositions": [],
                "open_questions": [],
            },
            bundle,
            producer,
        )
        record = packet["candidate_revisions"][0]
        # The old standalone compiler treats any non-OpenAI author as a human
        # proposal. Preserve explicit assistant authorship in this new revision.
        remap = {}
        for derivation in record["derivations"]:
            prior = derivation["id"]
            derivation["basis"] = producer["kind"] + "-proposal"
            derivation["id"] = identity(
                "derivation", {k: v for k, v in derivation.items() if k != "id"}
            )
            remap[prior] = derivation["id"]
        for _, node in interaction.walk(record["content"]):
            if isinstance(node, dict):
                for key in ("derivation_refs", "grouping_derivation_refs"):
                    if key in node:
                        node[key] = [remap[d] for d in node[key]]
        record["parent_revision_refs"] = [
            r["native_revision"]["revision_id"] for r in parent_records
        ]
        record["change_kind"] = change
        if change == "edit":
            record["candidate_id"] = parent_records[0]["native_revision"][
                "candidate_id"
            ]
        else:
            record["candidate_id"] = identity(
                "candidate",
                {
                    "schema": "curation-interaction-root/1",
                    "package_id": sources.package_id,
                    "parent_revision_refs": record["parent_revision_refs"],
                    "content": content,
                    "producer": producer,
                    "change_kind": change,
                },
            )
        record["revision_id"] = identity(
            "revision", {k: v for k, v in record.items() if k != "revision_id"}
        )
        return record
    if source_observations:
        raise CurationError("curation.source_observations")
    return authorization.package_revision(
        content,
        review_input(kind, native_input, sources),
        producer,
        [r["native_revision"]["revision_id"] for r in parent_records],
        change,
    )


def source_support(kind, record, native_input, sources, source_observations):
    spans = {}
    if kind == "interaction":
        bundle = _with_source_observations(native_input, sources, source_observations)
        by_id = {o["id"]: o for o in bundle["observations"]}
        by_span = {s["id"]: s for s in bundle["source_spans"]}
        refs = {o for d in record["derivations"] for o in d["observation_refs"]}
        for observation in refs:
            for ref in by_id[observation]["source_refs"]:
                anchor = by_span[ref]
                span = sources.span(
                    anchor["path"], anchor["start_line"], anchor["end_line"]
                )
                spans[span["span_id"]] = span
        return sorted(spans.values(), key=lambda s: s["span_id"])
    for anchor in record["anchors"]:
        span = sources.span(anchor["path"], anchor["start_line"], anchor["end_line"])
        spans[span["span_id"]] = span
    return sorted(spans.values(), key=lambda s: s["span_id"])


def linking_support(kind, record, native_input, sources, source_observations):
    """Expose native field support without asking Relationship to parse its storage."""
    if kind == "authorization":
        return {
            "field_support": {k: [v] for k, v in record["field_source_index"].items()},
            "records": [
                {"support_ref": a["anchor_id"], "kind": "source-anchor", "record": a}
                for a in record["anchors"]
            ],
        }
    bundle = _with_source_observations(native_input, sources, source_observations)
    records = {}

    def retain(kind, rows, refs):
        selected = [row for row in rows if row["id"] in refs]
        if {row["id"] for row in selected} != refs:
            raise CurationError("curation.linking_support")
        for row in selected:
            records[row["id"]] = {"support_ref": row["id"], "kind": kind, "record": row}
        return selected

    derivations = retain(
        "semantic-derivation",
        record["derivations"],
        {d["id"] for d in record["derivations"]},
    )
    observations = retain(
        "observation",
        bundle["observations"],
        {o for d in derivations for o in d["observation_refs"]},
    )
    retain(
        "source-span",
        bundle["source_spans"],
        {s for o in observations for s in o["source_refs"]},
    )
    evidence = retain(
        "native-evidence",
        bundle["evidence"],
        {e for o in observations for e in o["evidence_refs"]},
    )
    retain(
        "producer",
        bundle["producers"],
        {e["producer_ref"] for e in evidence if "producer_ref" in e},
    )
    fields = {}
    for d in derivations:
        fields.setdefault(d["subject"], []).append(d["id"])
    return {"field_support": fields, "records": [records[k] for k in sorted(records)]}


def _with_source_observations(native_input, sources, source_observations):
    bundle = checked_json(native_input)
    if type(source_observations) not in (list, tuple) or len(source_observations) > 64:
        raise CurationError("curation.source_observations")
    aliases = {o["alias"] for o in bundle["observations"]}
    for selection in source_observations:
        closed(selection, {"alias", "path", "start_line", "end_line"})
        alias = selection["alias"]
        if (
            type(alias) is not str
            or not alias.isascii()
            or not alias.isalnum()
            or len(alias) > 80
            or alias in aliases
        ):
            raise CurationError("curation.observation_alias")
        aliases.add(alias)
        span = sources.span(
            selection["path"], selection["start_line"], selection["end_line"]
        )
        span = {"id": span["span_id"], **span}
        evidence_body = {
            "kind": "source-first-curation-selection",
            "source_span_ref": span["id"],
        }
        evidence = {"id": identity("evidence", evidence_body), **evidence_body}
        body = {
            "package_ref": sources.package_ref,
            "kind": "documentation-span",
            "source_refs": [span["id"]],
            "evidence_refs": [evidence["id"]],
            "normalization_ref": "source-first-curation-selection/1",
            "structure": {"source_selection": selection},
        }
        bundle["source_spans"].append(span)
        bundle["evidence"].append(evidence)
        bundle["observations"].append(
            {"alias": alias, "id": identity("obs", body), **body}
        )
    return bundle
