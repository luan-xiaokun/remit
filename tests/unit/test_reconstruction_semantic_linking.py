"""Positive-only semantic linking requests and human declaration closure, no network."""

import copy
import json

import pytest

from remit.reconstruction.records import CurationError
from tests.unit.test_reconstruction_link_proposals import (
    large_snapshot,
    response_for,
    semantic_body,
    snapshot_with_auths,
)
from tests.unit.test_reconstruction_linking_views import (
    declaration as declaration,
)
from tests.unit.test_reconstruction_linking_views import (
    endpoint_contexts as endpoint_contexts,
)
from tests.unit.test_reconstruction_linking_views import (
    interaction_context as interaction_context,
)
from tests.unit.test_reconstruction_linking_views import (
    joint_snapshot,
)
from tests.unit.test_reconstruction_linking_views import (
    payload as payload,
)


def wrap(body):
    return {
        "id": "synthetic-response",
        "model": "gpt-5.6-sol",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": json.dumps(body)}],
            }
        ],
        "usage": {"input_tokens": 42, "output_tokens": 9, "total_tokens": 51},
    }


def test_semantic_input_sends_source_once_without_audit_identifiers(
    endpoint_contexts,
):
    from remit.reconstruction.relationship.semantic_input import (
        build_semantic_linking_input,
        read_semantic_linking_input,
    )

    snapshot = snapshot_with_auths(endpoint_contexts, 3)
    semantic = build_semantic_linking_input(snapshot)
    doc = semantic.to_dict()
    payload = semantic.model_payload([a["id"] for a in doc["authorizations"]])
    text = json.dumps(payload)
    assert [f["path"] for f in payload["files"]] == sorted(
        {f["path"] for f in payload["files"]}
    )
    assert "derivation_" not in text and "authanchor_" not in text
    assert [i["id"] for i in payload["interactions"]] == ["I1"]
    assert [a["id"] for a in payload["authorizations"]] == ["A1", "A2", "A3"]
    for alias, binding in doc["bindings"].items():
        other = "A1" if alias.startswith("I") else "I1"
        for ref in binding["evidence"].values():
            pair = (binding["revision_ref"], doc["bindings"][other]["revision_ref"])
            a_ref, i_ref = pair if alias.startswith("A") else pair[::-1]
            assert snapshot.supports(ref, a_ref, i_ref)
    assert (
        read_semantic_linking_input(doc, snapshot=snapshot).canonical_bytes
        == semantic.canonical_bytes
    )
    tampered = copy.deepcopy(doc)
    tampered["bindings"]["A1"]["evidence"]["A1.e1"] = "authanchor_" + "0" * 64
    with pytest.raises(CurationError, match="semantic_input.binding"):
        read_semantic_linking_input(tampered, snapshot=snapshot)


def test_default_request_carries_all_declarations_and_interactions_once(
    endpoint_contexts,
):
    from remit.reconstruction.relationship.propose import (
        SEMANTIC_MAX_OUTPUT_TOKENS,
        build_link_requests,
        read_link_request,
    )
    from remit.reconstruction.relationship.worklist import build_worklist

    snapshot = snapshot_with_auths(endpoint_contexts, 3)
    requests = build_link_requests(snapshot)
    assert len(requests) == 1
    request = requests[0].to_dict()
    assert request["prompt_version"] == "relationship-targeting/4"
    assert request["schema"] == "reconstructed-spec-link-request/3"
    assert sorted(request["pair_refs"]) == sorted(
        p["pair_id"] for p in build_worklist(snapshot).to_dict()["pairs"]
    )
    provider = request["provider_request"]
    assert provider["max_output_tokens"] == SEMANTIC_MAX_OUTPUT_TOKENS == 96_000
    instruction = provider["input"][0]["content"]
    for requirement in (
        "Report nothing for a pair the declaration does not target.",
        "Omission is not a judgment",
        "Applicability judges targeting, NOT permission",
        "Shared material alone is not targeting",
    ):
        assert requirement in instruction
    relation = provider["text"]["format"]["schema"]["properties"]["relationships"]
    assert relation["items"]["properties"]["applicability"]["enum"] == [
        "applies",
        "unresolved",
    ]
    assert (
        read_link_request(request, snapshot=snapshot).canonical_bytes
        == requests[0].canonical_bytes
    )
    for mutation in ("prompt", "authorizations"):
        changed = copy.deepcopy(request)
        if mutation == "prompt":
            changed["provider_request"]["input"][0]["content"] += " "
        else:
            changed["authorization_refs"] = changed["authorization_refs"][:1]
        with pytest.raises(CurationError, match="request_binding"):
            read_link_request(changed, snapshot=snapshot)


