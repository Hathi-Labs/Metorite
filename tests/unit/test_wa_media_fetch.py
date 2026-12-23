"""WS-WB WB-1d-1 — the media fetch of the org numbers, on fakes.

Spec: ``project-docs/specs/whatsapp_bots.md`` §12 and §14.3 (WB-1d-1). Task 4636.

Each test uses a fake driver, a fake transport (``httpx.MockTransport``), a
fake clock and an in-memory store. No test reaches Meta, the object store or
a database. ``test_wa_media_fetch_r8.py`` holds the same sweep on a real
database.

R7 fences named here:

* ``wa-media-host``: the URL must be https on a host of
  ``cloud_api.MEDIA_HOSTS``. Else no GET goes out and the bearer token goes
  nowhere. The fetch follows no redirect.
* ``wa-media-cap``: the GET streams and stops at the cap of the kind. The
  row ends ``too_large`` and nothing is stored.
* ``wa-media-mime``, ``wa-media-hash``: a mime type off the list of its kind
  ends ``bad_mime``. A sha256 that does not match ends ``hash_mismatch``.
* ``wa-media-dark``: with the flag off, nothing reads and no driver call goes.
* ``wa-media-store-off``: with the store off, the row ends ``store_off`` and
  no driver call goes.
* ``wa-media-deadline``: a fake clock shows that no URL past
  ``URL_DEADLINE_S`` is used. The age counts from the return of the resolve,
  and the GET gets only the time that is left, so a slow GET stops too.
* ``wa-media-session``: no session is open during a driver call or a put.
* ``wa-media-poison``: the third fault ends a row ``failed``, and a newer
  row still gets its fetch.
* ``wa-media-logs``: no log line and no error text holds the token, the URL,
  the media id or a ``wamid``. The check reads structlog, the stdlib lines
  of httpx and httpcore at DEBUG, and the output of the real
  ``configure_logging`` in a child process.
* ``wa-media-imports``: the module imports no ``acb_stt``, no S3 client and
  no credit code, and its SQL names no ``transcription_status``.
* ``wa-media-member``: ``download_media`` keeps its call shape for the
  member path, with the new cap as a keyword argument with a default.
"""
from __future__ import annotations

