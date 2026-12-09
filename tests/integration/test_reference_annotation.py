"""Source-only annotation uses no proposal fixture, scanner, model or gold labels."""

import hashlib
from copy import deepcopy

import pytest

from remit.reconstruction.sources import bind_sources


def source_set():
    raw = b"Send a report to the archive service.\nAsk the user before sending.\n"
    return bind_sources(
        package_ref="synthetic-annotation-package",
        inventory=[
            {
                "path": "SKILL.md",
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
            }
        ],
        retained_sources={"SKILL.md": raw},
    )


def test_source_only_workspace_starts_empty_and_reloads_without_proposals(tmp_path):
    from remit.reconstruction.reference_annotation import (
        annotation_packets,
        create_annotation_workspace,
    )

    create_annotation_workspace(
        tmp_path, "alice-01", sources=source_set(), annotator="Alice", synthetic=True
    )
    pages = annotation_packets(tmp_path, "alice-01")
    assert set(pages) == {"interaction", "authorization", "relationship"}
    for kind in ("interaction", "authorization"):
        assert pages[kind]["view"]["revisions"] == []
        assert pages[kind]["view"]["current_accepted"] == []
        assert "proposal" not in pages[kind]["evidence"]
        assert pages[kind]["evidence"]["annotator"] == "Alice"
    assert pages["relationship"]["view"]["worklist"] == []
    assert pages == annotation_packets(tmp_path, "alice-01")


def test_start_from_package_retains_exact_source_and_reports_unavailable_files(
    tmp_path,
):
    from remit.reconstruction.reference_annotation import (
        annotation_packets,
        start_annotation,
    )

    package = tmp_path / "package"
    package.mkdir()
    (package / "SKILL.md").write_bytes(source_set().source_bytes("SKILL.md"))
    (package / "binary.dat").write_bytes(b"\x00\xff")
    report = start_annotation(
        package,
        root=tmp_path / "annotations",
        name="alice-01",
        annotator="Alice",
        synthetic=True,
    )
    assert report["source_set"]["unretained_paths"] == ["binary.dat"]
    assert (
        annotation_packets(tmp_path / "annotations", "alice-01")["interaction"]["view"][
            "revisions"
        ]
        == []
    )


def interaction_form(description="Send a report"):
    support = {
        "observation_refs": ["H1"],
        "rationale": "Synthetic source-first annotation.",
    }

    def fact(value):
        return {
            "presence": "present",
            "resolution": "concrete",
            "value": value,
            "value_role": [],
            "support": deepcopy(support),
        }

    return {
        "local_id": "c1",
        "grouping": deepcopy(support),
        "operation": {
            "description": fact(description),
            "performed_by": fact("agent"),
            "action": None,
            "direction": None,
            "scope": None,
        },
        "counterparts": [],
        "realizations": [],
        "materials": [],
        "bindings": [],
        "context": {"source_roles": [], "behavioral_relevance": [], "qualifiers": []},
        "realization_relations": [],
        "open_questions": [],
    }


def revision_action(content, *, change="add", parents=()):
    return {
        "kind": "revision",
        "change": change,
        "parents": list(parents),
        "contents": content if type(content) is list else [content],
        "source_observations": [
            {"alias": "H1", "path": "SKILL.md", "start_line": 1, "end_line": 1}
        ],
        "author": "Alice",
        "author_kind": "human",
        "reason": "Synthetic manual revision.",
    }


def submit(root, kind, action, *, name="alice-01"):
    from remit.reconstruction.reference_annotation import (
        annotation_packets,
        apply_annotation_packet,
    )

    packet = annotation_packets(root, name)[kind]
    packet["actions"] = [action]
    apply_annotation_packet(root, name, packet=packet, human_confirmed=True)
    return annotation_packets(root, name)[kind]["view"]


def accept(root, kind, subject):
    return submit(
        root,
        kind,
        {
            "kind": "decision",
            "subject": subject,
            "decision": "accept",
            "reviewer": "Alice",
            "reason": "Synthetic explicit acceptance.",
        },
    )


def test_manual_add_edit_and_accept_are_isolated_by_annotator_and_exact_basis(tmp_path):
    from remit.reconstruction.records import CurationError
    from remit.reconstruction.reference_annotation import (
        annotation_packets,
        apply_annotation_packet,
        create_annotation_workspace,
    )

    for name, annotator in (("alice-01", "Alice"), ("bob-01", "Bob")):
        create_annotation_workspace(
            tmp_path, name, sources=source_set(), annotator=annotator, synthetic=True
        )
    old_packet = annotation_packets(tmp_path, "alice-01")["interaction"]
    view = submit(tmp_path, "interaction", revision_action(interaction_form()))
    assert view["current_accepted"] == []
    first = view["revisions"][0]["revision_id"]
    accept(tmp_path, "interaction", first)
    view = submit(
        tmp_path,
        "interaction",
        revision_action(
            interaction_form("Send the archive report"), change="edit", parents=[first]
        ),
    )
    assert view["current_accepted"] == [first]
    second = view["unreviewed"][0]
    assert accept(tmp_path, "interaction", second)["current_accepted"] == [second]
    assert (
        annotation_packets(tmp_path, "bob-01")["interaction"]["view"]["revisions"] == []
    )
    old_packet["actions"] = [revision_action(interaction_form())]
    with pytest.raises(CurationError, match="stale"):
        apply_annotation_packet(
            tmp_path, "alice-01", packet=old_packet, human_confirmed=True
        )
    with pytest.raises(CurationError, match="stale"):
        apply_annotation_packet(
            tmp_path, "bob-01", packet=old_packet, human_confirmed=True
        )


