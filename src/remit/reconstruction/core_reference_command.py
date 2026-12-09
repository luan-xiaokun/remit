"""Start, reopen and serve short source-only reference notes without model calls."""

import argparse
import json
from pathlib import Path

from remit.reconstruction.core_reference import (
    KINDS,
    export_core_reference,
    read_core_reference,
    start_core_reference,
)
from remit.reconstruction.files import publish_document
from remit.reconstruction.records import CurationError


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Short, independent human reference annotation"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("start", "show", "serve", "export"):
        sub = commands.add_parser(command)
        sub.add_argument("name")
        sub.add_argument(
            "--workspaces-dir",
            type=Path,
            default=Path("outputs/core-reference-annotations"),
        )
        if command == "start":
            sub.add_argument("--package", type=Path, required=True)
            sub.add_argument("--annotator", required=True)
        if command == "serve":
            sub.add_argument("--annotator", required=True)
            sub.add_argument("--port", type=int, default=8769)
        if command == "export":
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            result = start_core_reference(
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
                        "retained_files": result["workspace"]["source_set"][
                            "retained_paths"
                        ],
                    },
                    ensure_ascii=False,
                )
            )
        elif args.command == "show":
            result = read_core_reference(args.workspaces_dir, args.name)
            print(
                json.dumps(
                    {
                        "name": args.name,
                        "objects": {
                            kind: sum(
                                e["active"] and e["kind"] == kind
                                for e in result["entries"]
                            )
                            for kind in KINDS
                        },
                        "unexamined_pairs": len(result["pair_status"]["unexamined"]),
                        "needs_recheck": result["pair_status"]["stale"]
                        + result["stale_probes"],
                        "draft_items": result["draft_items"],
                    },
                    ensure_ascii=False,
                )
            )
        elif args.command == "export":
            publish_document(
                args.output, export_core_reference(args.workspaces_dir, args.name)
            )
            print(json.dumps({"exported": True, "adjudicated_gold": False}))
        else:
            from remit.reconstruction.core_reference_web import CoreReferenceServer

            with CoreReferenceServer(
                args.workspaces_dir, args.name, reviewer=args.annotator, port=args.port
            ) as server:
                print(
                    f"独立标注：{server.origin}/#token={server.access_token}",
                    flush=True,
                )
                print(
                    "仅本机访问；请勿分享访问令牌。Ctrl+C 停止，记录仍保留。",
                    flush=True,
                )
                server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (CurationError, OSError, ValueError):
        parser.exit(2, "core_reference.operation_failed_reload_before_retry\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