import ast
import asyncio
import base64
import contextlib
import hashlib
import inspect
import logging
import re
import types
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("gateway.routes.whatsapp", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.whatsapp import org_events, org_media
from whatsapp_ingestion.providers.base import MediaFetchError, MediaRef
from whatsapp_ingestion.providers.cloud_api import (
    MEDIA_HOSTS,
    MEDIA_MAX_BYTES,
    WhatsAppCloudProvider,
    is_media_url,
)

_ROOT = Path(__file__).resolve().parents[2]
_MODULE = _ROOT / "apps/services/gateway/gateway/routes/whatsapp/org_media.py"
_MAIN = _ROOT / "apps/services/gateway/gateway/main.py"

_ORG = "5f1d7c2a-0b55-4c8e-9a51-2f7f1c3e9d41"
_ORG_B = "a3c0e3f4-6d1e-4b7a-8f0e-77d9a1b2c3d4"
_TOKEN = "EAAG-wb1d1-secret-token"
_MEDIA_ID = "1234567890123456"
_URL = "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1234567890123456&ext=1&hash=SECRETHASH"
_WAMID = "wamid.HBgMOTE5ODc2NTQzMjEw"
_BYTES = b"\xff\xd8\xff\xe0" + b"jpeg-bytes" * 20


# ── The world: a fake database, a fake driver, a fake store, a fake clock ──


class _World:
    """The in-memory rows, the open sessions and the calls."""

    def __init__(self) -> None:
        self.rows: dict[str, types.SimpleNamespace] = {}
        self.open = 0
        self.sessions = 0
        self.driver_calls: list[tuple[str, Any]] = []
        self.driver_reads = 0

    def add(self, *, kind: str = "image", media_id: str = _MEDIA_ID,
            sha256: str | None = None, size: int | None = None,
            age: timedelta = timedelta(minutes=1), org: str = _ORG,
            owner_kind: str = "org") -> str:
        rid = str(uuid.uuid4())
        self.rows[rid] = types.SimpleNamespace(
            id=rid, wa_media_id=media_id, sha256=sha256, size_bytes=size,
            created_at=datetime.now(UTC) - age, fetch_tries=0, kind=kind,
            account_id="acct-1", storage_path=None, fetch_state=None,
            fetch_error=None, fetched_at=None, org=org, owner_kind=owner_kind,
            transcription_status="pending" if kind in ("audio", "voice") else None)
        return rid


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def fetchall(self) -> list[Any]:
        return list(self._rows)

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None


class _DB:
    """Runs the five statements of ``org_media`` on the rows of the world,
    for one org, as RLS would."""

    def __init__(self, world: _World, org: str) -> None:
        self.w, self.org = world, org

    def _open(self, rid: str) -> Any:
        row = self.w.rows.get(rid)
        if row is None or row.org != self.org:
            return None
        if row.storage_path is not None or row.fetch_state is not None:
            return None
        return row

    async def execute(self, clause: Any, params: dict[str, Any]) -> _Result:
        sql = str(clause)
        if sql == org_media._OPEN_SQL:
            rows = sorted((r for r in self.w.rows.values()
                           if r.org == self.org and r.owner_kind == "org"
                           and r.storage_path is None and r.fetch_state is None),
                          key=lambda r: r.created_at)
            return _Result(rows[: params["n"]])
        row = self._open(params.get("id", ""))
        if sql == org_media._END_SQL:
            if row is None:
                return _Result([])
            row.fetch_state, row.fetch_error = params["state"], params["code"]
            row.fetched_at = datetime.now(UTC)
            return _Result([row])
        if sql == org_media._STORED_SQL:
            if row is None:
                return _Result([])
            row.storage_path, row.fetch_state, row.fetch_error = params["key"], "stored", None
            row.size_bytes = row.size_bytes if row.size_bytes is not None else params["n"]
            return _Result([row])
        if sql == org_media._TRY_SQL:
            if row is None:
                return _Result([])
            row.fetch_tries += 1
            row.fetch_error = params["code"]
            if row.fetch_tries >= params["max"]:
                row.fetch_state = "failed"
            return _Result([types.SimpleNamespace(fetch_state=row.fetch_state)])
        raise AssertionError(f"an unknown statement: {sql[:60]}")


class _Driver:
    """A fake Cloud API driver. Each call checks that no session is open."""

    def __init__(self, world: _World, *, url: str = _URL, mime: str = "image/jpeg",
                 data: bytes = _BYTES, file_size: int | None = None,
                 resolve_error: str | None = None, fetch_error: str | None = None) -> None:
        self.w, self.url, self.mime, self.data = world, url, mime, data
        self.file_size = file_size
        self.resolve_error, self.fetch_error = resolve_error, fetch_error

    async def resolve_media(self, wa_media_id: str) -> MediaRef:
        assert self.w.open == 0, "a session was open during the Meta call"
        self.w.driver_calls.append(("resolve", wa_media_id))
        if self.resolve_error:
            raise MediaFetchError(self.resolve_error)
        return MediaRef(url=self.url, mime_type=self.mime, file_size=self.file_size)

    async def fetch_media_url(self, url: str, *, max_bytes: int) -> bytes:
        assert self.w.open == 0, "a session was open during the Meta call"
        self.w.driver_calls.append(("fetch", max_bytes))
        if self.fetch_error:
            raise MediaFetchError(self.fetch_error)
        return self.data


class _Store:
    """The in-memory store of the adapter Protocol (the test one)."""

    def __init__(self, world: _World, *, on: bool = True) -> None:
        self.w, self.on = world, on
        self.objects: dict[str, bytes] = {}

    def enabled(self) -> bool:
        return self.on

    async def put(self, data: bytes, *, content_type: str, organization_id: str,
                  max_bytes: int) -> str:
        from acb_common import object_store

        assert self.w.open == 0, "a session was open during the put"
        if not self.on:
            raise org_media.StoreOff()
        assert len(data) <= max_bytes
        key = object_store.new_key(org_media.APP_SLUG, organization_id=organization_id)
        self.objects[key] = data
        return key


class _Clock:
    """A fake clock. Each read returns the next value, then the last one."""

    def __init__(self, *values: float) -> None:
        self.values = list(values) or [0.0]

    def __call__(self) -> float:
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


@pytest.fixture()
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    w = _World()

    @contextlib.asynccontextmanager
    async def _session(org: str | None = None):
        w.open += 1
        w.sessions += 1
        try:
            yield _DB(w, org or "")
        finally:
            w.open -= 1

    monkeypatch.setattr(org_media, "tenant_session", _session)
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", _ORG, raising=False)

    async def _orgs() -> list[str]:
        return [o for o in (_ORG, _ORG_B) if org_events.bots_enabled(o)]

    monkeypatch.setattr(org_events, "bot_organization_ids", _orgs)
    return w


def _driver_for(world: _World, driver: _Driver):
    async def _get(org: str, account_id: str) -> _Driver:
        assert world.open == 0
        world.driver_reads += 1
        return driver
    return _get


def _run(world: _World, driver: _Driver, *, store: _Store | None = None,
         clock: _Clock | None = None, org: str = _ORG) -> dict[str, int]:
    return asyncio.run(org_media.fetch_org(
        org, store=store or _Store(world), clock=clock or _Clock(0.0),
        driver_for_=_driver_for(world, driver)))


# ── The happy path and the key ──────────────────────────────────────────────


def test_a_row_is_fetched_with_one_resolve_and_one_get_and_stored(world):
    rid = world.add()
    store = _Store(world)
    counts = _run(world, _Driver(world), store=store)
    row = world.rows[rid]
    assert counts == {"rows": 1, "stored": 1}
    assert [c[0] for c in world.driver_calls] == ["resolve", "fetch"]
    assert world.driver_calls[1][1] == org_media.SIZE_CAPS["image"]
    assert row.fetch_state == "stored" and row.fetch_tries == 0
    assert re.fullmatch(rf"{_ORG}/whatsapp/[0-9a-f]{{32}}", row.storage_path)
    assert store.objects[row.storage_path] == _BYTES
    assert row.size_bytes == len(_BYTES)


def test_no_session_is_open_during_a_driver_call_or_a_put(world):
    """The asserts sit in the fake driver and the fake store. Each read and
    write is its own session. The driver read is a fake here, so the pass
    opens two: the read of the rows and the write of the key."""
    world.add()
    _run(world, _Driver(world))
    assert world.open == 0
    assert world.sessions == 2


def test_the_driver_read_opens_one_short_session_and_closes_it(world, monkeypatch):
    from gateway.routes.whatsapp import core

    seen: list[int] = []

    async def _provider(db: Any, account_id: str):
        seen.append(world.open)
        return "driver", None, None

    monkeypatch.setattr(core, "_provider_for_account", _provider)
    assert asyncio.run(org_media.driver_for(_ORG, "acct-1")) == "driver"
    assert seen == [1] and world.open == 0


def test_the_held_outcome_is_no_end_state_and_adds_no_try(world):
    """WS-20 WA-C4a: the driver read of a marked number raises the 409. The
    row stays open, and the rest of that number waits in the same pass."""
    from gateway.routes.whatsapp.reauth import NumberNeedsReauth

    assert org_media.HELD not in org_media.END_STATES
    ids = [world.add(), world.add()]
    seen: list[str] = []

    async def _marked(org: str, account: str) -> Any:
        seen.append(account)
        raise NumberNeedsReauth()

    counts = asyncio.run(org_media.fetch_org(
        _ORG, store=_Store(world), clock=_Clock(0.0), driver_for_=_marked))
    assert counts == {"rows": 2, "held": 2} and len(seen) == 1
    for rid in ids:
        assert (world.rows[rid].fetch_state, world.rows[rid].fetch_tries) == (None, 0)


def test_a_member_row_is_not_read(world):
    world.add(owner_kind="member")
    counts = _run(world, _Driver(world))
    assert counts == {"rows": 0} and world.driver_calls == []


def test_the_sweep_writes_no_transcription_status(world):
    rid = world.add(kind="voice")
    _run(world, _Driver(world, mime="audio/ogg; codecs=opus"))
    assert world.rows[rid].fetch_state == "stored"
    assert world.rows[rid].transcription_status == "pending"
    src = _MODULE.read_text(encoding="utf-8")
    for sql in (org_media._END_SQL, org_media._STORED_SQL, org_media._TRY_SQL):
        assert "transcription_status" not in sql
    assert "transcription_status" not in "".join(
        line for line in src.splitlines() if "UPDATE" in line or "SET" in line)


# ── The flag ────────────────────────────────────────────────────────────────


def test_with_the_flag_off_nothing_reads_and_no_driver_is_called(world, monkeypatch):
    world.add()
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)
    driver = _Driver(world)
    calls = {"orgs": 0}
    real = org_events.bot_organization_ids

    async def _orgs() -> list[str]:
        calls["orgs"] += 1
        return await real()

    monkeypatch.setattr(org_events, "bot_organization_ids", _orgs)
    total = asyncio.run(org_media.fetch_once(
        store=_Store(world), clock=_Clock(0.0), driver_for_=_driver_for(world, driver)))
    assert total == 0 and calls["orgs"] == 1
    assert world.driver_calls == [] and world.driver_reads == 0 and world.sessions == 0
    # A direct call on a dark org reads nothing too.
    assert _run(world, driver) == {"rows": 0}
    assert world.sessions == 0 and world.driver_calls == []


