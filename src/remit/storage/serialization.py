"""Versioned JSON serialization boundaries for Remit records."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

CANONICAL_JSON_VERSION = "remit-canonical-json/v1"


def canonical_json_bytes(value: object) -> bytes:
    """Return the exact UTF-8 bytes defined by the project canonical protocol."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(value: object) -> str:
    """Hash only the bytes produced by :func:`canonical_json_bytes`."""

    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def write_json(path: Path, value: object) -> None:
    """Write readable sorted JSON without creating the destination parent."""

    text = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
    )
    path.write_text(f"{text}\n", encoding="utf-8")


__all__ = [
    "CANONICAL_JSON_VERSION",
    "canonical_json_bytes",
    "canonical_sha256",
    "write_json",
]
