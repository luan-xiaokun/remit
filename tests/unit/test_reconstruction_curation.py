"""Both domain forms through source-bound curation; decisions here are synthetic."""

import hashlib
import json
from copy import deepcopy

import pytest

from remit.interactions.common import identity
from remit.reconstruction.curation import (
    curation_view,
    propose_revision,
    read_context,
    record_decision,
    start_curation,
)
from remit.reconstruction.records import CurationError, identified
from remit.reconstruction.sources import bind_sources
from tests.unit.test_declarations import (
    declaration as declaration,
)
from tests.unit.test_declarations import (
    payload as payload,
)


@pytest.fixture
def authorization_context(payload, declaration):
    raw = payload["sources"][0]["text"].encode()
    payload["package_ref"] = {"content_tree_id": "synthetic-package"}
    sources = bind_sources(
        package_ref="synthetic-package",
        inventory=[
            {
                "path": "SKILL.md",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
            }
        ],
        retained_sources={"SKILL.md": raw},
    )
    return start_curation(
        kind="authorization",
        sources=sources,
        native_input=payload,
        proposal={
            "declarations": [declaration],
            "unreconstructed_evidence": [],
            "open_questions": [],
        },
        producer={"kind": "synthetic-extractor"},
        synthetic=True,
    )


def decide(context, journal, subject, decision="accept"):
    return record_decision(
        context,
        journal,
        subject=subject,
        decision=decision,
        reviewer="synthetic reviewer",
        reason="Synthetic mechanics, not research admission.",
        human_confirmed=True,
    )


def change(context, journal, parents, contents, kind="edit"):
    return propose_revision(
        context,
        journal,
        change=kind,
        parents=parents,
        contents=contents,
        author="synthetic assistant",
        author_kind="assistant",
        reason="Source-grounded draft, not acceptance.",
    )


def test_decision_correction_retains_history_and_requires_exact_previous_decision(
    authorization_context,
):
    context, journal = authorization_context
    subject = curation_view(context, journal).to_dict()["revisions"][0]["revision_id"]
    accepted = decide(context, journal, subject)
    prior = accepted.to_dict()["events"][-1]
    args = dict(
        subject=subject,
        decision="reject",
        reviewer="synthetic reviewer",
        reason="Workflow requirement.",
        corrects_event_ref=prior["event_id"],
    )
    rejected = record_decision(context, accepted, **args, human_confirmed=True)
    assert rejected.to_dict()["events"][:-1] == accepted.to_dict()["events"]
    assert curation_view(context, accepted).to_dict()["current_accepted"] == [subject]
    assert curation_view(context, rejected).to_dict()["current_accepted"] == []
    with pytest.raises(CurationError, match="stale_decision_correction"):
        record_decision(context, rejected, **args, human_confirmed=True)


def test_correction_cannot_silently_restore_a_replaced_parent(authorization_context):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    journal = decide(context, journal, original["revision_id"])
    journal = change(context, journal, [original["revision_id"]], [original["content"]])
    child = curation_view(context, journal).to_dict()["unreviewed"][0]
    journal = decide(context, journal, child)
    view = curation_view(context, journal).to_dict()
    for subject, error in [
        (original["revision_id"], "superseded_subject"),
        (child, "correction_restores_replaced_revision"),
    ]:
        with pytest.raises(CurationError, match=error):
            record_decision(
                context,
                journal,
                subject=subject,
                decision="reject",
                reviewer="synthetic reviewer",
                reason="Must not restore other content.",
                corrects_event_ref=view["decisions"][subject]["event_id"],
                human_confirmed=True,
            )


def test_correction_cannot_silently_remove_an_accepted_split_sibling(
    authorization_context,
):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    right = deepcopy(original["content"])
    right["local_id"] = "D2"
    journal = change(
        context,
        journal,
        [original["revision_id"]],
        [original["content"], right],
        "split",
    )
    children = journal.to_dict()["events"][-1]["outputs"]
    for child in children:
        journal = decide(context, journal, child["revision_id"])
    view = curation_view(context, journal).to_dict()
    subject = children[0]["revision_id"]
    with pytest.raises(CurationError, match="correction_changes_other_revisions"):
        record_decision(
            context,
            journal,
            subject=subject,
            decision="reject",
            reviewer="synthetic reviewer",
            reason="Do not remove its sibling.",
            corrects_event_ref=view["decisions"][subject]["event_id"],
            human_confirmed=True,
        )


