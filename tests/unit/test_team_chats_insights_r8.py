"""TC-5a: what happened in a team chat, on a real database (task 6077, D271).

Spec: ``project-docs/specs/team_chats.md`` §6.2 and §7.6. Code:
``gateway/team_chat_insights_job.py`` and ``gateway/team_channels``
(``insights.py``, ``insight_batch.py``). The hermetic half is
``test_team_chats_insights.py``.

The world is the one of ``test_team_chats_routes_r8.py``: two orgs, the real
gateway app, and the app role under FORCE RLS. The job runs through
``worker.run_org``. The Console call is the one fake
(``console_resolve.chat_completion_on_console``), with a fake Redis, so the
real seam names the member and the feature.

Each item of §7.6 that needs a database has a test named ``test_dw<N>_...``.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``_may_run`` ignores the flag | ``test_dw1_an_org_off_the_flag_makes_no_call_and_no_row`` |
| M2 | the route skips ``readable`` | ``test_dw2_only_a_reader_gets_the_insights`` |
| M3 | ``_READ_SQL`` drops the 30 days | ``test_dw2_a_read_holds_the_message_and_the_last_30_days`` |
| M4 | the key of an insight names the message only | ``test_dw5_an_insight_names_a_message_of_its_own_group`` |
| M5 | ``fail_insight_batch`` never moves | ``test_dw7_three_bad_answers_move_the_group_past_the_batch`` |
| M6 | the write ignores the cursor that it read | ``test_dw8_a_change_during_the_call_wins`` |
| M7 | ``_store`` asks for no lease | ``test_dw8_a_change_during_the_call_wins`` |
| M8 | ``_ADD_SQL`` takes no lock on the message | ``test_dw8_a_delete_that_runs_fails_no_batch`` |
| M9 | ``_NEW_SQL`` drops the 30 days | ``test_dw9_a_first_import_reads_30_days_and_the_cursor_ends_at_the_top`` |
| M10 | ``_GROUP`` drops the reader | ``test_dw10_a_group_with_no_reader_or_no_payer_makes_no_call`` |
| M11 | ``_GROUP`` drops the status of the payer | ``test_dw10_a_group_with_no_reader_or_no_payer_makes_no_call`` |
| M12 | the job reserves no call | ``test_dw11_the_cap_of_the_day_stops_the_calls`` |
| M13 | a refusal counts as a bad answer | ``test_dw11_a_refused_payment_moves_no_cursor`` |
| M14 | ``extract`` lets the error go up | ``test_dw14_no_log_no_job_and_no_usage_label_holds_a_word`` |
| M15 | ``closed`` numbers start at 1 | ``test_dw15_a_later_message_closes_a_question`` |
| M16 | ``_GROUP_SQL`` waits for the lock | ``test_an_import_that_runs_is_left_alone`` |
| M17 | ``_call`` gives None for a vendor refusal | ``test_dw11_a_batch_that_the_vendor_refuses_does_not_stick`` |
| M18 | the rest of a group is due at once | ``test_a_long_group_goes_on_in_a_new_job`` |
| M19 | ``_OPEN_SQL`` drops the newest time | ``test_dw15_an_old_message_that_comes_late_closes_no_newer_item`` |
| M20 | ``RECENT`` drops the end | ``test_a_message_of_a_wrong_clock_shows_nowhere`` |
| M21 | ``_ADD_SQL`` drops ``kind <> 'deleted'`` | ``test_a_message_that_a_live_delete_marked_gets_no_insight`` |
| M22 | ``batch_still_good`` reads no stamp | ``test_a_live_change_during_the_call_writes_nothing`` |
| M23 | ``_GROUP`` needs an import again (TC-9a) | ``test_tc9a_a_live_group_with_no_import_is_read_and_the_linker_pays`` |
| M24 | ``_GROUP`` drops the status of the linker | ``test_tc9a_no_linker_means_no_call`` |
| M25 | ``_GROUP`` drops ``unlinked_at IS NULL`` | ``test_tc9a_no_linker_means_no_call`` |
| M26 | the linker pays before an active importer | ``test_tc9a_an_active_importer_pays_first_and_the_import_zone_wins`` |
| M27 | ``_GROUP`` drops the org of the linker | ``test_each_join_of_the_payer_names_the_org_of_the_group`` in ``test_team_chats_structure.py`` (RLS on ``app_user`` hides it here) |
| M28 | the cap moves the cursor of a live group | ``test_tc9a_at_the_cap_the_cursor_of_a_live_group_stays`` |
| M29 | only the newest import of all can pay (TC-L6) | ``test_tcl6_when_the_newest_importer_leaves_the_one_before_pays`` |
| M30 | the zone comes from the import that pays | ``test_tcl6_when_the_newest_importer_leaves_the_one_before_pays`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_insights_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_common import get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from gateway import team_chat_insights_job as job
from gateway.jobs import queue, worker
from gateway.routes.team_chats import sweep
from gateway.team_channels import insight_batch, insights
from gateway.team_channels.ingest import SourceMessage
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import HARNESS_POLICY, tenant_engine_scope
from tests.unit.test_feed_decide import FakeRedis
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    MISSING,
    SECRET_NAME,
    SECRET_PHONE,
    SECRET_TEXT,
    SECRET_TITLE,
    _add,
    _admin,
    _answer,
    _as,
    _count,
    _day,
    _email,
    _export,
    _fill,
    _group,
    _http,
    _later,
    _leaks,
    _msg,
    _rows,
    ns,
    world,
)

SECRET_LABEL = "Will send the paint bill to Vimal"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_insights_r8.py" in r8_lists.must_run()


# ── The world of the job ────────────────────────────────────────────────────

def _item(n: int, kind: str = "promise", label: str = "Will do it", due: str | None = None,
          sure: bool = True) -> dict[str, Any]:
    return {"n": n, "kind": kind, "label": label, "due": due, "sure": sure}


def _items(*items: dict[str, Any], closed: tuple[int, ...] = ()) -> str:
    return json.dumps({"items": list(items), "closed": list(closed)})


class _Console:
    """``chat_completion_on_console``. ``reply`` gives the content of each
    answer. It can change the database first, as another person would."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.status, self.detail = 200, "refused"
        self.reply: Callable[[], str] = lambda: _items()

    async def __call__(self, payload: dict[str, Any], **attribution: Any) -> tuple[int, Any]:
        self.calls.append({"payload": payload, "attribution": attribution})
        if self.status != 200:
            return self.status, {"detail": self.detail}
        return 200, {
            "id": "cmpl", "model": "fake/model",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": self.reply()}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
        }

    def prompts(self) -> list[str]:
        return [c["payload"]["messages"][1]["content"] for c in self.calls]


