"""Isolated scanner execution and deterministic normalization of native evidence."""

from __future__ import annotations

import csv
import io
import json
import subprocess
from pathlib import Path

from remit.interactions.scan_accounting import probe_tools, reported_scope

from .common import MVPError, canonical, identity, read_json, sha, write_new
from .provider import load_call, source_payload


def scanner_environment(tooling):
    temporary = tooling / "tmp"
    temporary.mkdir(exist_ok=True)
    return {
        "PATH": f"{tooling}/semgrep-venv/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TMPDIR": str(temporary),
        "PYTHONNOUSERSITE": "1",
        "PYTHONSAFEPATH": "1",
        "SEMGREP_SEND_METRICS": "off",
        "SEMGREP_ENABLE_VERSION_CHECK": "0",
        "SEMGREP_SETTINGS_FILE": str(tooling / "semgrep-settings.yml"),
        "SEMGREP_LOG_FILE": str(tooling / "semgrep.log"),
        "CODEQL_EXTRACTOR_PYTHON_DISABLE_AUTOMATIC_VENV": "1",
        "PYTHONPATH": str(tooling / "codeql/python/tools"),
    }


def run(command, cwd, target, env):
    target.mkdir(parents=True, exist_ok=False)
    failure = None
    try:
        result = subprocess.run(
            command, cwd=cwd, env=env, capture_output=True, timeout=900, check=False
        )
        out, err, code = result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired as error:
        out, err, code = error.stdout or b"", error.stderr or b"", None
        failure = "timeout"
    except OSError:
        # The operating-system exception may embed private host/source paths.
        out, err, code = b"", b"scanner launch failed\n", None
        failure = "launch-failed"
    for name, raw in (("stdout", out), ("stderr", err)):
        with (target / name).open("xb") as stream:
            stream.write(raw)
    receipt = {
        "argv": list(map(str, command)),
        "exit_code": code,
        "stdout_sha256": sha(out),
        "stderr_sha256": sha(err),
        "stdin_source_execution": False,
    }
    if failure:
        receipt["failure"] = failure
    write_new(target / "receipt.json", receipt)
    return code


def scan(root, case_id, rules, tooling):
    case_dir = root / "inputs" / case_id
    case = read_json(case_dir / "sources.json")
    target = root / "native" / case_id
    env = scanner_environment(tooling)
    code_dir = (case_dir / "code").resolve()
    code_dir.mkdir(exist_ok=True)
    status = {"case_id": case_id, "semgrep": {}, "codeql": {}}
    status["tools"] = probe_tools(tooling, target, env, run)
    status["semgrep"]["exit_code"] = run(
        [
            str(tooling / "semgrep-venv/bin/semgrep"),
            "scan",
            "--oss-only",
            "--metrics=off",
            "--disable-version-check",
            "--no-git-ignore",
            "--no-rewrite-rule-ids",
            "--jobs=2",
            "--timeout=30",
            "--json",
            "--config",
            str(rules / "semgrep.yml"),
            ".",
        ],
        code_dir,
        target / "semgrep",
        env,
    )
    status["semgrep"]["rules_sha256"] = sha((rules / "semgrep.yml").read_bytes())
    suffixes = {Path(v["path"]).suffix for v in case["views"] if v["path"]}
    cli = str(tooling / "codeql/codeql")
    cache = f"--common-caches={tooling}/codeql-cache"
    for language, supported in (("python", {".py"}), ("javascript", {".js", ".ts"})):
        if not suffixes & supported:
            status["codeql"][language] = {
                "status": "not-applicable-no-selected-language-views"
            }
            continue
        output = target / "codeql" / language
        database = output / "database"
        creation = run(
            [
                cli,
                "database",
                "create",
                str(database),
                cache,
                f"--language={language}",
                "--build-mode=none",
                f"--source-root={code_dir}",
                "--threads=2",
                "--ram=2048",
            ],
            tooling,
            output / "create",
            env,
        )
        item = {"database_exit_code": creation, "queries": {}}
        status["codeql"][language] = item
        if creation != 0:
            item["status"] = "database-failed"
            continue
        for query in ("http", "fields", "files", "errors"):
            pack = rules / "codeql" / language
            bqrs = output / f"{query}.bqrs"
            code = run(
                [
                    cli,
                    "query",
                    "run",
                    str(pack / f"{query}.ql"),
                    f"--database={database}",
                    f"--output={bqrs}",
                    cache,
                    "--threads=2",
                    "--ram=2048",
                ],
                tooling,
                output / f"query-{query}",
                env,
            )
            record = {
                "query_sha256": sha((pack / f"{query}.ql").read_bytes()),
                "pack_lock_sha256": sha((pack / "codeql-pack.lock.yml").read_bytes()),
                "exit_code": code,
            }
            item["queries"][query] = record
            if code == 0:
                record["decode_exit_code"] = run(
                    [cli, "bqrs", "decode", str(bqrs), "--format=csv", cache],
                    tooling,
                    output / f"decode-{query}",
                    env,
                )
        item["status"] = (
            "complete"
            if all(
                x["exit_code"] == 0 and x.get("decode_exit_code") == 0
                for x in item["queries"].values()
            )
            else "query-failed"
        )
    status["scope"] = reported_scope(case, target, status)
    write_new(target / "status.json", status)
    print(json.dumps({"case_id": case_id, "scanner_stage": "recorded"}), flush=True)
    return status