def test_auth_draft_and_rejected_edit_keep_exact_accepted_version(
    authorization_context,
):
    context, journal = authorization_context
    initial = curation_view(context, journal).to_dict()
    assert initial["current_accepted"] == []
    original = initial["revisions"][0]
    journal = decide(context, journal, original["revision_id"])
    edited = deepcopy(original["content"])
    edited["summary"] = "A more precise synthetic restriction."
    journal = change(context, journal, [original["revision_id"]], [edited])
    view = curation_view(context, journal).to_dict()
    assert view["current_accepted"] == [original["revision_id"]]
    child = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, child, "reject")
    assert curation_view(context, journal).to_dict()["current_accepted"] == [
        original["revision_id"]
    ]


def test_split_is_an_atomic_replacement_only_after_all_children_accepted(
    authorization_context,
):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    journal = decide(context, journal, original["revision_id"])
    left, right = deepcopy(original["content"]), deepcopy(original["content"])
    right["local_id"] = "D2"
    right["summary"] = "Another independently reviewed synthetic restriction."
    journal = change(
        context, journal, [original["revision_id"]], [left, right], "split"
    )
    children = journal.to_dict()["events"][-1]["outputs"]
    journal = decide(context, journal, children[0]["revision_id"])
    assert curation_view(context, journal).to_dict()["current_accepted"] == [
        original["revision_id"]
    ]
    journal = decide(context, journal, children[1]["revision_id"])
    view = curation_view(context, journal).to_dict()
    assert set(view["current_accepted"]) == {r["revision_id"] for r in children}
    assert view["superseded"] == [original["revision_id"]]
    assert original in view["revisions"]


@pytest.fixture
def interaction_context():
    # The native adapter above initializes the retained standalone
    # import layout. Reuse its synthetic form only after that import completes;
    # focused test collection must not depend on a prior MVP test module.
    from tests.unit.test_interactions import fixture as interaction_fixture

    proposal, _, producer = interaction_fixture()
    raw = b"Send a report.\nAsk first.\nA separately documented action.\n"
    sources = bind_sources(
        package_ref="synthetic-package",
        inventory=[
            {
                "path": "SKILL.md",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
            },
        ],
        retained_sources={"SKILL.md": raw},
    )
    span_body = {
        "package_ref": "synthetic-package",
        "source_alias": "S1",
        "path": "SKILL.md",
        "artifact_sha256": hashlib.sha256(raw).hexdigest(),
        "start_line": 1,
        "end_line": 1,
        "start_byte": 0,
        "end_byte": 15,
        "precision": "whole-source-lines",
    }
    span = {"id": identity("span", span_body), **span_body}
    native_raw = b'{"reported":"synthetic command"}'
    producer_row = {"id": identity("producer", producer), **producer}
    evidence_body = {
        "producer_ref": producer_row["id"],
        "native_path": "native/report.json",
        "native_sha256": hashlib.sha256(native_raw).hexdigest(),
        "native_record_ref": "/reported",
    }
    evidence = {"id": identity("evidence", evidence_body), **evidence_body}
    observation_body = {
        "package_ref": "synthetic-package",
        "kind": "documentation-span",
        "source_refs": [span["id"]],
        "evidence_refs": [evidence["id"]],
        "normalization_ref": "synthetic-normalizer/1",
        "structure": {"reported": "synthetic command"},
    }
    observation = {
        "alias": "O1",
        "id": identity("obs", observation_body),
        **observation_body,
    }
    bundle = {
        "schema": "interaction-mvp-observations/1",
        "case": {
            "case_id": "SYNTHETIC",
            "package_ref": "synthetic-package",
            "sources": [
                {
                    "alias": "S1",
                    "path": "SKILL.md",
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "bytes": len(raw),
                    "lines": 3,
                },
            ],
            "unexamined_files": [],
        },
        "source_spans": [span],
        "producers": [producer_row],
        "evidence": [evidence],
        "observations": [observation],
        "native_semantic_hints": [],
        "processing": [],
    }
    return start_curation(
        kind="interaction",
        sources=sources,
        native_input=bundle,
        proposal=proposal,
        producer=producer,
        synthetic=True,
        native_blobs={"native/report.json": native_raw},
    )


