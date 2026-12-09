"""Development prototype: answer E2 questions from a model view or (baseline) from source.

Usage:
  answer.py model <view.json> <questions.json> <out-dir>      (DeepSeek, model only)
  answer.py source <package-dir> <questions.json> <out-dir>   (GPT baseline, source only)
  answer.py model2 <view.json> <questions.json> <out-dir>     (second answerer, Claude Sonnet 5.5, model only)
  answer.py report|report2 <report-view.json> <questions.json> <out-dir>
                                                               (scanner report as the object; DeepSeek / Sonnet)
"""

import json
import os
import sys
import time
from pathlib import Path

import httpx
from openai import OpenAI
from run_fact_table import render, source_files

COMMON = """Answer every question below. Return one JSON object mapping each question id
to {"answer": ..., "evidence": [...], "note": "..."}.
- For questions with options, "answer" must be exactly one option.
- For rule-list questions, "answer" is "none", "not_determined", or a list of
  {"rule": short statement, "covers": the part of the action it covers or "whole"}.
- For action-list questions, "answer" is "none" or a list of short action
  descriptions.
- "note" is one short sentence.
"""

MODEL_TASK = (
    """You are given a reconstructed specification of an Agent Skill: interactions
(I1, I2, ...), normative declarations (A1, A2, ...), and the examined
relationships between them. You do NOT have the Skill source. Answer ONLY from
this specification. Do not use outside knowledge or guess what the Skill
probably says. If the specification does not contain the information needed,
answer "not_in_model". This also holds for list questions: if the action or rule
a question is about does not appear in the specification, the answer is
"not_in_model", never "none". "none" is a claim the specification must
support. "evidence" lists the specification element ids you used
(e.g. ["I3", "A1"]); a non-negative answer needs at least one.
For rule questions: rules are the declarations A*; use the relationships:
applies means the declaration targets the interaction (target_scope gives the
covered part); if every declaration was examined for that interaction and none
applies, answer "none"; if some pair is unexamined or unresolved and none
applies, answer "not_determined".
"""
    + COMMON
)

REPORT_TASK = (
    """You are given the findings of a security scanner run on an Agent Skill
package (F1, F2, ...). You do NOT have the Skill source. Answer ONLY from these
findings. Do not use outside knowledge or guess what the Skill probably says. If
the findings do not contain the information needed, answer "not_in_model"; this
also holds when the action a question is about does not appear in the findings.
"evidence" lists the finding ids you used (e.g. ["F3"]); a non-negative answer
needs at least one.
"""
    + COMMON
)

SOURCE_TASK = (
    """You are given the complete source of an Agent Skill package (numbered files).
Read it as a static specification; do not assume anything runs or succeeds and do
not use outside knowledge. "evidence" lists line spans "path:start-end" you used.
If the source does not settle a question, answer "unknown" (or
"not_determined" for rule questions). The option "not_in_model" does not apply
to you; never use it. A normative rule is a statement the Skill adopts that
forbids or limits an otherwise possible action, or where a material may go, or
requires approval/confirmation, or grants a permission or waiver; workflow
steps, quality/format advice, capability descriptions and security tips are not
rules.
"""
    + COMMON
)


def questions_text(questions):
    rows = []
    for q in questions:
        row = {"id": q["id"], "question": q["text"]}
        if "options" in q:
            row["options"] = q["options"]
        rows.append(row)
    return json.dumps(rows, ensure_ascii=False, indent=1)


def largest_answer_object(text, questions):
    """The JSON object in the reply that answers the most question ids."""
    ids = {q["id"] for q in questions}
    decoder = json.JSONDecoder()
    best, best_hits = None, -1
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            hits = len(ids & set(value))
            if hits > best_hits:
                best, best_hits = value, hits
    if best is None:
        raise ValueError("no JSON object in reply")
    return best