@pytest.fixture
def console(ns, monkeypatch) -> _Console:  # noqa: F811 - a fixture
    """The worker with the one kind and its hook, the Router on, and the fakes."""
    from acb_auth import console_resolve
    from acb_llm import routed

    for name, value in (("_HANDLERS", {}), ("_PRUNE_SEEDED", {}), ("prune_hooks", []),
                        ("_SEEDED", {}), ("seed_hooks", [])):
        monkeypatch.setattr(worker, name, value)
    worker._stopping.clear()
    job.register_jobs()
    monkeypatch.setattr(get_settings(), "job_queue", True, raising=False)
    monkeypatch.setattr(routed, "routing_is_on", lambda: True)
    redis = FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(redis))
    fake = _Console()
    monkeypatch.setattr(console_resolve, "chat_completion_on_console", fake)
    yield fake
    for org in (ns.a, ns.b):
        _admin(ns.p, org, "DELETE FROM jobs WHERE kind = :k", k=job.KIND)


async def _tick(w: Any, org: str | None = None, *, seed: bool = True) -> dict[str, int]:
    """One pass of the worker over one org, with or without the seed."""
    worker._SEEDED.clear()
    if not seed:
        worker._SEEDED[(org or w.a, worker._hook_name(job.seed))] = worker.seed_bucket(
            datetime.now(UTC))
    async with tenant_engine_scope(w.dsn):
        return dict(await worker.run_org(org or w.a))


async def _queued(w: Any, chat: str, org: str | None = None) -> None:
    async with _as(w, org) as db:
        await queue.enqueue(db, job.KIND, {"channel_id": chat}, dedupe_key=chat)


def _imported(w: Any, chat: str, by: str | None = "admin", tz: str = "Asia/Kolkata",
              org: str | None = None) -> None:
    _admin(w.p, org or w.a,
           "INSERT INTO team_channel_imports (organization_id, channel_id, imported_by, tz) "
           "VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :by, :tz)",
           c=chat, by=_email(by) if by else None, tz=tz)


def _recent(n: int, prefix: str = "m", hours: float = 5, **over: Any) -> list[SourceMessage]:
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=hours)
    return [_msg(f"{prefix}{i}", at + timedelta(seconds=i), f"{prefix} text {i}.", **over)
            for i in range(n)]


async def _ready(w: Any, *messages: SourceMessage, readers: tuple[str, ...] = ("asha",),
                 title: str = "Pune sales", org: str | None = None, by: str = "admin") -> str:
    """A group with a reader, a payer and messages."""
    chat = await _group(w, *readers, title=title, org=org)
    await _fill(w, chat, list(messages) or _recent(3), org=org)
    _imported(w, chat, by, org=org)
    return chat


def _state(w: Any, chat: str) -> tuple[int | None, int]:
    return _rows(w.p, w.a, "SELECT insight_seq, insight_tries FROM team_channels "
                           "WHERE id = CAST(:c AS uuid)", c=chat)[0]


def _top(w: Any, chat: str) -> int:
    return _rows(w.p, w.a, "SELECT max(seq) FROM team_channel_messages "
                           "WHERE channel_id = CAST(:c AS uuid)", c=chat)[0][0]


def _found(w: Any, chat: str) -> list[tuple[Any, ...]]:
    return _rows(w.p, w.a, "SELECT m.source_key, i.kind, i.state FROM team_channel_insights i "
                           "JOIN team_channel_messages m ON m.id = i.message_id "
                           "WHERE i.channel_id = CAST(:c AS uuid) ORDER BY 1, 2", c=chat)


def _insight(w: Any, chat: str, key: str, kind: str = "promise", org: str | None = None,
             label: str = "A label", mark_by: str | None = None) -> str:
    """An insight of one message, and a mark of a member, made by the owner."""
    iid = _admin(w.p, org or w.a,
                 "INSERT INTO team_channel_insights (organization_id, channel_id, message_id, "
                 "kind, label) SELECT organization_id, channel_id, id, :k, :l "
                 "FROM team_channel_messages WHERE channel_id = CAST(:c AS uuid) "
                 "AND source_key = :s RETURNING id::text", c=chat, s=key, k=kind, l=label)[0]
    if mark_by is not None:
        _admin(w.p, org or w.a, "INSERT INTO team_channel_insight_marks (organization_id, "
                                "insight_id, user_id, state) VALUES (CAST(:o AS uuid), "
                                "CAST(:i AS uuid), CAST(:u AS uuid), 'not_needed')",
               i=iid, u=w.uid[mark_by])
    return iid


async def _read(w: Any, who: str, chat: str) -> Any:
    return await _http(w, who, "GET", f"/team-chats/{chat}/insights")


# ── The catalog ─────────────────────────────────────────────────────────────

@_DB_GATE
def test_each_table_holds_force_rls_and_a_second_run_changes_nothing(promoted) -> None:  # noqa: F811
    from tests.unit.test_team_chats_insights import MIGRATION

    asks = ("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = to_regclass(:t)",
            "SELECT indexdef FROM pg_indexes WHERE tablename = :t ORDER BY 1",
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = to_regclass(:t) ORDER BY 1",
            "SELECT policyname, qual, with_check FROM pg_policies "
            "WHERE tablename = :t AND policyname <> :h ORDER BY 1",
            "SELECT column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_name = :t ORDER BY 1")

    def catalog() -> dict[str, list[Any]]:
        with promoted.admin_engine.connect() as c:
            return {t: [c.execute(text(q), {"t": t, **({"h": HARNESS_POLICY} if ":h" in q else {})}).all()
                        for q in asks] for t in (
                "team_channel_insights", "team_channel_insight_marks", "team_channels",
                "team_channel_messages")}

    before = catalog()
    for table in ("team_channel_insights", "team_channel_insight_marks"):
        assert before[table][0] == [(True, True)], table
        policies = [p for p in before[table][3] if p[0] == f"{table}_tenant_isolation"]
        assert len(policies) == 1 and policies[0][1] and policies[0][2], table
    raw = promoted.admin_engine.raw_connection()
    try:
        raw.autocommit = True
        raw.cursor().execute(MIGRATION.read_text(encoding="utf-8"))
    finally:
        raw.close()
    assert catalog() == before


@_DB_GATE
async def test_another_org_reads_and_changes_no_row(ns, app_engine) -> None:  # noqa: F811
    chat = await _ready(ns)
    _insight(ns, chat, "m0", mark_by="asha")
    for org, want in ((ns.b, 0), (ns.a, 1)):
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            for table in ("team_channel_insight_marks", "team_channel_insights"):
                assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == want
                assert c.execute(text(f"UPDATE {table} SET state = state")).rowcount == want
                assert c.execute(text(f"DELETE FROM {table}")).rowcount == want


# ── Item 1, the flag ────────────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("off", ["flag", "router"])
async def test_dw1_an_org_off_the_flag_makes_no_call_and_no_row(
        ns, console, monkeypatch, off: str) -> None:  # noqa: F811
    from acb_llm import routed

    chat = await _ready(ns)
    console.reply = lambda: _items(_item(1))
    if off == "flag":
        monkeypatch.setattr(get_settings(), "team_chats_orgs", ns.b, raising=False)
        assert (await _read(ns, "asha", chat)).status_code == 404
    else:
        monkeypatch.setattr(routed, "routing_is_on", lambda: False)
    assert await _tick(ns) == {}, "the seed queues nothing"
    await _queued(ns, chat)
    assert await _tick(ns) == {"done": 1}
    assert console.calls == [] and _found(ns, chat) == [] and _state(ns, chat) == (None, 0)
    # The positive control.
    monkeypatch.setattr(get_settings(), "team_chats_orgs", ns.a, raising=False)
    monkeypatch.setattr(routed, "routing_is_on", lambda: True)
    assert await _tick(ns) == {"done": 1}
    assert len(console.calls) == 1 and _found(ns, chat) == [("m0", "promise", "open")]
    assert (await _read(ns, "asha", chat)).status_code == 200


