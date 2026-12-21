"""Our own street map and the boundary files (STU-MAPS MAPS-1a D6, task 6249).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1a D6, D8, D9 and
D10. Runbook: ``docs/street_map.md``.

**The file.** ``MAPS_PMTILES_PATH`` names one PMTiles v3 file (the setting
``maps_pmtiles_path``). This module opens it once, read only, on the first
tile that a route asks for, and keeps it open until :func:`reset`. A new file
on the box takes effect at the next start of the gateway. The reader is the
``pmtiles`` package of Protomaps. It keeps the header and the root directory in
memory, and :data:`LEAF_CACHE` leaf directories in an LRU. The full file has
about 4.7 million entries, so it cannot keep each directory.

**The answers.** :func:`read_tile` gives the plain bytes of one tile, or None
for a tile that the file does not hold. It unzips a gzip tile, so a fetch and
the lane of a screen frame get the same bytes. The unzip stops at
:data:`TILE_MAX_BYTES`, so a tile can never grow past the cap in memory.

* No setting, no file, an empty file, or a file that is not PMTiles v3 raises
  :class:`StreetMapMissing`. One log line names the cause, once for each cause.
* A leaf directory that is cut or broken (a partial copy, a full disk) raises
  :class:`StreetMapMissing` too. The reader keeps that leaf as bad for
  :data:`BAD_LEAF_SECONDS`, so a flood of tiles does not parse it again.
* A tile past the cap raises :class:`TileTooLarge`.
* A leaf parse spends one unit of the leaf budget of ``process_cap``, charged
  to the org of the request that missed the LRU. One lock for each leaf joins
  the concurrent misses of it, so one parse serves them all and spends one unit.
  A spent budget raises :class:`LeafBudgetSpent` (MAPS-CAP, task 6292).
* :func:`etag_matches` reads ``If-None-Match``. A match gives a tile with
  ``not_modified``, and the route answers 304 with no read of the tile.

**The grammar (D9).** :func:`tile_request` reads ``z``, ``x`` and ``y`` as plain
decimal integers with no sign and no leading zero. ``z`` is at most
:data:`TILE_MAX_ZOOM`, and ``x`` and ``y`` are less than ``2**z``.
:data:`BOUNDARY_FILES` maps each of the 4 boundary names to its file, so a
name never goes into a path.

**The start (D6).** :func:`start` writes one log line with the path, the size
and the sha256 of the file, in a thread of its own. So the start of the gateway
does not wait for a read of 4 GB, and the ``ETag`` does not use the sha256. It
is the deploy evidence of 11c (11c done-when 6).

No function here calls another host, opens a database session or writes a
file.

Fences: ``tests/unit/test_maps_routes.py``, and ``tests/unit/test_maps_process_cap.py``
for the leaf budget, the share of an org and the lock for each leaf.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import hashlib
import mmap
import os
import re
import threading
import time
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.studio_limits import LIMITS
from pmtiles.tile import (
    Compression,
    TileType,
    deserialize_directory,
    deserialize_header,
    find_tile,
    zxy_to_tileid,
)

from gateway.maps import process_cap

__all__ = [
    "BAD_LEAF_SECONDS",
    "BOUNDARY_FILES",
    "LEAF_CACHE",
    "MISSING",
    "TILE_MAX_BYTES",
    "TILE_MAX_ZOOM",
    "TOO_LARGE",
    "Boundary",
    "LeafBudgetSpent",
    "StreetMap",
    "StreetMapMissing",
    "Tile",
    "TileTooLarge",
    "etag_matches",
    "read_boundary",
    "read_tile",
    "reset",
    "start",
    "tile_request",
]

_log = get_logger("gateway.maps.street_map")

#: The highest zoom of a tile request. The twin of ``TILE_MAX_ZOOM`` in
#: ``workbench/control_plane/src/lib/maps/requests.ts`` and of ``MAX_ZOOM`` in
#: ``scripts/maps-street-map.mjs`` (D8). ``test_maps_routes.py`` holds all three equal.
TILE_MAX_ZOOM = 15

#: The plain bytes of one tile, at most (512 KiB). The value is the twin of
#: ``map_tile_bytes`` in ``STUDIO_LIMITS.browser``.
TILE_MAX_BYTES: int = LIMITS["browser"]["map_tile_bytes"]

#: The leaf directories that stay in memory. Measured on 2026-12-13: a leaf of the
#: build holds 4,096 entries, about 12 KB of gzip, 704 KB as Python objects, and
#: 7.8 ms of CPU to parse. The full file has about 1,160 leaves (817 MB as
#: objects), so the cache cannot hold each one. 64 leaves are about 45 MB. A view
#: at zoom 15 needs 1 to 3 leaves, because the tile ids follow a Hilbert curve, so
#: 64 leaves hold the views of about 20 to 30 places at once.
LEAF_CACHE = 64

#: How long a leaf that does not read stays bad, in seconds. Within that time
#: each tile under it gets 503 with no new parse.
BAD_LEAF_SECONDS = 60.0

#: The errors of a leaf that is cut or broken: a short gzip (``EOFError``), a
#: bad gzip (``gzip.BadGzipFile`` is an ``OSError``), and a bad varint.
_LEAF_ERRORS = (EOFError, OSError, zlib.error, ValueError, IndexError)

#: The error codes of D10.
MISSING = "street_map_missing"
TOO_LARGE = "tile_too_large"

_DATA = Path(__file__).resolve().parent / "data"

#: The 4 boundary files, by name (11c, and the districts of MAPS-1b-ii) (D9). A name outside this map gets 400
#: ``bad_map_request``, so no name goes into a path.
BOUNDARY_FILES: MappingProxyType[str, Path] = MappingProxyType({
    "india-outline": _DATA / "india-outline.geojson",
    "india-states": _DATA / "india-states.geojson",
    "india-districts": _DATA / "india-districts.geojson",
    "countries": _DATA / "countries.geojson",
})

#: The content type of each tile type of the PMTiles header.
_CONTENT_TYPES: MappingProxyType[TileType, str] = MappingProxyType({
    TileType.MVT: "application/vnd.mapbox-vector-tile",
    TileType.PNG: "image/png",
    TileType.JPEG: "image/jpeg",
    TileType.WEBP: "image/webp",
    TileType.AVIF: "image/avif",
})

#: One part of a tile request: ``0``, or a digit 1 to 9 and at most 4 more digits.
_PART = re.compile(r"0|[1-9][0-9]{0,4}")

#: The size of one read of the sha256 at the start.
_HASH_CHUNK = 8 * 1024 * 1024

#: The deepest directory of a PMTiles v3 file (the root and 3 leaf levels).
_MAX_DEPTH = 4

#: The org that a leaf parse is charged to (MAPS-CAP). ``_leaf_entries`` sets it
#: around the call of the LRU, so the org never becomes a key of the LRU.
_CHARGE: contextvars.ContextVar[str | None] = contextvars.ContextVar("street_map_charge", default=None)


class StreetMapMissing(RuntimeError):
    """The street map file cannot serve: no setting, no file, or not PMTiles v3."""


class LeafBudgetSpent(RuntimeError):
    """The leaf parses of this second are spent (MAPS-CAP): the budget of the
    process (``kind`` ``leaf``) or the share of the org (``kind`` ``leaf_share``). No
    leaf was parsed, and the leaf is not marked bad. The route answers 429."""

    def __init__(self, retry_after: int, kind: str = process_cap.REFUSED_LEAF) -> None:
        super().__init__("the leaf budget is spent")
        self.retry_after = retry_after
        self.kind = kind


class TileTooLarge(RuntimeError):
    """The plain bytes of a tile pass :data:`TILE_MAX_BYTES`."""


@dataclass(frozen=True, slots=True)
class Tile:
    """The plain bytes of one tile, its content type and the ``ETag`` of the file.
    ``not_modified`` is true when ``If-None-Match`` holds that ``ETag``, and then
    ``data`` is empty."""

    data: bytes
    content_type: str
    etag: str
    not_modified: bool = False


class _LeafLock:
    """The lock of one leaf, and the count of the callers that hold or wait for it."""

    __slots__ = ("lock", "users")

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.users = 0


@dataclass(frozen=True, slots=True)
class Boundary:
    """The bytes of one boundary file and their ``ETag``."""

    data: bytes
    etag: str


def etag_matches(header: str | None, etag: str) -> bool:
    """True when an ``If-None-Match`` header holds *etag* (a weak compare, as
    RFC 9110 asks for ``If-None-Match``), or holds ``*``."""
    if not header:
        return False
    for part in header.split(","):
        tag = part.strip()
        if tag == "*":
            return True
        if tag.startswith("W/"):
            tag = tag[2:]
        if tag == etag:
            return True
    return False


def tile_request(z: str, x: str, y: str) -> tuple[int, int, int] | None:
    """The tile of three path parts, or None for any part outside the grammar of D9.

    A part is a plain decimal integer: no sign, no exponent, no space and no
    leading zero. So ``01``, ``-1``, ``1e3``, ``+1`` and ``..`` all give None."""
    parts = (z, x, y)
    if not all(isinstance(p, str) and _PART.fullmatch(p) for p in parts):
        return None
    zi, xi, yi = (int(p) for p in parts)
    if zi > TILE_MAX_ZOOM:
        return None
    side = 1 << zi
    return (zi, xi, yi) if xi < side and yi < side else None


class StreetMap:
    """One open PMTiles v3 file, read only.

    The header and the root directory stay in memory. Leaf directories go
    through an LRU of :data:`LEAF_CACHE`. The bytes come from a read-only
    ``mmap``, so many threads may read at once."""

    def __init__(self, path: Path) -> None:
        self.path = path
        handle = open(path, "rb")  # noqa: SIM115 - closed by close() or below
        try:
            stat = os.fstat(handle.fileno())
            if stat.st_size < 127:
                raise StreetMapMissing("the file is shorter than a PMTiles header")
            view = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        except BaseException:
            handle.close()
            raise
        self._handle = handle
        self._view = view
        try:
            head = bytes(view[0:127])
            header = deserialize_header(head)
            if header["internal_compression"] is not Compression.GZIP:
                raise StreetMapMissing("the directories are not gzip")
            if header["tile_compression"] not in (Compression.GZIP, Compression.NONE):
                raise StreetMapMissing("the tiles are not gzip and not plain")
            root_raw = bytes(view[header["root_offset"]:header["root_offset"] + header["root_length"]])
            self._root = deserialize_directory(root_raw)
        except StreetMapMissing:
            self.close()
            raise
        except Exception as exc:  # a bad magic, a bad version or a broken root
            self.close()
            raise StreetMapMissing(f"the file is not PMTiles v3 ({type(exc).__name__})") from None
        self.size = stat.st_size
        self.max_zoom: int = header["max_zoom"]
        self._gzip = header["tile_compression"] is Compression.GZIP
        self._leaf_base: int = header["leaf_directory_offset"]
        self._data_base: int = header["tile_data_offset"]
        self.content_type = _CONTENT_TYPES.get(header["tile_type"], "application/octet-stream")
        digest = hashlib.blake2b(digest_size=16, person=b"street-map-etag")
        digest.update(f"{stat.st_size}:{stat.st_mtime_ns}:".encode())
        digest.update(head)
        digest.update(root_raw)
        self.etag = f'"sm-{digest.hexdigest()}"'
        self._leaf = functools.lru_cache(maxsize=LEAF_CACHE)(self._read_leaf)
        self._bad_leaves: dict[tuple[int, int], float] = {}
        self._leaf_locks: dict[tuple[int, int], _LeafLock] = {}
        self._leaf_locks_guard = threading.Lock()

    def _read_leaf(self, offset: int, length: int) -> list[Any]:
        # Only a miss of the LRU runs this, under the lock of the leaf. A raise
        # is never cached by the LRU. The org comes from _CHARGE, not a key.
        wait, kind = process_cap.take_leaf(_CHARGE.get())
        if wait:
            raise LeafBudgetSpent(wait, kind)
        return deserialize_directory(bytes(self._view[offset:offset + length]))

    @contextlib.contextmanager
    def _leaf_lock(self, key: tuple[int, int]) -> Iterator[None]:
        """Hold the lock of one leaf. The map holds a lock only while a caller
        holds or waits for it, so it never grows past the threads that read."""
        with self._leaf_locks_guard:
            held = self._leaf_locks.get(key)
            if held is None:
                held = self._leaf_locks[key] = _LeafLock()
            held.users += 1
        try:
            with held.lock:
                yield
        finally:
            with self._leaf_locks_guard:
                held.users -= 1
                if not held.users:
                    del self._leaf_locks[key]

    def _raise_if_bad(self, key: tuple[int, int]) -> None:
        until = self._bad_leaves.get(key)
        if until is not None:
            if time.monotonic() < until:
                raise StreetMapMissing("a leaf directory does not read")
            self._bad_leaves.pop(key, None)

    def _leaf_entries(self, offset: int, length: int, org: str | None = None) -> list[Any]:
        """One leaf directory, through the LRU. A leaf that does not read raises
        :class:`StreetMapMissing`, and stays bad for :data:`BAD_LEAF_SECONDS`.
        The LRU keeps no failure, so the reader keeps it here.

        One lock for each leaf joins the concurrent callers of it (MAPS-CAP fix
        round 1). The first caller of a cold leaf parses it, and spends one unit
        of the leaf budget for its own *org*. Each caller after it reads the LRU
        and spends nothing. A caller that finds the leaf still cold, because the
        caller before it was refused, asks the budget for its own org. So one
        org never passes its refusal to another. A spent budget raises
        :class:`LeafBudgetSpent`, marks nothing bad, and the LRU keeps no raise."""
        key = (offset, length)
        self._raise_if_bad(key)
        with self._leaf_lock(key):
            self._raise_if_bad(key)  # a caller before this one found the leaf broken
            token = _CHARGE.set(org)
            try:
                return self._leaf(offset, length)
            except _LEAF_ERRORS:
                self._bad_leaves[key] = time.monotonic() + BAD_LEAF_SECONDS
                raise StreetMapMissing("a leaf directory does not read") from None
            finally:
                _CHARGE.reset(token)

    def get(self, z: int, x: int, y: int, org: str | None = None) -> bytes | None:
        """The plain bytes of one tile, or None when the file does not hold it.
        A leaf parse is charged to *org*, the org of the request.

        Raises :class:`TileTooLarge` past the cap, and :class:`StreetMapMissing`
        for a tile that does not unzip."""
        tile_id = zxy_to_tileid(z, x, y)
        entries = self._root
        for _ in range(_MAX_DEPTH):
            entry = find_tile(entries, tile_id)
            if entry is None:
                return None
            if entry.run_length == 0:
                entries = self._leaf_entries(self._leaf_base + entry.offset, entry.length, org)
                continue
            start = self._data_base + entry.offset
            return self._plain(self._view[start:start + entry.length])
        return None

    def _plain(self, raw: bytes) -> bytes:
        if not self._gzip:
            if len(raw) > TILE_MAX_BYTES:
                raise TileTooLarge(len(raw))
            return bytes(raw)
        unzip = zlib.decompressobj(wbits=31)
        try:
            out = unzip.decompress(raw, TILE_MAX_BYTES + 1)
        except zlib.error:
            raise StreetMapMissing("a tile does not unzip") from None
        if len(out) > TILE_MAX_BYTES:
            raise TileTooLarge(len(out))
        if not unzip.eof:
            raise StreetMapMissing("a tile does not unzip")
        return out

    def close(self) -> None:
        """Close the map and the file. Windows keeps a mapped file open until then."""
        view = getattr(self, "_view", None)
        if view is not None:
            view.close()
        self._handle.close()


_lock = threading.Lock()
_state: dict[str, Any] = {"map": None, "logged": None}
_boundaries: dict[str, Boundary] = {}


def _configured_path() -> str:
    return str(getattr(get_settings(), "maps_pmtiles_path", "") or "").strip()


def _log_missing(path: str, cause: str) -> None:
    """One log line for each cause, so a flood of tiles writes one line."""
    if _state["logged"] == (path, cause):
        return
    _state["logged"] = (path, cause)
    _log.warning("maps.street_map.missing", path=path or None, cause=cause)


def _open() -> StreetMap:
    with _lock:
        found = _state["map"]
        if found is not None:
            return found
        path = _configured_path()
        if not path:
            _log_missing("", "MAPS_PMTILES_PATH is empty")
            raise StreetMapMissing("MAPS_PMTILES_PATH is empty")
        try:
            found = StreetMap(Path(path))
        except StreetMapMissing as exc:
            _log_missing(path, str(exc))
            raise
        except OSError as exc:
            _log_missing(path, type(exc).__name__)
            raise StreetMapMissing(type(exc).__name__) from None
        _state["map"] = found
        _state["logged"] = None
        return found


def _read_tile(z: int, x: int, y: int, if_none_match: str | None = None,
               org: str | None = None) -> Tile | None:
    street_map = _open()
    if etag_matches(if_none_match, street_map.etag):
        # The browser holds this tile of this file. The same file gives the same bytes.
        return Tile(b"", street_map.content_type, street_map.etag, not_modified=True)
    try:
        data = street_map.get(z, x, y, org)
    except StreetMapMissing as exc:  # a tile that does not unzip, or a broken leaf
        _log_missing(str(street_map.path), str(exc))
        raise
    return None if data is None else Tile(data, street_map.content_type, street_map.etag)


async def read_tile(z: int, x: int, y: int, if_none_match: str | None = None,
                    org: str | None = None) -> Tile | None:
    """The tile at ``z/x/y`` in a worker thread, or None when the file does not
    hold it. The caller checks the flag and :func:`tile_request` first. With an
    ``If-None-Match`` that holds the ``ETag`` of the file, the tile has
    ``not_modified`` and no bytes. A leaf parse is charged to *org*, the org of
    the session (MAPS-CAP)."""
    return await asyncio.to_thread(_read_tile, z, x, y, if_none_match, org)


def _read_boundary(name: str) -> Boundary:
    found = _boundaries.get(name)
    if found is None:
        data = BOUNDARY_FILES[name].read_bytes()
        found = Boundary(data, f'"bd-{hashlib.sha256(data).hexdigest()[:32]}"')
        _boundaries[name] = found
    return found


async def read_boundary(name: str) -> Boundary:
    """One built boundary file, from ``data/``. A name outside
    :data:`BOUNDARY_FILES` raises ``KeyError``, so the caller checks it first."""
    if name not in BOUNDARY_FILES:
        raise KeyError(name)
    return await asyncio.to_thread(_read_boundary, name)


def reset() -> None:
    """Close the open file and forget each cache. Tests call it, and so may a stop."""
    with _lock:
        found = _state["map"]
        _state["map"] = None
        _state["logged"] = None
        _boundaries.clear()
    if found is not None:
        found.close()


def _sha256_line(path: str) -> None:
    if not path:
        _log.info("maps.street_map.file", path=None, state="unset")
        return
    try:
        size = os.stat(path).st_size
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(_HASH_CHUNK), b""):
                digest.update(chunk)
    except OSError as exc:
        _log.warning("maps.street_map.file", path=path, state="missing", error=type(exc).__name__)
        return
    _log.info("maps.street_map.file", path=path, state="present", size=size, sha256=digest.hexdigest())


def start() -> threading.Thread:
    """Write the one log line of the street map file in a daemon thread (D6).

    The lifespan of the gateway calls it with no condition. A daemon thread
    never holds a stop of the gateway, and the line comes when the read ends."""
    worker = threading.Thread(target=_sha256_line, args=(_configured_path(),),
                              name="street-map-sha256", daemon=True)
    worker.start()
    return worker
