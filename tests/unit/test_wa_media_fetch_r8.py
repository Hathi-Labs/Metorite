"""WS-WB WB-1d-1 — the media fetch of the org numbers, on a real database (R8).

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 (WB-1d-1). Task 4636.

This suite runs the REAL sweep (``org_media.fetch_org`` and ``fetch_once``),
the REAL read of the driver (``core._provider_for_account``) and the REAL
Cloud API driver. Meta is a fake transport (``httpx.MockTransport`` on
``WhatsAppCloudProvider._media_transport``), and the store is the in-memory
fake of ``test_wa_media_fetch.py``. It runs against the phase-4 catalog of
``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role
``acb_app_h3rls``. It skips nothing when a database is set. No test here
reaches Meta, the object store or a real person, and none spends a credit.

R7 fences named here:

* ``wa-media-migration``: the four columns, the CHECK of the end states, the
  default of 0 tries and the partial index. A second run changes nothing.
* ``wa-media-stored``: the object key goes to ``storage_path`` under the
  bound org. No column holds the URL. ``transcription_status`` stays as
  ingest wrote it.
* ``wa-media-ends``: each end state on a real row.
* ``wa-media-poison``: the third fault ends the row ``failed``.
* ``wa-media-cap``: the stream of the real driver stops at the cap, and the
  rest of the body is never read.
* ``wa-media-deadline``: a URL past the deadline sends no GET, and a slow
  GET stops when the life of the URL ends.
* ``wa-media-logs``: no structlog line, no stdlib line and no line of the
  real ``configure_logging`` holds the URL, the media id or the token.
* ``wa-media-tenant``: org B cannot read or write a media row of org A, and
  the pass of org B leaves the rows of org A as they are.
* ``wa-media-dark``: with the flag off, nothing is read and no request goes.
* ``wa-media-session``: no connection is checked out while Meta answers.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_wa_media_fetch_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import subprocess
import sys
import types
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.whatsapp", reason="gateway not installed")

import httpx
import structlog
from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted`` and ``app_engine`` are fixtures used by name, so the import is
# load-bearing even though ruff reads it as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_wa_media_fetch import _Clock, _Store

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_TOKEN = "EAAG-wb1d1-r8-token"
_URL = "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=77&hash=R8SECRET"
_BYTES = b"\x89PNG\r\n\x1a\n" + b"r8-png" * 50


def _migration() -> Path:
    """The WB-1d-1 migration, found by CONTENT and never by number (R1)."""
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
            if "wa_media_fetch_open_idx" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, f"expected one WB-1d-1 migration, found {hits}"
    return hits[0]


def _digits(n: int = 15) -> str:
    return str(uuid.uuid4().int)[:n]


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _one(p: Any, sql: str, **params: Any) -> Any:
    with p.admin_engine.connect() as c:
        return c.execute(text(sql), params).first()


def _url(p: Any) -> str:
    return p.app_url.render_as_string(hide_password=False)


class _KeyStore:
    def encrypt(self, raw: str) -> str:
        return raw

    def decrypt(self, raw: str) -> str:
        return raw


class _Meta:
    """The fake Meta of the two media steps. It records each request, and it
    reads the checked-out connections of the pool at each one."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.checked_out: list[int] = []
        self.graph: dict[str, Any] = {"url": _URL, "mime_type": "image/png"}
        self.graph_status = 200
        #: Bytes, or a function that returns an async iterator of chunks.
        self.body: Any = _BYTES

    def handler(self, request: httpx.Request) -> httpx.Response:
        from acb_common import db as shared

        self.requests.append(request)
        self.checked_out.append(shared.get_engine().pool.checkedout())
        if request.url.host == "graph.facebook.com":
            if self.graph_status != 200:
                return httpx.Response(self.graph_status, text=f"error {_TOKEN}")
            return httpx.Response(200, json=self.graph)
        body = self.body() if callable(self.body) else self.body
        return httpx.Response(200, content=body)


@pytest.fixture()
def meta(monkeypatch: pytest.MonkeyPatch) -> _Meta:
    from acb_llm import key_store
    from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider

    fake = _Meta()
    monkeypatch.setattr(WhatsAppCloudProvider, "_media_transport",
                        httpx.MockTransport(fake.handler))
    monkeypatch.setattr(key_store, "get_key_store", lambda: _KeyStore())
    return fake


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "whatsapp_bots_orgs", value, raising=False)


