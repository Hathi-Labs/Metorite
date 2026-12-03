"""The skill routes of AI Studio on a real database (STU-F2a, R8).

Spec: ``project-docs/specs/ai_studio.md`` §7 and §14 F2a. Code:
``gateway/routes/studio/skills.py`` over ``gateway/studio/skills_store.py``.

The real handlers run on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds. Each call binds its org as the
auth layer does, and the handler opens ``tenant_session()`` with no org.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    export TENANT_LADDER_DATABASE_URL="${TENANT_LADDER_DATABASE_URL%/*}/<private db>"
    uv run pytest tests/unit/test_studio_skills_routes_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (F2a).**

a. Org B gets 404 on org A's skill by id on every route, and its list is
   empty. That holds for a member of org B with the same email too.
b. Member 2 of org A gets 404 on member 1's skill, and does not see it in
   the list.
c. Two ``POST .../versions`` calls at once give versions 1 and 2.
d. The catalog check reads the bound org: an action that the catalog does
   not serve writes nothing, and a workflow of org B is not an action of
   org A.
e. A publish needs a version, and a new version of a published skill
   returns it to ``draft``.
f. Two moves at once give one 200 and one 409, and the skill ends in a state
   that ``skills.TRANSITIONS`` allows. The move reads the row ``FOR UPDATE``,
   so the second move reads the state that the first move wrote.
g. A slug, a name or a description that Postgres refuses (a final newline,
   a NUL, a lone surrogate) is 422, never 500. It writes no row, and the
   text does not echo the value.
h. (WS-STU F1b) A hidden character in the body or the name is 422 with the
   sentence of the store, and it writes no row. A publish of a version that
   an older store kept with a hidden character is 422, and the skill stays
   a draft.

**The mutations (R7).**

* M1. In ``skills._check_body``, comment out the catalog check (the
  ``_catalog_problem`` call). ``test_r8_an_unknown_action_writes_nothing``
  and ``test_r8_a_workflow_of_another_org_is_not_an_action`` go red, and so
  does ``test_an_unknown_action_is_422_with_its_path`` of the hermetic suite.
* M2. In ``skills.set_skill_state``, drop ``for_update=True`` from the first
  read. ``test_r8_two_moves_at_once_give_one_200_and_one_409`` goes red, and
  so does ``test_a_move_reads_the_skill_with_its_row_lock`` of the hermetic
  suite.
* M3. In ``skills.set_skill_state``, drop the ``body_hidden_problem`` term.
  ``test_r8_a_publish_of_a_stored_hidden_character_is_422`` goes red, and so
  does ``test_a_publish_or_a_resume_of_a_stored_hidden_character_is_422`` of
  the hermetic suite.
* M4. In ``skills.set_skill_state``, drop the ``hidden_problem`` terms of
  the name and the description. The hidden-name step of
  ``test_r8_a_publish_of_a_stored_hidden_character_is_422`` goes red, and so
  does ``test_a_publish_of_a_stored_hidden_name_or_description_is_422`` of the
  hermetic suite.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.routes.studio import actions, skills
from gateway.studio import skills_store as store
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
#: The two members of this suite. The tag lets teardown find their rows.
ANA = f"ana.{TAG}@stuf2a.test"
BEN = f"ben.{TAG}@stuf2a.test"
_LIKE = f"%.{TAG}@stuf2a.test"

_DOORS = sorted(r["id"] for r in actions._manifest_rows())
A1, A2 = _DOORS[0], _DOORS[1]


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    yield promoted
    # The versions go by the cascade of their foreign key.
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_skills WHERE owner_email LIKE :t"), {"t": _LIKE})
        c.execute(text("DELETE FROM workflows WHERE name LIKE :p"), {"p": f"% {TAG}"})


def _user(org: str, email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id=org)


def _run(world: Any, fn: Callable[[], Awaitable[Any]]) -> Any:
    """Run ``fn()`` in a new event loop, on the app role's engine."""
    async def go() -> Any:
        async with tenant_engine_scope(world.app_url.render_as_string(hide_password=False)):
            return await fn()
    return asyncio.run(go())


async def _call(org: str, email: str, route: Callable[..., Awaitable[Any]],
                *args: Any, **kw: Any) -> tuple[int, Any]:
    """Call a real handler with *org* bound, as the auth layer binds it.
    Answers the status and the answer, or the detail of a refusal."""
    token = bind_tenant(org)
    try:
        found = await route(*args, user=_user(org, email), **kw)
        return 200, found
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


def _body(actions_: list[str] | None = None) -> dict[str, Any]:
    return {"description": "Use this when someone asks for a quote.",
            "instructions": "Read the price list, then fill the template.",
            "actions": [A1, A2] if actions_ is None else actions_}


async def _create(org: str, email: str = ANA, body: dict[str, Any] | None = None,
                  name: str = "Quotes") -> dict[str, Any]:
    payload: dict[str, Any] = {"name": name, "slug": f"quotes-{TAG}"}
    if body is not None:
        payload["body"] = body
    status, got = await _call(org, email, skills.create_skill, payload=payload)
    assert status == 200, got
    return got


