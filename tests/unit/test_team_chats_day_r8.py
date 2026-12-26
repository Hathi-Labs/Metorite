"""TC-9b: the day of the groups, on a real database (task 6321, D271).

Spec: ``project-docs/specs/team_chats.md`` §7.13.2. Code: the route
``GET /team-chats/day`` (``gateway/routes/team_chats/reads.py``), the reads
``chat_messages.read_day`` and ``insights.read_day``, and the chat tool
``team_chat_tools.team_chats_day``. The hermetic half is
``test_team_chats_pack.py``.

The world is the one of ``test_team_chats_routes_r8.py``: two orgs, the real
gateway app, and the app role under FORCE RLS. In org A: an owner, an admin,
the readers Asha and Ben, and Nobody, who reads no group. In org B: Bea and
Bob. The chat tool runs as in ``test_team_chats_pack_r8.py``, with the real
mark of the chat.

Mutation table (R7). Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the route reads each group of the org, not ``readable_channels`` | ``test_only_a_named_reader_gets_a_group`` |
| M2 | ``read_day`` drops the end of the window | ``test_the_day_holds_the_window_and_nothing_else`` |
| M3 | ``_DAY_KINDS`` counts the notices and the deleted messages | ``test_the_day_holds_the_window_and_nothing_else`` |
| M4 | the rows keep the oldest 100, not the newest | ``test_a_long_day_gives_the_newest_100_and_the_rest_as_a_count`` |
| M5 | an item of a message outside the window shows | ``test_an_item_belongs_to_the_day_of_its_message`` |
| M6 | the page gets the sender and the text of an item | ``test_the_day_holds_the_window_and_nothing_else`` |
| M7 | the window has no cap | ``test_a_window_needs_both_ends_their_zones_and_48_hours_at_most`` |
| M8 | the tool skips the mark | ``test_the_tool_marks_the_chat_and_gives_the_day`` |
| M9 | the tool runs in a room or a delegated run | ``test_the_tool_reads_nothing_outside_the_members_own_chat`` |
| M10 | ``_day_sql`` drops the dedupe of two sources | ``test_a_message_of_two_sources_counts_once`` |
| M11 | ``people`` drops the phone of a person with no name | ``test_a_message_of_two_sources_counts_once`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_day_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_skills import team_chat_tools as tc

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_pack_r8 import (  # noqa: F401 (fixtures)
    _ask,
    _chat,
    _run,
    _used,
    gateway,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 (fixtures)
    _admin,
    _email,
    _fill,
    _group,
    _http,
    _msg,
    _rows,
    ns,
    world,
)

pytestmark = _DB_GATE

def _start() -> datetime:
    """The window of the tests: the UTC day before today. It reads the clock
    when a test runs, not at import, because the tool reads "yesterday" and
    the SQL reads ``now()`` at run time too (test_no_new_clock_flakes)."""
    return (datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            - timedelta(days=1))


def _end() -> datetime:
    return _start() + timedelta(days=1)


def _at(hour: int, minute: int = 0) -> datetime:
    return _start() + timedelta(hours=hour, minutes=minute)


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_team_chats_day_r8.py" in r8_lists.must_run()


async def _day(w: Any, who: str, *, start: datetime | None = None,
               end: datetime | None = None, messages: bool = False,
               raw: dict[str, str] | None = None) -> Any:
    start, end = start or _start(), end or _end()
    query = raw if raw is not None else {"start": start.isoformat(), "end": end.isoformat()}
    if messages:
        query = {**query, "messages": "true"}
    return await _http(w, who, "GET", f"/team-chats/day?{urlencode(query)}")


async def _chats(w: Any, who: str, **kw: Any) -> list[dict[str, Any]]:
    r = await _day(w, who, **kw)
    assert r.status_code == 200, r.text
    return r.json()["chats"]


def _mid(w: Any, key: str, org: str | None = None) -> str:
    return _rows(w.p, org or w.a, "SELECT id::text FROM team_channel_messages "
                                  "WHERE source_key = :k", k=key)[0][0]


def _insight(w: Any, key: str, kind: str = "promise", label: str = "Will send the bill",
             sure: bool = True) -> str:
    return _admin(w.p, w.a,
                  "INSERT INTO team_channel_insights (organization_id, channel_id, message_id, "
                  "kind, label, sure) SELECT organization_id, channel_id, id, :k, :l, :s "
                  "FROM team_channel_messages WHERE source_key = :key RETURNING id::text",
                  key=key, k=kind, l=label, s=sure)[0]


async def _dispatch(w: Any, *readers: str, title: str = "Dispatch",
                    org: str | None = None) -> str:
    """A group with four messages of the day, a notice, and one message on
    each side of the window."""
    chat = await _group(w, *readers, title=title, org=org)
    await _fill(w, chat, [
        _msg("before", _start() - timedelta(minutes=1), "the day before"),
        _msg("d1", _at(9), "the secret box is late"),
        _msg("d2", _at(10), "kal subah bhej denge", sender_label="Ravi"),
        _msg("d3", _at(11), "ok"),
        _msg("d4", _at(12), "photo", kind="media", media_name="IMG-1.jpg"),
        _msg("note", _at(13), "Ravi joined", kind="system", sender_label=None),
        _msg("after", _end(), "the day after"),
    ], org=org)
    return chat


# ── Item 2: the route ───────────────────────────────────────────────────────

async def test_a_message_of_two_sources_counts_once(ns) -> None:  # noqa: F811
    """A group gets a file and the live link (TC-9a). The same message of both
    counts once, and shows once. A person with no name counts by the phone."""
    chat = await _group(ns, "asha")
    same = [_msg("f1", _at(9), "the box is late"), _msg("f2", _at(10), "ok bhej do")]
    await _fill(ns, chat, same)
    await _fill(ns, chat, [
        _msg("l1", _at(9), "the box is late"), _msg("l2", _at(10), "ok bhej do"),
        _msg("l3", _at(11), "only live", sender_label=None, sender_address="+911234500001"),
        _msg("l4", _at(12), "only live too", sender_label=None,
             sender_address="+911234500002"),
    ], source="trial")
    (row,) = await _chats(ns, "asha", messages=True)
    assert row["message_count"] == 4, "two of the six rows are the same message"
    assert [m["body"] for m in row["messages"]].count("the box is late") == 1
    assert row["people"] == 3, "Arun, and two phones with no name"


async def test_the_day_holds_the_window_and_nothing_else(ns) -> None:  # noqa: F811
    chat = await _dispatch(ns, "asha")
    promise = _insight(ns, "d2")
    chats = await _chats(ns, "asha")
    assert len(chats) == 1
    got = chats[0]
    assert {k: got[k] for k in ("id", "title", "live", "message_count", "people")} == {
        "id": chat, "title": "Dispatch", "live": False, "message_count": 4, "people": 2}
    assert datetime.fromisoformat(got["newest_at"].replace("Z", "+00:00")) == _at(12)
    assert got["items"] == [{
        "id": promise, "kind": "promise", "label": "Will send the bill", "sure": True,
        "state": "open", "due_on": None, "message_id": _mid(ns, "d2"),
        "sent_at": got["items"][0]["sent_at"]}], "the page gets no person and no text"
    assert "messages" not in got and "left_out" not in got
    assert "secret" not in str(chats) and "Ravi" not in str(chats)
    # The chat tool asks for the messages.
    got = (await _chats(ns, "asha", messages=True))[0]
    assert [m["body"] for m in got["messages"]] == [
        "the secret box is late", "kal subah bhej denge", "ok", "photo"], "oldest first"
    assert got["left_out"] == 0
    assert got["items"][0]["sender"] == "Ravi" and got["items"][0]["body"] == (
        "kal subah bhej denge")


async def test_a_long_day_gives_the_newest_100_and_the_rest_as_a_count(ns) -> None:  # noqa: F811
    big = await _group(ns, "asha", title="Big")
    await _fill(ns, big, [_msg(f"b{n:03d}", _at(1, n % 60) + timedelta(hours=n // 60),
                               f"big {n:03d}") for n in range(105)])
    small = await _dispatch(ns, "asha", title="Small")
    empty = await _group(ns, "asha", title="Quiet")
    chats = await _chats(ns, "asha", messages=True)
    assert [c["id"] for c in chats] == [big, small, empty], "most messages first"
    assert chats[0]["message_count"] == 105 and chats[0]["left_out"] == 5
    bodies = [m["body"] for m in chats[0]["messages"]]
    assert bodies == [f"big {n:03d}" for n in range(5, 105)], "the newest 100, oldest first"
    assert chats[2] == {"id": empty, "title": "Quiet", "kind": "whatsapp_group",
                        "live": False, "message_count": 0, "people": 0, "newest_at": None,
                        "items": [], "messages": [], "left_out": 0}


async def test_an_item_belongs_to_the_day_of_its_message(ns) -> None:  # noqa: F811
    await _dispatch(ns, "asha")
    _insight(ns, "before", "question", "Who brings the van?")
    _insight(ns, "after", "problem", "The van broke")
    inside = _insight(ns, "d1", "problem", "The box is late", sure=False)
    items = (await _chats(ns, "asha"))[0]["items"]
    assert [(i["id"], i["sure"]) for i in items] == [(inside, False)]


async def test_a_window_needs_both_ends_their_zones_and_48_hours_at_most(ns) -> None:  # noqa: F811
    await _dispatch(ns, "asha")
    bad = [
        {"start": _start().isoformat()},
        {"end": _end().isoformat()},
        {"start": _end().isoformat(), "end": _start().isoformat()},
        {"start": _start().isoformat(), "end": _start().isoformat()},
        {"start": _start().isoformat(), "end": (_start() + timedelta(hours=48, seconds=1)).isoformat()},
    ]
    for query in bad:
        r = await _day(ns, "asha", raw=query)
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "bad_window"), query
    r = await _day(ns, "asha", raw={"start": "2026-12-12T00:00:00", "end": _end().isoformat()})
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "bad_time")
    # The positive control: 48 hours, with an offset of India.
    start = _start().astimezone(datetime.fromisoformat("2026-01-01T00:00+05:30").tzinfo)
    got = await _chats(ns, "asha", start=start, end=start + timedelta(hours=48))
    assert got[0]["message_count"] == 5, "the message at the end of the day is in it now"


# ── Item 3: who reads ───────────────────────────────────────────────────────

async def test_only_a_named_reader_gets_a_group(ns) -> None:  # noqa: F811
    """D271. An owner, an admin and a member who are not named get the answer
    of a company with no group. So do the people of the other org."""
    mine = await _dispatch(ns, "asha")
    _insight(ns, "d1")
    theirs = await _dispatch(ns, "bob", title="Their group", org=ns.b)
    for who in ("owner", "admin", "ben", "nobody", "bea"):
        r = await _day(ns, who, messages=True)
        assert (r.status_code, r.json()["chats"]) == (200, []), who
    assert [c["id"] for c in await _chats(ns, "asha")] == [mine]
    assert [c["id"] for c in await _chats(ns, "bob")] == [theirs]
    # An admin who names themselves reads it, and only then.
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{mine}",
                    json={"add_readers": [_email("admin")]})
    assert r.status_code == 200
    assert [c["id"] for c in await _chats(ns, "admin")] == [mine]
    # A person whom the admin takes off the list loses the next read at once.
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{mine}",
                    json={"remove_readers": [_email("asha")]})
    assert r.status_code == 200
    assert await _chats(ns, "asha", messages=True) == []


async def test_the_tool_gives_the_two_groups_of_three_that_the_member_reads(ns, gateway) -> None:  # noqa: F811
    """FO-75 done-whens 1 and 2 (task 5108, D251). The third group of the same
    org is not named, and no id and no word of it comes. Each message links."""
    a = await _dispatch(ns, "asha")
    b = await _group(ns, "asha", "ben", title="Accounts")
    await _fill(ns, b, [_msg("a1", _at(9), "the bill is paid")])
    third = await _group(ns, "ben", title="Payroll")
    await _fill(ns, third, [_msg("p1", _at(9), "the salary list")])
    text = await _ask(ns, "asha", "team_chats_day", day=_start().date().isoformat())
    for chat, key, body in ((a, "d1", "the secret box is late"), (b, "a1", "the bill is paid")):
        assert body in text and f"/team-chats/{chat}?message={_mid(ns, key)}" in text
    for word in ("Payroll", "salary", third):
        assert word not in text, word
    other = await _ask(ns, "ben", "team_chats_day", day=_start().date().isoformat())
    assert "the salary list" in other and "Dispatch" not in other, "the positive control"


# ── Items 1, 4, 5 and 8: the chat tool ──────────────────────────────────────

async def test_the_tool_marks_the_chat_and_gives_the_day(ns, gateway) -> None:  # noqa: F811
    await _dispatch(ns, "asha")
    _insight(ns, "d2")
    sid = _chat(ns, "asha")
    day = _start().date().isoformat()
    text = await _ask(ns, "asha", "team_chats_day", sid, day=day)
    assert _used(ns, sid), "the chat is marked"
    # The day of a member in India starts at 18:30 UTC, so the message just
    # before the UTC day is in it, and the one at its end is not.
    assert "the secret box is late" in text and "the day after" not in text
    assert "«Promised: Will send the bill, Ravi at" in text
    assert "/team-chats/day" in " ".join(gateway.paths)


async def test_a_stranger_gets_no_day_and_no_mark(ns, gateway) -> None:  # noqa: F811
    await _dispatch(ns, "asha")
    day = _start().date().isoformat()
    for who, org in (("admin", ns.a), ("ben", ns.a), ("owner", ns.a), ("bea", ns.b)):
        sid = _chat(ns, who, org=org)
        gateway.paths.clear()
        assert await _ask(ns, who, "team_chats_day", sid, org, day=day) == tc.refusal("no_group")
        assert gateway.paths == ["GET /team-chats"] and not _used(ns, sid, org)


@pytest.mark.parametrize("more", [{"solo": False}, {"sub_run": True}, {"batch_thread": True},
                                  {"deliver_to": {"session_id": "x"}}])
async def test_the_tool_reads_nothing_outside_the_members_own_chat(ns, gateway, more) -> None:  # noqa: F811
    """A room, a workflow, a headless run and a delegated run."""
    from acb_skills.write_artifact import derive_artifact_context

    await _dispatch(ns, "asha")
    gateway.paths.clear()
    solo = more.get("solo", True)
    async with _run(ns, "asha", solo=solo) as sid:
        if solo:
            derive_artifact_context(**more)
        assert await tc.team_chats_day() == tc.refusal("own_chat_only")
    assert gateway.paths == [] and not _used(ns, sid)


async def test_a_shared_chat_gets_no_day(ns, gateway) -> None:  # noqa: F811
    await _dispatch(ns, "asha")
    shared = _chat(ns, "asha", also=("nobody",))
    theirs = _chat(ns, "ben")
    assert await _ask(ns, "asha", "team_chats_day", shared) == tc.refusal("shared")
    assert await _ask(ns, "asha", "team_chats_day", theirs) == tc.refusal("not_a_chat")
    assert not _used(ns, shared) and not _used(ns, theirs)
    assert "/team-chats/day" not in " ".join(gateway.paths)


async def test_the_tool_never_sends_a_message_of_another_org(ns, gateway) -> None:  # noqa: F811
    await _dispatch(ns, "asha")
    await _dispatch(ns, "bob", title="Their group", org=ns.b)
    _admin(ns.p, ns.b, "UPDATE team_channel_messages SET body = 'org b only' "
                       "WHERE organization_id = CAST(:o AS uuid) AND source_key = 'd3'")
    text = await _ask(ns, "asha", "team_chats_day", day=_start().date().isoformat())
    assert "org b only" not in text and "Their group" not in text
    assert "the secret box is late" in text, "the positive control"