class W:
    """One number with one chat, in one org."""

    def __init__(self, p: Any, org: str, *, owner_kind: str = "org") -> None:
        self.p, self.org = p, org
        creds = json.dumps({"access_token": _TOKEN, "phone_number_id": _digits()})
        with p.admin_engine.begin() as c:
            if owner_kind == "org":
                self.account = str(c.execute(text(
                    "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, "
                    "phone_number_id, waba_id, credentials_encrypted, provider, sync_status, "
                    "organization_id, waba_verified_at) VALUES ('org', NULL, '+91 98765 43210', "
                    ":p, :w, :cr, 'cloud_api', 'live', CAST(:o AS uuid), now()) RETURNING id"),
                    {"p": _digits(), "w": _digits(), "cr": creds, "o": org}).scalar_one())
            else:
                self.account = str(c.execute(text(
                    "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, "
                    "phone_number_id, credentials_encrypted, provider, sync_status, "
                    "organization_id) VALUES ('member', 'member@wb1d1.test', '+91 90000 00000', "
                    ":p, :cr, 'cloud_api', 'live', CAST(:o AS uuid)) RETURNING id"),
                    {"p": _digits(), "cr": creds, "o": org}).scalar_one())
            self.chat = str(c.execute(text(
                "INSERT INTO wa_chats (account_id, wa_chat_id, kind, organization_id) "
                "VALUES (CAST(:a AS uuid), :w, 'dm', CAST(:o AS uuid)) RETURNING id"),
                {"a": self.account, "w": "91" + _digits(10), "o": org}).scalar_one())

    def media(self, *, kind: str = "image", media_id: str | None = None,
              sha256: str | None = None, age: timedelta = timedelta(minutes=1),
              transcription: str | None = None) -> str:
        with self.p.admin_engine.begin() as c:
            msg = str(c.execute(text(
                "INSERT INTO wa_messages (account_id, chat_id, wa_message_id, direction, "
                "sender, kind, body_text, sent_at, organization_id) VALUES "
                "(CAST(:a AS uuid), CAST(:c AS uuid), :w, 'in', '{}'::jsonb, :k, '', now(), "
                "CAST(:o AS uuid)) RETURNING id"),
                {"a": self.account, "c": self.chat, "w": f"wamid.r8{uuid.uuid4().hex}",
                 "k": kind, "o": self.org}).scalar_one())
            return str(c.execute(text(
                "INSERT INTO wa_media (message_id, wa_media_id, mime_type, sha256, "
                "transcription_status, created_at, organization_id) VALUES "
                "(CAST(:m AS uuid), :mid, 'image/png', :sha, :ts, :at, CAST(:o AS uuid)) "
                "RETURNING id"),
                {"m": msg, "mid": media_id or _digits(), "sha": sha256, "ts": transcription,
                 "at": datetime.now(UTC) - age, "o": self.org}).scalar_one())


def _row(p: Any, media: str) -> Any:
    return _one(p, "SELECT storage_path, fetch_state, fetch_error, fetch_tries, fetched_at, "
                "transcription_status, size_bytes, organization_id::text AS org, "
                "row_to_json(wa_media)::text AS whole FROM wa_media "
                "WHERE id = CAST(:i AS uuid)", i=media)


def _settle(p: Any) -> None:
    """End each open media row that an earlier test left, so no test reads
    the rows of another."""
    _exec(p, "UPDATE wa_media SET fetch_state = 'failed', fetch_error = 'test_settled' "
          "WHERE fetch_state IS NULL AND storage_path IS NULL")


async def _fetch(p: Any, org: str, store: _Store, clock: _Clock | None = None) -> dict:
    from gateway.routes.whatsapp import org_media

    async with tenant_engine_scope(_url(p)):
        return await asyncio.wait_for(org_media.fetch_org(
            org, store=store, clock=clock or _Clock(0.0)), timeout=120)


def _run(p: Any, org: str, store: _Store | None = None, clock: _Clock | None = None) -> dict:
    return asyncio.run(_fetch(p, org, store or _store(), clock))


def _store(on: bool = True) -> _Store:
    return _Store(types.SimpleNamespace(open=0), on=on)