async def _every_id_route(org: str, email: str, sid: str) -> list[tuple[int, Any]]:
    return [
        await _call(org, email, skills.get_skill, sid),
        await _call(org, email, skills.get_skill_version, sid, "1"),
        await _call(org, email, skills.add_skill_version, sid, payload={"body": _body()}),
        await _call(org, email, skills.set_skill_state, sid, payload={"state": "archived"}),
    ]


def _row(world: Any, sid: str) -> tuple[Any, ...]:
    """The skill and its version count, read as the superuser."""
    with world.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT organization_id::text, owner_email, state, visibility, current_version, "
            "(SELECT count(*) FROM studio_skill_versions v WHERE v.skill_id = s.id) "
            "FROM studio_skills s WHERE s.id = CAST(:id AS uuid)"), {"id": sid}).first()
    return tuple(row) if row else ()


def _count(world: Any) -> int:
    with world.admin_engine.connect() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM studio_skills WHERE owner_email LIKE :t"),
            {"t": _LIKE}).scalar_one())


def _seed_workflow(world: Any, org: str) -> str:
    wid = str(uuid.uuid4())
    with world.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO workflows (id, name, owner_email, status, organization_id) "
            "VALUES (:id, :n, :o, 'published', :org)"),
            {"id": wid, "n": f"Flow {TAG}", "o": ANA, "org": org})
    return wid


# ── a. The org wall ────────────────────────────────────────────────────────


def test_r8_org_b_gets_404_on_org_a_skill_on_every_route(world) -> None:
    a, b = world.org_a, world.org_b

    async def go() -> tuple[str, list[list[tuple[int, Any]]], list[Any]]:
        sid = (await _create(a, body=_body()))["skill"]["id"]
        # The same email in org B, and another member of org B.
        answers = [await _every_id_route(b, email, sid) for email in (ANA, BEN)]
        lists = [(await _call(b, email, skills.list_skills))[1]["skills"]
                 for email in (ANA, BEN)]
        return sid, answers, lists

    sid, answers, lists = _run(world, go)
    for per_member in answers:
        assert per_member == [(404, "Not found")] * 4
    assert lists == [[], []]
    # Nothing of org A moved: still a draft with one version.
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", 1, 1)


def test_r8_org_a_still_reads_its_own_skill(world) -> None:
    """The control of the wall test: the same calls in org A succeed."""
    a = world.org_a

    async def go() -> tuple[str, list[int], list[str]]:
        sid = (await _create(a, body=_body()))["skill"]["id"]
        statuses = [s for s, _ in await _every_id_route(a, ANA, sid)]
        listed = [s["id"] for s in (await _call(a, ANA, skills.list_skills))[1]["skills"]]
        return sid, statuses, listed

    sid, statuses, listed = _run(world, go)
    assert statuses == [200, 200, 200, 200]
    assert sid in listed
    assert _row(world, sid) == (world.org_a, ANA, "archived", "private", 2, 2)


def test_r8_a_body_that_names_org_b_stays_in_org_a(world) -> None:
    a, b = world.org_a, world.org_b

    async def go() -> str:
        status, got = await _call(a, ANA, skills.create_skill, payload={
            "name": "Quotes", "slug": f"named-{TAG}", "organization_id": b,
            "owner_email": BEN, "visibility": "org", "body": _body()})
        assert status == 200, got
        return got["skill"]["id"]

    sid = _run(world, go)
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", 1, 1)


# ── b. The member wall ─────────────────────────────────────────────────────


def test_r8_member_2_gets_404_on_member_1_skill(world) -> None:
    a = world.org_a

    async def go() -> tuple[str, list[tuple[int, Any]], list[str]]:
        sid = (await _create(a, body=_body()))["skill"]["id"]
        answers = await _every_id_route(a, BEN, sid)
        listed = [s["id"] for s in (await _call(a, BEN, skills.list_skills))[1]["skills"]]
        return sid, answers, listed

    sid, answers, listed = _run(world, go)
    assert answers == [(404, "Not found")] * 4
    assert sid not in listed
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", 1, 1)


def test_r8_the_slug_is_unique_for_each_member(world) -> None:
    a, b = world.org_a, world.org_b

    async def go() -> list[tuple[int, Any]]:
        payload = {"name": "Quotes", "slug": f"quotes-{TAG}"}
        return [
            await _call(a, ANA, skills.create_skill, payload=payload),
            await _call(a, ANA, skills.create_skill, payload=payload),
            await _call(a, BEN, skills.create_skill, payload=payload),
            await _call(b, ANA, skills.create_skill, payload=payload),
        ]

    got = _run(world, go)
    assert [s for s, _ in got] == [200, 409, 200, 200]
    assert got[1][1] == "You already have a skill with this name. Choose another name."
    assert TAG not in got[1][1]


# ── c. Two writers ─────────────────────────────────────────────────────────