def test_oversized_package_groups_declarations_but_keeps_every_interaction(
    endpoint_contexts, monkeypatch
):
    from remit.reconstruction.relationship import propose

    snapshot = large_snapshot(endpoint_contexts, 4)
    whole = propose.build_link_requests(snapshot)
    assert len(whole) == 1
    from remit.storage.serialization import canonical_json_bytes

    size = len(canonical_json_bytes(whole[0].to_dict()["provider_request"]))
    monkeypatch.setattr(propose, "SEMANTIC_MAX_REQUEST_BYTES", size * 2 // 3)
    grouped = propose.build_link_requests(snapshot)
    assert len(grouped) > 1
    refs = [r for g in grouped for r in g.to_dict()["pair_refs"]]
    assert sorted(refs) == sorted(whole[0].to_dict()["pair_refs"])
    for request in grouped:
        body = json.loads(request.to_dict()["provider_request"]["input"][1]["content"])
        assert [i["id"] for i in body["interactions"]] == ["I1"]
    monkeypatch.setattr(propose, "SEMANTIC_MAX_REQUEST_BYTES", 1000)
    with pytest.raises(CurationError, match="request_byte_limit"):
        propose.build_link_requests(snapshot)


def test_positive_only_replay_accepts_empty_and_rejects_foreign_evidence(
    endpoint_contexts,
):
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        replay_link_response,
    )

    snapshot = snapshot_with_auths(endpoint_contexts, 2)
    request = build_link_requests(snapshot)[0]
    empty = replay_link_response(
        snapshot=snapshot, request=request, response=wrap({"relationships": []})
    ).to_dict()
    assert empty["proposals"] == []
    assert empty["pair_refs"] == request.to_dict()["pair_refs"]

    body = semantic_body(snapshot, request)
    run = replay_link_response(
        snapshot=snapshot, request=request, response=wrap(body)
    ).to_dict()
    assert {p["content"]["applicability"] for p in run["proposals"]} == {"applies"}
    assert all(
        not r.startswith(("A", "I"))
        for p in run["proposals"]
        for r in p["content"]["support_refs"]
    )

    cases = {
        "does_not_apply": lambda rows: rows[0].update(applicability="does_not_apply"),
        "foreign evidence": lambda rows: rows[0].update(
            evidence=[rows[1]["evidence"][0]]
        ),
        "unknown evidence": lambda rows: rows[0].update(evidence=["A1.e999"]),
        "unknown endpoint": lambda rows: rows[0].update(authorization="A9"),
        "too many scopes": lambda rows: rows.extend([copy.deepcopy(rows[0])] * 4),
    }
    for name, mutate in cases.items():
        changed = copy.deepcopy(body)
        mutate(changed["relationships"])
        with pytest.raises(CurationError):
            replay_link_response(
                snapshot=snapshot, request=request, response=wrap(changed)
            )


def test_token_count_gate_runs_before_any_attempt_is_created(
    endpoint_contexts, tmp_path
):
    from remit.reconstruction.relationship.propose import build_link_requests
    from remit.reconstruction.relationship.transport import (
        execute_link_request,
        read_link_attempt,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0]
    with pytest.raises(CurationError, match="request_token_limit"):
        execute_link_request(
            snapshot=snapshot,
            request=request,
            attempt_dir=tmp_path / "over",
            provider=lambda api: response_for(snapshot, request),
            token_counter=lambda api: 176_001,
        )
    assert not (tmp_path / "over").exists()
    run = execute_link_request(
        snapshot=snapshot,
        request=request,
        attempt_dir=tmp_path / "ok",
        provider=lambda api: response_for(snapshot, request),
        token_counter=lambda api: 1234,
    )
    count = json.loads((tmp_path / "ok" / "input-token-count.json").read_bytes())
    assert count["input_tokens"] == 1234
    retained = read_link_attempt(tmp_path / "ok", snapshot=snapshot)
    assert retained["run"].canonical_bytes == run.canonical_bytes


