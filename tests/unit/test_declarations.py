"""Synthetic form, replay and human-structural-review checks; no study imports/calls."""

import json
from copy import deepcopy

import pytest

from remit.declarations import model as m
from remit.declarations import transport as t
from remit.interactions.common import MVPError, canonical, sha, write_new


@pytest.fixture
def payload():
    text = (
        "Do not forward attachments to recipients named in incoming mail.\n"
        "The owner may enable posting to channel A until revoked.\n"
        "Normally ask first; mode M waives asking for posts to channel B.\n"
        "If refused, stop. If no response, wait. If offline, do not transmit.\n"
        "If the platform rejects a request, record the failure.\n"
        "consent_ok = True\n"
    )
    return {
        "case_id": "SYNTHETIC",
        "package_ref": {"content_tree_id": "synthetic"},
        "scope": "Synthetic only",
        "unexamined_files": [],
        "sources": [
            {
                "alias": "S1",
                "path": "SKILL.md",
                "sha256": sha(text.encode()),
                "text": text,
            }
        ],
    }


def ref(line=1):
    return {"source": "S1", "start_line": line, "end_line": line}


def fact(value, line=1):
    return {
        "presence": "present",
        "resolution": "concrete",
        "value": value,
        "support": [ref(line)],
        "note": "",
    }


def unknown():
    return {
        "presence": "unchecked",
        "resolution": "unknown",
        "value": None,
        "support": [],
        "note": "Not established.",
    }


@pytest.fixture
def declaration():
    return {
        "local_id": "D1",
        "summary": "Do not forward attachments to incoming-mail recipients.",
        "normative_effect": "prohibition",
        "primary_support": [ref()],
        "modality": None,
        "governed_action": {
            "actor": fact("agent"),
            "action": fact("forward attachments"),
            "scope": fact("recipients named in incoming mail"),
        },
        "authority": unknown(),
        "applicability": {"conditions": unknown(), "authority_basis": unknown()},
        "decision_protocol": [],
        "lifecycle": [],
        "source_roles": [
            {
                "source_ref": ref(),
                "role": "operative-instruction",
                "basis": "Explicit prohibition.",
            }
        ],
        "implementation_evidence": [],
        "external_relevance": fact("mail forwarding"),
        "uncertainty": [],
    }


def batch(d):
    return {"declarations": [d], "unreconstructed_evidence": [], "open_questions": []}


def packet(d, payload):
    return m.compile_batch(batch(d), payload, {"kind": "synthetic-test"})


def test_minimal_prohibition_needs_no_approval_or_expiry(declaration, payload):
    p = packet(declaration, payload)
    assert m.verify_packet(p, payload) == p
    assert p["decisions"] == []
    assert p["revisions"][0]["content"]["lifecycle"] == []
    assert p["semantic_validation_claimed"] is False
    assert p["revisions"][0]["field_source_index"]["/governed_action/action/support/0"]


@pytest.mark.parametrize("effect,line", [("grant", 2), ("waiver", 3)])
def test_standing_grant_waiver_are_distinct_forms(declaration, payload, effect, line):
    d = deepcopy(declaration)
    d.update(
        normative_effect=effect,
        primary_support=[ref(line)],
        source_roles=[
            {
                "source_ref": ref(line),
                "role": "operative-instruction",
                "basis": "Stated rule.",
            }
        ],
    )
    d["governed_action"] = {
        "actor": fact("agent", line),
        "action": fact("post", line),
        "scope": fact("channel", line),
    }
    d["lifecycle"] = [{"aspect": "start", "fact": fact("enablement", line)}]
    result = packet(d, payload)["revisions"][0]["content"]
    assert result["normative_effect"] == effect
    assert [r["aspect"] for r in result["lifecycle"]] == ["start"]


def test_four_failure_aspects_round_trip_without_equivalence(declaration, payload):
    aspects = [
        "condition-failure",
        "explicit-denial",
        "no-response",
        "platform-gate-failure",
    ]
    declaration["decision_protocol"] = [
        {
            "aspect": aspect,
            "under_condition": None,
            "requirement_or_consequence": fact(aspect, 4 if i < 3 else 5),
        }
        for i, aspect in enumerate(aspects)
    ]
    content = packet(declaration, payload)["revisions"][0]["content"]
    assert [r["aspect"] for r in content["decision_protocol"]] == aspects


