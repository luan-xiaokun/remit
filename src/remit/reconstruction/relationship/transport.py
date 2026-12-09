"""One bounded Responses attempt, private evidence, no retries or automatic admission."""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

from remit.reconstruction.files import load_document, publish_document
from remit.reconstruction.records import CurationError, checked_json, closed
from remit.reconstruction.relationship.propose import (
    MAX_RESPONSE_BYTES,
    SEMANTIC_MAX_INPUT_TOKENS,
    SEMANTIC_MAX_REQUEST_BYTES,
    read_link_request,
    read_link_run,
    replay_link_response,
)
from remit.reconstruction.relationship.worklist import build_worklist
from remit.storage.immutable_json_store import ImmutableJsonStoreError
from remit.storage.serialization import canonical_json_bytes


def _sha(value):
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _openai(request):
    from openai import OpenAI

    with OpenAI(
        api_key=os.environ["OPENAI_API_KEY"],
        base_url="https://api.openai.com/v1",
        max_retries=0,
        timeout=600,
    ) as client:
        return client.responses.create(**request).model_dump(mode="json")


def _openai_input_tokens(request):
    """Provider token count for the exact request, obtained before sending it."""
    from openai import OpenAI

    with OpenAI(
        api_key=os.environ["OPENAI_API_KEY"],
        base_url="https://api.openai.com/v1",
        max_retries=0,
        timeout=120,
    ) as client:
        counted = client.responses.input_tokens.count(
            **{k: request[k] for k in ("model", "input", "reasoning", "text")}
        )
    return counted.input_tokens


def execute_link_request(
    *,
    snapshot,
    request,
    attempt_dir,
    provider=None,
    confirm_api_call=False,
    token_counter=None,
):
    """An injected transport is test-only and cannot act on real accepted endpoints."""
    request = read_link_request(request, snapshot=snapshot).to_dict()
    if len(canonical_json_bytes(request["provider_request"])) > (
        SEMANTIC_MAX_REQUEST_BYTES
    ):
        raise CurationError("relationship.request_byte_limit")
    synthetic = snapshot.to_dict()["synthetic"]
    if provider is not None:
        if not synthetic or not callable(provider):
            raise CurationError("relationship.synthetic_transport")
    else:
        if confirm_api_call is not True:
            raise CurationError("relationship.api_confirmation")
        if not os.environ.get("OPENAI_API_KEY"):
            raise CurationError("relationship.api_key_unavailable")
        provider = _openai
        if token_counter is None:
            token_counter = _openai_input_tokens
    input_tokens = None
    if token_counter is not None:
        try:
            input_tokens = token_counter(request["provider_request"])
        except Exception as error:
            raise CurationError("relationship.token_count_failed") from error
        if type(input_tokens) is not int or input_tokens < 0:
            raise CurationError("relationship.token_count_failed")
        if input_tokens > SEMANTIC_MAX_INPUT_TOKENS:
            raise CurationError("relationship.request_token_limit")
    attempt = Path(attempt_dir)
    try:
        attempt.mkdir(mode=0o700, parents=True, exist_ok=False)
    except FileExistsError as error:
        raise CurationError("relationship.attempt_exists") from error
    publish_document(attempt / "request.json", request)
    publish_document(attempt / "endpoint-snapshot.json", snapshot.to_dict())
    publish_document(attempt / "worklist.json", build_worklist(snapshot).to_dict())
    if input_tokens is not None:
        # Planning evidence only; replay never depends on this provider count.
        publish_document(
            attempt / "input-token-count.json",
            {"request_ref": request["request_id"], "input_tokens": input_tokens},
        )
    started = time.monotonic()
    receipt = {
        "schema": "reconstructed-spec-link-attempt/1",
        "request_ref": request["request_id"],
        "endpoint_snapshot_ref": snapshot.snapshot_id,
        "pair_refs": request["pair_refs"],
        "request_sha256": _sha(request),
        "synthetic": synthetic,
        "retry_performed": False,
        "transport": "synthetic-test"
        if provider is not _openai
        else "openai-responses",
        "response_sha256": None,
        "run_ref": None,
    }

    def finish(status):
        publish_document(
            attempt / "receipt.json",
            {
                **receipt,
                "status": status,
                "elapsed_milliseconds": min(
                    round((time.monotonic() - started) * 1000), 2**40
                ),
            },
        )

    try:
        response = provider(request["provider_request"])
    except Exception as error:
        finish("transport-failed")
        raise CurationError("relationship.transport_failed") from error
    try:
        response = checked_json(response, limit=MAX_RESPONSE_BYTES)
        publish_document(
            attempt / "response.json", response, maximum=MAX_RESPONSE_BYTES + 1_000_000
        )
        receipt["response_sha256"] = _sha(response)
        run = replay_link_response(
            snapshot=snapshot, request=request, response=response
        )
    except (CurationError, ImmutableJsonStoreError) as error:
        finish("response-invalid")
        raise CurationError("relationship.response_invalid") from error
    publish_document(attempt / "run.json", run.to_dict())
    receipt["run_ref"] = run.to_dict()["run_id"]
    finish("mechanically-validated-proposals")
    return run


def read_link_attempt(attempt_dir, *, snapshot):
    """Replay a completed attempt; a recorded failure never becomes semantic output."""
    attempt = Path(attempt_dir)
    request = read_link_request(
        load_document(attempt / "request.json"), snapshot=snapshot
    )
    if (
        canonical_json_bytes(load_document(attempt / "endpoint-snapshot.json"))
        != snapshot.canonical_bytes
        or canonical_json_bytes(load_document(attempt / "worklist.json"))
        != build_worklist(snapshot).canonical_bytes
    ):
        raise CurationError("relationship.attempt_binding")
    receipt = load_document(attempt / "receipt.json")
    closed(
        receipt,
        {
            "schema",
            "request_ref",
            "endpoint_snapshot_ref",
            "pair_refs",
            "request_sha256",
            "synthetic",
            "retry_performed",
            "transport",
            "response_sha256",
            "run_ref",
            "status",
            "elapsed_milliseconds",
        },
    )
    if (
        receipt["schema"] != "reconstructed-spec-link-attempt/1"
        or receipt["request_sha256"] != _sha(request.to_dict())
        or receipt["request_ref"] != request.to_dict()["request_id"]
        or receipt["endpoint_snapshot_ref"] != snapshot.snapshot_id
        or receipt["pair_refs"] != request.to_dict()["pair_refs"]
        or type(receipt["synthetic"]) is not bool
        or receipt["synthetic"] != snapshot.to_dict()["synthetic"]
        or receipt["retry_performed"] is not False
        or receipt["transport"] not in ("synthetic-test", "openai-responses")
        or (receipt["transport"] == "synthetic-test" and not receipt["synthetic"])
        or type(receipt["elapsed_milliseconds"]) is not int
        or not 0 <= receipt["elapsed_milliseconds"] <= 2**40
    ):
        raise CurationError("relationship.attempt_binding")
    if receipt["status"] in ("transport-failed", "response-invalid"):
        raise CurationError("relationship.attempt_failed")
    response = load_document(
        attempt / "response.json", maximum=MAX_RESPONSE_BYTES + 1_000_000
    )
    run = read_link_run(
        load_document(attempt / "run.json"),
        snapshot=snapshot,
        request=request,
        response=response,
    )
    if (
        receipt["status"] != "mechanically-validated-proposals"
        or receipt["response_sha256"] != _sha(response)
        or receipt["run_ref"] != run.to_dict()["run_id"]
    ):
        raise CurationError("relationship.attempt_binding")
    return {"request": request, "response": response, "run": run, "receipt": receipt}
