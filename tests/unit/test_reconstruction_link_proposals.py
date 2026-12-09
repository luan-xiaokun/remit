"""Proposal replay uses verified endpoints and retained Responses output, no network."""

import copy
import json

import pytest

from remit.reconstruction.records import CurationError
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
from tests.unit.test_reconstruction_relationships import relationship_content


@pytest.mark.parametrize(
    "mutation", ["version", "version-container", "old-label", "digest", "instruction"]
)
def test_rehashed_prompt_version_or_instruction_substitution_is_rejected(
    endpoint_contexts,
    mutation,
):
    from remit.reconstruction.records import identified
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        read_link_request,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0].to_dict()
    if mutation == "version":
        request["prompt_version"] = "relationship-targeting/999"
    elif mutation == "version-container":
        request["prompt_version"] = []
    elif mutation == "old-label":
        request["prompt_version"] = "relationship-targeting/1"
    elif mutation == "digest":
        request["prompt_sha256"] = "0" * 64
    else:
        import hashlib

        request["provider_request"]["input"][0]["content"] = "Decide actual permission."
        request["prompt_sha256"] = hashlib.sha256(
            b"Decide actual permission."
        ).hexdigest()
    request = identified(
        "link-request",
        {k: v for k, v in request.items() if k != "request_id"},
        "request_id",
    )
    with pytest.raises(CurationError, match="request_binding"):
        read_link_request(request, snapshot=snapshot)


def semantic_body(snapshot, request, applicability="applies"):
    from remit.reconstruction.relationship.semantic_input import (
        build_semantic_linking_input,
    )
    from remit.reconstruction.relationship.worklist import build_worklist

    content = relationship_content(snapshot)
    bindings = build_semantic_linking_input(snapshot).to_dict()["bindings"]
    alias = {b["revision_ref"]: a for a, b in bindings.items()}
    pairs = {p["pair_id"]: p for p in build_worklist(snapshot).to_dict()["pairs"]}
    rows = []
    for ref in request.to_dict()["pair_refs"]:
        a = alias[pairs[ref]["authorization_ref"]]
        i = alias[pairs[ref]["interaction_ref"]]
        rows.append(
            {
                "authorization": a,
                "interaction": i,
                "applicability": applicability,
                "target_scope": content["target_scope"],
                "evidence": [sorted(bindings[a]["evidence"])[0]],
                "rationale": content["rationale"],
            }
        )
    return {"relationships": rows}


def response_for(snapshot, request):
    body = semantic_body(snapshot, request)
    return {
        "id": "synthetic-response",
        "model": "gpt-5.6-sol",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {
                        "type": "output_text",
                        "text": json.dumps(body),
                    }
                ],
            }
        ],
        "usage": {"input_tokens": 42, "output_tokens": 9, "total_tokens": 51},
    }


def test_sol_request_response_and_run_replay_are_exact_and_not_decisions(
    endpoint_contexts,
):
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        read_link_run,
        replay_link_response,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    requests = build_link_requests(snapshot)
    assert len(requests) == 1
    request = requests[0]
    payload = request.to_dict()
    assert payload["endpoint_snapshot_ref"] == snapshot.snapshot_id
    api = payload["provider_request"]
    assert api["model"] == "gpt-5.6-sol"
    assert api["reasoning"] == {"effort": "xhigh"}
    assert api["store"] is False and "tools" not in api
    response = response_for(snapshot, request)
    run = replay_link_response(snapshot=snapshot, request=request, response=response)
    doc = run.to_dict()
    assert doc["pair_refs"] == payload["pair_refs"]
    assert doc["status"] == "mechanically-validated-proposals"
    content = doc["proposals"][0]["content"]
    expected = relationship_content(snapshot)
    assert content["support_refs"]
    assert {k: v for k, v in content.items() if k != "support_refs"} == {
        k: v for k, v in expected.items() if k != "support_refs"
    }
    assert "decision" not in doc and "accepted" not in doc
    assert (
        read_link_run(
            doc, snapshot=snapshot, request=request, response=response
        ).canonical_bytes
        == run.canonical_bytes
    )
    assert build_link_requests(snapshot)[0].canonical_bytes == request.canonical_bytes


@pytest.mark.parametrize(
    "mutation",
    [
        "shape",
        "duplicate",
        "extra",
        "refusal",
        "incomplete",
        "wrong-model",
        "scope",
        "decision",
        "tool",
    ],
)
def test_provider_failures_never_become_unresolved_or_negative_links(
    endpoint_contexts, mutation
):
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        replay_link_response,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0]
    response = response_for(snapshot, request)
    body = json.loads(response["output"][0]["content"][0]["text"])
    rows = body["relationships"]
    if mutation == "shape":
        body = {"pairs": []}
    elif mutation == "duplicate":
        rows *= 2
    elif mutation == "extra":
        rows[0]["authorization"] = "A9"
    elif mutation == "scope":
        rows[0]["target_scope"]["interaction_refs"] = ["/nonexistent"]
    elif mutation == "decision":
        rows[0]["decision"] = "accept"
    elif mutation == "incomplete":
        response["status"] = "incomplete"
    elif mutation == "wrong-model":
        response["model"] = "gpt-5-mini"
    elif mutation == "tool":
        response["output"].append({"type": "function_call"})
    response["output"][0]["content"][0]["text"] = json.dumps(body)
    if mutation == "refusal":
        response["output"][0]["content"] = [{"type": "refusal", "refusal": "synthetic"}]
    with pytest.raises(CurationError):
        replay_link_response(snapshot=snapshot, request=request, response=response)


