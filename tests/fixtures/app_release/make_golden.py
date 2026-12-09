"""Rebuild the golden release of ``app_store.md`` §5 (PUB-2a-3, task 5600).

Run it from the repository root, only when the golden must change:

    uv run python tests/fixtures/app_release/make_golden.py

It zips ``folder/`` with a fixed recipe, and it writes ``assets/`` and the
tree of ``source.json``. The recipe: the paths in sorted order, deflate, the
date 1980-01-01, the mode 0644 of a regular file, and no directory entry.

The signing key is a TEST key. Its seed is the SHA-256 of the text
``metorite app release golden test key``. It signs nothing real, and no
source row outside the tests holds it.

``tests/unit/test_app_release_format.py`` checks that the committed assets
are the output of this recipe for the committed folder. The producer
repository ``aroh-apps`` copies the field names of ``assets/release.json``.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

HERE = Path(__file__).resolve().parent
SLUG = "hello-visits"
VERSION = "1.0.0"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
REPOSITORY = "Hathi-Labs/aroh-apps"
SEED_TEXT = b"metorite app release golden test key"


def build_zip(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            name = path.relative_to(folder).as_posix()
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, path.read_bytes())
    return buf.getvalue()


def blob_sha1(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\x00" % len(data) + data, usedforsecurity=False).hexdigest()


def main() -> None:
    folder = HERE / "folder"
    listing = json.loads((folder / "listing.json").read_text(encoding="utf-8"))
    data = build_zip(folder)
    key = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(SEED_TEXT).digest())
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = hashlib.sha256(public).hexdigest()[:16]
    release = {
        "format": 1,
        "slug": SLUG,
        "version": VERSION,
        "zip": f"{SLUG}-{VERSION}.zip",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "kit": listing["kit"],
        "changelog": listing["changelog"],
        "licence": listing["licence"],
        "publisher": listing["publisher"],
        "repository": REPOSITORY,
        "commit": COMMIT,
        "proof": {"type": "publisher_key", "key_id": key_id},
    }
    release_bytes = (json.dumps(release, indent=2) + "\n").encode("utf-8")
    assets = HERE / "assets"
    assets.mkdir(exist_ok=True)
    (assets / f"{SLUG}-{VERSION}.zip").write_bytes(data)
    (assets / "release.json").write_bytes(release_bytes)
    signature = base64.b64encode(key.sign(release_bytes)) + b"\n"
    (assets / "release.json.sig").write_bytes(signature)
    tree = {f"apps/{SLUG}/{p.relative_to(folder).as_posix()}": blob_sha1(p.read_bytes())
            for p in sorted(folder.rglob("*")) if p.is_file()}
    tree["README.md"] = blob_sha1(b"# aroh-apps\n")
    source = {
        "tag": f"{SLUG}@{VERSION}",
        "source": {
            "repository_id": 1,
            "repository": REPOSITORY,
            "tier": "aroh",
            "publisher": "aroh",
            "proof_type": "publisher_key",
            "public_key": base64.b64encode(public).decode("ascii"),
            "app_root": "apps/{slug}",
        },
        "tree": dict(sorted(tree.items())),
    }
    (HERE / "source.json").write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
