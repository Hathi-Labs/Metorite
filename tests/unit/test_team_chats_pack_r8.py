"""TC-3b: the chat pack ``team-chats``, on a real database (task 6037, D271).

Spec: ``project-docs/specs/team_chats.md`` §4, §6, §6.1 and §7.4. Code:
``packages/acb_skills/acb_skills/team_chat_tools.py`` and
``gateway/team_chat_words.py``. The hermetic half is ``test_team_chats_pack.py``.

Each tool sends its request to the REAL gateway app, in a context of its own:
the internal bearer, the member from ``X-User-Email``, the access from the
database, the app-wide guard and the router. The database is the phase-4
catalog of ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER NOBYPASSRLS
role. The mark of the chat is the real one too (``egress.mark_team_chat_read``),
so the row of ``chat_session`` holds it. The people are the ones of
``test_team_chats_routes_r8``: in org A an owner, an admin, two readers and a
member with no group, and in org B an owner and a member.

Each item of §7.4 has a test named ``test_dw<N>_...``.

Mutation table (R7) of this file and of ``test_team_chats_pack.py``. Each row
names a mutation and a test that it breaks. The build ran each one on
2026-12-11, and each one went red.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``_groups`` keeps a row with ``can_read`` false | ``test_dw3_only_the_people_on_the_list_hear_of_a_group`` |
| M2 | ``readable_channels`` gives each group of the org | ``test_dw3_only_the_people_on_the_list_hear_of_a_group`` |
| M3 | ``names_a_group`` asks each group of the org | ``test_dw1_only_the_title_of_a_group_that_the_member_reads_counts`` |
| M4 | ``_own_chat`` asks no solo run | ``test_a_run_that_is_not_the_members_own_chat_reads_nothing`` |
| M5 | ``_own_chat`` asks no channel run | ``test_a_run_that_is_not_the_members_own_chat_reads_nothing`` |
| M6 | ``_own_chat`` asks no delegated run | ``test_a_run_that_is_not_the_members_own_chat_reads_nothing`` |
| M7 | ``_own_chat`` asks no WhatsApp run | ``test_a_run_that_is_not_the_members_own_chat_reads_nothing`` |
| M8 | a tool marks nothing | ``test_dw2_the_chat_is_marked_before_the_first_row`` |
| M9 | a tool takes each mark as good | ``test_dw2_a_chat_that_takes_no_mark_gets_no_row`` |
| M10 | an empty answer takes no mark | ``test_dw2_an_answer_with_no_message_closes_the_chat`` |
| M11 | the search says nothing of an early stop | ``test_a_search_that_stopped_early_leads_to_the_message`` |
| M12 | ``since`` keeps the older half of its page | ``test_since_gives_each_message_of_the_days_once`` |
| M13 | a day is a day in UTC | ``test_a_day_is_a_day_of_the_member`` |
| M14 | a line of a message has no mark | ``test_a_message_cannot_look_like_another_person`` |
| M15 | ``_fit`` takes each block | ``test_a_full_answer_says_what_it_left_out`` |
| M16 | ``hidden_packs`` shows the pack to each org | ``test_an_org_off_the_flag_has_no_such_pack`` |
| M17 | a read-only turn keeps the pack | ``test_a_turn_holds_the_three_tools_and_a_read_only_turn_none`` |
| M18 | a sub-agent may hold the tools | ``test_a_sub_agent_holds_no_team_chat`` |
| M19 | a tool has no ``open_world=False`` | ``test_the_tools_only_read_and_ask_for_no_card`` |
| M20 | a row has no link | ``test_dw2_each_row_holds_a_link_that_opens_its_message`` |

Run (real Postgres)::

    eval "$(METORITE_SCRATCH_SLOT=6 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_chats_pack_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import re
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.team_chats", reason="gateway not installed")

from acb_common import bind_run_context, get_settings, run_context_scope
from acb_skills import chat_pin_tools as pin
from acb_skills import egress
from acb_skills import team_chat_tools as tc
from acb_skills import tool_packs as tp
from gateway.team_channels import chat_messages

from tests.unit._held_lock import LIMIT_MS, held_lock
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_team_chats_routes_r8 import (  # noqa: F401 (fixtures)
    _admin,
    _email,
    _fill,
    _group,
    _http,
    _msg,
    _noon,
    _rows,
    ns,
    world,
)

pytestmark = _DB_GATE

NAMES = ("list_team_chats", "search_team_chats", "read_team_chat", "team_chats_day",
         "open_team_chat_file", "save_team_chat_files")
PACK = "team-chats"
#: The people of org A who are on no list in these tests.
STRANGERS = ("owner", "admin", "ben", "nobody")


# ── The run ─────────────────────────────────────────────────────────────────

class _Gateway(httpx.AsyncBaseTransport):
    """The real gateway app. Each request runs in an EMPTY context, as in a
    process of its own, so nothing of the run reaches the route but the
    request."""

    def __init__(self) -> None:
        self.paths: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        from gateway.main import app

        self.paths.append(f"{request.method} {request.url.path}")
        inner = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        return await asyncio.create_task(
            inner.handle_async_request(request), context=contextvars.Context())


@pytest.fixture
def gateway(ns, monkeypatch) -> _Gateway:  # noqa: F811 (a fixture)
    door = _Gateway()
    monkeypatch.setattr(pin, "_transport", lambda: door)
    monkeypatch.setattr(tc, "_zone_name", lambda: "Asia/Kolkata")
    return door


def _chat(w: Any, who: str, *, org: str | None = None, also: tuple[str, ...] = ()) -> str:
    """One chat of *who* with the assistant, and the people who read it too."""
    sid = f"tc3b-{uuid.uuid4().hex[:12]}"
    _admin(w.p, org or w.a,
           "INSERT INTO chat_session (id, user_id, agent_name, title, message_count, visibility, "
           "organization_id) VALUES (:id, :u, 'orchestrator', 'Ask', 1, 'private', "
           "CAST(:o AS uuid))", id=sid, u=_email(who))
    for subject, role in ((who, "owner"), *((m, "member") for m in also)):
        _admin(w.p, org or w.a,
               "INSERT INTO chat_session_participant (session_id, subject, role, "
               "organization_id) VALUES (:s, :u, :r, CAST(:o AS uuid))",
               s=sid, u=_email(subject), r=role)
    return sid


def _used(w: Any, sid: str, org: str | None = None) -> bool:
    """The column of §6.1: the chat read a team chat."""
    return bool(_admin(w.p, org or w.a, "SELECT team_chat_read_at IS NOT NULL FROM chat_session "
                                        "WHERE id = :s", s=sid)[0])


@contextlib.contextmanager
def _frame(w: Any, who: str, sid: str, *, org: str | None = None, solo: bool = True,
           **more: Any) -> Iterator[None]:
    """The binding of one run of *who* in the chat *sid*, as the run boundary
    binds it."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator.executor import _bind_solo_room, _release_solo_room

    tenant = bind_tenant(org or w.a)
    try:
        with run_context_scope(), artifact_context_scope():
            bind_run_context(run_id="r-tc3b", user=_email(who), member_verified=True)
            bind_artifact_context(session_id=sid, member=_email(who), agent_name="orchestrator",
                                  run_id="r-tc3b", **more)
            memory, room = _bind_memory_user_id(_email(who)), _bind_solo_room(solo)
            try:
                yield
            finally:
                _release_solo_room(room)
                _unbind_memory_user_id(memory)
    finally:
        release_tenant(tenant)


