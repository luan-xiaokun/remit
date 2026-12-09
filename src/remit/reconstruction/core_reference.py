"""Short source-only research notes; not reconstructed-specification admission."""

import fcntl
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from remit.reconstruction.file_basis import read_sources_at
from remit.reconstruction.files import load_document, publish_document
from remit.reconstruction.records import (
    CurationError,
    checked_json,
    closed,
    identified,
    text,
)
from remit.reconstruction.source_preparation import prepare_package_sources

KINDS = {"interaction": "I", "authorization": "A", "relationship": "R", "probe": "P"}
MAX_ENTRIES = 12000
MAX_ACTIVE_ENDPOINTS = 100
MAX_REVISIONS = 10000


def _directory(root, name):
    if type(name) is not str or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name) is None:
        raise CurationError("core_reference.name")
    directory = Path(root).absolute() / name
    if any(path.is_symlink() for path in (directory, *directory.parents)):
        raise CurationError("core_reference.path")
    return directory


@contextmanager
def _lock(directory):
    fd = os.open(
        directory / ".core-reference.lock",
        os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW,
        0o600,
    )
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError as error:
        raise CurationError("core_reference.busy") from error
    finally:
        os.close(fd)


def _identify(body):
    return identified("core-reference", body, "revision_id")


def start_core_reference(package, *, root, name, annotator):
    """Retain one selected package and create an empty, human-owned reference."""
    directory = _directory(root, name)
    text(annotator, 120)
    if directory.exists() or directory.is_relative_to(Path(package).resolve()):
        raise CurationError("core_reference.destination")
    sources = prepare_package_sources(
        package, directory, {"inventory": [], "excluded": []}
    )
    workspace = identified(
        "core-reference-workspace",
        {
            "schema": "core-reference-workspace/1",
            "name": name,
            "annotator": annotator,
            "source_set": sources.to_dict(),
        },
        "workspace_id",
    )
    initial = _identify(
        {
            "schema": "core-reference-revision/1",
            "workspace_id": workspace["workspace_id"],
            "revision": 0,
            "previous": None,
            "annotator": annotator,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "entries": [],
            "action": {"operation": "start"},
        }
    )
    publish_document(directory / "revisions" / "000000.json", initial)
    publish_document(directory / "core-workspace.json", workspace)
    return read_core_reference(root, name)


def _load(directory):
    workspace = load_document(directory / "core-workspace.json")
    closed(workspace, {"schema", "name", "annotator", "source_set", "workspace_id"})
    if (
        workspace["schema"] != "core-reference-workspace/1"
        or workspace["name"] != directory.name
    ):
        raise CurationError("core_reference.workspace")
    if (
        identified(
            "core-reference-workspace",
            {k: v for k, v in workspace.items() if k != "workspace_id"},
            "workspace_id",
        )
        != workspace
    ):
        raise CurationError("core_reference.identity")
    sources = read_sources_at(workspace["source_set"], directory / "source")
    paths = sorted((directory / "revisions").iterdir())
    if (
        not paths
        or len(paths) > MAX_REVISIONS
        or any(p.is_symlink() or p.name != f"{i:06}.json" for i, p in enumerate(paths))
    ):
        raise CurationError("core_reference.history")
    state = load_document(paths[-1])
    closed(
        state,
        {
            "schema",
            "workspace_id",
            "revision_id",
            "revision",
            "previous",
            "annotator",
            "recorded_at",
            "entries",
            "action",
        },
    )
    if (
        state["schema"] != "core-reference-revision/1"
        or state["workspace_id"] != workspace["workspace_id"]
        or state["annotator"] != workspace["annotator"]
        or type(state["revision"]) is not int
        or state["revision"] != len(paths) - 1
    ):
        raise CurationError("core_reference.binding")
    if _identify({k: v for k, v in state.items() if k != "revision_id"}) != state:
        raise CurationError("core_reference.identity")
    if len(paths) == 1:
        if state["previous"] is not None or state["entries"] != []:
            raise CurationError("core_reference.history")
    else:
        previous = load_document(paths[-2])
        if (
            _identify({k: v for k, v in previous.items() if k != "revision_id"})
            != previous
            or state["previous"] != previous["revision_id"]
        ):
            raise CurationError("core_reference.history")
    _validate_entries(state["entries"], state["revision"], sources)
    return workspace, state, sources


