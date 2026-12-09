"""Named-run entry point: ``python -m remit.reconstruction run ...``.

The run commands (start, status, resume, review-packet, apply-review, export)
and ``python -m remit`` are the entry points of the current pipeline.
"""

from __future__ import annotations

import sys

USAGE = (
    "usage: python -m remit.reconstruction run "
    "{start,status,resume,review-packet,apply-review,export} ..."
)


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else list(argv)
    if not arguments or arguments[0] != "run":
        print(USAGE, file=sys.stderr)
        return 2
    from remit.reconstruction.orchestration_command import main as run_main

    return run_main(arguments[1:])


if __name__ == "__main__":
    raise SystemExit(main())
