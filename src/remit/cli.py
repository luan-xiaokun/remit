"""Run the method on a Skill package.

  remit extract PACKAGE --name N [--runs-dir D]
      start a run and extract interaction and declaration candidates (model calls).
  remit automatic N [--runs-dir D] [--automatic-dir A]
      build the automatic result on a fork of the run (model calls), and write the
      suggestions for guided review into the run.
  remit review N [--runs-dir D] [--reviewer R] [--port P]
      open the guided review page (round 1: interactions and declarations;
      round 2, after `link`: relationships and closure).
  remit link N [--runs-dir D]
      after round 1, propose relationships on the reviewed endpoints (model calls).
  remit export N --out FILE [--runs-dir D]
      the reviewed specification with the field rules and the reviewer's field
      judgments applied.
Default runs dir: outputs/reconstruction-runs; default automatic dir: <runs-dir>-automatic.
"""

import argparse
import json
import sys
from pathlib import Path

from remit.reconstruction.orchestration import resume_run, start_run


def main(argv=None):
    parser = argparse.ArgumentParser(prog="remit")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("extract", "automatic", "review", "link", "export"):
        command = commands.add_parser(name)
        command.add_argument(
            "--runs-dir", type=Path, default=Path("outputs/reconstruction-runs")
        )
        if name == "extract":
            command.add_argument("package", type=Path)
            command.add_argument("--name", required=True)
            command.add_argument("--tooling", type=Path)
        else:
            command.add_argument("name")
        if name == "automatic":
            command.add_argument("--automatic-dir", type=Path)
        if name == "review":
            command.add_argument("--reviewer", default="luanx")
            command.add_argument("--port", type=int, default=8765)
        if name == "export":
            command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "extract":
        start_run(
            args.package, runs_root=args.runs_dir, name=args.name, tooling=args.tooling
        )
        result = resume_run(args.runs_dir, args.name, confirm_api_call=True)
        print(json.dumps({"run": args.name, "status": result["status"]}))
    elif args.command == "automatic":
        from remit.automatic import build_automatic

        fork_root = args.automatic_dir or args.runs_dir.with_name(
            args.runs_dir.name + "-automatic"
        )
        print(json.dumps(build_automatic(args.runs_dir, args.name, fork_root)))
    elif args.command == "review":
        from remit.guided_review.review import main as review

        suggestions = args.runs_dir / args.name / "method" / "suggestions.json"
        if not suggestions.exists():
            raise SystemExit(f"run `automatic {args.name}` first ({suggestions})")
        return review(
            [
                args.name,
                "--runs-dir",
                str(args.runs_dir),
                "--reviewer",
                args.reviewer,
                "--port",
                str(args.port),
                "--suggestions",
                str(suggestions),
            ]
        )
    elif args.command == "link":
        result = resume_run(args.runs_dir, args.name, confirm_api_call=True)
        print(json.dumps({"run": args.name, "status": result["status"]}))
    elif args.command == "export":
        from remit.guided_review.export import export

        result = export(args.runs_dir / args.name, args.out)
        print(json.dumps({"run": args.name, "out": str(args.out), **result}))
        if result["unapplied"]:
            print(
                f"注意：{len(result['unapplied'])} 条字段判断没有落到导出的规格上"
                "（动作被拒或修改后字段不存在），见上面的 unapplied。",
                file=sys.stderr,
            )
    return 0
