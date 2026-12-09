"""Checked local locators: retained sources, native blobs and curation contexts."""

from remit.reconstruction.curation import read_context
from remit.reconstruction.files import load_document
from remit.reconstruction.records import CurationError
from remit.reconstruction.sources import read_sources, relative_path
from remit.storage.immutable_json_store import load_immutable_bytes


def read_sources_at(document, root):
    paths = document["retained_paths"]
    if type(paths) is not list or not paths or len(paths) > 10000:
        raise CurationError("sources.retained")
    retained = {
        relative_path(p): load_immutable_bytes(
            root, relative_path(p), maximum=2_000_000
        )
        for p in paths
    }
    return read_sources(document, retained_sources=retained)


def read_native_blobs(kind, native_input, root):
    if kind != "interaction":
        return {}
    paths = sorted({e["native_path"] for e in native_input["evidence"]})
    if paths and root is None:
        raise CurationError("curation.native_root_required")
    return {
        relative_path(p): load_immutable_bytes(
            root, relative_path(p), maximum=32_000_000
        )
        for p in paths
    }


def read_curation_file_basis(*, context, source_root, native_root=None):
    """Replay native candidate construction against exactly retained source/evidence bytes."""
    doc = load_document(context)
    return read_context(
        doc,
        sources=read_sources_at(doc["source_set"], source_root),
        native_blobs=read_native_blobs(doc["kind"], doc["native_input"], native_root),
    )


__all__ = [
    "read_sources_at",
    "read_native_blobs",
    "read_curation_file_basis",
]