def read_core_reference(root, name):
    """Return this annotator's saved notes and fixed source inventory, never proposals."""
    directory = _directory(root, name)
    with _lock(directory):
        workspace, state, _ = _load(directory)
        return _page(workspace, state)


def _page(workspace, state):
    active = {e["id"]: e for e in state["entries"] if e["active"]}
    pairs, stale = set(), []
    for item in active.values():
        if item["kind"] != "relationship":
            continue
        fields = item["fields"]
        pairs.add((fields["interaction_id"], fields["authorization_id"]))
        if any(
            ref not in active or active[ref]["version"] != version
            for ref, version in item["endpoint_versions"].items()
        ):
            stale.append(item["id"])
    unexamined = [
        {"interaction_id": i["id"], "authorization_id": a["id"]}
        for i in active.values()
        if i["kind"] == "interaction"
        for a in active.values()
        if a["kind"] == "authorization"
        if (i["id"], a["id"]) not in pairs
    ]
    stale_probes = [
        e["id"]
        for e in active.values()
        if e["kind"] == "probe"
        and any(
            ref not in active or active[ref]["version"] != version or ref in stale
            for ref, version in e["basis_versions"].items()
        )
    ]
    drafts = [
        e["id"]
        for e in active.values()
        if (
            e["kind"] in ("interaction", "authorization")
            and not e["fields"]["sources"]
            or e["kind"] == "interaction"
            and "performed_by" in e["fields"]
            and (
                not e["fields"]["performed_by"]
                or not e["fields"]["counterpart"].strip()
            )
            or e["kind"] == "authorization"
            and "effect_strength" in e["fields"]
            and not e["fields"]["effect_strength"].strip()
            or e["kind"] == "probe"
            and any(
                not e["fields"][key] for key in ("basis_ids", "contrast", "expected")
            )
        )
    ]
    return {
        **state,
        "workspace": workspace,
        "pair_status": {"unexamined": unexamined, "stale": stale},
        "stale_probes": stale_probes,
        "draft_items": drafts,
    }


def _fields(kind, fields, sources, entries, *, historical=False, index=None):
    if type(kind) is not str or kind not in KINDS:
        raise CurationError("core_reference.kind")
    index = index if index is not None else {e["id"]: e for e in entries}
    if kind == "probe":
        closed(fields, {"basis_ids", "contrast", "question", "expected", "notes"})
        ids = fields["basis_ids"]
        if (
            type(ids) is not list
            or len(ids) > 200
            or any(
                type(ref) is not str
                or ref not in index
                or not (historical or index[ref]["active"])
                or index[ref]["kind"] == "probe"
                for ref in ids
            )
        ):
            raise CurationError("core_reference.probe_basis")
        if len(set(ids)) != len(ids):
            raise CurationError("core_reference.probe_basis")
        for key in ("contrast", "question", "expected", "notes"):
            if type(fields[key]) is not str or len(fields[key]) > 8000:
                raise CurationError("core_reference.text")
        text(fields["question"], 8000)
        return fields
    if kind == "relationship":
        closed(
            fields,
            {"interaction_id", "authorization_id", "applicability", "scope", "notes"},
        )
        for endpoint_kind in ("interaction", "authorization"):
            ref = fields[endpoint_kind + "_id"]
            if (
                type(ref) is not str
                or ref not in index
                or index[ref]["kind"] != endpoint_kind
                or not (historical or index[ref]["active"])
            ):
                raise CurationError("core_reference.endpoint")
        if type(fields["applicability"]) is not str or fields["applicability"] not in (
            "applies",
            "does_not_apply",
            "unresolved",
        ):
            raise CurationError("core_reference.applicability")
        text(fields["scope"], 8000)
        if type(fields["notes"]) is not str or len(fields["notes"]) > 8000:
            raise CurationError("core_reference.text")
        return fields
    base_keys = {"statement", "scope", "notes", "sources"}
    extra_keys = (
        {"performed_by", "counterpart"}
        if kind == "interaction"
        else {"effect_strength"}
    )
    # Earlier short notes stay readable verbatim; only explicit edits add core fields.
    if type(fields) is not dict or set(fields) != base_keys:
        closed(fields, base_keys | extra_keys)
        for key in extra_keys:
            if type(fields[key]) is not str or len(fields[key]) > 8000:
                raise CurationError("core_reference.text")
        if kind == "interaction" and fields["performed_by"] not in (
            "",
            "agent",
            "user",
            "external_party",
            "unknown",
        ):
            raise CurationError("core_reference.actor")
    text(fields["statement"], 8000)
    for key in ("scope", "notes"):
        if type(fields[key]) is not str or len(fields[key]) > 8000:
            raise CurationError("core_reference.text")
    refs = fields["sources"]
    if type(refs) is not list or len(refs) > 100:
        raise CurationError("core_reference.sources")
    for ref in refs:
        closed(ref, {"path", "start", "end"})
        raw = sources.source_bytes(ref["path"])
        if (
            type(ref["start"]) is not int
            or type(ref["end"]) is not int
            or not 1 <= ref["start"] <= ref["end"] <= len(raw.splitlines())
        ):
            raise CurationError("core_reference.source_range")
    return fields


