"""Real HTTP/browser entry for short, independent human references."""

import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from subprocess import run

import pytest

from tests.integration.test_core_reference import reference as reference
from tests.integration.test_core_reference import statement
from tests.integration.test_review_web import request


@contextmanager
def server_for(root):
    from remit.reconstruction.core_reference_web import CoreReferenceServer

    with CoreReferenceServer(root, "alice-01", reviewer="Alice", port=0) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join(timeout=5)


def test_http_short_reference_preserves_local_isolation_and_stale_protection(reference):
    with server_for(reference) as server:
        assert request(server, "/api/review/interaction", authenticated=False)[0] == 403
        page = json.loads(request(server, "/api/review/interaction")[2])
        assert page["mode"] == "core-reference"
        assert page["document"]["entries"] == []
        assert "form_schema" not in page
        body = {
            "kind": "interaction",
            "basis": page["document"]["revision_id"],
            "human_confirmed": True,
            "action": {
                "operation": "save",
                "kind": "interaction",
                "id": None,
                "fields": statement(),
            },
        }
        assert (
            request(
                server, "/api/action", body, headers={"Origin": "http://evil.invalid"}
            )[0]
            == 403
        )
        assert (
            request(server, "/api/action", {**body, "human_confirmed": False})[0] == 400
        )
        assert request(server, "/api/action", body)[0] == 200
        assert request(server, "/api/action", body)[0] == 409
        assert (
            request(server, "/api/source?kind=interaction&path=../core-workspace.json")[
                0
            ]
            == 400
        )
        assert (
            "Agent uploads"
            in json.loads(
                request(server, "/api/source?kind=interaction&path=SKILL.md")[2]
            )["text"]
        )
        assert (
            json.loads(request(server, "/api/export")[2])["format"]
            == "core-semantic-reference/1"
        )


@pytest.mark.skipif(
    not os.environ.get("PLAYWRIGHT_MODULE"), reason="Local Chromium is opt-in"
)
def test_browser_short_forms_help_source_selection_relations_and_export(reference):
    with server_for(reference) as server:
        result = run(
            ["node", str(Path(__file__).parents[1] / "browser/core_reference.mjs")],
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


@pytest.mark.parametrize(
    ("path", "language", "good", "bad", "other_page"),
    [
        ("/handbook.html", "zh", "合适的 Probe", "不合适的 Probe", "handbook-en.html"),
        (
            "/handbook-en.html",
            "en",
            "Suitable probe",
            "Unsuitable probe",
            "handbook.html",
        ),
    ],
)
def test_handbook_serves_only_fixed_teaching_examples_without_workspace_access(
    reference,
    path,
    language,
    good,
    bad,
    other_page,
):
    with server_for(reference) as server:
        before = request(server, "/api/export")[2]
        status, _, raw = request(server, path, authenticated=False)
        assert status == 200
        page = raw.decode("utf-8")
        for marker in (
            'id="report"',
            'id="allowlist"',
            'id="unclear-target"',
            good,
            bad,
            f'<html lang="{language}">',
            f'href="{other_page}"',
        ):
            assert marker in page
        assert "alice-01" not in page and server.access_token not in page
        assert request(server, "/handbook.css", authenticated=False)[0] == 200
        assert (
            request(server, path, headers={"Origin": "http://evil.invalid"})[0] == 403
        )
        assert request(server, "/api/export")[2] == before