def test_the_real_org_list_reads_nothing_with_the_flag_empty(monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)

    async def _no_db() -> list[str]:
        raise AssertionError("the org list read the database with the flag empty")

    monkeypatch.setattr(org_events, "_organization_ids", _no_db)
    assert asyncio.run(org_events.bot_organization_ids()) == []


def test_the_flag_names_one_org_and_the_other_gets_no_pass(world):
    world.add(org=_ORG)
    rb = world.add(org=_ORG_B)
    driver = _Driver(world)
    total = asyncio.run(org_media.fetch_once(
        store=_Store(world), clock=_Clock(0.0), driver_for_=_driver_for(world, driver)))
    assert total == 1
    assert world.rows[rb].fetch_state is None and world.rows[rb].storage_path is None


def test_a_flag_that_goes_off_during_the_pass_stops_it(world, monkeypatch):
    world.add()
    second = world.add(age=timedelta(seconds=1))
    driver = _Driver(world)
    real_put = _Store.put

    async def _put(self, data, **kw):
        key = await real_put(self, data, **kw)
        monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", "", raising=False)
        return key

    monkeypatch.setattr(_Store, "put", _put)
    counts = _run(world, driver)
    assert counts["rows"] == 1 and world.rows[second].fetch_state is None


# ── The checks before the driver ────────────────────────────────────────────


@pytest.mark.parametrize("media_id", ["12a4", "../me", "1/2", "١٢٣", "", "12 3", "1" * 65])
def test_a_media_id_that_is_not_digits_ends_bad_media_id_with_no_driver_call(world, media_id):
    rid = world.add(media_id=media_id)
    _run(world, _Driver(world))
    assert world.rows[rid].fetch_state == "bad_media_id"
    assert world.driver_calls == [] and world.driver_reads == 0


def test_a_row_older_than_the_media_id_life_ends_failed_with_no_driver_call(world):
    rid = world.add(age=org_media.MEDIA_ID_LIFE + timedelta(hours=1))
    _run(world, _Driver(world))
    row = world.rows[rid]
    assert (row.fetch_state, row.fetch_error) == ("failed", "media_id_expired")
    assert world.driver_calls == []


def test_with_the_store_off_the_row_ends_store_off_and_no_driver_is_called(world):
    rid = world.add()
    store = _Store(world, on=False)
    _run(world, _Driver(world), store=store)
    assert world.rows[rid].fetch_state == "store_off"
    assert world.driver_calls == [] and store.objects == {}


def test_a_store_that_turns_off_before_the_put_ends_store_off(world, monkeypatch):
    rid = world.add()
    store = _Store(world)

    async def _off(*a, **k):
        raise org_media.StoreOff()

    monkeypatch.setattr(store, "put", _off)
    _run(world, _Driver(world), store=store)
    assert world.rows[rid].fetch_state == "store_off" and world.rows[rid].storage_path is None


def test_a_kind_with_no_list_ends_bad_mime_with_no_driver_call(world):
    rid = world.add(kind="location")
    _run(world, _Driver(world))
    assert (world.rows[rid].fetch_state, world.rows[rid].fetch_error) == (
        "bad_mime", "kind_not_listed")
    assert world.driver_calls == []


def test_a_webhook_size_over_the_cap_ends_too_large_with_no_driver_call(world):
    rid = world.add(size=org_media.SIZE_CAPS["image"] + 1)
    _run(world, _Driver(world))
    assert world.rows[rid].fetch_state == "too_large" and world.driver_calls == []


# ── The checks after the resolve ────────────────────────────────────────────


@pytest.mark.parametrize("kind,mime", [
    ("image", "image/gif"), ("image", "text/html"), ("sticker", "image/png"),
    ("document", "application/x-msdownload"), ("voice", "video/mp4"),
    ("video", "application/octet-stream"),
])
def test_a_mime_type_off_the_list_of_its_kind_ends_bad_mime_and_sends_no_get(world, kind, mime):
    rid = world.add(kind=kind)
    _run(world, _Driver(world, mime=mime))
    assert world.rows[rid].fetch_state == "bad_mime"
    assert [c[0] for c in world.driver_calls] == ["resolve"]


@pytest.mark.parametrize("kind,mime", [
    ("image", "IMAGE/JPEG"), ("voice", "audio/ogg; codecs=opus"), ("sticker", "image/webp"),
    ("document", "application/pdf"), ("video", "video/mp4"), ("audio", "audio/mpeg"),
])
def test_a_listed_mime_type_is_stored(world, kind, mime):
    rid = world.add(kind=kind)
    _run(world, _Driver(world, mime=mime))
    assert world.rows[rid].fetch_state == "stored"


