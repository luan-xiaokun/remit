"""Separate source-only browser entry over the shared local HTTP/form surface."""

from remit.reconstruction.records import CurationError
from remit.reconstruction.reference_annotation import (
    annotation_packets,
    apply_annotation_packet,
    export_annotation,
)
from remit.reconstruction.review_web import ReviewServer


class ReferenceAnnotationServer(ReviewServer):
    """One source-only annotator workspace; no assisted-run lookup or mode switching."""

    mode = "reference-annotation"

    def load_packets(self):
        packets = annotation_packets(self.runs_root, self.run_name)
        if any(p["annotator"] != self.reviewer for p in packets.values()):
            raise CurationError("annotation.reviewer_binding")
        return packets

    def submit_packet(self, packet, human_confirmed):
        return apply_annotation_packet(
            self.runs_root,
            self.run_name,
            packet=packet,
            human_confirmed=human_confirmed,
        )

    def export(self):
        self.record_activity("annotation-export-requested", {})
        return export_annotation(self.runs_root, self.run_name)


__all__ = ["ReferenceAnnotationServer"]
