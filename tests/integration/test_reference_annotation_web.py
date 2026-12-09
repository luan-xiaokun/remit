"""Local source-only reference UI, without system proposals or model calls."""

import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from subprocess import run

import pytest

from remit.reconstruction.reference_annotation import (
    annotation_packets,
    create_annotation_workspace,
)
from tests.integration.test_reference_annotation import (
    interaction_form,
    revision_action,
    source_set,
)
from tests.integration.test_review_web import request


@contextmanager
def annotation_server(root):
    from remit.reconstruction.reference_web import ReferenceAnnotationServer

    server = ReferenceAnnotationServer(root, "alice-01", reviewer="Alice", port=0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


def test_http_reference_mode_is_blank_isolated_and_accepts_only_human_actions(tmp_path):
    create_annotation_workspace(
        tmp_path, "alice-01", sources=source_set(), annotator="Alice", synthetic=True
    )
    with annotation_server(tmp_path) as server:
        status, _, raw = request(server, "/api/review/interaction")
        assert status == 200
        page = json.loads(raw)
        assert page["mode"] == "reference-annotation"
        assert page["packet"]["view"]["revisions"] == []
        source = json.loads(
            request(server, "/api/source?kind=interaction&path=SKILL.md")[2]
        )
        assert source["citations"] == []
        action = revision_action(interaction_form())
        del action["author"], action["author_kind"]
        body = {
            "kind": "interaction",
            "basis": page["basis"],
            "action": action,
            "human_confirmed": True,
        }
        assert (
            request(
                server, "/api/action", body, headers={"Origin": "http://evil.invalid"}
            )[0]
            == 403
        )
        assert request(server, "/api/action", body, authenticated=False)[0] == 403
        assert (
            request(server, "/api/action", {**body, "human_confirmed": False})[0] == 400
        )
        assert request(server, "/api/action", body)[0] == 200
        assert request(server, "/api/action", body)[0] == 409
        view = annotation_packets(tmp_path, "alice-01")["interaction"]["view"]
        assert len(view["revisions"]) == 1
        assert view["current_accepted"] == []
        assert (
            json.loads(request(server, "/api/export")[2])["adjudicated_gold"] is False
        )
        assert (
            request(
                server, "/api/source?kind=interaction&path=../other/workspace.json"
            )[0]
            == 400
        )


@pytest.mark.skipif(
    not os.environ.get("PLAYWRIGHT_MODULE"), reason="Local Chromium harness is opt-in"
)
def test_browser_reference_annotation_from_blank_through_structural_curation(tmp_path):
    create_annotation_workspace(
        tmp_path, "alice-01", sources=source_set(), annotator="Alice", synthetic=True
    )
    with annotation_server(tmp_path) as server:
        result = run(
            [
                "node",
                str(Path(__file__).parents[1] / "browser/reference_annotation.mjs"),
            ],
            env={
                k: v
                for k, v in {
                    **os.environ,
                    "REVIEW_WEB_URL": server.origin + "/#token=" + server.access_token,
                }.items()
                if k
                in {
                    "PATH",
                    "PLAYWRIGHT_MODULE",
                    "PLAYWRIGHT_BROWSERS_PATH",
                    "REVIEW_WEB_URL",
                }
            },
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
    view = annotation_packets(tmp_path, "alice-01")["interaction"]["view"]
    assert len(view["current_accepted"]) == 1
    assert {r["change_kind"] for r in view["revisions"]} == {
        "add",
        "edit",
        "split",
        "merge",
    }