# ── Items 2 and 3, who reads ────────────────────────────────────────────────

@_DB_GATE
async def test_dw2_only_a_reader_gets_the_insights(ns) -> None:  # noqa: F811
    chat = await _ready(ns)
    _insight(ns, chat, "m1", label=SECRET_LABEL)
    for who in ("owner", "admin", "ben", "bea", "bob"):
        got, unknown = await _read(ns, who, chat), await _read(ns, who, MISSING)
        assert got.status_code == 404 and _answer(got) == _answer(unknown), who
    assert SECRET_LABEL in (await _read(ns, "asha", chat)).text


@_DB_GATE
async def test_dw2_a_read_holds_the_message_and_the_last_30_days(ns) -> None:  # noqa: F811
    now = datetime.now(UTC).replace(microsecond=0)
    chat = await _ready(
        ns, _msg("old", now - timedelta(days=31)), _msg("a", now - timedelta(hours=3)),
        _msg("b", now - timedelta(hours=1), "kal bhej dunga", sender_label=None,
             sender_address="+919812345678"), _msg("c", now - timedelta(hours=2), "x" * 900))
    ids = {k: _insight(ns, chat, k) for k in ("old", "a", "b", "c")}
    other = await _ready(ns, title="Nashik")
    _insight(ns, other, "m0")
    _admin(ns.p, ns.a, "UPDATE team_channel_insights SET state = 'closed', sure = true, "
                       "due_on = '2026-12-12' WHERE id = CAST(:i AS uuid)", i=ids["a"])
    body = (await _read(ns, "asha", chat)).json()
    assert body["chat"] == {"id": chat, "title": "Pune sales", "kind": "whatsapp_group"}
    got = body["insights"]
    assert [g["id"] for g in got] == [ids["b"], ids["c"], ids["a"]], "newest first"
    assert all(set(g) == {"id", "kind", "label", "due_on", "sure", "state", "sent_at", "sender",
                          "body", "message_id"} for g in got)
    assert (got[0]["sender"], got[0]["body"]) == ("+919812345678", "kal bhej dunga")
    assert datetime.fromisoformat(got[0]["sent_at"]) == now - timedelta(hours=1)
    assert (got[0]["state"], got[0]["sure"], got[0]["due_on"]) == ("open", False, None)
    assert (got[2]["state"], got[2]["sure"], got[2]["due_on"]) == ("closed", True, "2026-12-12")
    assert got[1]["body"] == "x" * insights.EXCERPT


@_DB_GATE
async def test_dw3_a_reader_who_is_taken_off_loses_the_insights_at_once(ns) -> None:  # noqa: F811
    chat = await _ready(ns, readers=("asha", "ben"))
    _insight(ns, chat, "m0")
    assert len((await _read(ns, "ben", chat)).json()["insights"]) == 1
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{chat}",
                    json={"remove_readers": [_email("ben")]})
    assert r.status_code == 200, r.text
    assert _answer(await _read(ns, "ben", chat)) == _answer(await _read(ns, "ben", MISSING))
    assert len((await _read(ns, "asha", chat)).json()["insights"]) == 1


# ── Items 4 and 5, the life of a row ────────────────────────────────────────

def _both(w: Any) -> tuple[int, int]:
    return _count(w, "team_channel_insights"), _count(w, "team_channel_insight_marks")


@_DB_GATE
async def test_dw4_the_sweep_and_the_remove_leave_no_insight_and_no_mark(ns) -> None:  # noqa: F811
    now = datetime.now(UTC)
    swept = await _ready(ns, _msg("old", now - timedelta(days=40)), _msg("new", now))
    kept = await _ready(ns, title="Nashik")
    for chat, key in ((swept, "old"), (swept, "new"), (kept, "m0")):
        _insight(ns, chat, key, mark_by="asha")
    assert _both(ns) == (3, 3)
    _admin(ns.p, ns.a, "UPDATE team_channels SET keep_days = 30")
    async with tenant_engine_scope(ns.dsn):
        assert await sweep.sweep_once() == 1
    assert _both(ns) == (2, 2)
    assert (await _http(ns, "admin", "DELETE", f"/team-chats/{swept}")).status_code == 200
    assert _both(ns) == (1, 1) and _found(ns, kept) == [("m0", "promise", "open")]


@_DB_GATE
async def test_dw4_a_member_who_goes_takes_only_their_marks(ns) -> None:  # noqa: F811
    chat = await _ready(ns)
    _insight(ns, chat, "m0", mark_by="asha")
    uid = _admin(ns.p, ns.a, "INSERT INTO app_user (email, organization_id, status) VALUES "
                             "(:e, CAST(:o AS uuid), 'active') RETURNING id::text",
                 e=_email("leaver"))[0]
    _admin(ns.p, ns.a, "INSERT INTO team_channel_insight_marks (organization_id, insight_id, "
                       "user_id, state) SELECT organization_id, id, CAST(:u AS uuid), 'task' "
                       "FROM team_channel_insights", u=uid)
    assert _both(ns) == (1, 2)
    _admin(ns.p, ns.a, "DELETE FROM app_user WHERE id = CAST(:u AS uuid)", u=uid)
    assert _both(ns) == (1, 1)


@_DB_GATE
async def test_dw5_an_insight_names_a_message_of_its_own_group(ns) -> None:  # noqa: F811
    mine, sister = await _ready(ns), await _ready(ns, title="Nashik")
    theirs = await _ready(ns, readers=("bob",), org=ns.b, by="bea")
    ids = {c: _rows(ns.p, o, "SELECT id::text FROM team_channel_messages "
                             "WHERE channel_id = CAST(:c AS uuid) LIMIT 1", c=c)[0][0]
           for c, o in ((mine, ns.a), (sister, ns.a), (theirs, ns.b))}

    async def put(channel: str, message: str) -> None:
        async with _as(ns) as db:
            await db.execute(text(
                "INSERT INTO team_channel_insights (channel_id, message_id, kind, label) "
                "VALUES (CAST(:c AS uuid), CAST(:m AS uuid), 'promise', 'x')"),
                {"c": channel, "m": message})

    await put(mine, ids[mine])  # the control
    for channel, message in ((mine, ids[sister]), (mine, ids[theirs]), (theirs, ids[theirs])):
        with pytest.raises(IntegrityError):
            await put(channel, message)
    assert _count(ns, "team_channel_insights") == 1


# ── Item 7, a bad answer ────────────────────────────────────────────────────