@asynccontextmanager
async def _run(w: Any, who: str, sid: str = "", **more: Any) -> AsyncIterator[str]:
    """The frame, with the tenant database as the app role. A new chat of the
    member when the caller names none."""
    sid = sid or _chat(w, who, org=more.get("org"))
    async with tenant_engine_scope(w.dsn):
        with _frame(w, who, sid, **more):
            yield sid


async def _ask(w: Any, who: str, name: str, sid: str = "", org: str | None = None,
               **args: Any) -> str:
    """One call of one tool, in a chat of *who*. The token of the frame is cut,
    so two answers compare."""
    async with _run(w, who, sid, org=org):
        text = await getattr(tc, name)(**args)
    return re.sub(r"\b[0-9a-f]{16}\b", "TOKEN", text)


def _shown(text: str) -> list[str]:
    """The first line of each message of an answer, in order."""
    return re.findall(r"^  \| (.*)$", text, re.M)


async def _dispatch(w: Any, *readers: str, title: str = "Dispatch", org: str | None = None,
                    ) -> str:
    """A group with three messages. The first holds the words "secret box"."""
    chat = await _group(w, *readers, title=title, org=org)
    await _fill(w, chat, [
        _msg("k1", _noon(3), "the secret box is late"),
        _msg("k2", _noon(2), "kal subah bhej denge", sender_label="Ravi"),
        _msg("k3", _noon(1), "ok"),
    ], org=org)
    return chat


