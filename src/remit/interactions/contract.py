"""Single-response accounting around unchanged v0.2 candidates and human gate."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, ValidationError

from .common import MVPError, canonical, identity, sha
from .schema import Form, Support
from .schema import Reconstruction as CandidateResponse
from .semantics import compile_packet, walk


class ActionDisposition(Form):
    local_id: str = Field(min_length=1, max_length=80)
    action: str = Field(min_length=1, max_length=400)
    disposition: Literal["reconstructed", "excluded", "unresolved"]
    candidate_refs: list[str] = Field(max_length=32)
    support: Support


class Reconstruction(CandidateResponse):
    action_dispositions: list[ActionDisposition] = Field(max_length=64)


def compile_result(raw, bundle, producer):
    """Bind declared actions to an ordinary candidate packet, not source completeness."""
    try:
        value = Reconstruction.model_validate_json(canonical(raw)).model_dump(
            mode="json"
        )
    except ValidationError as error:
        raise MVPError("single_pass_shape") from error
    actions = value.pop("action_dispositions")
    ids = [a["local_id"] for a in actions]
    if len(ids) != len(set(ids)) or any(not name.strip() for name in ids):
        raise MVPError("action_identity")
    for _, node in walk(value):
        if isinstance(node, dict) and "derived" in node.get("value_role", []):
            if (
                node["presence"] != "present"
                or node["value"] in (None, "", [])
                or not node["support"]["observation_refs"]
            ):
                raise MVPError("derived_support_required")
    packet = compile_packet(value, bundle, producer, candidate_limit=32)
    obs = {o["alias"] for o in bundle["observations"]}
    for action in actions:
        if (action["disposition"] == "reconstructed") != bool(action["candidate_refs"]):
            raise MVPError("action_disposition_binding")
        refs = action["support"]["observation_refs"]
        if (
            not refs
            or not set(refs) <= obs
            or len(refs) != len(set(refs))
            or not action["support"]["rationale"].strip()
            or not action["action"].strip()
            or len(action["candidate_refs"]) != len(set(action["candidate_refs"]))
        ):
            raise MVPError("action_support")
    accounted = {ref for a in actions for ref in a["candidate_refs"]}
    if accounted != {r["local_id"] for r in value["candidates"]}:
        raise MVPError("action_candidate_totality")
    body = {
        "schema": "interaction-mvp-single-pass-result/1",
        "packet": packet,
        "action_dispositions": actions,
        "observations_sha256": sha(canonical(bundle)),
        "authority": "unreviewed-output-account; not source completeness or admission",
        "review_obligations": review_obligations(value),
    }
    return {"result_id": identity("single-pass-result", body), **body}


def review_obligations(proposal):
    """Surface existing support, without adjudicating its semantic adequacy."""
    rows = []
    for pointer, node in walk(proposal):
        if not isinstance(node, dict):
            continue
        kind = None
        if "derived" in node.get("value_role", []):
            kind = "derived-value-support"
        elif "at_ref" in node and "realization_ref" in node:
            kind = "participation-at-ref"
        elif "roles" in node and "entity" in node:
            kind = "counterpart-role-and-locator"
        if kind:
            rows.append(
                {
                    "pointer": pointer,
                    "kind": kind,
                    "authority": "review-question-not-error-label",
                }
            )
    return rows
