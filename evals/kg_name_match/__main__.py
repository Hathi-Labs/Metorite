"""``python -m evals.kg_name_match --check``, or ``--picks FILE``."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from evals.kg_name_match import score as s


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.kg_name_match")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true",
                       help="check the gold set and the recorded baseline")
    group.add_argument("--picks", type=Path,
                       help="score a JSON object of set id to candidate id or null")
    args = parser.parse_args(argv)
    sets = s.load()
    found = s.problems(sets)
    if args.check:
        recorded = json.loads(s.BASELINE.read_text(encoding="utf-8"))
        now = asdict(s.score(sets, {}))
        now["wrong"] = list(now["wrong"])
        if recorded["no_pick"] != now or recorded["gold_sha256"] != s.digest():
            found.append("baseline.json does not match the gold set")
    if found:
        print("\n".join(found))
        return 1
    if args.picks:
        result = s.score(sets, json.loads(args.picks.read_text(encoding="utf-8")))
        print(json.dumps(asdict(result) | {"passes": result.passes}, indent=1))
    else:
        print(f"{len(sets)} sets, no fault")
    return 0


if __name__ == "__main__":
    sys.exit(main())