def test_a_meta_size_over_the_cap_ends_too_large_and_sends_no_get(world):
    rid = world.add(kind="sticker")
    _run(world, _Driver(world, mime="image/webp",
                        file_size=org_media.SIZE_CAPS["sticker"] + 1))
    assert world.rows[rid].fetch_state == "too_large"
    assert [c[0] for c in world.driver_calls] == ["resolve"]


@pytest.mark.parametrize("url", [
    "http://lookaside.fbsbx.com/x",
    "https://evil.example/x",
    "https://lookaside.fbsbx.com.evil.example/x",
    "https://evil.lookaside.fbsbx.com/x",
    "https://lookaside.fbsbx.com@evil.example/x",
    "https://lookaside.fbsbx.com:8443/x",
    "ftp://lookaside.fbsbx.com/x",
    "//lookaside.fbsbx.com/x",
    "https://169.254.169.254/latest",
    # A host that httpx parses but cannot decode (F2): ``url.host`` raises
    # ``idna.IDNAError``. It must end bad_media_host, not three faults.
    "https://xn--a-.fbsbx.com/x",
    "https://xn--ls8h.fbsbx.com/x",
])
def test_a_url_off_the_allow_list_ends_bad_media_host_and_sends_no_get(world, url):
    rid = world.add()
    _run(world, _Driver(world, url=url))
    assert world.rows[rid].fetch_state == "bad_media_host"
    assert [c[0] for c in world.driver_calls] == ["resolve"]


def test_the_allow_list_is_a_fixed_constant_of_exact_hosts():
    assert isinstance(MEDIA_HOSTS, frozenset) and MEDIA_HOSTS
    assert all(h == h.lower() and "/" not in h and "*" not in h for h in MEDIA_HOSTS)
    assert is_media_url(_URL)
    assert is_media_url("https://LOOKASIDE.fbsbx.com/x")


# ── The deadline of the URL (the fake clock) ────────────────────────────────


@pytest.mark.parametrize("late", [0.0, 0.001, 60.0])
def test_a_url_past_the_deadline_is_not_used(world, late):
    # The clock jumps between the return of the resolve (the first read)
    # and the start of the GET (the second read).
    rid = world.add()
    jump = org_media.URL_DEADLINE_S + late
    counts = _run(world, _Driver(world), clock=_Clock(100.0, 100.0 + jump))
    row = world.rows[rid]
    assert counts["fault"] == 1
    assert [c[0] for c in world.driver_calls] == ["resolve"]
    assert (row.fetch_state, row.fetch_tries, row.fetch_error) == (None, 1, "url_expired")
    # The next pass resolves the id again, and the new URL is in time.
    world.driver_calls.clear()
    _run(world, _Driver(world), clock=_Clock(500.0, 500.0 + org_media.URL_DEADLINE_S - 1))
    assert [c[0] for c in world.driver_calls] == ["resolve", "fetch"]
    assert row.fetch_state == "stored"


def test_the_age_of_the_url_counts_from_the_return_of_the_resolve(world):
    """The first read of the clock comes after the resolve returns, and the
    second read comes after the checks of step 6, just before the GET."""
    rid = world.add()
    reads: list[str] = []

    class _Seen(_Driver):
        async def resolve_media(self, wa_media_id):
            reads.append("resolve")
            return await super().resolve_media(wa_media_id)

        async def fetch_media_url(self, url, *, max_bytes):
            reads.append("fetch")
            return await super().fetch_media_url(url, max_bytes=max_bytes)

    def _clock() -> float:
        reads.append("clock")
        return 0.0

    asyncio.run(org_media.fetch_org(_ORG, store=_Store(world), clock=_clock,
                                    driver_for_=_driver_for(world, _Seen(world))))
    assert reads == ["resolve", "clock", "clock", "fetch"]
    assert world.rows[rid].fetch_state == "stored"


def test_a_get_that_runs_past_the_deadline_stops_at_it(world):
    """The GET gets only the time left in the life of the URL, not the whole
    FETCH_TOTAL_S. Here 0.05 s is left, and the GET would take 5 s. The
    proof is an event: the sweep cancels the GET, and the GET never ends."""
    rid = world.add()
    assert org_media.FETCH_TOTAL_S > 5
    events: list[str] = []

    class _Slow(_Driver):
        async def fetch_media_url(self, url, *, max_bytes):
            self.w.driver_calls.append(("fetch", max_bytes))
            try:
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                events.append("cancelled")
                raise
            events.append("ended")
            return _BYTES

    _run(world, _Slow(world), clock=_Clock(0.0, org_media.URL_DEADLINE_S - 0.05))
    row = world.rows[rid]
    assert (row.fetch_state, row.fetch_tries, row.fetch_error) == (None, 1, "url_expired")
    assert [c[0] for c in world.driver_calls] == ["resolve", "fetch"]
    assert events == ["cancelled"], events


def test_the_deadline_is_inside_the_five_minute_life_of_a_url():
    assert 0 < org_media.URL_DEADLINE_S < 300


# ── The GET ─────────────────────────────────────────────────────────────────


def test_a_stream_past_the_cap_ends_too_large_and_stores_nothing(world):
    rid = world.add()
    store = _Store(world)
    _run(world, _Driver(world, fetch_error="too_large"), store=store)
    assert world.rows[rid].fetch_state == "too_large" and store.objects == {}


def test_bytes_over_the_cap_from_a_driver_are_refused(world):
    rid = world.add(kind="sticker")
    store = _Store(world)
    _run(world, _Driver(world, mime="image/webp",
                        data=b"x" * (org_media.SIZE_CAPS["sticker"] + 1)), store=store)
    assert world.rows[rid].fetch_state == "too_large" and store.objects == {}