def test_r8_two_new_versions_at_once_get_1_and_2(world) -> None:
    a = world.org_a

    async def go() -> tuple[str, list[tuple[int, Any]]]:
        sid = (await _create(a))["skill"]["id"]
        got = await asyncio.gather(*(
            _call(a, ANA, skills.add_skill_version, sid, payload={"body": _body([action])})
            for action in (A1, A2)))
        return sid, list(got)

    sid, got = _run(world, go)
    assert [s for s, _ in got] == [200, 200]
    assert sorted(v["version"]["version"] for _, v in got) == [1, 2]
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", 2, 2)


# ── d. The catalog check reads the bound org ───────────────────────────────


def test_r8_an_unknown_action_writes_nothing(world) -> None:
    a = world.org_a

    async def go() -> tuple[int, Any]:
        return await _call(a, ANA, skills.create_skill, payload={
            "name": "Quotes", "slug": f"unknown-{TAG}",
            "body": _body([A1, "crm.no_such_op"])})

    status, detail = _run(world, go)
    assert status == 422
    assert detail.startswith("$.actions[1]:") and "crm.no_such_op" in detail
    assert _count(world) == 0


def test_r8_a_workflow_of_another_org_is_not_an_action(world) -> None:
    a, b = world.org_a, world.org_b
    mine, theirs = _seed_workflow(world, a), _seed_workflow(world, b)

    async def go() -> list[tuple[int, Any]]:
        return [
            await _call(a, ANA, skills.create_skill, payload={
                "name": "Theirs", "slug": f"theirs-{TAG}",
                "body": _body([f"workflow:{theirs}"])}),
            await _call(a, ANA, skills.create_skill, payload={
                "name": "Mine", "slug": f"mine-{TAG}",
                "body": _body([f"workflow:{mine}"])}),
        ]

    (s1, d1), (s2, _) = _run(world, go)
    assert s1 == 422 and d1.startswith("$.actions[0]:")
    assert s2 == 200
    assert _count(world) == 1


# ── e. The states ──────────────────────────────────────────────────────────


def test_r8_a_publish_with_no_version_is_409(world) -> None:
    a = world.org_a

    async def go() -> tuple[str, tuple[int, Any]]:
        sid = (await _create(a))["skill"]["id"]
        return sid, await _call(a, ANA, skills.set_skill_state, sid,
                                payload={"state": "published"})

    sid, got = _run(world, go)
    assert got == (409, "Add a version first")
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", None, 0)


def test_r8_a_new_version_of_a_published_skill_returns_it_to_draft(world) -> None:
    a = world.org_a

    async def go() -> tuple[str, list[Any]]:
        sid = (await _create(a, body=_body()))["skill"]["id"]
        published = await _call(a, ANA, skills.set_skill_state, sid,
                                payload={"state": "published"})
        added = await _call(a, ANA, skills.add_skill_version, sid,
                            payload={"body": _body([A2])})
        read = await _call(a, ANA, skills.get_skill, sid)
        return sid, [published, added, read]

    sid, (published, added, read) = _run(world, go)
    assert published[0] == 200 and published[1]["skill"]["state"] == "published"
    assert added[0] == 200 and added[1]["skill"]["state"] == "draft"
    assert added[1]["version"]["version"] == 2
    assert read[1]["skill"]["state"] == "draft"
    assert read[1]["version"]["body"]["actions"] == [A2]
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", 2, 2)


# ── f. Two moves at once ───────────────────────────────────────────────────


def test_r8_two_moves_at_once_give_one_200_and_one_409(world, monkeypatch) -> None:
    """A paused skill gets an archive and a publish at once. The archive moves
    first, and it holds the row until the publish has read the row, or for one
    second. With the row lock, the publish read waits for the archive to
    commit, reads ``archived`` and gets 409. Without the lock, the publish
    reads ``paused``, and its UPDATE writes ``published`` over the archive."""
    a = world.org_a
    real_get, real_set = store.get_skill, store.set_state

    async def go() -> tuple[str, tuple[int, Any], tuple[int, Any]]:
        sid = (await _create(a, body=_body()))["skill"]["id"]
        for state in ("published", "paused"):
            status, got = await _call(a, ANA, skills.set_skill_state, sid,
                                      payload={"state": state})
            assert status == 200, got
        archive_holds = asyncio.Event()
        read_starts = asyncio.Event()
        read_ends = asyncio.Event()

        def _in_publish() -> bool:
            task = asyncio.current_task()
            return task is not None and task.get_name() == "publish"

        async def get_skill(db: Any, member: str, skill_id: str, **kw: Any) -> Any:
            if _in_publish():
                read_starts.set()
            found = await real_get(db, member, skill_id, **kw)
            if _in_publish():
                read_ends.set()
            return found

        async def set_state(db: Any, member: str, skill_id: str, state: str) -> bool:
            moved = await real_set(db, member, skill_id, state)
            if state == "archived":
                archive_holds.set()
                # Hold the row until the publish has read it. With the lock,
                # that read waits for this commit, so stop after one second.
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(read_starts.wait(), timeout=10)
                    await asyncio.wait_for(read_ends.wait(), timeout=1)
            return moved

        monkeypatch.setattr(store, "get_skill", get_skill)
        monkeypatch.setattr(store, "set_state", set_state)

        async def publish() -> tuple[int, Any]:
            await archive_holds.wait()
            return await _call(a, ANA, skills.set_skill_state, sid,
                               payload={"state": "published"})

        archived, published = await asyncio.gather(
            asyncio.create_task(_call(a, ANA, skills.set_skill_state, sid,
                                      payload={"state": "archived"}), name="archive"),
            asyncio.create_task(publish(), name="publish"))
        return sid, archived, published

    sid, archived, published = _run(world, go)
    assert archived[0] == 200 and archived[1]["skill"]["state"] == "archived"
    assert published == (409, "The skill is archived. It cannot move to published.")
    # The skill ends in a state that the table allows from paused.
    assert _row(world, sid) == (world.org_a, ANA, "archived", "private", 1, 1)
    assert "archived" in skills.TRANSITIONS["paused"]


