"""STU-MAPS MAPS-1a D6, D8, D9 and D10 (task 6249) — the tile and boundary routes of ``/maps``.

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1a done-when 6 and 14.
Code: ``apps/services/gateway/gateway/routes/maps.py`` and ``gateway/maps/street_map.py``.

The routes run no SQL, so no R8 twin exists. The file is the fixture of 11c,
``tests/fixtures/maps/street_map_fixture.pmtiles`` (8 tiles, header ``max_zoom`` 12).

Mutations run on 2026-12-13, each one turned a named case red:

* ``tile`` drops its flag check -> ``test_an_org_off_both_flags_gets_the_one_404_and_no_file_opens``.
* ``tiles_on`` reads only ``MAPS_ORGS`` -> ``test_either_flag_opens_the_routes[crm]``.
* ``_PART`` takes a leading zero (``[0-9]{1,5}``) -> ``test_a_part_outside_the_grammar_gets_400_never_404``.
* ``tile`` answers the one 404 for a bad part -> ``test_a_part_outside_the_grammar_gets_400_never_404``.
* ``tile`` answers 404 for a missing tile -> ``test_a_tile_that_the_file_does_not_hold_is_204_with_no_body``.
* ``take_call`` drops ``Retry-After`` -> ``test_the_cap_of_the_member_refuses_with_a_wait``.
* ``take_call`` lets a call pass with no Redis -> ``test_a_redis_fault_fails_closed_with_503_and_no_read``.
* ``_plain`` drops the cap -> ``test_a_tile_past_the_cap_is_500_tile_too_large``.
* ``TILE_MAX_ZOOM = 16`` -> ``test_one_zoom_bound``.
* ``tile`` answers 204 when the file is missing -> ``test_no_file_is_503_street_map_missing``.
* The lifespan does not call ``start`` -> ``test_the_lifespan_starts_the_line_and_the_app_mounts_the_router``.

Fix round 1 (PR 4561), each mutation turned its case red:

* ``_leaf_entries`` drops the catch of ``_LEAF_ERRORS`` -> ``test_a_cut_or_broken_leaf_is_503_and_is_not_parsed_again``.
* ``_leaf_entries`` keeps no bad leaf -> the same case (the parse count).
* ``take_call`` drops the org window -> ``test_the_cap_of_the_org_refuses_with_a_wait``.
* ``tile`` drops the 304 branch -> ``test_a_matching_if_none_match_gets_304_and_no_read``.
"""

from __future__ import annotations

import ast
import asyncio
import gzip
import hashlib
import re
from pathlib import Path
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.studio_limits import LIMITS
from acb_common.tenant_redis import TenantRedis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.maps import process_cap, street_map
from gateway.routes import maps as maps_routes
from pmtiles.tile import (
    Compression,
    Entry,
    TileType,
    deserialize_header,
    serialize_directory,
    serialize_header,
    zxy_to_tileid,
)
from pmtiles.writer import build_roots_leaves
from redis.exceptions import ConnectionError as RedisConnectionError

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/maps/street_map_fixture.pmtiles"
CP = ROOT / "workbench/control_plane"
ORG_A = "org-a"
ORG_B = "org-b"
ANA = "ana@alpha.example"
BEN = "ben@alpha.example"
#: A tile of the fixture, and one that it does not hold (``streetMap.test.ts`` of 11c).
HELD = "/maps/tiles/0/0/0"
NOT_HELD = "/maps/tiles/3/0/0"


