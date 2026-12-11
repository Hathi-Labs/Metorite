"""CO-19a: move a typed message to a new chat (``chat_organization.md`` §7.4).

Route: ``POST /chat/sessions/{id}/continue`` (``gateway/routes/chat.py``,
``continue_session``) with the body ``{"mode": "move"}``. The move uses the
ONE continue route. It is the only writer of ``chat_session.continued_from``,
which the CO-13 mark reads.

What this proves. Each case names the mutation that turns it red (R7):

- the flag is off by default, reloads, and is a platform setting. A default of
  ``*`` -> red.
- ``move_allowed`` reads ``CHAT_MOVE_ORGS`` and never ``CHAT_CONTINUE_ORGS``.
  Gate the move on ``continue_allowed`` -> red.
- only ``{"mode": "move"}`` asks for the move. Any other body is WT-1, as
  before the field existed. Read the mode from another field -> red.
- with the move flag off, a move answers 404, also with the continue flag on.
- (R8) a move from a chat with no typed row answers 200, and ``text`` is empty.
  Read ``_carry_text`` in move mode -> red.
- (R8) a move links the new chat to the old one, and writes no
  ``chat_message`` row. The old chat keeps every row.
- (R8) a move carries no decision and no item in focus. Call
  ``carry_decisions`` in move mode -> red.
- (R8) a caller who cannot read the source gets 404.
- (R8) a body that names another org changes nothing: the org is the
  session's. Read the org from the body -> red.
- (R8) the default mode keeps its shape: ``text`` is the typed row.

CO-19b adds, with no database:

- ``CHAT_MOVE_OFFER_ORGS`` is off by default, reloads, is a platform setting,
  and ``move_offer_allowed`` reads its own list. Read ``chat_move_orgs`` in
  ``move_offer_allowed`` -> red.
- ``move_via`` passes only a code of ``MOVE_VIA``. A missing field, a value off
  the list and a bad body read as ``none``. Pass the raw value -> red.
- the ``chat.moved`` line names the ``via`` code and holds no text, and a body
  with no ``via`` still moves. Drop ``via`` from the line -> red.

⚠️ The R8 cases need a real database and skip without one. A skip is not a pass.
"""

from __future__ import annotations

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_continue_carry import (  # noqa: F401 — fixtures
    ALICE,
    BOB,
    TYPED,
    _chat,
    _client,
    _count,
    _row,
    _track,
    _user,
    db,
    world,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 — fixtures
    _DB_GATE,
    app_engine,
    promoted,
)

MOVE = {"mode": "move"}


# ── The flag, with no database ──────────────────────────────────────────────


def test_the_flag_is_off_by_default_and_reloads() -> None:
    from acb_common.env_guard import is_platform_env
    from acb_common.settings import Settings
    from gateway.flag_reload import reloadable

    assert Settings.model_fields["chat_move_orgs"].default == ""
    assert reloadable("CHAT_MOVE_ORGS")
    assert is_platform_env("CHAT_MOVE_ORGS")


@pytest.mark.parametrize(("value", "org", "on"), [
    ("", "org-a", False),
    ("*", "org-a", True),
    ("*", "", False),
    ("org-a", "ORG-A", True),
    ("org-b, org-a", "org-a", True),
    ("org-b", "org-a", False),
])
def test_move_allowed_reads_its_own_org_list(monkeypatch, value, org, on) -> None:
    from acb_common import get_settings
    from acb_common.chat_continue_flag import move_allowed

    monkeypatch.setattr(get_settings(), "chat_move_orgs", value)
    monkeypatch.setattr(get_settings(), "chat_continue_orgs", "*" if not on else "")
    assert move_allowed(org) is on


def test_a_fault_reads_as_off(monkeypatch) -> None:
    import acb_common
    from acb_common.chat_continue_flag import move_allowed

    def _boom():
        raise RuntimeError("no settings")

    monkeypatch.setattr(acb_common, "get_settings", _boom)
    assert move_allowed("org-a") is False


@pytest.mark.parametrize(("raw", "mode"), [
    (b"", "continue"),
    (b"null", "continue"),
    (b"not json", "continue"),
    (b"[]", "continue"),
    (b'"move"', "continue"),
    (b'{"mode": "continue"}', "continue"),
    (b'{"mode": "MOVE"}', "continue"),
    (b'{"move": true}', "continue"),
    (b'{"mode": "move"}', "move"),
    (b'{"mode": "move", "organization_id": "org-b"}', "move"),
])
def test_only_mode_move_asks_for_the_move(raw, mode) -> None:
    import asyncio

    from gateway.routes.chat import continue_mode

    class _Req:
        async def body(self) -> bytes:
            return raw

    assert asyncio.run(continue_mode(_Req())) == mode


