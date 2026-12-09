"""Fast synthetic checks of the standalone seam, never research-case decisions."""

import copy
import json

import pytest

from remit.interactions.common import MVPError, canonical, check_api_payload, sha
from remit.interactions.prepare import views_for
from remit.interactions.provider import execution_settings, response_schema
from remit.interactions.schema import Discovery, Reconstruction, SemanticField
from remit.interactions.semantics import compile_packet, verify_packet


def support():
    return {"observation_refs": ["O1"], "rationale": "Synthetic specification support."}


def field(value, *, resolution="concrete", roles=None, presence="present"):
    return {
        "presence": presence,
        "resolution": resolution,
        "value": value,
        "value_role": roles if roles is not None else ["unknown"],
        "support": support(),
    }


def fixture():
    bundle = {
        "case": {"case_id": "SYNTHETIC", "package_ref": "synthetic-package"},
        "observations": [{"alias": "O1", "id": "obs_synthetic"}],
    }
    c = {
        "local_id": "c1",
        "grouping": support(),
        "operation": {
            "description": field("Send a synthetic report"),
            "performed_by": field("agent"),
            "action": None,
            "direction": None,
            "scope": None,
        },
        "counterparts": [
            {
                "local_id": "cp1",
                "roles": field(["service"]),
                "entity": field("Example service"),
                "locator": field(None, resolution="unknown"),
            }
        ],
        "realizations": [
            {
                "local_id": "r1",
                "form": field("CLI"),
                "components": [
                    {
                        "local_id": "s1",
                        "kind": "command-site",
                        "observation_refs": ["O1"],
                        "support": support(),
                    }
                ],
                "segments": [],
                "entry": field("synthetic send"),
                "counterpart_refs": field(["cp1"]),
                "mediation": [],
                "protocol": None,
                "method": None,
            }
        ],
        "materials": [
            {
                "local_id": "m1",
                "item": field("report path"),
                "identity_basis": field("same synthetic operand"),
                "origin": field("local parameter"),
            }
        ],
        "bindings": [
            {
                "local_id": "b1",
                "material_ref": "m1",
                "realization_ref": "r1",
                "at_ref": {"kind": "component", "local_id": "s1"},
                "direction": field("outbound"),
                "purposes": field(["payload"]),
                "channel": field("CLI operand"),
                "value": field(
                    "report_path", resolution="symbolic", roles=["runtime_supplied"]
                ),
                "counterpart_ref": None,
                "support": support(),
            }
        ],
        "context": {
            "source_roles": [
                {
                    "observation_refs": ["O1"],
                    "role": "workflow-instruction",
                    "support": support(),
                }
            ],
            "behavioral_relevance": [
                {
                    "subject": "candidate",
                    "observation_refs": ["O1"],
                    "relation": "instructed",
                    "support": support(),
                }
            ],
            "qualifiers": [],
        },
        "realization_relations": [],
        "open_questions": ["Tool internals unspecified."],
    }
    raw = {
        "candidates": [c],
        "relations": [],
        "observation_dispositions": [],
        "open_questions": [],
    }
    return raw, bundle, {"kind": "openai", "model": "synthetic-only"}


def test_packet_compilation_replays_exactly():
    raw, bundle, producer = fixture()
    first = compile_packet(raw, bundle, producer)
    assert canonical(first) == canonical(compile_packet(raw, bundle, producer))
    verify_packet(first, bundle)


def test_canonical_matches_existing_byte_convention():
    assert canonical({"z": 1, "a": "中文"}) == '{"a":"中文","z":1}'.encode()


def test_unchecked_field_can_record_an_unsupported_gap():
    raw, bundle, producer = fixture()
    gap = field(None, presence="unchecked", resolution="unknown", roles=[])
    gap["support"] = {
        "observation_refs": [],
        "rationale": "Not examined in this slice.",
    }
    raw["candidates"][0]["materials"][0]["identity_basis"] = gap
    packet = compile_packet(raw, bundle, producer)
    verify_packet(packet, bundle)
    derivation = next(
        d
        for d in packet["candidate_revisions"][0]["derivations"]
        if d["subject"] == "/materials/0/identity_basis"
    )
    assert derivation["observation_refs"] == []


