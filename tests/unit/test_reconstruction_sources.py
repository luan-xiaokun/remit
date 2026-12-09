"""Common source identities through the approved binding and span interfaces."""

import hashlib
from dataclasses import replace

import pytest

from remit.reconstruction.records import CurationError
from remit.reconstruction.sources import bind_sources, read_sources


def test_different_extractor_scopes_share_package_and_artifact_identity():
    first = b"Send a report.\nAsk before sending.\n"
    second = b"helper()\n"
    inventory = [
        {
            "path": "SKILL.md",
            "sha256": hashlib.sha256(first).hexdigest(),
            "bytes": len(first),
        },
        {
            "path": "helper.py",
            "sha256": hashlib.sha256(second).hexdigest(),
            "bytes": len(second),
        },
    ]
    interaction = bind_sources(
        package_ref="synthetic-package",
        inventory=inventory,
        retained_sources={"SKILL.md": first, "helper.py": second},
    )
    authorization = bind_sources(
        package_ref="synthetic-package",
        inventory=list(reversed(inventory)),
        retained_sources={"SKILL.md": first},
    )
    assert interaction.package_id == authorization.package_id
    assert interaction.source_set_id != authorization.source_set_id
    assert interaction.span("SKILL.md", 2, 2) == authorization.span("SKILL.md", 2, 2)
    assert authorization.span("SKILL.md", 2, 2)["start_byte"] == 15
    assert authorization.to_dict()["unretained_paths"] == ["helper.py"]


@pytest.mark.parametrize(
    "path",
    [
        "/private/source",
        "../source",
        "./source",
        "x//y",
        "file:///secret",
        "C:\\private",
        "~user/file",
        " source ",
        ".",
        "",
        "x\x00y",
    ],
)
def test_source_path_rejections_do_not_echo_input(path):
    with pytest.raises(CurationError, match=r"^sources.path$"):
        bind_sources(
            package_ref="synthetic",
            inventory=[
                {"path": path, "sha256": hashlib.sha256(b"x").hexdigest(), "bytes": 1}
            ],
            retained_sources={path: b"x"},
        )


def test_source_reload_rechecks_utf8_bytes_coordinates_and_caller_isolation():
    raw = "甲\n乙\n".encode()
    inventory = [
        {
            "path": "SKILL.md",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
        }
    ]
    retained = {"SKILL.md": raw}
    sources = bind_sources(
        package_ref="synthetic", inventory=inventory, retained_sources=retained
    )
    assert sources.span("SKILL.md", 2, 2)["start_byte"] == 4
    inventory[0]["path"] = "other.md"
    retained["SKILL.md"] = b"changed"
    assert sources.source_bytes("SKILL.md") == raw
    with pytest.raises(CurationError):
        read_sources(sources.to_dict(), retained_sources=retained)
    with pytest.raises(CurationError):
        replace(sources, retained=(("SKILL.md", b"changed"),))
    for start, end in [(False, 1), (0, 1), (2, 1), (1, 3), (1, 10**10000)]:
        with pytest.raises(CurationError):
            sources.span("SKILL.md", start, end)


@pytest.mark.parametrize("retained", [None, [], {}, object()])
def test_source_reader_rejects_malformed_retained_container(retained):
    with pytest.raises(CurationError):
        read_sources({}, retained_sources=retained)
