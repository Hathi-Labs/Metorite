"""The brand link URL and the dist record of a connector build (CONN-11a, task 6372).

The installer workflow calls this file. It has two commands:

  link-url <brand>       prints https:// plus the mcp_host of the brand
  dist-json <options>    writes a dist record next to a build

The brand table is packages/acb_common/acb_common/brand.py. This file loads
that one file by path, so it needs no installed package. It uses the standard
library only. Fence: tests/unit/test_connector_dist_workflow.py.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

BRAND_PY = Path(__file__).resolve().parents[1] / "packages" / "acb_common" / "acb_common" / "brand.py"


def _brands() -> dict:
    spec = importlib.util.spec_from_file_location("_connector_dist_brand", BRAND_PY)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # A dataclass module must be in sys.modules before it runs.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.BRANDS


def link_url(brand: str) -> str:
    brands = _brands()
    if brand not in brands:
        raise SystemExit(f"Unknown brand '{brand}'. Known: {', '.join(sorted(brands))}")
    return "https://" + brands[brand].mcp_host


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("link-url")
    one.add_argument("brand")
    rec = sub.add_parser("dist-json")
    rec.add_argument("--brand", required=True)
    rec.add_argument("--link-url", required=True)
    rec.add_argument("--version", required=True)
    rec.add_argument("--sha256", required=True)
    rec.add_argument("--size", required=True, type=int)
    rec.add_argument("--commit", required=True)
    rec.add_argument("--run-id", required=True)
    rec.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.cmd == "link-url":
        print(link_url(args.brand))
        return 0
    # The record must agree with the brand table, or the run fails.
    want = link_url(args.brand)
    if args.link_url != want:
        raise SystemExit(f"The link URL {args.link_url} is not {want} for brand {args.brand}")
    record = {
        "brand": args.brand,
        "link_url": args.link_url,
        "version": args.version,
        "sha256": args.sha256,
        "size": args.size,
        "commit": args.commit,
        "run_id": args.run_id,
    }
    Path(args.out).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
