"""TC-6: the team chats in My Day, on a real database (task 6078, D271).

Spec: ``project-docs/specs/team_chats.md`` §6.3 and §7.8. Code:
``gateway/routes/team_chats/my_day.py`` and ``gateway/team_channels/my_day.py``.

The world is the one of ``test_team_chats_routes_r8.py``: two orgs, the real
gateway app, and the app role under FORCE RLS.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``read_my_day`` gives each group of the org | ``test_dw2_nobody_else_learns_that_an_item_exists`` |
| M2 | ``_MARK_SQL`` drops the channels | ``test_dw6_a_write_on_an_insight_that_i_do_not_read_is_an_unknown_id`` |
| M3 | ``_ITEMS_SQL`` drops ``i.sure`` or the state | ``test_dw1_what_counts_and_in_which_order`` |
| M4 | ``_ITEMS_SQL`` drops the 24 hours or the 7 days | ``test_dw1_what_counts_and_in_which_order`` |
| M5 | ``_ITEMS_SQL`` drops the rank | ``test_dw1_what_counts_and_in_which_order`` |
| M6 | a mark hides the item for each member | ``test_dw4_not_needed_hides_it_for_me_only`` |
| M7 | ``_task`` ignores the task of the mark | ``test_dw5_two_presses_at_once_make_one_task`` |
| M8 | the mark commits before the task | ``test_dw5_a_fault_leaves_no_mark_and_no_task`` |
| M9 | the description holds the label or the words | ``test_dw5_one_private_task_with_the_link_only`` |
| M10 | the answer has no ``no-store`` | ``test_dw3_no_copy_and_no_trace`` |
| M11 | "not needed" after "task" moves the mark | ``test_dw5_a_task_stays_the_answer`` |
| M12 | ``_task`` announces the task | ``test_dw5_no_event_carries_the_title`` |
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

import structlog
from acb_common import get_settings
from gateway.routes.team_chats import my_day as route
from gateway.team_channels import insights

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_insights_r8 import _insight
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 - the fixtures too
    DOMAIN,
    MISSING,
    SECRET_NAME,
    SECRET_TEXT,
    SECRET_TITLE,
    TAG,
    _admin,
    _answer,
    _as,
    _code,
    _email,
    _fill,
    _group,
    _http,
    _leaks,
    _msg,
    _rows,
    ns,
    world,
)

SECRET_LABEL = "Will send the paint bill to Vimal"
_OWNED = "SELECT id FROM pm_projects WHERE personal_owner LIKE :t"


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_my_day_r8.py" in r8_lists.must_run()


@pytest.fixture
def mine(ns):  # noqa: F811 - a fixture
    """The world, with no personal project before and after the test."""
    def clean() -> None:
        for org in (ns.a, ns.b):
            _admin(ns.p, org, f"DELETE FROM pm_tasks WHERE project_id IN ({_OWNED})",
                   t=f"%.{TAG}@{DOMAIN}")
            _admin(ns.p, org, "DELETE FROM pm_projects WHERE personal_owner LIKE :t",
                   t=f"%.{TAG}@{DOMAIN}")

    clean()
    yield ns
    clean()


async def _my_day(w: Any, who: str) -> list[dict[str, Any]]:
    r = await _http(w, who, "GET", "/team-chats/my-day")
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def _press(w: Any, who: str, iid: str, act: str = "not-needed", **body: Any) -> Any:
    kw = {"json": body or {"title": "Call the courier"}} if act == "task" else {}
    return await _http(w, who, "POST", f"/team-chats/insights/{iid}/{act}", **kw)


async def _seed(w: Any, *rows: tuple[str, str, float], readers: tuple[str, ...] = ("asha",),
                org: str | None = None, title: str = "Pune sales") -> tuple[str, dict[str, str]]:
    """A group, and one sure insight for each ``(key, kind, hours ago)``."""
    chat = await _group(w, *readers, title=title, org=org)
    now = datetime.now(UTC).replace(microsecond=0)
    await _fill(w, chat, [_msg(key, now - timedelta(hours=hours)) for key, _, hours in
                          sorted(rows, key=lambda r: -r[2])], org=org)
    ids = {key: _insight(w, chat, key, kind, org=org, label=f"L {key}") for key, kind, _ in rows}
    _admin(w.p, org or w.a, "UPDATE team_channel_insights SET sure = true "
                            "WHERE channel_id = CAST(:c AS uuid)", c=chat)
    return chat, ids


def _set(w: Any, iid: str, sql: str, **params: Any) -> None:
    _admin(w.p, w.a, f"UPDATE team_channel_insights SET {sql} WHERE id = CAST(:i AS uuid)",
           i=iid, **params)


def _marks(w: Any, org: str | None = None) -> list[tuple[Any, ...]]:
    return _rows(w.p, org or w.a, "SELECT insight_id::text, user_id::text, state, task_id::text "
                                  "FROM team_channel_insight_marks ORDER BY 1, 2")


def _tasks(w: Any) -> list[tuple[Any, ...]]:
    return _rows(w.p, w.a,
                 "SELECT t.id::text, t.title, t.description, t.origin, t.source, t.created_by, "
                 "p.personal_owner FROM pm_tasks t JOIN pm_projects p ON p.id = t.project_id "
                 "WHERE p.personal_owner LIKE :t", t=f"%.{TAG}@{DOMAIN}")


# ── Item 1, the items ───────────────────────────────────────────────────────

@_DB_GATE
async def test_dw1_an_item_holds_the_words_of_the_message(mine) -> None:
    chat, ids = await _seed(mine, ("k0", "promise", 1))
    _set(mine, ids["k0"], "due_on = :d", d=date(2026, 12, 12))
    (item,) = await _my_day(mine, "asha")
    sent = item.pop("sent_at")
    assert datetime.fromisoformat(sent).tzinfo is not None
    assert item.pop("message_id") == _rows(
        mine.p, mine.a, "SELECT id::text FROM team_channel_messages")[0][0]
    assert item == {"id": ids["k0"], "kind": "promise", "label": "L k0", "due_on": "2026-12-12",
                    "sender": "Arun", "body": "text k0", "chat_id": chat,
                    "chat_title": "Pune sales"}


@_DB_GATE
async def test_dw1_what_counts_and_in_which_order(mine) -> None:
    chat, ids = await _seed(
        mine, ("due", "promise", 100), ("bad", "problem", 60), ("ask", "question", 30),
        ("new_ask", "question", 23), ("later", "promise", 2), ("old", "problem", 24 * 7 + 1),
        ("clock", "problem", -30), ("settled", "decision", 1), ("unsure", "problem", 1),
        ("closed", "problem", 1))
    _set(mine, ids["due"], "due_on = current_date + 1")
    _set(mine, ids["later"], "due_on = current_date + 9")
    _set(mine, ids["unsure"], "sure = false")
    _set(mine, ids["closed"], "state = 'closed'")
    shown = [i["label"] for i in await _my_day(mine, "asha")]
    assert shown == ["L due", "L bad", "L ask"], "three, and the ones that need a person first"
    for key in ("due", "bad", "ask"):
        assert (await _press(mine, "asha", ids[key])).status_code == 200
    assert [i["label"] for i in await _my_day(mine, "asha")] == ["L later"]
    # A second group that the member reads is part of the same three.
    await _seed(mine, ("x", "problem", 3), title="Nashik")
    assert [i["chat_title"] for i in await _my_day(mine, "asha")] == ["Nashik", "Pune sales"]
    assert chat


# ── Items 2 and 3, who sees an item ─────────────────────────────────────────

@_DB_GATE
async def test_dw2_nobody_else_learns_that_an_item_exists(mine) -> None:
    await _seed(mine, ("k0", "problem", 1), readers=("asha", "ben"))
    # Nobody has an item: the group of org B is empty for a reader there.
    await _group(mine, "bob", org=mine.b)
    empty = _answer(await _http(mine, "bob", "GET", "/team-chats/my-day"))
    assert empty[:2] == (200, b'{"items":[]}')
    for who in ("owner", "admin", "nobody", "bea"):
        assert _answer(await _http(mine, who, "GET", "/team-chats/my-day")) == empty, who
    assert len(await _my_day(mine, "ben")) == 1
    _admin(mine.p, mine.a, "DELETE FROM team_channel_readers WHERE user_id = CAST(:u AS uuid)",
           u=mine.uid["ben"])
    assert _answer(await _http(mine, "ben", "GET", "/team-chats/my-day")) == empty
    assert len(await _my_day(mine, "asha")) == 1


@_DB_GATE
async def test_dw3_no_copy_and_no_trace(mine, monkeypatch, caplog) -> None:
    _, ids = await _seed(mine, ("k0", "problem", 1), title=SECRET_TITLE)
    _admin(mine.p, mine.a, "UPDATE team_channel_messages SET body = :b, sender_label = :s",
           b=SECRET_TEXT, s=SECRET_NAME)
    _set(mine, ids["k0"], "label = :l", l=SECRET_LABEL)
    caplog.set_level("DEBUG")
    with structlog.testing.capture_logs() as events:
        r = await _http(mine, "asha", "GET", "/team-chats/my-day")
        assert r.headers["cache-control"] == "no-store" and SECRET_LABEL in r.text
        made = await _press(mine, "asha", ids["k0"], "task", title=SECRET_LABEL)
        assert made.status_code == 200
        assert (await _press(mine, "asha", ids["k0"])).status_code == 200
    assert not mine.audit, "an audit row would tell an admin"
    shown = "\n".join([*(json.dumps(e, default=str) for e in events),
                       *(x.getMessage() for x in caplog.records
                         if not x.name.startswith("sqlalchemy"))])
    assert not _leaks(shown) and SECRET_LABEL not in shown and ids["k0"] not in json.dumps(
        [e for e in events if "team" in str(e)], default=str)
    for who in ("admin", "asha"):
        listed = (await _http(mine, who, "GET", "/team-chats")).text
        assert "insight" not in listed and "items" not in listed


# ── Item 4, not needed ──────────────────────────────────────────────────────

@_DB_GATE
async def test_dw4_not_needed_hides_it_for_me_only(mine) -> None:
    chat, ids = await _seed(mine, ("k0", "problem", 1), readers=("asha", "ben"))
    for _ in range(2):
        r = await _press(mine, "asha", ids["k0"])
        assert (r.status_code, r.json()) == (200, {"status": "not_needed"})
    assert await _my_day(mine, "asha") == [] and len(await _my_day(mine, "ben")) == 1
    # A second run of the job finds the same problem.
    mid = _rows(mine.p, mine.a, "SELECT id::text FROM team_channel_messages")[0][0]
    async with _as(mine) as db:
        assert await insights.add(db, chat, [insights.NewInsight(
            message_id=mid, kind="problem", label="Again", due_on=None, sure=True)]) == 0
    assert await _my_day(mine, "asha") == []
    assert _marks(mine) == [(ids["k0"], mine.uid["asha"], "not_needed", None)]


# ── Item 5, the task ────────────────────────────────────────────────────────

@_DB_GATE
async def test_dw5_one_private_task_with_the_link_only(mine) -> None:
    chat, ids = await _seed(mine, ("k0", "problem", 1), readers=("asha", "ben"))
    mid = _rows(mine.p, mine.a, "SELECT id::text FROM team_channel_messages")[0][0]
    r = await _press(mine, "asha", ids["k0"], "task", title="  Call\n the courier ")
    assert r.status_code == 200, r.text
    task_id = r.json()["task_id"]
    assert r.json() == {"task_id": task_id}
    assert _tasks(mine) == [(
        task_id, "Call the courier", f"[Open the message](/team-chats/{chat}?message={mid})",
        None, "manual", _email("asha"), _email("asha"))]
    assert _rows(mine.p, mine.a, "SELECT assignee FROM pm_task_assignees "
                                 "WHERE task_id = CAST(:t AS uuid)", t=task_id) == [
        (_email("asha"),)]
    again = await _press(mine, "asha", ids["k0"], "task", title="Another name")
    assert again.json() == {"task_id": task_id} and len(_tasks(mine)) == 1
    assert await _my_day(mine, "asha") == [] and len(await _my_day(mine, "ben")) == 1
    # Another reader makes a task of their own.
    assert (await _press(mine, "ben", ids["k0"], "task")).json()["task_id"] != task_id
    assert len(_tasks(mine)) == 2


@_DB_GATE
async def test_dw5_two_presses_at_once_make_one_task(mine) -> None:
    _, ids = await _seed(mine, ("k0", "problem", 1))
    got = await asyncio.gather(*(_press(mine, "asha", ids["k0"], "task") for _ in range(4)))
    assert [r.status_code for r in got] == [200] * 4
    assert len({r.json()["task_id"] for r in got}) == 1 and len(_tasks(mine)) == 1


@_DB_GATE
async def test_dw5_two_first_tasks_at_once_meet_at_the_personal_project(mine) -> None:
    """Two items, and a member with no personal project: the loser tries again."""
    _, ids = await _seed(mine, ("k0", "problem", 1), ("k1", "problem", 2))
    got = await asyncio.gather(*(_press(mine, "asha", ids[k], "task") for k in ("k0", "k1")))
    assert [r.status_code for r in got] == [200, 200], [r.text for r in got]
    assert len(_tasks(mine)) == 2


@_DB_GATE
async def test_dw5_no_event_carries_the_title(mine, monkeypatch) -> None:
    """Each member with Workflows reads the payload of a run
    (``GET /workflows/runs/{id}``), and an event of a task starts one."""
    from gateway.routes.projects import core as projects
    from ingestion import event_hooks

    seen: list[tuple[Any, ...]] = []
    bumped: list[tuple[str, str]] = []

    async def sink(*event: Any) -> None:
        seen.append(event)

    async def bump(org: Any, email: Any) -> None:
        bumped.append((str(org), email))

    monkeypatch.setattr(event_hooks, "_SINKS", [sink])
    monkeypatch.setattr(route, "bump_member_safe", bump)
    _, ids = await _seed(mine, ("k0", "problem", 1))
    r = await _press(mine, "asha", ids["k0"], "task", title=SECRET_LABEL)
    assert r.status_code == 200 and _tasks(mine)[0][1] == SECRET_LABEL
    assert seen == [], "no event, so no payload of a run"
    assert bumped == [(mine.a, _email("asha"))], "My Day still shows the task"
    # The positive control: the sink hears an event of a task.
    await projects.emit("pm.task.created", {"title": "x"})
    assert [e[1] for e in seen] == ["pm.task.created"]


@_DB_GATE
async def test_dw4_a_reader_who_comes_back_keeps_the_marks(mine) -> None:
    _, ids = await _seed(mine, ("k0", "problem", 1), ("k1", "problem", 2))
    assert (await _press(mine, "asha", ids["k0"])).status_code == 200
    _admin(mine.p, mine.a, "DELETE FROM team_channel_readers")
    assert await _my_day(mine, "asha") == []
    _admin(mine.p, mine.a, "INSERT INTO team_channel_readers (organization_id, channel_id, "
                           "user_id, added_by) SELECT organization_id, id, CAST(:u AS uuid), "
                           "'a@x.test' FROM team_channels", u=mine.uid["asha"])
    assert [i["id"] for i in await _my_day(mine, "asha")] == [ids["k1"]]


@_DB_GATE
async def test_dw5_a_fault_leaves_no_mark_and_no_task(mine, monkeypatch) -> None:
    _, ids = await _seed(mine, ("k0", "problem", 1))
    real = route.create_personal_task

    async def broken(*args: Any, **kw: Any) -> Any:
        await real(*args, **kw)
        raise RuntimeError("the task did not come")

    with monkeypatch.context() as m:
        m.setattr(route, "create_personal_task", broken)
        assert (await _press(mine, "asha", ids["k0"], "task")).status_code == 500
    assert _marks(mine) == [] and _tasks(mine) == []
    assert len(await _my_day(mine, "asha")) == 1
    assert (await _press(mine, "asha", ids["k0"], "task")).status_code == 200


@_DB_GATE
async def test_dw5_a_task_stays_the_answer(mine) -> None:
    """Also after "not needed" from an old page, and after a delete of the task."""
    _, ids = await _seed(mine, ("k0", "problem", 1))
    assert (await _press(mine, "asha", ids["k0"])).status_code == 200
    task_id = (await _press(mine, "asha", ids["k0"], "task")).json()["task_id"]
    assert (await _press(mine, "asha", ids["k0"])).status_code == 200
    assert _marks(mine) == [(ids["k0"], mine.uid["asha"], "task", task_id)]
    _admin(mine.p, mine.a, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=task_id)
    assert (await _press(mine, "asha", ids["k0"], "task")).json() == {"task_id": task_id}
    assert _tasks(mine) == [] and await _my_day(mine, "asha") == []


@_DB_GATE
async def test_dw5_a_bad_title_is_a_typed_error(mine) -> None:
    _, ids = await _seed(mine, ("k0", "problem", 1))
    url = f"/team-chats/insights/{ids['k0']}/task"
    for body in ({}, {"title": ""}, {"title": " \n\x00"}, {"title": "x" * 201}, {"title": 7},
                 {"title": "x", "organization_id": mine.b}, [], "x"):
        r = await _http(mine, "asha", "POST", url, json=body)
        assert (r.status_code, _code(r)) == (422, "bad_title"), body
    r = await _http(mine, "asha", "POST", url, content=b"\x00", headers={"content-type": "x/y"})
    assert (r.status_code, _code(r)) == (422, "bad_title")
    assert _marks(mine) == [] and _tasks(mine) == []
    assert (await _press(mine, "asha", ids["k0"], "task", title="x" * 200)).status_code == 200


# ── Item 6, the read again ──────────────────────────────────────────────────

@_DB_GATE
async def test_dw6_a_write_on_an_insight_that_i_do_not_read_is_an_unknown_id(mine) -> None:
    _, ids = await _seed(mine, ("k0", "problem", 1), readers=("asha", "ben"))
    _, theirs = await _seed(mine, ("k0", "problem", 1), readers=("bob",), org=mine.b)
    _admin(mine.p, mine.a, "DELETE FROM team_channel_readers WHERE user_id = CAST(:u AS uuid)",
           u=mine.uid["ben"])
    for act in ("not-needed", "task"):
        unknown = _answer(await _press(mine, "asha", MISSING, act))
        assert unknown[0] == 404 and b"no_item" in unknown[1]
        for who in ("owner", "admin", "nobody", "ben", "bea", "bob"):
            for iid in (ids["k0"], MISSING, "not-an-id", "%00", "%F0%9F%99%82"):
                assert _answer(await _press(mine, who, iid, act)) == unknown, (act, who, iid)
        assert _answer(await _press(mine, "asha", theirs["k0"], act)) == unknown
    assert _marks(mine) == [] and _marks(mine, mine.b) == [] and _tasks(mine) == []
    # The positive control.
    assert (await _press(mine, "asha", ids["k0"])).status_code == 200


@_DB_GATE
async def test_dw6_an_archived_group_gives_no_item_and_takes_no_act(mine) -> None:
    chat, ids = await _seed(mine, ("k0", "problem", 1))
    _admin(mine.p, mine.a, "UPDATE team_channels SET state = 'archived', archived_at = now() "
                           "WHERE id = CAST(:c AS uuid)", c=chat)
    assert await _my_day(mine, "asha") == []
    assert (await _press(mine, "asha", ids["k0"], "task")).status_code == 404
    assert _tasks(mine) == []


@_DB_GATE
async def test_the_flag_hides_the_three_routes(mine, monkeypatch) -> None:
    _, ids = await _seed(mine, ("k0", "problem", 1))
    monkeypatch.setattr(get_settings(), "team_chats_orgs", mine.b, raising=False)
    got = [await _http(mine, "asha", "GET", "/team-chats/my-day"),
           await _press(mine, "asha", ids["k0"]), await _press(mine, "asha", ids["k0"], "task")]
    assert {(r.status_code, _code(r)) for r in got} == {(404, "not_found")}
    assert _marks(mine) == []
