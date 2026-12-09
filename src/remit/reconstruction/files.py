"""Private immutable local JSON files shared by curation and proposal transport."""

import json
from pathlib import Path

from remit.reconstruction.records import CurationError, checked_json
from remit.storage.immutable_json_store import (
    load_immutable_bytes,
    publish_immutable_json,
)


def _members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CurationError("curation.duplicate_json_member")
        result[key] = value
    return result


def load_document(path, *, maximum=32_000_000):
    path = Path(path)
    raw = load_immutable_bytes(path.parent, path.name, maximum=maximum)
    try:
        return checked_json(json.loads(raw, object_pairs_hook=_members), limit=maximum)
    except (ValueError, TypeError, RecursionError) as error:
        raise CurationError("curation.json") from error


def publish_document(path, value, *, maximum=32_000_000):
    path = Path(path)
    publish_immutable_json(
        path.parent,
        path.name,
        value=checked_json(value, limit=maximum),
        maximum=maximum,
        private=True,
    )