@_DB_GATE
async def test_dw7_three_bad_answers_move_the_group_past_the_batch(ns, console) -> None:  # noqa: F811
    chat = await _ready(ns)
    console.reply = lambda: "I cannot do that."
    for calls, want in ((1, (None, 1)), (2, (None, 2)), (3, (_top(ns, chat), 0))):
        assert await _tick(ns) == {"done": 1}, "the job ends, and it does not try again"
        assert (len(console.calls), _state(ns, chat)) == (calls, want)
    assert await _tick(ns) == {} and len(console.calls) == 3
    # A good answer between two bad ones starts the count again.
    await _fill(ns, chat, _recent(1, "n", 1))
    await _tick(ns)
    assert _state(ns, chat)[1] == 1
    console.reply = lambda: _items(_item(1))
    await _tick(ns)
    assert _state(ns, chat) == (_top(ns, chat), 0) and _found(ns, chat) == [
        ("n0", "promise", "open")]


# ── Item 8, once ────────────────────────────────────────────────────────────

@_DB_GATE
async def test_dw8_the_same_batch_twice_gives_each_insight_once(ns, console) -> None:  # noqa: F811
    chat = await _ready(ns)
    console.reply = lambda: _items(_item(1), _item(1, "problem"), _item(2))
    await _tick(ns)
    want = [("m0", "problem", "open"), ("m0", "promise", "open"), ("m1", "promise", "open")]
    assert _found(ns, chat) == want
    _admin(ns.p, ns.a, "UPDATE team_channels SET insight_seq = NULL")
    await _tick(ns)
    assert len(console.calls) == 2 and _found(ns, chat) == want


@_DB_GATE
@pytest.mark.parametrize("change", ["lease", "cursor", "removed", "flag", "none"])
async def test_dw8_a_change_during_the_call_wins(
        ns, console, monkeypatch, change: str) -> None:  # noqa: F811
    """A job that lost its lease writes nothing, and so does one whose group
    moved, went or left the flag. ``none`` is the positive control."""
    chat = await _ready(ns)
    sql = {"lease": "UPDATE jobs SET locked_by = gen_random_uuid()",
           "cursor": "UPDATE team_channels SET insight_seq = 1",
           "removed": "UPDATE team_channels SET state = 'archived', archived_at = now()"}

    def reply() -> str:
        if change in sql:
            _admin(ns.p, ns.a, sql[change])
        elif change == "flag":
            monkeypatch.setattr(get_settings(), "team_chats_orgs", "", raising=False)
        return _items(_item(1))

    console.reply = reply
    got = await _tick(ns)
    assert len(console.calls) == 1
    if change == "none":
        assert got == {"done": 1} and len(_found(ns, chat)) == 1
    else:
        assert got == {"lost" if change == "lease" else "done": 1}
        assert _found(ns, chat) == []
        assert _state(ns, chat) == (1 if change == "cursor" else None, 0)


@_DB_GATE
async def test_dw8_a_message_that_goes_during_the_call_gives_no_row(ns, console) -> None:  # noqa: F811
    chat = await _ready(ns)

    def reply() -> str:
        _admin(ns.p, ns.a, "DELETE FROM team_channel_messages WHERE source_key = 'm0'")
        return _items(_item(1), _item(2))

    console.reply = reply
    assert await _tick(ns) == {"done": 1}
    assert _found(ns, chat) == [("m1", "promise", "open")] and _state(ns, chat)[0] is not None


@_DB_GATE
async def test_dw8_a_delete_that_runs_fails_no_batch(ns) -> None:  # noqa: F811
    """The write waits for the delete of the sweep, and then finds no message."""
    chat = await _ready(ns)
    mids = dict(_rows(ns.p, ns.a, "SELECT source_key, id::text FROM team_channel_messages"))
    found = [insights.NewInsight(mids[k], "promise", "x", date(2026, 12, 12), True)
             for k in ("m0", "m1")]
    with ns.p.admin_engine.connect() as c:
        tx = c.begin()
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
        c.execute(text("DELETE FROM team_channel_messages WHERE source_key = 'm0'"))

        async def write() -> int:
            async with _as(ns) as db:
                return await insights.add(db, chat, found)

        task = asyncio.create_task(write())
        await asyncio.sleep(1)
        assert not task.done(), "it waits for the delete"
        tx.commit()
        assert await asyncio.wait_for(task, 20) == 1
    assert _found(ns, chat) == [("m1", "promise", "open")]


#: What a live edit and a live delete write (``ingest._EDIT_SQL`` and
#: ``ingest._DELETE_SQL``), on the message ``m0``.
_LIVE = {
    "edit": "UPDATE team_channel_messages SET body = 'new words', edited = true "
            "WHERE source_key = 'm0'",
    "delete": "UPDATE team_channel_messages SET kind = 'deleted', body = '', media_name = NULL "
              "WHERE source_key = 'm0'",
}


@_DB_GATE
@pytest.mark.parametrize("change", ["edit", "delete"])
async def test_a_live_change_during_the_call_writes_nothing(
        ns, console, change: str) -> None:  # noqa: F811
    """TC-WA-3 item 7. A live edit or delete between the read and the add
    makes the batch stale. No insight comes from the old words, and the
    cursor stays, so a later run reads the new words."""
    chat = await _ready(ns)

    def reply() -> str:
        _admin(ns.p, ns.a, _LIVE[change])
        return _items(_item(1), _item(2))

    console.reply = reply
    assert await _tick(ns) == {"done": 1}
    assert len(console.calls) == 1
    assert _found(ns, chat) == []
    assert _state(ns, chat)[0] is None


@_DB_GATE
async def test_a_message_that_a_live_delete_marked_gets_no_insight(ns) -> None:  # noqa: F811
    chat = await _ready(ns)
    _admin(ns.p, ns.a, _LIVE["delete"])
    mids = dict(_rows(ns.p, ns.a, "SELECT source_key, id::text FROM team_channel_messages"))
    found = [insights.NewInsight(mids[k], "promise", "x", date(2026, 12, 12), True)
             for k in ("m0", "m1")]
    async with _as(ns) as db:
        assert await insights.add(db, chat, found) == 1
    assert _found(ns, chat) == [("m1", "promise", "open")]


# ── Item 9, what it reads ───────────────────────────────────────────────────

