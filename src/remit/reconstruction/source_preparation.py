"""Retain static package bytes with the common source identity; no discovery."""

import hashlib
import os
from pathlib import Path

from remit.reconstruction.files import publish_document
from remit.reconstruction.records import CurationError
from remit.reconstruction.sources import bind_sources, relative_path
from remit.storage.immutable_json_store import (
    load_immutable_bytes,
    publish_immutable_bytes,
)
from remit.storage.serialization import canonical_sha256


def prepare_package_sources(package, destination, progress):
    package = Path(package)
    if package.is_symlink() or not package.is_dir():
        raise CurationError("run.package")
    inventory, retained, excluded = progress["inventory"], {}, progress["excluded"]
    total = 0

    def walk_error(error):
        raise CurationError("run.inventory_read") from error

    for directory, directories, filenames in os.walk(
        package, followlinks=False, onerror=walk_error
    ):
        for name in sorted(directories.copy()):
            child = Path(directory) / name
            if child.is_symlink() or name == ".git":
                directories.remove(name)
                excluded.append(
                    {
                        "path": child.relative_to(package).as_posix(),
                        "reason": "symlink-or-version-control-directory",
                    }
                )
        directories.sort()
        for name in sorted(filenames):
            path = (Path(directory) / name).relative_to(package).as_posix()
            relative_path(path)
            progress["current_path"] = path
            if (package / path).is_symlink():
                excluded.append({"path": path, "reason": "symlink"})
                continue
            raw = load_immutable_bytes(package, path, maximum=32_000_000)
            inventory.append(
                {
                    "path": path,
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
            if len(inventory) > 10000:
                raise CurationError("run.inventory_limit")
            reason = None
            try:
                raw.decode("utf-8")
            except UnicodeError:
                reason = "unsupported-encoding"
            if b"\x00" in raw:
                reason = "binary-content"
            if len(raw) > 2_000_000 or total + len(raw) > 16_000_000:
                reason = "retained-source-byte-limit"
            if reason:
                excluded.append({"path": path, "reason": reason})
            else:
                retained[path] = raw
                total += len(raw)
    inventory.sort(key=lambda item: item["path"])
    sources = bind_sources(
        package_ref="local-package:" + canonical_sha256(inventory),
        inventory=inventory,
        retained_sources=retained,
    )
    for path, raw in sources.retained:
        publish_immutable_bytes(
            destination / "source", path, payload=raw, maximum=2_000_000, private=True
        )
    publish_document(destination / "sources.json", sources.to_dict())
    publish_document(
        destination / "source-preparation.json",
        {
            "status": "succeeded",
            "package_id": sources.package_id,
            "source_set_id": sources.source_set_id,
            "excluded": excluded,
            "inventory_complete": True,
            "analysis_completeness_claimed": False,
        },
    )
    return sources
