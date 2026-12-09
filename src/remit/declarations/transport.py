"""Bounded single-pass transport, retaining native evidence independently of admission."""

from __future__ import annotations

import fcntl
import json
import os
import time

from openai import OpenAI

from remit.interactions.common import (
    MVPError,
    canonical,
    check_api_payload,
    read_json,
    sha,
    write_new,
)
from remit.settings import (
    DECLARATION_MAX_OUTPUT_TOKENS,
    MODEL,
    REASONING_EFFORT,
)

from .instructions import INSTRUCTION
from .model import DeclarationBatch, parse

MAX_CALLS = 6
MAX_REQUEST_BYTES = 180_000


def request_for(payload):
    shown = {k: v for k, v in payload.items() if k != "sources"}
    shown["sources"] = [
        {
            **{k: v for k, v in s.items() if k != "text"},
            "numbered_text": "\n".join(
                f"{i}: {line}" for i, line in enumerate(s["text"].splitlines(), 1)
            ),
        }
        for s in payload["sources"]
    ]
    request = {
        "model": MODEL,
        "reasoning": {"effort": REASONING_EFFORT},
        "store": False,
        "max_output_tokens": DECLARATION_MAX_OUTPUT_TOKENS,
        "input": [
            {"role": "system", "content": INSTRUCTION},
            {"role": "user", "content": canonical(shown).decode()},
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "DeclarationBatch",
                "strict": True,
                "schema": DeclarationBatch.model_json_schema(),
            }
        },
    }
    raw = canonical(request)
    if len(raw) > MAX_REQUEST_BYTES:
        raise MVPError("auth_request_budget")
    check_api_payload(raw.decode())
    return request


def reserve(root, name, request):
    calls = root / "api"
    calls.mkdir(parents=True, exist_ok=True)
    with (calls / ".budget.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if len(list(calls.glob("*/request.json"))) >= MAX_CALLS:
            raise MVPError("auth_call_budget")
        attempt = calls / name
        attempt.mkdir(exist_ok=False)
        write_new(attempt / "request.json", request)
    return attempt


def call(root, payload):
    request = request_for(payload)
    folder = reserve(root, payload["case_id"], request)
    client = OpenAI(
        api_key=os.environ["OPENAI_API_KEY"],
        base_url="https://api.openai.com/v1",
        max_retries=0,
        timeout=600,
    )
    started = time.monotonic()
    try:
        response = client.responses.create(**request)
    except Exception as error:
        write_new(
            folder / "receipt.json",
            {
                "status": "transport-failed",
                "error_type": type(error).__name__,
                "request_sha256": sha(canonical(request)),
                "retry_performed": False,
                "elapsed_seconds": round(time.monotonic() - started, 3),
            },
        )
        raise MVPError("auth_transport_failed") from error
    native = response.model_dump(mode="json")
    digest = write_new(folder / "response.json", native)
    write_new(
        folder / "receipt.json",
        {
            "status": response.status,
            "model": response.model,
            "usage": native.get("usage"),
            "request_sha256": sha(canonical(request)),
            "response_file_sha256": digest,
            "retry_performed": False,
            "store": False,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        },
    )
    if response.status != "completed":
        raise MVPError("auth_response_incomplete")
    try:
        value = json.loads(response.output_text)
    except (ValueError, TypeError) as error:
        raise MVPError("auth_response_json") from error
    parsed = parse(DeclarationBatch, value)
    write_new(folder / "parsed.json", parsed)
    return parsed, producer_for(folder)


def producer_for(folder):
    receipt = read_json(folder / "receipt.json")
    return {
        "kind": "openai-proposal",
        "model": receipt["model"],
        "request_sha256": receipt["request_sha256"],
        "response_file_sha256": receipt["response_file_sha256"],
    }


def replay(root, payload):
    folder = root / "api" / payload["case_id"]
    receipt = read_json(folder / "receipt.json")
    request = read_json(folder / "request.json")
    native = read_json(folder / "response.json")
    if (
        canonical(request) != canonical(request_for(payload))
        or receipt["request_sha256"] != sha(canonical(request))
        or receipt["response_file_sha256"]
        != sha((folder / "response.json").read_bytes())
        or native["status"] != "completed"
        or receipt["status"] != "completed"
        or native["model"] != receipt["model"]
        or native["usage"] != receipt["usage"]
    ):
        raise MVPError("auth_replay_binding")
    texts = [
        c["text"]
        for row in native["output"]
        if row["type"] == "message"
        for c in row["content"]
        if c["type"] == "output_text"
    ]
    value = parse(DeclarationBatch, json.loads("".join(texts)))
    if canonical(value) != canonical(read_json(folder / "parsed.json")):
        raise MVPError("auth_native_parsed_binding")
    return value, producer_for(folder)
