"""Bounded local JSON and immutable byte records for the integration prototype."""

from __future__ import annotations

import json
import marshal
import re
from dataclasses import dataclass, field

from remit.storage.serialization import canonical_json_bytes, canonical_sha256

MAX_DOCUMENT_BYTES = 32_000_000


class CurationError(ValueError):
    """Stable error code only; never include source or rejected input values."""


def checked_json(value, *, limit=MAX_DOCUMENT_BYTES):
    """Return an independent canonical JSON copy; reject non-JSON values and oversize.

    One canonical encode and decode; a value that does not survive the round trip
    unchanged (tuples, non-string keys, NaN) is rejected. The earlier per-node Python
    walk did the same checks node by node and dominated review latency (2026-10-10).
    """
    try:
        raw = canonical_json_bytes(value)
    except (
        TypeError,
        ValueError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ) as error:
        raise CurationError("curation.json") from error
    if len(raw) > limit:
        raise CurationError("curation.bounds")
    copy = json.loads(raw)
    if copy != value:
        raise CurationError("curation.json")
    return copy


def closed(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise CurationError("curation.shape")


def text(value, maximum=1200):
    if type(value) is not str or not value.strip() or len(value) > maximum:
        raise CurationError("curation.text")


def digest(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise CurationError("curation.digest")


def identified(prefix, body, key):
    projection = checked_json(body)
    return {key: prefix + "_" + canonical_sha256(projection), **projection}


@dataclass(frozen=True, slots=True)
class JsonRecord:
    """Immutable canonical bytes, not independently a curation authority."""

    canonical_bytes: bytes
    # Parsed value kept in marshal form: to_dict() returns a fresh copy without
    # re-parsing JSON each time (repeated parsing dominated review latency).
    _parsed: bytes = field(
        default=b"", init=False, repr=False, compare=False, hash=False
    )

    def __post_init__(self):
        if (
            type(self.canonical_bytes) is not bytes
            or len(self.canonical_bytes) > MAX_DOCUMENT_BYTES
        ):
            raise CurationError("curation.bounds")
        try:
            value = json.loads(self.canonical_bytes)
        except (ValueError, UnicodeError, RecursionError) as error:
            raise CurationError("curation.json") from error
        if canonical_json_bytes(value) != self.canonical_bytes:
            raise CurationError("curation.canonical")
        object.__setattr__(self, "_parsed", marshal.dumps(value))

    def to_dict(self):
        return marshal.loads(self._parsed)


__all__ = [
    "CurationError",
    "JsonRecord",
    "checked_json",
    "closed",
    "text",
    "digest",
    "identified",
]