@pytest.mark.parametrize(
    "mutation",
    [
        "empty",
        "duplicate",
        "foreign",
        "container",
        "member",
        "snapshot",
        "worklist",
        "payload",
        "response-schema",
        "extra-field",
        "digest",
    ],
)
def test_saved_request_remains_exactly_input_bound(endpoint_contexts, mutation):
    from remit.reconstruction.records import identified
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        read_link_request,
    )

    snapshot = snapshot_with_auths(endpoint_contexts, 2)
    doc = build_link_requests(snapshot)[0].to_dict()
    if mutation == "empty":
        doc["authorization_refs"] = []
    elif mutation == "duplicate":
        doc["authorization_refs"] *= 2
    elif mutation == "foreign":
        doc["authorization_refs"] = ["authorization-revision_" + "0" * 64]
    elif mutation == "container":
        doc["authorization_refs"] = {}
    elif mutation == "member":
        doc["authorization_refs"] = [{}]
    elif mutation in ("snapshot", "worklist"):
        doc["endpoint_snapshot_ref" if mutation == "snapshot" else "worklist_ref"] = (
            "foreign"
        )
    elif mutation == "payload":
        doc["provider_request"]["input"][1]["content"] += " "
    elif mutation == "response-schema":
        doc["provider_request"]["text"]["format"]["schema"]["properties"][
            "relationships"
        ]["maxItems"] = 1
    elif mutation == "extra-field":
        doc["accepted"] = True
    doc = identified(
        "link-request",
        {k: v for k, v in doc.items() if k != "request_id"},
        "request_id",
    )
    if mutation == "digest":
        doc["request_id"] = "link-request_" + "0" * 64
    with pytest.raises(CurationError, match="relationship.request_binding"):
        read_link_request(doc, snapshot=snapshot)


def test_run_rejects_rehashed_proposal_replacement(endpoint_contexts):
    from remit.reconstruction.records import identified
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        read_link_run,
        replay_link_response,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0]
    response = response_for(snapshot, request)
    run = replay_link_response(
        snapshot=snapshot, request=request, response=response
    ).to_dict()
    modified = copy.deepcopy(run)
    modified["proposals"][0]["content"]["rationale"] = "Altered meaning."
    modified = identified(
        "link-run", {k: v for k, v in modified.items() if k != "run_id"}, "run_id"
    )
    with pytest.raises(CurationError, match="run_binding"):
        read_link_run(modified, snapshot=snapshot, request=request, response=response)


def test_import_replays_proposals_without_creating_decisions(endpoint_contexts):
    from remit.reconstruction.relationship.curation import (
        import_link_run,
        read_relationship_journal,
        relationship_view,
        start_relationship_curation,
    )
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        replay_link_response,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0]
    response = response_for(snapshot, request)
    run = replay_link_response(snapshot=snapshot, request=request, response=response)
    before = start_relationship_curation(snapshot)
    journal = import_link_run(
        before, snapshot=snapshot, request=request, response=response, run=run.to_dict()
    )
    view = relationship_view(journal, current_snapshot=snapshot).to_dict()
    assert view["accepted_relationships"] == []
    assert view["decisions"] == {}
    assert view["worklist"][0]["status"] == "proposed"
    revision = view["revisions"][0]
    assert revision["proposal_ref"] == run.to_dict()["proposals"][0]["proposal_id"]
    assert revision["author_kind"] == "model"
    assert (
        read_relationship_journal(
            journal.to_dict(), snapshots=[snapshot]
        ).canonical_bytes
        == journal.canonical_bytes
    )
    assert before.to_dict()["events"] == []
    with pytest.raises(CurationError, match="duplicate_run"):
        import_link_run(
            journal,
            snapshot=snapshot,
            request=request,
            response=response,
            run=run.to_dict(),
        )