# ── g. Text that Postgres refuses ──────────────────────────────────────────

#: The bad texts of the review. Each value holds the suite tag, so a test can
#: prove that the refusal does not echo it.
_BAD_TEXT = {
    "slug_final_newline": ("slug", f"quotes-{TAG}\n"),
    "name_nul": ("name", f"Quotes {TAG}\x00"),
    "description_nul": ("description", f"Prices {TAG}\x00 and terms"),
    "name_lone_surrogate": ("name", f"Quotes {TAG} \ud83d"),
    "description_lone_surrogate": ("description", f"Half {TAG} \ud83d of a pair"),
}


@pytest.mark.parametrize(("field", "value"), list(_BAD_TEXT.values()), ids=list(_BAD_TEXT))
def test_r8_text_that_postgres_refuses_is_422_and_writes_nothing(world, field, value) -> None:
    """Python's ``$`` matches before a final newline, and Postgres refuses a
    NUL and a lone surrogate. The store refuses each first. So the route
    answers 422, and no DBAPIError gives a 500 with the value in its log."""
    a = world.org_a

    async def go() -> tuple[int, Any]:
        payload: dict[str, Any] = {"name": "Quotes", "slug": f"text-{TAG}",
                                   "description": "", "body": _body()}
        payload[field] = value
        return await _call(a, ANA, skills.create_skill, payload=payload)

    status, detail = _run(world, go)
    assert status == 422, detail
    assert TAG not in detail
    assert not any(ch in detail for ch in ("\x00", "\ud83d", "\n"))
    assert _count(world) == 0


# ── h. Hidden characters (WS-STU F1b) ──────────────────────────────────────

_ZWSP, _TAG_A = chr(0x200B), chr(0xE0041)


def _hidden(path: str, at: int, ch: str) -> str:
    return (f"{path}: This text holds a hidden character at position {at} "
            f"(U+{ord(ch):04X}). Remove it.")


def test_r8_a_hidden_character_is_422_on_create_and_writes_nothing(world) -> None:
    """The store refuses a hidden character in the body and in the name. The
    route answers 422 with the sentence of the store, never 500, and the
    detail does not echo the text."""
    a = world.org_a

    async def go() -> list[tuple[int, Any]]:
        return [
            await _call(a, ANA, skills.create_skill, payload={
                "name": "Quotes", "slug": f"hidden-{TAG}",
                "body": {**_body(), "instructions": f"Read {TAG}" + _ZWSP}}),
            await _call(a, ANA, skills.create_skill, payload={
                "name": f"Quotes {TAG}" + _TAG_A, "slug": f"hidden-{TAG}"}),
        ]

    body_answer, name_answer = _run(world, go)
    assert body_answer == (422, _hidden("body.instructions", 14, _ZWSP))
    assert name_answer == (422, _hidden("name", 16, _TAG_A))
    assert TAG not in body_answer[1] and TAG not in name_answer[1]
    assert _count(world) == 0


def test_r8_a_publish_of_a_stored_hidden_character_is_422(world) -> None:
    """A store before F1b could keep a hidden character. The superuser writes
    such a version, because a version cannot be updated. Then a publish
    answers 422 and the skill stays a draft. A clean version still stops at a
    hidden name, and a clean name publishes."""
    a = world.org_a
    bad = {**_body(), "instructions": "Read" + _TAG_A + " the list."}

    async def make() -> str:
        return str((await _create(a))["skill"]["id"])

    sid = _run(world, make)
    with world.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO studio_skill_versions "
            "(organization_id, skill_id, version, body, content_hash, created_by) "
            "VALUES (CAST(:org AS uuid), CAST(:sid AS uuid), 1, CAST(:body AS jsonb), "
            ":hash, :by)"),
            {"org": a, "sid": sid, "body": json.dumps(bad, ensure_ascii=False),
             "hash": store.content_hash(bad), "by": ANA})
        c.execute(text("UPDATE studio_skills SET current_version = 1 "
                       "WHERE id = CAST(:sid AS uuid)"), {"sid": sid})

    async def first() -> tuple[tuple[int, Any], tuple[int, Any]]:
        refused = await _call(a, ANA, skills.set_skill_state, sid,
                              payload={"state": "published"})
        added = await _call(a, ANA, skills.add_skill_version, sid, payload={"body": _body()})
        return refused, added

    async def move() -> tuple[int, Any]:
        return await _call(a, ANA, skills.set_skill_state, sid,
                           payload={"state": "published"})

    def set_name(name: str) -> None:
        with world.admin_engine.begin() as c:
            c.execute(text("UPDATE studio_skills SET name = :n WHERE id = CAST(:sid AS uuid)"),
                      {"n": name, "sid": sid})

    refused, added = _run(world, first)
    assert refused == (422, _hidden("body.instructions", 5, _TAG_A))
    assert added[0] == 200
    # The body is clean now. A name that an older store kept stops the publish
    # too (review round 1, P3-4).
    set_name("Quotes" + _ZWSP)
    assert _run(world, move) == (422, _hidden("name", 7, _ZWSP))
    assert _row(world, sid)[2] == "draft"
    set_name("Quotes")
    moved = _run(world, move)
    assert moved[0] == 200 and moved[1]["skill"]["state"] == "published"
    assert _row(world, sid) == (world.org_a, ANA, "published", "private", 2, 2)


