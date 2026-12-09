"""Exact serialization contracts for stable Remit identities."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from remit.storage.serialization import (
    CANONICAL_JSON_VERSION,
    canonical_json_bytes,
    canonical_sha256,
    write_json,
)


def test_canonical_json_bytes_are_order_independent_utf8_and_compact() -> None:
    first = {"b": 2, "a": {"z": 1, "é": "值"}}
    reordered = {"a": {"é": "值", "z": 1}, "b": 2}
    expected = '{"a":{"z":1,"é":"值"},"b":2}'.encode()

    assert CANONICAL_JSON_VERSION == "remit-canonical-json/v1"
    assert canonical_json_bytes(first) == expected
    assert canonical_json_bytes(reordered) == expected
    assert not expected.endswith(b"\n")


def test_canonical_sha256_matches_the_exact_canonical_bytes() -> None:
    value = {"b": 2, "a": {"z": 1, "é": "值"}}

    assert canonical_sha256(value) == (
        "9cde00da3060269f6515acb53a602900945d42839e8d009929307e8004fb31b7"
    )


@pytest.mark.parametrize("invalid", [math.nan, math.inf, -math.inf])
def test_canonical_json_rejects_non_finite_values_at_nested_positions(
    invalid: float,
) -> None:
    with pytest.raises(ValueError):
        canonical_json_bytes({"outer": [{"invalid": invalid}]})


def test_canonical_json_rejects_unsupported_objects() -> None:
    with pytest.raises(TypeError):
        canonical_json_bytes({"path": Path("not-json")})


def test_write_json_is_readable_sorted_and_newline_terminated(tmp_path: Path) -> None:
    path = tmp_path / "record.json"
    value = {"z": [2, 1], "é": "值", "a": {"later": False, "first": None}}

    write_json(path, value)

    text = path.read_text(encoding="utf-8")
    assert text == (
        "{\n"
        '  "a": {\n'
        '    "first": null,\n'
        '    "later": false\n'
        "  },\n"
        '  "z": [\n'
        "    2,\n"
        "    1\n"
        "  ],\n"
        '  "é": "值"\n'
        "}\n"
    )
    assert json.loads(text) == value
    assert text.endswith("\n") and not text.endswith("\n\n")


def test_write_json_does_not_create_parent_directories(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "record.json"

    with pytest.raises(FileNotFoundError):
        write_json(path, {"value": 1})

    assert not path.parent.exists()


def test_readable_layout_is_not_the_hashed_representation(tmp_path: Path) -> None:
    value = {"b": 2, "a": 1}
    path = tmp_path / "readable.json"

    write_json(path, value)

    assert path.read_bytes() != canonical_json_bytes(value)
    assert canonical_sha256(value) == canonical_sha256(json.loads(path.read_text()))
