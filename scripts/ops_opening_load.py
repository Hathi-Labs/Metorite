"""Load items and opening stock of one org from a CSV file (WS-OPS OPM-1d, task 4611).

Spec: ``project-docs/specs/operations_apps.md`` §5.8. The library is
``gateway.studio.ops_opening_load``. It writes through the seams of the app,
as the member that you name, and it adds no SQL.

    uv run python scripts/ops_opening_load.py --org <org id> --member <email> \\
        --file stock.csv --dry-run
    uv run python scripts/ops_opening_load.py --org <org id> --member <email> \\
        --file stock.csv

Columns: sku, name, hsn_sac, gst_rate, unit, location, qty, rate, and an empty
batch. The rate is rupees (``--rate-in paise`` for paise). A dry run prints the
plan and writes nothing. A second real run writes nothing new.

The org must be on ``OPS_APPS_ORGS`` and ``CRM_PRODUCTS_ORGS``, or the script
refuses. OWNER-GATE: a real run against the pilot org on production needs the
owner. Exit codes: 0 done, 1 refused, 2 bad arguments.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--org", required=True, help="the organization id")
    ap.add_argument("--member", required=True, help="the email of the acting member")
    ap.add_argument("--file", required=True, help="the CSV file")
    ap.add_argument("--dry-run", action="store_true", help="list the plan and write nothing")
    ap.add_argument("--rate-in", choices=("rupees", "paise"), default="rupees")
    args = ap.parse_args(argv)

    from gateway.studio import ops_opening_load as loader

    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Cannot read the file: {type(exc).__name__}")
        return 2
    try:
        loader.check_flags(args.org)
        rows = loader.parse(text, rate_in=args.rate_in)
        plan = asyncio.run(loader.load(args.org, args.member, rows, dry_run=args.dry_run))
    except loader.LoadRefused as exc:
        print(f"REFUSED {exc}")
        return 1
    print(json.dumps({"dry_run": plan.dry, "new": plan.written(), "products": plan.products,
                      "facets": plan.facets, "locations": plan.locations,
                      "openings": plan.openings, "postings": plan.postings}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