def test_with_the_move_flag_off_a_move_answers_404(monkeypatch) -> None:
    """The continue flag on does not open the move. No database is read."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_move_orgs", "")
    monkeypatch.setattr(get_settings(), "chat_continue_orgs", "*")
    res = _client(_user(ALICE, "org-a")).post("/chat/sessions/s-1/continue", json=MOVE)
    assert res.status_code == 404


# ── R8: the move against a real Postgres ────────────────────────────────────


@pytest.fixture
def mv(db, monkeypatch):  # noqa: F811 — a fixture
    """The world of ``test_continue_carry.py``, with the move flag on for org A
    and the continue flag OFF, so a move proves its own gate."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_move_orgs", db.org_a)
    monkeypatch.setattr(get_settings(), "chat_continue_orgs", "")
    return db


def _move(ns, sid: str, user):
    return _client(user).post(f"/chat/sessions/{sid}/continue", json=MOVE)


@_DB_GATE
def test_a_move_from_a_chat_with_no_typed_row_opens_a_clean_chat(mv) -> None:
    sid = _chat(mv, org=mv.org_a, owner=ALICE)
    _row(mv, org=mv.org_a, sid=sid, ts=1_000, typed=None, content="a pill answer")
    res = _move(mv, sid, _user(ALICE, mv.org_a))
    assert res.status_code == 200, res.text
    body = _track(mv, res)
    assert body["text"] == ""
    assert set(body) == {"session_id", "text"}


@_DB_GATE
def test_a_move_links_the_new_chat_and_writes_no_row(mv) -> None:
    sid = _chat(mv, org=mv.org_a, owner=ALICE)
    _row(mv, org=mv.org_a, sid=sid, ts=1_000)
    before = _count(mv, "SELECT count(*) FROM chat_message WHERE session_id = :s", s=sid)
    res = _move(mv, sid, _user(ALICE, mv.org_a))
    assert res.status_code == 200, res.text
    new_id = _track(mv, res)["session_id"]
    assert new_id != sid
    with mv.admin_engine.connect() as c:
        link = c.execute(text("SELECT continued_from, user_id FROM chat_session WHERE id = :n"),
                         {"n": new_id}).one()
    assert link.continued_from == sid
    assert link.user_id == ALICE
    assert _count(mv, "SELECT count(*) FROM chat_message WHERE session_id = :s", s=new_id) == 0
    assert _count(mv, "SELECT count(*) FROM chat_message WHERE session_id = :s", s=sid) == before


@_DB_GATE
def test_a_move_carries_no_decision_and_no_focus(mv, monkeypatch) -> None:
    from acb_skills import chat_constraints, chat_focus

    called: list[str] = []

    async def _no(*_a, **_kw):
        called.append("carry")
        return 0

    monkeypatch.setattr(chat_constraints, "carry_decisions", _no)
    monkeypatch.setattr(chat_focus, "carry_focus", _no)
    sid = _chat(mv, org=mv.org_a, owner=ALICE)
    _row(mv, org=mv.org_a, sid=sid, ts=1_000)
    res = _move(mv, sid, _user(ALICE, mv.org_a))
    assert res.status_code == 200, res.text
    _track(mv, res)
    assert called == []


@_DB_GATE
def test_a_caller_who_cannot_read_the_source_gets_404(mv) -> None:
    sid = _chat(mv, org=mv.org_a, owner=ALICE)
    _row(mv, org=mv.org_a, sid=sid, ts=1_000)
    res = _move(mv, sid, _user(BOB, mv.org_a))
    assert res.status_code == 404


@_DB_GATE
def test_a_body_that_names_another_org_changes_nothing(mv) -> None:
    sid = _chat(mv, org=mv.org_a, owner=ALICE)
    _row(mv, org=mv.org_a, sid=sid, ts=1_000)
    res = _client(_user(ALICE, mv.org_a)).post(
        f"/chat/sessions/{sid}/continue",
        json={"mode": "move", "organization_id": mv.org_b, "session_id": "forged-1"})
    assert res.status_code == 200, res.text
    new_id = _track(mv, res)["session_id"]
    assert new_id != "forged-1"
    with mv.admin_engine.connect() as c:
        org = c.execute(text("SELECT CAST(organization_id AS text) FROM chat_session "
                             "WHERE id = :n"), {"n": new_id}).scalar()
    assert org == str(mv.org_a)