# ── i. History and one-step undo (STU-F7a) ─────────────────────────────────
#
# **The mutations (R7).**
#
# * F1. In ``skills.undo_skill_version``, drop ``for_update=True`` from the
#   first read. ``test_r8_two_undos_at_once_give_one_201_and_one_409`` goes red.
# * F2. In ``skills.undo_skill_version``, drop the ``_precheck`` call. The
#   store check still refuses a hidden character, so this suite stays green.
#   ``test_an_undo_to_a_refused_version_is_422_and_writes_nothing`` of the
#   hermetic suite goes red (a body with an action that the catalog refuses).
# * F3. In ``skills_store._LIST_VERSIONS_SQL``, drop the owner filter. The
#   route reads the skill first, so a 404 holds, but the SQL fence of the
#   hermetic suite (``_mine`` in the fake) is the only one: advisory.
# * F4. In ``skills.undo_skill_version``, pass the body of the newest version
#   and not of ``N - 1``. ``test_r8_undo_writes_a_new_version_and_changes_no_old_row``
#   goes red.


def _versions(world: Any, sid: str) -> list[tuple[Any, ...]]:
    with world.admin_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT version, body::text, content_hash, created_by "
            "FROM studio_skill_versions WHERE skill_id = CAST(:id AS uuid) "
            "ORDER BY version"), {"id": sid}).all()]


async def _two(a: str) -> str:
    sid = (await _create(a, body=_body([A1])))["skill"]["id"]
    status, got = await _call(a, ANA, skills.add_skill_version, sid,
                              payload={"body": _body([A2])})
    assert status == 200, got
    return sid


def test_r8_a_new_version_with_no_tests_keeps_them_and_an_undo_copies_exactly(world) -> None:
    """F4a. The route carries ``tests`` forward on a real database. An empty
    list clears them. The undo copies the old body exactly."""
    a = world.org_a
    tests = [{"id": "t1", "input": "Quote", "expect": []}]

    async def go() -> str:
        sid = (await _create(a, body={**_body([A1]), "tests": tests}))["skill"]["id"]
        for payload in ({"body": _body([A2])}, {"body": {**_body([A1]), "tests": []}}):
            status, got = await _call(a, ANA, skills.add_skill_version, sid, payload=payload)
            assert status == 200, got
        status, got = await _call(a, ANA, skills.undo_skill_version, sid,
                                  payload={"expected_version": 3})
        assert status == 200, got
        return sid

    sid = _run(world, go)
    bodies = [json.loads(r[1]) for r in _versions(world, sid)]
    assert bodies[1]["tests"] == tests
    assert bodies[2]["tests"] == []
    assert bodies[3] == bodies[1]


def test_r8_undo_writes_a_new_version_and_changes_no_old_row(world) -> None:
    a = world.org_a

    async def make() -> str:
        return await _two(a)

    sid = _run(world, make)
    before = _versions(world, sid)

    async def go() -> list[Any]:
        undo = await _call(a, ANA, skills.undo_skill_version, sid,
                           payload={"expected_version": 2})
        hist = await _call(a, ANA, skills.list_skill_versions, sid)
        return [undo, hist]

    undo, hist = _run(world, go)
    assert undo[0] == 200 and undo[1]["skill"]["current_version"] == 3
    after = _versions(world, sid)
    assert after[:2] == before and len(after) == 3
    assert after[2][1:3] == before[0][1:3] and after[2][3] == ANA
    assert [v["version"] for v in hist[1]["versions"]] == [3, 2, 1]
    assert all(v["created_by"] == ANA and "body" not in v for v in hist[1]["versions"])
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", 3, 3)


def test_r8_a_stale_expected_version_writes_nothing(world) -> None:
    a = world.org_a

    async def go() -> tuple[str, tuple[int, Any]]:
        sid = await _two(a)
        return sid, await _call(a, ANA, skills.undo_skill_version, sid,
                                payload={"expected_version": 1})

    sid, got = _run(world, go)
    assert got == (409, skills.CHANGED)
    assert len(_versions(world, sid)) == 2