@_DB_GATE
async def test_dw9_a_first_import_reads_30_days_and_the_cursor_ends_at_the_top(
        ns, console) -> None:  # noqa: F811
    now = datetime.now(UTC)
    chat = await _ready(
        ns, *(_msg(f"old{i}", now - timedelta(days=31 + i), f"old text {i}.") for i in range(5)),
        *_recent(70), _msg("sys", now - timedelta(hours=1), "Arun left", kind="system"),
        _msg("gone", now - timedelta(hours=1), "no words", kind="deleted"))
    assert await _tick(ns) == {"done": 1}, "one job reads both batches"
    prompts = console.prompts()
    assert len(prompts) == 2
    assert "60. [" in prompts[0] and "61. [" not in prompts[0]
    assert "m text 59." in prompts[0] and "m text 60." not in prompts[0]
    assert "1. [" in prompts[1] and "10. [" in prompts[1] and "11. [" not in prompts[1]
    assert prompts[1].count("\n- [") == insight_batch.CONTEXT and "m text 40." in prompts[1]
    assert not [p for p in prompts if "old text" in p or "Arun left" in p or "no words" in p]
    assert _state(ns, chat) == (_top(ns, chat), 0)
    assert await _tick(ns) == {}, "nothing waits"
    # A message that nobody can act on moves the cursor with no call.
    await _fill(ns, chat, [_msg("sys2", now, "Arun joined", kind="system")])
    assert await _tick(ns) == {"done": 1}
    assert len(console.calls) == 2 and _state(ns, chat)[0] == _top(ns, chat)
    # And the seed does not see a message that is too old.
    await _fill(ns, chat, [_msg("old9", now - timedelta(days=45))])
    assert await _tick(ns) == {}


