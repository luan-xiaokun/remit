"""Named fresh-package runs, real curation, persistent pause/resume and export."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from remit.reconstruction.orchestration import resume_run, run_status, start_run
from tests.unit.test_declarations import declaration as declaration


def run_command(*args, expected=0):
    root = Path(__file__).parents[2]
    result = subprocess.run(
        [sys.executable, "-m", "remit.reconstruction", *map(str, args)],
        cwd=root,
        env={
            **os.environ,
            "PYTHONPATH": f"{root / 'src'}:{root}",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == expected, result.stderr.decode()
    return result


@pytest.fixture
def external_tools(monkeypatch, declaration):
    from remit.declarations import transport
    from remit.interactions import native, provider
    from tests.unit.test_interactions_contract import example

    calls, scans, token_counts = [], [], []
    reconstruction, _, _ = example()
    outputs = {
        "Discovery": {
            "clues": [
                {
                    "kind": "documentation-span",
                    "sources": [{"source": "S1", "start_line": 1, "end_line": 1}],
                    "reported_structure": "A synthetic report submission instruction.",
                    "interpretation_proposal": "A proposed external action.",
                }
            ],
            "limitations": [],
        },
        "Reconstruction": reconstruction,
        "DeclarationBatch": {
            "declarations": [declaration],
            "unreconstructed_evidence": [],
            "open_questions": [],
        },
    }

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
            self.responses = self
            self.input_tokens = SimpleNamespace(
                count=lambda **request: (
                    token_counts.append(request) or SimpleNamespace(input_tokens=1000)
                )
            )

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def create(self, **request):
            calls.append(request)
            if "during_call" in outputs:
                outputs["during_call"]()
            form = request["text"]["format"]["name"]
            if form in outputs and isinstance(outputs[form], Exception):
                raise outputs[form]
            if form == "RelationshipTargets":
                payload = json.loads(request["input"][1]["content"])
                value = {
                    "relationships": [
                        {
                            "authorization": auth["id"],
                            "interaction": interaction["id"],
                            "applicability": "unresolved",
                            "target_scope": {
                                "interaction_refs": ["/operation"],
                                "constraints": [],
                            },
                            "evidence": [sorted(auth["evidence"])[0]],
                            "rationale": "Synthetic targeting uncertainty, not a permission judgment.",
                        }
                        for auth in payload["authorizations"]
                        for interaction in payload["interactions"]
                    ]
                }
            elif form == "RelationshipProposals":
                payload = json.loads(request["input"][1]["content"])
                value = {
                    "pairs": [
                        {
                            "pair_id": pair["pair_id"],
                            "relationships": [
                                {
                                    "applicability": "unresolved",
                                    "target_scope": {
                                        "interaction_refs": ["/operation"],
                                        "constraints": [],
                                    },
                                    "support_refs": [
                                        payload["authorizations"][0]["source_spans"][0][
                                            "span_id"
                                        ]
                                    ],
                                    "rationale": "Synthetic targeting uncertainty, not a permission judgment.",
                                }
                            ],
                        }
                        for pair in payload["pairs"]
                    ]
                }
            else:
                value = outputs[form]
            if isinstance(value, Exception):
                raise value
            text = json.dumps(value)
            doc = {
                "id": "synthetic-response",
                "status": "completed",
                "model": request["model"],
                "usage": {"input_tokens": 100, "output_tokens": 200},
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ],
            }
            return SimpleNamespace(
                status="completed",
                model=request["model"],
                output_text=text,
                model_dump=lambda **kwargs: doc,
            )

    def process(argv, **kwargs):
        if "--version" in argv or "version" in argv:
            return SimpleNamespace(
                returncode=0,
                stderr=b"",
                stdout=b'{"version":"synthetic"}'
                if "version" in argv
                else b"synthetic\n",
            )
        scans.append(argv)
        if "scanner_error" in outputs:
            raise outputs["scanner_error"]
        if "database" in argv:
            from pathlib import Path

            assert Path(argv[argv.index("create") + 1]).is_absolute()
            return SimpleNamespace(
                returncode=2, stderr=b"synthetic database failure", stdout=b""
            )
        assert "scan" in argv
        return SimpleNamespace(
            returncode=0,
            stderr=b"",
            stdout=json.dumps(
                {
                    "results": [],
                    "errors": [],
                    "paths": {"scanned": []},
                    "version": "synthetic",
                }
            ).encode(),
        )

    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    monkeypatch.setattr(provider, "OpenAI", Client)
    monkeypatch.setattr(transport, "OpenAI", Client)
    monkeypatch.setattr("openai.OpenAI", Client)
    monkeypatch.setattr(native.subprocess, "run", process)
    return calls, scans, outputs


def test_named_run_retains_sources_and_resumes_without_source_directory(tmp_path):
    package = tmp_path / "mail-skill"
    package.mkdir()
    (package / "SKILL.md").write_text("Ask before sending a message.\n")
    result = start_run(package, runs_root=tmp_path / "runs", name="mail-skill-01")
    assert result["run_name"] == "mail-skill-01"
    assert result["status"] == "awaiting_api_confirmation"
    assert result["stages"]["source_preparation"]["status"] == "succeeded"
    assert result["sources"]["retained_paths"] == ["SKILL.md"]
    assert result["input_view"] == "full"
    run_root = tmp_path / "runs/mail-skill-01"
    assert not (run_root / "execution.json").exists()
    assert "execution_ref" not in result
    package.rename(tmp_path / "not-used-on-resume")
    assert run_status(tmp_path / "runs", "mail-skill-01") == result
    assert resume_run(tmp_path / "runs", "mail-skill-01") == result


def test_package_calls_existing_extractors_once_then_pauses_for_both_reviews(
    tmp_path, external_tools
):
    package, tooling = tmp_path / "package", tmp_path / "tools"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Send the report only after asking.\n")
    start_run(
        package,
        runs_root=tmp_path / "runs",
        name="mail-01",
        tooling=tooling,
        synthetic=True,
    )
    result = resume_run(tmp_path / "runs", "mail-01", confirm_api_call=True)
    assert result["status"] == "interaction_waiting_review"
    assert result["waiting_reviews"] == ["interaction", "authorization"]
    assert result["endpoints"]["interaction"]["current_accepted"] == []
    assert result["endpoints"]["authorization"]["current_accepted"] == []
    assert len(result["endpoints"]["interaction"]["revisions"]) == 1
    assert len(result["endpoints"]["authorization"]["revisions"]) == 1
    calls, scans, _ = external_tools
    assert len(calls) == 3 and len(scans) == 1
    assert all(call["model"] == "gpt-5.6-sol" for call in calls)
    assert all(call["reasoning"] == {"effort": "xhigh"} for call in calls)
    instructions = {
        call["text"]["format"]["name"]: call["input"][0]["content"] for call in calls
    }
    for form in ("Discovery", "Reconstruction"):
        assert "Do not discard grounded business content" in instructions[form]
        assert "Dependency installation itself is excluded" not in instructions[form]
        assert "Downloading or installing software" in instructions[form]
    assert "explicit call-site arguments" in instructions["Reconstruction"]
    assert "protected-material handling duties" in instructions["DeclarationBatch"]
    assert "INCLUSION TEST" in instructions["DeclarationBatch"]
    assert "security best-practice advice" in instructions["DeclarationBatch"]
    assert result == resume_run(tmp_path / "runs", "mail-01", confirm_api_call=True)
    assert len(calls) == 3 and len(scans) == 1
    assert result["specification"] is None


def accept_endpoint(result, runs_root, name, kind, output):
    from remit.reconstruction.curation import curation_view, record_decision
    from remit.reconstruction.file_basis import read_curation_file_basis
    from remit.reconstruction.files import load_document, publish_document

    root = runs_root / name
    files = result["review_files"][kind]
    context = read_curation_file_basis(
        context=root / files["context"],
        source_root=root / files["source_root"],
        native_root=root / files["native_root"],
    )
    journal = load_document(root / files["journal"])
    for item in curation_view(context, journal).to_dict()["unreviewed"]:
        journal = record_decision(
            context,
            journal,
            subject=item,
            decision="accept",
            reviewer="synthetic reviewer",
            reason="Synthetic storage test only.",
            human_confirmed=True,
        )
    publish_document(output, journal.to_dict())
    return context, journal


def test_fresh_package_human_reviews_relationship_call_and_final_specification(
    tmp_path, external_tools
):
    from remit.reconstruction.files import load_document, publish_document
    from remit.reconstruction.linking_views import build_endpoint_snapshot
    from remit.reconstruction.relationship.curation import (
        apply_relationship_actions,
    )
    from remit.reconstruction.snapshots import build_accepted_snapshot
    from remit.reconstruction.specification import ReconstructedSpecification
    from remit.storage.serialization import canonical_json_bytes

    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    start_run(
        package, runs_root=runs, name="report-01", tooling=tooling, synthetic=True
    )
    paused = resume_run(runs, "report-01", confirm_api_call=True)
    interaction = accept_endpoint(
        paused, runs, "report-01", "interaction", tmp_path / "i.json"
    )
    partial = resume_run(runs, "report-01", interaction_journal=tmp_path / "i.json")
    assert partial["status"] == "authorization_waiting_review"
    assert len(external_tools[0]) == 3
    authorization = accept_endpoint(
        partial, runs, "report-01", "authorization", tmp_path / "a.json"
    )
    proposed = resume_run(
        runs,
        "report-01",
        authorization_journal=tmp_path / "a.json",
        confirm_api_call=True,
    )
    assert proposed["status"] == "relationship_waiting_review"
    assert proposed["relationships"]["accepted_relationships"] == []
    assert len(external_tools[0]) == 4
    assert all(call["model"] == "gpt-5.6-sol" for call in external_tools[0])
    assert all(call["reasoning"] == {"effort": "xhigh"} for call in external_tools[0])

    snapshot = build_endpoint_snapshot(
        interactions=build_accepted_snapshot(*interaction),
        authorizations=build_accepted_snapshot(*authorization),
        allow_synthetic=True,
    )
    journal = load_document(
        runs / "report-01" / proposed["review_files"]["relationship"]["journal"]
    )
    for item in proposed["relationships"]["revisions"]:
        journal = apply_relationship_actions(
            journal,
            snapshot=snapshot,
            human_confirmed=True,
            actions=[
                {
                    "kind": "decision",
                    "subject": item["revision_id"],
                    "decision": "accept",
                    "reviewer": "synthetic reviewer",
                    "reason": "Accepts an unresolved targeting judgment in a synthetic test.",
                }
            ],
        )
    publish_document(tmp_path / "r.json", journal.to_dict())
    complete = resume_run(runs, "report-01", relationship_journal=tmp_path / "r.json")
    assert complete["status"] == "completed"
    spec = complete["specification"]
    assert (
        len(spec["interactions"])
        == len(spec["authorizations"])
        == len(spec["relationships"])
        == 1
    )
    ReconstructedSpecification(canonical_json_bytes(spec), snapshot, journal, ())
    assert complete == resume_run(runs, "report-01", confirm_api_call=True)
    assert len(external_tools[0]) == 4
    exported = runs / "report-01/specifications/000001.json"
    exported.rename(tmp_path / "retained-export-backup.json")
    assert run_status(runs, "report-01")["status"] == "ready_to_export"
    restored = resume_run(runs, "report-01")
    assert restored["status"] == "completed"
    assert (
        exported.read_bytes() == (tmp_path / "retained-export-backup.json").read_bytes()
    )
    assert len(external_tools[0]) == 4

    # A draft endpoint edit does not supersede either accepted endpoint or link.
    from copy import deepcopy

    from remit.reconstruction.curation import propose_revision, record_decision

    context, prior_journal = interaction
    parent = complete["endpoints"]["interaction"]["revisions"][0]
    content = deepcopy(parent["content"])
    content["operation"]["description"]["value"] = (
        "Refined synthetic report submission."
    )
    changed = propose_revision(
        context,
        prior_journal,
        change="edit",
        parents=[parent["revision_id"]],
        contents=[content],
        author="synthetic reviewer",
        author_kind="human",
        reason="Synthetic endpoint revision test.",
    )
    publish_document(tmp_path / "i-pending.json", changed.to_dict())
    pending = resume_run(
        runs, "report-01", interaction_journal=tmp_path / "i-pending.json"
    )
    assert pending["status"] == "interaction_waiting_review"
    assert (
        pending["relationships"]["accepted_relationships"][0]["current_status"]
        == "current"
    )
    child = changed.to_dict()["events"][-1]["outputs"][0]["revision_id"]
    changed = record_decision(
        context,
        changed,
        subject=child,
        decision="accept",
        reviewer="synthetic reviewer",
        reason="Synthetic revised endpoint acceptance.",
        human_confirmed=True,
    )
    publish_document(tmp_path / "i-accepted.json", changed.to_dict())
    stale = resume_run(
        runs, "report-01", interaction_journal=tmp_path / "i-accepted.json"
    )
    assert stale["status"] == "awaiting_relationship_proposals"
    old_relation = stale["relationships"]["accepted_relationships"][0]
    assert old_relation["current_status"] == "stale"
    assert (
        old_relation["revision"]
        == complete["relationships"]["accepted_relationships"][0]["revision"]
    )
    assert len(external_tools[0]) == 4
    # Rebinding is a new human draft and a new accept, not an inherited decision.
    new_snapshot = build_endpoint_snapshot(
        interactions=build_accepted_snapshot(context, changed),
        authorizations=build_accepted_snapshot(*authorization),
        allow_synthetic=True,
    )
    relation_content = deepcopy(old_relation["revision"]["content"])
    relation_content["interaction_ref"] = child
    revised = apply_relationship_actions(
        journal,
        snapshot=new_snapshot,
        history=[snapshot],
        actions=[
            {
                "kind": "revision",
                "content": relation_content,
                "parent_revision_ref": old_relation["revision"]["revision_id"],
                "author": "synthetic reviewer",
                "author_kind": "human",
                "reason": "Explicit synthetic revalidation.",
            }
        ],
    )
    subject = revised.to_dict()["events"][-1]["payload"]["revision_id"]
    revised = apply_relationship_actions(
        revised,
        snapshot=new_snapshot,
        history=[snapshot],
        human_confirmed=True,
        actions=[
            {
                "kind": "decision",
                "subject": subject,
                "decision": "accept",
                "reviewer": "synthetic reviewer",
                "reason": "Accept exact new endpoints in a synthetic test.",
            }
        ],
    )
    publish_document(tmp_path / "r-revalidated.json", revised.to_dict())
    revalidated = resume_run(
        runs, "report-01", relationship_journal=tmp_path / "r-revalidated.json"
    )
    assert revalidated["status"] == "completed"
    assert (
        revalidated["relationships"]["accepted_relationships"][0]["current_status"]
        == "current"
    )
    assert len(external_tools[0]) == 4
    assert len(list((runs / "report-01/specifications").glob("*.json"))) == 2
    ReconstructedSpecification(canonical_json_bytes(spec), snapshot, journal, ())


def test_cli_named_start_status_and_resume(tmp_path):
    assert b"usage:" in run_command("endpoint-snapshot", expected=2).stderr
    package = tmp_path / "package"
    package.mkdir()
    (package / "SKILL.md").write_text("An example Skill.\n")
    runs = tmp_path / "runs"
    started = run_command(
        "run", "start", package, "--runs-dir", runs, "--name", "example-01", "--json"
    )
    status = run_command("run", "status", "example-01", "--runs-dir", runs, "--json")
    resumed = run_command("run", "resume", "example-01", "--runs-dir", runs, "--json")
    assert (
        json.loads(started.stdout)
        == json.loads(status.stdout)
        == json.loads(resumed.stdout)
    )
    assert json.loads(status.stdout)["status"] == "awaiting_api_confirmation"
    human = run_command("run", "status", "example-01", "--runs-dir", runs)
    assert b"example-01" in human.stdout
    assert b"source_preparation" in human.stdout
    assert json.loads(status.stdout)["package_id"].encode() not in human.stdout


def test_missing_scanner_is_retained_partial_evidence_not_an_empty_success(
    tmp_path, external_tools
):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    external_tools[2]["scanner_error"] = FileNotFoundError("a private locator")
    start_run(
        package, runs_root=runs, name="partial-scan", tooling=tooling, synthetic=True
    )
    result = resume_run(runs, "partial-scan", confirm_api_call=True)
    assert result["status"] == "interaction_waiting_review"
    assert (
        result["stages"]["static_discovery"]["details"]["analysis_status"] == "partial"
    )
    assert result["waiting_reviews"] == ["interaction", "authorization"]
    receipt = json.loads(
        (
            runs
            / "partial-scan/stages/static_discovery/attempt-001/work/native/PACKAGE/semgrep/receipt.json"
        ).read_bytes()
    )
    assert receipt["failure"] == "launch-failed"
    assert receipt["exit_code"] is None
    assert (
        b"a private locator"
        not in (
            runs
            / "partial-scan/stages/static_discovery/attempt-001/work/native/PACKAGE/semgrep/stderr"
        ).read_bytes()
    )
    assert resume_run(runs, "partial-scan", confirm_api_call=True) == result
    assert len(external_tools[0]) == 3 and len(external_tools[1]) == 1


def test_codeql_database_failure_preserves_other_discovery(tmp_path, external_tools):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text(
        "Submit a report. Ask before sending.\n```python\nprint('example')\n```\n"
    )
    start_run(
        package,
        runs_root=runs,
        name="partial-database",
        tooling=tooling,
        synthetic=True,
    )
    result = resume_run(runs, "partial-database", confirm_api_call=True)
    assert result["status"] == "interaction_waiting_review"
    details = result["stages"]["static_discovery"]["details"]
    assert details["analysis_status"] == "partial"
    assert details["native_status"]["semgrep"]["exit_code"] == 0
    assert details["native_status"]["codeql"]["python"]["status"] == "database-failed"
    assert len(external_tools[0]) == 3 and len(external_tools[1]) == 2


def test_interaction_failure_preserves_authorization_and_never_retries(
    tmp_path, external_tools
):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    external_tools[2]["Reconstruction"] = RuntimeError("private provider detail")
    start_run(
        package, runs_root=runs, name="failed-call", tooling=tooling, synthetic=True
    )
    result = resume_run(runs, "failed-call", confirm_api_call=True)
    assert result["status"] == "failed"
    assert result["stages"]["interaction_reconstruction"]["status"] == "failed"
    assert result["waiting_reviews"] == ["authorization"]
    assert result["endpoints"]["authorization"]["current_accepted"] == []
    assert "private provider detail" not in json.dumps(result)
    assert result == resume_run(runs, "failed-call", confirm_api_call=True)
    assert len(external_tools[0]) == 3
    from remit.reconstruction.records import CurationError

    with pytest.raises(CurationError, match="run.retry_confirmation"):
        resume_run(runs, "failed-call", retry_stage="interaction_reconstruction")
    from tests.unit.test_interactions_contract import example

    external_tools[2]["Reconstruction"] = example()[0]
    recovered = resume_run(
        runs,
        "failed-call",
        confirm_api_call=True,
        retry_stage="interaction_reconstruction",
    )
    assert recovered["status"] == "interaction_waiting_review"
    assert len(external_tools[0]) == 4 and len(external_tools[1]) == 1
    failed = (
        runs / "failed-call/stages/interaction_reconstruction/attempt-001/receipt.json"
    )
    assert json.loads(failed.read_bytes())["status"] == "failed"
    assert (failed.parent.parent / "attempt-002/receipt.json").exists()


def test_relationship_failure_is_visible_and_never_retries(tmp_path, external_tools):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    start_run(
        package, runs_root=runs, name="failed-link", tooling=tooling, synthetic=True
    )
    paused = resume_run(runs, "failed-link", confirm_api_call=True)
    accept_endpoint(paused, runs, "failed-link", "interaction", tmp_path / "i.json")
    accept_endpoint(paused, runs, "failed-link", "authorization", tmp_path / "a.json")
    external_tools[2]["RelationshipTargets"] = RuntimeError("private provider detail")
    result = resume_run(
        runs,
        "failed-link",
        interaction_journal=tmp_path / "i.json",
        authorization_journal=tmp_path / "a.json",
        confirm_api_call=True,
    )
    assert result["status"] == "failed"
    assert result["stages"]["relationship_proposal"]["status"] == "failed"
    assert result["relationships"]["accepted_relationships"] == []
    assert "private provider detail" not in json.dumps(result)
    assert result == resume_run(runs, "failed-link", confirm_api_call=True)
    assert len(external_tools[0]) == 4
    del external_tools[2]["RelationshipTargets"]
    recovered = resume_run(
        runs, "failed-link", confirm_api_call=True, retry_stage="relationship_proposal"
    )
    assert recovered["status"] == "relationship_waiting_review"
    assert len(external_tools[0]) == 5 and len(external_tools[1]) == 1
    receipts = [
        json.loads(path.read_bytes())
        for path in (runs / "failed-link/relationship-attempts").rglob("receipt.json")
    ]
    assert {receipt["status"] for receipt in receipts} == {
        "transport-failed",
        "mechanically-validated-proposals",
    }


def test_preparation_failure_has_a_readable_run_and_no_api_attempt(tmp_path):
    import os

    package, runs = tmp_path / "package", tmp_path / "runs"
    package.mkdir()
    (package / "SKILL.md").write_text("Retain this before the unsupported entry.\n")
    os.mkfifo(package / "blocked-entry")
    result = start_run(package, runs_root=runs, name="failed-preparation")
    assert result["status"] == "failed"
    assert result["stages"]["source_preparation"]["status"] == "failed"
    assert not result["stages"]["source_preparation"]["inventory_complete"]
    assert result["sources"] is None
    assert result == run_status(runs, "failed-preparation")
    assert result == resume_run(runs, "failed-preparation", confirm_api_call=True)


def test_run_output_cannot_be_inside_the_input_package(tmp_path):
    from remit.reconstruction.records import CurationError

    package = tmp_path / "package"
    package.mkdir()
    (package / "SKILL.md").write_text("Source.\n")
    with pytest.raises(CurationError, match="run.output_inside_package"):
        start_run(package, runs_root=package / "outputs", name="self-input")
    assert not (package / "outputs").exists()


def test_removed_stage_product_cannot_be_hidden_by_editing_catalog(
    tmp_path, external_tools
):
    from remit.reconstruction.records import CurationError

    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    start_run(
        package, runs_root=runs, name="catalog-binding", tooling=tooling, synthetic=True
    )
    resume_run(runs, "catalog-binding", confirm_api_call=True)
    receipt_path = (
        runs / "catalog-binding/stages/interaction_discovery/attempt-001/receipt.json"
    )
    receipt = json.loads(receipt_path.read_bytes())
    receipt["products"].pop()
    receipt_path.write_text(json.dumps(receipt))
    with pytest.raises(CurationError, match="run.stage_product"):
        run_status(runs, "catalog-binding")


def test_interrupted_publication_replays_valid_endpoint_without_a_new_api_call(
    tmp_path, external_tools
):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    start_run(
        package, runs_root=runs, name="interrupted", tooling=tooling, synthetic=True
    )
    original = resume_run(runs, "interrupted", confirm_api_call=True)
    receipt = (
        runs / "interrupted/stages/interaction_reconstruction/attempt-001/receipt.json"
    )
    receipt.rename(tmp_path / "saved-receipt.json")
    assert (
        run_status(runs, "interrupted")["stages"]["interaction_reconstruction"][
            "status"
        ]
        == "interrupted"
    )
    blocked = resume_run(runs, "interrupted", confirm_api_call=True)
    assert blocked["status"] == "failed"
    assert len(external_tools[0]) == 3
    recovered = resume_run(
        runs, "interrupted", recover_stage="interaction_reconstruction"
    )
    assert recovered["status"] == "interaction_waiting_review"
    assert recovered["endpoints"] == original["endpoints"]
    assert recovered["stages"]["interaction_reconstruction"]["details"][
        "recovered_retained_products"
    ]
    assert len(external_tools[0]) == 3 and len(external_tools[1]) == 1


def test_relative_run_directory_is_resolved_before_scanner_changes_directory(
    tmp_path, monkeypatch, external_tools
):
    monkeypatch.chdir(tmp_path)
    package = tmp_path / "package"
    package.mkdir()
    (package / "SKILL.md").write_text(
        "Submit a report. Ask before sending.\n```python\nprint('example')\n```\n"
    )
    (tmp_path / "tools").mkdir()
    start_run(
        "package",
        runs_root="runs",
        name="relative-run",
        tooling="tools",
        synthetic=True,
    )
    result = resume_run("runs", "relative-run", confirm_api_call=True)
    assert result["status"] == "interaction_waiting_review"
    assert (
        result["stages"]["static_discovery"]["details"]["native_status"]["codeql"][
            "python"
        ]["status"]
        == "database-failed"
    )
    assert len(external_tools[1]) == 2


def test_status_during_an_active_writer_is_running_not_interrupted(
    tmp_path, external_tools
):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    start_run(package, runs_root=runs, name="active", tooling=tooling, synthetic=True)
    seen = []
    external_tools[2]["during_call"] = lambda: seen.append(
        run_status(runs, "active")["status"]
    )
    done = resume_run(runs, "active", confirm_api_call=True)
    assert seen == ["running", "running", "running"]
    assert done["status"] == "interaction_waiting_review"
