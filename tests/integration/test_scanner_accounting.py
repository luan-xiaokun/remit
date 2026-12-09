"""Measured tool versions and reported scope do not imply interaction absence."""

import json

from remit.interactions.scan_accounting import probe_tools, reported_scope


def test_successful_exit_with_reported_error_remains_partial(tmp_path):
    (tmp_path / "semgrep").mkdir()
    (tmp_path / "semgrep/stdout").write_text(
        json.dumps({"errors": [{}], "paths": {"scanned": ["./view.py"]}})
    )
    case = {
        "sources": [{"path": "main.py"}, {"path": "SKILL.md"}],
        "views": [
            {
                "source": "main.py",
                "start_line": 1,
                "path": "view.py",
                "skip_reason": None,
            }
        ],
    }
    status = {
        "tools": {"semgrep": {"version": "1"}},
        "semgrep": {"exit_code": 0},
        "codeql": {"python": {"status": "database-failed"}},
    }
    account = reported_scope(case, tmp_path, status)
    assert account["analysis_status"] == "partial"
    assert account["semgrep_reported_errors"] == 1
    assert account["views"][0]["semgrep"] == "reported-scanned"
    assert account["views"][0]["codeql"] == "not-reported-extracted"
    assert account["sources"][1]["views"] == 0
    assert account["absence_inference"] is False


def test_version_is_measured_not_assumed(tmp_path):
    for directory in ("semgrep-venv", "codeql"):
        (tmp_path / directory).mkdir()
        (tmp_path / directory / "installed-file").write_bytes(b"installed")
    calls = []

    def execute(argv, cwd, destination, env):
        calls.append(argv)
        destination.mkdir(parents=True)
        (destination / "stdout").write_bytes(
            b'{"version":"9.8.7"}' if "version" in argv else b"6.5.4\n"
        )
        return 0

    tools = probe_tools(tmp_path, tmp_path / "result", {}, execute)
    assert tools["semgrep"]["version"] == "6.5.4"
    assert tools["codeql"]["version"] == "9.8.7"
    assert len(calls) == 2
    assert all(set(t) == {"version", "version_exit_code"} for t in tools.values())
