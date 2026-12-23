"""Place the street map file on an Aroh VM (task 6441).

  python3 -I scripts/street_map_place.py <pin> <target>

The pin is deploy/gcp/street_map.json. The target is the path that the gateway
reads (MAPS_PMTILES_PATH), /opt/aroh/shared/maps/street_map.pmtiles on the VM.
deploy/gcp/deploy.sh step 6b runs it as acb. Runbook: docs/street_map.md, "Aroh".

What it does:
  - The pin says `unpublished`: it prints a skip line and exits 3.
  - The target holds the file of the pin: it prints `kept` and exits 0. A
    stamp beside the target (<target>.stamp) records the sha256, the size, the
    inode and the mtime of the file. When the stamp matches, the command
    reads no byte of the file. With no stamp, or an old one, it hashes the file
    once, and writes the stamp when the hash matches.
  - Else it downloads each part of the pin into ONE file <target>.part. It
    checks the sha256 of each part and of the whole file. Then it syncs the
    file, moves it over the target with os.replace, and writes the stamp.

It never writes into the live target. The gateway reads the file through mmap,
so a write in place gives the gateway a SIGBUS. A failure deletes <target>.part
and leaves the target as it was.

The pin is checked strictly: each URL is the exact GitHub release asset of the
build (URL_PREFIX), each sha256 is 64 hex, the part sizes add up to the size,
and each part is less than 2 GiB. A redirect may go only to https on a host of
REDIRECT_HOSTS.

Exit codes: 0 placed or kept, 3 unpublished, 4 the pin or the target is not
valid, 1 any other failure (the download, a hash, the disk, a lock).
The one stdout line starts with AROH-STREET-MAP. The reason of a failure goes
to stderr. No line holds a secret.

It uses the standard library only. Fence: tests/unit/test_aroh_street_map.py.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import signal
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

URL_PREFIX = "https://github.com/Hathi-Labs/Metorite/releases/download/"
PART_FILE = "street_map.pmtiles.part{n}"
#: GitHub answers a release asset with a redirect to one of these hosts.
REDIRECT_HOSTS = frozenset({
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})
GIB = 1024 ** 3
#: A part is less than 2 GiB, the limit of one GitHub release asset.
MAX_PART = 2 * GIB - 1
#: The whole file, at most. The build of 2026-12-12 is about 4.0 GB.
MAX_TOTAL = 16 * GIB
#: The free disk that must stay after the file is in place. release_dir.sh refuses a new
#: release folder with less than 6 GB free on the same disk, so keep that floor plus 1 GiB.
MARGIN = 7 * GIB
CHUNK = 1024 * 1024
#: The seconds that one socket read may wait.
TIMEOUT = 60
#: The tries of one part. A network error tries again, a wrong hash does not.
ATTEMPTS = 3
#: The seconds that the whole placement may take.
DEADLINE = 1800

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_UNPUBLISHED = 3
EXIT_INVALID = 4

_BUILD = re.compile(r"[0-9]{8}")
_SHA = re.compile(r"[0-9a-f]{64}")


class Invalid(Exception):
    """The pin or the target is not valid. Nothing is read or written."""


class Failed(Exception):
    """The placement failed. The target stays as it was."""


class _Network(Exception):
    """A network error on one try of a part. The part may try again."""


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_pin(pin: object) -> dict | None:
    """The checked pin, or None when it says unpublished. Raises Invalid."""
    if not isinstance(pin, dict):
        raise Invalid("the pin is not a JSON object")
    state = pin.get("state")
    if state == "unpublished":
        return None
    if state != "published":
        raise Invalid(f"the pin state {state!r} is not published or unpublished")
    build = pin.get("build")
    if not isinstance(build, str) or not _BUILD.fullmatch(build):
        raise Invalid("the pin build is not 8 digits")
    size = pin.get("size")
    if not _int(size) or not 0 < size <= MAX_TOTAL:
        raise Invalid("the pin size is not a whole number from 1 to 16 GiB")
    sha = pin.get("sha256")
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise Invalid("the pin sha256 is not 64 lower-case hex digits")
    parts = pin.get("parts")
    if not isinstance(parts, list) or not parts:
        raise Invalid("a published pin needs at least one part")
    total = 0
    for n, part in enumerate(parts, start=1):
        if not isinstance(part, dict) or set(part) != {"url", "size", "sha256"}:
            raise Invalid(f"part {n} must hold url, size and sha256, and nothing more")
        want = f"{URL_PREFIX}street-map-{build}/{PART_FILE.format(n=n)}"
        if part["url"] != want:
            raise Invalid(f"part {n}: the URL is not {want}")
        psize = part["size"]
        if not _int(psize) or not 0 < psize <= MAX_PART:
            raise Invalid(f"part {n}: the size is not from 1 byte to less than 2 GiB")
        if not isinstance(part["sha256"], str) or not _SHA.fullmatch(part["sha256"]):
            raise Invalid(f"part {n}: the sha256 is not 64 lower-case hex digits")
        total += psize
    if total != size:
        raise Invalid(f"the parts hold {total} bytes, and the pin size is {size}")
    return pin


def check_target(target: str) -> Path:
    path = Path(target)
    if not path.is_absolute() or path.suffix != ".pmtiles":
        raise Invalid("the target must be an absolute path that ends in .pmtiles")
    parent = path.parent
    if parent.is_symlink() or not parent.is_dir():
        raise Invalid(f"the folder {parent} is missing, or it is a symlink")
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise Invalid(f"the target {path} is a symlink or not a plain file")
    return path


def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "") in REDIRECT_HOSTS


class _AllowListRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to https on a host of REDIRECT_HOSTS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise Failed(f"a redirect goes to a host that is not allowed: {urlsplit(newurl).hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(url: str, timeout: float):
    """Open one URL. The tests replace this function."""
    opener = urllib.request.build_opener(_AllowListRedirect)
    return opener.open(urllib.request.Request(url, headers={"User-Agent": "aroh-street-map"}),
                       timeout=timeout)


# ── The stamp ───────────────────────────────────────────────────────────────

def _stamp_path(target: Path) -> Path:
    return target.with_name(target.name + ".stamp")


def _stamp_of(target: Path, sha: str, size: int, build: str) -> dict:
    st = os.stat(target)
    return {"sha256": sha, "size": size, "build": build, "ino": st.st_ino, "mtime_ns": st.st_mtime_ns}


def _write_stamp(target: Path, stamp: dict) -> None:
    path = _stamp_path(target)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(stamp, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _read_stamp(target: Path) -> dict | None:
    try:
        data = json.loads(_stamp_path(target).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8 * CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def keep_if_same(target: Path, pin: dict) -> bool:
    """True when the target holds the file of the pin, and the stamp says so."""
    if not target.is_file():
        return False
    st = os.stat(target)
    if st.st_size != pin["size"]:
        return False
    stamp = _read_stamp(target)
    want = {"sha256": pin["sha256"], "size": pin["size"], "ino": st.st_ino, "mtime_ns": st.st_mtime_ns}
    if stamp is not None and all(stamp.get(k) == v for k, v in want.items()):
        return True
    # No stamp, or an old one: hash the file once.
    if _hash_file(target) != pin["sha256"]:
        return False
    _write_stamp(target, _stamp_of(target, pin["sha256"], pin["size"], pin["build"]))
    return True


# ── The download ────────────────────────────────────────────────────────────

def _fetch_part(fh, url: str, size: int, part_hash, whole, deadline: float) -> None:
    """Stream one try of a part into fh. Raises _Network for an error that may
    pass on a new try, and Failed for any other."""
    try:
        resp = _open_url(url, TIMEOUT)
    except Failed:
        raise
    except urllib.error.HTTPError as exc:
        if 500 <= exc.code < 600 or exc.code == 429:
            raise _Network(f"HTTP {exc.code}") from None
        raise Failed(f"{url} answers HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        raise _Network(type(exc).__name__) from None
    with resp:
        final = resp.geturl() if hasattr(resp, "geturl") else url
        if not _allowed(final):
            raise Failed(f"the answer came from a host that is not allowed: {urlsplit(final).hostname}")
        status = getattr(resp, "status", 200)
        if status != 200:
            raise Failed(f"{url} answers HTTP {status}, not 200")
        length = resp.headers.get("Content-Length") if getattr(resp, "headers", None) else None
        if length is not None and length.strip() != str(size):
            raise Failed(f"{url} sends {length} bytes, and the pin says {size}")
        got = 0
        while True:
            if time.monotonic() > deadline:
                raise Failed(f"the placement passed its deadline of {DEADLINE} s")
            try:
                chunk = resp.read(min(CHUNK, size + 1 - got))
            except (OSError, http.client.HTTPException) as exc:
                raise _Network(type(exc).__name__) from None
            if not chunk:
                break
            got += len(chunk)
            if got > size:
                raise Failed(f"{url} sends more than the {size} bytes of the pin")
            part_hash.update(chunk)
            whole.update(chunk)
            fh.write(chunk)
    if got != size:
        raise _Network(f"short read, {got} of {size} bytes")


def download(pin: dict, target: Path, deadline: float) -> None:
    part_path = target.with_name(target.name + ".part")
    if part_path.is_symlink() or part_path.exists():
        part_path.unlink()
    need = pin["size"] + MARGIN
    free = shutil.disk_usage(target.parent).free
    if free < need:
        raise Failed(f"the disk of {target.parent} has {free} bytes free, and the file needs {need}")
    fd = os.open(part_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    try:
        with os.fdopen(fd, "wb") as fh:
            whole = hashlib.sha256()
            for n, part in enumerate(pin["parts"], start=1):
                start = fh.tell()
                mark = whole.copy()
                for attempt in range(1, ATTEMPTS + 1):
                    part_hash = hashlib.sha256()
                    try:
                        _fetch_part(fh, part["url"], part["size"], part_hash, whole, deadline)
                        break
                    except _Network as exc:
                        fh.seek(start)
                        fh.truncate()
                        whole = mark.copy()
                        if attempt == ATTEMPTS:
                            raise Failed(f"part {n} failed {ATTEMPTS} times, last: {exc}") from None
                        print(f"part {n}, try {attempt}: {exc}. It tries again.", file=sys.stderr)
                        time.sleep(min(30, 5 * attempt))
                if part_hash.hexdigest() != part["sha256"]:
                    raise Failed(f"part {n}: the sha256 {part_hash.hexdigest()} is not the pin value")
            if whole.hexdigest() != pin["sha256"]:
                raise Failed(f"the sha256 {whole.hexdigest()} of the whole file is not the pin value")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(part_path, 0o644)
        # The old stamp goes first, so no stamp ever names a file it does not hold.
        _stamp_path(target).unlink(missing_ok=True)
        os.replace(part_path, target)
        dir_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except BaseException:
        part_path.unlink(missing_ok=True)
        raise
    _write_stamp(target, _stamp_of(target, pin["sha256"], pin["size"], pin["build"]))


def place(pin_path: str, target: str, deadline: float | None = None) -> tuple[str, Path, dict | None]:
    """Place the file of the pin. Returns the state (placed, kept or skipped),
    the target and the checked pin. Raises Invalid or Failed."""
    try:
        raw = json.loads(Path(pin_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Invalid(f"the pin {pin_path} does not read ({type(exc).__name__})") from None
    pin = check_pin(raw)
    if pin is None:
        return "skipped", Path(target), None
    path = check_target(target)
    lock_path = path.with_name(path.name + ".lock")
    with open(lock_path, "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Failed("another placement of the street map runs") from None
        if keep_if_same(path, pin):
            return "kept", path, pin
        download(pin, path, deadline if deadline is not None else time.monotonic() + DEADLINE)
        return "placed", path, pin


def _on_sigterm(signum, frame):
    raise Failed("stopped by SIGTERM")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Place the street map file of the pin (task 6441).")
    ap.add_argument("pin")
    ap.add_argument("target")
    a = ap.parse_args(argv)
    socket.setdefaulttimeout(TIMEOUT)
    # `timeout` in deploy.sh sends SIGTERM first. Turn it into Failed, so that the cleanup
    # of download() deletes the .part file (up to 4 GB) before the script exits.
    signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        state, path, pin = place(a.pin, a.target)
    except Invalid as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return EXIT_INVALID
    except (Failed, OSError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return EXIT_FAILED
    if pin is None:
        print(f"AROH-STREET-MAP state=skipped reason=unpublished path={path}")
        return EXIT_UNPUBLISHED
    print(f"AROH-STREET-MAP state={state} path={path} size={pin['size']} "
          f"sha256={pin['sha256']} build={pin['build']}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
