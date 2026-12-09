"""Local source-only reference annotation commands, separate from the normal runner."""

import argparse
import json
from pathlib import Path

from remit.reconstruction.files import publish_document
from remit.reconstruction.records import CurationError
from remit.reconstruction.reference_annotation import (
    annotation_packets,
    export_annotation,
    start_annotation,
)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Independent source-only human annotation; no model calls or automatic gold."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("start", "show", "serve", "export"):
        sub = commands.add_parser(command)
        sub.add_argument("name")
        sub.add_argument(
            "--workspaces-dir", type=Path, default=Path("outputs/reference-annotations")
        )
        if command == "start":
            sub.add_argument("--package", type=Path, required=True)
            sub.add_argument("--annotator", required=True)
        if command == "serve":
            sub.add_argument("--annotator", required=True)
            sub.add_argument("--port", type=int, default=8768)
        if command == "export":
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            result = start_annotation(
                args.package,
                root=args.workspaces_dir,
                name=args.name,
                annotator=args.annotator,
            )
            print(
                json.dumps(
                    {
                        "name": args.name,
                        "annotator": args.annotator,
                        "workspace_id": result["workspace_id"],
                        "retained_source_count": len(
                            result["source_set"]["retained_paths"]
                        ),
                        "unretained_paths": result["source_set"]["unretained_paths"],
                    },
                    sort_keys=True,
                )
            )
        elif args.command == "show":
            pages = annotation_packets(args.workspaces_dir, args.name)
            print(
                json.dumps(
                    {
                        "name": args.name,
                        "annotator": pages["interaction"]["annotator"],
                        "objects": {
                            k: {
                                "revisions": len(p["view"]["revisions"]),
                                "accepted": len(
                                    p["view"].get(
                                        "current_accepted",
                                        p["view"].get("accepted_relationships", []),
                                    )
                                ),
                            }
                            for k, p in pages.items()
                        },
                    },
                    sort_keys=True,
                )
            )
        elif args.command == "export":
            document = export_annotation(args.workspaces_dir, args.name)
            publish_document(args.output, document)
            print(
                json.dumps(
                    {"export_id": document["export_id"], "adjudicated_gold": False},
                    sort_keys=True,
                )
            )
        else:
            from remit.reconstruction.reference_web import ReferenceAnnotationServer

            with ReferenceAnnotationServer(
                args.workspaces_dir, args.name, reviewer=args.annotator, port=args.port
            ) as server:
                print(
                    f"Local reference annotation: {server.origin}/#token={server.access_token}",
                    flush=True,
                )
                print(
                    "Keep this URL private. Source-only manual workspace; no model calls. Ctrl+C stops the server.",
                    flush=True,
                )
                server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (CurationError, OSError, ValueError):
        parser.exit(2, "reference_annotation.operation_failed_reload_before_retry\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
