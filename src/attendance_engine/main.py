"""CLI: python -m attendance_engine --data DIR --commands FILE --out DIR [--asof YYYY-MM-DD] (§16).

Exit code 0 even when commands are rejected; non-zero only for unreadable input files.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from attendance_engine.domain.errors import InputFileError
from attendance_engine.runner import run_all


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="attendance_engine")
    ap.add_argument("--data", required=True)
    ap.add_argument("--commands", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--asof", type=date.fromisoformat, default=None,
                    help="override the asof of every report command")
    a = ap.parse_args(argv)
    try:
        res = run_all(a.data, a.commands, a.out, a.asof)
    except InputFileError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"wrote {len(res.outputs)} report(s); {len(res.rejections)} rejection/skip line(s) in {a.out}/rejections.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