def authorization_form():
    source = {"source": "S1", "start_line": 2, "end_line": 2}

    def fact(value):
        return {
            "presence": "present",
            "resolution": "concrete",
            "value": value,
            "support": [source],
            "note": "Synthetic source assertion.",
        }

    unknown = {
        "presence": "unchecked",
        "resolution": "unknown",
        "value": None,
        "support": [],
        "note": "Not specified in the synthetic source.",
    }
    return {
        "local_id": "D1",
        "summary": "Ask before sending",
        "normative_effect": "requirement",
        "primary_support": [source],
        "modality": None,
        "governed_action": {
            "actor": fact("agent"),
            "action": fact("send report"),
            "scope": unknown,
        },
        "authority": unknown,
        "applicability": {"conditions": unknown, "authority_basis": unknown},
        "decision_protocol": [],
        "lifecycle": [],
        "source_roles": [
            {
                "source_ref": source,
                "role": "operative-instruction",
                "basis": "Synthetic normative sentence.",
            }
        ],
        "implementation_evidence": [],
        "external_relevance": fact("send to archive"),
        "uncertainty": [],
    }


def test_annotation_export_preserves_manual_structure_and_is_not_adjudicated_gold(
    tmp_path,
):
    from remit.reconstruction.reference_annotation import (
        annotation_packets,
        create_annotation_workspace,
        export_annotation,
    )

    create_annotation_workspace(
        tmp_path, "alice-01", sources=source_set(), annotator="Alice", synthetic=True
    )
    for kind, form in (
        ("interaction", interaction_form()),
        ("authorization", authorization_form()),
    ):
        action = revision_action(form)
        if kind == "authorization":
            action["source_observations"] = []
        first = submit(tmp_path, kind, action)["unreviewed"][0]
        accept(tmp_path, kind, first)
        children = [deepcopy(form), deepcopy(form)]
        children[1]["local_id"] = "c2" if kind == "interaction" else "D2"
        split = revision_action(children, change="split", parents=[first])
        if kind == "authorization":
            split["source_observations"] = []
        view = submit(tmp_path, kind, split)
        children_ids = view["unreviewed"]
        assert accept(tmp_path, kind, children_ids[0])["current_accepted"] == [first]
        assert set(accept(tmp_path, kind, children_ids[1])["current_accepted"]) == set(
            children_ids
        )
        merge = revision_action(form, change="merge", parents=children_ids)
        if kind == "authorization":
            merge["source_observations"] = []
        merged = submit(tmp_path, kind, merge)["unreviewed"][0]
        accept(tmp_path, kind, merged)
    packets = annotation_packets(tmp_path, "alice-01")
    snapshot = packets["relationship"]["evidence"]
    content = {
        "schema": "reconstructed-spec-relationship-content/1",
        "interaction_ref": snapshot["interactions"][0]["revision_ref"],
        "authorization_ref": snapshot["authorizations"][0]["revision_ref"],
        "applicability": "unresolved",
        "target_scope": {"interaction_refs": [""], "constraints": []},
        "support_refs": [snapshot["authorizations"][0]["source_spans"][0]["span_id"]],
        "rationale": "Synthetic reviewer retains uncertain targeting.",
    }
    relationship = submit(
        tmp_path,
        "relationship",
        {
            "kind": "revision",
            "content": content,
            "parent_revision_ref": None,
            "author": "Alice",
            "author_kind": "human",
            "reason": "Synthetic manual relation.",
        },
    )
    subject = relationship["revisions"][0]["revision_id"]
    accept(tmp_path, "relationship", subject)
    output = export_annotation(tmp_path, "alice-01")
    assert output["mode"] == "source-only-reference-annotation"
    assert output["adjudicated_gold"] is False
    assert output["annotator"] == "Alice"
    spec = output["specification"]
    assert (
        len(spec["interactions"])
        == len(spec["authorizations"])
        == len(spec["relationships"])
        == 1
    )
    assert spec["relationships"][0]["content"]["applicability"] == "unresolved"
    assert spec["review_work"]["complete"] is True
    assert export_annotation(tmp_path, "alice-01") == output
    old_interaction = spec["interactions"][0]["revision_ref"]
    edited = submit(
        tmp_path,
        "interaction",
        revision_action(
            interaction_form("Send the revised archive report"),
            change="edit",
            parents=[old_interaction],
        ),
    )["unreviewed"][0]
    assert (
        len(export_annotation(tmp_path, "alice-01")["specification"]["relationships"])
        == 1
    )
    accept(tmp_path, "interaction", edited)
    changed_spec = export_annotation(tmp_path, "alice-01")["specification"]
    assert changed_spec["relationships"] == []
    assert len(changed_spec["review_work"]["stale_relationships"]) == 1
    assert changed_spec["review_work"]["pairs"][0]["status"] == "unexamined"
    rebound = {**content, "interaction_ref": edited}
    view = submit(
        tmp_path,
        "relationship",
        {
            "kind": "revision",
            "content": rebound,
            "parent_revision_ref": subject,
            "author": "Alice",
            "author_kind": "human",
            "reason": "Explicit synthetic re-review after endpoint change.",
        },
    )
    new_subject = next(
        r["revision_id"] for r in view["revisions"] if r["revision_id"] != subject
    )
    accept(tmp_path, "relationship", new_subject)
    assert (
        export_annotation(tmp_path, "alice-01")["specification"]["relationships"][0][
            "content"
        ]["interaction_ref"]
        == edited
    )