def test_interaction_structural_merge_keeps_unknowns_and_native_evidence(
    interaction_context,
):
    context, journal = interaction_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    extra = deepcopy(original["content"])
    extra["local_id"] = "extra-action"
    extra["operation"]["description"]["value"] = (
        "Another description of the documented action"
    )
    journal = change(context, journal, [], [extra], "add")
    added = journal.to_dict()["events"][-1]["outputs"][0]
    for revision in (original, added):
        journal = decide(context, journal, revision["revision_id"])
    merged = deepcopy(original["content"])
    merged["operation"]["description"]["value"] = "Consolidated documented action"
    journal = change(
        context,
        journal,
        [original["revision_id"], added["revision_id"]],
        [merged],
        "merge",
    )
    target = journal.to_dict()["events"][-1]["outputs"][0]
    assert len(curation_view(context, journal).to_dict()["current_accepted"]) == 2
    journal = decide(context, journal, target["revision_id"])
    view = curation_view(context, journal).to_dict()
    assert view["current_accepted"] == [target["revision_id"]]
    assert len(view["superseded"]) == 2
    assert target["content"]["counterparts"][0]["locator"]["resolution"] == "unknown"
    assert (
        context.to_dict()["native_input"]["evidence"][0]["native_path"]
        == "native/report.json"
    )


def test_accepting_refined_draft_replaces_ancestor_without_accepting_intermediate(
    authorization_context,
):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    journal = decide(context, journal, original["revision_id"])
    revision = deepcopy(original["content"])
    revision["summary"] = "First proposed revision"
    journal = change(context, journal, [original["revision_id"]], [revision])
    intermediate = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    revision["summary"] = "Refined proposed revision"
    journal = change(context, journal, [intermediate], [revision])
    final = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, final)
    view = curation_view(context, journal).to_dict()
    assert view["current_accepted"] == [final]
    assert set(view["superseded"]) == {original["revision_id"], intermediate}
    assert intermediate not in view["decisions"]


def test_competing_replacements_cannot_both_become_current(authorization_context):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    journal = decide(context, journal, original["revision_id"])
    proposals = []
    for name in ("First alternative", "Second alternative"):
        edited = deepcopy(original["content"])
        edited["summary"] = name
        journal = change(context, journal, [original["revision_id"]], [edited])
        proposals.append(journal.to_dict()["events"][-1]["outputs"][0]["revision_id"])
    journal = decide(context, journal, proposals[0])
    with pytest.raises(CurationError, match="competing_replacement"):
        decide(context, journal, proposals[1])


def test_source_first_interaction_addition_does_not_need_a_tool_hit(
    interaction_context,
):
    context, journal = interaction_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    content = json.loads(json.dumps(original["content"]).replace('"O1"', '"Added1"'))
    content["local_id"] = "missed-action"
    journal = propose_revision(
        context,
        journal,
        change="add",
        parents=[],
        contents=[content],
        author="synthetic assistant",
        author_kind="assistant",
        reason="Source-first omission repair.",
        source_observations=[
            {"alias": "Added1", "path": "SKILL.md", "start_line": 3, "end_line": 3}
        ],
    )
    added = journal.to_dict()["events"][-1]["outputs"][0]
    assert [s["start_line"] for s in added["source_spans"]] == [3]
    assert added["parent_revision_refs"] == []
    assert curation_view(context, journal).to_dict()["current_accepted"] == []
    assert len(context.to_dict()["native_input"]["observations"]) == 1
    journal = decide(context, journal, added["revision_id"])
    assert curation_view(context, journal).to_dict()["current_accepted"] == [
        added["revision_id"]
    ]