@_DB_GATE
def test_the_default_mode_keeps_its_shape(mv, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_continue_orgs", mv.org_a)
    sid = _chat(mv, org=mv.org_a, owner=ALICE)
    _row(mv, org=mv.org_a, sid=sid, ts=1_000)
    res = _client(_user(ALICE, mv.org_a)).post(f"/chat/sessions/{sid}/continue")
    assert res.status_code == 200, res.text
    assert _track(mv, res)["text"] == TYPED
    # The same with an explicit default body.
    res = _client(_user(ALICE, mv.org_a)).post(
        f"/chat/sessions/{sid}/continue", json={"mode": "continue"})
    assert res.status_code == 200, res.text
    assert _track(mv, res)["text"] == TYPED


# ── CO-19b: the offer flag and the `via` code, with no database ─────────────


def test_the_offer_flag_is_off_by_default_and_reloads() -> None:
    from acb_common.env_guard import is_platform_env
    from acb_common.settings import Settings
    from gateway.flag_reload import reloadable

    assert Settings.model_fields["chat_move_offer_orgs"].default == ""
    assert reloadable("CHAT_MOVE_OFFER_ORGS")
    assert is_platform_env("CHAT_MOVE_OFFER_ORGS")


@pytest.mark.parametrize(("value", "org", "on"), [
    ("", "org-a", False),
    ("*", "org-a", True),
    ("*", "", False),
    ("org-a", "ORG-A", True),
    ("org-b", "org-a", False),
])
def test_move_offer_allowed_reads_its_own_org_list(monkeypatch, value, org, on) -> None:
    from acb_common import get_settings
    from acb_common.chat_continue_flag import move_offer_allowed

    monkeypatch.setattr(get_settings(), "chat_move_offer_orgs", value)
    monkeypatch.setattr(get_settings(), "chat_move_orgs", "*" if not on else "")
    assert move_offer_allowed(org) is on


@pytest.mark.parametrize(("raw", "via"), [
    (b"", "none"),
    (b"not json", "none"),
    (b"[]", "none"),
    (b'{"mode": "move"}', "none"),
    (b'{"mode": "move", "via": "key"}', "key"),
    (b'{"mode": "move", "via": "menu"}', "menu"),
    (b'{"mode": "move", "via": "offer"}', "offer"),
    (b'{"mode": "move", "via": "OFFER"}', "none"),
    (b'{"mode": "move", "via": "draft the board report"}', "none"),
    (b'{"mode": "move", "via": 1}', "none"),
    (b'{"mode": "move", "via": ["key"]}', "none"),
])
def test_move_via_passes_only_a_known_code(raw, via) -> None:
    import asyncio

    from gateway.routes.chat import move_via

    class _Req:
        async def body(self) -> bytes:
            return raw

    assert asyncio.run(move_via(_Req())) == via


class _Room:
    resolve_failed = False
    can_read = True
    unknown_session = False
    agent_name = "orchestrator"
    is_shared = False
    since_message_ts = None


@pytest.fixture
def hermetic_move(monkeypatch):
    """The route with its database steps replaced, and the log caught."""
    from acb_common import get_settings
    from gateway.routes import chat

    monkeypatch.setattr(get_settings(), "chat_move_orgs", "*")
    monkeypatch.setattr(chat, "resolve_room_access", lambda *_a, **_kw: _Room())
    monkeypatch.setattr(chat, "_session_is_new", lambda *_a, **_kw: True)

    async def _prepare(*_a, **_kw):
        return None

    monkeypatch.setattr(chat, "prepare_new_session", _prepare)
    monkeypatch.setattr(chat, "_open_continued_chat", lambda *_a, **_kw: True)
    lines: list[tuple[str, dict]] = []

    class _Log:
        def info(self, event, **kw):
            lines.append((event, kw))

        def __getattr__(self, _name):
            return lambda *_a, **_kw: None

    monkeypatch.setattr(chat, "_log", _Log())
    return lines


@pytest.mark.parametrize(("body", "via"), [
    ({"mode": "move"}, "none"),
    ({"mode": "move", "via": "key"}, "key"),
    ({"mode": "move", "via": "menu"}, "menu"),
    ({"mode": "move", "via": "offer"}, "offer"),
    ({"mode": "move", "via": "pasted words"}, "none"),
])
def test_the_moved_line_names_the_via_code_and_no_text(hermetic_move, body, via) -> None:
    res = _client(_user(ALICE, "org-a")).post("/chat/sessions/s-1/continue", json=body)
    assert res.status_code == 200, res.text
    assert res.json()["text"] == ""
    moved = [kw for event, kw in hermetic_move if event == "chat.moved"]
    assert len(moved) == 1
    assert moved[0]["via"] == via
    assert set(moved[0]) == {"source", "session_id", "via"}