def test_the_sweep_stops_the_stream_of_the_real_driver_at_the_cap(world):
    """The sweep with the REAL Cloud API driver. The body has no length, so
    only the cap in the stream can stop it. The rest of the body is never
    read, and nothing is stored."""
    rid = world.add(kind="sticker")
    cap = org_media.SIZE_CAPS["sticker"]
    chunk = 16 * 1024
    pulled = {"n": 0}

    async def _body():
        for _ in range(10 * cap // chunk):
            pulled["n"] += 1
            yield b"x" * chunk

    async def _h(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"url": _URL, "mime_type": "image/webp"})
        return httpx.Response(200, content=_body())

    p, seen = _provider(_h)
    store = _Store(world)

    async def _get(org: str, account_id: str) -> WhatsAppCloudProvider:
        return p

    asyncio.run(org_media.fetch_org(_ORG, store=store, clock=_Clock(0.0), driver_for_=_get))
    assert world.rows[rid].fetch_state == "too_large" and store.objects == {}
    assert [r.url.host for r in seen] == ["graph.facebook.com", "lookaside.fbsbx.com"]
    limit = cap // chunk + 2
    assert pulled["n"] <= limit, f"the stream read {pulled['n']} chunks, the cap is {limit}"


def test_a_driver_with_no_two_step_fetch_ends_failed(world):
    rid = world.add()
    _run(world, _Driver(world, resolve_error="driver_unsupported"))
    row = world.rows[rid]
    assert (row.fetch_state, row.fetch_error) == ("failed", "driver_unsupported")


def test_a_get_that_never_ends_is_a_fault(world, monkeypatch):
    rid = world.add()
    monkeypatch.setattr(org_media, "FETCH_TOTAL_S", 0.01)

    class _Slow(_Driver):
        async def fetch_media_url(self, url, *, max_bytes):
            await asyncio.sleep(5)
            return b""

    _run(world, _Slow(world))
    assert (world.rows[rid].fetch_tries, world.rows[rid].fetch_error) == (1, "timeout")


# ── The hash ────────────────────────────────────────────────────────────────


def test_a_sha256_that_does_not_match_ends_hash_mismatch_and_stores_nothing(world):
    rid = world.add(sha256=hashlib.sha256(b"other bytes").hexdigest())
    store = _Store(world)
    _run(world, _Driver(world), store=store)
    assert world.rows[rid].fetch_state == "hash_mismatch" and store.objects == {}


@pytest.mark.parametrize("form", ["hex", "HEX", "b64", "b64url_nopad"])
def test_a_matching_sha256_in_hex_or_base64_is_stored(world, form):
    digest = hashlib.sha256(_BYTES).digest()
    value = {
        "hex": digest.hex(), "HEX": digest.hex().upper(),
        "b64": base64.b64encode(digest).decode(),
        "b64url_nopad": base64.urlsafe_b64encode(digest).decode().rstrip("="),
    }[form]
    rid = world.add(sha256=value)
    _run(world, _Driver(world))
    assert world.rows[rid].fetch_state == "stored"


def test_a_row_with_no_sha256_is_stored_with_no_hash_check(world):
    rid = world.add(sha256=None)
    _run(world, _Driver(world))
    assert world.rows[rid].fetch_state == "stored"


# ── The try count (the poison-row rule) ─────────────────────────────────────


@pytest.mark.parametrize("reason", ["http_error", "transport_error", "bad_reply", "redirect"])
def test_the_third_fault_ends_the_row_failed(world, reason):
    rid = world.add()
    for n in (1, 2):
        _run(world, _Driver(world, resolve_error=reason))
        assert (world.rows[rid].fetch_state, world.rows[rid].fetch_tries) == (None, n)
    _run(world, _Driver(world, resolve_error=reason))
    row = world.rows[rid]
    assert (row.fetch_state, row.fetch_tries, row.fetch_error) == ("failed", 3, reason)


def test_a_poison_row_does_not_block_a_newer_row(world):
    old = world.add(age=timedelta(minutes=5))
    new = world.add(age=timedelta(minutes=1))

    class _OneBad(_Driver):
        async def fetch_media_url(self, url, *, max_bytes):
            if not any(c == ("fetch", "bad") for c in self.w.driver_calls):
                self.w.driver_calls.append(("fetch", "bad"))
                raise MediaFetchError("http_error")
            return await super().fetch_media_url(url, max_bytes=max_bytes)

    _run(world, _OneBad(world))
    assert world.rows[old].fetch_tries == 1 and world.rows[old].fetch_state is None
    assert world.rows[new].fetch_state == "stored"


def test_an_error_of_the_code_is_a_try_and_never_stops_the_pass(world):
    world.add()

    class _Broken(_Driver):
        async def resolve_media(self, wa_media_id):
            raise KeyError(_TOKEN)

    counts = _run(world, _Broken(world))
    assert counts["fault"] == 1
    (row,) = world.rows.values()
    assert (row.fetch_tries, row.fetch_error) == (1, "error")


def test_a_driver_that_cannot_be_built_is_a_fault(world):
    rid = world.add()

    async def _no_driver(org, account_id):
        raise RuntimeError("decrypt failed")

    asyncio.run(org_media.fetch_org(_ORG, store=_Store(world), clock=_Clock(0.0),
                                    driver_for_=_no_driver))
    assert (world.rows[rid].fetch_tries, world.rows[rid].fetch_error) == (1, "driver_unavailable")


def test_a_store_fault_is_a_try(world, monkeypatch):
    rid = world.add()
    store = _Store(world)

    async def _boom(*a, **k):
        raise OSError("bucket down")

    monkeypatch.setattr(store, "put", _boom)
    _run(world, _Driver(world), store=store)
    assert (world.rows[rid].fetch_tries, world.rows[rid].fetch_error) == (1, "store_error")


def test_a_fault_writes_only_a_listed_code():
    assert org_media.fault_code("http_error") == "http_error"
    assert org_media.fault_code(f"Bearer {_TOKEN}") == "fetch_fault"


# ── The logs ────────────────────────────────────────────────────────────────


#: What no stdlib log line may hold. The host of a media URL may stay, the
#: path and the query of the URL may not.
_LOG_SECRETS = (_TOKEN, _URL, "SECRETHASH", "whatsapp_business", "mid=", _WAMID, _MEDIA_ID)
#: Synthetic httpcore lines, in the shape of ``httpcore._trace``. httpcore
#: logs at DEBUG, and a fake transport makes no httpcore line of its own.
_HTTPCORE_LINES = (
    ("httpcore.http11", "receive_response_headers.complete return_value="
     f"(b'HTTP/1.1', 302, b'Found', [(b'Location', b'{_URL}')])"),
    ("httpcore.connection", "connect_tcp.started host='graph.facebook.com' "
     f"port=443 path='https://graph.facebook.com/v21.0/{_MEDIA_ID}'"),
)


