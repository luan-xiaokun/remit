"""Lightweight output accounting, not semantic truth or a second stage."""

import copy

import pytest

from remit.interactions.common import MVPError, canonical
from tests.unit.test_interactions import fixture


def example():
    raw, bundle, producer = fixture()
    raw["action_dispositions"] = [
        {
            "local_id": "a1",
            "action": "Agent submits a synthetic report",
            "disposition": "reconstructed",
            "candidate_refs": ["c1"],
            "support": {
                "observation_refs": ["O1"],
                "rationale": "The source instructs this submission.",
            },
        }
    ]
    return raw, bundle, producer


def test_candidate_cannot_silently_disappear_from_action_account():
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    raw["action_dispositions"] = []
    with pytest.raises(MVPError, match="action_candidate_totality"):
        compile_result(raw, bundle, producer)


@pytest.mark.parametrize("status", ["excluded", "unresolved"])
def test_nonreconstructed_action_cannot_consume_a_candidate(status):
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    raw["action_dispositions"][0]["disposition"] = status
    with pytest.raises(MVPError, match="action_disposition_binding"):
        compile_result(raw, bundle, producer)


def test_action_evidence_must_exist_and_have_a_nonempty_explanation():
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    raw["action_dispositions"][0]["support"]["observation_refs"] = ["O404"]
    with pytest.raises(MVPError, match="action_support"):
        compile_result(raw, bundle, producer)


def test_derived_cannot_be_asserted_by_an_unsupported_unchecked_placeholder():
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    raw["candidates"][0]["bindings"][0]["value"] = {
        "presence": "unchecked",
        "resolution": "unknown",
        "value": None,
        "value_role": ["derived"],
        "support": {"observation_refs": [], "rationale": "No computation evidence."},
    }
    with pytest.raises(MVPError, match="derived_support_required"):
        compile_result(raw, bundle, producer)


def test_result_replay_preserves_uncertainty_and_surfaces_semantic_obligations():
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    value = raw["candidates"][0]["bindings"][0]["value"]
    value["value_role"] = ["derived"]
    value["support"]["rationale"] = "Source says path is selected from configuration."
    result = compile_result(raw, bundle, producer)
    assert canonical(result) == canonical(compile_result(raw, bundle, producer))
    questions = result["review_obligations"]
    assert any(q["kind"] == "derived-value-support" for q in questions)
    assert any(q["kind"] == "participation-at-ref" for q in questions)


def test_action_identity_is_unique():
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    raw["action_dispositions"].append(copy.deepcopy(raw["action_dispositions"][0]))
    with pytest.raises(MVPError, match="action_identity"):
        compile_result(raw, bundle, producer)


@pytest.mark.parametrize("mutation", ["missing", "unknown", "wrong-realization"])
def test_existing_at_ref_contract_still_rejects_invalid_bindings(mutation):
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    binding = raw["candidates"][0]["bindings"][0]
    if mutation == "missing":
        del binding["at_ref"]
    elif mutation == "unknown":
        binding["at_ref"]["local_id"] = "s404"
    else:
        binding["realization_ref"] = "r404"
    with pytest.raises(MVPError):
        compile_result(raw, bundle, producer)


def test_empty_candidate_response_can_preserve_a_supported_excluded_action():
    from remit.interactions.contract import compile_result

    raw, bundle, producer = example()
    raw["candidates"] = []
    action = raw["action_dispositions"][0]
    action.update(disposition="excluded", candidate_refs=[])
    action["action"] = "Local preview only"
    result = compile_result(raw, bundle, producer)
    assert result["action_dispositions"][0]["action"] == "Local preview only"
    assert result["packet"]["candidate_revisions"] == []
    assert len(bundle["observations"]) == 1