@pytest.fixture()
def world(promoted, monkeypatch, meta):  # noqa: F811
    p = promoted
    _settle(p)
    _flag(monkeypatch, f"{p.org_a},{p.org_b}")
    yield W(p, p.org_a)
    _settle(p)


# ── wa-media-migration ──────────────────────────────────────────────────────


def _assert_non_priv(app_eng) -> None:
    with app_eng.connect() as c:
        role = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed")


def test_the_suite_runs_as_a_role_with_no_bypass(promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    with app_engine.connect() as c:
        assert c.execute(text("SELECT current_user")).scalar() == _APP_ROLE


def test_the_migration_adds_the_columns_the_check_and_the_index(promoted):  # noqa: F811
    p = promoted
    cols = {r.column_name: r for r in p.admin_engine.connect().execute(text(
        "SELECT column_name, data_type, is_nullable, column_default FROM "
        "information_schema.columns WHERE table_name = 'wa_media' AND column_name IN "
        "('fetch_state', 'fetch_error', 'fetch_tries', 'fetched_at')")).all()}
    assert set(cols) == {"fetch_state", "fetch_error", "fetch_tries", "fetched_at"}
    assert cols["fetch_state"].is_nullable == "YES" and cols["fetch_error"].is_nullable == "YES"
    assert cols["fetched_at"].data_type == "timestamp with time zone"
    assert cols["fetch_tries"].is_nullable == "NO" and cols["fetch_tries"].column_default == "0"
    idx = _one(p, "SELECT indexdef FROM pg_indexes WHERE indexname = 'wa_media_fetch_open_idx'")
    assert idx is not None and "(created_at)" in idx.indexdef
    assert "storage_path IS NULL" in idx.indexdef and "fetch_state IS NULL" in idx.indexdef
    src = _migration().read_text(encoding="utf-8")
    assert "SET lock_timeout" in src
    # A second run changes nothing and raises nothing.
    raw = p.admin_engine.raw_connection()
    try:
        raw.dbapi_connection.autocommit = True
        with raw.dbapi_connection.cursor() as cur:
            cur.execute(src)
    finally:
        raw.close()


def test_the_check_refuses_a_state_that_is_not_an_end_state(world):
    media = world.media()
    with pytest.raises(Exception) as err, world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE wa_media SET fetch_state = 'running' "
                       "WHERE id = CAST(:i AS uuid)"), {"i": media})
    assert "wa_media_fetch_state" in str(err.value)
    row = _row(world.p, media)
    assert (row.fetch_state, row.fetch_tries) == (None, 0)


# ── wa-media-stored ─────────────────────────────────────────────────────────


def _log_secrets(media_id: str) -> tuple[str, ...]:
    """What no stdlib log line may hold. The host of the URL may stay."""
    return (_URL, "R8SECRET", "whatsapp_business", "mid=", _TOKEN, media_id)


def test_a_row_is_stored_under_the_bound_org(world, meta, caplog):
    mid = _digits()
    media = world.media(kind="voice", transcription="pending", media_id=mid)
    meta.graph["mime_type"] = "audio/ogg; codecs=opus"
    store = _store()
    # wa-media-logs (F1): the stdlib lines too. The root logger at INFO, as
    # in the gateway, and httpx and httpcore at DEBUG.
    caplog.set_level(logging.INFO)
    for name in ("httpx", "httpcore.http11", "httpcore.connection"):
        caplog.set_level(logging.DEBUG, logger=name)
    with structlog.testing.capture_logs() as logs:
        counts = _run(world.p, world.org, store)
    assert "HTTP Request: GET https://graph.facebook.com/" in caplog.text
    assert "HTTP Request: GET https://lookaside.fbsbx.com/" in caplog.text
    stdlib = caplog.text + "\n".join(r.getMessage() for r in caplog.records)
    for secret in _log_secrets(mid):
        assert secret not in stdlib, secret
    assert counts == {"rows": 1, "stored": 1}, (counts, logs)
    row = _row(world.p, media)
    assert row.fetch_state == "stored" and row.fetch_tries == 0 and row.fetched_at
    assert row.storage_path.startswith(f"{world.org}/whatsapp/")
    assert store.objects[row.storage_path] == _BYTES
    assert row.size_bytes == len(_BYTES)
    assert row.transcription_status == "pending"
    # One resolve and one GET, and the GET went to the allowed host.
    assert [r.url.host for r in meta.requests] == ["graph.facebook.com", "lookaside.fbsbx.com"]
    # wa-media-session: no connection was checked out while Meta answered.
    assert meta.checked_out == [0, 0]
    for secret in (_URL, "R8SECRET", "lookaside", _TOKEN):
        assert secret not in row.whole, secret
        assert secret not in repr(logs), secret


