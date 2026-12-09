"""Record scanner versions and reported scope, without absence inference."""

import csv
import io
import json
from pathlib import Path


def probe_tools(tooling, target, env, execute):
    """Retain version command evidence of each scanner (no installation hashing,
    removed 2026-10-10)."""
    tools = {}
    for name, executable, args in (
        ("semgrep", "semgrep-venv/bin/semgrep", ["--version"]),
        ("codeql", "codeql/codeql", ["version", "--format=json"]),
    ):
        destination = target / "tool-identity" / name
        code = execute([str(tooling / executable), *args], tooling, destination, env)
        version = None
        try:
            raw = (destination / "stdout").read_bytes()
            if code == 0 and len(raw) <= 64_000:
                value = (
                    json.loads(raw).get("version")
                    if name == "codeql"
                    else raw.decode().strip()
                )
                if (
                    type(value) is str
                    and 0 < len(value) <= 120
                    and all(c.isprintable() for c in value)
                ):
                    version = value
        except (OSError, ValueError, AttributeError):
            pass
        tools[name] = {"version": version, "version_exit_code": code}
    return tools


def reported_scope(case, target, status):
    """Keep per-view selection and tool reports distinct from semantic coverage."""
    semgrep, codeql_files, codeql_errors = {}, {}, {}
    partial = any(t["version"] is None for t in status["tools"].values())
    try:
        semgrep = json.loads((target / "semgrep/stdout").read_bytes())
        if type(semgrep) is not dict or type(semgrep.get("errors")) is not list:
            raise ValueError
        scanned = semgrep.get("paths", {}).get("scanned", [])
        if type(scanned) is not list or any(type(p) is not str for p in scanned):
            raise ValueError
        scanned = {p.removeprefix("./") for p in scanned}
        errors = len(semgrep["errors"])
        partial |= errors > 0 or status["semgrep"]["exit_code"] != 0
        partial |= semgrep.get("version") != status["tools"]["semgrep"]["version"]
    except (OSError, ValueError, AttributeError):
        scanned, errors, partial = set(), None, True
    for language, item in status["codeql"].items():
        files, errors_rows = set(), None
        for query in ("files", "errors"):
            receipt = item.get("queries", {}).get(query, {})
            if receipt.get("exit_code") != 0 or receipt.get("decode_exit_code") != 0:
                continue
            try:
                rows = list(
                    csv.reader(
                        io.StringIO(
                            (
                                target / f"codeql/{language}/decode-{query}/stdout"
                            ).read_text()
                        )
                    )
                )
                if not rows or any(not row for row in rows):
                    raise ValueError
                if query == "files":
                    files = {row[0].removeprefix("./") for row in rows[1:]}
                else:
                    errors_rows = len(rows) - 1
            except (OSError, ValueError, csv.Error):
                partial = True
        codeql_files[language], codeql_errors[language] = files, errors_rows
        partial |= item["status"] not in {
            "complete",
            "not-applicable-no-selected-language-views",
        } or bool(errors_rows)
    rows = []
    for view in case["views"]:
        path = view["path"]
        languages = {".py": "python", ".js": "javascript", ".ts": "javascript"}
        language = languages.get(Path(path).suffix) if path else None
        selected = path is not None
        sg = (
            "not-selected"
            if not selected
            else "reported-scanned"
            if path in scanned
            else "not-reported-scanned"
        )
        cq = (
            "not-selected"
            if language is None
            else "reported-extracted"
            if path in codeql_files[language]
            else "not-reported-extracted"
        )
        partial |= selected and (
            sg == "not-reported-scanned" or cq == "not-reported-extracted"
        )
        rows.append(
            {
                "source": view["source"],
                "start_line": view["start_line"],
                "view": path,
                "preparation_reason": view["skip_reason"],
                "semgrep": sg,
                "codeql": cq,
            }
        )
    return {
        "schema": "interaction-mvp-scan-account/1",
        "sources": [
            {
                "path": s["path"],
                "views": sum(v["source"] == s["path"] for v in case["views"]),
            }
            for s in case["sources"]
        ],
        "views": rows,
        "semgrep_reported_errors": errors,
        "codeql_reported_errors": codeql_errors,
        "analysis_status": "partial" if partial else "completed-attempted-scope",
        "absence_inference": False,
    }