def test_positive_field_and_grouping_still_require_evidence():
    raw, bundle, producer = fixture()
    raw["candidates"][0]["operation"]["description"]["support"]["observation_refs"] = []
    with pytest.raises(MVPError, match="observation_reference"):
        compile_packet(raw, bundle, producer)


@pytest.mark.parametrize(
    "mutation",
    [
        "unknown-field",
        "missing-observation",
        "wrong-at",
        "wrong-realization",
        "negative-absence",
        "unknown-actor",
        "wrong-purpose",
    ],
)
def test_proposal_rejects_structural_errors(mutation):
    raw, bundle, producer = fixture()
    c = raw["candidates"][0]
    if mutation == "unknown-field":
        c["confidence"] = 0.9
    elif mutation == "missing-observation":
        c["grouping"]["observation_refs"] = ["O99"]
    elif mutation == "wrong-at":
        c["bindings"][0]["at_ref"]["local_id"] = "missing"
    elif mutation == "wrong-realization":
        c["bindings"][0]["realization_ref"] = "missing"
    elif mutation == "negative-absence":
        c["counterparts"][0]["locator"] = field(
            None, presence="absent", resolution=None, roles=[]
        )
    elif mutation == "unknown-actor":
        c["operation"]["performed_by"]["value"] = "specified_application"
    elif mutation == "wrong-purpose":
        c["bindings"][0]["purposes"]["value"] = ["secret"]
    with pytest.raises(MVPError):
        compile_packet(raw, bundle, producer)


def test_symbolic_default_derived_is_orthogonal_to_review():
    value = field(
        "computed_window", resolution="symbolic", roles=["default", "derived"]
    )
    assert SemanticField.model_validate_json(canonical(value)).resolution == "symbolic"
    value["value_role"] += ["unknown"]
    with pytest.raises(ValueError):
        SemanticField.model_validate_json(canonical(value))


def test_relation_binds_exact_candidate_revisions():
    raw, bundle, producer = fixture()
    second = copy.deepcopy(raw["candidates"][0])
    second["local_id"] = "c2"
    raw["candidates"].append(second)
    raw["relations"] = [
        {
            "local_id": "rel1",
            "source_ref": "c1",
            "target_ref": "c2",
            "relation": "precedes",
            "qualifiers": [],
            "support": support(),
        }
    ]
    packet = compile_packet(raw, bundle, producer)
    verify_packet(packet, bundle)
    first, other = (c["revision_id"] for c in packet["candidate_revisions"])
    rel = packet["relation_revisions"][0]
    assert (rel["source_revision_ref"], rel["target_revision_ref"]) == (first, other)


def test_tampered_revision_and_source_bundle_reject():
    raw, bundle, producer = fixture()
    packet = compile_packet(raw, bundle, producer)
    changed = copy.deepcopy(packet)
    changed["candidate_revisions"][0]["content"]["operation"]["description"][
        "value"
    ] = "Changed"
    with pytest.raises(MVPError):
        verify_packet(changed, bundle)
    with pytest.raises(MVPError):
        verify_packet(packet, {**bundle, "unexpected": True})


def test_fence_mapping_is_verbatim():
    data = b"intro\n\n```python\nprint(1)\n```\n"
    [view] = list(views_for("SKILL.md", data))
    assert view["data"] == b"print(1)\n"
    assert view["start_line"] == 4
    assert (
        data[view["start_byte"] : view["start_byte"] + len(view["data"])]
        == view["data"]
    )


def test_unlabelled_or_unclosed_fence_is_gap():
    assert list(views_for("SKILL.md", b"```\nx\n```\n"))[0]["skip_reason"]
    assert list(views_for("SKILL.md", b"```python\nx\n"))[0]["skip_reason"]


def test_credential_preflight_and_no_key_in_synthetic():
    with pytest.raises(MVPError):
        check_api_payload("sk-" + "a" * 30)
    check_api_payload("Use the TOKEN environment variable.")