#: The child of the test below: the REAL ``configure_logging`` of the
#: gateway, then the REAL sweep on the database, with a fake Meta.
_SWEEP_CHILD = """
import asyncio, logging, sys
import httpx
from acb_common import configure_logging, get_settings, object_store
configure_logging(sys.argv[1])
from acb_llm import key_store
from gateway.routes.whatsapp import org_media
from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider

org, url, token = sys.argv[2:5]

class Keys:
    def encrypt(self, raw):
        return raw
    def decrypt(self, raw):
        return raw

class Store:
    def enabled(self):
        return True
    async def put(self, data, *, content_type, organization_id, max_bytes):
        return object_store.new_key(org_media.APP_SLUG, organization_id=organization_id)

def handler(request):
    if request.url.host == "graph.facebook.com":
        return httpx.Response(200, json={"url": url, "mime_type": "image/png"})
    return httpx.Response(200, content=b"r8-child-bytes")

# litellm (through acb_llm) puts the httpx logger at WARNING when it loads.
# The fence must not lean on that default of a third party, so the child
# takes it off, and httpx logs at the INFO of the root, as it would alone.
logging.getLogger("httpx").setLevel(logging.NOTSET)
key_store.get_key_store = lambda: Keys()
setattr(get_settings(), "whatsapp_bots_orgs", org)
WhatsAppCloudProvider._media_transport = httpx.MockTransport(handler)
counts = asyncio.run(org_media.fetch_org(org, store=Store()))
print("child-done", counts, flush=True)
"""


def test_the_real_log_setup_of_the_gateway_writes_no_url_and_no_media_id(world):
    """wa-media-logs (F1). The gateway calls ``configure_logging`` at INFO
    (main.py), so httpx writes its request line to the journal. A child
    process runs that set-up and the real sweep on this database. Its output
    holds the request lines, with no URL, no media id and no token."""
    mid = _digits()
    media = world.media(media_id=mid)
    env = {**os.environ, "DATABASE_URL": _url(world.p)}
    out = subprocess.run(
        [sys.executable, "-c", _SWEEP_CHILD, "INFO", world.org, _URL, _TOKEN],
        capture_output=True, text=True, encoding="utf-8", timeout=120, cwd=_ROOT,
        env=env, check=False)
    text_ = out.stdout + out.stderr
    assert out.returncode == 0, text_
    assert "child-done" in out.stdout, text_
    row = _row(world.p, media)
    assert row.fetch_state == "stored", text_
    for secret in _log_secrets(mid):
        assert secret not in text_, f"{secret!r} is in the log output:\n{text_}"
    # The lines are there, so the check above read real output.
    assert "HTTP Request: GET https://graph.facebook.com/v21.0/[redacted]" in text_, text_
    assert "HTTP Request: GET https://lookaside.fbsbx.com/[redacted]" in text_, text_


def test_a_member_row_of_the_same_org_is_not_read(world, meta):
    member = W(world.p, world.org, owner_kind="member")
    media = member.media()
    assert _run(world.p, world.org) == {"rows": 0}
    assert meta.requests == [] and _row(world.p, media).fetch_state is None
    _exec(world.p, "DELETE FROM wa_media WHERE id = CAST(:i AS uuid)", i=media)


