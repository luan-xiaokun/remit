"""Minimal source/short-form UI over the existing loopback-only HTTP transport."""

from pathlib import Path

from remit.reconstruction.core_reference import (
    KINDS,
    apply_core_reference,
    core_reference_source,
    export_core_reference,
    read_core_reference,
)
from remit.reconstruction.records import CurationError, closed
from remit.reconstruction.review_web import ReviewServer


class CoreReferenceServer(ReviewServer):
    mode = "core-reference"
    asset_directory = Path(__file__).parent / "core_reference_assets"
    assets = {
        **ReviewServer.assets,
        "/handbook.html": ("handbook.html", "text/html"),
        "/handbook-en.html": ("handbook-en.html", "text/html"),
        "/handbook.css": ("handbook.css", "text/css"),
    }

    def _refresh_pages(self):
        self.document = read_core_reference(self.runs_root, self.run_name)
        if self.document["workspace"]["annotator"] != self.reviewer:
            raise CurationError("core_reference.annotator")

    def review(self, kind, *, loaded=False):
        if kind not in KINDS:
            raise CurationError("core_reference.kind")
        self._refresh_pages()
        return {"mode": self.mode, "document": self.document}

    def source(self, kind, path):
        if kind not in KINDS:
            raise CurationError("core_reference.kind")
        return core_reference_source(self.runs_root, self.run_name, path)

    def action(self, body):
        closed(body, {"basis", "kind", "action", "human_confirmed"})
        if body["human_confirmed"] is not True:
            raise CurationError("core_reference.human_confirmation_required")
        if type(body["kind"]) is not str or body["kind"] not in KINDS:
            raise CurationError("core_reference.kind")
        document = apply_core_reference(
            self.runs_root,
            self.run_name,
            annotator=self.reviewer,
            basis=body["basis"],
            action=body["action"],
        )
        self.document = document
        return {"mode": self.mode, "document": document}

    def export(self):
        return export_core_reference(self.runs_root, self.run_name)


__all__ = ["CoreReferenceServer"]
