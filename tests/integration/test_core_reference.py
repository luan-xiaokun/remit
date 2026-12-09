"""Lightweight human references stay independent of full MVP objects and proposals."""

import pytest

from remit.reconstruction.records import CurationError


@pytest.fixture
def reference(tmp_path):
    from remit.reconstruction.core_reference import start_core_reference

    package = tmp_path / "package"
    package.mkdir()
    (package / "SKILL.md").write_text(
        "Agent uploads a report to the archive.\n"
        "Ask the owner before uploading customer reports.\n"
        "Keep the local report path for the upload command.\n"
    )
    root = tmp_path / "annotations"
    start_core_reference(package, root=root, name="alice-01", annotator="Alice")
    return root


def statement(value="agent uploads a report to the archive"):
    return {
        "statement": value,
        "scope": "",
        "notes": "",
        "sources": [{"path": "SKILL.md", "start": 1, "end": 1}],
    }


def save(root, kind, fields, item_id=None):
    from remit.reconstruction.core_reference import (
        apply_core_reference,
        read_core_reference,
    )

    current = read_core_reference(root, "alice-01")
    return apply_core_reference(
        root,
        "alice-01",
        annotator="Alice",
        basis=current["revision_id"],
        action={"operation": "save", "kind": kind, "id": item_id, "fields": fields},
    )


def test_blank_source_workspace_saves_short_reference_and_reopens(reference):
    from remit.reconstruction.core_reference import (
        export_core_reference,
        read_core_reference,
    )

    blank = read_core_reference(reference, "alice-01")
    assert blank["entries"] == []
    saved = save(reference, "interaction", statement())
    reopened = read_core_reference(reference, "alice-01")
    assert reopened == saved
    assert reopened["entries"][0]["id"] == "I1"
    assert reopened["entries"][0]["fields"] == statement()
    exported = export_core_reference(reference, "alice-01")
    assert exported["adjudicated_gold"] is False
    assert exported["format"] == "core-semantic-reference/1"
    assert exported["reference"]["entries"][0]["fields"] == statement()
    assert "specification" not in exported


def test_core_fields_round_trip_without_guessing_old_short_notes(reference):
    from remit.reconstruction.core_reference import (
        export_core_reference,
        read_core_reference,
    )

    old = save(reference, "interaction", statement())
    assert "performed_by" not in old["entries"][0]["fields"]
    fields = {
        **statement("upload reports"),
        "performed_by": "agent",
        "counterpart": "Archive service; selected project",
    }
    save(reference, "interaction", fields, "I1")
    auth = {
        **statement("Ask the owner before uploading customer reports"),
        "effect_strength": "requirement · mandatory",
        "scope": "customer reports",
    }
    save(reference, "authorization", auth)
    reopened = read_core_reference(reference, "alice-01")
    assert reopened["entries"][0]["fields"] == fields
    assert reopened["entries"][1]["fields"] == auth
    assert (
        export_core_reference(reference, "alice-01")["reference"]["entries"]
        == reopened["entries"]
    )


def test_unfilled_core_fields_remain_drafts_but_explicit_unknown_is_an_answer(
    reference,
):
    current = save(
        reference, "interaction", {**statement(), "performed_by": "", "counterpart": ""}
    )
    assert current["draft_items"] == ["I1"]
    current = save(
        reference,
        "interaction",
        {**statement(), "performed_by": "unknown", "counterpart": "来源未明确"},
        "I1",
    )
    assert current["draft_items"] == []
    current = save(
        reference,
        "authorization",
        {**statement("Ask before uploading"), "effect_strength": ""},
    )
    assert current["draft_items"] == ["A1"]


@pytest.mark.parametrize(
    "bad",
    [
        {"performed_by": "script", "counterpart": "archive"},
        {"performed_by": [], "counterpart": "archive"},
        {"performed_by": "agent", "counterpart": []},
        {"performed_by": "agent", "counterpart": "x" * 8001},
        {"performed_by": "agent"},
    ],
)
def test_invalid_core_fields_are_rejected_without_losing_saved_notes(reference, bad):
    from remit.reconstruction.core_reference import read_core_reference

    saved = save(reference, "interaction", statement())
    with pytest.raises(CurationError):
        save(reference, "interaction", {**statement(), **bad}, "I1")
    assert read_core_reference(reference, "alice-01") == saved


def test_explicit_remaining_pair_confirmation_and_endpoint_edits_need_recheck(
    reference,
):
    from remit.reconstruction.core_reference import apply_core_reference

    save(reference, "interaction", statement())
    save(reference, "interaction", statement("agent reads archive status"))
    current = save(reference, "authorization", statement("Ask before uploading"))
    assert len(current["pair_status"]["unexamined"]) == 2
    current = save(
        reference,
        "relationship",
        {
            "interaction_id": "I1",
            "authorization_id": "A1",
            "applicability": "applies",
            "scope": "customer reports",
            "notes": "",
        },
    )
    assert current["pair_status"]["unexamined"] == [
        {"interaction_id": "I2", "authorization_id": "A1"}
    ]
    current = apply_core_reference(
        reference,
        "alice-01",
        annotator="Alice",
        basis=current["revision_id"],
        action={"operation": "remaining_non_applicable"},
    )
    assert current["pair_status"]["unexamined"] == []
    relations = [e for e in current["entries"] if e["kind"] == "relationship"]
    assert [e["fields"]["applicability"] for e in relations] == [
        "applies",
        "does_not_apply",
    ]
    updated = save(
        reference,
        "interaction",
        statement("agent uploads or deletes archive reports"),
        "I1",
    )
    assert updated["pair_status"]["stale"] == ["R1"]
    assert relations[0]["endpoint_versions"]["I1"] == 1