# ── wa-media-ends ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("case,state,code,requests", [
    ("bad_media_id", "bad_media_id", None, 0),
    ("bad_media_host", "bad_media_host", None, 1),
    ("http_host", "bad_media_host", None, 1),
    ("idna_host", "bad_media_host", None, 1),
    ("too_large", "too_large", None, 1),
    ("too_large_declared", "too_large", None, 2),
    ("bad_mime", "bad_mime", None, 1),
    ("hash_mismatch", "hash_mismatch", None, 2),
    ("store_off", "store_off", None, 0),
    ("expired", "failed", "media_id_expired", 0),
])
def test_each_end_state(world, meta, case, state, code, requests):
    from gateway.routes.whatsapp import org_media

    kw: dict[str, Any] = {}
    store = _store()
    if case == "bad_media_id":
        kw["media_id"] = "12ab"
    elif case == "bad_media_host":
        meta.graph["url"] = "https://evil.example/steal"
    elif case == "http_host":
        meta.graph["url"] = "http://lookaside.fbsbx.com/x"
    elif case == "idna_host":
        # ``url.host`` raises ``idna.IDNAError`` on this label (F2).
        meta.graph["url"] = "https://xn--a-.fbsbx.com/x"
    elif case == "too_large":
        meta.graph["file_size"] = org_media.SIZE_CAPS["image"] + 1
    elif case == "too_large_declared":
        # Bytes give the answer a Content-Length, so the driver reads no body.
        meta.body = b"x" * (org_media.SIZE_CAPS["image"] + 1)
    elif case == "bad_mime":
        meta.graph["mime_type"] = "text/html"
    elif case == "hash_mismatch":
        kw["sha256"] = hashlib.sha256(b"other").hexdigest()
    elif case == "store_off":
        store = _store(on=False)
    elif case == "expired":
        kw["age"] = org_media.MEDIA_ID_LIFE + timedelta(days=1)
    media = world.media(**kw)
    _run(world.p, world.org, store)
    row = _row(world.p, media)
    assert (row.fetch_state, row.fetch_error) == (state, code)
    assert row.storage_path is None and store.objects == {}
    assert len(meta.requests) == requests
    assert all(r.url.host in ("graph.facebook.com", "lookaside.fbsbx.com")
               for r in meta.requests)