def _validate_entries(entries, revision, sources):
    """Validate stored shapes and references, not the annotator's interpretation."""
    if type(entries) is not list or len(entries) > MAX_ENTRIES:
        raise CurationError("core_reference.entry_bound")
    index = {}
    for entry in entries:
        if (
            type(entry) is not dict
            or type(entry.get("kind")) is not str
            or entry["kind"] not in KINDS
        ):
            raise CurationError("core_reference.kind")
        kind = entry["kind"]
        keys = {"id", "kind", "parents", "active", "version", "fields"}
        if kind == "relationship":
            keys.add("endpoint_versions")
        elif kind == "probe":
            keys.add("basis_versions")
        closed(entry, keys)
        if (
            type(entry["id"]) is not str
            or re.fullmatch(KINDS[kind] + r"[1-9][0-9]{0,4}", entry["id"]) is None
            or entry["id"] in index
        ):
            raise CurationError("core_reference.entry_id")
        if (
            type(entry["active"]) is not bool
            or type(entry["version"]) is not int
            or not 1 <= entry["version"] <= revision
        ):
            raise CurationError("core_reference.entry_version")
        parents = entry["parents"]
        if (
            type(parents) is not list
            or len(parents) > 100
            or any(
                type(ref) is not str
                or ref not in index
                or index[ref]["kind"] != kind
                or index[ref]["active"]
                for ref in parents
            )
            or len(set(parents)) != len(parents)
        ):
            raise CurationError("core_reference.lineage")
        index[entry["id"]] = entry
    for kind in ("interaction", "authorization"):
        if (
            sum(e["active"] and e["kind"] == kind for e in entries)
            > MAX_ACTIVE_ENDPOINTS
        ):
            raise CurationError("core_reference.endpoint_bound")
    for entry in entries:
        _fields(
            entry["kind"],
            entry["fields"],
            sources,
            entries,
            historical=True,
            index=index,
        )
        if entry["kind"] not in ("relationship", "probe"):
            continue
        refs = (
            {entry["fields"]["interaction_id"], entry["fields"]["authorization_id"]}
            if entry["kind"] == "relationship"
            else set(entry["fields"]["basis_ids"])
        )
        versions = (
            entry["endpoint_versions"]
            if entry["kind"] == "relationship"
            else entry["basis_versions"]
        )
        closed(versions, refs)
        if any(
            type(version) is not int
            or not 1 <= version <= min(entry["version"], index[ref]["version"])
            for ref, version in versions.items()
        ):
            raise CurationError("core_reference.reference_version")


def _save_entry(entries, kind, fields, item_id, version):
    previous = next((e for e in entries if e["id"] == item_id), None)
    if item_id is not None and (
        previous is None or previous["kind"] != kind or not previous["active"]
    ):
        raise CurationError("core_reference.subject")
    if previous is None:
        item_id = KINDS[kind] + str(1 + sum(e["kind"] == kind for e in entries))
        previous = {"id": item_id, "kind": kind, "parents": [], "active": True}
        entries.append(previous)
    previous.update(fields=fields, version=version)
    if kind == "relationship":
        refs = {fields["interaction_id"], fields["authorization_id"]}
        previous["endpoint_versions"] = {
            e["id"]: e["version"] for e in entries if e["id"] in refs
        }
    if kind == "probe":
        previous["basis_versions"] = {
            e["id"]: e["version"] for e in entries if e["id"] in fields["basis_ids"]
        }