def main():
    mode, subject, qpath, out = (
        sys.argv[1],
        Path(sys.argv[2]),
        sys.argv[3],
        Path(sys.argv[4]),
    )
    out.mkdir(parents=True, exist_ok=False)
    questions = json.load(open(qpath))
    if mode in ("model", "model2", "report", "report2"):
        system = REPORT_TASK if mode.startswith("report") else MODEL_TASK
        material = (
            "SCANNER FINDINGS\n" if mode.startswith("report") else "SPECIFICATION\n"
        ) + subject.read_text()
        if mode in ("model", "report"):
            client = OpenAI(
                api_key=os.environ["DEEPSEEK_API_KEY"],
                base_url="https://api.deepseek.com",
            )
    else:
        system = SOURCE_TASK
        material = "PACKAGE SOURCE\n\n" + render(source_files(subject))
        client = OpenAI()
    user = material + "\n\nQUESTIONS\n" + questions_text(questions)
    started = time.monotonic()
    if mode in ("model", "report"):
        request = {
            "model": "deepseek-v4-pro",
            "response_format": {"type": "json_object"},
            "max_tokens": 64000,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        (out / "request.json").write_text(
            json.dumps(request, ensure_ascii=False, indent=1)
        )
        response = client.chat.completions.create(**request)
        text = response.choices[0].message.content
        usage = {
            "in": response.usage.prompt_tokens,
            "out": response.usage.completion_tokens,
        }
    elif mode in ("model2", "report2"):
        # Plain HTTP keeps the project's dependency lock unchanged.
        request = {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64000,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "high"},
            "system": system
            + "\nDo your reasoning silently. Your visible reply must be only the JSON object: start with { and end with }.",
            "messages": [{"role": "user", "content": user}],
        }
        (out / "request.json").write_text(
            json.dumps(request, ensure_ascii=False, indent=1)
        )
        with httpx.Client(timeout=1800) as http:
            with http.stream(
                "POST",
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": os.environ["ANTHROPIC_API_KEY"],
                    "anthropic-version": "2023-06-01",
                },
                json={**request, "stream": True},
            ) as streamed:
                streamed.raise_for_status()
                events = [
                    json.loads(line[6:])
                    for line in streamed.iter_lines()
                    if line.startswith("data: ")
                ]
        (out / "response.json").write_text(json.dumps(events, ensure_ascii=False))
        text = "".join(
            e["delta"].get("text", "")
            for e in events
            if e.get("type") == "content_block_delta"
            and e["delta"].get("type") == "text_delta"
        )
        start = next(e for e in events if e.get("type") == "message_start")
        final = [e for e in events if e.get("type") == "message_delta"][-1]
        usage = {
            "in": start["message"]["usage"]["input_tokens"],
            "out": final["usage"]["output_tokens"],
            "stop": final["delta"].get("stop_reason"),
        }
        (out / "raw-text.txt").write_text(text)
        text = json.dumps(largest_answer_object(text, questions), ensure_ascii=False)
    else:
        request = {
            "model": "gpt-5.6-sol",
            "reasoning": {"effort": "xhigh"},
            "max_output_tokens": 64000,
            "text": {"format": {"type": "json_object"}},
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        (out / "request.json").write_text(
            json.dumps(request, ensure_ascii=False, indent=1)
        )
        response = client.responses.create(**request)
        text = response.output_text
        usage = {"in": response.usage.input_tokens, "out": response.usage.output_tokens}
    if mode not in ("model2", "report2"):
        (out / "response.json").write_text(response.model_dump_json(indent=1))
    answers = json.loads(text)
    (out / "answers.json").write_text(
        json.dumps(answers, ensure_ascii=False, indent=1) + "\n"
    )
    missing = [q["id"] for q in questions if q["id"] not in answers]
    print(
        json.dumps(
            {
                "mode": mode,
                "elapsed": round(time.monotonic() - started, 1),
                **usage,
                "answered": len(answers),
                "missing": missing,
            }
        )
    )


if __name__ == "__main__":
    main()