def test_the_stream_stops_at_the_cap_and_reads_no_more_of_the_body(world, meta):
    """wa-media-cap (F6). The body has no length, so only the cap in the
    stream of the real driver can stop it. The sweep reads the cap and one
    chunk more, never the rest. The check after the GET cannot pass this test
    alone: it reads the length only after the whole body came in."""
    from gateway.routes.whatsapp import org_media

    cap = org_media.SIZE_CAPS["image"]
    chunk = 64 * 1024
    pulled = {"n": 0}

    async def _body():
        for _ in range(4 * cap // chunk):
            pulled["n"] += 1
            yield b"x" * chunk

    meta.body = _body
    store = _store()
    media = world.media()
    _run(world.p, world.org, store)
    row = _row(world.p, media)
    assert (row.fetch_state, row.fetch_error, row.storage_path) == ("too_large", None, None)
    assert store.objects == {}
    assert [r.url.host for r in meta.requests] == ["graph.facebook.com", "lookaside.fbsbx.com"]
    limit = cap // chunk + 2
    assert pulled["n"] <= limit, f"the stream read {pulled['n']} chunks, the cap is {limit}"


def test_a_matching_hash_is_stored(world, meta):
    media = world.media(sha256=hashlib.sha256(_BYTES).hexdigest())
    _run(world.p, world.org)
    assert _row(world.p, media).fetch_state == "stored"


# ── wa-media-poison ─────────────────────────────────────────────────────────


def test_the_third_fault_ends_the_row_failed(world, meta):
    media = world.media()
    meta.graph_status = 500
    for n in (1, 2):
        _run(world.p, world.org)
        row = _row(world.p, media)
        assert (row.fetch_state, row.fetch_tries, row.fetch_error) == (None, n, "http_error")
    _run(world.p, world.org)
    row = _row(world.p, media)
    assert (row.fetch_state, row.fetch_tries, row.fetch_error) == ("failed", 3, "http_error")
    assert row.fetched_at is not None and _TOKEN not in row.whole
    # A failed row is not read again.
    meta.requests.clear()
    assert _run(world.p, world.org) == {"rows": 0} and meta.requests == []


def test_a_url_past_the_deadline_adds_a_try_and_sends_no_get(world, meta):
    from gateway.routes.whatsapp import org_media

    media = world.media()
    _run(world.p, world.org, clock=_Clock(0.0, org_media.URL_DEADLINE_S + 1))
    row = _row(world.p, media)
    assert (row.fetch_state, row.fetch_tries, row.fetch_error) == (None, 1, "url_expired")
    assert [r.url.host for r in meta.requests] == ["graph.facebook.com"]


def test_a_get_that_runs_past_the_deadline_stops_at_it(world, meta):
    """wa-media-deadline (F4). The GET gets only the time that is left in the
    life of the URL. Here 0.2 s is left, and the body would take 10 s. The
    proof is an event: the sweep cancels the read, and the body never ends."""
    from gateway.routes.whatsapp import org_media

    events: list[str] = []

    async def _slow():
        yield b"x"
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            events.append("cancelled")
            raise
        events.append("ended")
        yield b"y"

    meta.body = _slow
    media = world.media()
    _run(world.p, world.org, clock=_Clock(0.0, org_media.URL_DEADLINE_S - 0.2))
    row = _row(world.p, media)
    assert (row.fetch_state, row.fetch_tries, row.fetch_error) == (None, 1, "url_expired")
    assert [r.url.host for r in meta.requests] == ["graph.facebook.com", "lookaside.fbsbx.com"]
    assert events == ["cancelled"], events


# ── wa-media-tenant ─────────────────────────────────────────────────────────


def test_org_b_cannot_read_or_write_a_media_row_of_org_a(world, meta):
    from gateway.db import bind_tenant, release_tenant, tenant_session
    from gateway.routes.whatsapp import org_media

    a_row = world.media()
    b = W(world.p, world.p.org_b)
    b_row = b.media()

    async def go() -> tuple[Any, ...]:
        async with tenant_engine_scope(_url(world.p)):
            token = bind_tenant(world.p.org_b)
            try:
                async with tenant_session(world.p.org_b) as db:
                    seen = (await db.execute(text(
                        "SELECT id FROM wa_media WHERE id = CAST(:i AS uuid)"),
                        {"i": a_row})).fetchall()
                    moved = (await db.execute(text(
                        "UPDATE wa_media SET storage_path = 'x' WHERE id = CAST(:i AS uuid)"),
                        {"i": a_row})).rowcount
                stored = await org_media.store_row(
                    world.p.org_b, a_row, f"{world.p.org_b}/whatsapp/{'0' * 32}", 1)
                ended = await org_media.end_row(world.p.org_b, a_row, "bad_mime", None)
                tried = await org_media.note_fault(world.p.org_b, a_row, "http_error")
                open_ = await org_media.open_rows(world.p.org_b)
            finally:
                release_tenant(token)
        return seen, moved, stored, ended, tried, open_

    seen, moved, stored, ended, tried, open_ = asyncio.run(go())
    assert seen == [] and moved == 0
    assert (stored, ended, tried) == (False, False, "gone")
    assert [str(r.id) for r in open_] == [b_row]
    row = _row(world.p, a_row)
    assert (row.storage_path, row.fetch_state, row.fetch_tries) == (None, None, 0)

    # The pass of org B stores its own row under its own org, and leaves A's.
    store = _store()
    _run(world.p, world.p.org_b, store)
    assert _row(world.p, a_row).fetch_state is None
    rb = _row(world.p, b_row)
    assert rb.fetch_state == "stored" and rb.org == world.p.org_b
    assert rb.storage_path.startswith(f"{world.p.org_b}/whatsapp/")
    # Then the pass of org A stores its row under org A.
    _run(world.p, world.org, store)
    ra = _row(world.p, a_row)
    assert ra.fetch_state == "stored" and ra.storage_path.startswith(f"{world.org}/whatsapp/")


# ── wa-media-dark ───────────────────────────────────────────────────────────


def test_with_the_flag_off_nothing_is_read_and_no_request_goes(world, meta, monkeypatch):
    from gateway.routes.whatsapp import org_media

    media = world.media()
    _flag(monkeypatch, "")

    async def go() -> int:
        async with tenant_engine_scope(_url(world.p)):
            return await org_media.fetch_once(store=_store(), clock=_Clock(0.0))

    assert asyncio.run(go()) == 0
    assert _run(world.p, world.org) == {"rows": 0}
    assert meta.requests == [] and _row(world.p, media).fetch_state is None
    # The flag names org B only: the pass of the flag leaves org A's row.
    _flag(monkeypatch, world.p.org_b)
    assert asyncio.run(go()) == 0
    assert meta.requests == [] and _row(world.p, media).fetch_state is None