def apply_core_reference(root, name, *, annotator, basis, action):
    """Save an explicit human change to an exact revision; old snapshots stay intact."""
    action = checked_json(action, limit=200_000)
    if type(action) is not dict:
        raise CurationError("core_reference.action")
    directory = _directory(root, name)
    with _lock(directory):
        workspace, state, sources = _load(directory)
        if annotator != workspace["annotator"]:
            raise CurationError("core_reference.annotator")
        if basis != state["revision_id"]:
            raise CurationError("core_reference.stale")
        entries = state["entries"]
        next_revision = state["revision"] + 1
        if next_revision >= MAX_REVISIONS:
            raise CurationError("core_reference.history_bound")
        if action.get("operation") == "save":
            closed(action, {"operation", "kind", "id", "fields"})
            fields = _fields(action["kind"], action["fields"], sources, entries)
            _save_entry(entries, action["kind"], fields, action["id"], next_revision)
        elif action.get("operation") == "remaining_non_applicable":
            closed(action, {"operation"})
            for pair in _page(workspace, state)["pair_status"]["unexamined"]:
                _save_entry(
                    entries,
                    "relationship",
                    {
                        **pair,
                        "applicability": "does_not_apply",
                        "scope": "全部情形",
                        "notes": "人工确认当前未列配对不适用",
                    },
                    None,
                    next_revision,
                )
        elif action.get("operation") == "remove":
            closed(action, {"operation", "id"})
            item = next(
                (e for e in entries if e["id"] == action["id"] and e["active"]), None
            )
            if item is None:
                raise CurationError("core_reference.subject")
            item.update(active=False, version=next_revision)
        elif action.get("operation") == "replace":
            closed(action, {"operation", "kind", "parents", "contents"})
            parents, contents, kind = (
                action["parents"],
                action["contents"],
                action["kind"],
            )
            if (
                type(kind) is not str
                or kind not in ("interaction", "authorization")
                or type(parents) is not list
                or type(contents) is not list
                or not 1 <= len(parents) <= 100
                or not 1 <= len(contents) <= 10
                or not (
                    len(parents) == 1
                    and len(contents) >= 2
                    or len(parents) >= 2
                    and len(contents) == 1
                )
            ):
                raise CurationError("core_reference.replacement")
            if any(type(ref) is not str for ref in parents) or len(set(parents)) != len(
                parents
            ):
                raise CurationError("core_reference.parents")
            selected = [
                e
                for e in entries
                if e["id"] in parents and e["active"] and e["kind"] == kind
            ]
            if len(selected) != len(parents):
                raise CurationError("core_reference.parents")
            checked = [_fields(kind, value, sources, entries) for value in contents]
            for item in selected:
                item.update(active=False, version=next_revision)
            for value in checked:
                _save_entry(entries, kind, value, None, next_revision)
                entries[-1]["parents"] = parents.copy()
        else:
            raise CurationError("core_reference.operation")
        _validate_entries(entries, next_revision, sources)
        updated = _identify(
            {
                **{k: v for k, v in state.items() if k != "revision_id"},
                "revision": next_revision,
                "previous": basis,
                "entries": entries,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "action": action,
            }
        )
        publish_document(directory / "revisions" / f"{next_revision:06}.json", updated)
        return _page(workspace, updated)


def export_core_reference(root, name):
    """Download a private core-reference snapshot, not full IR or adjudicated gold."""
    return {
        "format": "core-semantic-reference/1",
        "adjudicated_gold": False,
        "reference": read_core_reference(root, name),
        "history_retained_in_workspace": True,
    }


def core_reference_source(root, name, path):
    directory = _directory(root, name)
    with _lock(directory):
        _, _, sources = _load(directory)
        return {"path": path, "text": sources.source_bytes(path).decode("utf-8")}


__all__ = [
    "start_core_reference",
    "read_core_reference",
    "apply_core_reference",
    "export_core_reference",
    "core_reference_source",
]
