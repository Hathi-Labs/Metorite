"""TC-L3: an admin who reads a group removes the messages of one person (task
6163).

Spec: ``project-docs/specs/team_chats.md`` §5.1 and §7.2. Code:
``gateway/routes/team_chats/forget.py``, ``chat_admin.forget_sender``,
``chat_messages.senders`` and the skip in ``ingest.ingest_messages``.
Migration 732 (``team_channel_forgotten_senders``).

The world is the one of ``test_team_chats_routes_r8.py``: two orgs, the real
gateway app, and a NOSUPERUSER NOBYPASSRLS role on the phase-4 catalog.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``forget`` skips ``readable`` | ``test_an_admin_who_does_not_read_the_group_gets_the_bytes_of_an_unknown_id`` |
| M2 | the routes lose ``MANAGE`` | ``test_a_reader_who_is_not_an_admin_is_refused`` |
| M3 | the delete matches the label only | ``test_a_sender_found_by_the_phone_only`` |
| M4 | no insight goes by its label | ``test_the_insights_of_the_person_go_and_the_others_stay`` |
| M5 | ``ingest`` reads no forgotten hash | ``test_a_later_import_brings_none_of_the_messages_back`` |
| M6 | the hash keeps the case | ``test_a_later_import_brings_none_of_the_messages_back`` |
| M7 | the audit row holds the name | ``test_the_audit_row_and_the_logs_hold_no_name`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_forget_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_auth import console_resolve
from acb_common.db import tenant_session

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from gateway.team_channels import chat_admin, ingest, insight_batch, insights, store
from gateway.team_channels.chat_read import readable_channels
from gateway.team_channels.ingest import sender_hashes
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_insights_r8 import (  # noqa: F401 - the fixture too
    _imported,
    _item,
    _items,
    _tick,
    console,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    MISSING,
    SECRET_NAME,
    SECRET_PHONE,
    SECRET_TEXT,
    _add,
    _admin,
    _answer,
    _as,
    _code,
    _count,
    _email,
    _export,
    _fill,
    _group,
    _http,
    _later,
    _leaks,
    _msg,
    _noon,
    _rows,
    logs,
    ns,
    world,
)

_FORGOTTEN = "team_channel_forgotten_senders"
_MESSAGES = "team_channel_messages"
_INSIGHTS = "team_channel_insights"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_forget_r8.py" in r8_lists.must_run()


# ── Hermetic: the hash ──────────────────────────────────────────────────────

def test_the_hash_of_a_sender() -> None:
    """The case and the outer spaces of a label do not count. A phone counts
    by its digits. A label and a phone with the same digits are two hashes."""
    (one,) = sender_hashes("Arun Example", None)
    assert sender_hashes("  arun EXAMPLE ", None) == (one,)
    assert re.fullmatch(r"[0-9a-f]{64}", one)
    (phone,) = sender_hashes(None, "+91 98123-45678")
    assert sender_hashes(None, "919812345678") == (phone,)
    assert sender_hashes("919812345678", None) != (phone,)
    assert sender_hashes("Arun Example", "+919812345678") == (one, phone)
    assert sender_hashes("", "") == () and sender_hashes("   ", None) == ()
    # A LID is no phone, so it names nobody.
    assert sender_hashes(None, "12345@lid") == ()


def test_the_package_writes_the_table_in_one_place() -> None:
    src = Path(chat_admin.__file__).read_text(encoding="utf-8")
    assert f"INSERT INTO {_FORGOTTEN}" in src
    assert f"FROM {_FORGOTTEN}" in Path(ingest.__file__).read_text(encoding="utf-8")


# ── R8: the world of one group ──────────────────────────────────────────────

OTHER = "Ben Other"


def _file(*extra: tuple[Any, str, str]) -> bytes:
    """Three messages of the secret name, two of Ben, one of a phone."""
    t = _noon(2)
    m = [(t + timedelta(minutes=i), SECRET_NAME, f"{SECRET_TEXT} {i}") for i in range(3)]
    m += [(t + timedelta(minutes=10 + i), OTHER, f"ben text {i}") for i in range(2)]
    m += [(t + timedelta(minutes=20), f"+{SECRET_PHONE}", "phone text")]
    return _export(*m, *extra)


async def _chat(w: Any, readers: tuple[str, ...] = ("admin", "asha"),
                file: bytes | None = None) -> str:
    r = await _add(w, file or _file(), readers=[_email(x) for x in readers])
    assert r.status_code == 201, r.text
    return r.json()["chat"]["id"]


async def _senders(w: Any, who: str | None, chat: str, **kw: Any) -> httpx.Response:
    return await _http(w, who, "POST", f"/team-chats/{chat}/senders", **kw)


async def _forget(w: Any, who: str | None, chat: str, body: Any = None,
                  **kw: Any) -> httpx.Response:
    if body is not None:
        kw["json"] = body
    return await _http(w, who, "POST", f"/team-chats/{chat}/forget-sender", **kw)


def _of(w: Any, label: str, org: str | None = None) -> int:
    return _count(w, _MESSAGES, org, where="sender_label = :l", l=label)


# ── R8: the remove ──────────────────────────────────────────────────────────

@_DB_GATE
async def test_an_admin_reader_removes_one_sender_and_the_others_stay(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    r = await _senders(ns, "admin", chat)
    assert r.status_code == 200, r.text
    assert r.json()["senders"] == [
        {"sender": SECRET_NAME, "address": None, "count": 3},
        {"sender": OTHER, "address": None, "count": 2},
        {"sender": f"+{SECRET_PHONE}", "address": f"+{SECRET_PHONE}", "count": 1},
    ]
    r = await _forget(ns, "admin", chat, {"sender": SECRET_NAME, "address": None})
    assert (r.status_code, r.json()) == (200, {"removed": 3})
    assert _of(ns, SECRET_NAME) == 0 and _of(ns, OTHER) == 2
    assert _count(ns, _MESSAGES) == 3
    page = await _http(ns, "asha", "GET", f"/team-chats/{chat}/messages")
    assert SECRET_NAME not in page.text and SECRET_TEXT not in page.text
    # A second remove finds nothing, and it is no fault.
    r = await _forget(ns, "admin", chat, {"sender": SECRET_NAME})
    assert (r.status_code, r.json()) == (200, {"removed": 0})
    # The list holds the hash and no name.
    hashes = [h for (h,) in _rows(ns.p, ns.a, f"SELECT sender_hash FROM {_FORGOTTEN}")]
    assert hashes == list(sender_hashes(SECRET_NAME, None))


@_DB_GATE
async def test_a_sender_found_by_the_phone_only(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    r = await _forget(ns, "admin", chat, {"sender": "Nobody Here", "address": f"+{SECRET_PHONE}"})
    assert (r.status_code, r.json()) == (200, {"removed": 1})
    assert _count(ns, _MESSAGES, where="sender_address IS NOT NULL") == 0
    assert _count(ns, _MESSAGES) == 5
    want = set(sender_hashes("Nobody Here", SECRET_PHONE))
    assert {h for (h,) in _rows(ns.p, ns.a, f"SELECT sender_hash FROM {_FORGOTTEN}")} == want


def _insight(w: Any, sender: str, label: str, n: int = 0) -> None:
    """One insight on the *n*-th message of *sender*."""
    _admin(w.p, w.a,
           f"INSERT INTO {_INSIGHTS} (organization_id, channel_id, message_id, kind, label) "
           "SELECT organization_id, channel_id, id, 'promise', :lab FROM team_channel_messages "
           "WHERE organization_id = CAST(:o AS uuid) AND sender_label = :s "
           "ORDER BY seq OFFSET :n LIMIT 1", lab=label, s=sender, n=n)


@_DB_GATE
async def test_the_insights_of_the_person_go_and_the_others_stay(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    _insight(ns, SECRET_NAME, "Will send the bill")
    _insight(ns, OTHER, f"Ben will call {SECRET_NAME.lower()} tomorrow", 0)
    _insight(ns, OTHER, "Ben will send the paint", 1)
    assert _count(ns, _INSIGHTS) == 3
    r = await _forget(ns, "admin", chat, {"sender": SECRET_NAME})
    assert r.status_code == 200, r.text
    assert [lab for (lab,) in _rows(ns.p, ns.a, f"SELECT label FROM {_INSIGHTS}")] == [
        "Ben will send the paint"]
    # The answer and the audit row say nothing of an insight.
    assert r.json() == {"removed": 3}
    assert ns.audit[-1].payload == {"messages": 3}


@_DB_GATE
async def test_a_short_label_removes_no_insight_by_its_words(ns) -> None:  # noqa: F811
    t = _noon(2)
    chat = await _chat(ns, file=_export((t, "Al", "hi"), (t, OTHER, "x")))
    _insight(ns, OTHER, "Will call Alan")
    assert (await _forget(ns, "admin", chat, {"sender": "Al"})).json() == {"removed": 1}
    assert _count(ns, _INSIGHTS) == 1


@_DB_GATE
async def test_a_later_import_brings_none_of_the_messages_back(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    await _forget(ns, "admin", chat, {"sender": SECRET_NAME, "address": f"+{SECRET_PHONE}"})
    assert _count(ns, _MESSAGES) == 2
    r = await _later(ns, chat, _file())
    assert r.status_code == 200, r.text
    counts = r.json()["counts"]
    assert (counts["read"], counts["added"], counts["skipped"], counts["too_old"]) == (6, 0, 6, 0)
    # A newer file: one new message of the person under another case, one
    # from the phone, and one of Ben. Only Ben's message comes in.
    t = _noon(1)
    newer = _file((t, SECRET_NAME.upper(), "new words"), (t, f"+{SECRET_PHONE}", "new phone"),
                  (t + timedelta(minutes=1), OTHER, "ben new"))
    counts = (await _later(ns, chat, newer)).json()["counts"]
    assert (counts["read"], counts["added"], counts["skipped"]) == (9, 1, 8)
    assert _count(ns, _MESSAGES) == 3
    assert _count(ns, _MESSAGES, where="lower(sender_label) = lower(:l)", l=SECRET_NAME) == 0
    assert _count(ns, _MESSAGES, where="sender_address IS NOT NULL") == 0
    # The first and the last time of the import name the messages it holds.
    assert counts["last_at"] is not None


@_DB_GATE
async def test_the_remove_of_the_group_takes_the_list(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    await _forget(ns, "admin", chat, {"sender": SECRET_NAME})
    assert _count(ns, _FORGOTTEN) == 1
    assert (await _http(ns, "admin", "DELETE", f"/team-chats/{chat}")).status_code == 200
    assert _count(ns, _FORGOTTEN) == 0


# ── R8: who may ─────────────────────────────────────────────────────────────

@_DB_GATE
async def test_an_admin_who_does_not_read_the_group_gets_the_bytes_of_an_unknown_id(ns) -> None:  # noqa: F811
    chat = await _chat(ns, readers=("asha",))
    before = _count(ns, _MESSAGES)
    for body in ({"sender": SECRET_NAME}, {"sender": ""}, None):
        kw = {"json": body} if body is not None else {"content": b"\x00 no json"}
        got = await _forget(ns, "admin", chat, **kw)
        missing = await _forget(ns, "admin", MISSING, **kw)
        assert (got.status_code, _code(got)) == (404, "no_chat")
        assert _answer(got) == _answer(missing)
    got, missing = await _senders(ns, "admin", chat), await _senders(ns, "admin", MISSING)
    assert (got.status_code, _code(got)) == (404, "no_chat")
    assert _answer(got) == _answer(missing)
    assert SECRET_NAME not in got.text
    assert _count(ns, _MESSAGES) == before and _count(ns, _FORGOTTEN) == 0
    assert not [e for e in ns.audit if e.action == "org.team_chat_sender_removed"]
    # The admin names themselves, and then the remove works.
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{chat}",
                    json={"add_readers": [_email("admin")]})
    assert r.status_code == 200
    assert (await _forget(ns, "admin", chat, {"sender": SECRET_NAME})).json() == {"removed": 3}


@_DB_GATE
async def test_a_reader_who_is_not_an_admin_is_refused(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    for r in (await _forget(ns, "asha", chat, {"sender": SECRET_NAME}),
              await _senders(ns, "asha", chat)):
        assert (r.status_code, _code(r)) == (403, "not_allowed")
    # The flag first, then the right, then the read: an unknown id is 403 too.
    assert _answer(await _forget(ns, "asha", MISSING, {"sender": SECRET_NAME})) == _answer(
        await _forget(ns, "asha", chat, {"sender": SECRET_NAME}))
    assert _count(ns, _MESSAGES) == 6 and _count(ns, _FORGOTTEN) == 0


@_DB_GATE
async def test_a_bad_sender_is_a_typed_error_and_changes_nothing(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    for body in ({"sender": ""}, {"sender": "   "}, {"sender": "x" * 201},
                 {"sender": SECRET_NAME, "address": "not a phone"},
                 {"sender": SECRET_NAME, "org": ns.b}, {"sender": 5}, {}, ["x"]):
        r = await _forget(ns, "admin", chat, body)
        assert (r.status_code, _code(r)) == (422, "bad_sender"), body
        assert SECRET_NAME not in r.text
    r = await _forget(ns, "admin", chat, content=b"{" + b"x" * 5000)
    assert (r.status_code, _code(r)) == (413, "too_large")
    assert _count(ns, _MESSAGES) == 6 and _count(ns, _FORGOTTEN) == 0
    # 200 characters is the longest label, and it is good.
    assert (await _forget(ns, "admin", chat, {"sender": "x" * 200})).json() == {"removed": 0}


@_DB_GATE
async def test_a_second_org_sees_and_changes_no_row(ns) -> None:  # noqa: F811
    chat = await _chat(ns)
    # Org B holds a group with the same person, and its own admin.
    r = await _http(ns, "bea", "POST", "/team-chats",
                    data={"title": "B group", "readers": [_email("bea")], "tz": "UTC",
                          "date_order": "dmy"},
                    files={"file": ("chat.txt", _file(), "text/plain")})
    assert r.status_code == 201, r.text
    b_chat = r.json()["chat"]["id"]
    # Bea is an admin of org B. Org A's group is an unknown id to her.
    for r in (await _forget(ns, "bea", chat, {"sender": SECRET_NAME}),
              await _senders(ns, "bea", chat)):
        assert (r.status_code, _code(r)) == (404, "no_chat")
    assert _of(ns, SECRET_NAME) == 3
    # Org A removes the person. Org B keeps each row, and a later import of
    # org B still brings the person in.
    assert (await _forget(ns, "admin", chat, {"sender": SECRET_NAME})).json() == {"removed": 3}
    assert _of(ns, SECRET_NAME, ns.b) == 3
    assert _count(ns, _FORGOTTEN, ns.b) == 0
    async with _as(ns, ns.b) as db:
        seen = (await db.execute(text(f"SELECT count(*) FROM {_FORGOTTEN}"))).scalar_one()
    assert seen == 0, "RLS hides the rows of org A"
    _admin(ns.p, ns.b, f"DELETE FROM {_MESSAGES} WHERE organization_id = CAST(:o AS uuid)")
    counts = (await _http(ns, "bea", "POST", f"/team-chats/{b_chat}/import",
                          data={"date_order": "dmy"},
                          files={"file": ("chat.txt", _file(), "text/plain")})).json()["counts"]
    assert counts["added"] == 6
    # And org A's admin cannot touch org B's group.
    assert (await _forget(ns, "admin", b_chat, {"sender": SECRET_NAME})).status_code == 404
    assert _of(ns, SECRET_NAME, ns.b) == 3


# ── R8: no name in a log ────────────────────────────────────────────────────

@_DB_GATE
async def test_the_audit_row_and_the_logs_hold_no_name(ns, logs) -> None:  # noqa: F811
    chat = await _chat(ns)
    assert (await _senders(ns, "admin", chat)).status_code == 200
    r = await _forget(ns, "admin", chat, {"sender": SECRET_NAME, "address": f"+{SECRET_PHONE}"})
    assert r.json() == {"removed": 4}
    assert (await _later(ns, chat, _file())).status_code == 200
    rows = [e for e in ns.audit if e.action == "org.team_chat_sender_removed"]
    assert [(e.actor, e.target, e.payload) for e in rows] == [
        (f"user:{_email('admin')}", f"team_chat:{chat}", {"messages": 4})]
    for e in ns.audit:
        assert not _leaks(repr(e)), e
    shown = logs()
    assert "team_chats.ingested" in shown and '"forgotten": 4' in shown
    assert not _leaks(shown), shown
    assert not _leaks(json.dumps([repr(e) for e in ns.audit]))


# ── R8: one label rule on each side ─────────────────────────────────────────

@_DB_GATE
async def test_one_label_rule_for_the_delete_and_the_hash(ns) -> None:  # noqa: F811
    """``ß`` casefolds to ``ss``, and a no-break space or a tab is outer space.
    Postgres ``lower`` and ``btrim`` agree with neither, so only Python decides."""
    chat = await _group(ns, "admin")
    t = _noon(2)
    await _fill(ns, chat, [_msg("s1", t, sender_label="Strauß"),
                           _msg("d1", t, sender_label="Dana\u00a0"),
                           _msg("e1", t, sender_label="Eve\t"),
                           _msg("o1", t, sender_label=OTHER)])
    for asked, gone in (("STRAUSS", 1), (" dana ", 1), ("eve", 1)):
        r = await _forget(ns, "admin", chat, {"sender": asked})
        assert (r.status_code, r.json()) == (200, {"removed": gone}), asked
    assert [lab for (lab,) in _rows(ns.p, ns.a, f"SELECT sender_label FROM {_MESSAGES}")] == [
        OTHER]
    # The same people under another form stay out of a later import.
    t2 = _noon(1)
    await _fill(ns, chat, [_msg("s2", t2, sender_label="strauss"),
                           _msg("d2", t2, sender_label="DANA"),
                           _msg("e2", t2, sender_label="Eve"),
                           _msg("o2", t2, sender_label=OTHER)])
    assert _count(ns, _MESSAGES) == 2 and _of(ns, OTHER) == 2


# ── R8: a remove during a call of the insight job ───────────────────────────


@_DB_GATE
async def test_a_remove_during_the_model_call_makes_the_batch_stale(
        ns, console, monkeypatch) -> None:  # noqa: F811
    """The job reads a batch, and calls the model with no session open. An
    admin removes Arun in that time. The answer names Arun on Ben's message.
    The batch writes nothing, the cursor stays, and the next run reads the
    group again with no message of Arun."""
    chat = await _group(ns, "asha", "admin")
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=5)
    await _fill(ns, chat, [_msg("a0", at, "I will call the buyer", sender_label=SECRET_NAME),
                           _msg("b0", at + timedelta(seconds=1), "I will send the bill",
                                sender_label=OTHER)])
    _imported(ns, chat, "admin")
    removed: list[int] = []

    async def forget_first(payload: dict[str, Any], **attribution: Any) -> Any:
        if not removed:
            async with tenant_session(ns.a) as db:
                (channel,) = await readable_channels(db, _email("admin"))
                removed.append(await chat_admin.forget_sender(db, channel, SECRET_NAME, None))
        return await console(payload, **attribution)

    monkeypatch.setattr(console_resolve, "chat_completion_on_console", forget_first)
    console.reply = lambda: _items(_item(2, label=f"Ben will call {SECRET_NAME}"),
                                   _item(1, label="Will call the buyer"))
    assert await _tick(ns) == {"done": 1}
    assert removed == [1] and len(console.calls) == 1
    assert _count(ns, _INSIGHTS) == 0
    assert _rows(ns.p, ns.a, "SELECT insight_seq FROM team_channels "
                             "WHERE id = CAST(:c AS uuid)", c=chat) == [(None,)]
    # The next run reads the group again. Arun's message is gone from it.
    console.reply = lambda: _items(_item(1, label="Ben will send the bill"))
    assert await _tick(ns) == {"done": 1}
    assert len(console.calls) == 2
    second = console.prompts()[1]
    assert "I will call the buyer" not in second and SECRET_NAME not in second
    assert [lab for (lab,) in _rows(ns.p, ns.a, f"SELECT label FROM {_INSIGHTS}")] == [
        "Ben will send the bill"]


@_DB_GATE
async def test_a_second_remove_of_one_person_makes_a_batch_stale_too(ns) -> None:  # noqa: F811
    """The second remove moves ``forgotten_at``, so a batch read between the
    two removes is stale. A batch read after the last remove is good."""
    chat = await _chat(ns)
    assert (await _forget(ns, "admin", chat, {"sender": SECRET_NAME})).status_code == 200
    async with _as(ns) as db:
        between = (await db.execute(text("SELECT clock_timestamp()"))).scalar_one()
    async with _as(ns) as db:
        assert await chat_admin.batch_still_good(db, chat, between) is True
    assert (await _forget(ns, "admin", chat, {"sender": SECRET_NAME})).json() == {"removed": 0}
    async with _as(ns) as db:
        assert await chat_admin.batch_still_good(db, chat, between) is False
        after = (await db.execute(text("SELECT clock_timestamp()"))).scalar_one()
    async with _as(ns) as db:
        assert await chat_admin.batch_still_good(db, chat, after) is True
    assert _count(ns, _FORGOTTEN) == 1


@_DB_GATE
async def test_a_batch_write_that_waits_for_a_remove_sees_it(ns) -> None:  # noqa: F811
    """Two real connections. A holds a remove of Arun, not yet committed. B
    starts the write of a batch that it read before, and waits for the row
    lock. A commits. B must then see the remove, write no insight, and leave
    the cursor. One statement for the lock and the check would keep the
    snapshot from before the wait, and B would write."""
    chat = await _group(ns, "asha", "admin")
    at = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=5)
    await _fill(ns, chat, [_msg("a0", at, "I will call the buyer", sender_label=SECRET_NAME),
                           _msg("b0", at + timedelta(seconds=1), "I will send the bill",
                                sender_label=OTHER)])
    _imported(ns, chat, "admin")
    (ben,) = _rows(ns.p, ns.a, f"SELECT id::text FROM {_MESSAGES} WHERE source_key = 'b0'")
    pid: list[int] = []
    wrote: list[bool] = []

    async with tenant_engine_scope(ns.dsn):
        async with tenant_session(ns.a) as db:
            batch = await insight_batch.read_batch(db, chat)
        assert batch is not None and len(batch.messages) == 2

        async def write() -> None:
            # The write path of the job's `_store`, in its order.
            async with tenant_session(ns.a) as db:
                pid.append((await db.execute(text("SELECT pg_backend_pid()"))).scalar_one())
                if not await chat_admin.batch_still_good(db, chat, batch.read_at):
                    wrote.append(False)
                    return
                assert await store.move_insight_cursor(db, chat, was=batch.was, to=batch.to)
                await insights.add(db, chat, [insights.NewInsight(
                    ben[0], "promise", f"Ben will call {SECRET_NAME}", None, True)])
                wrote.append(True)

        async with tenant_session(ns.a) as dba:
            (channel,) = await readable_channels(dba, _email("admin"))
            assert await chat_admin.forget_sender(dba, channel, SECRET_NAME, None) == 1
            task = asyncio.create_task(write())
            waiting = False
            for _ in range(100):
                await asyncio.sleep(0.05)
                if pid and _rows(ns.p, ns.a, "SELECT count(*) FROM pg_locks "
                                             "WHERE pid = :pid AND NOT granted",
                                 pid=pid[0])[0][0]:
                    waiting = True
                    break
            assert waiting, "B waits for the row lock that the remove holds"
            assert not task.done()
        # A committed when its block ended.
        await asyncio.wait_for(task, timeout=10)
    assert wrote == [False]
    assert _count(ns, _INSIGHTS) == 0
    assert _rows(ns.p, ns.a, "SELECT insight_seq FROM team_channels "
                             "WHERE id = CAST(:c AS uuid)", c=chat) == [(None,)]