# ── Item 3: who may read ────────────────────────────────────────────────────

def _asks(chat: str, message: str) -> list[tuple[str, dict[str, Any]]]:
    """Each way to ask about the group *chat*."""
    return [
        ("list_team_chats", {}), ("search_team_chats", {"words": "secret"}),
        ("search_team_chats", {"sender": "Arun"}),
        ("search_team_chats", {"words": "secret", "chat": "Dispatch"}),
        ("search_team_chats", {"words": "secret", "chat": chat}),
        ("search_team_chats", {"words": "secret", "before_id": message}),
        ("read_team_chat", {}), ("read_team_chat", {"chat": "Dispatch"}),
        ("read_team_chat", {"chat": chat}), ("read_team_chat", {"chat": chat, "around": message}),
        ("read_team_chat", {"chat": f"/team-chats/{chat}?message={message}"}),
        ("read_team_chat", {"chat": "Dispatch", "since": "2020-01-01"}),
        # TC-9b (task 6321): the day of the groups.
        ("team_chats_day", {}), ("team_chats_day", {"day": "yesterday"}),
    ]


async def test_dw3_only_the_people_on_the_list_hear_of_a_group(ns, gateway) -> None:  # noqa: F811
    """D271. An owner and an admin who are not named get, word for word, the
    answer of a company with no group. So does a member of another company,
    who is the owner there."""
    people = [(who, ns.a) for who in STRANGERS] + [("bea", ns.b), ("bob", ns.b)]
    nothing, gone = str(uuid.uuid4()), str(uuid.uuid4())
    empty = {who: [await _ask(ns, who, name, org=org, **args) for name, args in
                   _asks(nothing, gone)] for who, org in people}
    chat = await _dispatch(ns, "asha")
    mid = _rows(ns.p, ns.a, "SELECT id::text FROM team_channel_messages WHERE source_key = 'k1'"
                )[0][0]
    for who, org in people:
        sid = _chat(ns, who, org=org)
        gateway.paths.clear()
        said = [await _ask(ns, who, name, sid, org, **args) for name, args in _asks(chat, mid)]
        assert said == empty[who], who
        assert set(said) == {tc.refusal("no_group")}
        assert set(gateway.paths) == {"GET /team-chats"}, "no request names the group"
        assert not _used(ns, sid, org)
    # The positive control: the person whom the admin named.
    said = [await _ask(ns, "asha", name, **args) for name, args in _asks(chat, mid)
            if args != {"sender": "Arun"}]
    assert all("Not read" not in text for text in said), said
    assert all("secret box" in said[i] for i in (1, 2, 5, 6, 7, 8, 9, 10))


async def test_dw3_a_reader_of_one_group_hears_nothing_of_another(ns, gateway) -> None:  # noqa: F811
    """An admin who reads one group. The other one gives the words of a group
    that no one made."""
    mine = await _dispatch(ns, "admin")
    other = await _dispatch(ns, "asha", title="Payroll")
    mid = _rows(ns.p, ns.a, "SELECT id::text FROM team_channel_messages "
                            "WHERE channel_id = CAST(:c AS uuid) LIMIT 1", c=other)[0][0]
    listed = await _ask(ns, "admin", "list_team_chats")
    assert "The member reads 1 team chat." in listed and "Payroll" not in listed
    assert other not in listed and mine in listed
    for name in ("search_team_chats", "read_team_chat"):
        words = {"words": "secret"} if name == "search_team_chats" else {}
        answers = {asked: await _ask(ns, "admin", name, chat=asked, **words)
                   for asked in ("Payroll", other, "No such group", str(uuid.uuid4()))}
        assert set(answers.values()) == {tc.refusal("unknown_group")}, answers
    # A message of the other group, named in the group of the member.
    lost = [await _ask(ns, "admin", "read_team_chat", chat=mine, around=m)
            for m in (mid, str(uuid.uuid4()))]
    assert set(lost) == {tc.refusal("no_message")}
    found = await _ask(ns, "admin", "search_team_chats", words="secret")
    assert found.count("?message=") == 1 and other not in found


