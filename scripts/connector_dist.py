"""The brand link URL and the dist record of a connector build (CONN-11a, task 6372).

The installer workflow calls this file. It has three commands:

  link-url <brand>       prints https:// plus the mcp_host of the brand
  dist-json <options>    writes a dist record next to a build
  pin <options>          writes a pin file from a dist record (CONN-11b, task 6373)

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

BRAND_PY = (
    Path(__file__).resolve().parents[1] / "packages" / "acb_common" / "acb_common" / "brand.py"
)


PIN_DIR = Path(__file__).resolve().parents[1] / "deploy"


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


#: The file ending of each artifact. A pin holds one of them.
ARTIFACTS = {"windows": ".exe", "macos": ".pkg"}


def refuse_reused_version(
    brand: str, version: str, sha256: str, pin_file: Path, artifact: str = "windows"
) -> None:
    """A published version names one file. Refuse the version of *pin_file*
    when the SHA-256 is another one (task 6758). It compares only the kind of
    file that the pin holds: a .pkg never has the SHA-256 of the .exe."""
    pinned = json.loads(pin_file.read_text(encoding="utf-8"))
    if (
        pinned.get("brand") == brand
        and pinned.get("state") == "published"
        and pinned.get("version") == version
        and str(pinned.get("asset_url")).lower().endswith(ARTIFACTS[artifact])
        and str(pinned.get("sha256")).lower() != sha256.lower()
    ):
        raise SystemExit(
            f"Version {version} of brand {brand} is published with another SHA-256. "
            "Raise __version__ in tally_bridge/__init__.py."
        )


def pin(record_path: str, asset_url: str, pin_file: str) -> None:
    """Write the pin file of a box from a dist record. It never guesses."""
    record = json.loads(Path(record_path).read_text(encoding="utf-8"))
    path = Path(pin_file)
    pinned = json.loads(path.read_text(encoding="utf-8"))
    if record.get("brand") != pinned.get("brand"):
        raise SystemExit(
            f"The record brand {record.get('brand')} is not the pin brand {pinned.get('brand')}"
        )
    want = link_url(pinned["brand"])
    if record.get("link_url") != want or pinned.get("link_url") != want:
        raise SystemExit(f"The link URL is not {want} for brand {pinned['brand']}")
    if not asset_url.startswith("https://"):
        raise SystemExit("The asset URL must start with https://")
    refuse_reused_version(pinned["brand"], record["version"], record["sha256"], path)
    pinned["state"] = "published"
    pinned["version"] = record["version"]
    pinned["asset_url"] = asset_url
    pinned["sha256"] = record["sha256"]
    pinned["size"] = record["size"]
    path.write_text(json.dumps(pinned, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    one = sub.add_parser("link-url")
    one.add_argument("brand")
    rec = sub.add_parser("dist-json")
    rec.add_argument("--brand", required=True)
    # The default is the kind that the pins hold today, so it refuses the most.
    rec.add_argument("--artifact", choices=sorted(ARTIFACTS), default="windows")
    rec.add_argument("--link-url", required=True)
    rec.add_argument("--version", required=True)
    rec.add_argument("--sha256", required=True)
    rec.add_argument("--size", required=True, type=int)
    rec.add_argument("--commit", required=True)
    rec.add_argument("--run-id", required=True)
    rec.add_argument("--out", required=True)
    pn = sub.add_parser("pin")
    pn.add_argument("--record", required=True)
    pn.add_argument("--asset-url", required=True)
    pn.add_argument("--pin-file", required=True)
    args = parser.parse_args(argv)
    if args.cmd == "link-url":
        print(link_url(args.brand))
        return 0
    if args.cmd == "pin":
        pin(args.record, args.asset_url, args.pin_file)
        return 0
    # The record must agree with the brand table, or the run fails.
    want = link_url(args.brand)
    if args.link_url != want:
        raise SystemExit(f"The link URL {args.link_url} is not {want} for brand {args.brand}")
    for pin_file in sorted(PIN_DIR.glob("*/connector_dist.json")):
        refuse_reused_version(args.brand, args.version, args.sha256, pin_file, args.artifact)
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
