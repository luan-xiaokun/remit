"""Local-only paths and portable tracked guidance."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]

PROTECTED_PATHS = (
    "AGENTS.md",
    ".scratch/example/spec.md",
    "docs/design/example.md",
    "data/skill-benchmark/example",
    "data/legacy/example",
    "eval/cases/example",
    "eval/gold/example",
    "eval/manifests/example",
    "eval/results/example",
    "eval/legacy/example",
    "outputs/example-runs/example-01/run.json",
    "config/example.local.yaml",
)

PROTECTED_PREFIXES = (
    ".scratch/",
    "docs/design/",
    "data/skill-benchmark/",
    "data/legacy/",
    "eval/cases/",
    "eval/gold/",
    "eval/manifests/",
    "eval/results/",
    "eval/legacy/",
    "outputs/",
)

TRACKED_PROTECTED_PREFIXES = tuple(
    prefix for prefix in PROTECTED_PREFIXES if prefix != "docs/design/"
)

PORTABLE_TEXT_PATHS = (
    "README.md",
    "experiments/README.md",
)

HOST_SPECIFIC_ABSOLUTE_PATH = re.compile(
    r"(?:[A-Za-z]:\\\\|/(?:home|Users|private/var)/)"
)


def _check_ignore(path: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "check-ignore", "--quiet", "--", path],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("relative_path", PROTECTED_PATHS)
def test_local_only_path_families_are_ignored(relative_path: str) -> None:
    result = _check_ignore(relative_path)

    assert result.returncode == 0, (
        f"expected {relative_path!r} to be ignored; "
        f"git check-ignore exited {result.returncode}: {result.stderr}"
    )


def test_tracked_files_do_not_include_protected_local_assets() -> None:
    tracked = subprocess.run(
        ["git", "ls-files"],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    protected = [
        path
        for path in tracked
        if path == "AGENTS.md"
        or path.startswith(TRACKED_PROTECTED_PREFIXES)
        or (path.startswith("config/") and path.endswith(".local.yaml"))
    ]
    assert not protected


def test_portable_tracked_guidance_excludes_host_specific_absolute_paths() -> None:
    for relative_path in PORTABLE_TEXT_PATHS:
        content = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")
        assert HOST_SPECIFIC_ABSOLUTE_PATH.search(content) is None, relative_path