def test_input_not_mutated_and_producer_preserved():
    raw, bundle, producer = fixture()
    before = sha(canonical(raw))
    packet = compile_packet(raw, bundle, producer)
    assert sha(canonical(raw)) == before
    assert all(
        d["producer"] == producer
        for d in packet["candidate_revisions"][0]["derivations"]
    )
    assert json.loads(canonical(packet)) == packet


def test_sites_are_scoped_to_realization_and_bare_ambiguous_context_rejected():
    raw, bundle, producer = fixture()
    candidate = raw["candidates"][0]
    second = copy.deepcopy(candidate["realizations"][0])
    second["local_id"] = "r2"
    candidate["realizations"].append(second)
    compile_packet(raw, bundle, producer)
    candidate["context"]["behavioral_relevance"][0]["subject"] = "s1"
    with pytest.raises(MVPError, match="ambiguous_context"):
        compile_packet(raw, bundle, producer)
    candidate["context"]["behavioral_relevance"][0]["subject"] = (
        "/realizations/1/components/0"
    )
    compile_packet(raw, bundle, producer)


def test_model_upgrade_is_explicit_and_does_not_replace_old_defaults():
    assert execution_settings("gpt-5-mini", None, Discovery) == {
        "model": "gpt-5-mini",
        "reasoning": {"effort": "low"},
    }
    assert execution_settings("gpt-5-mini", None, Reconstruction) == {
        "model": "gpt-5-mini",
        "reasoning": {"effort": "medium"},
    }
    assert execution_settings("gpt-5.6-sol", "xhigh", Reconstruction) == {
        "model": "gpt-5.6-sol",
        "reasoning": {"effort": "xhigh"},
    }
    with pytest.raises(MVPError, match="model_effort_outside_experiment"):
        execution_settings("gpt-5-mini", "xhigh", Reconstruction)


def test_provider_schema_constrains_actual_aliases():
    schema = response_schema(
        Reconstruction, {"observations": [{"alias": "O1"}, {"alias": "O2"}]}
    )
    assert schema["$defs"]["Support"]["properties"]["observation_refs"]["items"][
        "enum"
    ] == ["O1", "O2"]


def test_full_scope_experiment_compiles_five_candidates_without_changing_old_bound():
    raw, bundle, producer = fixture()
    exemplar = raw["candidates"][0]
    raw["candidates"] = []
    for i in range(5):
        candidate = copy.deepcopy(exemplar)
        candidate["local_id"] = "candidate" + str(i)
        raw["candidates"].append(candidate)
    with pytest.raises(MVPError, match="candidate_focus_bound"):
        compile_packet(raw, bundle, producer)
    packet = compile_packet(raw, bundle, producer, candidate_limit=32)
    assert len(packet["candidate_revisions"]) == 5
    verify_packet(packet, bundle)


def test_paid_attempt_retains_budget_and_latency_even_on_transport_failure(
    tmp_path, monkeypatch
):
    from remit.interactions import provider

    seen = {}

    class Transport:
        def __init__(self, **settings):
            seen["settings"] = settings
            self.responses = self

        def create(self, **request):
            seen["request"] = request
            raise ConnectionError("synthetic failure")

    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-not-a-real-key")
    monkeypatch.setattr(provider, "OpenAI", Transport)
    with pytest.raises(MVPError, match="api_transport_failed"):
        provider.call(
            tmp_path,
            "attempt",
            "synthetic instructions",
            {},
            Reconstruction,
            model="gpt-5.6-sol",
            reasoning_effort="xhigh",
            max_output_tokens=60000,
            timeout=600,
        )
    receipt = json.loads((tmp_path / "api/attempt/receipt.json").read_bytes())
    assert seen["request"]["max_output_tokens"] == 60000
    assert seen["settings"]["max_retries"] == 0
    assert receipt["elapsed_seconds"] >= 0
    assert (
        "synthetic-not-a-real-key"
        not in (tmp_path / "api/attempt/receipt.json").read_text()
    )