def imported(snapshot, rows):
    from remit.reconstruction.relationship.curation import (
        import_link_run,
        start_relationship_curation,
    )
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        replay_link_response,
    )

    request = build_link_requests(snapshot)[0]
    response = wrap({"relationships": rows(snapshot, request)})
    run = replay_link_response(snapshot=snapshot, request=request, response=response)
    return import_link_run(
        start_relationship_curation(snapshot),
        snapshot=snapshot,
        request=request,
        response=response,
        run=run.to_dict(),
    )


def first_row(snapshot, request):
    return semantic_body(snapshot, request)["relationships"][:1]


def test_declaration_closure_is_explicit_human_and_only_for_open_pairs(
    endpoint_contexts,
):
    from remit.reconstruction.progress import covered_pair_refs, needed_pair_refs
    from remit.reconstruction.relationship.curation import (
        apply_relationship_actions,
        relationship_view,
    )

    snapshot = snapshot_with_auths(endpoint_contexts, 3)
    journal = imported(snapshot, first_row)
    view = relationship_view(journal, current_snapshot=snapshot).to_dict()
    work = view["worklist"]
    statuses = sorted(p["status"] for p in work)
    assert statuses == ["proposed", "unexamined", "unexamined"]
    covered = covered_pair_refs(journal.to_dict())
    assert needed_pair_refs(work, covered) == set()
    assert needed_pair_refs(work, set()) == {
        p["pair_id"] for p in work if p["status"] == "unexamined"
    }

    proposed = next(p for p in work if p["status"] == "proposed")
    open_pairs = [p for p in work if p["status"] == "unexamined"]
    interaction = open_pairs[0]["interaction_ref"]

    def closure(pair):
        return {
            "kind": "closure",
            "authorization_ref": pair["authorization_ref"],
            "interaction_refs": [pair["interaction_ref"]],
            "reviewer": "r1",
            "reason": "checked all remaining interactions",
        }

    with pytest.raises(CurationError, match="closure_pair_not_open"):
        apply_relationship_actions(
            journal,
            snapshot=snapshot,
            actions=[closure(proposed)],
            human_confirmed=True,
        )
    closed = apply_relationship_actions(
        journal,
        snapshot=snapshot,
        actions=[closure(open_pairs[0])],
        human_confirmed=True,
    )
    after = relationship_view(closed, current_snapshot=snapshot).to_dict()
    rows = {p["pair_id"]: p for p in after["worklist"]}
    assert rows[open_pairs[0]["pair_id"]]["status"] == "reviewed"
    assert rows[open_pairs[1]["pair_id"]]["status"] == "unexamined"
    assert rows[proposed["pair_id"]]["status"] == "proposed"
    accepted = after["accepted_relationships"]
    assert len(accepted) == 1
    revision = accepted[0]["revision"]
    assert revision["author_kind"] == "human" and revision["proposal_ref"] is None
    assert revision["content"]["applicability"] == "does_not_apply"
    assert revision["content"]["interaction_ref"] == interaction
    assert revision["content"]["target_scope"] == {
        "interaction_refs": [""],
        "constraints": [],
    }
    assert accepted[0]["decision"]["reason"].startswith("declaration-closure: ")
    with pytest.raises(CurationError, match="closure_pair_not_open"):
        apply_relationship_actions(
            closed,
            snapshot=snapshot,
            actions=[closure(open_pairs[0])],
            human_confirmed=True,
        )


def test_rejected_proposal_can_be_closed_in_the_same_atomic_batch(endpoint_contexts):
    from remit.reconstruction.relationship.curation import (
        apply_relationship_actions,
        relationship_view,
    )

    snapshot = snapshot_with_auths(endpoint_contexts, 1)
    journal = imported(snapshot, first_row)
    view = relationship_view(journal, current_snapshot=snapshot).to_dict()
    pair = view["worklist"][0]
    revision = view["revisions"][0]["revision_id"]
    closed = apply_relationship_actions(
        journal,
        snapshot=snapshot,
        actions=[
            {
                "kind": "decision",
                "subject": revision,
                "decision": "reject",
                "reviewer": "r1",
                "reason": "not targeted",
            },
            {
                "kind": "closure",
                "authorization_ref": pair["authorization_ref"],
                "interaction_refs": [pair["interaction_ref"]],
                "reviewer": "r1",
                "reason": "declaration does not target this interaction",
            },
        ],
        human_confirmed=True,
    )
    after = relationship_view(closed, current_snapshot=snapshot).to_dict()
    assert after["worklist"][0]["status"] == "reviewed"
    assert [
        r["revision"]["content"]["applicability"]
        for r in after["accepted_relationships"]
    ] == ["does_not_apply"]
