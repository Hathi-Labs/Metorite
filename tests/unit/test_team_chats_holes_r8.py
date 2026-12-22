"""TC-8a: the page of a group says where messages may be missing (task 6167, R8).

Spec: ``project-docs/specs/team_chats.md`` §7.11 item 6. Code:
``chat_messages.read_holes`` and ``GET /team-chats/{id}/messages``. Each request goes
through the REAL gateway app, on the fixtures of ``test_team_chats_routes_r8.py``.

Mutation table (R7).

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the read drops ``closed_at IS NULL`` | ``test_a_closed_hole_shows_nothing`` |
| M2 | the read drops the channel | ``test_only_a_reader_of_the_group_sees_its_holes`` |
| M3 | a page has the edges of its messages only | ``test_a_hole_between_two_pages_is_on_one_of_them`` |
| M4 | the read ignores the period | ``test_a_hole_older_than_the_period_shows_nothing`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_holes_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is not a pass.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from gateway.team_channels import ingest

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 (fixtures)
    _as,
    _fill,
    _group,
    _http,
    _msg,
    _today,
    ns,
    world,
)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_holes_r8.py" in r8_lists.must_run()


def _at(minutes: float) -> datetime:
    """*minutes* after the base time, which is midnight UTC two days ago."""
    return _today() - timedelta(days=2) + timedelta(minutes=minutes)


async def _hole(w: Any, chat: str, start: float, end: float | None = None, *,
                key: str = "", org: str | None = None) -> None:
    async with _as(w, org) as db:
        n = await ingest.record_gaps(
            db, [chat], reason="undecryptable" if key else "offline", from_at=_at(start),
            to_at=_at(start if end is None else end), message_key=key)
        assert n == 1


async def _read(w: Any, who: str, chat: str, query: str = "") -> Any:
    return await _http(w, who, "GET", f"/team-chats/{chat}/messages{query}")


def _times(body: Any) -> list[tuple[float, float]]:
    """The holes of an answer, in minutes after the base time of :func:`_at`."""
    def minutes(raw: str) -> float:
        return (datetime.fromisoformat(raw) - _at(0)).total_seconds() / 60

    for hole in body["holes"]:
        assert set(hole) == {"from", "to"}, "a hole names no reason and no message"
    return [(minutes(h["from"]), minutes(h["to"])) for h in body["holes"]]


@_DB_GATE
async def test_the_page_holds_each_open_hole_oldest_first(ns) -> None:  # noqa: F811
    chat = await _group(ns, "asha")
    await _fill(ns, chat, [_msg("a", _at(0)), _msg("b", _at(60))])
    await _hole(ns, chat, 90, 100)
    await _hole(ns, chat, 10, 20)
    # Two messages of one minute that did not decrypt are one line.
    await _hole(ns, chat, 30, key="k1")
    await _hole(ns, chat, 30.5, key="k2")
    r = await _read(ns, "asha", chat)
    assert r.status_code == 200, r.text
    assert _times(r.json()) == [(10, 20), (30, 30.5), (90, 100)]
    empty = await _group(ns, "asha", title="Empty")
    await _hole(ns, empty, 5, 9)
    assert _times((await _read(ns, "asha", empty)).json()) == [(5, 9)]


@_DB_GATE
async def test_a_closed_hole_shows_nothing(ns) -> None:  # noqa: F811
    chat = await _group(ns, "asha")
    await _hole(ns, chat, 30, key="k1")
    assert _times((await _read(ns, "asha", chat)).json()) == [(30, 30)]
    async with _as(ns, None) as db:
        assert await ingest.close_gaps(db, chat, ["k1"]) == 1
    assert _times((await _read(ns, "asha", chat)).json()) == []


@_DB_GATE
async def test_only_a_reader_of_the_group_sees_its_holes(ns) -> None:  # noqa: F811
    mine = await _group(ns, "asha")
    other = await _group(ns, "ben", title="Other")
    theirs = await _group(ns, "bea", org=ns.b, title="Theirs")
    await _hole(ns, mine, 1, 2)
    await _hole(ns, other, 3, 4)
    await _hole(ns, theirs, 5, 6, org=ns.b)
    assert _times((await _read(ns, "asha", mine)).json()) == [(1, 2)]
    # An admin and the owner who are not named, a member, and another org.
    for who, chat in (("admin", mine), ("owner", mine), ("ben", mine), ("asha", other),
                      ("bea", mine), ("asha", theirs)):
        r = await _read(ns, who, chat)
        assert r.status_code == 404 and "holes" not in r.text, (who, r.text)


@_DB_GATE
async def test_a_hole_between_two_pages_is_on_one_of_them(ns) -> None:  # noqa: F811
    chat = await _group(ns, "asha")
    await _fill(ns, chat, [_msg(f"m{n}", _at(n * 10)) for n in range(6)])
    for start in (-5, 12, 25, 34, 55):
        await _hole(ns, chat, start, start + 1)
    newest = (await _read(ns, "asha", chat, "?limit=3")).json()  # 30, 40, 50
    assert _times(newest) == [(34, 35), (55, 56)]
    before = newest["messages"][0]["id"]
    older = (await _read(ns, "asha", chat, f"?limit=2&before={before}")).json()  # 10, 20
    assert _times(older) == [(12, 13), (25, 26)]
    oldest = (await _read(ns, "asha", chat, f"?limit=2&before={older['messages'][0]['id']}")).json()
    assert not oldest["has_older"] and _times(oldest) == [(-5, -4)]
    # And down again, from the first message.
    first = oldest["messages"][0]["id"]
    newer = (await _read(ns, "asha", chat, f"?limit=2&after={first}")).json()  # 10, 20
    assert _times(newer) == [(12, 13)]
    last = (await _read(ns, "asha", chat, f"?limit=9&after={newer['messages'][-1]['id']}")).json()
    assert not last["has_newer"] and _times(last) == [(25, 26), (34, 35), (55, 56)]


@_DB_GATE
async def test_a_hole_older_than_the_period_shows_nothing(ns) -> None:  # noqa: F811
    chat = await _group(ns, "asha", keep_days=30)
    await _hole(ns, chat, 0, 1)
    await _hole(ns, chat, -60 * 24 * 40, -60 * 24 * 39)
    assert _times((await _read(ns, "asha", chat)).json()) == [(0, 1)]
    ever = await _group(ns, "asha", title="Ever")
    await _hole(ns, ever, -60 * 24 * 40, -60 * 24 * 39)
    assert len(_times((await _read(ns, "asha", ever)).json())) == 1