def test_r8_two_undos_at_once_give_one_201_and_one_409(world, monkeypatch) -> None:
    """Both undos send ``expected_version`` 2. The first holds the row until
    the second has read it, or for one second. With the row lock, the second
    read waits for the commit, reads version 3 and gets 409. Without the lock,
    both pass and write versions 3 and 4."""
    a = world.org_a
    real_get, real_add = store.get_skill, store.add_version

    async def go() -> tuple[str, list[tuple[int, Any]]]:
        sid = await _two(a)
        first_holds = asyncio.Event()
        second_starts = asyncio.Event()
        second_ends = asyncio.Event()

        def _is(name: str) -> bool:
            task = asyncio.current_task()
            return task is not None and task.get_name() == name

        async def get_skill(db: Any, member: str, skill_id: str, **kw: Any) -> Any:
            if _is("second"):
                second_starts.set()
            found = await real_get(db, member, skill_id, **kw)
            if _is("second"):
                second_ends.set()
            return found

        async def add_version(db: Any, member: str, skill_id: str, body: Any) -> Any:
            stored = await real_add(db, member, skill_id, body)
            if _is("first"):
                first_holds.set()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(second_starts.wait(), timeout=10)
                    await asyncio.wait_for(second_ends.wait(), timeout=1)
            return stored

        monkeypatch.setattr(store, "get_skill", get_skill)
        monkeypatch.setattr(store, "add_version", add_version)

        async def second() -> tuple[int, Any]:
            await first_holds.wait()
            return await _call(a, ANA, skills.undo_skill_version, sid,
                               payload={"expected_version": 2})

        got = await asyncio.gather(
            asyncio.create_task(_call(a, ANA, skills.undo_skill_version, sid,
                                      payload={"expected_version": 2}), name="first"),
            asyncio.create_task(second(), name="second"))
        return sid, list(got)

    sid, got = _run(world, go)
    assert got[0][0] == 200 and got[1] == (409, skills.CHANGED)
    assert [v[0] for v in _versions(world, sid)] == [1, 2, 3]


def test_r8_an_undo_of_a_published_skill_leaves_it_a_draft(world) -> None:
    a = world.org_a

    async def go() -> tuple[str, list[tuple[int, Any]]]:
        sid = await _two(a)
        pub = await _call(a, ANA, skills.set_skill_state, sid, payload={"state": "published"})
        undo = await _call(a, ANA, skills.undo_skill_version, sid,
                           payload={"expected_version": 2})
        return sid, [pub, undo]

    sid, (pub, undo) = _run(world, go)
    assert pub[0] == 200 and undo[0] == 200 and undo[1]["skill"]["state"] == "draft"
    assert _row(world, sid) == (world.org_a, ANA, "draft", "private", 3, 3)


def test_r8_org_b_and_member_2_get_404_on_history_and_undo(world) -> None:
    a, b = world.org_a, world.org_b

    async def go() -> tuple[str, list[tuple[int, Any]]]:
        sid = await _two(a)
        out = []
        for org, email in ((a, BEN), (b, ANA), (b, BEN)):
            out.append(await _call(org, email, skills.list_skill_versions, sid))
            out.append(await _call(org, email, skills.undo_skill_version, sid,
                                   payload={"expected_version": 2}))
        return sid, out

    sid, out = _run(world, go)
    assert out == [(404, "Not found")] * 6
    assert len(_versions(world, sid)) == 2


def test_r8_an_org_outside_the_flag_gets_404(world, monkeypatch) -> None:
    a = world.org_a

    async def make() -> str:
        return await _two(a)

    sid = _run(world, make)
    monkeypatch.setattr(get_settings(), "studio_orgs", world.org_b)

    async def go() -> list[tuple[int, Any]]:
        return [await _call(a, ANA, skills.list_skill_versions, sid),
                await _call(a, ANA, skills.undo_skill_version, sid,
                            payload={"expected_version": 2})]

    assert _run(world, go) == [(404, "Not found")] * 2
    assert len(_versions(world, sid)) == 2


def test_r8_an_undo_to_a_refused_version_is_422_and_writes_nothing(world) -> None:
    """A store before F1b could keep a hidden character. The table owner
    plants it in version 1, with the trigger off for that one statement.
    Then the undo of version 2 is 422."""
    a = world.org_a

    async def make() -> str:
        return await _two(a)

    sid = _run(world, make)
    bad = {**_body([A1]), "instructions": "Read" + _ZWSP + " the list."}
    with world.admin_engine.begin() as c:
        c.execute(text("ALTER TABLE studio_skill_versions DISABLE TRIGGER USER"))
        try:
            c.execute(text("UPDATE studio_skill_versions SET body = CAST(:b AS jsonb) "
                           "WHERE skill_id = CAST(:id AS uuid) AND version = 1"),
                      {"b": json.dumps(bad, ensure_ascii=False), "id": sid})
        finally:
            c.execute(text("ALTER TABLE studio_skill_versions ENABLE TRIGGER USER"))

    async def go() -> tuple[int, Any]:
        return await _call(a, ANA, skills.undo_skill_version, sid,
                           payload={"expected_version": 2})

    status, detail = _run(world, go)
    assert status == 422 and TAG not in str(detail)
    assert len(_versions(world, sid)) == 2
    assert _row(world, sid)[4] == 2


