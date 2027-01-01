"""NDG-3, R8: one item, one chat, on a REAL Postgres
(``proactive_reach.md`` §19.1, D276).

The real route runs behind FastAPI, with the real providers, the real minter
and the real chat list. It connects as the NON-privileged role with RLS
forced, on the whole ladder, with two organizations.

What this proves: the reopen, the race on a new and on an old row, the lost
grant, the tenant wall, the carry of an archived and of a full chat, the line
of a close, the sweep, the list mark and the flag.

Mutations, each red here (commit first, restore with git after):

* in ``state.lock_item`` read the link of an old row with no ``FOR UPDATE``:
  ``test_two_taps_at_once_make_one_chat``;
* in ``item_chat._open_item`` drop ``feed.read_item`` and trust the row:
  ``test_a_lost_grant_opens_nothing``;
* in ``_SWEEP_SQL`` drop ``chat_session_id IS NULL``:
  ``test_the_sweep_keeps_a_row_while_its_chat_lives``;
* in ``needs._studio_timers`` pass ``per_app()``:
  ``test_the_wide_read_makes_no_source_fail``;
* in ``feed.read_item`` drop the second read:
  ``test_an_item_past_the_row_cap_of_its_source_still_opens``;
* in ``item_chat._linked`` drop the archived test:
  ``test_an_archived_or_full_chat_gives_a_new_one``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""
from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from gateway.routes import chat
from gateway.routes.shell import feed, item_chat, needs, state
from sqlalchemy import text

from tests.unit.test_chat_sessions_is_brief_r8 import graph_as_app, world  # noqa: F401
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _as_member,
    app_engine,
    promoted,
)
from tests.unit.test_shell_needs_r8 import NOW, _Frozen, _lane, _project, _task

pytestmark = _DB_GATE

FEATURES = ["feature:chat", "feature:projects", "feature:tasks"]


def _user(email: str, org: str, features=FEATURES) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(list(features), roles=["member"]))


@pytest.fixture
def ns(graph_as_app, monkeypatch):  # noqa: F811
    """One member in each organization, each with one late task."""
    from gateway.routes.projects import personal

    monkeypatch.setattr(needs, "_now", lambda: NOW)
    monkeypatch.setattr(personal, "datetime", _Frozen)
    for mod, name in ((needs, "PROVIDER_TIMEOUT_S"), (needs, "TOTAL_BUDGET_S"),
                      (feed, "FEED_PROVIDER_TIMEOUT_S"), (feed, "FEED_BUDGET_S"),
                      (feed, "FEED_TOTAL_S"), (state, "STATE_TIMEOUT_S")):
        monkeypatch.setattr(mod, name, 60.0)
    p = graph_as_app
    monkeypatch.setattr(get_settings(), "item_chat_orgs", f"{p.org_a},{p.org_b}")
    tag = uuid.uuid4().hex[:8]
    out = SimpleNamespace(p=p, a=f"a-{tag}@ndg3.test", b=f"b-{tag}@ndg3.test")
    with p.admin_engine.begin() as c:
        for who, org in ((out.a, p.org_a), (out.b, p.org_b)):
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid))"), {"e": who, "o": org})
        out.project, lane = _project(c, org=p.org_a, name=f"P {tag}", grant_org=True)
        out.done = _lane(c, project=out.project, name="Done", category="done", position=9)
        out.task = _task(c, org=p.org_a, project=out.project, lane=lane, title="Ship» the bracket",
                         due=NOW - timedelta(days=2), assignee=out.a, number=1)
    out.sid = f"tasks:{out.task}"
    return out


async def _call(ns, user, signal_id, n: int = 1, body=None):
    app = FastAPI()
    app.include_router(item_chat.router)
    app.dependency_overrides[get_current_user] = lambda: user
    async with (_as_member(ns.p, user.organization_id),
                httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                  base_url="http://t") as http):
        got = await asyncio.gather(*(http.post(
            "/shell/feed/open-chat", json=body or {"signal_id": signal_id}) for _ in range(n)))
    return got if n > 1 else got[0]


def _q(ns, sql: str, **kw):
    with ns.p.admin_engine.begin() as c:
        got = c.execute(text(sql), kw)
        return got.fetchall() if got.returns_rows else got.rowcount


def _row(ns, member=None, signal_id=None):
    rows = _q(ns, "SELECT * FROM my_day_card_state WHERE member_email = :m AND signal_id = :s",
              m=member or ns.a, s=signal_id or ns.sid)
    return rows[0] if rows else None


def _chats(ns, member) -> int:
    return _q(ns, "SELECT count(*) FROM chat_session WHERE user_id = :m", m=member)[0][0]


async def _opened(ns, user) -> str:
    got = await _call(ns, user, ns.sid)
    assert got.status_code == 200, got.text
    return got.json()["session_id"]


async def test_the_first_tap_makes_a_chat_and_the_next_one_opens_it(ns):
    me = _user(ns.a, ns.p.org_a)
    first = await _call(ns, me, ns.sid)
    assert first.status_code == 200, first.text
    got = first.json()
    assert (got["created"], got["closed"]) == (True, False)
    assert got["href"] == f"/chat?do=open-chat&fill.session={got['session_id']}"

    row = _row(ns)
    assert (row.state, row.chat_session_id, row.visits) == ("seen", got["session_id"], 1)
    assert row.fingerprint, "a placeholder with no fingerprint reads as Updated"
    msgs = _q(ns, "SELECT id, content, author_kind, run_final_at FROM chat_message "
                  "WHERE session_id = :s", s=got["session_id"])
    assert len(msgs) == 1 and msgs[0].run_final_at is not None
    assert (msgs[0].id, msgs[0].author_kind) == (item_chat.item_message_id(ns.sid), "agent")
    assert msgs[0].content.startswith("This needs you: «Ship the bracket»")

    again = (await _call(ns, me, ns.sid)).json()
    assert (again["session_id"], again["created"]) == (got["session_id"], False)
    assert _chats(ns, ns.a) == 1


async def test_the_open_chat_finds_its_card_in_the_feed(ns):
    """NDG-4. The mark of the card is the id of the row that the route wrote, and
    another company with the flag gets marks for its own cards only."""
    user = _user(ns.a, ns.p.org_a)
    chat_id = await _opened(ns, user)
    async with _as_member(ns.p, ns.p.org_a):
        body = (await feed.feed_answer(user, 40)).body
    card = next(c for c in body["cards"] if c["signal_id"] == ns.sid)
    assert card["group"] == "needs_you" and card["open_chat"] is True
    rows = _q(ns, "SELECT id FROM chat_message WHERE session_id = :c", c=chat_id)
    assert [r[0] for r in rows] == [card["chat_row"]]
    other = _user(ns.b, ns.p.org_b)
    async with _as_member(ns.p, ns.p.org_b):
        theirs = (await feed.feed_answer(other, 40)).body
    assert card["chat_row"] not in {c.get("chat_row") for c in theirs["cards"]}


@pytest.mark.parametrize("old_row", [False, True, "archived"])
async def test_two_taps_at_once_make_one_chat(ns, monkeypatch, old_row):
    before = 0
    if old_row == "archived":
        old = await _opened(ns, _user(ns.a, ns.p.org_a))
        _q(ns, "UPDATE chat_session SET archived_at = now() WHERE id = :s", s=old)
        before = 1
    elif old_row:
        _q(ns, "INSERT INTO my_day_card_state (organization_id, member_email, signal_id, "
               "kind, state, fingerprint) VALUES (CAST(:o AS uuid), :m, :s, 'overdue', "
               "'dismissed', 'abc12345')", o=ns.p.org_a, m=ns.a, s=ns.sid)
    gate, real = threading.Barrier(3, timeout=60), item_chat._open

    def together(*args):
        gate.wait()
        return real(*args)

    monkeypatch.setattr(item_chat, "_open", together)
    got = await _call(ns, _user(ns.a, ns.p.org_a), ns.sid, n=3)
    assert [g.status_code for g in got] == [200] * 3, [g.text for g in got]
    assert len({g.json()["session_id"] for g in got}) == 1
    assert sorted(g.json()["created"] for g in got) == [False, False, True]
    assert _chats(ns, ns.a) == before + 1
    row = _row(ns)
    assert row.state == ("dismissed" if old_row is True else "seen")
    assert row.chat_session_id == got[0].json()["session_id"]


async def test_a_lost_grant_opens_nothing(ns):
    me = _user(ns.a, ns.p.org_a)
    await _opened(ns, me)
    before = _counts(ns)
    # The member loses the project, and is no longer on the task.
    _q(ns, "DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=ns.project)
    _q(ns, "DELETE FROM pm_task_assignees WHERE task_id = CAST(:t AS uuid)", t=ns.task)
    got = await _call(ns, me, ns.sid)
    assert got.status_code == 404, got.text
    assert "session_id" not in got.json()
    # The member loses the app.
    got = await _call(ns, _user(ns.a, ns.p.org_a, ["feature:chat"]), ns.sid)
    assert got.status_code == 404, got.text
    assert _counts(ns) == before


def _counts(ns) -> list:
    return [_q(ns, f"SELECT count(*) FROM {t}")[0][0]
            for t in ("chat_session", "chat_message", "my_day_card_state")]


async def test_an_item_past_the_row_cap_of_its_source_still_opens(ns):
    """A member with many late tasks: the item is not in the first 15 rows."""
    me = _user(ns.a, ns.p.org_a)
    sid = await _opened(ns, me)
    with ns.p.admin_engine.begin() as c:
        lane = c.execute(text("SELECT status_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                         {"t": ns.task}).scalar_one()
        for n in range(needs.PER_APP + 5):
            _task(c, org=ns.p.org_a, project=ns.project, lane=str(lane), title=f"Later {n}",
                  due=NOW - timedelta(days=30 + n), assignee=ns.a, number=100 + n)
    assert await _opened(ns, me) == sid
    # The close of an item is proven past the first 15 closes too.
    _q(ns, "UPDATE pm_tasks SET status_id = CAST(:d AS uuid), completed_at = :n "
           "WHERE project_id = CAST(:p AS uuid) AND id <> CAST(:t AS uuid)",
       d=ns.done, n=NOW - timedelta(minutes=5), p=ns.project, t=ns.task)
    _q(ns, "UPDATE pm_tasks SET status_id = CAST(:d AS uuid), completed_at = :n "
           "WHERE id = CAST(:t AS uuid)", d=ns.done, n=NOW - timedelta(days=2), t=ns.task)
    got = await _call(ns, me, ns.sid)
    assert got.status_code == 200 and got.json()["closed"] is True, got.text


async def test_the_tenant_wall(ns):
    """B, of the other company, names A's item. Nothing opens and nothing is
    written, also when B holds a row with the same signal id."""
    chat_a = await _opened(ns, _user(ns.a, ns.p.org_a))
    b = _user(ns.b, ns.p.org_b)
    _q(ns, "INSERT INTO my_day_card_state (organization_id, member_email, signal_id, "
           "kind, state) VALUES (CAST(:o AS uuid), :m, :s, 'overdue', 'seen')",
       o=ns.p.org_b, m=ns.b, s=ns.sid)
    before = _counts(ns)
    got = await _call(ns, b, ns.sid)
    assert got.status_code == 404, got.text
    assert _row(ns, ns.b).chat_session_id is None and _counts(ns) == before
    # The same person in both companies: the link of one never shows in the other.
    got = await _call(ns, _user(ns.a, ns.p.org_b), ns.sid)
    assert got.status_code == 404, got.text
    from acb_graph import tenant_session

    with tenant_session(ns.p.org_b) as s:
        assert state.chat_link(s, ns.a, ns.sid) is None
    with tenant_session(ns.p.org_a) as s:
        assert state.chat_link(s, ns.a, ns.sid) == chat_a


async def test_another_member_of_the_company_gets_no_item_of_mine(ns):
    await _opened(ns, _user(ns.a, ns.p.org_a))
    before = _counts(ns)
    got = await _call(ns, _user("other@ndg3.test", ns.p.org_a), ns.sid)
    assert got.status_code == 404, got.text
    assert _counts(ns) == before


@pytest.mark.parametrize("why", ["archived", "full"])
@pytest.mark.parametrize("held", [False, True])
async def test_an_archived_or_full_chat_gives_a_new_one(ns, monkeypatch, why, held):
    import acb_common.assistant_profile as profile
    from acb_skills import egress

    async def mark(ctx=None, *, fail_closed=None):
        assert fail_closed is True and ctx["session_id"] == old
        return egress.MARK_MARKED if held else egress.MARK_CLEAR

    monkeypatch.setattr(profile, "chat_summary_for", lambda org: True)
    monkeypatch.setattr(egress, "session_mark_state", mark)
    me = _user(ns.a, ns.p.org_a)
    old = await _opened(ns, me)
    _q(ns, "UPDATE chat_session SET member_summary = CAST(:v AS jsonb) WHERE id = :s", s=old,
       v='{"v": 1, "text": "We agreed on Friday."}')
    if why == "archived":
        _q(ns, "UPDATE chat_session SET archived_at = now() WHERE id = :s", s=old)
    else:
        from gateway import chat_join_shadow as shadow

        monkeypatch.setattr(shadow, "CONTEXT_TOKENS", 4)
    got = (await _call(ns, me, ns.sid)).json()
    assert got["created"] is True and got["session_id"] != old
    assert _row(ns).chat_session_id == got["session_id"]
    link, lead = _q(ns, "SELECT s.continued_from, m.content FROM chat_session s "
                        "JOIN chat_message m ON m.session_id = s.id WHERE s.id = :s",
                    s=got["session_id"])[0]
    assert link == old
    assert ("«We agreed on Friday.»" in lead) is (not held)


async def test_a_close_says_who_closed_it_once(ns):
    me = _user(ns.a, ns.p.org_a)
    sid = await _opened(ns, me)
    _q(ns, "UPDATE pm_tasks SET status_id = CAST(:d AS uuid), completed_at = :n "
           "WHERE id = CAST(:t AS uuid)", d=ns.done, n=NOW - timedelta(minutes=5), t=ns.task)
    for _ in range(2):
        got = await _call(ns, me, ns.sid)
        assert got.status_code == 200, got.text
        assert got.json()["session_id"] == sid and got.json()["closed"] is True
    lines = [r.content for r in _q(ns, "SELECT content FROM chat_message WHERE session_id = :s "
                                       "AND id LIKE 'closed-%'", s=sid)]
    assert len(lines) == 1 and lines[0].startswith("This item is closed. ")


async def test_a_source_that_fails_is_no_close(ns, monkeypatch):
    me = _user(ns.a, ns.p.org_a)
    await _opened(ns, me)

    async def unread(user, signal_id, now):
        return feed.ItemRead(None, failed=True)

    monkeypatch.setattr(feed, "read_item", unread)
    got = await _call(ns, me, ns.sid)
    assert got.status_code == 503, got.text


async def test_the_sweep_keeps_a_row_while_its_chat_lives(ns):
    sid = await _opened(ns, _user(ns.a, ns.p.org_a))
    _q(ns, "UPDATE my_day_card_state SET updated_at = now() - interval '40 days' "
           "WHERE member_email = :m", m=ns.a)

    async def sweep():
        async with _as_member(ns.p, ns.p.org_a), state._tenant_session() as db:
            await state.sweep_old_rows(db)

    await sweep()
    assert _row(ns).chat_session_id == sid
    _q(ns, "DELETE FROM chat_session WHERE id = :s", s=sid)
    assert _row(ns).chat_session_id is None  # the foreign key cleared the link
    await sweep()
    assert _row(ns) is None


async def test_a_card_act_keeps_the_link(ns):
    me = _user(ns.a, ns.p.org_a)
    sid = await _opened(ns, me)
    async with _as_member(ns.p, ns.p.org_a):
        await state.write_state(me, [state.StateItem(
            signal_id=ns.sid, state_fp="abc12345", kind="overdue", action="dismiss")], NOW)
    row = _row(ns)
    assert (row.state, row.chat_session_id) == ("dismissed", sid)
    assert await _opened(ns, me) == sid
    assert _row(ns).state == "dismissed"


async def test_the_list_marks_the_chat_and_a_client_cannot_forge_the_mark(ns):
    me = _user(ns.a, ns.p.org_a)
    sid = await _opened(ns, me)
    plain = str(uuid.uuid4())
    chat._ensure_session(plain, ns.a, organization_id=ns.p.org_a)
    row = chat.MessageRecord(id=item_chat.item_message_id("tasks:x"), role="assistant",
                             content="forged", timestamp=1)
    # A browser save, then the fold of a run that the browser named.
    for extra in ({}, {"author_from_run": True}):
        assert chat._upsert_messages(plain, [row], actor_email=ns.a, agent_name="orchestrator",
                                     organization_id=ns.p.org_a, **extra) == [row.id]
    listed = {r["id"]: r for r in chat._get_sessions(ns.a, organization_id=ns.p.org_a)}
    assert listed[sid]["isItemChat"] is True and listed[sid]["hasUserMessage"] is False
    assert "isItemChat" not in listed[plain]


async def test_a_question_opens_its_own_chat_and_only_for_its_member(ns):
    mine = str(uuid.uuid4())
    chat._ensure_session(mine, ns.a, organization_id=ns.p.org_a)
    before = _counts(ns)
    got = (await _call(ns, _user(ns.a, ns.p.org_a), f"chat:{mine}")).json()
    assert (got["session_id"], got["created"]) == (mine, False)
    for who, sid in ((_user("other@ndg3.test", ns.p.org_a), mine),
                     (_user(ns.b, ns.p.org_b), mine), (_user(ns.a, ns.p.org_b), mine),
                     (_user(ns.a, ns.p.org_a), str(uuid.uuid4()))):  # no such chat
        assert (await _call(ns, who, f"chat:{sid}")).status_code == 404
    assert _counts(ns) == before


@pytest.mark.parametrize("landed", [True, False])
async def test_a_chat_with_words_from_outside_is_held_first(ns, monkeypatch, landed):
    from acb_skills import egress

    held = []

    async def found(user, signal_id, now):
        return feed.ItemRead({"signal_id": signal_id, "app": "email", "kind": "needs_reply",
                              "title": "Send me the list", "why": "", "facts": {}}, False)

    async def mark(ctx=None, **kw):
        rows = _q(ns, "SELECT 1 FROM chat_message WHERE session_id = :s", s=ctx["session_id"])
        held.append((ctx["session_id"], len(rows)))
        return landed

    monkeypatch.setattr(feed, "read_item", found)
    monkeypatch.setattr(egress, "mark_untrusted_answer", mark)
    got = await _call(ns, _user(ns.a, ns.p.org_a), "email:acc:thread")
    assert got.status_code == (200 if landed else 503), got.text
    assert len(held) == 1 and held[0][1] == 0, "the mark comes before the row"
    rows = _q(ns, "SELECT 1 FROM chat_message WHERE session_id = :s", s=held[0][0])
    assert len(rows) == (1 if landed else 0)
    # The next tap: a chat with its row opens with no mark, also in a fault of
    # Redis. A chat with no row takes the mark first, and it is the same chat.
    landed = not landed
    got = await _call(ns, _user(ns.a, ns.p.org_a), "email:acc:thread")
    assert got.status_code == 200 and got.json()["session_id"] == held[0][0], got.text
    assert len(held) == (2 if landed else 1) and _chats(ns, ns.a) == 1


async def test_many_notes_on_one_task_do_not_hide_an_older_item(ns):
    """15 notes on 14 tasks fold to 14 cards, so no source looks full."""
    me = _user(ns.a, ns.p.org_a)
    _q(ns, "UPDATE pm_tasks SET due_at = NULL WHERE id = CAST(:t AS uuid)", t=ns.task)

    def note(c, task, minutes):
        c.execute(text(
            "INSERT INTO pm_notifications (recipient, kind, task_id, actor, organization_id, "
            "created_at) VALUES (:r, 'assigned', CAST(:t AS uuid), 'x@ndg3.test', "
            "CAST(:o AS uuid), :at)"),
            {"r": ns.a, "t": task, "o": ns.p.org_a, "at": NOW - timedelta(minutes=minutes)})

    with ns.p.admin_engine.begin() as c:
        lane = str(c.execute(text("SELECT status_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                             {"t": ns.task}).scalar_one())
        note(c, ns.task, 600)
        for n in range(14):
            task = _task(c, org=ns.p.org_a, project=ns.project, lane=lane, title=f"N {n}",
                         due=None, assignee=ns.a, number=200 + n)
            for m in range(2 if n == 0 else 1):
                note(c, task, n + m + 1)
    assert await _opened(ns, me)


async def test_the_wide_read_makes_no_source_fail(ns, monkeypatch):
    """A source with a ceiling of its own must not refuse the wide cap."""
    from gateway.routes.studio import flags as studio_flags

    monkeypatch.setattr(studio_flags, "timer_bell_allowed", lambda org: True)
    me = _user(ns.a, ns.p.org_a, [*FEATURES, "feature:studio", "feature:crm", "feature:email"])
    async with _as_member(ns.p, ns.p.org_a):
        with needs.item_lookup():
            got = await feed._gather(me, slots=feed.FEED_CONCURRENCY)
    assert got.sources["studio_timers"] == "ok", got.sources
    assert [k for k, v in got.sources.items() if v == "failed"] == []


async def test_the_flag_off_says_nothing(ns, monkeypatch):
    monkeypatch.setattr(get_settings(), "item_chat_orgs", ns.p.org_b)
    me = _user(ns.a, ns.p.org_a)
    assert (await _call(ns, me, ns.sid)).status_code == 404
    assert (await _call(ns, me, ns.sid, body={"bad": 1})).status_code == 404
    assert _row(ns) is None
    monkeypatch.setattr(get_settings(), "item_chat_orgs", "*")
    # The body names the item and nothing else (R5).
    body = {"signal_id": ns.sid, "member": ns.b}
    assert (await _call(ns, me, ns.sid, body=body)).status_code == 422


async def test_the_migration_runs_twice(ns):
    from pathlib import Path

    found = [f for f in (Path(__file__).resolve().parents[2] / "infra/postgres").glob("*.sql")
             if "my_day_card_state_chat_fk" in f.read_text(encoding="utf-8")
             and f.name != "schema.generated.sql"]
    assert len(found) == 1
    with ns.p.admin_engine.begin() as c:
        c.exec_driver_sql(found[0].read_text(encoding="utf-8"))