def test_field_edit_preserves_unchanged_field_authorship(interaction_context):
    context, journal = interaction_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    content = deepcopy(original["content"])
    content["operation"]["description"]["value"] = "Precisely described report action"
    journal = change(context, journal, [original["revision_id"]], [content])
    child = journal.to_dict()["events"][-1]["outputs"][0]
    assert child["inherited_fields"]["/operation/performed_by"] == [
        original["revision_id"]
    ]
    assert "/operation/description" not in child["inherited_fields"]
    assert child["origin"]["kind"] == "assistant-revision"
    assert original["origin"]["kind"] == "openai"


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-output-content",
        "duplicate-output",
        "wrong-native",
        "wrong-authority",
        "broken-chain",
        "unknown-key",
    ],
)
def test_forged_journal_rejected_even_with_recomputed_outer_identity(
    authorization_context, mutation
):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    edited = deepcopy(original["content"])
    edited["summary"] = "Draft"
    journal = change(context, journal, [original["revision_id"]], [edited])
    journal = decide(context, journal, original["revision_id"])
    doc = journal.to_dict()
    event = doc["events"][0]
    if mutation == "missing-output-content":
        del event["outputs"][0]["content"]
    elif mutation == "duplicate-output":
        event["outputs"] *= 2
    elif mutation == "wrong-native":
        event["outputs"][0]["native_revision"]["producer"] = {"kind": "fabricated"}
    elif mutation == "wrong-authority":
        doc["events"][1]["authority"] = "model-recommendation"
    elif mutation == "broken-chain":
        doc["events"][1]["previous_event_ref"] = "wrong"
    else:
        event["unexpected"] = "private-path-not-to-echo"
    previous = None
    for index, row in enumerate(doc["events"]):
        if mutation != "broken-chain":
            row["previous_event_ref"] = previous
        row = identified(
            "curation-event",
            {k: v for k, v in row.items() if k != "event_id"},
            "event_id",
        )
        doc["events"][index] = row
        previous = row["event_id"]
    doc = identified(
        "curation-journal",
        {k: v for k, v in doc.items() if k != "journal_id"},
        "journal_id",
    )
    with pytest.raises(CurationError):
        curation_view(context, doc)


@pytest.mark.parametrize("bad", [None, [], {}, "bad", object()])
def test_revision_request_container_errors_are_bounded(authorization_context, bad):
    context, journal = authorization_context
    with pytest.raises(CurationError):
        propose_revision(
            context,
            journal,
            change="add",
            parents=[],
            contents=[],
            author="author",
            author_kind="assistant",
            reason="draft",
            source_observations=bad,
        )


def test_automatic_decision_is_recorded_as_automatic_and_defer_can_be_decided_later(
    authorization_context,
):
    context, journal = authorization_context
    subject = curation_view(context, journal).to_dict()["revisions"][0]["revision_id"]
    automatic = record_decision(
        context,
        journal,
        subject=subject,
        decision="defer",
        reviewer="auto:declaration-check",
        reason="suggestion",
    )
    event = automatic.to_dict()["events"][-1]
    expected = "synthetic-test" if context.to_dict()["synthetic"] else "automatic"
    assert event["authority"] == expected
    journal = decide(context, journal, subject, "defer")
    assert curation_view(context, journal).to_dict()["deferred"] == [subject]
    journal = decide(context, journal, subject, "accept")
    assert curation_view(context, journal).to_dict()["current_accepted"] == [subject]


def test_refining_one_split_child_does_not_bypass_the_other_child(
    authorization_context,
):
    context, journal = authorization_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    journal = decide(context, journal, original["revision_id"])
    first, second = deepcopy(original["content"]), deepcopy(original["content"])
    second["local_id"] = "D2"
    journal = change(
        context, journal, [original["revision_id"]], [first, second], "split"
    )
    children = journal.to_dict()["events"][-1]["outputs"]
    first["summary"] = "Refined first rule"
    journal = change(context, journal, [children[0]["revision_id"]], [first])
    refined = journal.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    journal = decide(context, journal, refined)
    assert curation_view(context, journal).to_dict()["current_accepted"] == [
        original["revision_id"]
    ]
    journal = decide(context, journal, children[1]["revision_id"])
    assert set(curation_view(context, journal).to_dict()["current_accepted"]) == {
        refined,
        children[1]["revision_id"],
    }


