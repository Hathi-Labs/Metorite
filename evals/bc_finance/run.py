"""The Business Central finance eval: ``python -m evals.bc_finance.run`` (task 7229).

Two modes. The README of this folder says how to run them.

``--scripted`` calls no model and no network. It asks each question with the
best use of the tools, and shows what the TOOLS can answer. CI runs it.

``--live`` asks a real model through the local Router. It is manual and it
spends money. ``--budget-usd`` caps the spend.

The exit code is 0 when each question passes, 1 when one fails.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from evals.bc_finance import day as d
from evals.bc_finance.questions import questions
from evals.bc_finance.reader import NOT_RUN, Reader, Result, read_question
from evals.bc_finance.server import bc_server

EXIT_PASS, EXIT_FAIL = 0, 1
PASSING = ("PASS", "PART")


async def scripted(ids: set[str] | None = None) -> list[Result]:
    day = d.build()
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        return [
            await read_question(reader, q) for q in questions(day) if not ids or q.id in ids
        ]


def table(results: list[Result]) -> str:
    lines = ["| question | result | why |", "|---|---|---|"]
    lines += [f"| {r.id} | {r.verdict} | {r.note.replace('|', '/')} |" for r in results]
    passed = sum(r.verdict in PASSING for r in results)
    lines.append(f"\n{passed} of {len(results)} pass.")
    skipped = [r.id for r in results if r.verdict == NOT_RUN]
    if skipped:
        lines.append(f"THE RUN IS NOT WHOLE. Not run: {', '.join(skipped)}.")
    return "\n".join(lines)

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--scripted", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--cases", default="", help="ids, with a comma between them")
    parser.add_argument("--tier", default="tier-balanced")
    parser.add_argument("--budget-usd", type=float, default=0.50)
    parser.add_argument("--no-answer-rules", action="store_true",
                        help="leave CONNECTOR_ANSWER_RULES_ORGS off, to compare")
    args = parser.parse_args(argv)
    ids = {c.strip() for c in args.cases.split(",") if c.strip()} or None
    if args.scripted:
        results = asyncio.run(scripted(ids))
    else:
        from evals.bc_finance.live import live

        results = asyncio.run(live(ids, tier=args.tier, budget_usd=args.budget_usd,
                                   rules=not args.no_answer_rules))
    print(table(results))
    return EXIT_PASS if all(r.verdict in PASSING for r in results) else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
