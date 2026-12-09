"""Bind common package/artifact identities while retaining distinct examined scopes."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from remit.reconstruction.records import (
    CurationError,
    checked_json,
    closed,
    digest,
    identified,
)
from remit.storage.serialization import canonical_json_bytes


def relative_path(value):
    if (
        type(value) is not str
        or not value
        or len(value) > 4096
        or value != value.strip()
    ):
        raise CurationError("sources.path")
    try:
        if len(value.encode("utf-8")) > 4096:
            raise CurationError("sources.path")
    except UnicodeError as error:
        raise CurationError("sources.path") from error
    path = PurePosixPath(value)
    if (
        not path.parts
        or path.is_absolute()
        or path.as_posix() != value
        or ".." in path.parts
        or any(c in value for c in ("\\", ":", "\x00"))
        or value.startswith("~")
    ):
        raise CurationError("sources.path")
    return value


def _document(package_ref, inventory, retained):
    if (
        type(package_ref) is not str
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}", package_ref) is None
    ):
        raise CurationError("sources.package_ref")
    if type(inventory) is not list or not 1 <= len(inventory) <= 10000:
        raise CurationError("sources.inventory")
    files = {}
    for entry in checked_json(inventory):
        closed(entry, {"path", "sha256", "bytes"})
        path = relative_path(entry["path"])
        digest(entry["sha256"])
        if (
            path in files
            or type(entry["bytes"]) is not int
            or not 0 <= entry["bytes"] <= 2**40
        ):
            raise CurationError("sources.inventory")
        files[path] = entry
    if type(retained) is not dict or not retained or not set(retained) <= set(files):
        raise CurationError("sources.retained")
    total = 0
    for path, raw in retained.items():
        if type(raw) is not bytes or len(raw) > 2_000_000:
            raise CurationError("sources.bytes")
        total += len(raw)
        if total > 16_000_000:
            raise CurationError("sources.bytes")
        if (
            len(raw) != files[path]["bytes"]
            or hashlib.sha256(raw).hexdigest() != files[path]["sha256"]
        ):
            raise CurationError("sources.content_binding")
        try:
            raw.decode("utf-8")
        except UnicodeError as error:
            raise CurationError("sources.encoding") from error
    package = identified(
        "package",
        {
            "schema": "reconstructed-spec-package/1",
            "external_package_ref": package_ref,
            "inventory": sorted(files.values(), key=lambda e: e["path"]),
        },
        "package_id",
    )
    artifacts = [
        identified(
            "source", {"package_id": package["package_id"], **entry}, "source_id"
        )
        for entry in package["inventory"]
    ]
    return identified(
        "sources",
        {
            "schema": "reconstructed-spec-sources/1",
            "package": package,
            "artifacts": artifacts,
            "retained_paths": sorted(retained),
            "unretained_paths": sorted(set(files) - set(retained)),
        },
        "source_set_id",
    )


@dataclass(frozen=True, slots=True)
class SourceSet:
    """Verified retained UTF-8 bytes; inventory membership is supplied by the caller."""

    canonical_bytes: bytes
    retained: tuple[tuple[str, bytes], ...]

    def __post_init__(self):
        try:
            if (
                type(self.canonical_bytes) is not bytes
                or len(self.canonical_bytes) > 8_000_000
            ):
                raise CurationError("sources.document")
            if type(self.retained) is not tuple or any(
                type(p) is not tuple or len(p) != 2 for p in self.retained
            ):
                raise CurationError("sources.retained")
            doc = checked_json(json.loads(self.canonical_bytes))
            retained = dict(self.retained)
            if len(retained) != len(self.retained) or list(retained) != sorted(
                retained
            ):
                raise CurationError("sources.retained")
            expected = _document(
                doc["package"]["external_package_ref"],
                doc["package"]["inventory"],
                retained,
            )
            if canonical_json_bytes(expected) != self.canonical_bytes:
                raise CurationError("sources.identity")
        except (KeyError, TypeError, UnicodeError, ValueError, RecursionError) as error:
            if isinstance(error, CurationError):
                raise
            raise CurationError("sources.document") from error

    def to_dict(self):
        return json.loads(self.canonical_bytes)

    @property
    def package_id(self):
        return self.to_dict()["package"]["package_id"]

    @property
    def source_set_id(self):
        return self.to_dict()["source_set_id"]

    @property
    def package_ref(self):
        return self.to_dict()["package"]["external_package_ref"]

    def source_bytes(self, path):
        relative_path(path)
        try:
            return dict(self.retained)[path]
        except KeyError as error:
            raise CurationError("sources.not_retained") from error

    def span(self, path, start_line, end_line):
        raw = self.source_bytes(path)
        lines = raw.decode("utf-8").splitlines(keepends=True)
        if (
            type(start_line) is not int
            or type(end_line) is not int
            or not 1 <= start_line <= end_line <= len(lines)
        ):
            raise CurationError("sources.span_bounds")
        artifact = next(a for a in self.to_dict()["artifacts"] if a["path"] == path)
        return identified(
            "sourcespan",
            {
                "source_id": artifact["source_id"],
                "package_id": self.package_id,
                "path": path,
                "artifact_sha256": artifact["sha256"],
                "start_line": start_line,
                "end_line": end_line,
                "start_byte": len("".join(lines[: start_line - 1]).encode()),
                "end_byte": len("".join(lines[:end_line]).encode()),
            },
            "span_id",
        )


def bind_sources(*, package_ref, inventory, retained_sources):
    """Bind only explicitly supplied source bytes; never enumerate or execute a package."""
    body = _document(package_ref, inventory, retained_sources)
    return SourceSet(
        canonical_json_bytes(body), tuple(sorted(retained_sources.items()))
    )


def read_sources(document, *, retained_sources):
    """Recheck a portable source document against externally retained exact bytes."""
    if (
        type(retained_sources) is not dict
        or not retained_sources
        or any(type(k) is not str for k in retained_sources)
    ):
        raise CurationError("sources.retained")
    return SourceSet(
        canonical_json_bytes(checked_json(document)),
        tuple(sorted(retained_sources.items())),
    )


__all__ = ["SourceSet", "bind_sources", "read_sources", "relative_path"]