@_DB_GATE
async def test_a_long_group_goes_on_in_a_new_job(ns, console, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(job, "MAX_CALLS", 2)
    chat = await _ready(ns, *_recent(150))
    await _queued(ns, chat)
    assert await _tick(ns, seed=False) == {"done": 1}, "the rest waits for other orgs"
    assert len(console.calls) == 2
    waits = ("SELECT run_at > now() + interval '30 seconds' FROM jobs "
             "WHERE kind = :k AND state = 'queued'")
    assert _rows(ns.p, ns.a, waits, k=job.KIND) == [(True,)]
    async with tenant_engine_scope(ns.dsn):  # an import finds the job that waits
        await job.after_import(ns.a, chat)
    assert _rows(ns.p, ns.a, waits, k=job.KIND) == [(True,)]
    # A minute back: the job reads the clock of Python, which can be behind the database.
    _admin(ns.p, ns.a, "UPDATE jobs SET run_at = now() - interval '1 minute' "
                       "WHERE state = 'queued'")
    assert await _tick(ns, seed=False) == {"done": 1}
    assert len(console.calls) == 3 and _state(ns, chat)[0] == _top(ns, chat)


@_DB_GATE
async def test_an_import_that_runs_is_left_alone(ns, console) -> None:  # noqa: F811
    chat = await _ready(ns)
    with ns.p.admin_engine.connect() as c:
        tx = c.begin()
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
        c.execute(text("SELECT 1 FROM team_channels FOR NO KEY UPDATE"))
        assert await asyncio.wait_for(_tick(ns), 20) == {"done": 1}
        assert console.calls == []
        tx.rollback()
    assert await _tick(ns) == {"done": 1}
    assert len(console.calls) == 1 and _state(ns, chat)[0] == _top(ns, chat)


# ── Item 10, the payer and the reader ───────────────────────────────────────

@_DB_GATE
async def test_dw10_a_group_with_no_reader_or_no_payer_makes_no_call(ns, console) -> None:  # noqa: F811
    chat = await _ready(ns, by="ben")

    def suspend(who: str, status: str) -> None:
        _admin(ns.p, ns.a, "UPDATE app_user SET status = :s WHERE email = :e",
               s=status, e=_email(who))

    async def no_call() -> None:
        assert await _tick(ns) == {}, "the seed queues nothing"
        await _queued(ns, chat)
        assert await _tick(ns) == {"done": 1}
        assert console.calls == [] and _state(ns, chat) == (None, 0)

    for who in ("asha", "ben"):  # the one reader, and the payer
        suspend(who, "suspended")
        try:
            await no_call()
        finally:
            suspend(who, "active")
    _admin(ns.p, ns.a, "DELETE FROM team_channel_readers")
    await no_call()
    _admin(ns.p, ns.a, "INSERT INTO team_channel_readers (organization_id, channel_id, user_id, "
                       "added_by) SELECT organization_id, id, CAST(:u AS uuid), 'a@x.test' "
                       "FROM team_channels", u=ns.uid["asha"])
    # Each import is of a member who was purged.
    _admin(ns.p, ns.a, "UPDATE team_channel_imports SET imported_by = NULL")
    await no_call()
    _admin(ns.p, ns.a, "UPDATE team_channel_imports SET imported_by = :e", e=_email("ben"))
    # The positive control: the call names the member of the newest import.
    assert await _tick(ns) == {"done": 1}
    assert len(console.calls) == 1
    assert _email("ben") in repr(console.calls[0]["attribution"])


@_DB_GATE
async def test_tcl6_when_the_newest_importer_leaves_the_one_before_pays(ns, console) -> None:  # noqa: F811
    """TC-L6 (task 6169). "What happened" of a group goes on when the person who
    added the newest file is suspended, and when a purge clears the name. The
    zone stays the one of the newest file."""
    chat = await _ready(ns, by="ben")
    _imported(ns, chat, "nobody", tz="Asia/Dubai")

    async def payer(who: str, call: int) -> None:
        assert await _tick(ns) == {"done": 1} and len(console.calls) == call
        said = repr(console.calls[call - 1]["attribution"])
        assert [w for w in ("ben", "nobody") if _email(w) in said] == [who]
        assert "in the time zone Asia/Dubai." in console.prompts()[call - 1]

    await payer("nobody", 1)  # active, so the newest one pays
    await _fill(ns, chat, _recent(2, prefix="n", hours=2))
    _set_status(ns, "nobody", "suspended")
    try:
        await payer("ben", 2)
    finally:
        _set_status(ns, "nobody", "active")
    _admin(ns.p, ns.a, "UPDATE team_channel_imports SET imported_by = NULL "
                       "WHERE imported_by = :e", e=_email("nobody"))
    await _fill(ns, chat, _recent(2, prefix="p", hours=1))
    await payer("ben", 3)


# ── Item 11, the money ──────────────────────────────────────────────────────

@_DB_GATE
async def test_dw11_the_cap_of_the_day_stops_the_calls(ns, console, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(job, "CALLS_A_DAY", 1)
    chats = [await _ready(ns), await _ready(ns, title="Nashik")]
    other = await _ready(ns, readers=("bob",), org=ns.b, by="bea")
    assert await _tick(ns) == {"done": 2}
    assert len(console.calls) == 1
    assert sorted(_state(ns, c) == (None, 0) for c in chats) == [False, True]
    assert await _tick(ns) == {"done": 1} and len(console.calls) == 1
    assert await _tick(ns, ns.b) == {"done": 1} and len(console.calls) == 2, "another org"
    assert other


@_DB_GATE
async def test_dw11_a_batch_that_the_vendor_refuses_does_not_stick(ns, console) -> None:  # noqa: F811
    chat = await _ready(ns)
    console.status, console.detail = 400, "unknown tier 'x'"
    await _tick(ns)
    assert _state(ns, chat) == (None, 0), "a refusal of the Console counts no try"
    console.detail = job.VENDOR_REFUSED
    for _ in range(3):
        assert await _tick(ns) == {"done": 1}
    assert _state(ns, chat) == (_top(ns, chat), 0)
    assert await _tick(ns) == {} and len(console.calls) == 4


@_DB_GATE
@pytest.mark.parametrize("status", [402, 429, 503])
async def test_dw11_a_refused_payment_moves_no_cursor(ns, console, status: int) -> None:  # noqa: F811
    chat = await _ready(ns)
    console.status = status
    for _ in range(4):
        assert await _tick(ns) == {"done": 1}
        assert _state(ns, chat) == (None, 0)
    console.status, console.reply = 200, lambda: _items(_item(1))
    await _tick(ns)
    assert _state(ns, chat)[0] == _top(ns, chat) and len(_found(ns, chat)) == 1


# ── Item 14, no word leaves ─────────────────────────────────────────────────

@_DB_GATE
@pytest.mark.parametrize("case", ["good", "bad_answer", "refused", "database"])
async def test_dw14_no_log_no_job_and_no_usage_label_holds_a_word(
        ns, console, monkeypatch, caplog, case: str) -> None:  # noqa: F811
    # LiteLLM writes each prompt of each caller at DEBUG, so a box runs at INFO.
    caplog.set_level(logging.INFO)
    for module in (job, worker, queue):
        monkeypatch.setattr(module, "_log", structlog.get_logger("tc5a"))
    now = datetime.now(UTC) - timedelta(minutes=5)
    chat = await _ready(
        ns, _msg("k0", now, SECRET_TEXT, sender_label=SECRET_NAME),
        _msg("k1", now, "hi", sender_label=None, sender_address=SECRET_PHONE),
        title=SECRET_TITLE)
    console.reply = lambda: _items(_item(1, label=SECRET_LABEL)) if case != "bad_answer" else (
        f"no json: {SECRET_TEXT} {SECRET_LABEL}")
    if case == "refused":
        console.status = 402
    if case == "database":
        monkeypatch.setattr(insights, "_ADD_SQL", insights._ADD_SQL.replace(
            "n.label", "n.label || n.no_such_column"))
    with structlog.testing.capture_logs() as events:
        got = await _tick(ns)
    assert got == {"retry" if case == "database" else "done": 1}
    assert len(console.calls) == 1 and SECRET_TEXT in console.prompts()[0]
    shown = "\n".join([*(json.dumps(e, default=str) for e in events),
                       *(r.getMessage() for r in caplog.records),
                       *(r.exc_text or "" for r in caplog.records)])
    assert "team_chats.insights" in shown, "the log of the job is captured"
    jobs = repr(_rows(ns.p, ns.a, "SELECT payload, last_error, dedupe_key FROM jobs "
                                  "WHERE kind = :k", k=job.KIND))
    usage = repr(console.calls[0]["attribution"]) + repr(
        {k: v for k, v in console.calls[0]["payload"].items() if k != "messages"})
    for where in (shown, jobs, usage):
        assert not _leaks(where) and SECRET_LABEL not in where, where
    assert _rows(ns.p, ns.a, "SELECT payload FROM jobs WHERE kind = :k", k=job.KIND) == [
        ({"channel_id": chat},)]
    error = _rows(ns.p, ns.a, "SELECT last_error FROM jobs WHERE kind = :k", k=job.KIND)[0][0]
    assert error == ("InsightsFailed: the job of the insights did not finish"
                     if case == "database" else None)
    if case == "database":
        assert _state(ns, chat) == (None, 0), "the cursor is in the transaction of the rows"
    assert job.FEATURE in usage and chat not in usage


# ── TC-9a: a group linked from Connect WhatsApp (§7.13.1) ────────────────

def _link(w: Any, chat: str, by: str | None, org: str | None = None,
          jid: str = "120363000000000001@g.us", uid: str | None = None) -> None:
    """An open link of Connect WhatsApp, made by *by*, as ``wa_link`` makes it."""
    _admin(w.p, org or w.a,
           "INSERT INTO team_chat_wa_links (organization_id, channel_id, group_jid, linked_by, "
           "notice_confirmed_at) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :j, "
           "CAST(:u AS uuid), now())",
           c=chat, j=jid, u=uid if uid is not None else (w.uid[by] if by else None))


async def _live(w: Any, *messages: SourceMessage, readers: tuple[str, ...] = ("asha",),
                by: str | None = "ben", org: str | None = None, title: str = "Pune sales",
                jid: str = "120363000000000001@g.us") -> str:
    """A group linked from Connect WhatsApp: messages of the live door, an
    open link, and NO import."""
    chat = await _group(w, *readers, title=title, org=org)
    await _fill(w, chat, list(messages) or _recent(3), source="trial", org=org)
    _link(w, chat, by, org=org, jid=jid)
    assert _count(w, "team_channel_imports", org, "channel_id = CAST(:c AS uuid)", c=chat) == 0
    return chat


def _set_status(w: Any, who: str, status: str, org: str | None = None) -> None:
    _admin(w.p, org or w.a, "UPDATE app_user SET status = :s WHERE email = :e",
           s=status, e=_email(who))


@pytest.fixture
def org_zone(ns):  # noqa: F811 - a fixture
    """The zone of the work-schedule policy of org A. The row of before comes
    back after the test."""
    from tests.unit.test_brief_run_r8 import _set_org_zone

    was = _rows(ns.p, ns.a, "SELECT value FROM org_settings WHERE key = 'work_schedule' "
                            "AND organization_id = CAST(:o AS uuid)")
    yield lambda zone: _set_org_zone(ns, ns.a, zone)
    _set_org_zone(ns, ns.a, None)
    if was:
        _admin(ns.p, ns.a, "INSERT INTO org_settings (organization_id, key, value) VALUES "
                           "(CAST(:o AS uuid), 'work_schedule', CAST(:v AS jsonb))",
               v=json.dumps(was[0][0]))


@_DB_GATE
async def test_tc9a_a_live_group_with_no_import_is_read_and_the_linker_pays(
        ns, console, org_zone) -> None:  # noqa: F811
    """Items 1, 2, 3 and 7. Ben linked the group and reads none of it. Asha
    reads it. The job reads it in Ben's name, in the zone of the org."""
    org_zone("Asia/Dubai")
    chat = await _live(ns, by="ben")
    console.reply = lambda: _items(_item(1, label="Will send it"))
    async with _as(ns) as db:
        assert await insight_batch.waiting(db) == [chat]
    assert await _tick(ns) == {"done": 1}
    assert len(console.calls) == 1
    attribution = repr(console.calls[0]["attribution"])
    assert _email("ben") in attribution and _email("asha") not in attribution
    assert job.FEATURE in attribution and chat not in attribution, "no group in the usage row"
    assert "in the time zone Asia/Dubai." in console.prompts()[0]
    assert _state(ns, chat) == (_top(ns, chat), 0)
    assert len(_found(ns, chat)) == 1
    got = await _read(ns, "asha", chat)
    assert got.status_code == 200 and len(got.json()["insights"]) == 1
    assert await _tick(ns) == {} and len(console.calls) == 1, "nothing new, no call"


@_DB_GATE
async def test_tc9a_a_live_group_of_an_org_with_no_zone_reads_utc(ns, console, org_zone) -> None:  # noqa: F811
    org_zone(None)
    await _live(ns)
    assert await _tick(ns) == {"done": 1}
    assert "in the time zone UTC." in console.prompts()[0]


@_DB_GATE
async def test_tc9a_no_linker_means_no_call(ns, console) -> None:  # noqa: F811
    """Items 1 and 5. A suspended linker, a purged linker, and a group with
    no open link make no call and move no cursor."""
    chat = await _live(ns, by="ben")

    async def no_call() -> None:
        async with _as(ns) as db:
            assert await insight_batch.waiting(db) == []
            assert await insight_batch.read_batch(db, chat) is None
        assert await _tick(ns) == {}, "the seed queues nothing"
        await _queued(ns, chat)
        assert await _tick(ns) == {"done": 1}
        assert console.calls == [] and _state(ns, chat) == (None, 0)

    _set_status(ns, "ben", "suspended")
    try:
        await no_call()
    finally:
        _set_status(ns, "ben", "active")
    # The purge of the linker (``wa_link.forget_member``) sets linked_by to null.
    _admin(ns.p, ns.a, "UPDATE team_chat_wa_links SET linked_by = NULL")
    await no_call()
    _admin(ns.p, ns.a, "UPDATE team_chat_wa_links SET linked_by = CAST(:u AS uuid)",
           u=ns.uid["ben"])
    _admin(ns.p, ns.a, "UPDATE team_chat_wa_links SET unlinked_at = now()")
    await no_call()
    # The positive control: an admin links the group again.
    _link(ns, chat, "admin")
    assert await _tick(ns) == {"done": 1} and len(console.calls) == 1
    assert _email("admin") in repr(console.calls[0]["attribution"])


@_DB_GATE
async def test_tc9a_a_live_group_with_no_active_reader_makes_no_call(ns, console) -> None:  # noqa: F811
    chat = await _live(ns, by="ben")
    _set_status(ns, "asha", "suspended")
    try:
        assert await _tick(ns) == {}
        await _queued(ns, chat)
        assert await _tick(ns) == {"done": 1} and console.calls == []
    finally:
        _set_status(ns, "asha", "active")


@_DB_GATE
async def test_tc9a_an_active_importer_pays_first_and_the_import_zone_wins(
        ns, console, org_zone) -> None:  # noqa: F811
    """Items 1 and 2. A file of Nobody came before the link. Nobody pays
    while active, and the zone is the zone of the import. When Nobody leaves,
    the linker pays, and the zone is still the zone of the import."""
    org_zone("Asia/Dubai")
    chat = await _live(ns, *_recent(2), by="ben")
    _imported(ns, chat, "nobody", tz="Asia/Kolkata")
    assert await _tick(ns) == {"done": 1}
    assert _email("nobody") in repr(console.calls[0]["attribution"])
    assert _email("ben") not in repr(console.calls[0]["attribution"])
    assert "in the time zone Asia/Kolkata." in console.prompts()[0]
    await _fill(ns, chat, _recent(2, prefix="n", hours=1), source="trial")
    _set_status(ns, "nobody", "suspended")
    try:
        assert await _tick(ns) == {"done": 1} and len(console.calls) == 2
        assert _email("ben") in repr(console.calls[1]["attribution"])
        assert "in the time zone Asia/Kolkata." in console.prompts()[1]
    finally:
        _set_status(ns, "nobody", "active")


@_DB_GATE
async def test_tc9a_a_member_of_another_org_never_pays(ns, console) -> None:  # noqa: F811
    """Item 4. The foreign key of ``linked_by`` names no org. A link of org B
    that names a member of org A pays nothing, and org B sees no group of A."""
    mine = await _live(ns, by="ben")
    theirs = await _group(ns, "bob", org=ns.b, title="Their group")
    await _fill(ns, theirs, _recent(3), source="trial", org=ns.b)
    _link(ns, theirs, None, org=ns.b, uid=ns.uid["ben"])
    async with _as(ns, ns.b) as db:
        assert await insight_batch.waiting(db) == []
        assert await insight_batch.read_batch(db, theirs) is None
        assert await insight_batch.read_batch(db, mine) is None, "a group of another org"
    assert await _tick(ns, ns.b) == {}
    await _queued(ns, theirs, ns.b)
    assert await _tick(ns, ns.b) == {"done": 1} and console.calls == []
    async with _as(ns) as db:
        assert await insight_batch.waiting(db) == [mine], "org A sees only its own group"
    # The positive control: Bea of org B links it, and Bea pays.
    _admin(ns.p, ns.b, "UPDATE team_chat_wa_links SET unlinked_at = now()")
    _link(ns, theirs, "bea", org=ns.b, jid="120363000000000002@g.us")
    assert await _tick(ns, ns.b) == {"done": 1} and len(console.calls) == 1
    paid = repr(console.calls[0]["attribution"])
    assert _email("bea") in paid and _email("ben") not in paid


@_DB_GATE
async def test_tc9a_at_the_cap_the_cursor_of_a_live_group_stays(
        ns, console, monkeypatch) -> None:  # noqa: F811
    """Item 8. A live group never ends, so only the cap of the day bounds the
    calls. At the cap the job ends with ``daily_cap`` and the cursor stays."""
    monkeypatch.setattr(job, "CALLS_A_DAY", 1)
    first = await _live(ns, title="Pune sales")
    second = await _live(ns, title="Nashik", jid="120363000000000002@g.us")
    reasons: list[str] = []
    real_end = job._end

    async def end(org: str, claim: Any, reason: str, **kw: Any) -> None:
        reasons.append(reason)
        await real_end(org, claim, reason, **kw)

    monkeypatch.setattr(job, "_end", end)
    assert await _tick(ns) == {"done": 2}
    assert len(console.calls) == 1 and sorted(reasons) == ["daily_cap", "read"]
    capped = [c for c in (first, second) if _state(ns, c) == (None, 0)]
    assert len(capped) == 1, "the group at the cap keeps its cursor"
    assert _state(ns, capped[0]) == (None, 0)
    async with _as(ns) as db:
        assert await insight_batch.waiting(db) == capped, "it waits for the next day"


@_DB_GATE
async def test_tc9a_no_log_line_names_a_live_group(ns, console, monkeypatch, caplog) -> None:  # noqa: F811
    """Item 9. No log line holds a text, a name, a phone or a group id."""
    caplog.set_level(logging.INFO)
    for module in (job, worker, queue):
        monkeypatch.setattr(module, "_log", structlog.get_logger("tc9a"))
    now = datetime.now(UTC) - timedelta(minutes=5)
    chat = await _live(
        ns, _msg("k0", now, SECRET_TEXT, sender_label=SECRET_NAME),
        _msg("k1", now, "hi", sender_label=None, sender_address=SECRET_PHONE),
        title=SECRET_TITLE)
    console.reply = lambda: _items(_item(1, label=SECRET_LABEL))
    with structlog.testing.capture_logs() as events:
        assert await _tick(ns) == {"done": 1}
    shown = "\n".join([*(json.dumps(e, default=str) for e in events),
                       *(r.getMessage() for r in caplog.records)])
    assert "team_chats.insights" in shown, "the log of the job is captured"
    assert not _leaks(shown) and SECRET_LABEL not in shown
    assert chat not in shown and "120363000000000001" not in shown
    assert _email("ben") not in shown


@_DB_GATE
async def test_tc9a_the_list_says_which_group_is_live(ns) -> None:  # noqa: F811
    """Item 6. ``GET /team-chats`` gives ``live`` for each group."""
    live = await _live(ns, title="Pune sales")
    files = await _ready(ns, title="Nashik")
    gone = await _live(ns, title="Old", jid="120363000000000003@g.us")
    _admin(ns.p, ns.a, "UPDATE team_chat_wa_links SET unlinked_at = now() "
                       "WHERE channel_id = CAST(:c AS uuid)", c=gone)
    for who in ("asha", "admin"):
        got = await _http(ns, who, "GET", "/team-chats")
        assert got.status_code == 200
        flags = {c["id"]: c["live"] for c in got.json()["chats"]}
        assert flags == {live: True, files: False, gone: False}, who
    got = await _http(ns, "bob", "GET", "/team-chats")
    assert live not in got.text and gone not in got.text, "another org sees nothing"


# ── Item 15, a later message ────────────────────────────────────────────────

@_DB_GATE
async def test_dw15_a_later_message_closes_a_question(ns, console) -> None:  # noqa: F811
    chat = await _ready(ns, *_recent(2))
    console.reply = lambda: _items(_item(1, "question", "When does the truck leave?"),
                                   _item(2, "decision", "The price stays"))
    await _tick(ns)
    asked = [("m0", "question", "open"), ("m1", "decision", "open")]
    assert _found(ns, chat) == asked
    # The number of a message, and of a row that is not shown, close nothing.
    await _fill(ns, chat, _recent(1, "n", 2))
    console.reply = lambda: _items(closed=(1, 2, 102))
    await _tick(ns)
    prompt = console.prompts()[-1]
    assert "101. question: When does the truck leave?" in prompt
    assert "The price stays" not in prompt, "a decision waits for nobody"
    assert _found(ns, chat) == asked
    await _fill(ns, chat, _recent(1, "p", 1))
    console.reply = lambda: _items(closed=(101,))
    await _tick(ns)
    assert _found(ns, chat) == [("m0", "question", "closed"), ("m1", "decision", "open")]
    await _fill(ns, chat, _recent(1, "q", 0.5))
    await _tick(ns)
    assert "OPEN WORK" not in console.prompts()[-1]


@_DB_GATE
async def test_dw15_an_old_message_that_comes_late_closes_no_newer_item(
        ns, console) -> None:  # noqa: F811
    chat = await _ready(ns, *_recent(2))
    console.reply = lambda: _items(_item(1, "question"))
    await _tick(ns)
    console.reply = lambda: _items(closed=(101,))
    await _fill(ns, chat, _recent(1, "late", 9))
    await _tick(ns)
    assert "OPEN WORK" not in console.prompts()[-1]
    assert _found(ns, chat) == [("m0", "question", "open")]
    await _fill(ns, chat, _recent(1, "new", 1))  # the control
    await _tick(ns)
    assert _found(ns, chat) == [("m0", "question", "closed")]


@_DB_GATE
async def test_a_message_of_a_wrong_clock_shows_nowhere(ns, console) -> None:  # noqa: F811
    now = datetime.now(UTC)
    chat = await _ready(ns, _msg("far", now + timedelta(days=2), "far text"),
                        _msg("near", now + timedelta(hours=2), "near text"))
    _insight(ns, chat, "far")
    near = _insight(ns, chat, "near")
    assert [i["id"] for i in (await _read(ns, "asha", chat)).json()["insights"]] == [near]
    await _tick(ns)
    assert "near text" in console.prompts()[0] and "far text" not in console.prompts()[0]
    assert _state(ns, chat)[0] == _top(ns, chat)


# ── Item 17 and the import ──────────────────────────────────────────────────

@_DB_GATE
async def test_dw17_no_list_and_no_import_shows_a_count(ns) -> None:  # noqa: F811
    first = await _add(ns, _export(*_day(3)))
    chat = first.json()["chat"]["id"]
    lists = [(await _http(ns, who, "GET", "/team-chats")).json() for who in ("asha", "admin")]
    _admin(ns.p, ns.a, "INSERT INTO team_channel_insights (organization_id, channel_id, "
                       "message_id, kind, label) SELECT organization_id, channel_id, id, "
                       "'problem', 'x' FROM team_channel_messages")
    assert _count(ns, "team_channel_insights") == 3
    assert [(await _http(ns, who, "GET", "/team-chats")).json()
            for who in ("asha", "admin")] == lists
    again = (await _later(ns, chat, _export(*_day(3)), tz="UTC")).json()
    assert set(again) == {"counts"} and set(again["counts"]) == {
        "read", "added", "skipped", "too_old", "first_at", "last_at", "pasted_lines",
        "dropped_lines"}
    assert "insight" not in json.dumps([*lists, first.json(), again])


@_DB_GATE
async def test_an_import_with_new_messages_queues_one_job(
        ns, console, monkeypatch) -> None:  # noqa: F811
    def jobs() -> list[Any]:
        return [r[0] for r in _rows(ns.p, ns.a, "SELECT payload FROM jobs WHERE kind = :k",
                                    k=job.KIND)]

    chat = (await _add(ns, _export(*_day(3)))).json()["chat"]["id"]
    assert jobs() == [{"channel_id": chat}]
    assert (await _later(ns, chat, _export(*_day(4)))).json()["counts"]["added"] == 1
    assert jobs() == [{"channel_id": chat}], "one live job for a group"
    assert await _tick(ns, seed=False) == {"done": 1} and len(console.calls) == 1
    assert (await _later(ns, chat, _export(*_day(4)))).json()["counts"]["added"] == 0
    assert len(jobs()) == 1, "nothing new, no job"
    monkeypatch.setattr(get_settings(), "job_queue", False, raising=False)
    assert (await _later(ns, chat, _export(*_day(5)))).json()["counts"]["added"] == 1
    assert len(jobs()) == 1, "the queue is off"

    async def _broken(*_a: Any, **_k: Any) -> None:
        raise RuntimeError(SECRET_TEXT)

    monkeypatch.setattr(get_settings(), "job_queue", True, raising=False)
    monkeypatch.setattr(queue, "enqueue", _broken)
    with structlog.testing.capture_logs() as events:
        monkeypatch.setattr(job, "_log", structlog.get_logger("tc5a"))
        r = await _later(ns, chat, _export(*_day(6)))
    assert (r.status_code, r.json()["counts"]["added"]) == (200, 1), "the import stays"
    assert [e for e in events if e["event"] == "team_chats.insights_not_queued"] == [
        {"event": "team_chats.insights_not_queued", "error": "RuntimeError",
         "log_level": "warning"}]
