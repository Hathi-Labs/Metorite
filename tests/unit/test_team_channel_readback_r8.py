"""FO-74 (task 5107): the read-back of a team group, on a REAL database (R8).

Spec: ``project-docs/specs/front_office_apps.md`` §2.7 row FO-74 (D250).

This suite runs the REAL ``WaMessagesReader`` SQL of
``gateway.routes.whatsapp_channel.readback`` and the REAL
``InboxVoiceTranscriber`` writes, against the phase-4 catalog of
``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS role.
``tenant_engine_scope`` points the async engine at that role, so each read
passes FORCE row level security or fails. Only the STT provider and the
WhatsApp provider are fakes.

The world: org A holds two groups (A1 and A2) and one DM chat. Org B holds one
group (B1). The messages of each chat share the same times, so a read that
leaves its group shows at once.

R7 fences named here:

* ``fo74-r8-first-window``: 30 messages since the last answer give 30, and 51
  give the newest 50 (done-when 1).
* ``fo74-r8-quoted``: a reply to a message 3 days old gets that message
  (done-when 2).
* ``fo74-r8-cap``: paging stops at 500 messages and at 7 days (done-when 3).
* ``fo74-r8-one-group``: the tool reads no other group, no DM and no other
  org. A scope of org A that names the chat of org B reads nothing, and so
  does a scope of org B that names a chat of org A (done-when 4).
* ``fo74-r8-voice-once``: a voice note goes through STT once, and the text
  stays on ``wa_messages``.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=16 && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_readback_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import types
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.whatsapp_channel.readback")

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

pytestmark = _DB_GATE

#: The instant of each test. ``_pin_now`` sets it at the start of each test,
#: not at import: the seeds and the 7-day floor of the reader meet the
#: database clock, and CI runs a file up to 30 minutes after import (the
#: clock-flake fence, ``test_no_new_clock_flakes.py`` rule A).
NOW: datetime


@pytest.fixture(autouse=True)
def _pin_now() -> None:
    global NOW
    NOW = datetime.now(UTC).replace(microsecond=0)


def _digits(n: int = 15) -> str:
    return str(uuid.uuid4().int)[:n]


def _url(p: Any) -> str:
    return p.app_url.render_as_string(hide_password=False)


class World:
    """Two orgs, three groups and one DM chat, written as the superuser."""

    def __init__(self, p: Any) -> None:
        self.p = p
        self.accounts: list[str] = []
        self.acct_a = self._account(p.org_a)
        self.acct_b = self._account(p.org_b)
        self.a1 = self._chat(self.acct_a, p.org_a, "group")
        self.a2 = self._chat(self.acct_a, p.org_a, "group")
        self.a_dm = self._chat(self.acct_a, p.org_a, "dm")
        self.b1 = self._chat(self.acct_b, p.org_b, "group")
        self.chat_org = {self.a1: (self.acct_a, p.org_a), self.a2: (self.acct_a, p.org_a),
                         self.a_dm: (self.acct_a, p.org_a), self.b1: (self.acct_b, p.org_b)}

    def _account(self, org: str) -> str:
        with self.p.admin_engine.begin() as c:
            acct = str(c.execute(text(
                "INSERT INTO wa_accounts (owner_kind, user_id, phone_number, phone_number_id, "
                "waba_id, credentials_encrypted, provider, sync_status, organization_id) "
                "VALUES ('org', NULL, :ph, :p, :w, 'enc', 'cloud_api', 'live', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"ph": "+" + _digits(12), "p": _digits(), "w": _digits(), "o": org}).scalar_one())
        self.accounts.append(acct)
        return acct

    def _chat(self, acct: str, org: str, kind: str) -> str:
        with self.p.admin_engine.begin() as c:
            return str(c.execute(text(
                "INSERT INTO wa_chats (account_id, wa_chat_id, kind, organization_id) "
                "VALUES (CAST(:a AS uuid), :w, :k, CAST(:o AS uuid)) RETURNING id"),
                {"a": acct, "w": _digits(18), "k": kind, "o": org}).scalar_one())

    def msg(self, chat: str, at: datetime, *, body: str = "hello", direction: str = "in",
            kind: str = "text", voice: bool = False) -> str:
        """One message. Returns its ``wa_message_id``."""
        acct, org = self.chat_org[chat]
        wamid = f"wamid.fo74{uuid.uuid4().hex}"
        with self.p.admin_engine.begin() as c:
            mid = c.execute(text(
                "INSERT INTO wa_messages (account_id, chat_id, wa_message_id, direction, "
                "sender, kind, body_text, sent_at, organization_id) VALUES "
                "(CAST(:a AS uuid), CAST(:c AS uuid), :w, :d, "
                "jsonb_build_object('name', 'Asha', 'wa_id', '919800000000'), :k, :b, :t, "
                "CAST(:o AS uuid)) RETURNING id"),
                {"a": acct, "c": chat, "w": wamid, "d": direction, "k": kind, "b": body,
                 "t": at, "o": org}).scalar_one()
            if voice:
                c.execute(text(
                    "INSERT INTO wa_media (message_id, wa_media_id, mime_type, "
                    "transcription_status, organization_id) VALUES "
                    "(:m, :mid, 'audio/ogg', 'pending', CAST(:o AS uuid))"),
                    {"m": mid, "mid": _digits(), "o": org})
        return wamid

    def many(self, chat: str, n: int, start: datetime, step: timedelta, prefix: str = "m") -> None:
        """*n* messages in one statement: ``m0`` is the oldest."""
        acct, org = self.chat_org[chat]
        with self.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO wa_messages (account_id, chat_id, wa_message_id, direction, "
                "sender, kind, body_text, sent_at, organization_id) "
                "SELECT CAST(:a AS uuid), CAST(:c AS uuid), "
                "'wamid.fo74' || md5(random()::text || g::text), 'in', "
                "jsonb_build_object('name', 'Asha'), 'text', :pre || g::text, "
                "CAST(:s AS timestamptz) + g * CAST(:step AS interval), CAST(:o AS uuid) "
                "FROM generate_series(0, :n - 1) AS g"),
                {"a": acct, "c": chat, "pre": prefix, "s": start,
                 "step": f"{int(step.total_seconds())} seconds", "n": n, "o": org})

    def everywhere(self, n: int, start: datetime, step: timedelta) -> None:
        """The same *n* messages in each chat, with a prefix of its own."""
        for chat, pre in ((self.a1, "m"), (self.a2, "x"), (self.a_dm, "d"), (self.b1, "b")):
            self.many(chat, n, start, step, prefix=pre)

    def close(self) -> None:
        with self.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM wa_accounts WHERE id = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": self.accounts})


@pytest.fixture()
def world(promoted, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "whatsapp_group_readback_orgs",
                        f"{promoted.org_a},{promoted.org_b}", raising=False)
    w = World(promoted)
    yield w
    w.close()


async def _bound(p: Any, org: str, body: Any) -> Any:
    from acb_common.db import bind_tenant, release_tenant

    async with tenant_engine_scope(_url(p)):
        token = bind_tenant(org)
        try:
            return await asyncio.wait_for(body(), timeout=120)
        finally:
            release_tenant(token)


def _open(w: World, org: str, chat: str, *, tag: str | None = None,
          quoted: str | None = None, policy: Any = None, stt: Any = None) -> Any:
    from gateway.routes.whatsapp_channel import readback as rb

    class _Policy:
        async def policy(self, scope):
            return policy or rb.ReadbackPolicy()

    async def body():
        scope = rb.GroupScope.bound(chat)
        return await rb.open_tag_window(
            scope, tag_message_id=tag, quoted_message_id=quoted,
            policy_source=_Policy(), transcriber=stt, now=NOW)

    return asyncio.run(_bound(w.p, org, body))


def _page_all(w: World, org: str, window: Any) -> list[str]:
    from gateway.routes.whatsapp_channel import readback as rb

    async def body():
        outs = []
        for _ in range(20):
            outs.append(await rb.read_earlier_group_messages(window.run))
            if window.run.exhausted:
                break
        return outs

    return asyncio.run(_bound(w.p, org, body))


def _bodies(text_: str) -> list[str]:
    return [ln.split(": ", 1)[1] for ln in text_.split("\n")
            if ln.startswith("Asha, ") and ": " in ln]


def test_the_suite_runs_as_a_role_with_no_bypass(promoted, app_engine):  # noqa: F811
    with app_engine.connect() as c:
        role = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).first()
        assert c.execute(text("SELECT current_user")).scalar() == _APP_ROLE
    assert role is not None and not role[0] and not role[1]


# ── fo74-r8-first-window (done-when 1) ──────────────────────────────────────


@pytest.mark.parametrize("n,want", [(30, 30), (51, 50)])
def test_messages_since_the_last_answer(world, n, want):
    w, org = world, world.p.org_a
    start = NOW - timedelta(hours=3)
    w.msg(w.a1, start - timedelta(minutes=9), body="before the answer")
    w.msg(w.a1, start - timedelta(minutes=1), body="the answer", direction="out")
    w.everywhere(n, start, timedelta(seconds=30))
    tag = w.msg(w.a1, NOW - timedelta(minutes=1), body="@bot what now")
    window = _open(w, org, w.a1, tag=tag)
    assert [m.text for m in window.messages] == [f"m{i}" for i in range(n - want, n)]
    assert {m.chat_id for m in window.messages} == {w.a1}


# ── fo74-r8-quoted (done-when 2) ────────────────────────────────────────────


def test_a_reply_to_a_message_three_days_old_gets_that_message(world):
    w, org = world, world.p.org_a
    old = w.msg(w.a1, NOW - timedelta(days=3), body="the order list")
    w.msg(w.a1, NOW - timedelta(hours=1), body="the answer", direction="out")
    tag = w.msg(w.a1, NOW - timedelta(minutes=1), body="@bot do it")
    window = _open(w, org, w.a1, tag=tag, quoted=old)
    assert window.quoted is not None and window.quoted.text == "the order list"
    assert window.messages == ()


def test_a_quoted_message_of_another_group_or_org_never_comes(world):
    w, org = world, world.p.org_a
    other = w.msg(w.a2, NOW - timedelta(days=1), body="group two")
    foreign = w.msg(w.b1, NOW - timedelta(days=1), body="org b")
    assert _open(w, org, w.a1, quoted=other).quoted is None
    assert _open(w, org, w.a1, quoted=foreign).quoted is None


# ── fo74-r8-cap (done-when 3) ───────────────────────────────────────────────


def test_paging_stops_at_five_hundred_messages(world):
    w, org = world, world.p.org_a
    w.many(w.a1, 600, NOW - timedelta(hours=10), timedelta(seconds=30))
    window = _open(w, org, w.a1)
    outs = _page_all(w, org, window)
    assert window.run.read == 500 and window.run.exhausted
    assert len(outs) == 9
    seen = [m.text for m in window.messages] + [b for o in outs for b in _bodies(o)]
    assert seen[:50] == [f"m{i}" for i in range(550, 600)]
    assert sorted(seen) == sorted(f"m{i}" for i in range(100, 600))


def test_paging_stops_at_seven_days(world):
    w, org = world, world.p.org_a
    w.many(w.a1, 240, NOW - timedelta(days=10), timedelta(hours=1))
    window = _open(w, org, w.a1)
    _page_all(w, org, window)
    floor = NOW - timedelta(days=7)
    assert window.run.exhausted and window.run.read < 500
    assert window.run.oldest.at >= floor
    with w.p.admin_engine.connect() as c:
        inside = c.execute(text(
            "SELECT count(*) FROM wa_messages WHERE chat_id = CAST(:c AS uuid) "
            "AND sent_at >= :f"), {"c": w.a1, "f": floor}).scalar_one()
    assert window.run.read == inside


# ── fo74-r8-one-group (done-when 4) ─────────────────────────────────────────


def test_the_tool_reads_no_other_group_no_dm_and_no_other_org(world):
    w, org = world, world.p.org_a
    w.everywhere(120, NOW - timedelta(hours=6), timedelta(minutes=1))
    window = _open(w, org, w.a1)
    outs = _page_all(w, org, window)
    seen = [m.text for m in window.messages] + [b for o in outs for b in _bodies(o)]
    assert len(seen) == 120 and all(s.startswith("m") for s in seen)
    assert window.run.dropped == 0


def test_a_scope_of_one_org_reads_nothing_of_another(world):
    w = world
    w.everywhere(20, NOW - timedelta(hours=2), timedelta(minutes=1))
    w.msg(w.b1, NOW - timedelta(days=2), body="b-quoted")
    # Org A is bound, and the run context names the chat of org B.
    window = _open(w, w.p.org_a, w.b1)
    assert window.messages == ()
    assert _page_all(w, w.p.org_a, window)[-1].startswith("No earlier message")
    # Org B is bound, and the run context names a chat of org A.
    window = _open(w, w.p.org_b, w.a1)
    assert window.messages == ()
    # Org B on its own group reads its own messages, and only them.
    window = _open(w, w.p.org_b, w.b1)
    assert window.messages and all(m.text.startswith("b") for m in window.messages)


def test_a_dm_chat_is_not_a_group(world):
    w = world
    w.many(w.a_dm, 5, NOW - timedelta(hours=1), timedelta(minutes=1), prefix="d")
    assert _open(w, w.p.org_a, w.a_dm).messages == ()


def test_the_rls_alone_hides_the_other_org(world, app_engine):  # noqa: F811
    """The SQL without its own org filter still reads no row of org B: the
    policy of ``wa_messages`` and ``wa_chats`` holds by itself."""
    from gateway.routes.whatsapp_channel import readback as rb

    w = world
    w.many(w.b1, 5, NOW - timedelta(hours=1), timedelta(minutes=1), prefix="b")
    sql = (rb._COLUMNS.replace("AND m.organization_id = CAST(:org AS uuid)", "")
           .replace("AND c.organization_id = CAST(:org AS uuid)", ""))
    assert sql != rb._COLUMNS
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.p.org_a})
        rows = c.execute(text(sql), {"chat": w.b1, "org": w.p.org_a,
                                     "not_before": NOW - timedelta(days=7)}).fetchall()
    assert rows == []


# ── fo74-r8-voice-once ──────────────────────────────────────────────────────


def test_a_voice_note_goes_through_stt_once_and_the_text_stays(world, monkeypatch):
    import acb_stt
    from gateway.routes.whatsapp import core
    from gateway.routes.whatsapp_channel import readback as rb

    w, org = world, world.p.org_a
    calls: list[str] = []

    class _Provider:
        async def download_media(self, media_id):
            return b"OggS-voice", "audio/ogg"

    open_during_stt: list[int] = []

    class _Stt:
        async def transcribe(self, audio, options):
            from acb_common import db as shared

            open_during_stt.append(shared.get_engine().pool.checkedout())
            calls.append(audio.filename)
            return types.SimpleNamespace(text="please send the invoice")

    async def _provider_for_account(db, account_id):
        return _Provider(), None, None

    async def _resolve():
        return _Stt()

    monkeypatch.setattr(core, "_provider_for_account", _provider_for_account)
    monkeypatch.setattr(acb_stt, "resolve_stt_provider", _resolve)
    voice = w.msg(w.a1, NOW - timedelta(minutes=5), body="", kind="voice", voice=True)
    first = _open(w, org, w.a1, stt=rb.InboxVoiceTranscriber())
    assert [m.text for m in first.messages] == ["please send the invoice"]
    assert len(calls) == 1
    assert open_during_stt == [0], "a database session was open while STT ran"
    second = _open(w, org, w.a1, stt=rb.InboxVoiceTranscriber())
    assert [m.text for m in second.messages] == ["please send the invoice"]
    assert len(calls) == 1
    with w.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT m.transcript_text, md.transcription_status FROM wa_messages m "
            "JOIN wa_media md ON md.message_id = m.id WHERE m.wa_message_id = :w"),
            {"w": voice}).first()
    assert tuple(row) == ("please send the invoice", "done")


def test_a_failed_stt_ends_the_note_failed_and_tries_no_more(world, monkeypatch):
    import acb_stt
    from gateway.routes.whatsapp import core
    from gateway.routes.whatsapp_channel import readback as rb

    w, org = world, world.p.org_a
    calls: list[str] = []

    class _Provider:
        async def download_media(self, media_id):
            return b"OggS-voice", "audio/ogg"

    class _Stt:
        async def transcribe(self, audio, options):
            calls.append(audio.filename)
            raise RuntimeError("stt down")

    async def _provider_for_account(db, account_id):
        return _Provider(), None, None

    async def _resolve():
        return _Stt()

    monkeypatch.setattr(core, "_provider_for_account", _provider_for_account)
    monkeypatch.setattr(acb_stt, "resolve_stt_provider", _resolve)
    voice = w.msg(w.a1, NOW - timedelta(minutes=5), body="", kind="voice", voice=True)
    first = _open(w, org, w.a1, stt=rb.InboxVoiceTranscriber())
    assert [m.text for m in first.messages] == [""]
    _open(w, org, w.a1, stt=rb.InboxVoiceTranscriber())
    assert len(calls) == 1
    with w.p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT m.transcript_text, md.transcription_status FROM wa_messages m "
            "JOIN wa_media md ON md.message_id = m.id WHERE m.wa_message_id = :w"),
            {"w": voice}).first()
    assert tuple(row) == (None, "failed")
