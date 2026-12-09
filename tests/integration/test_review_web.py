"""Local browser review uses real curation, not a second admission implementation."""

import http.client
import json
import os
import threading
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from subprocess import run as real_process

import pytest

from remit.reconstruction.orchestration import resume_run, start_run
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


@pytest.fixture
def review_run(tmp_path, external_tools, request):
    package, tooling, runs = tmp_path / "package", tmp_path / "tools", tmp_path / "runs"
    package.mkdir()
    tooling.mkdir()
    (package / "SKILL.md").write_text(
        getattr(request, "param", "Submit a report. Ask before sending.\n")
    )
    start_run(
        package, runs_root=runs, name="browser-01", tooling=tooling, synthetic=True
    )
    resume_run(runs, "browser-01", confirm_api_call=True)
    return runs


@contextmanager
def browser_server(runs):
    from remit.reconstruction.review_web import ReviewServer

    server = ReviewServer(runs, "browser-01", reviewer="synthetic reviewer", port=0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


def request(server, path, body=None, *, authenticated=True, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=30)
    supplied = {"X-Review-Token": server.access_token} if authenticated else {}
    if body is not None:
        supplied.update({"Content-Type": "application/json", "Origin": server.origin})
    supplied.update(headers or {})
    connection.request(
        "GET" if body is None else "POST",
        path,
        None if body is None else json.dumps(body),
        supplied,
    )
    response = connection.getresponse()
    raw = response.read()
    status, response_headers = response.status, dict(response.getheaders())
    connection.close()
    return status, response_headers, raw


def test_loaded_review_is_explicit_snapshot_and_stale_submission_still_fails(
    review_run,
):
    with browser_server(review_run) as server:
        code, _, raw = request(server, "/api/loaded-review/interaction")
        assert code == 200
        loaded = json.loads(raw)
        packet = build_run_review_packet(review_run, "browser-01", kind="interaction")
        assert loaded["packet"] == packet
        assert loaded["loaded_at"]
        subject = packet["view"]["unreviewed"][0]
        packet["actions"] = [
            {
                "kind": "decision",
                "subject": subject,
                "decision": "accept",
                "reviewer": "another synthetic reviewer",
                "reason": "Changed outside the browser.",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=packet, human_confirmed=True
        )
        assert (
            json.loads(request(server, "/api/loaded-review/interaction")[2]) == loaded
        )
        action = {
            "kind": "interaction",
            "basis": loaded["basis"],
            "human_confirmed": True,
            "action": {
                "kind": "decision",
                "subject": subject,
                "decision": "accept",
                "reason": "Old page must not overwrite newer review.",
            },
        }
        assert request(server, "/api/action", action)[0] == 409
        fresh = json.loads(request(server, "/api/review/interaction")[2])
        assert fresh["packet"]["view"]["current_accepted"] == [subject]
        assert json.loads(request(server, "/api/loaded-review/interaction")[2]) == fresh


@pytest.mark.parametrize("kind", ["interaction", "authorization"])
def test_human_can_correct_an_accidental_accept_without_rewriting_history(
    review_run, kind
):
    with browser_server(review_run) as server:
        page = json.loads(request(server, "/api/loaded-review/" + kind)[2])
        subject = page["packet"]["view"]["unreviewed"][0]
        body = {
            "kind": kind,
            "basis": page["basis"],
            "human_confirmed": True,
            "action": {
                "kind": "decision",
                "subject": subject,
                "decision": "accept",
                "reason": "Accidental click.",
            },
        }
        assert request(server, "/api/action", body)[0] == 200
        accepted = json.loads(request(server, "/api/loaded-review/" + kind)[2])
        prior = accepted["packet"]["view"]["decisions"][subject]
        correction = {
            **body,
            "basis": accepted["basis"],
            "action": {
                "kind": "correct-decision",
                "subject": subject,
                "corrects_event_ref": prior["event_id"],
                "decision": "reject",
                "reason": "Workflow requirement, not authorization.",
            },
        }
        code, _, raw = request(server, "/api/action", correction)
        assert code == 200, raw
        current = json.loads(request(server, "/api/loaded-review/" + kind)[2])
        view = current["packet"]["view"]
        assert subject not in view["current_accepted"]
        assert view["decisions"][subject]["decision"] == "reject"
        assert view["decisions"][subject]["corrects_event_ref"] == prior["event_id"]
        # The retained, earlier immutable journal still contains the original accept.
        history = sorted((review_run / "browser-01" / "reviews" / kind).glob("*.json"))
        old, new = (json.loads(p.read_text()) for p in history[-2:])
        assert old["events"][-1] == prior
        assert new["events"][:-1] == old["events"]
        assert request(server, "/api/action", correction)[0] == 409


@pytest.mark.parametrize("use_browser", [False, True])
def test_relationship_batch_is_explicit_atomic_and_version_bound(
    review_run, use_browser
):
    if use_browser and not os.environ.get("PLAYWRIGHT_MODULE"):
        pytest.skip("Opt-in local Chromium UI check")
    for kind in ("interaction", "authorization"):
        packet = build_run_review_packet(review_run, "browser-01", kind=kind)
        packet["actions"] = [
            {
                "kind": "decision",
                "subject": packet["view"]["unreviewed"][0],
                "decision": "accept",
                "reviewer": "preparer",
                "reason": "Checked endpoint.",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=packet, human_confirmed=True
        )
    resume_run(review_run, "browser-01", confirm_api_call=True)
    packet = build_run_review_packet(review_run, "browser-01", kind="relationship")
    content = deepcopy(packet["view"]["revisions"][0]["content"])
    content.update(
        applicability="does_not_apply", rationale="A distinct examined scope."
    )
    packet["actions"] = [
        {
            "kind": "revision",
            "content": content,
            "parent_revision_ref": None,
            "author": "preparer",
            "author_kind": "human",
            "reason": "Second synthetic scope.",
        }
    ]
    apply_run_review_packet(
        review_run, "browser-01", packet=packet, human_confirmed=True
    )
    with browser_server(review_run) as server:
        page = json.loads(request(server, "/api/loaded-review/relationship")[2])
        if use_browser:
            result = real_process(
                [
                    "node",
                    str(Path(__file__).parents[1] / "browser/relationship_batch.mjs"),
                ],
                env={
                    **os.environ,
                    "REVIEW_WEB_URL": server.origin + "/#token=" + server.access_token,
                },
                capture_output=True,
                text=True,
                timeout=90,
            )
            assert result.returncode == 0, result.stdout + result.stderr
            view = json.loads(request(server, "/api/loaded-review/relationship")[2])[
                "packet"
            ]["view"]
            assert len(view["decisions"]) == 2
            assert all(d["decision"] == "accept" for d in view["decisions"].values())
            return
        subjects = [r["revision_id"] for r in page["packet"]["view"]["revisions"]]
        body = {
            "kind": "relationship",
            "basis": page["basis"],
            "human_confirmed": True,
            "action": {
                "kind": "batch-decision",
                "subjects": subjects,
                "decision": "accept",
                "reason": "Individually checked both scopes.",
            },
        }
        for invalid in ([], [subjects[0], subjects[0]], [subjects[0], "missing"]):
            bad = deepcopy(body)
            bad["action"]["subjects"] = invalid
            assert request(server, "/api/action", bad)[0] == 400
            assert not json.loads(request(server, "/api/review/relationship")[2])[
                "packet"
            ]["view"]["decisions"]
        code, _, raw = request(server, "/api/action", body)
        assert code == 200, raw
        view = json.loads(request(server, "/api/loaded-review/relationship")[2])[
            "packet"
        ]["view"]
        assert set(view["decisions"]) == set(subjects)
        assert all(
            d["reviewer"] == "synthetic reviewer" for d in view["decisions"].values()
        )
        assert {
            r["revision"]["content"]["applicability"]
            for r in view["accepted_relationships"]
        } == {"unresolved", "does_not_apply"}
        assert request(server, "/api/action", body)[0] == 409


def test_endpoint_batch_decision_is_explicit_atomic_and_pending_only(review_run):
    with browser_server(review_run) as server:
        page = json.loads(request(server, "/api/loaded-review/interaction")[2])
        subjects = page["packet"]["view"]["unreviewed"]
        assert subjects
        body = {
            "kind": "interaction",
            "basis": page["basis"],
            "human_confirmed": True,
            "action": {
                "kind": "batch-decision",
                "subjects": subjects,
                "decision": "accept",
                "reason": "Checked each selected object.",
            },
        }
        for invalid in ([], subjects + ["missing"], [subjects[0], subjects[0]]):
            bad = deepcopy(body)
            bad["action"]["subjects"] = invalid
            assert request(server, "/api/action", bad)[0] == 400
        code, _, raw = request(server, "/api/action", body)
        assert code == 200, raw
        view = json.loads(request(server, "/api/loaded-review/interaction")[2])[
            "packet"
        ]["view"]
        assert set(view["current_accepted"]) == set(subjects)
        assert all(
            view["decisions"][s]["author"] == "synthetic reviewer" for s in subjects
        )
        # Already reviewed revisions are no longer eligible for a batch decision.
        assert request(server, "/api/action", body)[0] in (400, 409)


def test_web_declaration_closure_is_explicit_and_only_for_open_pairs(review_run):
    for kind in ("interaction", "authorization"):
        packet = build_run_review_packet(review_run, "browser-01", kind=kind)
        packet["actions"] = [
            {
                "kind": "decision",
                "subject": packet["view"]["unreviewed"][0],
                "decision": "accept",
                "reviewer": "preparer",
                "reason": "Checked endpoint.",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=packet, human_confirmed=True
        )
    resume_run(review_run, "browser-01", confirm_api_call=True)
    with browser_server(review_run) as server:
        page = json.loads(request(server, "/api/loaded-review/relationship")[2])
        pair = page["packet"]["view"]["worklist"][0]
        closure = {
            "kind": "relationship",
            "basis": page["basis"],
            "human_confirmed": True,
            "action": {
                "kind": "closure",
                "authorization_ref": pair["authorization_ref"],
                "interaction_refs": [pair["interaction_ref"]],
                "reason": "Checked every remaining interaction.",
            },
        }
        # The model proposal is still pending, so the pair is not open.
        assert request(server, "/api/action", closure)[0] == 400
        reject = {
            **closure,
            "action": {
                "kind": "batch-decision",
                "subjects": pair["outstanding_revision_refs"],
                "decision": "reject",
                "reason": "Not a target.",
            },
        }
        assert request(server, "/api/action", reject)[0] == 200
        page = json.loads(request(server, "/api/loaded-review/relationship")[2])
        closure["basis"] = page["basis"]
        code, _, raw = request(server, "/api/action", closure)
        assert code == 200, raw
        view = json.loads(request(server, "/api/loaded-review/relationship")[2])[
            "packet"
        ]["view"]
        row = next(p for p in view["worklist"] if p["pair_id"] == pair["pair_id"])
        assert row["status"] == "reviewed"
        accepted = view["accepted_relationships"][0]
        assert accepted["revision"]["author_kind"] == "human"
        assert accepted["revision"]["author"] == "synthetic reviewer"
        assert accepted["revision"]["content"]["applicability"] == "does_not_apply"


def test_source_citations_show_both_candidate_kinds_and_exact_supported_fields(
    review_run,
):
    with browser_server(review_run) as server:
        code, _, raw = request(server, "/api/source?kind=interaction&path=SKILL.md")
        assert code == 200
        source = json.loads(raw)
        citations = source["citations"]
        assert len(citations) == 2
        by_kind = {c["kind"]: c for c in citations}
        for citation in citations:
            assert (citation["start_line"], citation["end_line"]) == (1, 1)
            assert citation["status"] == "pending"
            assert citation["change_kind"] == "extraction"
        assert "/operation/description/support" in by_kind["interaction"]["fields"]
        assert "/governed_action/action/support/0" in by_kind["authorization"]["fields"]
        assert by_kind["interaction"]["description"] == "Send a synthetic report"
        assert source["citation_basis"]["source_set_id"]


def test_endpoint_submit_can_return_exact_updated_review_snapshot(review_run):
    packet = build_run_review_packet(review_run, "browser-01", kind="authorization")
    subject = packet["view"]["unreviewed"][0]
    packet["actions"] = [
        {
            "kind": "decision",
            "subject": subject,
            "decision": "accept",
            "reviewer": "synthetic reviewer",
            "reason": "Reviewed source.",
        }
    ]
    result = apply_run_review_packet(
        review_run,
        "browser-01",
        packet=packet,
        human_confirmed=True,
        include_updated_packet=True,
    )
    assert result["review_packet"] == build_run_review_packet(
        review_run, "browser-01", kind="authorization"
    )
    assert result["review_packet"]["view"]["current_accepted"] == [subject]


def test_correcting_endpoint_accept_invalidates_loaded_relationships(review_run):
    for kind in ("interaction", "authorization"):
        p = build_run_review_packet(review_run, "browser-01", kind=kind)
        p["actions"] = [
            {
                "kind": "decision",
                "subject": p["view"]["unreviewed"][0],
                "decision": "accept",
                "reviewer": "synthetic reviewer",
                "reason": "Checked.",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=p, human_confirmed=True
        )
    resume_run(review_run, "browser-01", confirm_api_call=True)
    p = build_run_review_packet(review_run, "browser-01", kind="relationship")
    relation = p["view"]["revisions"][0]["revision_id"]
    p["actions"] = [
        {
            "kind": "decision",
            "subject": relation,
            "decision": "accept",
            "reviewer": "synthetic reviewer",
            "reason": "Checked relationship.",
        }
    ]
    apply_run_review_packet(review_run, "browser-01", packet=p, human_confirmed=True)
    with browser_server(review_run) as server:
        old = json.loads(request(server, "/api/loaded-review/relationship")[2])
        assert (
            old["packet"]["view"]["accepted_relationships"][0]["current_status"]
            == "current"
        )
        page = json.loads(request(server, "/api/loaded-review/authorization")[2])
        subject = page["packet"]["view"]["current_accepted"][0]
        code, _, raw = request(
            server,
            "/api/action",
            {
                "kind": "authorization",
                "basis": page["basis"],
                "human_confirmed": True,
                "action": {
                    "kind": "correct-decision",
                    "subject": subject,
                    "decision": "reject",
                    "corrects_event_ref": page["packet"]["view"]["decisions"][subject][
                        "event_id"
                    ],
                    "reason": "Workflow requirement.",
                },
            },
        )
        assert code == 200, raw
        code, _, raw = request(server, "/api/loaded-review/relationship")
        assert code == 200, raw
        fresh = json.loads(raw)
        kept = fresh["packet"]["view"]["accepted_relationships"][0]
        assert kept["current_status"] == "stale"
        assert kept["revision"]["revision_id"] == relation
        assert (
            old["packet"]["view"]["accepted_relationships"][0]["current_status"]
            == "current"
        )
        page = json.loads(request(server, "/api/loaded-review/authorization")[2])
        code, _, raw = request(
            server,
            "/api/action",
            {
                "kind": "authorization",
                "basis": page["basis"],
                "human_confirmed": True,
                "action": {
                    "kind": "correct-decision",
                    "subject": subject,
                    "decision": "accept",
                    "corrects_event_ref": page["packet"]["view"]["decisions"][subject][
                        "event_id"
                    ],
                    "reason": "Synthetic re-acceptance needs relationship re-review.",
                },
            },
        )
        assert code == 200, raw
        code, _, raw = request(server, "/api/loaded-review/relationship")
        assert code == 200, raw
        view = json.loads(raw)["packet"]["view"]
        assert view["accepted_relationships"][0]["current_status"] == "stale"
        assert view["accepted_relationships"][0]["reasons"] == [
            "authorization_endpoint_decision_changed"
        ]
        assert view["worklist"][0]["accepted_revision_refs"] == []


@pytest.mark.parametrize(
    "review_run",
    ["Submit a report.\nAsk before sending.\nUnreferenced text.\n"],
    indirect=True,
)
def test_source_citations_preserve_manual_bindings_and_rejected_proposals(review_run):
    packet = build_run_review_packet(review_run, "browser-01", kind="interaction")
    original = packet["view"]["revisions"][0]
    content = deepcopy(original["content"])
    content["operation"]["description"]["support"] = {
        "observation_refs": ["ManualSecondLine"],
        "rationale": "Synthetic line selection.",
    }
    packet["actions"] = [
        {
            "kind": "revision",
            "change": "edit",
            "parents": [original["revision_id"]],
            "contents": [content],
            "source_observations": [
                {
                    "alias": "ManualSecondLine",
                    "path": "SKILL.md",
                    "start_line": 2,
                    "end_line": 2,
                },
                {
                    "alias": "UnusedThirdLine",
                    "path": "SKILL.md",
                    "start_line": 3,
                    "end_line": 3,
                },
            ],
            "author": "synthetic reviewer",
            "author_kind": "human",
            "reason": "Synthetic manual binding.",
        }
    ]
    apply_run_review_packet(
        review_run, "browser-01", packet=packet, human_confirmed=True
    )
    packet = build_run_review_packet(review_run, "browser-01", kind="interaction")
    packet["actions"] = [
        {
            "kind": "decision",
            "subject": original["revision_id"],
            "decision": "reject",
            "reviewer": "synthetic reviewer",
            "reason": "Synthetic rejected original.",
        }
    ]
    apply_run_review_packet(
        review_run, "browser-01", packet=packet, human_confirmed=True
    )
    with browser_server(review_run) as server:
        citations = json.loads(
            request(server, "/api/source?kind=authorization&path=SKILL.md")[2]
        )["citations"]
        manual = next(
            c for c in citations if c["kind"] == "interaction" and c["start_line"] == 2
        )
        assert manual["fields"] == ["/operation/description/support"]
        assert manual["change_kind"] == "edit"
        assert manual["status"] == "pending"
        rejected = next(
            c for c in citations if c["revision_ref"] == original["revision_id"]
        )
        assert rejected["status"] == "rejected"
        assert not any(c["end_line"] >= 3 for c in citations)


def test_browser_can_read_source_and_accept_an_exact_revision(
    review_run, external_tools
):
    with browser_server(review_run) as server:
        status, headers, raw = request(server, "/api/review/interaction")
        assert status == 200
        assert headers["Cache-Control"] == "no-store"
        page = json.loads(raw)
        subject = page["packet"]["view"]["unreviewed"][0]
        assert page["mode"] == "assisted-review"
        assert page["reviewer"] == "synthetic reviewer"
        assert (
            json.loads(
                request(server, "/api/source?kind=interaction&path=SKILL.md")[2]
            )["text"]
            == "Submit a report. Ask before sending.\n"
        )
        status, _, raw = request(
            server,
            "/api/action",
            {
                "basis": page["basis"],
                "kind": "interaction",
                "action": {
                    "kind": "decision",
                    "subject": subject,
                    "decision": "accept",
                    "reason": "Source checked by the test reviewer.",
                },
                "human_confirmed": True,
            },
        )
        assert status == 200, raw
        assert build_run_review_packet(review_run, "browser-01", kind="interaction")[
            "view"
        ]["current_accepted"] == [subject]
        assert len(external_tools[0]) == 3


def test_browser_edits_are_pending_and_stale_submissions_are_rejected(review_run):
    with browser_server(review_run) as server:
        page = json.loads(request(server, "/api/review/interaction")[2])
        original = page["packet"]["view"]["revisions"][0]

        def send(page, action):
            return request(
                server,
                "/api/action",
                {
                    "kind": "interaction",
                    "basis": page["basis"],
                    "action": action,
                    "human_confirmed": True,
                },
            )

        decision = {
            "kind": "decision",
            "subject": original["revision_id"],
            "decision": "accept",
            "reason": "Checked source.",
        }
        assert send(page, decision)[0] == 200
        assert send(page, decision)[0] == 409
        page = json.loads(request(server, "/api/review/interaction")[2])
        content = deepcopy(original["content"])
        content["operation"]["description"]["value"] = "Revised report submission"
        status, _, raw = send(
            page,
            {
                "kind": "revision",
                "change": "edit",
                "parents": [original["revision_id"]],
                "contents": [content],
                "source_observations": [],
                "reason": "Clarified description.",
            },
        )
        assert status == 200, raw
        view = json.loads(request(server, "/api/review/interaction")[2])["packet"][
            "view"
        ]
        assert view["current_accepted"] == [original["revision_id"]]
        assert len(view["unreviewed"]) == 1
        assert (
            next(
                r for r in view["revisions"] if r["revision_id"] in view["unreviewed"]
            )["origin"]["author"]
            == "synthetic reviewer"
        )


def test_browser_assets_are_inert_and_private_interfaces_require_same_origin(
    review_run,
):
    with browser_server(review_run) as server:
        status, headers, body = request(server, "/", authenticated=False)
        assert status == 200
        assert "原文".encode() in body
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert request(server, "/api/review/interaction", authenticated=False)[0] == 403
        assert (
            request(
                server, "/api/review/interaction", headers={"Host": "evil.invalid"}
            )[0]
            == 403
        )
        assert (
            request(
                server,
                "/api/review/interaction",
                headers={"Origin": "https://evil.invalid"},
            )[0]
            == 403
        )
        assert (
            request(
                server, "/api/action", {}, headers={"Origin": "https://evil.invalid"}
            )[0]
            == 403
        )
        assert (
            request(server, "/api/source?kind=interaction&path=../../pyproject.toml")[0]
            == 400
        )
        assert (
            request(server, "/api/source?kind=interaction&path=missing.txt")[0] == 400
        )
        assert request(server, "/api/reference")[0] == 404
        assert (
            request(server, "/api/action", {}, headers={"Content-Length": "4000001"})[0]
            == 413
        )
        assert request(server, "/assets/../../pyproject.toml")[0] == 404


def test_browser_records_activity_separately_from_semantic_decisions(review_run):
    with browser_server(review_run) as server:
        page = json.loads(request(server, "/api/review/interaction")[2])
        request(server, "/api/source?kind=interaction&path=SKILL.md")
        subject = page["packet"]["view"]["unreviewed"][0]
        body = {
            "basis": page["basis"],
            "kind": "interaction",
            "human_confirmed": True,
            "action": {
                "kind": "decision",
                "subject": subject,
                "decision": "defer",
                "reason": "Needs another reading.",
            },
        }
        assert request(server, "/api/action", body)[0] == 200
        status, _, raw = request(server, "/api/activity")
        assert status == 200
        events = json.loads(raw)["events"]
        assert [e["event"] for e in events] == [
            "review-opened",
            "source-opened",
            "action-requested",
            "action-applied",
        ]
        assert all(
            e["reviewer"] == "synthetic reviewer"
            and e["recorded_at"].endswith("+00:00")
            for e in events
        )
        assert events[-1]["details"]["subject_revision"] == subject
        assert events[-1]["details"]["decision"] == "defer"
        assert events[-1]["details"]["result_journal_ref"]
        assert (
            build_run_review_packet(review_run, "browser-01", kind="interaction")[
                "view"
            ]["current_accepted"]
            == []
        )
        assert len(list((review_run / "browser-01/review-web").rglob("*.json"))) == 4


def test_relationship_edit_and_endpoint_change_preserve_review_history(review_run):
    with browser_server(review_run) as server:

        def page(kind):
            status, _, raw = request(server, "/api/review/" + kind)
            assert status == 200, raw
            return json.loads(raw)

        def act(p, action):
            status, _, raw = request(
                server,
                "/api/action",
                {
                    "kind": p["packet"]["kind"],
                    "basis": p["basis"],
                    "action": action,
                    "human_confirmed": True,
                },
            )
            assert status == 200, raw

        def accept(p, subject):
            act(
                p,
                {
                    "kind": "decision",
                    "subject": subject,
                    "decision": "accept",
                    "reason": "Synthetic review.",
                },
            )

        for kind in ("interaction", "authorization"):
            p = page(kind)
            accept(p, p["packet"]["view"]["unreviewed"][0])
        resume_run(review_run, "browser-01", confirm_api_call=True)
        p = page("relationship")
        original = p["packet"]["view"]["revisions"][0]
        content = deepcopy(original["content"])
        content["rationale"] = "Faithfully unresolved, not deferred."
        act(
            p,
            {
                "kind": "proposal",
                "content": content,
                "parent_revision_ref": original["revision_id"],
                "reason": "Refine explanation.",
            },
        )
        p = page("relationship")
        revised = p["packet"]["view"]["revisions"][-1]
        accept(p, revised["revision_id"])
        p = page("interaction")
        endpoint = p["packet"]["view"]["current_accepted"][0]
        content = deepcopy(
            next(
                r
                for r in p["packet"]["view"]["revisions"]
                if r["revision_id"] == endpoint
            )["content"]
        )
        content["operation"]["description"]["value"] = "Refined synthetic action"
        act(
            p,
            {
                "kind": "revision",
                "change": "edit",
                "parents": [endpoint],
                "contents": [content],
                "source_observations": [],
                "reason": "Refine endpoint.",
            },
        )
        # Creating a draft must not hide or stale the existing accepted relation.
        view = page("relationship")["packet"]["view"]
        assert view["accepted_relationships"][0]["current_status"] == "current"
        p = page("interaction")
        accept(p, p["packet"]["view"]["unreviewed"][0])
        p = page("relationship")
        assert (
            p["packet"]["view"]["accepted_relationships"][0]["current_status"]
            == "stale"
        )
        assert (
            p["packet"]["view"]["accepted_relationships"][0]["revision"]["revision_id"]
            == revised["revision_id"]
        )


@pytest.mark.parametrize("kind", ["interaction", "authorization"])
def test_web_add_split_merge_keep_lineage_and_require_each_accept(review_run, kind):
    with browser_server(review_run) as server:

        def page():
            return json.loads(request(server, "/api/review/" + kind)[2])

        def act(action):
            p = page()
            status, _, raw = request(
                server,
                "/api/action",
                {
                    "kind": kind,
                    "basis": p["basis"],
                    "action": action,
                    "human_confirmed": True,
                },
            )
            assert status == 200, raw

        def accept(ref):
            act(
                {
                    "kind": "decision",
                    "subject": ref,
                    "decision": "accept",
                    "reason": "Synthetic source check.",
                }
            )

        original = page()["packet"]["view"]["revisions"][0]
        accept(original["revision_id"])
        content = deepcopy(original["content"])

        def revise(change, parents, contents):
            before = {r["revision_id"] for r in page()["packet"]["view"]["revisions"]}
            act(
                {
                    "kind": "revision",
                    "change": change,
                    "parents": parents,
                    "contents": contents,
                    "source_observations": [],
                    "reason": "Synthetic structural correction.",
                }
            )
            return [
                r["revision_id"]
                for r in page()["packet"]["view"]["revisions"]
                if r["revision_id"] not in before
            ]

        added = revise("add", [], [content])[0]
        assert page()["packet"]["view"]["current_accepted"] == [original["revision_id"]]
        accept(added)
        merged = revise("merge", [original["revision_id"], added], [content])[0]
        accept(merged)
        assert page()["packet"]["view"]["current_accepted"] == [merged]
        second = deepcopy(content)
        if kind == "interaction":
            second["operation"]["description"]["value"] = "Second bounded effect"
        else:
            second["summary"] = "Second independent normative clause"
        children = revise("split", [merged], [content, second])
        accept(children[0])
        assert page()["packet"]["view"]["current_accepted"] == [merged]
        accept(children[1])
        assert set(page()["packet"]["view"]["current_accepted"]) == set(children)


@pytest.mark.skipif(
    not os.environ.get("PLAYWRIGHT_MODULE"), reason="Opt-in local Chromium UI check"
)
@pytest.mark.parametrize("scenario", ["endpoint", "relationship"])
@pytest.mark.parametrize(
    "review_run",
    [
        "Submit a report. Ask before sending.\n<script>window.sourceExecuted=true</script><img src='https://example.invalid/pixel'>\n"
    ],
    indirect=True,
)
def test_real_browser_source_jump_edit_accept_and_refresh(review_run, scenario):
    if scenario == "relationship":
        for kind in ("interaction", "authorization"):
            packet = build_run_review_packet(review_run, "browser-01", kind=kind)
            packet["actions"] = [
                {
                    "kind": "decision",
                    "subject": packet["view"]["unreviewed"][0],
                    "decision": "accept",
                    "reviewer": "synthetic reviewer",
                    "reason": "Synthetic endpoint preparation.",
                }
            ]
            apply_run_review_packet(
                review_run, "browser-01", packet=packet, human_confirmed=True
            )
        resume_run(review_run, "browser-01", confirm_api_call=True)
        # Add an accepted endpoint after proposal generation: its pair was never examined.
        relation = build_run_review_packet(
            review_run, "browser-01", kind="relationship"
        )
        negative = deepcopy(relation["view"]["revisions"][0]["content"])
        negative["applicability"] = "does_not_apply"
        negative["rationale"] = (
            "Synthetic non-applicability in a separately examined scope."
        )
        relation["actions"] = [
            {
                "kind": "revision",
                "content": negative,
                "parent_revision_ref": None,
                "author": "synthetic reviewer",
                "author_kind": "human",
                "reason": "Synthetic graph legend regression.",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=relation, human_confirmed=True
        )
        relation = build_run_review_packet(
            review_run, "browser-01", kind="relationship"
        )
        negative_id = next(
            r["revision_id"]
            for r in relation["view"]["revisions"]
            if r["content"]["applicability"] == "does_not_apply"
        )
        relation["actions"] = [
            {
                "kind": "decision",
                "subject": negative_id,
                "decision": "accept",
                "reviewer": "synthetic reviewer",
                "reason": "Synthetic explicit negative, not rejection.",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=relation, human_confirmed=True
        )
        packet = build_run_review_packet(review_run, "browser-01", kind="authorization")
        content = deepcopy(packet["view"]["revisions"][0]["content"])
        content["summary"] = "Ask before publishing a second report"
        packet["actions"] = [
            {
                "kind": "revision",
                "change": "add",
                "parents": [],
                "contents": [content],
                "source_observations": [],
                "author": "synthetic reviewer",
                "reason": "Synthetic isolated graph endpoint.",
                "author_kind": "human",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=packet, human_confirmed=True
        )
        packet = build_run_review_packet(review_run, "browser-01", kind="authorization")
        packet["actions"] = [
            {
                "kind": "decision",
                "subject": packet["view"]["unreviewed"][0],
                "decision": "accept",
                "reviewer": "synthetic reviewer",
                "reason": "Synthetic graph endpoint, not research admission.",
            }
        ]
        apply_run_review_packet(
            review_run, "browser-01", packet=packet, human_confirmed=True
        )
    with browser_server(review_run) as server:
        result = real_process(
            ["node", str(Path(__file__).parents[1] / "browser/review_web.mjs")],
            env={
                k: v
                for k, v in {
                    **os.environ,
                    "REVIEW_WEB_URL": server.origin + "/#token=" + server.access_token,
                    "REVIEW_WEB_SCENARIO": scenario,
                }.items()
                if k
                in {
                    "PATH",
                    "PLAYWRIGHT_MODULE",
                    "PLAYWRIGHT_BROWSERS_PATH",
                    "REVIEW_WEB_URL",
                    "REVIEW_WEB_SCENARIO",
                }
            },
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr


def test_manual_relationship_snapshot_survives_pending_endpoint_edit(review_run):
    def submit(kind, action):
        packet = build_run_review_packet(review_run, "browser-01", kind=kind)
        packet["actions"] = [action]
        apply_run_review_packet(
            review_run, "browser-01", packet=packet, human_confirmed=True
        )

    for kind in ("interaction", "authorization"):
        packet = build_run_review_packet(review_run, "browser-01", kind=kind)
        submit(
            kind,
            {
                "kind": "decision",
                "subject": packet["view"]["unreviewed"][0],
                "decision": "accept",
                "reviewer": "synthetic reviewer",
                "reason": "Synthetic preparation.",
            },
        )
    graph = build_run_review_packet(review_run, "browser-01", kind="relationship")
    endpoints = graph["evidence"]
    submit(
        "relationship",
        {
            "kind": "revision",
            "parent_revision_ref": None,
            "author": "synthetic reviewer",
            "author_kind": "human",
            "reason": "Manual relationship without an LLM proposal run.",
            "content": {
                "schema": "reconstructed-spec-relationship-content/1",
                "interaction_ref": endpoints["interactions"][0]["revision_ref"],
                "authorization_ref": endpoints["authorizations"][0]["revision_ref"],
                "applicability": "unresolved",
                "target_scope": {"interaction_refs": ["/operation"], "constraints": []},
                "support_refs": [
                    endpoints["authorizations"][0]["source_spans"][0]["span_id"]
                ],
                "rationale": "Synthetic unresolved applicability.",
            },
        },
    )
    graph = build_run_review_packet(review_run, "browser-01", kind="relationship")
    relation = graph["view"]["revisions"][0]
    submit(
        "relationship",
        {
            "kind": "decision",
            "subject": relation["revision_id"],
            "decision": "accept",
            "reviewer": "synthetic reviewer",
            "reason": "Synthetic review.",
        },
    )
    interaction = build_run_review_packet(review_run, "browser-01", kind="interaction")[
        "view"
    ]["revisions"][0]
    edited = deepcopy(interaction["content"])
    edited["operation"]["description"]["value"] = "Pending wording correction"
    submit(
        "interaction",
        {
            "kind": "revision",
            "change": "edit",
            "parents": [interaction["revision_id"]],
            "contents": [edited],
            "source_observations": [],
            "author": "synthetic reviewer",
            "author_kind": "human",
            "reason": "Draft must not invalidate accepted history.",
        },
    )
    current = build_run_review_packet(review_run, "browser-01", kind="relationship")[
        "view"
    ]
    assert current["accepted_relationships"][0]["current_status"] == "current"
    assert current["accepted_relationships"][0]["revision"] == relation


def test_duplicate_json_authority_fields_are_rejected(review_run):
    with browser_server(review_run) as server:
        page = json.loads(request(server, "/api/review/interaction")[2])
        action = {
            "kind": "decision",
            "subject": page["packet"]["view"]["unreviewed"][0],
            "decision": "accept",
            "reason": "Conflicting flags must fail.",
        }
        raw = (
            json.dumps(
                {"kind": "interaction", "basis": page["basis"], "action": action}
            )[:-1]
            + ', "human_confirmed": false, "human_confirmed": true}'
        )
        connection = http.client.HTTPConnection(
            "127.0.0.1", server.server_port, timeout=15
        )
        connection.request(
            "POST",
            "/api/action",
            raw,
            {
                "Origin": server.origin,
                "Content-Type": "application/json",
                "X-Review-Token": server.access_token,
            },
        )
        result = connection.getresponse()
        assert result.status == 400, result.read()
        connection.close()
        assert (
            build_run_review_packet(review_run, "browser-01", kind="interaction")[
                "view"
            ]["current_accepted"]
            == []
        )


def test_malformed_http_inputs_do_not_escape_or_record_a_human_accept(review_run):
    with browser_server(review_run) as server:
        assert (
            request(server, "/api/review/interaction", headers={"X-Review-Token": "é"})[
                0
            ]
            == 403
        )
        page = json.loads(request(server, "/api/review/interaction")[2])
        subject = page["packet"]["view"]["unreviewed"][0]
        body = {
            "kind": "interaction",
            "basis": page["basis"],
            "human_confirmed": True,
            "action": {
                "kind": "decision",
                "subject": subject,
                "decision": "maybe",
                "reason": "Not a decision value.",
            },
        }
        assert request(server, "/api/action", body)[0] == 400
        assert (
            build_run_review_packet(review_run, "browser-01", kind="interaction")[
                "view"
            ]["current_accepted"]
            == []
        )