def test_structural_edits_keep_lineage_and_probe_is_just_a_short_human_note(reference):
    from remit.reconstruction.core_reference import apply_core_reference

    current = save(reference, "interaction", statement("agent sends and reads reports"))
    current = apply_core_reference(
        reference,
        "alice-01",
        annotator="Alice",
        basis=current["revision_id"],
        action={
            "operation": "replace",
            "kind": "interaction",
            "parents": ["I1"],
            "contents": [
                statement("agent sends reports"),
                statement("agent reads reports"),
            ],
        },
    )
    assert [e["id"] for e in current["entries"] if e["active"]] == ["I2", "I3"]
    assert current["entries"][1]["parents"] == ["I1"]
    current = apply_core_reference(
        reference,
        "alice-01",
        annotator="Alice",
        basis=current["revision_id"],
        action={
            "operation": "replace",
            "kind": "interaction",
            "parents": ["I2", "I3"],
            "contents": [statement("agent manages archive reports")],
        },
    )
    assert current["entries"][-1]["parents"] == ["I2", "I3"]
    current = save(
        reference,
        "probe",
        {
            "basis_ids": ["I4"],
            "contrast": "public / customer report",
            "question": "What does this rule require?",
            "expected": "customer reports require approval",
            "notes": "",
        },
    )
    assert current["entries"][-1]["id"] == "P1"
    current = apply_core_reference(
        reference,
        "alice-01",
        annotator="Alice",
        basis=current["revision_id"],
        action={"operation": "remove", "id": "P1"},
    )
    assert current["entries"][-1]["active"] is False


def test_rejected_changes_cannot_overwrite_saved_notes(reference):
    from remit.reconstruction.core_reference import (
        apply_core_reference,
        read_core_reference,
    )

    before = save(reference, "interaction", statement())
    for annotator, basis, fields in [
        ("Someone else", before["revision_id"], statement()),
        ("Alice", "old page", statement()),
        (
            "Alice",
            before["revision_id"],
            {**statement(), "sources": [{"path": "SKILL.md", "start": 1, "end": 99}]},
        ),
        (
            "Alice",
            before["revision_id"],
            {**statement(), "system_proposal": "not allowed"},
        ),
    ]:
        with pytest.raises(CurationError):
            apply_core_reference(
                reference,
                "alice-01",
                annotator=annotator,
                basis=basis,
                action={
                    "operation": "save",
                    "kind": "interaction",
                    "id": "I1",
                    "fields": fields,
                },
            )
        assert read_core_reference(reference, "alice-01") == before


def test_export_keeps_drafts_and_changed_probe_basis_explicit(reference):
    from remit.reconstruction.core_reference import export_core_reference

    save(reference, "interaction", {**statement(), "sources": []})
    save(
        reference,
        "probe",
        {
            "basis_ids": ["I1"],
            "contrast": "public / private",
            "question": "Which rule applies?",
            "expected": "",
            "notes": "",
        },
    )
    save(reference, "interaction", statement("agent reads reports"), "I1")
    exported = export_core_reference(reference, "alice-01")
    assert exported["reference"]["stale_probes"] == ["P1"]
    assert exported["reference"]["draft_items"] == ["P1"]
    assert exported["adjudicated_gold"] is False


def test_command_can_show_and_export_short_reference(reference, tmp_path, capsys):
    import json

    from remit.reconstruction.core_reference_command import main

    assert main(["show", "alice-01", "--workspaces-dir", str(reference)]) == 0
    assert json.loads(capsys.readouterr().out)["objects"]["interaction"] == 0
    output = tmp_path / "reference.json"
    assert (
        main(
            [
                "export",
                "alice-01",
                "--workspaces-dir",
                str(reference),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert json.loads(output.read_text())["adjudicated_gold"] is False


@pytest.mark.parametrize(
    "mutation",
    [
        "unknown_field",
        "wrong_version",
        "broken_previous",
        "bad_active",
        "foreign_source",
    ],
)
def test_rehashed_invalid_saved_notes_fail_closed(reference, mutation):
    import json

    from remit.reconstruction.core_reference import read_core_reference
    from remit.reconstruction.records import identified

    save(reference, "interaction", statement())
    path = reference / "alice-01/revisions/000001.json"
    value = json.loads(path.read_text())
    if mutation == "unknown_field":
        value["entries"][0]["fields"]["system_answer"] = "unsupported"
    elif mutation == "wrong_version":
        value["entries"][0]["version"] = 99
    elif mutation == "broken_previous":
        value["previous"] = "not-the-previous-revision"
    elif mutation == "bad_active":
        value["entries"][0]["active"] = "true"
    else:
        value["entries"][0]["fields"]["sources"][0]["path"] = "../source"
    value = identified(
        "core-reference",
        {k: v for k, v in value.items() if k != "revision_id"},
        "revision_id",
    )
    path.write_text(json.dumps(value))
    with pytest.raises(CurationError):
        read_core_reference(reference, "alice-01")