# ── J3c-2. The stop by a holder, and the audit row ─────────────────────────
#
# Spec: ``ai_studio_rows/J3c.md`` decisions 6B and 6C. Code:
# ``skills.set_skill_state`` over ``store.get_skill_to_stop``. Flag:
# ``WORKFLOW_STOP_ORGS``.
#
# Mutations (R7):
#
# * J1. In ``store.get_skill_to_stop``, drop the ``visibility == "org"`` test.
#   ``test_r8_j3c2_a_holder_gets_404_for_a_private_skill_and_cannot_archive``
#   goes red: the holder pauses a private skill.
# * J2. In ``skills.set_skill_state``, drop the ``record_app_audit_in`` call.
#   ``test_r8_j3c2_a_holder_pauses_an_org_skill_for_every_member`` and
#   ``test_r8_j3c2_the_owner_moves_write_one_row_and_a_no_op_none`` go red.
# * J3. In ``skills.set_skill_state``, read ``store.get_skill_to_stop`` with
#   the flag off too. ``test_r8_j3c2_with_the_org_off_the_flag_nothing_changes``
#   goes red.

CAL = f"cal.{TAG}@stuf2a.test"
STOP_RIGHT = "studio:publish"


@pytest.fixture
def stop_world(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "workflow_stop_orgs",
                        f"{world.org_a},{world.org_b}", raising=False)
    yield world
    with world.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_audit WHERE user_email LIKE :t"), {"t": _LIKE})


async def _as(org: str, email: str, grants: list[str], route: Callable[..., Awaitable[Any]],
              *args: Any, **kw: Any) -> tuple[int, Any]:
    """:func:`_call` with the rights *grants* on top of ``feature:studio``."""
    token = bind_tenant(org)
    try:
        user = UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                           access=build_access(["feature:studio", *grants]))
        return 200, await route(*args, user=user, **kw)
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


async def _move(org: str, email: str, sid: str, state: str,
                grants: list[str] | None = None) -> tuple[int, Any]:
    return await _as(org, email, grants or [], skills.set_skill_state, sid,
                     payload={"state": state})


async def _published_skill(org: str) -> str:
    sid = (await _create(org, body=_body()))["skill"]["id"]
    status, got = await _move(org, ANA, sid, "published")
    assert status == 200, got
    return sid


def _share_with_org(world: Any, sid: str) -> None:
    """Make the skill ``org``, as an approved share of version 1 makes it."""
    with world.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE studio_skills SET visibility = 'org', shared_version = 1, "
            "share_state = 'approved', share_version = 1, share_requested_by = owner_email, "
            "share_requested_at = now(), share_decided_by = 'admin@stuf2a.test', "
            "share_decided_at = now() WHERE id = CAST(:id AS uuid)"), {"id": sid})


async def _loads(org: str, member: str, sid: str) -> bool:
    token = bind_tenant(org)
    try:
        async with skills._tenant_session() as db:
            return sid in [s.id for s in await store.list_loadable(db, member)]
    finally:
        release_tenant(token)


def _audit_of(world: Any, sid: str) -> list[tuple[Any, ...]]:
    with world.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, kind, user_email, detail->>'op', "
            "detail->>'subject', app_version FROM app_audit "
            "WHERE app_id = CAST(:id AS uuid) ORDER BY id"), {"id": sid}).all()
    return [tuple(r) for r in rows]


def test_r8_j3c2_a_holder_pauses_an_org_skill_for_every_member(stop_world) -> None:
    world = stop_world
    a = world.org_a

    async def go() -> dict[str, Any]:
        sid = await _published_skill(a)
        _share_with_org(world, sid)
        out: dict[str, Any] = {"sid": sid}
        out["before"] = [await _loads(a, m, sid) for m in (ANA, CAL)]
        out["pause"] = await _move(a, BEN, sid, "paused", [STOP_RIGHT])
        out["paused"] = [await _loads(a, m, sid) for m in (ANA, BEN, CAL)]
        out["resume"] = await _move(a, BEN, sid, "published", [STOP_RIGHT])
        out["after"] = [await _loads(a, m, sid) for m in (ANA, CAL)]
        return out

    got = _run(world, go)
    sid = got["sid"]
    assert got["before"] == [True, True]
    assert got["pause"][0] == 200 and got["pause"][1]["skill"]["state"] == "paused"
    assert got["paused"] == [False, False, False]
    assert got["resume"][0] == 200 and got["resume"][1]["skill"]["state"] == "published"
    assert got["after"] == [True, True]
    assert _row(world, sid)[:3] == (a, ANA, "published")
    assert _audit_of(world, sid) == [
        (a, "action", BEN, "skill.pause", "skill", 1),
        (a, "action", BEN, "skill.resume", "skill", 1),
    ]


