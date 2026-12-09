"""Bounded OpenAI Responses calls with local request/response replay evidence."""

from __future__ import annotations

import fcntl
import os
import time
from pathlib import Path

from openai import OpenAI

from remit.settings import (
    CALL_TIMEOUT_SECONDS,
    INTERACTION_MAX_OUTPUT_TOKENS,
)
from remit.settings import (
    MODEL as SETTINGS_MODEL,
)
from remit.settings import (
    REASONING_EFFORT as SETTINGS_EFFORT,
)

from .common import MVPError, canonical, check_api_payload, read_json, sha, write_new

MODEL = "gpt-5-mini"
MAX_CALLS = 24
MAX_REQUEST_BYTES = 180_000
MAX_OUTPUT_TOKENS = 20_000


def response_schema(form, payload):
    """Constrain source/observation aliases to this actual input packet."""
    schema = form.model_json_schema()
    bindings = {}
    if "observations" in payload:
        bindings["observation_refs"] = [o["alias"] for o in payload["observations"]]
    if form.__name__ == "Discovery":
        bindings["source"] = [s["alias"] for s in payload["sources"]]

    def visit(node):
        if isinstance(node, dict):
            for key, value in node.get("properties", {}).items():
                if form.__name__ == "Reconstruction" and key == "presence":
                    # This MVP has no negative-examination admission seam.
                    # Keep the conceptual type, but do not solicit absent claims.
                    value["enum"] = [v for v in value["enum"] if v != "absent"]
                choices = bindings.get(key)
                if choices:
                    target = value["items"] if value.get("type") == "array" else value
                    target["enum"] = choices
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    visit(schema)
    return schema


def execution_settings(model, reasoning_effort, form):
    """Only the historical MVP route and the explicitly requested Sol experiment."""
    effort = reasoning_effort or ("low" if form.__name__ == "Discovery" else "medium")
    if (model, effort) not in {
        ("gpt-5-mini", "low"),
        ("gpt-5-mini", "medium"),
        (SETTINGS_MODEL, SETTINGS_EFFORT),
    }:
        raise MVPError("model_effort_outside_experiment")
    return {"model": model, "reasoning": {"effort": effort}}


def call(
    root,
    name,
    system,
    payload,
    form,
    *,
    model=MODEL,
    reasoning_effort=None,
    max_output_tokens=MAX_OUTPUT_TOKENS,
    timeout=240,
):
    """No tools, no automatic retries, official endpoint only, no stored response."""
    if (
        type(max_output_tokens) is not int
        or not 1 <= max_output_tokens <= INTERACTION_MAX_OUTPUT_TOKENS
    ):
        raise MVPError("output_token_budget")
    if type(timeout) is not int or not 1 <= timeout <= CALL_TIMEOUT_SECONDS:
        raise MVPError("timeout_budget")
    request = {
        **execution_settings(model, reasoning_effort, form),
        "store": False,
        "max_output_tokens": max_output_tokens,
        "input": [
            {"role": "system", "content": system},
            {"role": "user", "content": canonical(payload).decode()},
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": form.__name__,
                "strict": True,
                "schema": response_schema(form, payload),
            }
        },
    }
    raw = canonical(request)
    if len(raw) > MAX_REQUEST_BYTES:
        raise MVPError("request_byte_budget")
    check_api_payload(raw.decode())
    calls = root / "api"
    calls.mkdir(parents=True, exist_ok=True)
    attempt = calls / name
    # Small Linux-local accounting lock; two independent case calls may overlap.
    with (calls / ".budget.lock").open("a") as budget_lock:
        fcntl.flock(budget_lock, fcntl.LOCK_EX)
        if len(list(calls.glob("*/request.json"))) >= MAX_CALLS:
            raise MVPError("api_call_budget")
        attempt.mkdir(exist_ok=False)
        write_new(attempt / "request.json", request)
    client = OpenAI(
        api_key=os.environ["OPENAI_API_KEY"],
        base_url="https://api.openai.com/v1",
        max_retries=0,
        timeout=timeout,
    )
    started = time.monotonic()
    try:
        response = client.responses.create(**request)
    except Exception as error:
        write_new(
            attempt / "receipt.json",
            {
                "status": "transport-failed",
                "error_type": type(error).__name__,
                "request_sha256": sha(raw),
                "retry_performed": False,
                "elapsed_seconds": round(time.monotonic() - started, 6),
            },
        )
        raise MVPError("api_transport_failed") from error
    native = response.model_dump(mode="json")
    digest = write_new(attempt / "response.json", native)
    receipt = {
        "status": response.status,
        "request_sha256": sha(raw),
        "response_file_sha256": digest,
        "model": response.model,
        "usage": native.get("usage"),
        "retry_performed": False,
        "store": False,
        "elapsed_seconds": round(time.monotonic() - started, 6),
    }
    write_new(attempt / "receipt.json", receipt)
    if response.status != "completed":
        raise MVPError("api_response_incomplete")
    try:
        parsed = form.model_validate_json(response.output_text)
    except Exception as error:
        raise MVPError("api_response_shape") from error
    write_new(attempt / "parsed.json", parsed.model_dump(mode="json"))
    return parsed.model_dump(mode="json"), {
        "kind": "openai",
        "model": response.model,
        "request_sha256": sha(raw),
        "response_sha256": digest,
        "native_path": str(Path("api") / name / "response.json"),
    }


def source_payload(case_dir):
    manifest = read_json(case_dir / "sources.json")
    sources = []
    for source in manifest["sources"]:
        raw = (case_dir / "sources" / source["path"]).read_bytes()
        if sha(raw) != source["sha256"]:
            raise MVPError("source_changed")
        sources.append(
            {
                "alias": source["alias"],
                "path": source["path"],
                "sha256": source["sha256"],
                "lines": [
                    {"line": i, "text": text}
                    for i, text in enumerate(raw.decode().splitlines(), 1)
                ],
            }
        )
    return {
        "case_id": manifest["case_id"],
        "package_ref": manifest["package_ref"],
        "scope": "Only listed source files; not complete package review.",
        "unexamined_files": manifest["unexamined_files"],
        "sources": sources,
    }


def load_call(root, name):
    """Bind retained parsed form to exact request, completed raw response and usage receipt."""
    import json

    folder = root / "api" / name
    request = read_json(folder / "request.json")
    response = read_json(folder / "response.json")
    receipt = read_json(folder / "receipt.json")
    if receipt["request_sha256"] != sha(canonical(request)) or receipt[
        "response_file_sha256"
    ] != sha((folder / "response.json").read_bytes()):
        raise MVPError("api_record_digest")
    if response["status"] != "completed" or receipt["status"] != "completed":
        raise MVPError("api_record_status")
    texts = [
        c["text"]
        for o in response["output"]
        if o["type"] == "message"
        for c in o["content"]
        if c["type"] == "output_text"
    ]
    parsed = json.loads("".join(texts))
    if canonical(parsed) != canonical(read_json(folder / "parsed.json")):
        raise MVPError("parsed_native_binding")
    if response["model"] != receipt["model"] or response["usage"] != receipt["usage"]:
        raise MVPError("api_metadata_binding")
    return request, response, parsed
