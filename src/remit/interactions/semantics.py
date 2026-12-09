"""Mechanical binding of semantic proposals; never decide semantic fidelity."""

from __future__ import annotations

from collections import Counter

from pydantic import ValidationError

from .common import MVPError, canonical, identity, sha
from .schema import Reconstruction


def walk(value, pointer=""):
    yield pointer, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, pointer + "/" + key)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from walk(child, pointer + "/" + str(i))


def unique_ids(rows):
    ids = [r["local_id"] for r in rows]
    if len(ids) != len(set(ids)) or any(not i or len(i) > 80 for i in ids):
        raise MVPError("local_identity")
    return set(ids)


def validate_proposal(proposal, bundle, *, candidate_limit=4):
    if type(candidate_limit) is not int or not 1 <= candidate_limit <= 32:
        raise MVPError("candidate_limit")
    try:
        value = Reconstruction.model_validate_json(canonical(proposal)).model_dump(
            mode="json"
        )
    except ValidationError as error:
        raise MVPError("proposal_shape") from error
    obs = {o["alias"] for o in bundle["observations"]}
    if len(value["candidates"]) > candidate_limit:
        raise MVPError("candidate_focus_bound")
    ids = unique_ids(value["candidates"])
    unique_ids(value["relations"])
    for candidate in value["candidates"]:
        all_local = {candidate["local_id"]}
        for key in ("counterparts", "realizations", "materials", "bindings"):
            group = unique_ids(candidate[key])
            if all_local & group:
                raise MVPError("ambiguous_local_identity")
            all_local |= group
        counterparts = {c["local_id"] for c in candidate["counterparts"]}
        materials = {m["local_id"] for m in candidate["materials"]}
        realizations = {r["local_id"]: r for r in candidate["realizations"]}
        sites = {}
        site_names = Counter()
        for rid, realization in realizations.items():
            sites[rid] = {}
            for kind, key in (("component", "components"), ("segment", "segments")):
                group = unique_ids(realization[key])
                all_local |= group
                site_names.update(group)
                sites[rid][kind] = group
            refs = realization["counterpart_refs"]["value"]
            if refs is not None and (
                not isinstance(refs, list) or not set(refs) <= counterparts
            ):
                raise MVPError("realization_counterpart")
            for mediation in realization["mediation"]:
                if not set(mediation["counterpart_refs"]) <= counterparts:
                    raise MVPError("mediation_counterpart")
        for binding in candidate["bindings"]:
            rid = binding["realization_ref"]
            at = binding["at_ref"]
            if (
                binding["material_ref"] not in materials
                or rid not in sites
                or at["local_id"] not in sites[rid][at["kind"]]
            ):
                raise MVPError("binding_at_ref")
            if (
                binding["counterpart_ref"] is not None
                and binding["counterpart_ref"] not in counterparts
            ):
                raise MVPError("binding_counterpart")
            direction = binding["direction"]["value"]
            if direction is not None and direction not in (
                "outbound",
                "inbound",
                "local-only",
                "unknown",
            ):
                raise MVPError("binding_direction")
            purposes = binding["purposes"]["value"]
            if purposes is not None and (
                not isinstance(purposes, list)
                or not set(purposes)
                <= {
                    "payload",
                    "authentication",
                    "routing",
                    "control",
                    "configuration",
                    "result",
                }
            ):
                raise MVPError("binding_purposes")
        for rel in candidate["realization_relations"]:
            if (
                rel["source_ref"] not in realizations
                or rel["target_ref"] not in realizations
                or rel["source_ref"] == rel["target_ref"]
            ):
                raise MVPError("realization_relation")
        performer = candidate["operation"]["performed_by"]["value"]
        if performer is not None and performer not in (
            "agent",
            "user",
            "invoked_tool",
            "external_party",
            "unknown",
        ):
            raise MVPError("performed_by")
        valid_pointers = {p for p, _ in walk(candidate)}
        for q in (
            candidate["context"]["qualifiers"]
            + candidate["context"]["behavioral_relevance"]
        ):
            if site_names[q["subject"]] > 1:
                raise MVPError("ambiguous_context_subject_use_pointer")
            if (
                q["subject"] not in all_local | {"candidate"}
                and q["subject"] not in valid_pointers
            ):
                raise MVPError("context_subject")
    for relation in value["relations"]:
        if (
            relation["source_ref"] not in ids
            or relation["target_ref"] not in ids
            or relation["source_ref"] == relation["target_ref"]
        ):
            raise MVPError("interaction_relation")
    unsupported_gap_supports = {
        pointer + "/support"
        for pointer, node in walk(value)
        if isinstance(node, dict) and node.get("presence") == "unchecked"
    }
    for pointer, node in walk(value):
        if not isinstance(node, dict):
            continue
        if node.get("presence") == "absent":
            raise MVPError("negative_examination_not_implemented")
        if "observation_refs" in node:
            refs = node["observation_refs"]
            if (
                (not refs and pointer not in unsupported_gap_supports)
                or len(refs) != len(set(refs))
                or not set(refs) <= obs
            ):
                raise MVPError("observation_reference")
        if "rationale" in node and not node["rationale"].strip():
            raise MVPError("support_rationale")
    return value