def test_auth_can_add_a_source_first_omission_outside_extractor_file_selection(
    authorization_context,
):
    previous, _ = authorization_context
    basis = previous.to_dict()
    raw = b"Ask the owner before publication.\n"
    sources = bind_sources(
        package_ref=previous.sources.package_ref,
        inventory=previous.sources.to_dict()["package"]["inventory"]
        + [
            {
                "path": "reference.md",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
            }
        ],
        retained_sources={**dict(previous.sources.retained), "reference.md": raw},
    )
    context, journal = start_curation(
        kind="authorization",
        sources=sources,
        native_input=basis["native_input"],
        proposal=basis["proposal"],
        producer=basis["producer"],
        synthetic=True,
    )
    content = deepcopy(basis["proposal"]["declarations"][0])
    content = json.loads(json.dumps(content).replace('"S1"', '"S2"'))
    content["summary"] = "Source-first rule to review"
    journal = change(context, journal, [], [content], "add")
    child = journal.to_dict()["events"][-1]["outputs"][0]
    assert [s["path"] for s in child["source_spans"]] == ["reference.md"]
    assert len(context.to_dict()["native_input"]["sources"]) == 1
    assert len(context.review_sources()["sources"]) == 2
    assert curation_view(context, journal).to_dict()["current_accepted"] == []


def test_new_interaction_source_selection_is_inherited_but_cannot_be_rebound(
    interaction_context,
):
    context, journal = interaction_context
    original = curation_view(context, journal).to_dict()["revisions"][0]
    content = json.loads(json.dumps(original["content"]).replace('"O1"', '"Added1"'))
    journal = propose_revision(
        context,
        journal,
        change="add",
        parents=[],
        contents=[content],
        author="synthetic",
        author_kind="assistant",
        reason="Source-first selection",
        source_observations=[
            {"alias": "Added1", "path": "SKILL.md", "start_line": 3, "end_line": 3}
        ],
    )
    parent = journal.to_dict()["events"][-1]["outputs"][0]
    content["operation"]["description"]["value"] = "A refined source-first action"
    changed = change(context, journal, [parent["revision_id"]], [content])
    child = changed.to_dict()["events"][-1]["outputs"][0]
    assert child["source_observations"] == parent["source_observations"]
    with pytest.raises(CurationError, match="source_selection_conflict"):
        propose_revision(
            context,
            journal,
            change="edit",
            parents=[parent["revision_id"]],
            contents=[content],
            author="synthetic",
            author_kind="assistant",
            reason="Invalid rebinding",
            source_observations=[
                {"alias": "Added1", "path": "SKILL.md", "start_line": 1, "end_line": 1}
            ],
        )


def test_native_source_and_blob_substitution_are_rejected(interaction_context):
    context, _ = interaction_context
    with pytest.raises(CurationError):
        read_context(
            context.to_dict(),
            sources=context.sources,
            native_blobs={"native/report.json": b"changed"},
        )
    changed = context.to_dict()
    changed["native_input"]["source_spans"][0]["path"] = "elsewhere.md"
    with pytest.raises(CurationError):
        read_context(
            changed, sources=context.sources, native_blobs=dict(context.native_blobs)
        )


def test_repeated_local_form_labels_do_not_merge_distinct_added_interactions(
    interaction_context,
):
    context, journal = interaction_context
    content = deepcopy(
        curation_view(context, journal).to_dict()["revisions"][0]["content"]
    )
    added = []
    for description in (
        "First source-grounded action",
        "Second source-grounded action",
    ):
        content["operation"]["description"]["value"] = description
        journal = change(context, journal, [], [content], "add")
        added.append(journal.to_dict()["events"][-1]["outputs"][0])
    assert (
        added[0]["native_revision"]["candidate_id"]
        != added[1]["native_revision"]["candidate_id"]
    )


@pytest.mark.parametrize("bad", [[], "", object(), {1: b"x"}])
def test_context_blob_container_is_not_silently_coerced(authorization_context, bad):
    context, _ = authorization_context
    with pytest.raises(CurationError):
        read_context(context.to_dict(), sources=context.sources, native_blobs=bad)