def test_transport_preserves_request_response_and_replays_without_retry(
    tmp_path, endpoint_contexts
):
    from remit.reconstruction.relationship.propose import build_link_requests
    from remit.reconstruction.relationship.transport import (
        execute_link_request,
        read_link_attempt,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0]
    calls = []

    def provider(api_request):
        calls.append(api_request)
        return response_for(snapshot, request)

    attempt = tmp_path / "attempt"
    result = execute_link_request(
        snapshot=snapshot, request=request, attempt_dir=attempt, provider=provider
    )
    assert len(calls) == 1
    assert result.to_dict()["status"] == "mechanically-validated-proposals"
    reread = read_link_attempt(attempt, snapshot=snapshot)
    assert reread["run"].canonical_bytes == result.canonical_bytes
    receipt = json.loads((attempt / "receipt.json").read_bytes())
    assert receipt["synthetic"] is True
    assert receipt["retry_performed"] is False
    assert (attempt / "response.json").stat().st_mode & 0o777 == 0o600
    with pytest.raises(CurationError, match="attempt_exists"):
        execute_link_request(
            snapshot=snapshot, request=request, attempt_dir=attempt, provider=provider
        )
    assert len(calls) == 1


@pytest.mark.parametrize("failure", ["transport", "omission", "incomplete"])
def test_failed_attempt_preserves_receipt_and_never_imports(
    tmp_path, endpoint_contexts, failure
):
    from remit.reconstruction.relationship.propose import build_link_requests
    from remit.reconstruction.relationship.transport import (
        execute_link_request,
        read_link_attempt,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0]
    calls = []

    def provider(api):
        calls.append(api)
        if failure == "transport":
            raise RuntimeError("private credential must not leak")
        response = response_for(snapshot, request)
        if failure == "omission":
            response["output"][0]["content"][0]["text"] = '{"pairs": []}'  # wrong shape
        else:
            response["status"] = "incomplete"
        return response

    attempt = tmp_path / "failure"
    with pytest.raises(CurationError) as error:
        execute_link_request(
            snapshot=snapshot, request=request, attempt_dir=attempt, provider=provider
        )
    assert "private credential" not in str(error.value)
    assert len(calls) == 1
    receipt = json.loads((attempt / "receipt.json").read_bytes())
    assert receipt["status"] in {"transport-failed", "response-invalid"}
    assert "private credential" not in json.dumps(receipt)
    assert not (attempt / "run.json").exists()
    with pytest.raises(CurationError, match="attempt_failed"):
        read_link_attempt(attempt, snapshot=snapshot)


def test_journal_cannot_silently_omit_a_retained_runs_proposal(endpoint_contexts):
    from remit.reconstruction.records import identified
    from remit.reconstruction.relationship.curation import (
        import_link_run,
        read_relationship_journal,
        start_relationship_curation,
    )
    from remit.reconstruction.relationship.propose import (
        build_link_requests,
        replay_link_response,
    )

    snapshot = joint_snapshot(endpoint_contexts)
    request = build_link_requests(snapshot)[0]
    response = response_for(snapshot, request)
    run = replay_link_response(snapshot=snapshot, request=request, response=response)
    journal = import_link_run(
        start_relationship_curation(snapshot),
        snapshot=snapshot,
        request=request,
        response=response,
        run=run.to_dict(),
    ).to_dict()
    journal["events"] = []
    journal = identified(
        "relationship-journal",
        {k: v for k, v in journal.items() if k != "journal_id"},
        "journal_id",
    )
    with pytest.raises(CurationError, match="proposal_totality"):
        read_relationship_journal(journal, snapshots=[snapshot])


def snapshot_with_auths(endpoint_contexts, count):
    from remit.reconstruction.curation import curation_view
    from tests.unit.test_reconstruction_curation import change, decide

    interaction, (context, journal) = endpoint_contexts
    original = curation_view(context, journal).to_dict()["revisions"][0]["content"]
    for number in range(2, count + 1):
        content = copy.deepcopy(original)
        content["local_id"] = f"D{number}"
        journal = change(context, journal, [], [content], "add")
        journal = decide(
            context,
            journal,
            journal.to_dict()["events"][-1]["outputs"][0]["revision_id"],
        )
    return joint_snapshot((interaction, (context, journal)))


def large_snapshot(endpoint_contexts, count=6):
    from remit.reconstruction.curation import curation_view, start_curation

    interaction, (context, journal) = endpoint_contexts
    content = copy.deepcopy(
        curation_view(context, journal).to_dict()["revisions"][0]["content"]
    )
    content["uncertainty"] = ["测" * 500 for _ in range(12)]
    content["decision_protocol"] = [
        {
            "aspect": "prior-ordering",
            "under_condition": None,
            "requirement_or_consequence": {
                **copy.deepcopy(content["governed_action"]["action"]),
                "value": "测" * 800,
                "note": "测" * 400,
            },
        }
        for _ in range(8)
    ]
    context, journal = start_curation(
        kind="authorization",
        sources=context.sources,
        native_input=context.to_dict()["native_input"],
        proposal={
            "declarations": [content],
            "unreconstructed_evidence": [],
            "open_questions": [],
        },
        producer={"kind": "synthetic-extractor"},
        synthetic=True,
    )
    from tests.unit.test_reconstruction_curation import decide

    journal = decide(
        context,
        journal,
        curation_view(context, journal).to_dict()["revisions"][0]["revision_id"],
    )
    return snapshot_with_auths((interaction, (context, journal)), count)
