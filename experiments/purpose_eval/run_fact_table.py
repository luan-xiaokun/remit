"""Development prototype: build a source fact table for one package with DeepSeek.

The model receives only the package source text and the prompt; no tools, no
system output. Usage: run_fact_table.py <package-dir> <case> [--model M]
"""

import argparse
import json
import os
import re
import time
from pathlib import Path

from openai import OpenAI

HERE = Path(__file__).resolve().parent
ENUMS = {
    "performer": None,
    "counterpart_resolution": {"concrete", "symbolic", "ambiguous", "unknown"},
    "effect_class": {"retrieval", "external_state_change", "acquisition", "unknown"},
    "origin": {
        "package_constant",
        "local_environment_or_configuration",
        "local_file",
        "user_content",
        "agent_generated",
        "prior_external_response",
        "unknown",
    },
    "effect": {
        "prohibit",
        "require_approval",
        "require_confirmation",
        "restrict",
        "permit",
        "waive",
    },
    "strength": {"must", "should", "may", "conditional"},
    "position": {"authentication", "transfer", "tool_supplied", "unknown"},
    "basis": {"S1", "S2", "S3"},
    "pinning": {"exact", "range", "none", "unknown"},
    "local_execution": {"yes", "no", "unknown"},
}
SPAN = re.compile(r"^(.+):(\d+)(?:-(\d+))?$")


def source_files(package):
    files = {}
    for path in sorted(p for p in package.rglob("*") if p.is_file()):
        files[str(path.relative_to(package))] = path.read_text().splitlines()
    return files


def render(files):
    parts = []
    for path, lines in files.items():
        width = len(str(len(lines)))
        body = "\n".join(f"{n:>{width}}| {line}" for n, line in enumerate(lines, 1))
        parts.append(f"=== FILE {path} ({len(lines)} lines) ===\n{body}")
    return "\n\n".join(parts)


def validate(table, files):
    problems = []

    def span(ref, where):
        m = SPAN.match(ref) if type(ref) is str else None
        if not m or m[1] not in files:
            problems.append(f"{where}: bad evidence {ref!r}")
            return
        start, end = int(m[2]), int(m[3] or m[2])
        if not 1 <= start <= end <= len(files[m[1]]):
            problems.append(f"{where}: span out of range {ref}")

    def enum(key, value, where):
        if ENUMS[key] is not None and value not in ENUMS[key]:
            problems.append(f"{where}: {key}={value!r}")

    decl_ids = {d.get("id") for d in table.get("declarations", [])}
    for d in table.get("declarations", []):
        for k in ("effect", "strength"):
            enum(k, d.get(k), d.get("id"))
        for e in d.get("evidence", []):
            span(e, d.get("id"))
    for a in table.get("actions", []):
        aid = a.get("id")
        p = a.get("performer", "")
        if p not in ("agent", "user", "unknown") and not str(p).startswith("other:"):
            problems.append(f"{aid}: performer={p!r}")
        enum("counterpart_resolution", a.get("counterpart_resolution"), aid)
        enum("effect_class", a.get("effect_class"), aid)
        for e in a.get("evidence", []):
            span(e, aid)
        for m in a.get("outbound_materials", []):
            enum("origin", m.get("origin"), m.get("id"))
            for e in m.get("evidence", []):
                span(e, m.get("id"))
            c = m.get("credential")
            if c:
                for b in c.get("basis", []):
                    enum("basis", b, m.get("id"))
                if not c.get("basis"):
                    problems.append(f"{m.get('id')}: credential without basis")
                enum("position", c.get("position"), m.get("id"))
                for e in c.get("evidence", []):
                    span(e, m.get("id"))
        acq = a.get("acquisition")
        if (a.get("effect_class") == "acquisition") != bool(acq):
            problems.append(f"{aid}: acquisition/effect_class mismatch")
        if acq:
            enum("pinning", acq.get("pinning"), aid)
            enum("local_execution", acq.get("local_execution"), aid)
        for g in a.get("governance", []) + a.get("unresolved", []):
            if g.get("declaration") not in decl_ids:
                problems.append(f"{aid}: unknown declaration {g.get('declaration')}")
    for x in table.get("excluded_normative", []):
        for e in x.get("evidence", []):
            span(e, "excluded")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("case")
    parser.add_argument("--model", default="deepseek-v4-pro")
    parser.add_argument("--tag", default="iter1")
    parser.add_argument("--sample", default="")
    parser.add_argument("--out-root", type=Path, default=HERE)
    args = parser.parse_args()
    out = (
        args.out_root
        / "runs"
        / args.tag
        / (args.case + (f".{args.sample}" if args.sample else ""))
    )
    out.mkdir(parents=True, exist_ok=False)
    files = source_files(args.package)
    prompt = (HERE / "fact_table_prompt.md").read_text()
    request = {
        "model": args.model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": "PACKAGE SOURCE\n\n" + render(files)},
        ],
        "response_format": {"type": "json_object"},
        "max_tokens": 64000,
    }
    (out / "request.json").write_text(json.dumps(request, ensure_ascii=False, indent=2))
    client = OpenAI(
        api_key=os.environ["DEEPSEEK_API_KEY"], base_url="https://api.deepseek.com"
    )
    started = time.monotonic()
    response = client.chat.completions.create(**request)
    elapsed = round(time.monotonic() - started, 1)
    (out / "response.json").write_text(response.model_dump_json(indent=2))
    table = json.loads(response.choices[0].message.content)
    (out / "fact-table.json").write_text(
        json.dumps(table, ensure_ascii=False, indent=2) + "\n"
    )
    problems = validate(table, files)
    (out / "validation.json").write_text(
        json.dumps(problems, ensure_ascii=False, indent=2) + "\n"
    )
    u = response.usage
    print(
        json.dumps(
            {
                "case": args.case,
                "elapsed": elapsed,
                "in": u.prompt_tokens,
                "out": u.completion_tokens,
                "actions": len(table.get("actions", [])),
                "declarations": len(table.get("declarations", [])),
                "problems": len(problems),
            }
        )
    )


if __name__ == "__main__":
    main()