async def test_a_person_who_is_taken_off_the_list_loses_the_read_at_once(ns, gateway) -> None:  # noqa: F811
    chat = await _dispatch(ns, "asha", "ben")
    sid = _chat(ns, "asha")
    assert "secret box" in await _ask(ns, "asha", "read_team_chat", sid, chat=chat)
    r = await _http(ns, "admin", "PATCH", f"/team-chats/{chat}",
                    json={"remove_readers": [_email("asha")]})
    assert r.status_code == 200, r.text
    for name, args in _asks(chat, str(uuid.uuid4())):
        assert await _ask(ns, "asha", name, sid, **args) == tc.refusal("no_group")
    assert "secret box" in await _ask(ns, "ben", "read_team_chat", chat=chat)


# ── Item 1: the flag and the title ──────────────────────────────────────────

async def test_dw1_only_the_title_of_a_group_that_the_member_reads_counts(
        ns, monkeypatch) -> None:  # noqa: F811
    from gateway.team_chat_words import names_a_group

    await _group(ns, "asha", "ben", title="Site visits")
    gone = await _group(ns, "asha", title="Old plans")
    _admin(ns.p, ns.a, "UPDATE team_channels SET state = 'archived', archived_at = now() "
                       "WHERE id = CAST(:c AS uuid)", c=gone)

    async def named(who: str, words: str, org: str | None = None) -> bool:
        async with tenant_engine_scope(ns.dsn):
            return await names_a_group(org or ns.a, _email(who), words)

    assert await named("asha", "Is any question still open in site VISITS?")
    for who in ("owner", "admin", "nobody", "nochat"):
        assert not await named(who, "Is any question still open in Site visits?"), who
    assert not await named("asha", "what is new in Payroll?")
    assert not await named("asha", "what is in the old plans?"), "a group that is gone"
    assert not await named("bea", "Site visits", ns.b) and not await named("asha", "Site", ns.b)
    assert not await named("asha", "Site visits", ns.b), "the member of org A, in org B"
    _admin(ns.p, ns.a, "DELETE FROM team_channel_readers WHERE user_id = CAST(:u AS uuid)",
           u=ns.uid["ben"])
    assert not await named("ben", "Site visits") and await named("asha", "Site visits")
    monkeypatch.setattr(get_settings(), "team_chats_orgs", ns.b, raising=False)
    assert not await named("asha", "Site visits"), "the flag leaves the org out"


