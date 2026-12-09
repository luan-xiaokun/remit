"""Guided review page: the ordinary review web plus the automatic result's suggestions.

Adds to remit.reconstruction.review_web, without changing it:
  GET  /api/suggestions     the suggestions file (src/remit/guided_review/suggestions.py) and the field
                            judgments recorded so far;
  POST /api/field-judgment  one reviewer judgment on one rule-set field:
                            {"interaction": revision id, "field": field path,
                             "verdict": "ok" | "wrong", "value": correct value or "", "note": ""}.
Judgments are append-only documents under <run>/field-judgments/; the latest per
(interaction, field) counts. src/remit/guided_review/export.py applies them to the exported specification.
Usage: python -m remit.guided_review.review <name> --runs-dir D --reviewer R --suggestions F [--port P]
"""

import argparse
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from remit.reconstruction.files import publish_document
from remit.reconstruction.records import CurationError
from remit.reconstruction.review_web import ReviewHandler, ReviewServer

FOLDER = "field-judgments"

# Values a reviewer may give when marking a rule-set field wrong ("" = the model's
# reading before the rule). "false" on a material origin: the material is not sent out.
PERFORMERS = ["agent", "user", "invoked_tool", "external_party", "unknown"]
EFFECTS = ["retrieval", "external_state_change", "acquisition"]
PINNING = ["exact", "range", "none"]
ORIGINS = [
    "package_constant",
    "local_environment_or_configuration",
    "local_file",
    "user_content",
    "agent_generated",
    "prior_external_response",
    "unknown",
    "false",
]


def allowed_values(field):
    if field == "operation.performed_by":
        return PERFORMERS
    if field == "effect_class":
        return EFFECTS
    if field == "acquisition_pinning":
        return PINNING
    if field.startswith("materials/"):
        return ORIGINS
    return []


def judgments(run_dir):
    folder = Path(run_dir) / FOLDER
    latest = {}
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        doc = json.loads(path.read_text())
        latest[f"{doc['interaction']}|{doc['field']}"] = doc
    return latest


class GuidedReviewServer(ReviewServer):
    def __init__(self, runs_root, run_name, *, reviewer, suggestions, port=0):
        self.suggestions = json.loads(Path(suggestions).read_text())
        super().__init__(runs_root, run_name, reviewer=reviewer, port=port)

    def suggestion_page(self):
        return {
            **self.suggestions,
            "judgments": judgments(self.runs_root / self.run_name),
            "allowed": {
                "performer": PERFORMERS,
                "effect": EFFECTS,
                "pinning": PINNING,
                "origin": ORIGINS,
            },
        }

    def judge_field(self, body):
        if set(body) != {"interaction", "field", "verdict", "value", "note"} or body[
            "verdict"
        ] not in ("ok", "wrong"):
            raise CurationError("guided_review.field_judgment")
        rows = self.suggestions["fields"].get(body["interaction"], [])
        if not any(r["field"] == body["field"] for r in rows):
            raise CurationError("guided_review.field_unknown")
        if body["verdict"] == "wrong" and body["value"] not in (
            "",
            *allowed_values(body["field"]),
        ):
            raise CurationError("guided_review.field_value")
        folder = self.runs_root / self.run_name / FOLDER
        count = len(list(folder.glob("*.json"))) if folder.exists() else 0
        doc = {
            "schema": "field-judgment/1",
            "reviewer": self.reviewer,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            **{k: str(v) for k, v in body.items()},
        }
        publish_document(folder / f"{count + 1:06}.json", doc)
        self.record_activity(
            "field-judged", {k: doc[k] for k in ("interaction", "field", "verdict")}
        )
        return self.suggestion_page()


class GuidedReviewHandler(ReviewHandler):
    def _extra(self, write):
        server = self.server
        if self.headers.get("Host") != server.origin.removeprefix("http://"):
            return self._reply(403, {"error": "web.host"})
        if not secrets.compare_digest(
            self.headers.get("X-Review-Token", "").encode("utf-8"),
            server.access_token.encode("ascii"),
        ):
            return self._reply(403, {"error": "web.access"})
        if write and self.headers.get("Origin") != server.origin:
            return self._reply(403, {"error": "web.origin"})
        try:
            with server.review_lock:
                if write:
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 100_000:
                        return self._reply(413, {"error": "web.request_size"})
                    result = server.judge_field(json.loads(self.rfile.read(size)))
                else:
                    result = server.suggestion_page()
            return self._reply(200, result)
        except CurationError as error:
            return self._reply(400, {"error": str(error)})
        except (ValueError, TypeError, KeyError):
            return self._reply(400, {"error": "web.invalid_request"})

    def do_GET(self):
        if self.path == "/api/suggestions":
            return self._extra(False)
        return super().do_GET()

    def do_POST(self):
        if self.path == "/api/field-judgment":
            return self._extra(True)
        return super().do_POST()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Guided review on top of the automatic result; no model calls."
    )
    parser.add_argument("name")
    parser.add_argument("--runs-dir", type=Path, required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--suggestions", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    server = GuidedReviewServer(
        args.runs_dir,
        args.name,
        reviewer=args.reviewer,
        suggestions=args.suggestions,
        port=args.port,
    )
    server.RequestHandlerClass = GuidedReviewHandler
    print(f"Guided review: {server.origin}/#token={server.access_token}", flush=True)
    print(
        "Keep this URL private. Ctrl+C stops the server. No model calls are available.",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