class _Raw:
    """An in-memory Redis with the two pipeline calls of the cap. It keeps each raw key."""

    def __init__(self, fail: bool = False) -> None:
        self.data: dict[str, int] = {}
        self.fail = fail

    def pipeline(self, transaction: bool = False) -> Any:
        owner = self

        class _P:
            def __init__(self) -> None:
                self.ops: list[tuple[str, str]] = []

            def incr(self, k: str, amount: int = 1) -> Any:
                self.ops.append(("incr", k))
                return self

            def expireat(self, k: str, when: int) -> Any:
                self.ops.append(("end", k))
                return self

            async def execute(self) -> list[Any]:
                if owner.fail:
                    raise RedisConnectionError("down")
                out: list[Any] = []
                for op, k in self.ops:
                    if op == "incr":
                        owner.data[k] = owner.data.get(k, 0) + 1
                        out.append(owner.data[k])
                    else:
                        out.append(True)
                return out

        return _P()


class _Log:
    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def info(self, event: str, **kw: Any) -> None:
        self.lines.append(("info", event, kw))

    def warning(self, event: str, **kw: Any) -> None:
        self.lines.append(("warning", event, kw))


@pytest.fixture
def raw(monkeypatch: pytest.MonkeyPatch) -> _Raw:
    store = _Raw()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(store))
    return store