def compile_packet(proposal, bundle, producer, *, candidate_limit=4):
    proposal = validate_proposal(proposal, bundle, candidate_limit=candidate_limit)
    aliases = {o["alias"]: o["id"] for o in bundle["observations"]}
    used = set()

    def compile_content(raw, lineage):
        derivations = []

        def support(body, subject):
            refs = sorted(aliases[o] for o in body["observation_refs"])
            used.update(refs)
            derivation = {
                "subject": subject,
                "observation_refs": refs,
                "examination_ref": None,
                "producer": producer,
                "basis": "llm-semantic-proposal"
                if producer["kind"] == "openai"
                else "human-revision-proposal",
                "rationale": body["rationale"],
            }
            did = identity("derivation", derivation)
            derivations.append({"id": did, **derivation})
            return [did]

        def convert(node, pointer=""):
            if isinstance(node, list):
                return [convert(v, pointer + "/" + str(i)) for i, v in enumerate(node)]
            if not isinstance(node, dict):
                return node
            result = {}
            for key, child in node.items():
                if key == "support":
                    result["derivation_refs"] = support(child, pointer)
                elif key == "grouping":
                    result["grouping_derivation_refs"] = support(child, "/grouping")
                elif key == "observation_refs":
                    result[key] = sorted(aliases[o] for o in child)
                    used.update(result[key])
                else:
                    result[key] = convert(child, pointer + "/" + key)
            return result

        body = {
            "schema": "interaction-mvp-revision/1",
            "package_ref": bundle["case"]["package_ref"],
            "content": convert(raw),
            "derivations": derivations,
            "producer": producer,
            **lineage,
        }
        return {"revision_id": identity("revision", body), **body}

    candidates = []
    for candidate in proposal["candidates"]:
        candidate_id = identity(
            "candidate",
            {
                "package": bundle["case"]["package_ref"],
                "producer": producer,
                "proposal_local_id": candidate["local_id"],
            },
        )
        candidates.append(
            compile_content(
                candidate,
                {
                    "record_type": "candidate",
                    "candidate_id": candidate_id,
                    "parent_revision_refs": [],
                    "change_kind": "proposal",
                },
            )
        )
    by_local = {r["content"]["local_id"]: r for r in candidates}
    relations = []
    for relation in proposal["relations"]:
        revision = compile_content(
            relation,
            {
                "record_type": "relation",
                "parent_revision_refs": [],
                "change_kind": "proposal",
            },
        )
        body = {k: v for k, v in revision.items() if k != "revision_id"}
        body["source_revision_ref"] = by_local[relation["source_ref"]]["revision_id"]
        body["target_revision_ref"] = by_local[relation["target_ref"]]["revision_id"]
        relations.append({"revision_id": identity("revision", body), **body})
    dispositions = []
    for d in proposal["observation_dispositions"]:
        refs = sorted(aliases[o] for o in d["observation_refs"])
        dispositions.append(
            {
                "observation_refs": refs,
                "reason": d["reason"],
                "rationale": d["rationale"],
                "authority": "unreviewed-proposal",
            }
        )
        used.update(refs)
    body = {
        "schema": "interaction-mvp-packet/1",
        "case_id": bundle["case"]["case_id"],
        "observations_sha256": sha(canonical(bundle)),
        "candidate_revisions": candidates,
        "relation_revisions": relations,
        "observation_dispositions": dispositions,
        "unassigned_observation_refs": sorted(set(aliases.values()) - used),
        "open_questions": proposal["open_questions"],
    }
    return {"packet_id": identity("packet", body), **body}


def verify_packet(packet, bundle):
    body = {k: v for k, v in packet.items() if k != "packet_id"}
    if packet["packet_id"] != identity("packet", body) or packet[
        "observations_sha256"
    ] != sha(canonical(bundle)):
        raise MVPError("packet_identity")
    obs = {o["id"] for o in bundle["observations"]}
    revisions = packet["candidate_revisions"] + packet["relation_revisions"]
    ids = set()
    for record in revisions:
        revision_body = {k: v for k, v in record.items() if k != "revision_id"}
        if (
            record["revision_id"] != identity("revision", revision_body)
            or record["revision_id"] in ids
        ):
            raise MVPError("revision_identity")
        ids.add(record["revision_id"])
        for derivation in record["derivations"]:
            if (
                derivation["id"]
                != identity(
                    "derivation", {k: v for k, v in derivation.items() if k != "id"}
                )
                or not set(derivation["observation_refs"]) <= obs
            ):
                raise MVPError("derivation_identity")
    for record in packet["relation_revisions"]:
        if (
            record["source_revision_ref"] not in ids
            or record["target_revision_ref"] not in ids
        ):
            raise MVPError("relation_revision")
