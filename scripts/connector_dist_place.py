"""Place the connector installer on a box (CONN-11b, task 6373).

The command reads a pin file and checks it against the brand of the box.
It then writes the installer into the dest folder as tally-bridge-setup.exe,
or as the name that --name gives.

  --pin <file>         the pin file of the box (deploy/<box>/connector_dist.json)
  --box-brand <brand>  the brand of the box. Default: env BRAND, else metorite
  --dest <dir>         the folder that must already exist
  --name <file name>   tally-bridge-setup.exe (default) or tally-bridge-setup.pkg
  --source <file>      a local file. Without it, the command downloads asset_url

The command refuses with exit 1, and writes nothing, when:
  the pin brand is not the box brand, the link URL is not the brand host,
  the pin state is unpublished or asset_url or sha256 is null,
  the SHA-256 of the bytes is not the pin value, or the dest folder is missing.
It writes a temp name first, then renames it. It uses the standard library only.
Fence: tests/unit/test_connector_dist_brand.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import connector_dist

FINAL_NAME = "tally-bridge-setup.exe"
ALLOWED_NAMES = (FINAL_NAME, "tally-bridge-setup.pkg")


class Refused(Exception):
    pass


MAX_BYTES = 512 * 1024 * 1024


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    """Refuse a redirect to a URL that is not https."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise Refused(f"The redirect {newurl} is not https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _read_bytes(pin: dict, source: str | None) -> bytes:
    if source:
        return Path(source).read_bytes()
    url = pin["asset_url"]
    if not str(url).startswith("https://"):
        raise Refused(f"The asset URL {url} is not https")
    size = pin.get("size")
    cap = size if isinstance(size, int) and 0 < size <= MAX_BYTES else MAX_BYTES
    opener = urllib.request.build_opener(_HttpsOnly)
    with opener.open(url, timeout=120) as resp:
        data = resp.read(cap + 1)
    if len(data) > cap:
        raise Refused(f"The download is larger than {cap} bytes")
    if isinstance(size, int) and len(data) != size:
        raise Refused(f"The download has {len(data)} bytes, the pin says {size}")
    return data


def place(pin_path: str, box_brand: str, dest: str, source: str | None = None,
          name: str = FINAL_NAME) -> Path:
    if name not in ALLOWED_NAMES:
        raise Refused(f"The file name {name} is not allowed")
    pin = json.loads(Path(pin_path).read_text(encoding="utf-8"))
    if pin.get("brand") != box_brand:
        raise Refused(f"The pin brand {pin.get('brand')} is not the box brand {box_brand}")
    want = connector_dist.link_url(box_brand)
    if pin.get("link_url") != want:
        raise Refused(f"The link URL {pin.get('link_url')} is not {want}")
    if pin.get("state") == "unpublished" or not pin.get("asset_url") or not pin.get("sha256"):
        raise Refused("The pin is unpublished: asset_url or sha256 is empty")
    dest_dir = Path(dest)
    if not dest_dir.is_dir():
        raise Refused(f"The dest folder {dest} does not exist")
    data = _read_bytes(pin, source)
    got = hashlib.sha256(data).hexdigest()
    if got != str(pin["sha256"]).lower():
        raise Refused(f"The SHA-256 {got} is not the pin value {pin['sha256']}")
    fd, tmp = tempfile.mkstemp(prefix=".tally-bridge-", suffix=".part", dir=dest_dir)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        final = dest_dir / name
        os.replace(tmp, final)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return final


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pin", required=True)
    ap.add_argument("--box-brand", default=os.environ.get("BRAND") or "metorite")
    ap.add_argument("--dest", required=True)
    ap.add_argument("--name", default=FINAL_NAME)
    ap.add_argument("--source")
    a = ap.parse_args(argv)
    try:
        final = place(a.pin, a.box_brand or "metorite", a.dest, a.source, a.name)
    except (Refused, SystemExit, OSError, KeyError, ValueError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    print(f"placed {final}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
