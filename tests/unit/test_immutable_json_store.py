"""Bounded filesystem contracts for immutable canonical JSON records."""

import os
import stat
from pathlib import Path

import pytest

from remit.storage import immutable_json_store
from remit.storage.immutable_json_store import (
    ImmutableJsonStoreError,
    load_immutable_bytes,
    load_immutable_json,
    publish_immutable_bytes,
    publish_immutable_json,
)


class PublicationInterrupted(BaseException):
    """Simulate process interruption outside ordinary exception handling."""


def test_store_rejects_oversized_load_and_path_escape(tmp_path: Path) -> None:
    path = publish_immutable_json(
        tmp_path,
        "records",
        "one.json",
        value={"value": "bounded"},
        maximum=1024,
    )

    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.file"):
        load_immutable_json(tmp_path, "records", "one.json", maximum=4)
    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.path"):
        load_immutable_json(tmp_path, "..", path.name, maximum=1024)


def test_store_rejects_exact_size_mismatch_before_reading_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "record.bin"
    path.write_bytes(b"oversized")

    def unexpected_read(_descriptor: int, _maximum: int) -> bytes:
        raise AssertionError("size mismatch must be rejected before payload reads")

    monkeypatch.setattr(immutable_json_store.os, "read", unexpected_read)

    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.mismatch"):
        load_immutable_bytes(
            tmp_path,
            "record.bin",
            maximum=32,
            expected_size=4,
        )