def _driver_runs(world: _World) -> None:
    """The REAL Cloud API driver on a fake transport: in the sweep, then
    alone, with a 200, a redirect and a Graph 500. httpx logs each request."""
    p, seen = _provider(_graph())

    async def _get(org: str, account_id: str) -> WhatsAppCloudProvider:
        return p

    world.add()
    asyncio.run(org_media.fetch_org(_ORG, store=_Store(world), clock=_Clock(0.0),
                                    driver_for_=_get))
    asyncio.run(p.download_media(_MEDIA_ID))

    async def _odd(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.facebook.com":
            return httpx.Response(500, text=f"error {_URL} {_TOKEN}")
        return httpx.Response(302, headers={"location": _URL})

    q, _seen = _provider(_odd)
    for call in (lambda: q.resolve_media(_MEDIA_ID),
                 lambda: q.fetch_media_url(_URL, max_bytes=100)):
        with pytest.raises(MediaFetchError):
            asyncio.run(call())
    assert len(seen) >= 4


def test_no_log_line_holds_the_token_the_url_the_media_id_or_a_wamid(world, caplog):
    caplog.set_level(logging.DEBUG)
    for name in ("httpx", "httpcore.http11", "httpcore.connection"):
        caplog.set_level(logging.DEBUG, logger=name)
    with structlog.testing.capture_logs() as logs:
        world.add()
        _run(world, _Driver(world))
        world.add(sha256="00")
        _run(world, _Driver(world))
        world.add()
        _run(world, _Driver(world, resolve_error="http_error"))
        world.add()

        class _Bad(_Driver):
            async def resolve_media(self, wa_media_id):
                raise RuntimeError(f"{_TOKEN} {_URL} {_WAMID} {_MEDIA_ID}")

        _run(world, _Bad(world))
        world.add()
        _run(world, _Driver(world, url="https://evil.example/" + _TOKEN))
        _driver_runs(world)
        for name, line in _HTTPCORE_LINES:
            logging.getLogger(name).debug(line)
    assert logs
    text_ = repr(logs)
    for secret in (_TOKEN, _URL, "lookaside", "SECRETHASH", _WAMID, _MEDIA_ID):
        assert secret not in text_, secret
    for row in world.rows.values():
        assert _URL not in repr(vars(row)) and _TOKEN not in repr(vars(row))
    # The stdlib lines (F1): httpx logged each request, and httpcore got its
    # lines, so the check below reads real lines and is not empty.
    names = {r.name for r in caplog.records}
    assert "httpx" in names and {"httpcore.http11", "httpcore.connection"} <= names
    assert "HTTP Request: GET https://graph.facebook.com/" in caplog.text
    stdlib = caplog.text + "\n".join(r.getMessage() for r in caplog.records)
    for secret in _LOG_SECRETS:
        assert secret not in stdlib, secret


#: The child of the test below: the REAL ``configure_logging`` of the
#: gateway, then the real driver on a fake transport.
_LOG_CHILD = """
import ast, asyncio, logging, sys
import httpx
from acb_common import configure_logging
from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider

configure_logging(sys.argv[1])
token, media_id, url = sys.argv[2:5]

async def handler(request):
    if request.url.host == "graph.facebook.com":
        return httpx.Response(200, json={"url": url, "mime_type": "image/jpeg"})
    return httpx.Response(200, content=b"bytes")

async def main():
    p = WhatsAppCloudProvider({"access_token": token, "phone_number_id": "1234567"})
    p._media_transport = httpx.MockTransport(handler)
    ref = await p.resolve_media(media_id)
    await p.fetch_media_url(ref.url, max_bytes=1000)

asyncio.run(main())
for name, line in ast.literal_eval(sys.argv[5]):
    logging.getLogger(name).debug(line)
print("child-done", flush=True)
"""


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_the_real_log_setup_of_the_gateway_writes_no_url_and_no_media_id(level):
    """F1: the gateway calls ``configure_logging`` (main.py), and it puts the
    root logger at INFO. So httpx writes its request line to the journal.
    The output of a child process holds the line, with no URL and no id."""
    import subprocess
    import sys

    out = subprocess.run(
        [sys.executable, "-c", _LOG_CHILD, level, _TOKEN, _MEDIA_ID, _URL,
         repr(_HTTPCORE_LINES)],
        capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=_ROOT,
        check=False)
    text_ = out.stdout + out.stderr
    assert out.returncode == 0, text_
    assert "child-done" in out.stdout
    for secret in _LOG_SECRETS:
        assert secret not in text_, f"{secret!r} is in the log output:\n{text_}"
    # The lines are there, so the check above read real output.
    assert "HTTP Request: GET https://graph.facebook.com/v21.0/[redacted]" in text_, text_
    assert "HTTP Request: GET https://lookaside.fbsbx.com/[redacted]" in text_, text_
    if level == "DEBUG":
        assert "receive_response_headers.complete" in text_, text_


def test_a_media_ref_hides_its_url_in_repr():
    ref = MediaRef(url=_URL, mime_type="image/jpeg")
    assert _URL not in repr(ref) and "SECRETHASH" not in repr(ref)


# ── The Cloud API driver, on a fake transport ───────────────────────────────


def _provider(handler) -> tuple[WhatsAppCloudProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    async def _h(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return await handler(request)

    p = WhatsAppCloudProvider({"access_token": _TOKEN, "phone_number_id": "1234567"})
    p._media_transport = httpx.MockTransport(_h)
    return p, seen


def _graph(url: str = _URL, **more: Any):
    async def _h(request: httpx.Request) -> httpx.Response:
        if request.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"url": url, "mime_type": "image/jpeg",
                                             "sha256": "ab", "file_size": 210, **more})
        return httpx.Response(200, content=_BYTES)
    return _h


def test_the_resolve_is_one_graph_read_with_the_bearer():
    p, seen = _provider(_graph())
    ref = asyncio.run(p.resolve_media(_MEDIA_ID))
    assert (ref.url, ref.mime_type, ref.sha256, ref.file_size) == (_URL, "image/jpeg", "ab", 210)
    (req,) = seen
    assert str(req.url) == f"https://graph.facebook.com/v21.0/{_MEDIA_ID}"
    assert req.headers["authorization"] == f"Bearer {_TOKEN}"


@pytest.mark.parametrize("media_id", ["12a", "1/../me", "1?fields=x", "", "١٢٣", 123])
def test_the_driver_refuses_a_media_id_that_is_not_digits_before_any_call(media_id):
    p, seen = _provider(_graph())
    with pytest.raises(MediaFetchError) as err:
        asyncio.run(p.resolve_media(media_id))
    assert err.value.reason == "bad_media_id" and seen == []


@pytest.mark.parametrize("url", [
    "http://lookaside.fbsbx.com/x", "https://evil.example/x",
    "https://lookaside.fbsbx.com@evil.example/x", "https://lookaside.fbsbx.com:444/x",
    "https://lookaside.fbsbx.com.evil.example/x", "", "not a url", None,
    "https://xn--a-.fbsbx.com/x", "https://xn--ls8h.fbsbx.com/x",
])
def test_the_driver_sends_no_get_and_no_token_off_the_allow_list(url):
    p, seen = _provider(_graph())
    with pytest.raises(MediaFetchError) as err:
        asyncio.run(p.fetch_media_url(url, max_bytes=1000))
    assert err.value.reason == "bad_media_host" and seen == []


def test_the_driver_follows_no_redirect():
    async def _h(request: httpx.Request) -> httpx.Response:
        if request.url.host == "lookaside.fbsbx.com":
            return httpx.Response(302, headers={"location": "https://evil.example/steal"})
        return httpx.Response(200, content=b"stolen")

    p, seen = _provider(_h)
    with pytest.raises(MediaFetchError) as err:
        asyncio.run(p.fetch_media_url(_URL, max_bytes=1000))
    assert err.value.reason == "redirect"
    assert [r.url.host for r in seen] == ["lookaside.fbsbx.com"]
    # The Graph read follows no redirect either.
    p2, seen2 = _provider(_h)
    p2._media_transport = httpx.MockTransport(
        lambda r: (seen2.append(r), httpx.Response(301, headers={"location": _URL}))[1])
    with pytest.raises(MediaFetchError) as err2:
        asyncio.run(p2.resolve_media(_MEDIA_ID))
    assert err2.value.reason == "http_error" and len(seen2) == 1


def test_the_stream_stops_at_the_cap():
    pulled = {"n": 0}

    async def _body():
        for _ in range(1000):
            pulled["n"] += 1
            yield b"x" * 1024

    async def _h(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=_body())

    p, _seen = _provider(_h)
    with pytest.raises(MediaFetchError) as err:
        asyncio.run(p.fetch_media_url(_URL, max_bytes=10 * 1024))
    assert err.value.reason == "too_large"
    assert pulled["n"] <= 12, f"the stream read {pulled['n']} chunks past a cap of 10"


def test_a_declared_length_over_the_cap_reads_no_body():
    pulled = {"n": 0}

    async def _body():
        pulled["n"] += 1
        yield b"x" * 10

    async def _h(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=_body(), headers={"content-length": "999999"})

    p, _seen = _provider(_h)
    with pytest.raises(MediaFetchError) as err:
        asyncio.run(p.fetch_media_url(_URL, max_bytes=1000))
    assert err.value.reason == "too_large" and pulled["n"] == 0


def test_a_body_inside_the_cap_comes_back_whole():
    p, seen = _provider(_graph())
    assert asyncio.run(p.fetch_media_url(_URL, max_bytes=len(_BYTES))) == _BYTES
    assert seen[0].headers["authorization"] == f"Bearer {_TOKEN}"


@pytest.mark.parametrize("make", ["status", "transport", "json", "no_url"])
def test_no_driver_error_holds_the_token_the_url_or_a_graph_body(make):
    body = f"error for {_URL} token {_TOKEN} {_WAMID}"

    async def _h(request: httpx.Request) -> httpx.Response:
        if make == "transport":
            raise httpx.ConnectError(f"failed {request.url} {_TOKEN}", request=request)
        if make == "status":
            return httpx.Response(500, text=body)
        if make == "json":
            return httpx.Response(200, text=body)
        return httpx.Response(200, json={"error": body})

    p, _seen = _provider(_h)
    for call in (lambda: p.resolve_media(_MEDIA_ID),
                 lambda: p.fetch_media_url(_URL, max_bytes=100)):
        try:
            asyncio.run(call())
        except MediaFetchError as exc:
            assert exc.__cause__ is None and exc.__context__ is None
            text_ = f"{exc} {exc!r} {exc.args}"
            for secret in (_TOKEN, _URL, "lookaside", _WAMID):
                assert secret not in text_
        else:  # the GET of a 200 with a body succeeds
            assert make in ("json", "no_url")


def test_download_media_keeps_its_call_shape_for_the_member_path():
    from whatsapp_ingestion.providers.base import BaseWhatsAppProvider
    from whatsapp_ingestion.providers.bridge import BridgeProvider

    sig = inspect.signature(WhatsAppCloudProvider.download_media)
    assert sig.parameters["max_bytes"].kind is inspect.Parameter.KEYWORD_ONLY
    assert sig.parameters["max_bytes"].default == MEDIA_MAX_BYTES
    assert list(inspect.signature(BridgeProvider.download_media).parameters) == [
        "self", "wa_media_id"]
    assert list(inspect.signature(BaseWhatsAppProvider.download_media).parameters) == [
        "self", "wa_media_id"]
    p, seen = _provider(_graph())
    data, mime = asyncio.run(p.download_media(_MEDIA_ID))
    assert (data, mime) == (_BYTES, "image/jpeg")
    assert [r.url.host for r in seen] == ["graph.facebook.com", "lookaside.fbsbx.com"]


def test_the_base_driver_has_no_two_step_fetch():
    from whatsapp_ingestion.providers.bridge import BridgeProvider

    b = BridgeProvider.__new__(BridgeProvider)
    for call in (lambda: b.resolve_media("1"), lambda: b.fetch_media_url(_URL, max_bytes=1)):
        with pytest.raises(MediaFetchError) as err:
            asyncio.run(call())
        assert err.value.reason == "driver_unsupported"


# ── The production store adapter ────────────────────────────────────────────


def test_the_production_store_calls_put_bytes_with_the_whatsapp_slug(monkeypatch):
    from acb_common import object_store
    from acb_common.db import bind_tenant, release_tenant

    calls: list[tuple[str, int, str]] = []
    monkeypatch.setattr(object_store, "enabled", lambda: True)

    def _sync_put(key: str, data: bytes, content_type: str):
        calls.append((key, len(data), content_type))
        return object_store.StoredObject(key, len(data), content_type,
                                         hashlib.sha256(data).hexdigest())

    monkeypatch.setattr(object_store, "_sync_put_bytes", _sync_put)
    token = bind_tenant(_ORG)
    try:
        key = asyncio.run(org_media.ObjectStoreMedia().put(
            _BYTES, content_type="image/jpeg", organization_id=_ORG, max_bytes=1000))
    finally:
        release_tenant(token)
    assert re.fullmatch(rf"{_ORG}/whatsapp/[0-9a-f]{{32}}", key)
    assert calls == [(key, len(_BYTES), "image/jpeg")]


def test_the_production_store_turns_a_disabled_store_into_store_off(monkeypatch):
    from acb_common import object_store

    monkeypatch.setattr(object_store, "enabled", lambda: False)
    store = org_media.ObjectStoreMedia()
    assert store.enabled() is False
    with pytest.raises(org_media.StoreOff):
        asyncio.run(store.put(b"x", content_type="image/jpeg", organization_id=_ORG,
                              max_bytes=10))


def test_the_store_adapter_has_two_implementations_only():
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    impls = {n.name for n in tree.body if isinstance(n, ast.ClassDef)
             and {"put", "enabled"} <= {f.name for f in n.body
                                        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}}
    assert impls == {"MediaStore", "ObjectStoreMedia"}
    here = {n.name for n in ast.parse(Path(__file__).read_text(encoding="utf-8")).body
            if isinstance(n, ast.ClassDef) and n.name == "_Store"}
    assert here == {"_Store"}


# ── The structure ───────────────────────────────────────────────────────────

_REFUSED_IMPORTS = ("acb_stt", "boto3", "botocore", "aioboto3", "aiobotocore", "minio",
                    "s3fs", "smart_open", "google.cloud.storage")


def _imports(src: str) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            found.append(base)
            found += [f"{base}.{a.name}" for a in node.names]
        elif (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "__import__") or (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "import_module"):
            found += [a.value for a in node.args if isinstance(a, ast.Constant)
                      and isinstance(a.value, str)]
    return found


def test_the_module_imports_no_stt_no_s3_client_and_no_credit_code():
    src = _MODULE.read_text(encoding="utf-8")
    names = _imports(src)
    for name in names:
        assert not name.startswith(_REFUSED_IMPORTS), name
        assert "credit" not in name and "metering" not in name and "billing" not in name, name
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) in (
                "client", "resource"):
            raise AssertionError("the module builds a client of its own")