def test_r8_j3c2_a_holder_gets_404_for_a_private_skill_and_cannot_archive(stop_world) -> None:
    world = stop_world
    a = world.org_a

    async def go() -> dict[str, Any]:
        private = await _published_skill(a)
        return {"private": private,
                "pause": await _move(a, BEN, private, "paused", [STOP_RIGHT])}

    got = _run(world, go)
    assert got["pause"] == (404, "Not found")
    assert _row(world, got["private"])[2] == "published"

    # An org skill: the holder cannot archive it, and cannot send it to draft.
    async def go2() -> dict[str, Any]:
        sid = got["private"]
        _share_with_org(world, sid)
        return {"archive": await _move(a, BEN, sid, "archived", [STOP_RIGHT])}

    got2 = _run(world, go2)
    assert got2["archive"] == (403, skills.OWNER_ONLY)
    assert _row(world, got["private"])[2] == "published"

    # A group skill of another member is 404 too.
    with world.admin_engine.begin() as c:
        c.execute(text("UPDATE studio_skills SET visibility = 'private', shared_version = NULL "
                       "WHERE id = CAST(:id AS uuid)"), {"id": got["private"]})
        grouped = c.execute(text(
            "UPDATE studio_skills SET visibility = 'group' WHERE id = CAST(:id AS uuid)"),
            {"id": got["private"]}).rowcount

    async def go3() -> tuple[int, Any]:
        return await _move(a, BEN, got["private"], "paused", [STOP_RIGHT])

    assert grouped == 1
    assert _run(world, go3) == (404, "Not found")
    assert _row(world, got["private"])[2] == "published"
    assert _audit_of(world, got["private"]) == []


def test_r8_j3c2_a_member_without_the_right_gets_404(stop_world) -> None:
    world = stop_world
    a = world.org_a

    async def go() -> tuple[str, tuple[int, Any]]:
        sid = await _published_skill(a)
        _share_with_org(world, sid)
        return sid, await _move(a, BEN, sid, "paused")

    sid, got = _run(world, go)
    assert got == (404, "Not found")
    assert _row(world, sid)[2] == "published"
    assert _audit_of(world, sid) == []


def test_r8_j3c2_the_owner_moves_write_one_row_and_a_no_op_none(stop_world) -> None:
    world = stop_world
    a = world.org_a

    async def go() -> tuple[str, list[int]]:
        sid = await _published_skill(a)  # draft to published: no row
        statuses = [(await _move(a, ANA, sid, s))[0]
                    for s in ("paused", "paused", "published", "published")]
        return sid, statuses

    sid, statuses = _run(world, go)
    assert statuses == [200, 200, 200, 200]
    assert _audit_of(world, sid) == [
        (a, "action", ANA, "skill.pause", "skill", 1),
        (a, "action", ANA, "skill.resume", "skill", 1),
    ]


def test_r8_j3c2_with_the_org_off_the_flag_nothing_changes(stop_world, monkeypatch) -> None:
    world = stop_world
    a = world.org_a
    monkeypatch.setattr(get_settings(), "workflow_stop_orgs", "", raising=False)

    async def go() -> dict[str, Any]:
        sid = await _published_skill(a)
        _share_with_org(world, sid)
        return {"sid": sid,
                "holder": await _move(a, BEN, sid, "paused", [STOP_RIGHT]),
                "owner": await _move(a, ANA, sid, "paused")}

    got = _run(world, go)
    assert got["holder"] == (404, "Not found")
    assert got["owner"][0] == 200
    assert _row(world, got["sid"])[2] == "paused"
    assert _audit_of(world, got["sid"]) == []


def test_r8_j3c2_a_failed_audit_insert_rolls_the_pause_back(stop_world, monkeypatch) -> None:
    """A kind that the CHECK of migration 114 refuses fails the insert for
    real, in the session of the move."""
    from gateway.routes.apps import _common

    world = stop_world
    a = world.org_a

    async def refused(db: Any, **kw: Any) -> None:
        await _common.record_app_audit_in(db, **{**kw, "kind": "not-a-kind"})

    async def make() -> str:
        sid = await _published_skill(a)
        _share_with_org(world, sid)
        return sid

    sid = _run(world, make)
    monkeypatch.setattr(skills, "record_app_audit_in", refused)

    async def go() -> tuple[int, Any]:
        return await _move(a, BEN, sid, "paused", [STOP_RIGHT])

    with pytest.raises(Exception) as exc:
        _run(world, go)
    assert not isinstance(exc.value, HTTPException)
    assert _row(world, sid)[2] == "published"
    assert _audit_of(world, sid) == []


def test_r8_j3c2_org_b_gets_404_for_a_skill_of_org_a(stop_world) -> None:
    world = stop_world
    a, b = world.org_a, world.org_b

    async def go() -> tuple[str, list[tuple[int, Any]]]:
        sid = await _published_skill(a)
        _share_with_org(world, sid)
        answers = [await _move(b, BEN, sid, "paused", [STOP_RIGHT]),
                   await _move(b, ANA, sid, "paused", [STOP_RIGHT])]
        # Org A pauses it, then org B tries the resume.
        assert (await _move(a, ANA, sid, "paused"))[0] == 200
        answers.append(await _move(b, BEN, sid, "published", [STOP_RIGHT]))
        return sid, answers

    sid, answers = _run(world, go)
    assert answers == [(404, "Not found")] * 3
    assert _row(world, sid)[2] == "paused"
    assert [r[3] for r in _audit_of(world, sid)] == ["skill.pause"]
