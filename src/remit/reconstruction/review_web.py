"""Loopback-only assisted review Adapter over the existing run curation interface."""

import json
import secrets
import threading
from copy import deepcopy
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from remit.reconstruction.file_basis import read_sources_at
from remit.reconstruction.files import publish_document
from remit.reconstruction.records import CurationError, closed, text
from remit.reconstruction.review_citations import candidate_citations
from remit.reconstruction.run_curation import (
    apply_run_review_packet,
    build_run_review_packet,
    build_run_review_packets,
)
from remit.storage.serialization import canonical_json_bytes, canonical_sha256

KINDS = frozenset({"interaction", "authorization", "relationship"})
MAX_REQUEST_BYTES = 4_000_000
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/relationship_overview.js": ("relationship_overview.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


def _json_members(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CurationError("web.duplicate_json_member")
        result[key] = value
    return result


class ReviewServer(ThreadingHTTPServer):
    """One explicitly selected run; possession of a local token is not user authentication."""

    daemon_threads = True
    mode = "assisted-review"
    asset_directory = Path(__file__).parent / "review_assets"
    assets = ASSETS

    def load_packets(self):
        return build_run_review_packets(self.runs_root, self.run_name)

    def submit_packet(self, packet, human_confirmed):
        return apply_run_review_packet(
            self.runs_root,
            self.run_name,
            packet=packet,
            human_confirmed=human_confirmed,
            include_updated_packet=True,
        )

    def export(self):
        raise CurationError("web.reference_export_unavailable")

    def __init__(self, runs_root, run_name, *, reviewer, port=0):
        text(reviewer, 120)
        self.runs_root = Path(runs_root).resolve(strict=True)
        self.run_name, self.reviewer = run_name, reviewer
        self.access_token = secrets.token_urlsafe(32)
        self.packets = {}
        self.pages = {}
        self._refresh_pages()
        self.activity = []
        self.activity_session = secrets.token_hex(12)
        self.review_lock = threading.RLock()
        super().__init__(("127.0.0.1", port), ReviewHandler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def record_activity(self, event, details):
        """Independent instrument log; no click or timestamp confers review authority."""
        record = {
            "schema": "local-review-activity/1",
            "event": event,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "reviewer": self.reviewer,
            "run_name": self.run_name,
            "session": self.activity_session,
            "details": details,
        }
        path = (
            self.runs_root
            / self.run_name
            / "review-web"
            / self.activity_session
            / f"{len(self.activity) + 1:06}.json"
        )
        publish_document(path, record)
        self.activity.append(record)

    def _refresh_pages(self, kind=None, committed_packet=None):
        # Retain a loaded document, never a cross-request verification/trust flag.
        # Construct the entire replacement before publishing any of its pages.
        partial = kind is not None and self.mode == "assisted-review" and self.pages
        packets = (
            {
                kind: committed_packet
                if committed_packet is not None
                else build_run_review_packet(self.runs_root, self.run_name, kind=kind)
            }
            if partial
            else self.load_packets()
        )
        from remit.declarations.model import Declaration
        from remit.interactions.schema import Candidate

        schemas = {
            "interaction": Candidate.model_json_schema(),
            "authorization": Declaration.model_json_schema(),
            "relationship": None,
        }
        loaded_at = datetime.now(timezone.utc).isoformat()
        pages = {
            kind: {
                "mode": self.mode,
                "reviewer": self.reviewer,
                "basis": canonical_sha256(packet),
                "packet": packet,
                "form_schema": schemas[kind],
                "loaded_at": loaded_at,
            }
            for kind, packet in packets.items()
        }
        if partial:
            pages = {**self.pages, **pages}
            # An endpoint decision changes the graph's exact accepted basis.
            # Rebuild it on demand, never show its previously loaded result.
            if kind != "relationship":
                pages.pop("relationship", None)
        citations = candidate_citations(pages) if self.mode == "assisted-review" else {}
        self.pages = pages
        self.citations = citations
        self.packets = {
            kind: (page["basis"], page["packet"]) for kind, page in pages.items()
        }

    def review(self, kind, *, loaded=False):
        if kind not in KINDS:
            raise CurationError("web.review_kind")
        if not loaded or kind not in self.pages:
            self._refresh_pages(kind if loaded else None)
        if kind not in self.pages:
            raise CurationError("run.review_before_reconstruction")
        page = self.pages[kind]
        self.record_activity(
            "review-opened",
            {
                "kind": kind,
                "basis": page["basis"],
                "journal_ref": page["packet"]["basis"]["journal_ref"],
            },
        )
        return page

    def source(self, kind, path):
        if kind not in self.packets:
            self.review(kind)
        evidence = self.packets[kind][1]["evidence"]
        manifests = (
            list(evidence["source_manifests"].values())
            if kind == "relationship"
            else [evidence["source_set"]]
        )
        manifest = next(
            (m for m in manifests if path in m["retained_paths"]), manifests[0]
        )
        sources = read_sources_at(manifest, self.runs_root / self.run_name / "source")
        raw = sources.source_bytes(path)
        self.record_activity(
            "source-opened",
            {"kind": kind, "path": path, "source_set_ref": sources.source_set_id},
        )
        return {
            "path": path,
            "text": raw.decode("utf-8"),
            "citations": self.citations.get(path, []),
            "citation_basis": {
                "source_set_id": self.packets[kind][1]["basis"]["source_set_id"],
                "loaded_at": self.pages[kind]["loaded_at"] if self.pages else None,
            },
        }

    def action(self, body):
        closed(body, {"basis", "kind", "action", "human_confirmed"})
        kind = body["kind"]
        if type(kind) is not str or kind not in self.packets:
            raise CurationError("web.stale_view")
        basis, original = self.packets[kind]
        if body["basis"] != basis:
            raise CurationError("web.stale_view")
        action = deepcopy(body["action"])
        if type(action) is not dict:
            raise CurationError("web.action")
        batch = action.get("kind") == "batch-decision"
        if batch:
            closed(action, {"kind", "subjects", "decision", "reason"})
            subjects = action["subjects"]
            if (
                self.mode != "assisted-review"
                or type(subjects) is not list
                or not subjects
                or any(type(subject) is not str for subject in subjects)
                or len(set(subjects)) != len(subjects)
            ):
                raise CurationError("web.batch_selection")
            if kind == "relationship":
                outstanding = {
                    ref
                    for pair in original["view"]["worklist"]
                    for ref in pair["outstanding_revision_refs"]
                }
            else:
                # Endpoint batches cover only exact unreviewed or deferred revisions.
                outstanding = set(original["view"]["unreviewed"]) | set(
                    original["view"]["deferred"]
                )
            if not set(subjects) <= outstanding:
                raise CurationError("web.batch_selection")
            not_applicable = action["decision"] == "reject-not-applicable"
            if not_applicable and kind != "relationship":
                raise CurationError("web.batch_selection")
            actions = [
                {
                    "kind": "reject-not-applicable",
                    "subject": subject,
                    "reason": action["reason"],
                    "reviewer": self.reviewer,
                }
                if not_applicable
                else {
                    "kind": "decision",
                    "subject": subject,
                    "decision": action["decision"],
                    "reason": action["reason"],
                    "reviewer": self.reviewer,
                }
                for subject in subjects
            ]
        elif action.get("kind") == "decision" or (
            action.get("kind") == "correct-decision" and self.mode == "assisted-review"
        ):
            closed(
                action,
                {"kind", "subject", "decision", "reason"}
                | (
                    {"corrects_event_ref"}
                    if action["kind"] == "correct-decision"
                    else set()
                ),
            )
            action["reviewer"] = self.reviewer
        elif action.get("kind") == "revision" and kind != "relationship":
            closed(
                action,
                {
                    "kind",
                    "change",
                    "parents",
                    "contents",
                    "source_observations",
                    "reason",
                },
            )
            action.update(author=self.reviewer, author_kind="human")
        elif (
            action.get("kind") == "reject-not-applicable"
            and kind == "relationship"
            and self.mode == "assisted-review"
        ):
            closed(action, {"kind", "subject", "reason"})
            action["reviewer"] = self.reviewer
        elif (
            action.get("kind") == "migrate-stale"
            and kind == "relationship"
            and self.mode == "assisted-review"
        ):
            closed(action, {"kind", "reason", "accept"})
            action["reviewer"] = self.reviewer
        elif (
            action.get("kind") == "closure"
            and kind == "relationship"
            and self.mode == "assisted-review"
        ):
            # Explicit human declaration closure over an exact list of open pairs.
            closed(action, {"kind", "authorization_ref", "interaction_refs", "reason"})
            action["reviewer"] = self.reviewer
        elif action.get("kind") == "proposal" and kind == "relationship":
            closed(action, {"kind", "content", "parent_revision_ref", "reason"})
            action.update(kind="revision", author=self.reviewer, author_kind="human")
        else:
            raise CurationError("web.action")
        packet = {**original, "actions": actions if batch else [action]}
        details = {
            "kind": kind,
            "basis": basis,
            "action": action["kind"],
            "subject_revision": action.get("subject"),
            "parent_revision_refs": action.get(
                "parents",
                [action.get("parent_revision_ref")]
                if action.get("parent_revision_ref")
                else [],
            ),
            "decision": action.get("decision"),
            "change": action.get("change"),
            **({"subject_revisions": action["subjects"]} if batch else {}),
            **(
                {
                    "authorization_ref": action["authorization_ref"],
                    "interaction_refs": action["interaction_refs"],
                }
                if action["kind"] == "closure"
                else {}
            ),
        }
        self.record_activity("action-requested", details)
        try:
            result = self.submit_packet(packet, body["human_confirmed"])
        except CurationError as error:
            # A rejected action wrote nothing; the loaded pages stay valid.
            self.record_activity("action-rejected", {**details, "error": str(error)})
            raise
        except BaseException:
            self.pages = {}
            raise
        try:
            self._refresh_pages(kind, result.pop("review_packet", None))
        except BaseException:
            self.pages = {}
            raise
        current = self.packets[kind][1]
        self.record_activity(
            "action-applied",
            {**details, "result_journal_ref": current["basis"]["journal_ref"]},
        )
        return result


class ReviewHandler(BaseHTTPRequestHandler):
    """No filesystem browsing, remote binding, cookies, CORS or request/source logs."""

    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def _reply(self, status, value, content_type="application/json"):
        raw = value if type(value) is bytes else canonical_json_bytes(value)
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(raw)

    def _dispatch(self, write=False):
        server = self.server
        if any(
            len(self.headers.get_all(name, [])) > 1
            for name in (
                "Host",
                "Origin",
                "X-Review-Token",
                "Content-Length",
                "Content-Type",
            )
        ):
            return self._reply(400, {"error": "web.duplicate_header"})
        if self.headers.get("Transfer-Encoding") is not None:
            return self._reply(400, {"error": "web.request_framing"})
        if self.headers.get("Host") != server.origin.removeprefix("http://"):
            return self._reply(403, {"error": "web.host"})
        if self.headers.get("Origin") not in (None, server.origin):
            return self._reply(403, {"error": "web.origin"})
        if not write and self.path in server.assets:
            filename, content_type = server.assets[self.path]
            return self._reply(
                200,
                (server.asset_directory / filename).read_bytes(),
                content_type,
            )
        if not secrets.compare_digest(
            self.headers.get("X-Review-Token", "").encode("utf-8"),
            server.access_token.encode("ascii"),
        ):
            return self._reply(403, {"error": "web.access"})
        if write and self.headers.get("Origin") != server.origin:
            return self._reply(403, {"error": "web.origin"})
        try:
            with server.review_lock:
                url = urlsplit(self.path)
                if write and url.path == "/api/action":
                    size = self.headers.get("Content-Length", "")
                    if (
                        not size.isascii()
                        or not size.isdigit()
                        or len(size) > 8
                        or not 0 < int(size) <= MAX_REQUEST_BYTES
                    ):
                        return self._reply(413, {"error": "web.request_size"})
                    if self.headers.get("Content-Type") != "application/json":
                        return self._reply(415, {"error": "web.content_type"})
                    raw = self.rfile.read(int(size))
                    if len(raw) != int(size):
                        raise CurationError("web.incomplete_request")
                    result = server.action(
                        json.loads(raw, object_pairs_hook=_json_members)
                    )
                elif not write and url.path.startswith("/api/review/"):
                    result = server.review(url.path.removeprefix("/api/review/"))
                elif not write and url.path.startswith("/api/loaded-review/"):
                    result = server.review(
                        url.path.removeprefix("/api/loaded-review/"), loaded=True
                    )
                elif not write and url.path == "/api/source":
                    query = parse_qs(url.query, strict_parsing=True)
                    if set(query) != {"kind", "path"} or any(
                        len(v) != 1 for v in query.values()
                    ):
                        raise CurationError("web.source_query")
                    result = server.source(query["kind"][0], query["path"][0])
                elif not write and url.path == "/api/activity":
                    result = {"events": server.activity}
                elif not write and url.path == "/api/export":
                    result = server.export()
                else:
                    return self._reply(404, {"error": "web.not_found"})
                self._reply(200, result)
        except CurationError as error:
            self._reply(
                409 if "stale" in str(error) or "busy" in str(error) else 400,
                {"error": str(error)},
            )
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            self._reply(400, {"error": "web.invalid_request"})
        except OSError:
            self._reply(500, {"error": "web.io_failure_reload_before_retry"})

    def do_GET(self):
        self._dispatch()

    def do_POST(self):
        self._dispatch(write=True)


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(
        description="Local assisted review; no model calls or automatic admission."
    )
    parser.add_argument("name", help="Existing named run")
    parser.add_argument("--runs-dir", type=Path, required=True)
    parser.add_argument(
        "--reviewer",
        required=True,
        help="Recorded human reviewer label, not authenticated identity",
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    try:
        with ReviewServer(
            args.runs_dir, args.name, reviewer=args.reviewer, port=args.port
        ) as server:
            print(
                f"Local assisted review: {server.origin}/#token={server.access_token}",
                flush=True,
            )
            print(
                "Keep this URL private. Ctrl+C stops the server. No model calls are available.",
                flush=True,
            )
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (CurationError, OSError, ValueError):
        parser.exit(2, "review_web.start_failed\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
