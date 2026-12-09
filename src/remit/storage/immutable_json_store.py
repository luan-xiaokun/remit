"""Anchored immutable persistence for canonical records and bounded file trees."""

from __future__ import annotations

import json
import os
import secrets
import stat
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePath, PurePosixPath

from remit.storage.serialization import canonical_json_bytes


class ImmutableJsonStoreError(ValueError):
    """An immutable record or file tree could not be handled exactly."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class ImmutableTreeFile:
    """One bounded regular file observed through an anchored tree walk."""

    path: str
    payload: bytes
    executable: bool

    def __post_init__(self) -> None:
        try:
            parsed = PurePosixPath(self.path)
        except TypeError as error:
            raise ImmutableJsonStoreError("immutable_json.path") from error
        if (
            type(self.path) is not str
            or parsed.is_absolute()
            or parsed.as_posix() != self.path
            or any(part in {"", ".", ".."} for part in parsed.parts)
            or type(self.payload) is not bytes
            or type(self.executable) is not bool
        ):
            raise ImmutableJsonStoreError("immutable_json.tree")


def _components(parts: Sequence[str | PurePath]) -> tuple[str, ...]:
    values: list[str] = []
    for supplied in parts:
        try:
            path = PurePath(supplied)
        except TypeError as error:
            raise ImmutableJsonStoreError("immutable_json.path") from error
        if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
            raise ImmutableJsonStoreError("immutable_json.path")
        values.extend(path.parts)
    if not values:
        raise ImmutableJsonStoreError("immutable_json.path")
    return tuple(values)


def _directory_flags() -> int:
    return os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def _same_entry(first: os.stat_result, second: os.stat_result) -> bool:
    return first.st_dev == second.st_dev and first.st_ino == second.st_ino


def _sync_publication_directories(parent: int, child: int | None = None) -> None:
    try:
        if child is not None:
            os.fsync(child)
        os.fsync(parent)
    except OSError as error:
        raise ImmutableJsonStoreError("immutable_json.publish") from error


def _open_directory_at(parent: int, name: str, *, create: bool) -> tuple[int, bool]:
    created = False
    descriptor: int | None = None
    try:
        if create:
            try:
                os.mkdir(name, mode=0o755, dir_fd=parent)
            except FileExistsError:
                pass
            else:
                created = True
                try:
                    os.fsync(parent)
                except OSError as error:
                    raise ImmutableJsonStoreError("immutable_json.publish") from error
        before = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if stat.S_ISLNK(before.st_mode) or not stat.S_ISDIR(before.st_mode):
            raise ImmutableJsonStoreError("immutable_json.path")
        descriptor = os.open(name, _directory_flags(), dir_fd=parent)
        opened = os.fstat(descriptor)
        if not stat.S_ISDIR(opened.st_mode) or not _same_entry(before, opened):
            raise ImmutableJsonStoreError("immutable_json.path")
        if created:
            try:
                os.fsync(descriptor)
            except OSError as error:
                raise ImmutableJsonStoreError("immutable_json.publish") from error
        return descriptor, created
    except ImmutableJsonStoreError:
        if descriptor is not None:
            os.close(descriptor)
        raise
    except OSError as error:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        raise ImmutableJsonStoreError("immutable_json.path") from error
    except BaseException:
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
        raise


def _open_root(root: str | Path, *, create: bool) -> tuple[Path, int]:
    try:
        supplied = os.fspath(root)
        if not isinstance(supplied, (str, bytes)):
            raise TypeError
        path = Path(os.path.abspath(supplied))
    except (TypeError, ValueError, OSError) as error:
        raise ImmutableJsonStoreError("immutable_json.path") from error
    descriptor = os.open(os.sep, _directory_flags())
    try:
        components = path.parts[1:]
        for ordinal, component in enumerate(components):
            child, _created = _open_directory_at(descriptor, component, create=create)
            try:
                if create and ordinal == len(components) - 1:
                    _sync_publication_directories(descriptor, child)
            except BaseException:
                os.close(child)
                raise
            os.close(descriptor)
            descriptor = child
        return path, descriptor
    except BaseException:
        os.close(descriptor)
        raise


@contextmanager
def _anchored_parent(
    root: str | Path,
    parts: Sequence[str | PurePath],
    *,
    create: bool,
) -> Iterator[tuple[Path, int, str]]:
    components = _components(parts)
    root_path, root_descriptor = _open_root(root, create=create)
    current = root_descriptor
    try:
        for component in components[:-1]:
            child, _created = _open_directory_at(current, component, create=create)
            try:
                if create:
                    _sync_publication_directories(current, child)
            except BaseException:
                os.close(child)
                raise
            if current != root_descriptor:
                os.close(current)
            current = child
        yield root_path.joinpath(*components), current, components[-1]
    finally:
        if current != root_descriptor:
            os.close(current)
        os.close(root_descriptor)


def _maximum(value: object, *, minimum: int = 0) -> int:
    if type(value) is not int or isinstance(value, bool) or value < minimum:
        raise ImmutableJsonStoreError("immutable_json.maximum")
    return value


def _stable_file_fields(value: os.stat_result) -> tuple[int, int, int, int, int]:
    return (
        value.st_dev,
        value.st_ino,
        value.st_size,
        value.st_mtime_ns,
        value.st_ctime_ns,
    )


def _read_bounded_regular(
    parent: int,
    name: str,
    *,
    maximum: int,
    expected_size: int | None = None,
) -> tuple[bytes, int]:
    bound = _maximum(maximum)
    exact_size = None if expected_size is None else _maximum(expected_size)
    if exact_size is not None and exact_size > bound:
        raise ImmutableJsonStoreError("immutable_json.maximum")
    regular_observed = False
    try:
        before = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
            raise ImmutableJsonStoreError("immutable_json.file")
        if exact_size is not None and before.st_size != exact_size:
            raise ImmutableJsonStoreError("immutable_json.mismatch")
        if before.st_size > bound:
            raise ImmutableJsonStoreError("immutable_json.file")
        regular_observed = True
        descriptor = os.open(
            name,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0),
            dir_fd=parent,
        )
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode) or _stable_file_fields(
                opened
            ) != _stable_file_fields(before):
                raise ImmutableJsonStoreError("immutable_json.file")
            chunks: list[bytes] = []
            remaining = bound + 1
            while remaining:
                chunk = os.read(descriptor, remaining)
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            opened_after = os.fstat(descriptor)
        finally:
            os.close(descriptor)
        payload = b"".join(chunks)
        after = os.stat(name, dir_fd=parent, follow_symlinks=False)
        if (
            stat.S_ISLNK(after.st_mode)
            or _stable_file_fields(opened_after) != _stable_file_fields(opened)
            or _stable_file_fields(after) != _stable_file_fields(before)
            or len(payload) != before.st_size
        ):
            raise ImmutableJsonStoreError("immutable_json.file")
        return payload, stat.S_IMODE(opened.st_mode)
    except ImmutableJsonStoreError:
        raise
    except OSError as error:
        code = "immutable_json.read" if regular_observed else "immutable_json.file"
        raise ImmutableJsonStoreError(code) from error


def load_immutable_bytes(
    root: str | Path,
    *parts: str | PurePath,
    maximum: int,
    executable: bool | None = None,
    expected_size: int | None = None,
) -> bytes:
    """Load one bounded regular file through anchored non-symlink directories."""

    if executable is not None and type(executable) is not bool:
        raise ImmutableJsonStoreError("immutable_json.mode")
    with _anchored_parent(root, parts, create=False) as (_path, parent, name):
        payload, mode = _read_bounded_regular(
            parent,
            name,
            maximum=maximum,
            expected_size=expected_size,
        )
    if executable is not None and bool(mode & 0o111) is not executable:
        raise ImmutableJsonStoreError("immutable_json.mode")
    return payload


def load_immutable_json(
    root: str | Path,
    *parts: str | PurePath,
    maximum: int,
) -> object:
    """Load an exact canonical JSON record through anchored directories."""

    try:
        payload = load_immutable_bytes(root, *parts, maximum=maximum)
        value = json.loads(payload)
        if canonical_json_bytes(value) + b"\n" != payload:
            raise ImmutableJsonStoreError("immutable_json.canonical")
        return value
    except ImmutableJsonStoreError:
        raise
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ImmutableJsonStoreError("immutable_json.load") from error


def _write_all(descriptor: int, payload: bytes) -> None:
    offset = 0
    while offset < len(payload):
        written = os.write(descriptor, payload[offset:])
        if written < 1:
            raise ImmutableJsonStoreError("immutable_json.publish")
        offset += written


def _publish_immutable_payload(
    root: str | Path,
    parts: Sequence[str | PurePath],
    *,
    payload: bytes,
    maximum: int,
    mode: int,
) -> Path:
    bound = _maximum(maximum)
    if (
        type(payload) is not bytes
        or len(payload) > bound
        or mode not in {0o600, 0o644, 0o755}
    ):
        raise ImmutableJsonStoreError("immutable_json.maximum")
    try:
        with _anchored_parent(root, parts, create=True) as (path, parent, name):
            try:
                existing_stat = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                if stat.S_ISLNK(existing_stat.st_mode) or not stat.S_ISREG(
                    existing_stat.st_mode
                ):
                    raise ImmutableJsonStoreError("immutable_json.file")
                existing, existing_mode = _read_bounded_regular(
                    parent, name, maximum=bound
                )
                if existing != payload or stat.S_IMODE(existing_mode) != mode:
                    raise ImmutableJsonStoreError("immutable_json.collision")
                _sync_publication_directories(parent)
                return path
            temporary_name: str | None = None
            try:
                for _attempt in range(16):
                    candidate = f".{name}.{secrets.token_hex(16)}.tmp"
                    try:
                        descriptor = os.open(
                            candidate,
                            os.O_WRONLY
                            | os.O_CREAT
                            | os.O_EXCL
                            | getattr(os, "O_NOFOLLOW", 0),
                            0o600,
                            dir_fd=parent,
                        )
                    except FileExistsError:
                        continue
                    temporary_name = candidate
                    break
                else:
                    raise ImmutableJsonStoreError("immutable_json.publish")
                try:
                    _write_all(descriptor, payload)
                    os.fchmod(descriptor, mode)
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
                try:
                    os.link(
                        temporary_name,
                        name,
                        src_dir_fd=parent,
                        dst_dir_fd=parent,
                        follow_symlinks=False,
                    )
                except FileExistsError:
                    existing, existing_mode = _read_bounded_regular(
                        parent, name, maximum=bound
                    )
                    if existing != payload or stat.S_IMODE(existing_mode) != mode:
                        raise ImmutableJsonStoreError("immutable_json.collision")
                _sync_publication_directories(parent)
                return path
            finally:
                if temporary_name is not None:
                    try:
                        os.unlink(temporary_name, dir_fd=parent)
                    except FileNotFoundError:
                        pass
                    else:
                        os.fsync(parent)
    except ImmutableJsonStoreError:
        raise
    except OSError as error:
        raise ImmutableJsonStoreError("immutable_json.publish") from error


def publish_immutable_bytes(
    root: str | Path,
    *parts: str | PurePath,
    payload: bytes,
    maximum: int,
    executable: bool = False,
    private: bool = False,
) -> Path:
    """Publish one exact regular file without replacement and fsync its parent."""

    if (
        type(executable) is not bool
        or type(private) is not bool
        or (executable and private)
    ):
        raise ImmutableJsonStoreError("immutable_json.mode")
    return _publish_immutable_payload(
        root,
        parts,
        payload=payload,
        maximum=maximum,
        mode=0o755 if executable else 0o600 if private else 0o644,
    )


def publish_immutable_json(
    root: str | Path,
    *parts: str | PurePath,
    value: Mapping[str, object],
    maximum: int,
    private: bool = False,
) -> Path:
    """Publish canonical JSON without replacement through anchored directories."""

    if type(private) is not bool:
        raise ImmutableJsonStoreError("immutable_json.mode")
    try:
        payload = canonical_json_bytes(value) + b"\n"
    except (TypeError, ValueError) as error:
        raise ImmutableJsonStoreError("immutable_json.canonical") from error
    return _publish_immutable_payload(
        root,
        parts,
        payload=payload,
        maximum=maximum,
        mode=0o600 if private else 0o644,
    )


def _snapshot_directory(
    descriptor: int,
    prefix: tuple[str, ...],
    *,
    rejected_names: frozenset[str],
    maximum_files: int,
    maximum_total_bytes: int,
    files: list[ImmutableTreeFile],
    total: list[int],
) -> None:
    opened_before = os.fstat(descriptor)
    try:
        names = sorted(os.listdir(descriptor))
        for name in names:
            if name in rejected_names:
                raise ImmutableJsonStoreError("immutable_json.rejected_name")
            before = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            if stat.S_ISLNK(before.st_mode):
                raise ImmutableJsonStoreError("immutable_json.symlink")
            if stat.S_ISDIR(before.st_mode):
                child, _created = _open_directory_at(descriptor, name, create=False)
                try:
                    _snapshot_directory(
                        child,
                        (*prefix, name),
                        rejected_names=rejected_names,
                        maximum_files=maximum_files,
                        maximum_total_bytes=maximum_total_bytes,
                        files=files,
                        total=total,
                    )
                finally:
                    os.close(child)
                after = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
                if not _same_entry(before, after):
                    raise ImmutableJsonStoreError("immutable_json.path")
                continue
            if not stat.S_ISREG(before.st_mode):
                raise ImmutableJsonStoreError("immutable_json.file_type")
            remaining = maximum_total_bytes - total[0]
            if len(files) >= maximum_files or remaining < 0:
                raise ImmutableJsonStoreError("immutable_json.limit")
            payload, mode = _read_bounded_regular(descriptor, name, maximum=remaining)
            total[0] += len(payload)
            files.append(
                ImmutableTreeFile(
                    PurePosixPath(*prefix, name).as_posix(),
                    payload,
                    bool(mode & 0o111),
                )
            )
        opened_after = os.fstat(descriptor)
        if (
            _stable_file_fields(opened_after) != _stable_file_fields(opened_before)
            or sorted(os.listdir(descriptor)) != names
        ):
            raise ImmutableJsonStoreError("immutable_json.path")
    except ImmutableJsonStoreError:
        raise
    except OSError as error:
        raise ImmutableJsonStoreError("immutable_json.path") from error


def snapshot_immutable_tree(
    root: str | Path,
    *,
    rejected_names: Sequence[str] = (),
    maximum_files: int,
    maximum_total_bytes: int,
) -> tuple[ImmutableTreeFile, ...]:
    """Snapshot a bounded regular-file tree through anchored directory handles."""

    file_bound = _maximum(maximum_files, minimum=1)
    byte_bound = _maximum(maximum_total_bytes)
    supplied_rejections = tuple(rejected_names)
    if any(
        type(name) is not str
        or not name
        or PurePath(name).name != name
        or name in {".", ".."}
        for name in supplied_rejections
    ):
        raise ImmutableJsonStoreError("immutable_json.rejected_name")
    files: list[ImmutableTreeFile] = []
    total = [0]
    _path, descriptor = _open_root(root, create=False)
    try:
        _snapshot_directory(
            descriptor,
            (),
            rejected_names=frozenset(supplied_rejections),
            maximum_files=file_bound,
            maximum_total_bytes=byte_bound,
            files=files,
            total=total,
        )
    finally:
        os.close(descriptor)
    return tuple(files)


__all__ = [
    "ImmutableJsonStoreError",
    "ImmutableTreeFile",
    "load_immutable_bytes",
    "load_immutable_json",
    "publish_immutable_bytes",
    "publish_immutable_json",
    "snapshot_immutable_tree",
]
