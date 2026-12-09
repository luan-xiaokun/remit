"""Run-scoped review needs no journal paths and never automatically admits edits."""

import json
from copy import deepcopy

import pytest

from remit.reconstruction.__main__ import main
from remit.reconstruction.orchestration import resume_run, run_status, start_run
from remit.reconstruction.records import CurationError
from remit.reconstruction.run_curation import (
    apply_run_review_packet,
    build_run_review_packet,
)
from tests.integration.test_reconstruction_orchestration import (
    declaration as declaration,
)
from tests.integration.test_reconstruction_orchestration import (
    external_tools as external_tools,
)


def test_review_packet_full_flow_stale_atomic_and_no_calls(tmp_path, external_tools):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text("Submit a report. Ask before sending.\n")
    start_run(
        package, runs_root=runs, name="packet-01", tooling=tooling, synthetic=True
    )
    resume_run(runs, "packet-01", confirm_api_call=True)
    for kind in ("interaction", "authorization"):
        output = tmp_path / (kind + ".json")
        assert (
            main(
                [
                    "run",
                    "review-packet",
                    "packet-01",
                    "--runs-dir",
                    str(runs),
                    "--kind",
                    kind,
                    "--output",
                    str(output),
                ]
            )
            == 0
        )
        packet = json.loads(output.read_bytes())
        assert packet["actions"] == []
        subject = packet["view"]["unreviewed"][0]
        action = {
            "kind": "decision",
            "subject": subject,
            "decision": "accept",
            "reviewer": "synthetic reviewer",
            "reason": "Explicit test decision.",
        }
        packet["actions"] = [action]
        bad = deepcopy(packet)
        bad["actions"].append({**action, "subject": "nonexistent"})
        with pytest.raises(CurationError):
            apply_run_review_packet(runs, "packet-01", packet=bad, human_confirmed=True)
        assert (
            build_run_review_packet(runs, "packet-01", kind=kind)["view"][
                "current_accepted"
            ]
            == []
        )
        apply_run_review_packet(runs, "packet-01", packet=packet, human_confirmed=True)
        with pytest.raises(CurationError, match="stale_review_packet"):
            apply_run_review_packet(
                runs, "packet-01", packet=packet, human_confirmed=True
            )
    assert len(external_tools[0]) == 3
    resume_run(runs, "packet-01", confirm_api_call=True)
    packet = build_run_review_packet(runs, "packet-01", kind="relationship")
    packet["actions"] = [
        {
            "kind": "decision",
            "subject": packet["view"]["revisions"][0]["revision_id"],
            "decision": "accept",
            "reviewer": "synthetic reviewer",
            "reason": "Unresolved targeting accepted as faithful.",
        }
    ]
    apply_run_review_packet(runs, "packet-01", packet=packet, human_confirmed=True)
    done = resume_run(runs, "packet-01")
    assert done["status"] == "completed"
    assert len(external_tools[0]) == 4
    assert run_status(runs, "packet-01") == done
    # Only the latest journal file is read; earlier files are history (2026-10-10).
    assert run_status(runs, "packet-01")["status"] == "completed"
    packet = build_run_review_packet(runs, "packet-01", kind="interaction")
    parent = packet["view"]["current_accepted"][0]
    content = deepcopy(
        next(r for r in packet["view"]["revisions"] if r["revision_id"] == parent)[
            "content"
        ]
    )
    content["operation"]["description"]["value"] = "Refined synthetic submission."
    packet["actions"] = [
        {
            "kind": "revision",
            "change": "edit",
            "parents": [parent],
            "contents": [content],
            "author": "human",
            "author_kind": "human",
            "reason": "Refine only; no decision yet.",
            "source_observations": [],
        }
    ]
    apply_run_review_packet(runs, "packet-01", packet=packet, human_confirmed=True)
    pending = build_run_review_packet(runs, "packet-01", kind="interaction")
    assert pending["view"]["current_accepted"] == [parent]
    assert len(pending["view"]["unreviewed"]) == 1
    assert len(external_tools[0]) == 4
