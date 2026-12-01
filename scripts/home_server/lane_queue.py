#!/usr/bin/env python3
"""LANE-LIFE-3 (task 4631): ``queue.sh add``, the ONE writer of ``~/lanes/queue.tsv``.

Spec: ``docs/home_box.md`` §3.11.5. Run it through ``queue.sh``::

    bash scripts/home_server/queue.sh add --task 4631 --tier HIGH --model opus \\
        [--lane lane-devx | --lane '*'] [--dispatched-by <run id>] --brief "<one line>"

``--brief -`` reads the brief from stdin, so a caller over ``ssh`` needs no
shell quoting. A brief longer than 300 characters, or with more than one line,
goes to ``~/lanes/briefs/<row id>.txt``, and the column holds that path.

It appends one row under ``flock ~/lanes/queue.lock``, the lock of the take
of the keeper. The row check is ``lane_keeper.row_problem``: one check for the
writer and the take. It prints the row id. lane-orch and metorite-78 call it
(decision 6, owner 2026-12-01).

Exit: 0 the row is added, 2 a bad input (nothing written), 3 the lock did not
come within 240 seconds (nothing written).
Fence: ``tests/unit/test_lane_queue.py``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import lane_keeper as lk  # noqa: E402 - the path above first

EXIT_OK, EXIT_BAD, EXIT_LOCK = 0, 2, 3
LOCK_WAIT_S = 240.0  # the take holds the lock through claude --bg (120 s)
BRIEF_FILE_MAX = 16384
# A brief file may hold a tab and a new line. Any other control character is refused.
BAD_CHARS_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def new_row_id(now: dt.datetime) -> str:
    return f"q{now.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3)}"


def add(args: argparse.Namespace, brief: str, now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now(dt.UTC)
    brief = brief.replace("\r\n", "\n").strip()
    if not brief:
        print("queue.sh add: the brief is empty", file=sys.stderr)
        return EXIT_BAD
    if BAD_CHARS_RE.search(brief) or len(brief.encode("utf-8")) > BRIEF_FILE_MAX:
        print(f"queue.sh add: the brief has a control character or is over {BRIEF_FILE_MAX} bytes",
              file=sys.stderr)
        return EXIT_BAD
    row_id = new_row_id(now)
    long_brief = len(brief) > lk.BRIEF_MAX or "\n" in brief or "\t" in brief
    brief_path = lk.LANES_DIR / "briefs" / f"{row_id}.txt"
    row = lk.QueueRow(
        row_id=row_id,
        task=args.task,
        tier=args.tier,
        model=args.model,
        lane=args.lane,
        dispatched_by=args.dispatched_by,
        added=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        brief=str(brief_path) if long_brief else brief,
    )
    why = lk.row_problem(row)
    if why:
        print(f"queue.sh add: {why}, so no row is written", file=sys.stderr)
        return EXIT_BAD
    with lk.queue_lock(lk.LANES_DIR, LOCK_WAIT_S) as got:
        if not got:
            print("queue.sh add: queue.lock did not come in 240 seconds, so no row is written",
                  file=sys.stderr)
            return EXIT_LOCK
        if long_brief:
            brief_path.parent.mkdir(parents=True, exist_ok=True)
            brief_path.write_text(brief + "\n", encoding="utf-8")
        with (lk.LANES_DIR / "queue.tsv").open("a", encoding="utf-8") as fh:
            fh.write(lk.row_line(row))
    print(row_id)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="queue.sh", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="append one row to ~/lanes/queue.tsv")
    a.add_argument("--task", required=True)
    a.add_argument("--tier", required=True)
    a.add_argument("--model", required=True)
    a.add_argument("--lane", default="*")
    a.add_argument("--dispatched-by", default="-")
    a.add_argument("--brief", required=True, help="one line, or - to read stdin")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return EXIT_OK if exc.code == 0 else EXIT_BAD
    brief = sys.stdin.read() if args.brief == "-" else args.brief
    return add(args, brief)


if __name__ == "__main__":
    sys.exit(main())
