"""Append-only attempt directories shared by the local orchestration stages."""

from remit.reconstruction.records import CurationError


def attempts(directory):
    paths = sorted(directory.glob("attempt-*"))
    if [p.name for p in paths] != [f"attempt-{i:03}" for i in range(1, len(paths) + 1)]:
        raise CurationError("run.attempt_sequence")
    if any(p.is_symlink() or not p.is_dir() for p in paths):
        raise CurationError("run.attempt_path")
    return paths


def next_attempt(directory):
    paths = attempts(directory)
    if len(paths) >= 999:  # three-digit attempt names keep their sort order
        raise CurationError("run.attempt_limit")
    return directory / f"attempt-{len(paths) + 1:03}"


def latest_attempt(directory):
    paths = attempts(directory)
    return paths[-1] if paths else directory / "attempt-001"