def test_persisted_reference_context_cannot_replay_assistant_authorship(tmp_path):
    from remit.reconstruction.curation import (
        propose_revision,
        read_context,
        start_source_only_curation,
    )
    from remit.reconstruction.records import CurationError
    from remit.reconstruction.reference_annotation import create_annotation_workspace

    sources = source_set()
    create_annotation_workspace(
        tmp_path, "alice-01", sources=sources, annotator="Alice", synthetic=True
    )
    context, journal = start_source_only_curation(
        kind="interaction",
        sources=sources,
        annotator="Alice",
        workspace_name="alice-01",
        synthetic=True,
    )
    with pytest.raises(CurationError, match="annotation|source.only"):
        propose_revision(
            context,
            journal,
            change="add",
            parents=[],
            contents=[interaction_form()],
            source_observations=revision_action(interaction_form())[
                "source_observations"
            ],
            author="Alice",
            author_kind="assistant",
            reason="Must not enter reference annotation.",
        )
    doc = context.to_dict()
    doc["proposal"] = {"candidates": []}
    with pytest.raises(CurationError):
        read_context(doc, sources=sources)


def test_annotation_export_verification_rejects_rehashed_semantic_replacement(tmp_path):
    from remit.reconstruction.records import CurationError, identified
    from remit.reconstruction.reference_annotation import (
        create_annotation_workspace,
        export_annotation,
        read_annotation_export,
    )

    create_annotation_workspace(
        tmp_path, "alice-01", sources=source_set(), annotator="Alice", synthetic=True
    )
    output = export_annotation(tmp_path, "alice-01")
    assert read_annotation_export(tmp_path, "alice-01", output) == output
    output["adjudicated_gold"] = True
    output = identified(
        "reference-annotation-export",
        {k: v for k, v in output.items() if k != "export_id"},
        "export_id",
    )
    with pytest.raises(CurationError):
        read_annotation_export(tmp_path, "alice-01", output)


def test_reference_commands_start_show_and_export_without_a_system_run(
    tmp_path, capsys
):
    from remit.reconstruction.files import load_document
    from remit.reconstruction.reference_command import main

    package = tmp_path / "package"
    package.mkdir()
    (package / "SKILL.md").write_bytes(source_set().source_bytes("SKILL.md"))
    root = str(tmp_path / "annotations")
    assert (
        main(
            [
                "start",
                "alice-01",
                "--package",
                str(package),
                "--annotator",
                "Alice",
                "--workspaces-dir",
                root,
            ]
        )
        == 0
    )
    assert main(["show", "alice-01", "--workspaces-dir", root]) == 0
    export = tmp_path / "reference.json"
    assert (
        main(["export", "alice-01", "--workspaces-dir", root, "--output", str(export)])
        == 0
    )
    assert load_document(export)["adjudicated_gold"] is False
    assert "Alice" in capsys.readouterr().out


def test_existing_annotation_creation_fails_before_touching_retained_source(tmp_path):
    from remit.reconstruction.records import CurationError
    from remit.reconstruction.reference_annotation import create_annotation_workspace

    create_annotation_workspace(
        tmp_path, "alice-01", sources=source_set(), annotator="Alice", synthetic=True
    )
    with pytest.raises(CurationError, match="exists"):
        create_annotation_workspace(
            tmp_path,
            "alice-01",
            sources=source_set(),
            annotator="Alice",
            synthetic=True,
        )


@pytest.mark.parametrize("event", [None, 1, {"kind": "revision", "payload": []}])
def test_malformed_reference_journal_has_bounded_error_before_graph_loading(
    tmp_path, event
):
    from remit.reconstruction.files import publish_document
    from remit.reconstruction.records import CurationError
    from remit.reconstruction.reference_annotation import (
        annotation_packets,
        create_annotation_workspace,
    )

    create_annotation_workspace(
        tmp_path, "alice-01", sources=source_set(), annotator="Alice", synthetic=True
    )
    publish_document(
        tmp_path / "alice-01/reviews/relationship/000001.json",
        {"proposal_runs": [], "events": [event]},
    )
    with pytest.raises(CurationError):
        annotation_packets(tmp_path, "alice-01")