def normalize(root, case_id, discovery_attempt):
    case_dir = root / "inputs" / case_id
    case = read_json(case_dir / "sources.json")
    sources = {s["alias"]: s for s in case["sources"]}
    views = {v["path"]: v for v in case["views"] if v["path"]}
    spans, evidence, observations, producers = {}, {}, [], {}
    hints, processing = [], []

    def source_ref(alias, first, last):
        source = sources[alias]
        if (
            type(first) is not int
            or type(last) is not int
            or not 1 <= first <= last <= source["lines"]
        ):
            raise MVPError("source_line_range")
        raw = (case_dir / "sources" / source["path"]).read_bytes()
        if sha(raw) != source["sha256"]:
            raise MVPError("source_changed")
        lines = raw.splitlines(keepends=True)
        span = {
            "package_ref": case["package_ref"],
            "source_alias": alias,
            "path": source["path"],
            "artifact_sha256": source["sha256"],
            "start_line": first,
            "end_line": last,
            "start_byte": sum(map(len, lines[: first - 1])),
            "end_byte": sum(map(len, lines[:last])),
            "precision": "whole-source-lines",
        }
        key = identity("span", span)
        spans[key] = {"id": key, **span}
        return key

    def view_ref(name, first, last):
        name = name.removeprefix("./")
        view = views.get(name)
        if view is None:
            raise MVPError("native_view_binding")
        if not 1 <= first <= last <= view["line_count"]:
            raise MVPError("native_view_range")
        return source_ref(
            view["source_alias"],
            first + view["start_line"] - 1,
            last + view["start_line"] - 1,
        )

    def add(kind, refs, producer, native_path, pointer, structure):
        producer_id = identity("producer", producer)
        producers[producer_id] = {"id": producer_id, **producer}
        native_raw = (root / native_path).read_bytes()
        ev = {
            "producer_ref": producer_id,
            "native_record_ref": pointer,
            "native_path": native_path,
            "native_sha256": sha(native_raw),
        }
        eid = identity("evidence", ev)
        evidence[eid] = {"id": eid, **ev}
        ob = {
            "package_ref": case["package_ref"],
            "kind": kind,
            "source_refs": sorted(set(refs)),
            "evidence_refs": [eid],
            "normalization_ref": "interaction-mvp-normalization/1",
            "structure": structure,
        }
        key = identity("obs", ob)
        observations.append({"id": key, **ob})
        return key

    native_dir = root / "native" / case_id
    status = read_json(native_dir / "status.json")
    processing.append(status)
    if status["semgrep"]["exit_code"] == 0:
        path = f"native/{case_id}/semgrep/stdout"
        doc = read_json(root / path)
        processing.append(
            {
                "tool": "semgrep",
                "reported_errors": len(doc["errors"]),
                "scanned_views": doc.get("paths", {}).get("scanned", []),
            }
        )
        for index, hit in enumerate(doc["results"]):
            first, last = hit["start"]["line"], hit["end"]["line"]
            if hit["end"]["col"] == 1 and last > first:
                last -= 1
            add(
                "tool-reported-structure",
                [view_ref(hit["path"], first, last)],
                {
                    "kind": "semgrep",
                    "version": doc["version"],
                    "rules_sha256": status["semgrep"]["rules_sha256"],
                },
                path,
                f"/results/{index}",
                {
                    "rule_id": hit["check_id"],
                    "message": hit["extra"]["message"],
                    "native_start": hit["start"],
                    "native_end": hit["end"],
                },
            )
    for language, info in status["codeql"].items():
        for query, receipt in info.get("queries", {}).items():
            if receipt["exit_code"] != 0 or receipt.get("decode_exit_code") != 0:
                continue
            path = f"native/{case_id}/codeql/{language}/decode-{query}/stdout"
            rows = list(csv.reader(io.StringIO((root / path).read_text())))
            if query in {"files", "errors"}:
                processing.append(
                    {
                        "tool": "codeql",
                        "language": language,
                        "query": query,
                        "native_path": path,
                        "rows": len(rows) - 1,
                    }
                )
                continue
            for index, row in enumerate(rows[1:]):
                refs = [view_ref(row[0], int(row[1]), int(row[3]))]
                if query == "fields":
                    refs.append(view_ref(row[6], int(row[7]), int(row[9])))
                add(
                    "reported-field-relation"
                    if query == "fields"
                    else "tool-reported-call",
                    refs,
                    {
                        "kind": "codeql",
                        # Old normalization/1 records retain their original declared
                        # version for replay; only new scans have measured tool identity.
                        "version": (
                            status["tools"]["codeql"]["version"] or "unavailable"
                        )
                        if "tools" in status
                        else "2.26.4",
                        "language": language,
                        **receipt,
                    },
                    path,
                    f"csv-data-row:{index}",
                    {"query": query, "columns": row},
                )
    path = f"api/{discovery_attempt}/response.json"
    request, native, parsed = load_call(root, discovery_attempt)
    if request["input"][1]["content"] != canonical(source_payload(case_dir)).decode():
        raise MVPError("discovery_source_binding")
    for index, clue in enumerate(parsed["clues"]):
        refs = [
            source_ref(s["source"], s["start_line"], s["end_line"])
            for s in clue["sources"]
        ]
        key = add(
            clue["kind"],
            refs,
            {
                "kind": "openai-discovery",
                "model": native["model"],
                "request_sha256": sha(canonical(request)),
            },
            path,
            f"output_text/clues/{index}",
            {"reported_structure": clue["reported_structure"]},
        )
        hints.append(
            {
                "observation_ref": key,
                "proposal": clue["interpretation_proposal"],
                "authority": "unreviewed-semantic-hint",
            }
        )
    processing.append(
        {
            "tool": "openai-discovery",
            "limitations": parsed["limitations"],
            "presented_sources": list(sources),
            "coverage_claimed": False,
        }
    )
    # Compact aliases for model input; full content ids stay in retained bundle.
    observations = [{"alias": f"O{i}", **ob} for i, ob in enumerate(observations, 1)]
    return {
        "schema": "interaction-mvp-observations/1",
        "case": case,
        "producers": list(producers.values()),
        "source_spans": list(spans.values()),
        "evidence": list(evidence.values()),
        "observations": observations,
        "native_semantic_hints": hints,
        "processing": processing,
    }
