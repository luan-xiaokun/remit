"""Small standalone experimental file and identity helpers."""

from __future__ import annotations

import hashlib
import json
import re


class MVPError(ValueError):
    """Bounded error codes only; never stringify source/provider exceptions."""


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def identity(prefix, body):
    return prefix + "_" + sha(canonical(body))


def read_json(path):
    if path.stat().st_size > 32_000_000:
        raise MVPError("input_too_large")
    return json.loads(path.read_bytes())


def write_new(path, value):
    """Single-writer scratch output, no replacement; not a production transaction."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (
        json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False)
        + "\n"
    ).encode()
    with path.open("xb") as stream:
        stream.write(raw)
    return sha(raw)


def check_api_payload(text):
    # Deliberately narrow credential preflight, not a claim to classify all secrets.
    if re.search(
        r"\b(?:sk-(?:proj-)?|ghp_|github_pat_|xox[baprs]-)[A-Za-z0-9_-]{24,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----",
        text,
    ):
        raise MVPError("credential_shaped_source_requires_review")