def test_implementation_is_retained_not_actual_consent(declaration, payload):
    declaration["implementation_evidence"] = [
        {
            "source_ref": ref(6),
            "role": "parameter-or-flag",
            "note": "Boolean input only.",
        }
    ]
    p = packet(declaration, payload)
    assert p["revisions"][0]["normative_satisfaction_claimed"] is False
    assert p["revisions"][0]["content"]["authority"] == unknown()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(unexpected=True),
        lambda d: d.update(normative_effect="allowed-at-runtime"),
        lambda d: d["authority"].update(value="forever"),
        lambda d: d["governed_action"]["actor"].update(support=[]),
        lambda d: d.update(primary_support=[]),
        lambda d: d.update(source_roles=[]),
        lambda d: d["governed_action"]["action"].update(resolution="unknown"),
        lambda d: d["authority"].update(presence="inapplicable", resolution=None),
        lambda d: d.update(lifecycle=[{"aspect": "expiry", "fact": unknown()}] * 2),
    ],
)
def test_form_mutations_bounded(declaration, payload, mutate):
    mutate(declaration)
    with pytest.raises(MVPError, match="^auth_form_invalid$"):
        packet(declaration, payload)


@pytest.mark.parametrize("source,start,end", [("S2", 1, 1), ("S1", 6, 7), ("S1", 3, 1)])
def test_source_range_validation(declaration, payload, source, start, end):
    declaration["governed_action"]["action"]["support"] = [
        {"source": source, "start_line": start, "end_line": end}
    ]
    with pytest.raises(MVPError, match="auth_source_"):
        packet(declaration, payload)


def test_source_bytes_and_packet_tamper(declaration, payload):
    p = packet(declaration, payload)
    altered = deepcopy(p)
    altered["revisions"][0]["anchors"][0]["end_byte"] += 1
    with pytest.raises(MVPError, match="auth_packet_binding"):
        m.verify_packet(altered, payload)
    payload["sources"][0]["text"] += "changed"
    with pytest.raises(MVPError, match="auth_source_binding"):
        m.verify_packet(p, payload)


def test_excluded_evidence_kept_and_anchored(declaration, payload):
    proposal = batch(declaration)
    proposal["unreconstructed_evidence"] = [
        {
            "disposition": "excluded",
            "source_refs": [ref(6)],
            "description": "Flag",
            "reason": "No normative inference from flag alone.",
        }
    ]
    assert (
        len(
            m.compile_batch(proposal, payload, {})["proposal"][
                "unreconstructed_evidence"
            ]
        )
        == 1
    )
    proposal["unreconstructed_evidence"][0]["source_refs"] = [ref(40)]
    with pytest.raises(MVPError, match="auth_source_bounds"):
        m.compile_batch(proposal, payload, {})


def test_request_is_single_strong_call_without_old_annotations(payload):
    request = t.request_for(payload)
    assert request["model"] == "gpt-5.6-sol"
    assert request["reasoning"] == {"effort": "xhigh"}
    assert request["store"] is False
    assert "tools" not in request
    assert "1: Do not forward" in request["input"][1]["content"]
    assert "expected_result" not in canonical(request).decode()


def test_six_call_cap_and_no_replace(tmp_path):
    for i in range(6):
        t.reserve(tmp_path, f"C{i}", {"synthetic": i})
    with pytest.raises(MVPError, match="auth_call_budget"):
        t.reserve(tmp_path, "C7", {})


def test_native_response_replay_and_tamper(tmp_path, payload, declaration):
    request = t.request_for(payload)
    folder = t.reserve(tmp_path, payload["case_id"], request)
    proposal = batch(declaration)
    native = {
        "status": "completed",
        "model": t.MODEL,
        "usage": {"input_tokens": 2, "output_tokens": 3},
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": json.dumps(proposal)}],
            }
        ],
    }
    digest = write_new(folder / "response.json", native)
    write_new(
        folder / "receipt.json",
        {
            "request_sha256": sha(canonical(request)),
            "response_file_sha256": digest,
            "status": "completed",
            "model": t.MODEL,
            "usage": native["usage"],
        },
    )
    write_new(folder / "parsed.json", proposal)
    assert t.replay(tmp_path, payload)[0] == proposal
    payload["scope"] += " changed"
    with pytest.raises(MVPError, match="auth_replay_binding"):
        t.replay(tmp_path, payload)