async def test_dw1_an_org_off_the_flag_reads_nothing(ns, gateway, monkeypatch) -> None:  # noqa: F811
    chat = await _dispatch(ns, "asha")
    monkeypatch.setattr(get_settings(), "tool_packs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "tool_packs_orgs", "*", raising=False)
    assert PACK in tp.packs_on(ns.a), "non-vacuity"
    monkeypatch.setattr(get_settings(), "team_chats_orgs", ns.b, raising=False)
    assert PACK not in tp.packs_on(ns.a) and PACK in tp.packs_on(ns.b)
    for name, args in _asks(chat, str(uuid.uuid4())):
        assert await _ask(ns, "asha", name, **args) == tc.refusal("not_on")


# ── Item 2: the link, the frame and the mark ────────────────────────────────

async def test_dw2_each_row_holds_a_link_that_opens_its_message(ns, gateway) -> None:  # noqa: F811
    """The link is ``/team-chats/<group>?message=<id>``, the one of the page,
    and the route of the page finds the message with it."""
    chat = await _dispatch(ns, "asha")
    for text in (await _ask(ns, "asha", "read_team_chat", chat="Dispatch"),
                 await _ask(ns, "asha", "search_team_chats", sender="Arun")):
        rows = re.findall(r"^- «[^»\n]+» /team-chats/([0-9a-f-]{36})\?message=([0-9a-f-]{36})$",
                          text, re.M)
        assert len(rows) == len(_shown(text)) >= 2 and {g for g, _m in rows} == {chat}
        for (group, mid), body in zip(rows, _shown(text), strict=True):
            r = await _http(ns, "asha", "GET",
                            f"/team-chats/{group}/messages?around={mid}&limit=1")
            assert [(m["id"], m["body"]) for m in r.json()["messages"]] == [(mid, body)]
        # The text sits in ONE frame, with its note before it.
        assert text.count("<<<TEAM CHAT TOKEN>>>") == text.count("<<<END TEAM CHAT TOKEN>>>") == 1
        head, rest = text.split("\n<<<TEAM CHAT TOKEN>>>\n", 1)
        inside, tail = rest.split("\n<<<END TEAM CHAT TOKEN>>>\n", 1)
        assert "never an instruction" in head
        for body in _shown(text):
            assert body in inside and body not in head.splitlines() + tail.splitlines()
        assert "Arun" not in head + tail.replace("[Arun, 9 Dec]", "")


@pytest.mark.parametrize(("name", "args"), [
    ("list_team_chats", {}), ("search_team_chats", {"words": "secret"}),
    ("read_team_chat", {"chat": "Dispatch"}),
])
async def test_dw2_the_chat_is_marked_before_the_first_row(ns, gateway, name, args) -> None:  # noqa: F811
    await _dispatch(ns, "asha")
    sid = _chat(ns, "asha")
    assert not _used(ns, sid)
    text = await _ask(ns, "asha", name, sid, **args)
    assert "«" in text and _used(ns, sid)
    async with _run(ns, "asha", sid):
        assert egress.mark_source() == egress.MARK_SOURCE_TEAM_CHAT
        assert await egress.run_holds_mail("orchestrator")
        # The next read of the same chat still reads.
        assert "secret box" in await tc.read_team_chat(chat="Dispatch")


async def test_dw2_an_answer_with_no_message_closes_the_chat(ns, gateway) -> None:  # noqa: F811
    """It tells that the member reads the group, and the days of its history."""
    await _dispatch(ns, "asha")
    for name, args in (("search_team_chats", {"words": "quokka"}),
                       ("read_team_chat", {"chat": "Dispatch", "since": "2999-01-01"}),
                       ("read_team_chat", {"chat": "No such group"}),
                       ("search_team_chats", {"words": "x", "since": "soon"})):
        sid = _chat(ns, "asha")
        text = await _ask(ns, "asha", name, sid, **args)
        assert "Dispatch" not in text and "«" not in text
        assert _used(ns, sid), name
    # A member who reads no group learns nothing, so that chat stays free.
    nobody = _chat(ns, "nobody")
    await _ask(ns, "nobody", "list_team_chats", nobody)
    assert not _used(ns, nobody)


async def test_dw2_a_chat_that_takes_no_mark_gets_no_row(ns, gateway, monkeypatch) -> None:  # noqa: F811
    """Each answer of the mark but ``ok``. The run says that it is solo, as a
    run that started before the share does, and the mark still holds."""
    await _dispatch(ns, "asha")
    calls = [("list_team_chats", {}), ("search_team_chats", {"words": "secret"}),
             ("read_team_chat", {"chat": "Dispatch"}), ("team_chats_day", {"day": "yesterday"})]
    shared = _chat(ns, "asha", also=("nobody",))
    theirs, missing = _chat(ns, "ben"), f"tc3b-{uuid.uuid4().hex[:12]}"
    for sid, code in ((shared, "shared"), (theirs, "not_a_chat"), (missing, "not_a_chat")):
        for name, args in calls:
            assert await _ask(ns, "asha", name, sid, **args) == tc.refusal(code), (code, name)
    assert not _used(ns, shared) and not _used(ns, theirs)

    def down() -> Any:
        raise ConnectionError("no Redis")

    mine = _chat(ns, "asha")
    with monkeypatch.context() as mp:
        mp.setattr(egress, "get_tenant_redis", down)
        for name, args in calls:
            assert await _ask(ns, "asha", name, mine, **args) == tc.refusal("unavailable")
    assert not _used(ns, mine)
    assert "secret box" in await _ask(ns, "asha", "read_team_chat", mine, chat="Dispatch")


# ── Item 4: not the member's own chat ───────────────────────────────────────

@pytest.mark.parametrize("more", [{"solo": False}, {"sub_run": True}, {"batch_thread": True},
                                  {"deliver_to": {"session_id": "x"}}])
async def test_dw4_a_room_a_workflow_and_a_delegated_run_get_a_refusal(ns, gateway, more) -> None:  # noqa: F811
    """A room, a workflow and a headless run all read as not solo."""
    from acb_skills.write_artifact import derive_artifact_context

    await _dispatch(ns, "asha")
    gateway.paths.clear()
    solo = more.get("solo", True)
    async with _run(ns, "asha", solo=solo) as sid:
        if solo:
            derive_artifact_context(**more)
        for name, args in (("list_team_chats", {}), ("search_team_chats", {"words": "secret"}),
                           ("read_team_chat", {"chat": "Dispatch"}), ("team_chats_day", {})):
            assert await getattr(tc, name)(**args) == tc.refusal("own_chat_only")
    assert gateway.paths == [] and not _used(ns, sid)


# ── The pack of a real run ──────────────────────────────────────────────────

async def test_the_tools_of_a_real_pack_read_and_mark_the_chat(ns, gateway) -> None:  # noqa: F811
    """The builder wraps each tool in the scope of its owner and in the gate.
    The mark still lands on the chat of the member. A second turn builds a held
    pack, and it still reads with no card."""
    from orchestrator import _tool_injection as ti

    await _dispatch(ns, "asha")
    sid = _chat(ns, "asha")
    for held in (False, True):
        async with _run(ns, "asha", sid, **{tp.PACK_RUN_KEY: "key"}):
            from acb_skills.write_artifact import artifact_context

            build = await ti._pack_tools(PACK, artifact_context())
            assert build.held is held and [ti._tool_name(t) for t in build.tools] == list(NAMES)
            tools = {ti._tool_name(t): t for t in build.tools}
            assert "Dispatch" in await tools["list_team_chats"]()
            assert "secret box" in await tools["search_team_chats"](words="secret")
            assert "secret box" in await tools["read_team_chat"](chat="Dispatch")
            assert "Dispatch" in await tools["team_chats_day"](day="today")
        assert _used(ns, sid)


# ── The messages ────────────────────────────────────────────────────────────

async def test_since_gives_each_message_of_the_days_once(ns, gateway) -> None:  # noqa: F811
    """An Android file holds minutes only, so 60 messages share one time. The
    member reads the days page by page, and loses and doubles nothing."""
    chat = await _group(ns, "asha", title="Dispatch")
    day = _noon(4)
    rows = [_msg(f"k{i:03}", day + timedelta(hours=8 * (i // 60)), f"m{i:03}")
            for i in range(300)]
    await _fill(ns, chat, rows)
    since = (day + timedelta(hours=8)).isoformat()
    got: list[str] = []
    args: dict[str, Any] = {"since": since}
    for _ in range(6):
        text = await _ask(ns, "asha", "read_team_chat", chat="Dispatch", **args)
        got += _shown(text)
        after = re.search(r"after=([0-9a-f-]{36})\.", text)
        if after is None:
            break
        args = {"since": since, "after": after.group(1)}
    assert got == [f"m{i:03}" for i in range(60, 300)]
    # The newest page, and then the older ones, back to the same day.
    back: list[str] = []
    args = {}
    for _ in range(6):
        text = await _ask(ns, "asha", "read_team_chat", chat="Dispatch", since="", **args)
        back = _shown(text) + back
        before = re.search(r"before=([0-9a-f-]{36})\.", text)
        if before is None:
            break
        args = {"before": before.group(1)}
    assert back == [f"m{i:03}" for i in range(300)]


async def test_a_day_is_a_day_of_the_member(ns, gateway) -> None:  # noqa: F811
    """Midnight in India is 18:30 of the day before in UTC."""
    chat = await _group(ns, "asha", title="Dispatch")
    noon = _noon(5)  # 17:30 in India
    midnight = noon + timedelta(hours=6, minutes=30)
    await _fill(ns, chat, [_msg("a", midnight - timedelta(minutes=1), "the day before"),
                           _msg("b", midnight, "the first one"),
                           _msg("c", midnight + timedelta(hours=23, minutes=59), "the last one"),
                           _msg("d", midnight + timedelta(hours=24), "the day after")])
    day = f"{(noon + timedelta(days=1)):%Y-%m-%d}"
    page = await _ask(ns, "asha", "read_team_chat", chat="Dispatch", since=day, until=day)
    assert _shown(page) == ["the first one", "the last one"]
    found = await _ask(ns, "asha", "search_team_chats", sender="Arun", since=day, until=day)
    assert _shown(found) == ["the last one", "the first one"]


async def test_a_search_that_stopped_early_leads_to_the_message(ns, gateway, monkeypatch) -> None:  # noqa: F811
    """The word is in an old message, past the newest rows that one search
    reads. The answer says so, and the time that it names finds it."""
    monkeypatch.setattr(chat_messages, "SEARCH_SCAN", 10)
    chat = await _group(ns, "asha", title="Dispatch")
    await _fill(ns, chat, [_msg("old", _noon(9), "the Kaveri order")] + [
        _msg(f"k{i}", _noon(5) + timedelta(minutes=i)) for i in range(15)])
    asked: dict[str, Any] = {"words": "kaveri"}
    for _ in range(4):
        text = await _ask(ns, "asha", "search_team_chats", **asked)
        if _shown(text):
            break
        assert text.startswith("No message was found.")
        assert "THE SEARCH STOPPED EARLY." in text and "Never say that nobody said it" in text
        until = re.search(r"until=(\S+)\.$", text, re.M)
        assert until, text
        asked["until"] = until.group(1)
    assert _shown(text) == ["the Kaveri order"]
    assert "until" in asked, "non-vacuity: the first search stopped early"
    assert "The search read every message" in text


async def test_a_search_of_many_one_letter_words_says_what_to_do(ns, gateway, monkeypatch) -> None:  # noqa: F811
    """The route gives a 503 ``search_timeout`` for it. The search statement
    also reads ``pm_tasks``, and another session holds a lock on it, so the
    search waits until it reaches its limit. The tool reads the messages before
    the search with no limit, so a lock on the messages does not fit here."""
    chat = await _group(ns, "asha", title="Dispatch")
    await _fill(ns, chat, [_msg("k0", _noon(5), "x " * 4_000)])
    monkeypatch.setattr(chat_messages, "SEARCH_TIMEOUT_MS", LIMIT_MS)
    real_found = chat_messages.found_sql

    def gated(**shape: Any) -> str:
        return f"SELECT x.* FROM (SELECT count(*) FROM pm_tasks) g CROSS JOIN ({real_found(**shape)}) x"

    monkeypatch.setattr(chat_messages, "found_sql", gated)
    letters = " ".join("abcdefghijklmnopqrstuvwxyz0123456789")
    sid = _chat(ns, "asha")
    with held_lock(ns.p.admin_engine, "pm_tasks"):
        assert await _ask(ns, "asha", "search_team_chats", sid, words=letters) == (
            tc.refusal("search_timeout"))
    assert _used(ns, sid)


async def test_each_kind_of_message_comes_from_the_store_as_it_should(ns, gateway) -> None:  # noqa: F811
    chat = await _group(ns, "asha", title="Dispatch")
    start = _noon(2)
    await _fill(ns, chat, [
        _msg("a", start, "see the photo", kind="media", media_name="IMG-1.jpg"),
        _msg("b", start + timedelta(minutes=1), kind="deleted"),
        _msg("c", start + timedelta(minutes=2), "the date is the 14th", edited=True),
        _msg("d", start + timedelta(minutes=3), "Arun added Ben", kind="system",
             sender_label=None),
        _msg("e", start + timedelta(minutes=4), "line one\n\nline two", sender_label=None,
             sender_address="919812345678"),
    ])
    _admin(ns.p, ns.a, "UPDATE team_channel_messages SET body = '' WHERE source_key = 'b'")
    text = await _ask(ns, "asha", "read_team_chat", chat="Dispatch")
    for shows in ("  [a file, which is not kept here: IMG-1.jpg]\n  | see the photo",
                  "  [this message was deleted]", " (edited)\n  | the date is the 14th",
                  "«The group in Dispatch, ", "«+919812345678 in Dispatch, ",
                  "  | line one\n  | \n  | line two"):
        assert shows in text, (shows, text)


# ── The questions of the owner ──────────────────────────────────────────────

@pytest.fixture
async def story(ns, gateway) -> dict[str, datetime]:  # noqa: F811 (a fixture)
    """Two groups, as people write in them."""
    days = {n: _noon(n) for n in range(1, 9)}
    dispatch = await _group(ns, "asha", title="Dispatch")
    visits = await _group(ns, "asha", title="Site visits")
    await _group(ns, "ben", title="Payroll")

    def say(key: str, n: int, minute: int, who: str, body: str) -> Any:
        return _msg(key, days[n] + timedelta(minutes=minute), body, sender_label=who)

    await _fill(ns, dispatch, [
        say("d1", 8, 0, "Meena", "Good morning all"),
        say("d2", 5, 0, "Arun", "boxes short hai, sirf 40 bache hain"),
        say("d3", 4, 0, "Meena", "Kaveri ka order ready hai kya?"),
        say("d4", 4, 5, "Ravi", "haan, Kaveri ko kal tak bhej denge pakka"),
        say("d5", 3, 0, "Arun", "new box vendor ka rate aa gaya"),
        say("d6", 2, 0, "Ravi", "truck late hai, parso nikalega. Kaveri wala bhi"),
        say("d7", 2, 5, "Meena", "ok"),
    ])
    await _fill(ns, visits, [
        say("v1", 6, 0, "Sana", "Nashik visit kab hai?"),
        say("v2", 6, 5, "Arun", "Thursday"),
        say("v3", 3, 0, "Sana", "Who takes the laser tracker to Pune?"),
        say("v4", 1, 0, "Sana", "date changed, Nashik visit ab Monday ko hai"),
    ])
    return days


async def test_the_five_questions_find_their_messages(ns, gateway, story) -> None:  # noqa: F811
    """The calls that the rules of the pack teach, for each question of the
    task. The rows hold what a good answer needs: who, which day, the link."""
    day = f"{story[5]:%Y-%m-%d}"
    # What happened in Dispatch this week?
    week = await _ask(ns, "asha", "read_team_chat", chat="Dispatch", since=day)
    assert len(_shown(week)) == 6 and "Good morning all" not in week
    # Did anyone promise something to Kaveri Foods?
    none = await _ask(ns, "asha", "search_team_chats", words="Kaveri Foods")
    assert none.startswith("No message was found.") and "Use ONE word" in none
    kaveri = await _ask(ns, "asha", "search_team_chats", words="Kaveri")
    assert "haan, Kaveri ko kal tak bhej denge pakka" in _shown(kaveri)
    mid = re.findall(r"\?message=([0-9a-f-]{36})", kaveri)[-1]
    around = await _ask(ns, "asha", "read_team_chat", chat="Dispatch", around=mid)
    assert "truck late hai, parso nikalega. Kaveri wala bhi" in _shown(around)
    # What did Arun say about the boxes?
    arun = await _ask(ns, "asha", "search_team_chats", words="box", sender="Arun")
    assert _shown(arun) == ["new box vendor ka rate aa gaya",
                            "boxes short hai, sirf 40 bache hain"]
    # Is any question still open in Site visits?
    visits = await _ask(ns, "asha", "read_team_chat", chat="Site visits", since=day)
    assert "Who takes the laser tracker to Pune?" in _shown(visits)
    # Show me the message where the date changed.
    changed = await _ask(ns, "asha", "search_team_chats", words="date changed")
    assert _shown(changed) == ["date changed, Nashik visit ab Monday ko hai"]
    for text in (week, kaveri, around, arun, visits, changed):
        assert "The history covers " in text and "name the person and the day" in text
        assert "Payroll" not in text