@pytest.fixture
def flags(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Set the two map flags and the path. Each test starts with the fixture file and no flag."""

    def set_(*, maps: str = "", crm: str = "", path: str | None = None) -> None:
        monkeypatch.setattr(get_settings(), "maps_orgs", maps, raising=False)
        monkeypatch.setattr(get_settings(), "crm_map_orgs", crm, raising=False)
        monkeypatch.setattr(get_settings(), "maps_pmtiles_path",
                            str(FIXTURE) if path is None else path, raising=False)

    set_()
    return set_


@pytest.fixture(autouse=True)
def _fresh_file() -> Any:
    """A new reader and new process budgets for each case, so no case spends
    the leaf share of ``ORG_A`` for the next one (MAPS-CAP)."""
    street_map.reset()
    process_cap.reset()
    yield
    street_map.reset()
    process_cap.reset()


def _client(org: str | None = ORG_A, email: str | None = ANA) -> TestClient:
    app = FastAPI()
    app.include_router(maps_routes.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=build_access([], roles=["member"]))
    return TestClient(app)


def _no_read(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace each reader of a file with one that raises, and record each call."""
    calls: list[str] = []

    def boom(*a: Any, **k: Any) -> Any:
        calls.append("read")
        raise AssertionError("a file opened")

    monkeypatch.setattr(street_map, "_open", boom)
    monkeypatch.setattr(street_map, "_read_tile", boom)
    monkeypatch.setattr(street_map, "_read_boundary", boom)
    monkeypatch.setattr(street_map, "StreetMap", boom)
    return calls


def _fixture_tile(z: int, x: int, y: int) -> bytes | None:
    """The plain bytes of a fixture tile, read with the reader of the package."""
    from pmtiles.reader import MmapSource, Reader

    with open(FIXTURE, "rb") as handle:
        found = Reader(MmapSource(handle)).get(z, x, y)
        return None if found is None else gzip.decompress(found)


def _write_pmtiles(path: Path, tiles: dict[tuple[int, int, int], bytes], *, leaf_size: int | None = None,
                   compression: Compression = Compression.GZIP) -> None:
    """A small PMTiles v3 file. With *leaf_size*, the root points at leaf directories."""
    entries: list[Any] = []
    data = b""
    for (z, x, y), plain in sorted(tiles.items(), key=lambda kv: zxy_to_tileid(*kv[0])):
        blob = gzip.compress(plain, mtime=0) if compression is Compression.GZIP else plain
        entries.append(Entry(zxy_to_tileid(z, x, y), len(data), len(blob), 1))
        data += blob
    if leaf_size:
        root, leaves, _ = build_roots_leaves(entries, leaf_size)
    else:
        root, leaves = serialize_directory(entries), b""
    meta = gzip.compress(b"{}", mtime=0)
    zooms = [z for z, _, _ in tiles]
    header = {
        "root_offset": 127, "root_length": len(root),
        "metadata_offset": 127 + len(root), "metadata_length": len(meta),
        "leaf_directory_offset": 127 + len(root) + len(meta), "leaf_directory_length": len(leaves),
        "tile_data_offset": 127 + len(root) + len(meta) + len(leaves), "tile_data_length": len(data),
        "addressed_tiles_count": len(entries), "tile_entries_count": len(entries),
        "tile_contents_count": len(entries), "clustered": True,
        "internal_compression": Compression.GZIP, "tile_compression": compression,
        "tile_type": TileType.MVT, "min_zoom": min(zooms), "max_zoom": max(zooms),
    }
    path.write_bytes(serialize_header(header) + root + meta + leaves + data)


def test_the_boundary_names_are_one_closed_set() -> None:
    """MAPS-1b-ii. The gateway and the page (the BFF, the lane and the style) hold one list, and
    each name has its file. Mutation: a name on one side only -> red."""
    types = (Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src" / "lib"
             / "maps" / "types.ts").read_text(encoding="utf-8")
    listed = re.search(r"BOUNDARY_NAMES = \[([^\]]+)\]", types)
    assert listed is not None
    assert re.findall(r'"([a-z-]+)"', listed.group(1)) == list(street_map.BOUNDARY_FILES)
    assert "india-districts" in street_map.BOUNDARY_FILES
    assert all(path.is_file() for path in street_map.BOUNDARY_FILES.values())


# ── 1. The answers of a held tile, a missing tile and a boundary file ──────────


def test_a_tile_of_the_file_is_served_as_plain_bytes(flags: Any, raw: _Raw) -> None:
    flags(maps=ORG_A)
    res = _client().get(HELD)
    assert res.status_code == 200
    assert res.content == _fixture_tile(0, 0, 0)
    assert res.content[:2] != b"\x1f\x8b", "the gateway unzips a gzip tile"
    assert res.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert res.headers["cache-control"] == "private, max-age=86400"
    assert re.fullmatch(r'"sm-[0-9a-f]{32}"', res.headers["etag"])


def test_a_tile_that_the_file_does_not_hold_is_204_with_no_body(flags: Any, raw: _Raw) -> None:
    flags(maps=ORG_A)
    res = _client().get(NOT_HELD)
    assert res.status_code == 204
    assert res.content == b""
    assert "cache-control" not in res.headers
    assert "etag" not in res.headers


@pytest.mark.parametrize("name", sorted(street_map.BOUNDARY_FILES))
def test_each_boundary_file_is_served_from_the_data_folder(flags: Any, raw: _Raw, name: str) -> None:
    flags(maps=ORG_A)
    res = _client().get(f"/maps/boundary/{name}")
    assert res.status_code == 200
    assert res.content == (ROOT / "apps/services/gateway/gateway/maps/data" / f"{name}.geojson").read_bytes()
    assert res.headers["content-type"] == "application/geo+json"
    assert res.headers["cache-control"] == "private, max-age=86400"
    assert res.headers["etag"].startswith('"bd-')


@pytest.mark.parametrize(("which", "maps", "crm"), [("maps", ORG_A, ""), ("crm", "", ORG_A),
                                                    ("star", "*", ""), ("crm-star", "", "*")])
def test_either_flag_opens_the_routes(flags: Any, raw: _Raw, which: str, maps: str, crm: str) -> None:
    flags(maps=maps, crm=crm)
    assert _client().get(HELD).status_code == 200
    assert _client().get("/maps/boundary/india-outline").status_code == 200


# ── 2. The flag runs first, and the one 404 ──────────────────────────────────


def test_an_org_off_both_flags_gets_the_one_404_and_no_file_opens(
    flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Also with no file: the answer is 404, never 503. The readers raise, so a read before
    the flag check turns the case red. The cap counts nothing for an org that is off."""
    flags(maps=ORG_B, crm=ORG_B, path="")
    calls = _no_read(monkeypatch)
    unknown = _client().get("/no-such-route")
    for path in (HELD, NOT_HELD, "/maps/boundary/countries", "/maps/tiles/01/0/0", "/maps/nothing"):
        res = _client().get(path)
        assert res.status_code == 404, path
        assert res.json() == maps_routes.NOT_FOUND == unknown.json()
        assert "cache-control" not in res.headers
    assert _client(org=None).get(HELD).status_code == 404
    assert calls == []
    assert raw.data == {}


def test_the_org_comes_from_the_session_only(flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch) -> None:
    flags(maps=ORG_A)
    calls = _no_read(monkeypatch)
    res = _client(org=ORG_B).get(HELD + f"?organization_id={ORG_A}",
                                 headers={"X-Organization-Id": ORG_A})
    assert res.status_code == 404
    assert calls == []


# ── 3. The grammar (D9) ───────────────────────────────────────────────────────


@pytest.mark.parametrize("parts", [
    ("01", "0", "0"), ("0", "01", "0"), ("0", "0", "00"), ("-1", "0", "0"), ("1e3", "0", "0"),
    ("+1", "0", "0"), ("1", "2", "0"), ("1", "0", "2"), ("16", "0", "0"), ("15", "32768", "0"),
    ("..", "0", "0"), ("%2e", "0", "0"), ("0", "0", "0.pbf"), (" 1", "0", "0"), ("1 ", "0", "0"),
    ("", "0", "0"), (chr(0x0661), "0", "0"), ("0x1", "0", "0"), ("123456", "0", "0"),
])
def test_the_grammar_refuses_each_bad_part(parts: tuple[str, str, str]) -> None:
    assert street_map.tile_request(*parts) is None


def test_the_grammar_takes_each_tile_in_range() -> None:
    assert street_map.tile_request("0", "0", "0") == (0, 0, 0)
    assert street_map.tile_request("12", "2930", "1899") == (12, 2930, 1899)
    assert street_map.tile_request("15", "32767", "32767") == (15, 32767, 32767)


@pytest.mark.parametrize("path", [
    "/maps/tiles/01/0/0", "/maps/tiles/-1/0/0", "/maps/tiles/1e3/0/0", "/maps/tiles/16/0/0",
    "/maps/tiles/1/2/0", "/maps/tiles/0/0/0.pbf", "/maps/tiles/%2e/0/0", "/maps/tiles/%2e%2e/0/0",
    "/maps/tiles/..%2f0/0/0", "/maps/tiles/0/0", "/maps/tiles/0/0/0/0",
    "/maps/boundary/..%2fcountries", "/maps/boundary/COUNTRIES", "/maps/boundary/countries.geojson",
    "/maps/boundary/india", "/maps/boundary/%2e%2e", "/maps/nothing", "/maps/", "/maps/glyphs/x/0-255.pbf",
])
def test_a_part_outside_the_grammar_gets_400_never_404(
    flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch, path: str,
) -> None:
    """404 means only that the org has neither flag (``host.ts`` of 11c-b says that
    maps are off). So a bad part or a path outside the closed set gets 400
    ``bad_map_request``, and no file opens."""
    flags(maps=ORG_A)
    calls = _no_read(monkeypatch)
    res = _client().get(path)
    assert res.status_code == 400, path
    assert res.json()["detail"]["code"] == "bad_map_request"
    assert "cache-control" not in res.headers
    assert calls == []


# ── 4. The cap of the member ──────────────────────────────────────────────────


def test_the_cap_is_1200_calls_a_minute() -> None:
    expected = (door_limiter.Window("minute", 60, 1_200),)
    assert expected == maps_routes.WINDOWS


def test_the_cap_of_the_org_is_3600_calls_a_minute() -> None:
    expected = (door_limiter.Window("minute", 60, 3_600),)
    assert expected == maps_routes.ORG_WINDOWS


def test_the_cap_of_the_org_refuses_with_a_wait(flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix round 1: the org cap bounds the CPU that one org takes in the one gateway process."""
    flags(maps="*")
    monkeypatch.setattr(maps_routes, "ORG_WINDOWS", (door_limiter.Window("minute", 60, 2),))
    # One fixed time, so each call falls in one window of a minute.
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    assert _client(email=ANA).get(HELD).status_code == 200
    assert _client(email=BEN).get("/maps/boundary/countries").status_code == 200
    res = _client(email="cat@alpha.example").get(HELD)
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "maps_busy"
    assert re.fullmatch(r"[1-9][0-9]*", res.headers["retry-after"])
    assert _client(org=ORG_B).get(HELD).status_code == 200, "another org keeps its own count"
    org_keys = sorted(k for k in raw.data if ":door-rl:maps:org:minute:" in k)
    assert len(org_keys) == 2
    assert org_keys[0].startswith("cc:org-a:") and org_keys[0].endswith(":all")
    assert org_keys[1].startswith("cc:org-b:") and org_keys[1].endswith(":all")


def test_a_call_that_the_member_cap_refuses_does_not_count_for_the_org(
    flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch,
) -> None:
    flags(maps=ORG_A)
    monkeypatch.setattr(maps_routes, "WINDOWS", (door_limiter.Window("minute", 60, 1),))
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    assert _client().get(HELD).status_code == 200
    assert _client().get(HELD).status_code == 429
    [org_key] = [k for k in raw.data if ":door-rl:maps:org:" in k]
    assert raw.data[org_key] == 1


def test_the_cap_of_the_member_refuses_with_a_wait(flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch) -> None:
    flags(maps="*")
    monkeypatch.setattr(maps_routes, "WINDOWS", (door_limiter.Window("minute", 60, 2),))
    monkeypatch.setattr(door_limiter.time, "time", lambda: 1_800_000_030.0)
    ana = _client()
    assert ana.get(HELD).status_code == 200
    assert ana.get("/maps/boundary/countries").status_code == 200, "the boundary route counts too"
    res = ana.get(NOT_HELD)
    assert res.status_code == 429
    assert res.json()["detail"]["code"] == "maps_busy"
    assert re.fullmatch(r"[1-9][0-9]*", res.headers["retry-after"])
    assert int(res.headers["retry-after"]) <= 60
    # Another member and another org keep their own count.
    assert _client(email=BEN).get(HELD).status_code == 200
    assert _client(org=ORG_B).get(HELD).status_code == 200
    assert all(re.match(r"cc:org-[ab]:door-rl:maps:(call|org):minute:", k) for k in raw.data)
    assert not any(ANA in k or BEN in k for k in raw.data), "a key holds a hash, never an address"


def test_a_redis_fault_fails_closed_with_503_and_no_read(flags: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    flags(maps=ORG_A)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(_Raw(fail=True)))
    calls = _no_read(monkeypatch)
    res = _client().get(HELD)
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "store_busy"
    assert calls == []


# ── 5. No file, and a tile past the cap ───────────────────────────────────────


@pytest.mark.parametrize("case", ["unset", "absent", "empty", "not-pmtiles"])
def test_no_file_is_503_street_map_missing(
    flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, case: str,
) -> None:
    paths = {"unset": "", "absent": str(tmp_path / "gone.pmtiles"), "empty": tmp_path / "empty.pmtiles",
             "not-pmtiles": tmp_path / "bad.pmtiles"}
    (tmp_path / "empty.pmtiles").write_bytes(b"")
    (tmp_path / "bad.pmtiles").write_bytes(b"NotPMTiles" + b"\0" * 200)
    flags(maps=ORG_A, path=str(paths[case]))
    log = _Log()
    monkeypatch.setattr(street_map, "_log", log)
    for _ in range(3):
        res = _client().get(HELD)
        assert res.status_code == 503
        assert res.json()["detail"]["code"] == "street_map_missing"
        assert "cache-control" not in res.headers
    assert [e for _, e, _ in log.lines] == ["maps.street_map.missing"], "one log line for each cause"
    # The boundary files do not need the street map file.
    assert _client().get("/maps/boundary/india-states").status_code == 200


def test_a_tile_past_the_cap_is_500_tile_too_large(flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch) -> None:
    flags(maps=ORG_A)
    plain = _fixture_tile(0, 0, 0)
    assert plain is not None and len(plain) == 93_230
    monkeypatch.setattr(street_map, "TILE_MAX_BYTES", len(plain) - 1)
    res = _client().get(HELD)
    assert res.status_code == 500
    assert res.json()["detail"]["code"] == "tile_too_large"
    monkeypatch.setattr(street_map, "TILE_MAX_BYTES", len(plain))
    assert _client().get(HELD).status_code == 200, "a tile at the cap passes"


def test_the_tile_cap_is_512_kib_and_the_twin_of_the_limits() -> None:
    assert street_map.TILE_MAX_BYTES == 512 * 1024 == LIMITS["browser"]["map_tile_bytes"]


def test_a_plain_file_and_a_gzip_bomb_hold_the_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    big = b"\0" * (street_map.TILE_MAX_BYTES + 1)
    bomb = tmp_path / "bomb.pmtiles"
    _write_pmtiles(bomb, {(0, 0, 0): big, (1, 0, 0): b"tile"})
    opened = street_map.StreetMap(bomb)
    try:
        with pytest.raises(street_map.TileTooLarge):
            opened.get(0, 0, 0)
        assert opened.get(1, 0, 0) == b"tile"
    finally:
        opened.close()
    flat = tmp_path / "plain.pmtiles"
    _write_pmtiles(flat, {(0, 0, 0): big, (1, 0, 0): b"tile"}, compression=Compression.NONE)
    opened = street_map.StreetMap(flat)
    try:
        with pytest.raises(street_map.TileTooLarge):
            opened.get(0, 0, 0)
        assert opened.get(1, 0, 0) == b"tile"
    finally:
        opened.close()


def test_a_tile_that_does_not_unzip_is_503_with_one_log_line(
    flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    path = tmp_path / "broken.pmtiles"
    _write_pmtiles(path, {(0, 0, 0): b"tile"}, compression=Compression.NONE)
    data = bytearray(path.read_bytes())
    data[98] = Compression.GZIP.value  # the header says gzip, and the tile is plain
    path.write_bytes(bytes(data))
    flags(maps=ORG_A, path=str(path))
    log = _Log()
    monkeypatch.setattr(street_map, "_log", log)
    for _ in range(2):
        res = _client().get(HELD)
        assert res.status_code == 503
        assert res.json()["detail"]["code"] == "street_map_missing"
    assert [(e, kw["cause"]) for _, e, kw in log.lines] == [("maps.street_map.missing", "a tile does not unzip")]


@pytest.mark.parametrize("damage", ["cut", "broken"])
def test_a_cut_or_broken_leaf_is_503_and_is_not_parsed_again(
    flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, damage: str,
) -> None:
    """Fix round 1: a partial copy or a full disk cuts a leaf, and the header and the root
    still read. Each tile under that leaf gets 503 ``street_map_missing`` with one log line,
    never a bare 500. The reader keeps the leaf as bad, so a flood parses it once."""
    tiles = {(z, x, 0): f"{z}/{x}".encode() for z in (2, 3) for x in range(4)}
    path = tmp_path / "leaves.pmtiles"
    _write_pmtiles(path, tiles, leaf_size=2)
    data = path.read_bytes()
    head = deserialize_header(data[:127])
    start, length = head["leaf_directory_offset"], head["leaf_directory_length"]
    if damage == "cut":
        path.write_bytes(data[:start + length // 2])  # the copy stopped in the leaves
    else:
        path.write_bytes(data[:start] + b"\0" * length + data[start + length:])
    flags(maps=ORG_A, path=str(path))
    log = _Log()
    monkeypatch.setattr(street_map, "_log", log)
    parses: list[int] = []
    real = street_map.deserialize_directory

    def counted(buf: Any) -> Any:
        parses.append(1)
        return real(buf)

    monkeypatch.setattr(street_map, "deserialize_directory", counted)
    last = "/maps/tiles/3/3/0"  # the last leaf, so it is cut in both cases
    for _ in range(3):
        res = _client().get(last)
        assert res.status_code == 503
        assert res.json()["detail"]["code"] == "street_map_missing"
    # One parse of the root at the open, and one of the bad leaf.
    assert len(parses) == 2, "a bad leaf is parsed once, not on each request"
    assert [(e, kw["cause"]) for _, e, kw in log.lines] == [
        ("maps.street_map.missing", "a leaf directory does not read")]
    # After BAD_LEAF_SECONDS the reader tries the leaf again.
    later = street_map.time.monotonic() + street_map.BAD_LEAF_SECONDS + 1
    monkeypatch.setattr(street_map.time, "monotonic", lambda: later)
    assert _client().get(last).status_code == 503
    assert len(parses) == 3


# ── 6. The leaf directories ───────────────────────────────────────────────────


def test_the_reader_follows_leaf_directories_and_keeps_them_in_the_lru(tmp_path: Path) -> None:
    tiles = {(z, x, 0): f"{z}/{x}".encode() for z in (2, 3) for x in range(4)}
    path = tmp_path / "leaves.pmtiles"
    _write_pmtiles(path, tiles, leaf_size=2)
    head = deserialize_header(path.read_bytes()[:127])
    assert head["leaf_directory_length"] > 0, "the test file must hold leaves"
    opened = street_map.StreetMap(path)
    try:
        for (z, x, y), plain in tiles.items():
            assert opened.get(z, x, y) == plain
        assert opened.get(3, 7, 7) is None
        assert opened.get(0, 0, 0) is None
        assert opened._leaf.cache_info().maxsize == street_map.LEAF_CACHE
        before = opened._leaf.cache_info().hits
        assert opened.get(2, 0, 0) == b"2/0"
        assert opened._leaf.cache_info().hits > before
    finally:
        opened.close()


# ── 6a. 304 for If-None-Match (fix round 1) ──────────────────────────────────


def test_a_matching_if_none_match_gets_304_and_no_read(
    flags: Any, raw: _Raw, monkeypatch: pytest.MonkeyPatch,
) -> None:
    flags(maps=ORG_A)
    first = _client().get(HELD)
    etag = first.headers["etag"]

    def no_read(*a: Any, **k: Any) -> Any:
        raise AssertionError("a 304 reads no tile")

    # A context of its own: ``monkeypatch.undo()`` would also undo the fake Redis of ``raw``.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(street_map.StreetMap, "get", no_read)
        for header in (etag, f"W/{etag}", f'"other", {etag}', "*"):
            res = _client().get(HELD, headers={"If-None-Match": header})
            assert res.status_code == 304, header
            assert res.content == b""
            assert res.headers["etag"] == etag
            assert res.headers["cache-control"] == "private, max-age=86400"
    assert _client().get(HELD, headers={"If-None-Match": '"sm-other"'}).status_code == 200


def test_a_boundary_file_answers_304_for_its_etag(flags: Any, raw: _Raw) -> None:
    flags(maps=ORG_A)
    etag = _client().get("/maps/boundary/india-states").headers["etag"]
    res = _client().get("/maps/boundary/india-states", headers={"If-None-Match": etag})
    assert res.status_code == 304
    assert res.content == b""
    assert _client().get("/maps/boundary/countries", headers={"If-None-Match": etag}).status_code == 200


def test_the_etag_compare() -> None:
    tag = '"sm-1"'
    assert street_map.etag_matches(tag, tag)
    assert street_map.etag_matches('W/"sm-1"', tag)
    assert street_map.etag_matches('"a" , "sm-1"', tag)
    assert street_map.etag_matches("*", tag)
    assert not street_map.etag_matches(None, tag)
    assert not street_map.etag_matches("", tag)
    assert not street_map.etag_matches('"sm-2"', tag)
    assert not street_map.etag_matches("sm-1", tag)


# ── 7. One zoom bound (D8) ────────────────────────────────────────────────────


def test_one_zoom_bound() -> None:
    requests_ts = (CP / "src/lib/maps/requests.ts").read_text(encoding="utf-8")
    build = (CP / "scripts/maps-street-map.mjs").read_text(encoding="utf-8")
    ts = re.search(r"export const TILE_MAX_ZOOM = (\d+);", requests_ts)
    mjs = re.search(r"export const MAX_ZOOM = (\d+);", build)
    assert ts and mjs
    assert street_map.TILE_MAX_ZOOM == int(ts.group(1)) == int(mjs.group(1)) == 15
    header = deserialize_header(FIXTURE.read_bytes()[:127])
    assert header["max_zoom"] <= street_map.TILE_MAX_ZOOM, "the fixture holds a part of the bound"
    top = street_map.TILE_MAX_ZOOM
    assert street_map.tile_request(str(top), "0", "0") == (top, 0, 0)
    assert street_map.tile_request(str(top + 1), "0", "0") is None


# ── 8. The start line, no outside host and no SQL ─────────────────────────────


def test_the_start_writes_one_line_with_the_size_and_the_sha256(
    flags: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    log = _Log()
    monkeypatch.setattr(street_map, "_log", log)
    worker = street_map.start()
    assert worker.daemon
    worker.join(timeout=30)
    data = FIXTURE.read_bytes()
    assert log.lines == [("info", "maps.street_map.file",
                          {"path": str(FIXTURE), "state": "present", "size": len(data),
                           "sha256": hashlib.sha256(data).hexdigest()})]
    log.lines.clear()
    street_map._sha256_line("")
    street_map._sha256_line(str(tmp_path / "gone.pmtiles"))
    assert [(kw["state"]) for _, _, kw in log.lines] == ["unset", "missing"]


def test_the_lifespan_starts_the_line_and_the_app_mounts_the_router() -> None:
    main = (ROOT / "apps/services/gateway/gateway/main.py").read_text(encoding="utf-8")
    life = main[main.index("async def lifespan"):main.index("    yield\n")]
    assert "_street_map.start()" in life
    assert "from gateway.routes.maps import router as _maps_router" in main
    assert "app.include_router(_maps_router)" in main


def test_no_route_calls_another_host_or_runs_sql() -> None:
    """D6: no route of this slice calls another host or opens a session. The case
    reads each import and each name of the two modules."""
    banned_modules = {"httpx", "requests", "urllib", "socket", "aiohttp", "http", "sqlalchemy", "asyncpg"}
    banned_names = {"outbound_guard", "request_https", "get_db", "tenant_session", "get_session_factory"}
    for rel in ("apps/services/gateway/gateway/routes/maps.py", "apps/services/gateway/gateway/maps/street_map.py"):
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not {a.name.split(".")[0] for a in node.names} & banned_modules, rel
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] not in banned_modules, rel
                assert not {a.name for a in node.names} & banned_names, rel
            elif isinstance(node, ast.Name | ast.Attribute):
                name = node.id if isinstance(node, ast.Name) else node.attr
                assert name not in banned_names, (rel, name)


def test_read_tile_runs_in_a_thread(flags: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    async def fake_to_thread(fn: Any, *a: Any) -> Any:
        seen.append(fn)
        return fn(*a)

    monkeypatch.setattr(street_map.asyncio, "to_thread", fake_to_thread)
    found = asyncio.run(street_map.read_tile(0, 0, 0))
    assert found is not None and found.data == _fixture_tile(0, 0, 0)
    assert seen == [street_map._read_tile]
