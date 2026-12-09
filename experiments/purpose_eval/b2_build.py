"""Baseline B2: a strong LLM builds the specification in one call from source.

Same model and reasoning effort as the system (GPT-5.6-sol, xhigh), the modeling
purpose and the answering-view output format (b2_prompt.md). One call per package,
no retry. Writes <out-dir>/<pkg>/{request,response,raw}.json and the checked view
to <views-dir>/<pkg>.json.
Usage: b2_build.py <package-source-dir> <pkg> <out-dir> <views-dir>
"""

import json
import sys
import time
from pathlib import Path

from openai import OpenAI
from run_fact_table import render, source_files

PROMPT = (Path(__file__).parent / "b2_prompt.md").read_text()


def check(view):
    ids = {k: {e["id"] for e in view[k]} for k in ("interactions", "authorizations")}
    problems = []
    seen = set()
    for r in view["relationships"]:
        pair = (r["authorization"], r["interaction"])
        if (
            r["authorization"] not in ids["authorizations"]
            or r["interaction"] not in ids["interactions"]
        ):
            problems.append(f"unknown id in {pair}")
        if r["applicability"] not in ("applies", "does_not_apply", "unresolved"):
            problems.append(f"bad applicability in {pair}")
        seen.add(pair)
    rated = {p for p in seen}
    missing = [
        [a, i]
        for a in sorted(ids["authorizations"])
        for i in sorted(ids["interactions"])
        if (a, i) not in rated and [a, i] not in view.get("unexamined_pairs", [])
    ]
    # Pairs the model neither rated nor listed stay unexamined; nothing is inferred.
    view["unexamined_pairs"] = view.get("unexamined_pairs", []) + missing
    return problems, len(missing)


def main():
    source, pkg, out_root, views = (
        Path(sys.argv[1]),
        sys.argv[2],
        Path(sys.argv[3]),
        Path(sys.argv[4]),
    )
    out = out_root / pkg
    out.mkdir(parents=True, exist_ok=False)
    request = {
        "model": "gpt-5.6-sol",
        "reasoning": {"effort": "xhigh"},
        "max_output_tokens": 96000,
        "text": {"format": {"type": "json_object"}},
        "input": [
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": "PACKAGE SOURCE\n\n" + render(source_files(source)),
            },
        ],
    }
    (out / "request.json").write_text(json.dumps(request, ensure_ascii=False, indent=1))
    started = time.monotonic()
    response = OpenAI(max_retries=0, timeout=1800).responses.create(**request)
    (out / "response.json").write_text(response.model_dump_json(indent=1))
    view = json.loads(response.output_text)
    (out / "raw.json").write_text(json.dumps(view, ensure_ascii=False, indent=1) + "\n")
    problems, filled = check(view)
    view["note"] = (
        "Relationships list rated (declaration, interaction) pairs; does_not_apply means the "
        "declaration does not target the interaction. Pairs in unexamined_pairs were not rated."
    )
    views.mkdir(parents=True, exist_ok=True)
    (views / f"{pkg}.json").write_text(
        json.dumps(view, ensure_ascii=False, indent=1) + "\n"
    )
    print(
        json.dumps(
            {
                "pkg": pkg,
                "status": response.status,
                "elapsed": round(time.monotonic() - started, 1),
                "in": response.usage.input_tokens,
                "out": response.usage.output_tokens,
                "interactions": len(view["interactions"]),
                "authorizations": len(view["authorizations"]),
                "relationships": len(view["relationships"]),
                "unrated_pairs": filled,
                "problems": problems,
            }
        )
    )


if __name__ == "__main__":
    main()