def test_the_import_scan_sees_each_form():
    for src in ("import boto3", "from acb_stt import x", "__import__('boto3')",
                "import importlib\nimportlib.import_module('acb_stt')",
                "from acb_common import credits"):
        names = _imports(src)
        assert any(n.startswith(_REFUSED_IMPORTS) or "credit" in n for n in names), src


def test_the_gateway_starts_and_stops_the_fetch_with_no_condition():
    src = _MAIN.read_text(encoding="utf-8")
    tree = ast.parse(src)
    awaited = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Await) and getattr(
                        getattr(sub.value, "func", None), "id", "").endswith("_wa_media_fetch"):
                    raise AssertionError("the fetch start or stop sits under an if")
        if isinstance(node, ast.Await) and isinstance(node.value, ast.Call):
            awaited.append(getattr(node.value.func, "id", ""))
    assert "start_wa_media_fetch" in awaited and "stop_wa_media_fetch" in awaited


def test_the_loop_runs_as_background_work(monkeypatch):
    from acb_common import db as shared

    seen: list[bool] = []

    async def _once(**kw):
        seen.append(shared._BACKGROUND.get())
        raise asyncio.CancelledError

    monkeypatch.setattr(org_media, "fetch_once", _once)

    async def go() -> None:
        task = asyncio.create_task(org_media._fetch_loop())
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(go())
    assert seen == [True]