def test_store_rejects_existing_symlink_and_nonregular_target(tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text('{"value":"outside"}\n', encoding="utf-8")
    records = tmp_path / "records"
    records.mkdir()
    linked = records / "linked.json"
    linked.symlink_to(outside)
    directory = records / "directory.json"
    directory.mkdir()

    for name in ("linked.json", "directory.json"):
        with pytest.raises(ImmutableJsonStoreError, match="immutable_json.file"):
            load_immutable_json(tmp_path, "records", name, maximum=1024)


def test_store_anchors_parent_components_during_exchange(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    records = tmp_path / "records"
    records.mkdir()
    (records / "one.json").write_text('{"value":"inside"}\n', encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "one.json").write_text('{"value":"outside"}\n', encoding="utf-8")
    retained = tmp_path / "retained"
    real_open = immutable_json_store.os.open
    exchanged = False

    def exchange_before_parent_open(path, flags, mode=0o777, *, dir_fd=None):
        nonlocal exchanged
        if path == "records" and dir_fd is not None and not exchanged:
            exchanged = True
            records.rename(retained)
            records.symlink_to(outside, target_is_directory=True)
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(immutable_json_store.os, "open", exchange_before_parent_open)

    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.path"):
        load_immutable_json(tmp_path, "records", "one.json", maximum=1024)
    assert exchanged


def test_store_rejects_root_component_exchange(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "one.json").write_text('{"value":"inside"}\n', encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "one.json").write_text('{"value":"outside"}\n', encoding="utf-8")
    retained = tmp_path / "retained"
    real_open = immutable_json_store.os.open
    exchanged = False

    def exchange_before_root_open(path, flags, mode=0o777, *, dir_fd=None):
        nonlocal exchanged
        if path == source.name and dir_fd is not None and not exchanged:
            exchanged = True
            source.rename(retained)
            source.symlink_to(outside, target_is_directory=True)
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(immutable_json_store.os, "open", exchange_before_root_open)

    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.path"):
        load_immutable_json(source, "one.json", maximum=1024)
    assert exchanged


def test_store_publishes_exact_bytes_and_executable_mode_without_replacement(
    tmp_path: Path,
) -> None:
    path = publish_immutable_bytes(
        tmp_path / "store",
        "package",
        "tool.sh",
        payload=b"#!/bin/sh\n",
        maximum=1024,
        executable=True,
    )
    assert (
        load_immutable_bytes(
            tmp_path / "store",
            "package",
            "tool.sh",
            maximum=1024,
            executable=True,
        )
        == b"#!/bin/sh\n"
    )
    assert path.stat().st_mode & 0o777 == 0o755

    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.collision"):
        publish_immutable_bytes(
            tmp_path / "store",
            "package",
            "tool.sh",
            payload=b"changed\n",
            maximum=1024,
            executable=True,
        )


def test_store_publishes_private_canonical_json_with_exact_mode(
    tmp_path: Path,
) -> None:
    value = {"kind": "formalization-record", "ordinal": 1}

    path = publish_immutable_json(
        tmp_path,
        "formalization",
        "record.json",
        value=value,
        maximum=1024,
        private=True,
    )
    repeated = publish_immutable_json(
        tmp_path,
        "formalization",
        "record.json",
        value=value,
        maximum=1024,
        private=True,
    )

    assert repeated == path
    assert path.read_bytes() == b'{"kind":"formalization-record","ordinal":1}\n'
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    path.chmod(0o644)
    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.collision"):
        publish_immutable_json(
            tmp_path,
            "formalization",
            "record.json",
            value=value,
            maximum=1024,
            private=True,
        )


def test_store_private_mode_is_closed_and_non_executable(tmp_path: Path) -> None:
    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.mode"):
        publish_immutable_json(
            tmp_path,
            "record.json",
            value={"value": 1},
            maximum=1024,
            private="yes",  # type: ignore[arg-type]
        )
    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.mode"):
        publish_immutable_bytes(
            tmp_path,
            "record.bin",
            payload=b"value",
            maximum=1024,
            executable=True,
            private=True,
        )


def test_store_publish_rejects_symlink_targets_without_outside_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    records = tmp_path / "store" / "records"
    records.mkdir(parents=True)
    linked_file = records / "linked.json"
    outside_file = outside / "linked.json"
    outside_file.write_bytes(b'{"value":1}\n')
    linked_file.symlink_to(outside_file)
    real_open = immutable_json_store.os.open
    temporary_opened = False

    def observe_open(path, flags, mode=0o777, *, dir_fd=None):
        nonlocal temporary_opened
        if (
            isinstance(path, str)
            and path.startswith(".linked.json.")
            and path.endswith(".tmp")
        ):
            temporary_opened = True
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(immutable_json_store.os, "open", observe_open)

    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.file"):
        publish_immutable_json(
            tmp_path / "store",
            "records",
            "linked.json",
            value={"value": 1},
            maximum=1024,
            private=True,
        )
    assert outside_file.read_bytes() == b'{"value":1}\n'
    assert temporary_opened is False

    linked_parent = tmp_path / "store" / "linked-parent"
    linked_parent.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.path"):
        publish_immutable_json(
            tmp_path / "store",
            "linked-parent",
            "new.json",
            value={"value": 2},
            maximum=1024,
            private=True,
        )
    assert not (outside / "new.json").exists()


@pytest.mark.parametrize(
    ("failure", "destination_exists"),
    (("write", False), ("file-fsync", False), ("parent-fsync", True)),
)
def test_store_publication_failure_cleans_temporary_and_retries_exactly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    destination_exists: bool,
) -> None:
    records = tmp_path / "records"
    records.mkdir()
    target = records / "one.bin"
    payload = b"complete-payload"
    real_write = immutable_json_store.os.write
    real_fsync = immutable_json_store.os.fsync
    real_link = immutable_json_store.os.link
    linked = False

    def fail_write(descriptor: int, value: bytes) -> int:
        if failure == "write":
            raise OSError("injected write failure")
        return real_write(descriptor, value)

    def fail_selected_fsync(descriptor: int) -> None:
        mode = os.fstat(descriptor).st_mode
        if failure == "file-fsync" and stat.S_ISREG(mode):
            raise OSError("injected file fsync failure")
        if failure == "parent-fsync" and stat.S_ISDIR(mode) and linked:
            raise OSError("injected parent fsync failure")
        real_fsync(descriptor)

    def observe_link(
        source: str,
        destination: str,
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
        follow_symlinks: bool = True,
    ) -> None:
        nonlocal linked
        real_link(
            source,
            destination,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
            follow_symlinks=follow_symlinks,
        )
        linked = True

    monkeypatch.setattr(immutable_json_store.os, "write", fail_write)
    monkeypatch.setattr(immutable_json_store.os, "fsync", fail_selected_fsync)
    monkeypatch.setattr(immutable_json_store.os, "link", observe_link)

    with pytest.raises(ImmutableJsonStoreError, match="immutable_json.publish"):
        publish_immutable_bytes(
            tmp_path,
            "records",
            "one.bin",
            payload=payload,
            maximum=len(payload),
            private=True,
        )
    assert target.exists() is destination_exists
    assert not tuple(records.glob(".one.bin.*.tmp"))

    monkeypatch.setattr(immutable_json_store.os, "fsync", real_fsync)
    monkeypatch.setattr(immutable_json_store.os, "write", real_write)
    retried_directory_syncs = 0

    def observe_retry_fsync(descriptor: int) -> None:
        nonlocal retried_directory_syncs
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            retried_directory_syncs += 1
        real_fsync(descriptor)

    monkeypatch.setattr(immutable_json_store.os, "fsync", observe_retry_fsync)
    assert (
        publish_immutable_bytes(
            tmp_path,
            "records",
            "one.bin",
            payload=payload,
            maximum=len(payload),
            private=True,
        )
        == target
    )
    assert target.read_bytes() == payload
    assert retried_directory_syncs > 0


@pytest.mark.parametrize(
    ("failure", "destination_exists"),
    (
        ("directory-entry-fsync", False),
        ("write", False),
        ("file-fsync", False),
        ("parent-fsync", True),
    ),
)
def test_store_interruption_cleans_up_and_retry_repairs_directory_durability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    destination_exists: bool,
) -> None:
    target = tmp_path / "records" / "one.bin"
    payload = b"complete-payload"
    real_write = immutable_json_store.os.write
    real_fsync = immutable_json_store.os.fsync
    real_link = immutable_json_store.os.link
    real_mkdir = immutable_json_store.os.mkdir
    interrupted = False
    linked = False
    publication_directory_created = False

    def interrupt_write(descriptor: int, value: bytes) -> int:
        nonlocal interrupted
        if failure == "write" and not interrupted:
            interrupted = True
            raise PublicationInterrupted
        return real_write(descriptor, value)

    def observe_link(
        source: str,
        destination: str,
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
        follow_symlinks: bool = True,
    ) -> None:
        nonlocal linked
        real_link(
            source,
            destination,
            src_dir_fd=src_dir_fd,
            dst_dir_fd=dst_dir_fd,
            follow_symlinks=follow_symlinks,
        )
        linked = True

    def observe_mkdir(
        path: str,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> None:
        nonlocal publication_directory_created
        real_mkdir(path, mode=mode, dir_fd=dir_fd)
        if path == "records":
            publication_directory_created = True

    def interrupt_fsync(descriptor: int) -> None:
        nonlocal interrupted
        mode = os.fstat(descriptor).st_mode
        should_interrupt = (
            (
                failure == "directory-entry-fsync"
                and stat.S_ISDIR(mode)
                and publication_directory_created
                and not linked
            )
            or (failure == "file-fsync" and stat.S_ISREG(mode))
            or (failure == "parent-fsync" and stat.S_ISDIR(mode) and linked)
        )
        if should_interrupt and not interrupted:
            interrupted = True
            raise PublicationInterrupted
        real_fsync(descriptor)

    monkeypatch.setattr(immutable_json_store.os, "link", observe_link)
    monkeypatch.setattr(immutable_json_store.os, "mkdir", observe_mkdir)
    monkeypatch.setattr(immutable_json_store.os, "write", interrupt_write)
    monkeypatch.setattr(immutable_json_store.os, "fsync", interrupt_fsync)

    with pytest.raises(PublicationInterrupted):
        publish_immutable_bytes(
            tmp_path,
            "records",
            "one.bin",
            payload=payload,
            maximum=len(payload),
            private=True,
        )
    assert interrupted
    assert target.exists() is destination_exists
    if target.parent.exists():
        assert not tuple(target.parent.glob(".one.bin.*.tmp"))

    synced_directories: set[tuple[int, int]] = set()

    def observe_retry_fsync(descriptor: int) -> None:
        observed = os.fstat(descriptor)
        if stat.S_ISDIR(observed.st_mode):
            synced_directories.add((observed.st_dev, observed.st_ino))
        real_fsync(descriptor)

    monkeypatch.setattr(immutable_json_store.os, "write", real_write)
    monkeypatch.setattr(immutable_json_store.os, "fsync", observe_retry_fsync)

    assert (
        publish_immutable_bytes(
            tmp_path,
            "records",
            "one.bin",
            payload=payload,
            maximum=len(payload),
            private=True,
        )
        == target
    )
    assert target.read_bytes() == payload
    root_stat = tmp_path.stat()
    parent_stat = target.parent.stat()
    assert (root_stat.st_dev, root_stat.st_ino) in synced_directories
    assert (parent_stat.st_dev, parent_stat.st_ino) in synced_directories


def test_store_completes_partial_writes_and_syncs_file_and_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_write = immutable_json_store.os.write
    real_fsync = immutable_json_store.os.fsync
    write_count = 0
    synced_kinds: list[str] = []

    def partial_write(descriptor: int, payload: bytes) -> int:
        nonlocal write_count
        write_count += 1
        return real_write(descriptor, payload[: max(1, len(payload) // 2)])

    def observed_fsync(descriptor: int) -> None:
        mode = os.fstat(descriptor).st_mode
        synced_kinds.append("directory" if stat.S_ISDIR(mode) else "file")
        real_fsync(descriptor)

    monkeypatch.setattr(immutable_json_store.os, "write", partial_write)
    monkeypatch.setattr(immutable_json_store.os, "fsync", observed_fsync)

    path = publish_immutable_bytes(
        tmp_path,
        "nested",
        "record.bin",
        payload=b"complete-payload",
        maximum=1024,
        private=True,
    )

    assert path.read_bytes() == b"complete-payload"
    assert write_count > 1
    assert "file" in synced_kinds
    assert synced_kinds.count("directory") >= 2


@pytest.mark.parametrize("failure", ["fstat", "fsync"])
def test_store_closes_new_directory_descriptor_after_open_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    records = tmp_path / "records"
    if failure == "fstat":
        records.mkdir()
        (records / "one.json").write_text('{"value":"inside"}\n', encoding="utf-8")
    real_open = immutable_json_store.os.open
    real_fstat = immutable_json_store.os.fstat
    real_fsync = immutable_json_store.os.fsync
    opened_descriptor: int | None = None

    def capture_directory(path, flags, mode=0o777, *, dir_fd=None):
        nonlocal opened_descriptor
        descriptor = real_open(path, flags, mode, dir_fd=dir_fd)
        if path == "records" and dir_fd is not None:
            opened_descriptor = descriptor
        return descriptor

    def fail_selected_fstat(descriptor: int):
        if failure == "fstat" and descriptor == opened_descriptor:
            raise OSError("injected fstat failure")
        return real_fstat(descriptor)

    def fail_selected_fsync(descriptor: int):
        if failure == "fsync" and descriptor == opened_descriptor:
            raise OSError("injected fsync failure")
        return real_fsync(descriptor)

    monkeypatch.setattr(immutable_json_store.os, "open", capture_directory)
    monkeypatch.setattr(immutable_json_store.os, "fstat", fail_selected_fstat)
    monkeypatch.setattr(immutable_json_store.os, "fsync", fail_selected_fsync)

    expected = "immutable_json.path" if failure == "fstat" else "immutable_json.publish"
    with pytest.raises(ImmutableJsonStoreError, match=expected):
        if failure == "fstat":
            load_immutable_json(tmp_path, "records", "one.json", maximum=1024)
        else:
            publish_immutable_json(
                tmp_path,
                "records",
                "one.json",
                value={"value": "inside"},
                maximum=1024,
            )
    assert opened_descriptor is not None
    with pytest.raises(OSError):
        real_fstat(opened_descriptor)
