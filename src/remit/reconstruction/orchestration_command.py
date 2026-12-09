"""Human-readable named-run commands (`python -m remit.reconstruction run ...`)."""

import argparse
import json
import sys
from pathlib import Path

from remit.reconstruction.files import load_document, publish_document
from remit.reconstruction.orchestration import (
    export_specification,
    resume_run,
    run_status,
    start_run,
)
from remit.reconstruction.records import CurationError
from remit.reconstruction.run_curation import (
    apply_run_review_packet,
    build_run_review_packet,
)
from remit.storage.immutable_json_store import ImmutableJsonStoreError


def main(argv):
    parser = argparse.ArgumentParser(prog="reconstructed-spec run")
    commands = parser.add_subparsers(dest="command", required=True)
    for operation in (
        "start",
        "status",
        "resume",
        "review-packet",
        "apply-review",
        "export",
    ):
        command = commands.add_parser(operation)
        command.add_argument(
            "--runs-dir", type=Path, default=Path("outputs/reconstruction-runs")
        )
        command.add_argument(
            "--json",
            action="store_true",
            help="Private detailed local status; not a public evaluation export.",
        )
        if operation == "start":
            command.add_argument("package", type=Path)
            command.add_argument("--name", required=True)
            command.add_argument("--tooling", type=Path)
        else:
            command.add_argument("name")
        if operation in ("start", "resume"):
            command.add_argument("--confirm-api-call", action="store_true")
        if operation == "review-packet":
            command.add_argument(
                "--kind",
                choices=("interaction", "authorization", "relationship"),
                required=True,
            )
            command.add_argument("--output", type=Path, required=True)
        if operation == "apply-review":
            command.add_argument("--packet", type=Path, required=True)
            # Accepted for older scripts; decisions no longer need this flag.
            command.add_argument("--human-confirmed", action="store_true")
        if operation == "export":
            command.add_argument("--out", type=Path, required=True)
            command.add_argument(
                "--allow-incomplete",
                action="store_true",
                help="Export even if some declaration-interaction pairs are unreviewed.",
            )
        if operation == "resume":
            command.add_argument(
                "--recover-stage",
                choices=("interaction_reconstruction", "authorization_reconstruction"),
                help="Offline recovery of a completed endpoint whose outer receipt was not published.",
            )
            command.add_argument(
                "--retry-stage",
                choices=(
                    "static_discovery",
                    "interaction_discovery",
                    "interaction_reconstruction",
                    "authorization_reconstruction",
                    "relationship_proposal",
                ),
                help="Explicit new attempt after failure; requires --confirm-api-call.",
            )
            for kind in ("interaction", "authorization", "relationship"):
                command.add_argument(f"--{kind}-journal", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "export":
            spec = export_specification(
                args.runs_dir, args.name, allow_incomplete=args.allow_incomplete
            )
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(
                json.dumps(spec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
            )
            print(json.dumps({"run_name": args.name, "exported": str(args.out)}))
            return 0
        if args.command in ("review-packet", "apply-review"):
            if args.command == "review-packet":
                packet = build_run_review_packet(
                    args.runs_dir, args.name, kind=args.kind
                )
                publish_document(args.output, packet)
                result = {
                    "run_name": args.name,
                    "kind": args.kind,
                    "status": "review-packet-written",
                }
            else:
                result = apply_run_review_packet(
                    args.runs_dir,
                    args.name,
                    packet=load_document(args.packet),
                )
            print(json.dumps(result, sort_keys=True))
            return 0
        if args.command == "start":
            result = start_run(
                args.package,
                runs_root=args.runs_dir,
                name=args.name,
                tooling=args.tooling,
            )
            if args.confirm_api_call:
                result = resume_run(args.runs_dir, args.name, confirm_api_call=True)
        elif args.command == "resume":
            result = resume_run(
                args.runs_dir,
                args.name,
                confirm_api_call=args.confirm_api_call,
                retry_stage=args.retry_stage,
                recover_stage=args.recover_stage,
                **{
                    kind + "_journal": getattr(args, kind + "_journal")
                    for kind in ("interaction", "authorization", "relationship")
                },
            )
        else:
            result = run_status(args.runs_dir, args.name)
        if args.json:
            print(json.dumps(result, sort_keys=True, ensure_ascii=False))
        else:
            print(f"Run {result['run_name']}: {result['status']}")
            for stage, record in result["stages"].items():
                print(f"  {stage}: {record['status']}")
            for kind, files in result["review_files"].items():
                print(f"  {kind} review journal: {files['journal']}")
            if result["waiting_reviews"]:
                print(
                    "  Waiting for human review: "
                    + ", ".join(result["waiting_reviews"])
                )
            print(f"  Resume: run resume {args.name} --runs-dir {args.runs_dir}")
        return 2 if result["status"] == "failed" else 0
    except (CurationError, ImmutableJsonStoreError, OSError) as error:
        print(
            str(error) if isinstance(error, CurationError) else "run.file",
            file=sys.stderr,
        )
        return 2