def test_the_stop_has_a_bound_when_the_loop_ignores_the_cancel(monkeypatch):
    async def go() -> tuple[bool, float]:
        hold = {"on": True}

        async def stubborn() -> None:
            while True:
                try:
                    await asyncio.sleep(10)
                except asyncio.CancelledError:
                    if not hold["on"]:
                        raise

        task = asyncio.create_task(stubborn())
        monkeypatch.setattr(org_media, "_fetch_task", task)
        await asyncio.sleep(0)
        loop = asyncio.get_running_loop()
        start = loop.time()
        ended = await org_media.stop_fetch(timeout=0.05)
        took = loop.time() - start
        hold["on"] = False
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return ended, took

    ended, took = asyncio.run(go())
    assert ended is False and took < 1.0
    assert org_media.FETCH_STOP_S <= 0.2


def test_a_stop_with_no_loop_returns_at_once():
    assert asyncio.run(org_media.stop_fetch()) is True


def test_the_end_states_match_the_check_of_the_migration():
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
            if "wa_media_fetch_state" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    sql = hits[0].read_text(encoding="utf-8")
    check = re.search(r"CHECK \(fetch_state IN \(([^)]*)\)\)", sql)
    assert check is not None
    listed = set(re.findall(r"'([a-z_]+)'", check.group(1)))
    assert listed == set(org_media.END_STATES)
