"""WS-STU F10b-1: the owner's app skill loads in the owner's chat (R8).

Spec: ``project-docs/specs/ai_studio_rows/F10.md``, the section F10b-1 and its
fence. Code: ``gateway/studio/packages_store.list_app_skills``,
``acb_skills/skill_packs.build_app`` and ``pack_needs``, and
``orchestrator/_tool_injection._turn_with_skills`` and ``_apply_tool_packs``,
which read through them. The hermetic half is in ``test_skill_packs.py``.

The store runs on a phase-4 promoted scratch database, as the non-privileged
app role, so FORCE RLS binds. Two organizations, two members.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_package_skill_packs_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**The fence (F10.md, F10b-1).**

1. The owner's turn that names the app loads its pack and ``studio-more``. The
   run holds exactly the four record tools: no other tool of ``studio-more``
   and no tool of the ``studio`` core (``_drop_studio_more_unless_core``).
2. A second member of the same org gets no pack, and a direct record call with
   that package id gets a 404. ``PACKAGE_HOST_ORGS`` is off (row point 8).
3. A paused package, an archived package and a package with no live version
   give no pack. The draft never gives a skill.
4. An org outside ``STUDIO_APP_SKILLS_ORGS`` gives no pack.
5. A skill with a hidden character loads with the character stripped, and a
   skill with ``{{`` fails to load.
6. A builder turn still holds the four record tools. The golden files of the
   pack choice do not move (``tool_search_off.json``, ``studio_split_matrix.json``).
7. After an app turn that ran a record tool, ``studio-more`` stays sticky
   without its parent. The next turn with no word of the app holds it with no
   core and no app pack, until the decay of ``tool_packs.DECAY_TURNS`` turns.
   That turn has no app skill, so it binds all 13 tools of ``studio-more``, as
   a load of the loader on main does. This blocks the flip, not the dark merge.

**The mutations (R7).** Commit before each, and restore with git after. Each
result below was run on 2026-11-30.

* M1. ``packages_store._APP_SKILLS_SQL``: drop ``AND a.owner_email = :m``.
  ``test_r8_a_second_member_gets_no_pack_and_a_direct_call_is_404`` goes red.
* M2. ``_APP_SKILLS_SQL``: drop ``AND a.paused_at IS NULL``.
  ``test_r8_a_paused_an_archived_and_an_unpublished_package_give_no_pack``
  goes red.
* M3. ``_APP_SKILLS_SQL``: drop ``AND a.status <> 'archived'``. The same test
  goes red.
* M4. ``_APP_SKILLS_SQL``: read the draft, ``a.manifest``, in place of
  ``v.manifest``. The same test goes red: the draft name and skill load.
* The org filter. Each table of the read has FORCE RLS, so a drop of the
  ``organization_id`` filter alone stays green. Both walls hold the org, as in
  ``test_skill_packs_r8.py`` (M3 there).

**The fence of F10b-3 (F10.md, F10b-3).** The chat of an install viewer, on the
world of ``test_studio_package_viewer_r8.py``, with ``STUDIO_APP_SKILLS_ORGS``,
``PACKAGE_HOST_ORGS`` and ``STUDIO_APP_SKILL_VIEWER_ORGS`` on for org A. Owen
owns each app, Ana and Ben are in ``ops``, and Cat is in ``eng``.

a. A viewer of an approved org install, whose skill names ``object:claim.list``
   and ``object:claim.create``, gets the app pack and ``studio-more``. The run
   holds ``studio_record_list`` and no other ``studio_`` tool.
b. A ``pending`` version, a share by name and a group install with an ``auto``
   version give no pack.
c. The owner's turn loads one pack for that app, by the owner path.
d. A name with a new line, or longer than 120 characters, gives no pack, and
   the other apps still load.
e. A skill whose actions are all writes gives no pack.
f. With any one of the three flags off, a viewer gets no pack.
g. The goldens of the pack choice do not move: a builder turn with the three
   flags on holds the 23 Studio tools (and ``test_tool_search_off.py``,
   ``test_studio_split_matrix.py``).

Pin 7 (a viewer without ``feature:studio``) and pin 12 (two apps with one
name) have a case each too.

**The mutations of F10b-3 (R7).** Each result below was run on 2026-12-01.

* V1. ``viewer.skill_rows``: drop the ``org_install_approved`` test. Case b
  goes red (1 failed).
* V2. ``_tool_injection._drop_pack_unless_studio``: drop
  ``_keep_viewer_reads`` from the chain. Case a goes red.
* V3. ``_tool_injection._viewer_app_skill_rows``: drop the call of
  ``check_viewer_name``. Case d goes red.
* V4. ``viewer.skill_rows``: drop the ``owns`` test. Case c goes red: the
  owner's app comes twice, and the apply gives None.
* V5. ``tool_packs.note_used``: drop the ``_viewer_turn_studio_pack`` check.
  The two sticky cases of F10b-3 go red (2 failed). With the assert of turn 1
  taken out, turn 2 holds the sticky ``studio-more``.
* V6. ``viewer.app_skills``: read ``package_install`` raw in place of
  ``resolve.visible_installs``. The reader case goes red: the paused, the
  archived, the expired and the removed installs, and the paused and the
  archived apps, load. FORCE RLS still hides the install of org B, and
  ``org_install_approved`` still refuses the private install, so those two
  cases do not go red alone.

* V7. ``_tool_injection._named_by_description``: pass every app, the viewer
  rows too, to ``_app_descriptions``. The description case goes red: Owen's
  stuffed description ties with Ana's own skill, so no pack loads (review
  finding 1).

**The sticky turn after a viewer turn (verifier finding 1, 2026-12-01).** A
viewer turn makes no pack of the Studio owner sticky
(``tool_packs._viewer_turn_studio_pack``). So the next turn, which names no
app, holds no Studio write tool. An owner turn still makes ``studio-more``
sticky, as in case 7.
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
import dataclasses
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_skills import skill_packs as sp
from acb_skills import tool_packs as tp
from acb_auth import UserContext
from fastapi import HTTPException
from fastapi import Request as _HttpRequest
from gateway.studio import objects_store, packages_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_studio_package_viewer_r8 as vr
from tests.unit._native_maf_harness import load_agent_module
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_action_door_r8 import _Request, _user
from tests.unit.test_studio_package_viewer_r8 import world as _viewer_world  # noqa: F401

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@stuf10b.test"
BEN = f"ben.{TAG}@stuf10b.test"
_LIKE = f"%.{TAG}@stuf10b.test"
STUDIO = "studio-builder"
STUDIO_DIR = "apps/agents/agent-studio-builder"
_ZWSP = chr(0x200B)
#: The four record tools, in the order of ``studio-more``.
RECORD_TOOLS = ("studio_record_list", "studio_record_create", "studio_record_update",
                "studio_record_delete")
_FIELDS: list[dict[str, Any]] = [{"key": "title", "type": "text"},
                                 {"key": "amount", "type": "money"}]
_SKILL: dict[str, Any] = {
    "description": "Use for expense claims: file one or find one.",
    "instructions": "Ask for the title and the amount first.",
    "actions": ["object:claim.list", "object:claim.create", "object:claim.update",
                "object:claim.delete"],
}


def _manifest(mid: str, name: str, **skill: Any) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": name, "purpose": "Track expense claims.",
        "objects": [{"name": "claim", "fields": copy.deepcopy(_FIELDS)}],
        "actions": [
            {"id": "find", "uses": "object:claim.list"},
            {"id": "add", "uses": "object:claim.create"},
            {"id": "change", "uses": "object:claim.update"},
            {"id": "remove", "uses": "object:claim.delete"},
        ],
        "skill": {**copy.deepcopy(_SKILL), **skill},
    }


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


def _go(world: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(world.p.app_url)):
            return await fn()
    return asyncio.run(go())


@contextlib.contextmanager
def _tenant(org: str) -> Iterator[None]:
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


async def _make(org: str, member: str, name: str, *, publish: bool = True,
                **skill: Any) -> str:
    """A package of *member* in *org*, published once unless *publish* is
    False. Its object is defined, so the door can list it."""
    mid = f"{name.lower().replace(' ', '-')}-{TAG}"
    async with tenant_session(org) as db:
        made = await packages_store.create_package(db, member, _manifest(mid, name, **skill), author=packages_store.NO_HISTORY)
        if publish:
            assert await packages_store.publish_version(db, member, made.id, "v1", catalog={})
        await objects_store.define_object(db, member, package_id=made.id, name="claim",
                                          fields=_FIELDS)
    return made.id


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    """The real switches of the read: ``STUDIO_ORGS`` for each org, and
    ``STUDIO_APP_SKILLS_ORGS`` for org A. ``PACKAGE_HOST_ORGS`` is off (row
    point 8). The member check, the approval store and the held answer are
    stubs, because ``test_tool_packs_registry.py`` holds them."""

    p = promoted
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_app_skills_orgs", p.org_a, raising=False)
    monkeypatch.setattr(settings, "package_host_orgs", "", raising=False)
    _chat_stubs(monkeypatch)
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_audit WHERE user_email LIKE :t"), {"t": _LIKE})
        c.execute(text(
            "DELETE FROM studio_objects WHERE package_id IN "
            "(SELECT id FROM apps WHERE owner_email LIKE :t)"), {"t": _LIKE})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE})


def _chat_stubs(monkeypatch: Any, features: frozenset[str] = frozenset({"studio", "chat"}),
                ) -> None:
    """The stubs of a chat turn of both worlds: the member check (*features*),
    the approval store, the held answer, the base count and the real Studio
    owner module."""
    from orchestrator import _tool_injection as ti
    from orchestrator import in_app_path as iap

    async def _features() -> frozenset[str]:
        return features

    async def _clear(_owner: str, _ctx: Any) -> bool:
        return False

    monkeypatch.setattr(iap, "member_features", _features)
    monkeypatch.setattr(ti, "_studio_requests_open", lambda: True)
    monkeypatch.setattr(ti, "_pack_held", _clear)
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _name: frozenset())
    monkeypatch.setattr(ti, "_pack_base_count", lambda *_a, **_k: 40)
    monkeypatch.setattr(ti, "_pack_base_names", lambda *_a, **_k: set())
    monkeypatch.setitem(ti._PACK_OWNER_MODULES, STUDIO, load_agent_module(STUDIO_DIR))


def _as(monkeypatch: Any, member: str) -> None:
    from orchestrator import executor as ex

    monkeypatch.setattr(ex, "_verified_run_member", lambda: member)


def _turn(org: str, member: str, words: str, surface: str = "") -> tp.PackTurn:
    return tp.PackTurn(org, f"chat-f10b-{TAG}", tp._member_part(member), 1, (), words, True,
                       surface=surface)


def _skills(world: Any, monkeypatch: Any, org: str, member: str, words: str) -> list[Any]:
    """The skill packs that ``_turn_with_skills`` gives for one turn."""
    from orchestrator import _tool_injection as ti

    _as(monkeypatch, member)

    async def go() -> Any:
        with _tenant(org):
            return await ti._turn_with_skills(_turn(org, member, words))

    return list(_go(world, go).skills)


def _apply(world: Any, monkeypatch: Any, org: str, member: str, words: str,
           surface: str = "", turn: tp.PackTurn | None = None) -> tuple[Any, list[str], str]:
    """One turn through the real ``_apply_tool_packs``, with the real owner
    module and its filters, and production's ``TOOL_PACKS`` line (``studio``
    and its follow packs). Gives the apply, the tool names of the run and the
    persona."""
    from orchestrator import _tool_injection as ti

    _as(monkeypatch, member)
    agent = SimpleNamespace(default_options={"tools": [], "instructions": "BASE"})

    async def go() -> Any:
        with _tenant(org):
            return await ti._apply_tool_packs(
                [agent], turn or _turn(org, member, words, surface),
                {"session_id": f"chat-f10b-{TAG}"},
                allowed=tp.with_followers({"studio"}), agent_name="orchestrator",
                tool_scope=None, agent_config=None, bullets={})

    applied = _go(world, go)
    names = [ti._tool_name(t) for t in agent.default_options["tools"]]
    return applied, names, str(agent.default_options["instructions"])


async def _door(org: str, member: str, pid: str, action: str,
                payload: Any = None) -> tuple[int, Any]:
    from gateway.routes.studio import invoke

    token = bind_tenant(org)
    try:
        found = await invoke.invoke_action(pid, action, request=_Request(payload),
                                           user=_user(org, member))
        return 200, found
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


# ── 1. The owner's turn loads the pack and the four record tools ───────────


def test_r8_the_owners_turn_loads_the_pack_and_only_the_record_tools(world, monkeypatch) -> None:
    """Case 1. Ana's turn that names her live app loads its pack through the
    real apply. The pack brings ``studio-more`` with the layer "skill", so the
    run holds exactly the four record tools: no other tool of ``studio-more``
    and no tool of the ``studio`` core pack. The persona holds the package id
    and the objects of the live manifest. Mutation: remove the filter
    ``_drop_studio_more_unless_core`` from the Studio chain -> the nine other
    tools join -> red. Mutation: let ``pack_needs`` bring the core ``studio``
    pack -> a builder tool joins -> red. Mutation: drop the record rule of
    ``pack_needs`` -> no record tool -> ``tool_absent`` -> red."""
    from acb_skills import skill_families as sf

    pid = _go(world, lambda: _make(world.a, ANA, "Expense claims"))
    applied, names, persona = _apply(world, monkeypatch, world.a, ANA, "show my Expense claims")
    assert applied is not None
    assert [s.slug for s in applied.skills] == [sp.app_slug(pid)]
    assert applied.record.slugs == ("studio-more",) == (sp.RECORD_PACK,)
    assert not set(sf.SKILL_FAMILIES["studio"]["tools"]) & set(names)
    assert tuple(n for n in names if n.startswith("studio_")) == RECORD_TOOLS
    assert f"Package id: {pid}." in persona
    assert "Objects and their field keys: claim (title, amount)." in persona
    assert "Ask for the title and the amount first." in persona


# ── 2. Another member of the org ────────────────────────────────────────────


def test_r8_a_second_member_gets_no_pack_and_a_direct_call_is_404(world, monkeypatch) -> None:
    """Case 2, with ``PACKAGE_HOST_ORGS`` off. Ben's turn that names Ana's app
    gets no pack, and a direct record call of Ben with that package id gets a
    404 from the door. Ana's own call runs, so the wall is the owner.
    Mutation M1 of the header -> Ben gets Ana's pack -> red."""
    pid = _go(world, lambda: _make(world.a, ANA, "Expense claims"))
    assert _skills(world, monkeypatch, world.a, BEN, "show the Expense claims") == []
    applied, names, _persona = _apply(world, monkeypatch, world.a, BEN, "show the Expense claims")
    assert not any(n.startswith("studio_") for n in names)
    assert applied is None or applied.skills == ()
    ben = _go(world, lambda: _door(world.a, BEN, pid, "find", {}))
    assert ben[0] == 404, ben
    ana = _go(world, lambda: _door(world.a, ANA, pid, "find", {}))
    assert ana[0] == 200, ana
    # Non-vacuity: Ana's own turn loads the pack.
    assert [s.slug for s in _skills(world, monkeypatch, world.a, ANA, "show the Expense claims")] \
        == [sp.app_slug(pid)]


# ── 3. Paused, archived, no live version, and the draft ────────────────────


def test_r8_a_paused_an_archived_and_an_unpublished_package_give_no_pack(
    world, monkeypatch,
) -> None:
    """Case 3, and row point 7. A paused package, an archived package and a
    package with no live version give no pack. The draft never gives a skill:
    a change of the draft after the publish keeps the name and the skill of
    version 1. Mutations M2, M3 and M4 of the header -> red."""
    async def seed() -> dict[str, str]:
        ids = {
            "live": await _make(world.a, ANA, "Travel claims"),
            "paused": await _make(world.a, ANA, "Paused claims"),
            "archived": await _make(world.a, ANA, "Archived claims"),
            "draft": await _make(world.a, ANA, "Draft claims", publish=False),
        }
        async with tenant_session(world.a) as db:
            assert await packages_store.pause_package(db, ANA, ids["paused"]) is not None
            pkg = await packages_store.get_package(db, ANA, ids["live"])
            assert pkg is not None
            changed = copy.deepcopy(pkg.manifest)
            changed["name"] = "Renamed claims"
            changed["skill"]["instructions"] = "The draft text must never load."
            await packages_store.update_manifest(db, ANA, ids["live"], changed, author=packages_store.NO_HISTORY)
        return ids

    ids = _go(world, seed)
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE apps SET status = 'archived' WHERE id = CAST(:i AS uuid)"),
                  {"i": ids["archived"]})
    none = _skills(world, monkeypatch, world.a, ANA,
                   "show the Paused claims, the Archived claims and the Draft claims")
    assert none == []
    assert _skills(world, monkeypatch, world.a, ANA, "show the Renamed claims") == []
    live = _skills(world, monkeypatch, world.a, ANA, "show the Travel claims")
    assert [s.slug for s in live] == [sp.app_slug(ids["live"])]
    assert live[0].version == 1 and live[0].name == "Travel claims"
    assert "Ask for the title and the amount first." in live[0].rules
    assert "The draft text must never load." not in live[0].rules


# ── 4. The switch of the org ────────────────────────────────────────────────


def test_r8_an_org_outside_the_switch_gives_no_pack(world, monkeypatch) -> None:
    """Case 4, with the real ``STUDIO_APP_SKILLS_ORGS``. Org B holds a live app
    of a member with Ana's email, and the switch names org A only, so org B
    gets no pack. Org A's turn that names org B's app gets none either. With
    the switch on for org B, org B loads its own pack. Mutation: drop the
    switch check of ``_turn_with_skills`` -> org B gets its pack -> red."""
    pid_b = _go(world, lambda: _make(world.b, ANA, "Fleet claims"))
    assert _skills(world, monkeypatch, world.b, ANA, "show the Fleet claims") == []
    assert _skills(world, monkeypatch, world.a, ANA, "show the Fleet claims") == []
    monkeypatch.setattr(get_settings(), "studio_app_skills_orgs", f"{world.a},{world.b}",
                        raising=False)
    got = _skills(world, monkeypatch, world.b, ANA, "show the Fleet claims")
    assert [s.slug for s in got] == [sp.app_slug(pid_b)], "non-vacuity: the switch opens it"
    assert _skills(world, monkeypatch, world.a, ANA, "show the Fleet claims") == []


# ── 5. The strip and the refusal ────────────────────────────────────────────


def test_r8_a_hidden_character_is_stripped_and_a_variable_fails_the_load(
    world, monkeypatch,
) -> None:
    """Case 5. The validator of a manifest takes both texts, so the live
    version holds them. The load strips a character that no person sees, and
    a skill with ``{{`` fails to load with ``unresolved_variable``. Mutation:
    build the app pack outside ``skill_packs.build`` -> the hidden character
    stays, and the variable loads -> red."""
    from orchestrator import _tool_injection as ti

    async def seed() -> tuple[str, str]:
        hidden = await _make(world.a, ANA, "Hidden claims",
                             instructions=f"Ask{_ZWSP} for the title first.")
        variable = await _make(world.a, ANA, "Variable claims",
                               instructions="Ask for {{title}} first.")
        return hidden, variable

    hidden, variable = _go(world, seed)
    lines: list[tuple[str, dict[str, Any]]] = []
    real = ti._log.info
    monkeypatch.setattr(ti._log, "info",
                        lambda event, **kw: (lines.append((event, kw)), real(event, **kw)))
    got = _skills(world, monkeypatch, world.a, ANA, "use the Hidden claims and the Variable claims")
    assert [s.slug for s in got] == [sp.app_slug(hidden)]
    assert _ZWSP not in got[0].rules and "Ask for the title first." in got[0].rules
    refused = [kw for event, kw in lines if event == "executor.skill_refused"]
    assert refused == [{"skill": sp.app_skill_id(variable), "version": 1,
                        "reason": "unresolved_variable"}]


# ── 6. A builder turn ───────────────────────────────────────────────────────


def test_r8_a_builder_turn_still_holds_the_four_record_tools(world, monkeypatch) -> None:
    """Case 6. A turn on the Studio surface loads the two Studio packs by the
    surface, as on main, so it holds the 23 Studio tools, the four record tools
    among them. ``studio-more`` is held already, so a named app pack takes the
    third place with no pack of its own (row point 5). Mutation: drop the
    ``studio`` test of ``_drop_studio_more_unless_core`` -> the builder turn
    loses nine tools -> red. Mutation: drop ``studio-more`` from FOLLOWS, or
    its surface -> no record tool -> red."""
    pid = _go(world, lambda: _make(world.a, ANA, "Expense claims"))
    applied, names, _persona = _apply(world, monkeypatch, world.a, ANA,
                                      "make the form blue for the Expense claims",
                                      surface="studio")
    assert applied is not None
    assert applied.record.slugs == ("studio", "studio-more")
    studio = [n for n in names if n.startswith("studio_")]
    assert set(RECORD_TOOLS) <= set(studio) and len(studio) == 23
    assert [s.slug for s in applied.skills] == [sp.app_slug(pid)]


# ── 7. The sticky state after an app turn ────────────────────────────────────


def test_r8_studio_more_stays_sticky_without_its_parent_after_an_app_turn(
    world, monkeypatch,
) -> None:
    """Case 7, pinned for the flip of ``STUDIO_APP_SKILLS_ORGS``. A record tool
    ran in the app turn, so ``note_used`` makes ``studio-more`` sticky. The next
    turn names no app and no Studio word. It still holds ``studio-more`` with
    the layer "sticky", with no core and no app pack, until the decay. That
    turn has no app skill, so ``_drop_studio_more_unless_core`` does not fire,
    and the turn binds all 13 tools of ``studio-more``, as a load on main does.
    So a chat with record text then holds ``studio_skill_save`` and the pause.
    This BLOCKS THE FLIP, not the dark merge (``F10.md``, "Before the flip").
    Mutation: drop condition (c) of the filter -> the turn binds 4 tools ->
    red. Mutation: write no sticky state for a pack that a skill brought ->
    the next turn holds no pack -> red."""
    from acb_skills import skill_families as sf

    from tests.unit._egress_mark_store import install_memory_mark_store

    install_memory_mark_store(monkeypatch)
    _go(world, lambda: _make(world.a, ANA, "Expense claims"))
    session = f"chat-f10b-sticky-{TAG}"

    async def first() -> tp.PackTurn:
        return await tp.begin_turn(world.a, session, ANA, "show my Expense claims")

    turn1 = _go(world, first)
    applied, _names, _persona = _apply(world, monkeypatch, world.a, ANA, "",
                                       turn=turn1)
    assert applied is not None and applied.record.slugs == ("studio-more",)
    ctx = {tp.PACKS_KEY: applied.record}

    async def note() -> bool:
        return await tp.note_used("studio-more", ctx)

    assert _go(world, note) is True, "a record tool of the app pack ran"

    async def second() -> tp.PackTurn:
        return await tp.begin_turn(world.a, session, ANA, "thanks, that is all")

    turn2 = _go(world, second)
    assert [e.slug for e in turn2.sticky] == ["studio-more"]
    applied2, names2, _persona2 = _apply(world, monkeypatch, world.a, ANA, "", turn=turn2)
    assert applied2 is not None and applied2.record.slugs == ("studio-more",)
    assert applied2.skills == ()
    assert not set(sf.SKILL_FAMILIES["studio"]["tools"]) & set(names2)
    assert {n for n in names2 if n.startswith("studio_")} == set(
        sf.SKILL_FAMILIES["studio-more"]["tools"])
    assert tp.DECAY_TURNS == 8


# ── F10b-3: the chat of an install viewer ───────────────────────────────────

#: A skill that names a read and a write of the object ``claim``.
_READ_AND_WRITE = ["object:claim.list", "object:claim.create"]


@pytest.fixture
def vworld(_viewer_world, monkeypatch):  # noqa: F811
    """The world of ``test_studio_package_viewer_r8.py`` (Owen owns, Ana and
    Ben in ``ops``, Cat in ``eng``, ``PACKAGE_HOST_ORGS`` on), with the
    three flags of the viewer half on for org A and the stubs of a chat
    turn. Each app here takes an id of that world, so its teardown removes
    it."""
    settings = get_settings()
    w = _viewer_world
    monkeypatch.setattr(settings, "studio_app_skills_orgs", w.a, raising=False)
    monkeypatch.setattr(settings, "studio_app_skill_viewer_orgs", w.a, raising=False)
    _chat_stubs(monkeypatch)
    return w


async def _shared(w: Any, name: str, *, scope: str = "org", review: str = "approved",
                  actions: list[str] | None = None, **skill: Any) -> str:
    """An app of Owen with a skill, published once and installed at version 1
    at *scope* (``org``, ``group`` for ``ops``, or ``share`` for a private
    install that Owen shares with Ana by name). The admin then sets the
    review status of version 1 to *review*. Each key of *skill* replaces that
    key of the skill."""
    from gateway.package_host import store

    owen = vr.OWEN.lower()
    manifest = _manifest(vr._mid(), name, **{"actions": list(actions or _READ_AND_WRITE),
                                              **skill})
    async with tenant_session(w.a) as db:
        made = await packages_store.create_package(db, vr.OWEN, manifest, author=packages_store.NO_HISTORY)
        assert await packages_store.publish_version(db, vr.OWEN, made.id, "v1", catalog={})
        await objects_store.define_object(db, vr.OWEN, package_id=made.id, name="claim",
                                          fields=_FIELDS)
        subject, kind = {"org": ("org", "org"), "group": (vr.OPS, "group"),
                         "share": (owen, "private")}[scope]
        await store.install(db, app_id=made.id, version=1, scope_subject=subject,
                            scope_kind=kind, installed_by=owen, ends_at=None, contributions=())
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET review_status = :r "
                       "WHERE app_id = CAST(:i AS uuid) AND version = 1"),
                  {"r": review, "i": made.id})
        if scope == "share":
            c.execute(text("INSERT INTO app_grants (app_id, subject, granted_by, "
                           "organization_id) VALUES (CAST(:a AS uuid), :s, :by, "
                           "CAST(:o AS uuid))"),
                      {"a": made.id, "s": vr.ANA_LOW, "by": owen, "o": w.a})
    return made.id


def _rename(w: Any, pid: str, name: str) -> None:
    """Write *name* into the manifest of version 1, as the admin. The
    validator of a draft does not bound the name, so another member can
    publish any name (F10.md, "Before the flip" item 7)."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET manifest = jsonb_set(manifest, '{name}', "
                       "to_jsonb(CAST(:n AS text))) WHERE app_id = CAST(:i AS uuid) "
                       "AND version = 1"), {"n": name, "i": pid})


def _seen_by(w: Any, member: str) -> dict[str, tuple[str, str | None]]:
    """The scope and the review status of each install that *member* sees."""
    from gateway.package_host import resolve

    async def go() -> Any:
        async with tenant_session(w.a) as db:
            return await resolve.visible_installs(db, viewer=member)

    return {r.app_id: (r.scope_kind, r.review_status) for r in _go(w, go)}


def test_r8_f10b3_a_viewer_of_an_approved_org_install_holds_the_record_read_only(
    vworld, monkeypatch,
) -> None:
    """Case a. Ana sees Owen's approved org install. Her turn loads the app
    pack and ``studio-more``, and the run holds ``studio_record_list`` and no
    other ``studio_`` tool. The persona holds the fixed line of a viewer.
    Mutation V2 of the header -> the run holds four record tools -> red."""
    w = vworld
    pid = _go(w, lambda: _shared(w, "Shared claims"))
    applied, names, persona = _apply(w, monkeypatch, w.a, vr.ANA, "show the Shared claims")
    assert applied is not None
    assert [s.slug for s in applied.skills] == [sp.app_slug(pid)]
    assert applied.skills[0].tools == ("studio_record_list",)
    assert applied.record.slugs == (sp.RECORD_PACK,)
    assert tuple(n for n in names if n.startswith("studio_")) == ("studio_record_list",)
    assert sp.VIEWER_RULES_LINE in persona and f"Package id: {pid}." in persona


def test_r8_f10b3_a_pending_version_a_share_and_a_group_install_give_no_pack(
    vworld, monkeypatch,
) -> None:
    """Case b. Ana sees each of three installs (the read of the sidebar shows
    them), and none is an org install of an approved version, so none gives a
    pack. The same app gives its pack once the admin approves its version.
    Mutation V1 of the header -> each one loads -> red."""
    w = vworld

    async def seed() -> dict[str, str]:
        return {"pending": await _shared(w, "Pending claims", review="pending"),
                "share": await _shared(w, "Named claims", scope="share"),
                "group": await _shared(w, "Group claims", scope="group", review="auto")}

    ids = _go(w, seed)
    seen = _seen_by(w, vr.ANA)
    assert seen[ids["pending"]] == ("org", "pending")
    assert seen[ids["share"]] == ("private", "approved")
    assert seen[ids["group"]] == ("group", "auto")
    words = "show the Pending claims, the Named claims and the Group claims"
    assert _skills(w, monkeypatch, w.a, vr.ANA, words) == []
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET review_status = 'approved' "
                       "WHERE app_id = CAST(:i AS uuid)"), {"i": ids["pending"]})
    got = _skills(w, monkeypatch, w.a, vr.ANA, words)
    assert [s.slug for s in got] == [sp.app_slug(ids["pending"])], "non-vacuity"


def test_r8_f10b3_the_owner_loads_one_pack_by_the_owner_path(vworld, monkeypatch) -> None:
    """Case c. Owen owns the app and sees its approved org install too. His
    turn loads ONE pack for the app, by the owner path: the four record tools
    and no line of a viewer. Mutation V4 of the header -> the app reads as an
    owner app and as a viewer app, and the apply binds no pack -> red."""
    w = vworld
    pid = _go(w, lambda: _shared(w, "Owner claims"))
    applied, names, persona = _apply(w, monkeypatch, w.a, vr.OWEN, "show the Owner claims")
    assert applied is not None
    assert [s.slug for s in applied.skills] == [sp.app_slug(pid)]
    assert set(applied.skills[0].tools) == {"studio_record_list", "studio_record_create"}
    assert sp.VIEWER_RULES_LINE not in persona
    assert tuple(n for n in names if n.startswith("studio_")) == RECORD_TOOLS


def test_r8_f10b3_a_bad_name_gives_no_pack_and_the_other_apps_load(vworld, monkeypatch) -> None:
    """Case d. One installed name holds a new line, and one is longer than 120
    characters. Neither gives a pack, and the third app loads. Mutation V3 of
    the header -> the bad names load -> red."""
    from orchestrator import _tool_injection as ti

    w = vworld
    long_name = "Long claims " + "x" * 120

    async def seed() -> dict[str, str]:
        return {"line": await _shared(w, "Line claims"),
                "long": await _shared(w, "Long claims"),
                "good": await _shared(w, "Good claims")}

    ids = _go(w, seed)
    _rename(w, ids["line"], "Line\nclaims")
    _rename(w, ids["long"], long_name)
    lines: list[tuple[str, dict[str, Any]]] = []
    real = ti._log.info
    monkeypatch.setattr(ti._log, "info",
                        lambda event, **kw: (lines.append((event, kw)), real(event, **kw)))
    got = _skills(w, monkeypatch, w.a, vr.ANA,
                  f"show the Line claims, the {long_name} and the Good claims")
    assert [s.slug for s in got] == [sp.app_slug(ids["good"])]
    skipped = {kw["package"]: kw["error_type"] for event, kw in lines
               if event == "studio.app_skill.skipped"}
    assert skipped == {ids["line"]: "AppNameRefused", ids["long"]: "AppNameRefused"}


def test_r8_f10b3_a_skill_of_writes_only_gives_no_pack(vworld, monkeypatch) -> None:
    """Case e. The skill names a create and a delete only, so the viewer
    filter leaves no action, and the turn gives no pack. Mutation: keep the
    skill with no actions -> a pack loads -> red."""
    w = vworld
    _go(w, lambda: _shared(w, "Write claims",
                           actions=["object:claim.create", "object:claim.delete"]))
    assert _skills(w, monkeypatch, w.a, vr.ANA, "show the Write claims") == []


def test_r8_f10b3_with_any_one_flag_off_a_viewer_gets_no_pack(vworld, monkeypatch) -> None:
    """Case f. Each of the three flags of the viewer half is needed. Mutation:
    drop the ``package_host_allowed`` test of ``_app_skill_viewer_open`` ->
    the host row loads -> red."""
    w = vworld
    pid = _go(w, lambda: _shared(w, "Flag claims"))
    settings = get_settings()
    for flag in ("studio_app_skills_orgs", "package_host_orgs", "studio_app_skill_viewer_orgs"):
        before = getattr(settings, flag)
        monkeypatch.setattr(settings, flag, "", raising=False)
        assert _skills(w, monkeypatch, w.a, vr.ANA, "show the Flag claims") == [], flag
        monkeypatch.setattr(settings, flag, before, raising=False)
    got = _skills(w, monkeypatch, w.a, vr.ANA, "show the Flag claims")
    assert [s.slug for s in got] == [sp.app_slug(pid)], "non-vacuity: all three on"


def test_r8_f10b3_a_builder_turn_does_not_move(vworld, monkeypatch) -> None:
    """Case g. With the three flags on, a turn on the Studio surface holds the
    two Studio packs and the 23 Studio tools, as on main. The golden files run
    in their own suites. Mutation: let the viewer filter fire with the core ->
    one Studio tool -> red."""
    w = vworld
    _go(w, lambda: _shared(w, "Builder claims"))
    applied, names, _persona = _apply(w, monkeypatch, w.a, vr.ANA,
                                      "make the form blue for the Builder claims",
                                      surface="studio")
    assert applied is not None and applied.record.slugs == ("studio", "studio-more")
    assert len([n for n in names if n.startswith("studio_")]) == 23


def test_r8_f10b3_a_viewer_without_studio_gets_no_pack(vworld, monkeypatch) -> None:
    """Pin 7. A member without ``feature:studio`` gets no pack, also with the
    three flags on. Mutation: drop ``_studio_member_open`` from the read ->
    a pack -> red."""
    w = vworld
    _go(w, lambda: _shared(w, "Plain claims"))
    _chat_stubs(monkeypatch, features=frozenset({"chat"}))
    assert _skills(w, monkeypatch, w.a, vr.ANA, "show the Plain claims") == []


def test_r8_f10b3_two_apps_with_one_name_both_stay(vworld, monkeypatch) -> None:
    """Pin 12. Two shared apps with one name both load, and the package id in
    the rules tells them apart. Mutation: key the named apps on the name ->
    one pack -> red."""
    w = vworld

    async def seed() -> list[str]:
        return [await _shared(w, "Twin claims"), await _shared(w, "Twin claims")]

    ids = _go(w, seed)
    got = _skills(w, monkeypatch, w.a, vr.ANA, "show the Twin claims")
    assert sorted(s.slug for s in got) == sorted(sp.app_slug(i) for i in ids)
    assert all(f"Package id: {i}." in s.rules for i, s in zip(
        sorted(ids), sorted(got, key=lambda s: s.slug), strict=True))


async def _own(w: Any, member: str, name: str, **skill: Any) -> str:
    """An app of *member* in org A with the skill of :data:`_READ_AND_WRITE`,
    published once. Each key of *skill* replaces that key of the skill. It
    takes an id of the viewer world, so its teardown removes it."""
    manifest = _manifest(vr._mid(), name, **{"actions": list(_READ_AND_WRITE), **skill})
    async with tenant_session(w.a) as db:
        made = await packages_store.create_package(db, member, manifest, author=packages_store.NO_HISTORY)
        assert await packages_store.publish_version(db, member, made.id, "v1", catalog={})
        await objects_store.define_object(db, member, package_id=made.id, name="claim",
                                          fields=_FIELDS)
    return made.id


def _studio_writes(names: list[str]) -> set[str]:
    """The tools of *names* that are Studio tools and not the viewer read."""
    return {n for n in names if n.startswith("studio_")} - set(sp.VIEWER_TOOLS)


def _begin(w: Any, session: str, member: str, words: str) -> tp.PackTurn:
    async def go() -> tp.PackTurn:
        return await tp.begin_turn(w.a, session, member, words)
    return _go(w, go)


def _note(w: Any, applied: Any) -> bool:
    """``note_used`` of ``studio-more`` with the run binding of *applied*
    (``PackApply.context``), as a record tool or a load of the turn calls it."""
    async def go() -> bool:
        return await tp.note_used(sp.RECORD_PACK, applied.context())
    return _go(w, go)


def test_r8_f10b3_a_viewer_turn_leaves_no_sticky_write_tool(vworld, monkeypatch) -> None:
    """The sticky turn after a viewer turn (verifier finding 1, 2026-12-01).
    Turn 1 names the viewer app, holds the list tool only, and runs it. Turn 2
    names no app. It holds no sticky ``studio-more`` and no Studio write tool.
    ``note_used`` reads the viewer mark of the run binding
    (``tool_packs._viewer_turn_studio_pack``), so a record tool and a load of
    the viewer turn write no sticky state. Mutation: drop that check from
    ``note_used`` -> turn 2 holds the 13 tools of ``studio-more`` -> red."""
    from tests.unit._egress_mark_store import install_memory_mark_store

    w = vworld
    install_memory_mark_store(monkeypatch)
    _go(w, lambda: _shared(w, "Sticky claims"))
    session = f"chat-f10b3-sticky-{TAG}"
    turn1 = _begin(w, session, vr.ANA, "show the Sticky claims")
    applied, names, _persona = _apply(w, monkeypatch, w.a, vr.ANA, "", turn=turn1)
    assert applied is not None and applied.app_viewer is True
    assert applied.context().get(sp.VIEWER_TURN_KEY) is True
    assert tuple(n for n in names if n.startswith("studio_")) == ("studio_record_list",)
    assert _note(w, applied) is False, "a viewer turn writes no sticky state"
    turn2 = _begin(w, session, vr.ANA, "thanks, that is all")
    assert [e.slug for e in turn2.sticky] == []
    _applied2, names2, _persona2 = _apply(w, monkeypatch, w.a, vr.ANA, "", turn=turn2)
    assert _studio_writes(names2) == set()


def test_r8_f10b3_an_owner_and_viewer_keeps_the_owner_sticky_only(vworld, monkeypatch) -> None:
    """Ana owns one app and sees Owen's approved org install of another. Her
    viewer turn writes no sticky state, and the next turn holds no Studio
    write tool. Her owner turn then makes ``studio-more`` sticky, as on the
    F10b-1 path (case 7), so the owner path does not change. Mutation: drop
    the viewer check of ``note_used`` -> turn 2 holds the write tools -> red.
    Mutation: make every turn skip the sticky write -> turn 4 holds no pack ->
    red."""
    from acb_skills import skill_families as sf

    from tests.unit._egress_mark_store import install_memory_mark_store

    w = vworld
    install_memory_mark_store(monkeypatch)
    _go(w, lambda: _shared(w, "Viewed claims"))
    _go(w, lambda: _own(w, vr.ANA, "Own claims"))
    session = f"chat-f10b3-mixed-{TAG}"
    turn1 = _begin(w, session, vr.ANA, "show the Viewed claims")
    applied, names, _persona = _apply(w, monkeypatch, w.a, vr.ANA, "", turn=turn1)
    assert applied is not None and applied.app_viewer is True
    assert _studio_writes(names) == set()
    assert _note(w, applied) is False
    turn2 = _begin(w, session, vr.ANA, "thanks, that is all")
    assert [e.slug for e in turn2.sticky] == []
    _applied2, names2, _persona2 = _apply(w, monkeypatch, w.a, vr.ANA, "", turn=turn2)
    assert _studio_writes(names2) == set()
    turn3 = _begin(w, session, vr.ANA, "show the Own claims")
    applied3, names3, _persona3 = _apply(w, monkeypatch, w.a, vr.ANA, "", turn=turn3)
    assert applied3 is not None and applied3.app_viewer is False
    assert sp.VIEWER_TURN_KEY not in applied3.context()
    assert tuple(n for n in names3 if n.startswith("studio_")) == RECORD_TOOLS
    assert _note(w, applied3) is True, "the owner path writes the sticky state"
    turn4 = _begin(w, session, vr.ANA, "thanks, that is all")
    assert [e.slug for e in turn4.sticky] == ["studio-more"]
    _applied4, names4, _persona4 = _apply(w, monkeypatch, w.a, vr.ANA, "", turn=turn4)
    assert {n for n in names4 if n.startswith("studio_")} == set(
        sf.SKILL_FAMILIES["studio-more"]["tools"])


def test_r8_f10b3_the_reader_keeps_the_rules_of_visible_installs(vworld, monkeypatch) -> None:
    """``viewer.app_skills`` reads through ``resolve.visible_installs``
    (verifier finding 2, 2026-12-01). Each install below is an approved org
    install that the read must still refuse: a paused install, an archived
    install, an expired install (``ends_at``), a removed install, a paused
    app, an archived app, a private install of Ben, and an approved org
    install of org B. Only the control app loads. A viewer that is not an
    address reads nothing. Mutation: read ``package_install`` raw in
    ``app_skills`` in place of ``visible_installs`` -> a refused install loads
    -> red."""
    from gateway.package_host import viewer

    w = vworld

    async def seed() -> dict[str, str]:
        names = ("paused", "archived", "expired", "removed", "app_paused", "app_archived",
                 "private", "control")
        return {k: await _shared(w, f"Rule {k.replace('_', ' ')} claims") for k in names}

    ids = _go(w, seed)
    install_sql = {
        "paused": "UPDATE package_install SET state = 'paused'",
        "archived": "UPDATE package_install SET state = 'archived', archived_at = now()",
        "expired": "UPDATE package_install SET ends_at = now() - interval '1 minute'",
        "removed": "DELETE FROM package_install",
        "private": ("UPDATE package_install SET scope_kind = 'private', scope_subject = :ben,"
                    " installed_by = :ben"),
    }
    app_sql = {
        "app_paused": "UPDATE apps SET paused_at = now()",
        "app_archived": "UPDATE apps SET status = 'archived'",
    }
    with w.p.admin_engine.begin() as c:
        for key, sql in install_sql.items():
            c.execute(text(f"{sql} WHERE app_id = CAST(:i AS uuid)"),
                      {"i": ids[key], "ben": vr.BEN.lower()})
        for key, sql in app_sql.items():
            c.execute(text(f"{sql} WHERE id = CAST(:i AS uuid)"), {"i": ids[key]})

    async def org_b() -> str:
        """An approved org install of org B, owned by Zed."""
        from gateway.package_host import store

        manifest = _manifest(vr._mid(), "Rule org b claims", actions=list(_READ_AND_WRITE))
        async with tenant_session(w.b) as db:
            made = await packages_store.create_package(db, vr.ZED, manifest, author=packages_store.NO_HISTORY)
            assert await packages_store.publish_version(db, vr.ZED, made.id, "v1", catalog={})
            await store.install(db, app_id=made.id, version=1, scope_subject="org",
                                scope_kind="org", installed_by=vr.ZED.lower(), ends_at=None,
                                contributions=())
        return made.id

    ids["org_b"] = _go(w, org_b)
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_versions SET review_status = 'approved' "
                       "WHERE app_id = CAST(:i AS uuid)"), {"i": ids["org_b"]})

    async def read(member: str) -> list[str]:
        async with tenant_session(w.a) as db:
            return [s.package_id for s in await viewer.app_skills(db, viewer=member)]

    got = _go(w, lambda: read(vr.ANA))
    assert [i for i in got if i in ids.values()] == [ids["control"]], {
        k: v for k, v in ids.items() if v in got}
    assert _go(w, lambda: read("no-address")) == []
    words = "show the " + ", the ".join(f"Rule {k.replace('_', ' ')} claims" for k in ids)
    loaded = [s.slug for s in _skills(w, monkeypatch, w.a, vr.ANA, words)]
    assert loaded == [sp.app_slug(ids["control"])]


def test_r8_f10b3_a_viewer_description_never_wins_the_description_pass(
    vworld, monkeypatch,
) -> None:
    """Review finding 1, on the real turn path. Ana owns "Spend desk", whose
    description is "file an expense report with receipts". Owen's approved
    org install "Team ledger" has a description stuffed with the same stems.
    Ana's turn names no app. Her own skill loads, and Owen's does not. With
    ``STUDIO_CHAT_TOOLS_ORGS`` on, a turn that names "Team ledger" still loads
    it, with the record read only. Mutation V7 of the header -> a tie -> no
    pack -> red."""
    w = vworld
    monkeypatch.setattr(get_settings(), "studio_chat_tools_orgs", w.a, raising=False)
    words = "file my expense report with these receipts"

    async def seed() -> tuple[str, str]:
        own = await _own(w, vr.ANA, "Spend desk",
                         description="file an expense report with receipts")
        stuffed = await _shared(w, "Team ledger",
                                description="file expense receipts report " * 6)
        return own, stuffed

    own, stuffed = _go(w, seed)
    got = _skills(w, monkeypatch, w.a, vr.ANA, words)
    assert [s.slug for s in got] == [sp.app_slug(own)]
    named = _skills(w, monkeypatch, w.a, vr.ANA, "show the Team ledger")
    assert [s.slug for s in named] == [sp.app_slug(stuffed)]
    assert named[0].tools == ("studio_record_list",)


# ── F10b-2b: a named action of an app in chat ───────────────────────────────
#
# The fence of F10b-2b (F10.md, Done when). On the ``world`` of F10b-1, with
# ``APP_REQUESTS_ORGS`` on, and the chat tools wired to the real Studio router
# and the real request route, as section ap of ``test_studio_action_door_r8.py``.
#
# n1. The owner's turn that names the shipped template ``field_visits`` loads
#     its pack with ``studio_record_create`` and ``studio_record_update``, and
#     no ``action_unserved``. The real read (``list_app_skills``) gives the
#     declared actions, and the persona names ``close_visit`` with its tool.
# n2. A chat call of ``close_visit`` with no data opens a card whose stored
#     data holds ``status=done``. Nothing writes before the approval. After
#     it, a resend with only the request_id writes ``status=done`` once.
# n3. A named action whose ``uses`` is ``object:visit.delete`` opens a card of
#     class C on each ask, and nothing writes before the approval.
# n4. A viewer turn holds no named action: the bare id drops out, and the run
#     holds the list tool only. The owner's turn on the same app maps it.
#
# **The mutations of F10b-2b (R7).** Each result below was run on 2026-12-02.
#
# * N1. ``packages_store._APP_SKILLS_SQL``: read no declared actions (give
#   ``'[]'::jsonb`` in place of the last column). n1 and n4 go red (2 failed):
#   the skill is refused with ``action_unserved``, and the owner turn of n4
#   holds no update tool.
# * N2. ``skill_packs._app_action``: drop the bare-id map. n1 and n4 go red,
#   and 8 hermetic cases of ``test_skill_packs.py`` (section F10b-2b).
# * N3. ``studio_tools._declared_actions``: keep a set-action. 8 cases of
#   ``test_studio_record_writes.py`` go red, among them
#   ``test_a_plain_call_never_runs_a_set_action``.

#: The fields of the object ``visit`` of n2 and n3.
_VISIT_FIELDS: list[dict[str, Any]] = [
    {"key": "site", "type": "text"},
    {"key": "status", "type": "select", "options": ["planned", "done"]},
    {"key": "notes", "type": "text"},
]
_VISIT_DATA = {"site": "Plant 4, Hosur", "status": "planned", "notes": "Bring the kit"}


def _visits_manifest(mid: str) -> dict[str, Any]:
    return {
        "studio": 1, "id": mid, "name": "Site visits", "purpose": "Track site visits.",
        "objects": [{"name": "visit", "fields": copy.deepcopy(_VISIT_FIELDS)}],
        "actions": [
            {"id": "close_visit", "uses": "object:visit.update", "set": {"status": "done"}},
            {"id": "find", "uses": "object:visit.list"},
            {"id": "change", "uses": "object:visit.update"},
            {"id": "drop", "uses": "object:visit.delete"},
        ],
        "skill": {"description": "Use for site visits.", "instructions": "Close on the card.",
                  "actions": ["find", "close_visit", "drop"]},
    }


@pytest.fixture
def nworld(world, monkeypatch):
    """The world of F10b-1 with ``APP_REQUESTS_ORGS`` on, a live package of Ana
    with one ``visit`` record, and the chat tools wired to the real Studio
    router and the real request route."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.studio_access import Viewer
    from acb_skills import studio_tools as st
    from fastapi import FastAPI
    from gateway.routes import agent_requests
    from gateway.routes.studio import router as studio_router

    w = world
    monkeypatch.setattr(get_settings(), "app_requests_orgs", "*", raising=False)
    # The resend by the request_id alone reads the request route.
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True, raising=False)
    mid = f"site-visits-{TAG}-{uuid.uuid4().hex[:6]}"

    async def setup() -> None:
        async with tenant_session(w.a) as db:
            made = await packages_store.create_package(
                db, ANA, _visits_manifest(mid), author=packages_store.NO_HISTORY)
            assert await packages_store.publish_version(db, ANA, made.id, "v1", catalog={})
            obj = await objects_store.define_object(db, ANA, package_id=made.id, name="visit",
                                                    fields=_VISIT_FIELDS)
            assert obj is not None
            rec = await objects_store.create_record(db, ANA, obj.id, dict(_VISIT_DATA),
                                                    package_id=made.id, viewer=Viewer(ANA))
            assert rec is not None
        w.vpkg, w.vobj, w.vrec = made.id, obj.id, rec.id

    _go(w, setup)
    app = FastAPI()
    app.include_router(studio_router)
    app.include_router(agent_requests.router)

    # The names of the annotations are module names: FastAPI reads them.
    async def as_member(request: _HttpRequest) -> UserContext:
        return _user(w.a, request.headers.get("X-User-Email", ""))

    app.dependency_overrides[get_current_user] = as_member
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: ANA)
    w.st = st
    yield w
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs WHERE app = 'studio' "
                       "AND member_email = :a"), {"a": ANA})


def _visit_row(w: Any) -> dict[str, Any] | None:
    import json

    with w.p.admin_engine.connect() as c:
        row = c.execute(text("SELECT data FROM studio_records WHERE id = CAST(:r AS uuid)"),
                        {"r": w.vrec}).first()
    if row is None:
        return None
    return row[0] if isinstance(row[0], dict) else json.loads(row[0])


async def _open(w: Any) -> list[dict[str, Any]]:
    from gateway import app_requests

    async with tenant_session(w.a) as db:
        return (await app_requests.list_open(db, org=w.a, member=ANA)).rows


async def _approve(w: Any, rid: str) -> None:
    from gateway import app_requests

    async with tenant_session(w.a) as db:
        await app_requests.decide(db, org=w.a, member=ANA, request_id=rid,
                                  decision="approve", idempotency_key=uuid.uuid4().hex)


def _bound(w: Any, fn: Any) -> Any:
    """Run ``fn()`` as a chat runs a tool, with the org of the run bound."""
    async def go() -> Any:
        with _tenant(w.a):
            return await fn()
    return _go(w, go)


def test_r8_f10b2b_field_visits_loads_with_the_create_and_the_update_tool(
        world, monkeypatch) -> None:
    """Case n1. The shipped template ``field_visits`` names
    ``object:visit.create`` and the set-action ``close_visit``. Ana's turn
    loads its pack through the real read and the real apply, with no
    ``action_unserved``. Mutations N1 and N2 of the section -> no pack -> red."""
    import json
    from pathlib import Path

    from acb_common import studio_templates

    path = Path(studio_templates.__file__).parent / "field_visits.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["id"] = f"field-visits-{TAG}-{uuid.uuid4().hex[:6]}"

    async def make() -> str:
        async with tenant_session(world.a) as db:
            made = await packages_store.create_package(
                db, ANA, manifest, author=packages_store.NO_HISTORY)
            assert await packages_store.publish_version(db, ANA, made.id, "v1", catalog={})
        return made.id

    pid = _go(world, make)
    rows = _go(world, lambda: _rows_of(world.a, ANA))
    (row,) = [r for r in rows if r.package_id == pid]
    assert ["close_visit", "object:visit.update", True] in row.actions
    assert ["find", "object:visit.list", False] in row.actions
    applied, names, persona = _apply(world, monkeypatch, world.a, ANA, "plan my Field visits")
    assert applied is not None
    assert [s.slug for s in applied.skills] == [sp.app_slug(pid)]
    assert applied.skills[0].tools == ("studio_record_create", "studio_record_update")
    assert {"studio_record_create", "studio_record_update"} <= set(names)
    assert ("close_visit is studio_record_update with action close_visit on the object "
            "visit") in persona


async def _rows_of(org: str, member: str) -> list[Any]:
    async with tenant_session(org) as db:
        return await packages_store.list_app_skills(db, member)


def test_r8_f10b2b_a_chat_call_of_close_visit_opens_a_card_that_holds_status_done(
        nworld) -> None:
    """Case n2. The owner's chat call of ``close_visit`` opens a card whose
    stored data holds ``status=done``, and writes nothing. After the approval,
    the resend with only the request_id writes ``status=done`` once."""
    w = nworld
    st = w.st

    async def go() -> dict[str, Any]:
        got: dict[str, Any] = {}
        got["asked"] = await st.studio_record_update(w.vpkg, "visit", w.vrec,
                                                     action="close_visit")
        got["open"] = await _open(w)
        got["before"] = _visit_row(w)
        rid = got["asked"].get("request_id")
        got["early"] = await st.studio_record_update(request_id=rid)
        await _approve(w, rid)
        got["ran"] = await st.studio_record_update(request_id=rid)
        got["after"] = _visit_row(w)
        return got

    got = _bound(w, go)
    asked = got["asked"]
    assert (asked["saved"], asked["state"]) == (False, "awaiting"), asked
    (row,) = [r for r in got["open"] if r["request_id"] == asked["request_id"]]
    assert row["class"] == "B" and row["subject"] == w.vpkg
    assert row["call"]["path"].endswith("/actions/close_visit")
    assert row["call"]["body"] == {"id": w.vrec, "data": {"status": "done"}}
    assert got["before"] == _VISIT_DATA, "an ask writes nothing"
    assert got["early"]["saved"] is False and got["early"]["code"] == "request_awaiting"
    ran = got["ran"]
    assert (ran["ok"], ran["saved"]) == (True, True), ran
    assert got["after"] == {**_VISIT_DATA, "status": "done"}


def test_r8_f10b2b_a_named_delete_opens_a_card_of_class_c_on_each_ask(nworld) -> None:
    """Case n3. ``drop`` uses ``object:visit.delete``. Its ask opens a card of
    class C, and a repeat of the ask gives the same card. The record stays
    until the approval. A set key in the data of ``close_visit`` gets the
    plain sentence of ``set_conflict`` and opens no card."""
    w = nworld
    st = w.st

    async def go() -> dict[str, Any]:
        got: dict[str, Any] = {}
        got["named"] = await st.studio_record_delete(w.vpkg, "visit", w.vrec, action="drop")
        got["again"] = await st.studio_record_delete(w.vpkg, "visit", w.vrec, action="drop")
        got["clash"] = await st.studio_record_update(
            w.vpkg, "visit", w.vrec, {"status": "planned"}, action="close_visit")
        got["open"] = await _open(w)
        got["row"] = _visit_row(w)
        return got

    got = _bound(w, go)
    named = got["named"]
    assert (named["saved"], named["state"]) == (False, "awaiting"), named
    (row,) = [r for r in got["open"] if r["request_id"] == named["request_id"]]
    assert row["class"] == "C" and row["call"]["path"].endswith("/actions/drop")
    again = got["again"]
    assert (again["saved"], again["request_id"]) == (False, named["request_id"]), again
    assert got["row"] == _VISIT_DATA, "nothing writes before the approval"
    clash = got["clash"]
    assert (clash["saved"], clash["code"]) == (False, "set_conflict"), clash
    assert len(got["open"]) == 1, "the refused ask opens no card"


def test_r8_f10b2b_a_viewer_turn_holds_no_named_action(vworld, monkeypatch) -> None:
    """Case n4. Owen's app names ``object:claim.list`` and the bare id
    ``change`` (a plain update). Ana's viewer turn holds the list tool only,
    and the persona names no action. Owen's own turn maps ``change`` to the
    update tool, so the drop is not vacuous."""
    w = vworld
    pid = _go(w, lambda: _shared(w, "Named claims", actions=["object:claim.list", "change"]))
    applied, names, persona = _apply(w, monkeypatch, w.a, vr.ANA, "show the Named claims")
    assert applied is not None and [s.slug for s in applied.skills] == [sp.app_slug(pid)]
    assert applied.skills[0].tools == ("studio_record_list",)
    assert tuple(n for n in names if n.startswith("studio_")) == ("studio_record_list",)
    assert "Actions of this app" not in persona
    owner, _names, owner_persona = _apply(w, monkeypatch, w.a, vr.OWEN, "show the Named claims")
    assert owner is not None
    assert owner.skills[0].tools == ("studio_record_list", "studio_record_update")
    assert "change is studio_record_update with action change" in owner_persona


# ── SHARE-1c-2b: the pack of a member with a role, and the scope of the turn ─
#
# The fence of part b of ``ai_studio_rows/SHARE-1c-2.md``. Owen owns each shared
# app, and the org install maps the role ``clerk`` to a member. The chat runs the
# real ``_apply_tool_packs`` with the loader, a real MAF agent with a scripted
# model, the real pack tools, the real Studio router and the real request route.
#
# **The mutations (R7).** Each result below was run on 2026-12-30.
#
# * S1. ``_tool_injection._pack_call``: drop the call of ``app_scope_refusal``.
#   Each ``locks`` case goes red.
# * S2. ``tool_packs.app_scope_refusal``: skip it with no viewer mark in the run
#   context. The mixed case and the core case go red.
# * S3. ``app_scope_refusal``: take a ``None`` package id as in scope. The
#   hermetic case of the id forms goes red.
# * S4. ``app_scope_refusal``: bind a call with a ``request_id``. The resend
#   case goes red.
# * S5. ``_tool_injection._viewer_rights``: give each write verb with no role.
#   The role case goes red.
# * S6. ``_app_roles_open``: read no flag. The flag case goes red.
# * S7. ``_viewer_rights`` or ``_own_app_ids``: drop the SAVEPOINT. The fault case goes red.
# * S16. ``_turn_app_rows``: read the message of a card as other words. The resend case goes red.
# * S17. ``_own_app_ids``: give no app. The case of an own app with no skill goes red.
# * S18. ``skill_packs.viewer_line``: name no action id. The case of the named action goes red.

#: The text of the message that an approval card of the chat sends for the member
#: (``workbench/control_plane/src/lib/studio/studioCardState.ts``).
_CARD_SAID = "I approved the change on the card. Request id: {rid}."


@pytest.fixture
def sworld(vworld, monkeypatch):
    """:func:`vworld` with the roles and the requests on for org A."""
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_app_roles_orgs", vworld.a, raising=False)
    monkeypatch.setattr(settings, "app_requests_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "agent_access_enabled", True, raising=False)
    monkeypatch.setattr(settings, "seamless_tools_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_direct_key", vr.DIRECT_KEY, raising=False)
    yield vworld
    vr._drop_cards(vworld)


async def _shared_role(w: Any, name: str, role_map: dict[str, list[str]], *,
                       actions: list[str] | None = None, core: bool = False, update: Any = None,
                       **over: Any) -> str:
    """An app of Owen with the role ``clerk``, published and approved, and installed for the org
    by the real routes. *role_map* maps the role. The clerk never sets ``ref``. Each key of
    *over* replaces that key of the skill. With *core*, the app also reads the deals of the CRM. *update* takes
    the place of the plain update action."""
    from tests.unit._studio_approval import approve_live

    doc = _manifest(vr._mid(), name, **{"actions": list(
        _READ_AND_WRITE if actions is None else actions), **over})
    doc["roles"] = ["clerk"]
    if update is not None:
        doc["actions"] = [update if a["id"] == "change" else a for a in doc["actions"]]
    if core:
        doc["actions"].append({"id": "deals", "uses": "crm.list_deals"})
    doc["objects"][0]["fields"].append({"key": "ref", "type": "text"})
    doc["objects"][0]["access"] = [
        {"role": "clerk", "read": "all", "write": "all", "hide": ["ref"]}]
    status, got = await vr._call("create_package", w.a, vr.OWEN, payload=doc)
    assert status == 200, got
    pid = str(got["package"]["id"])
    status, got = await vr._call("publish", w.a, vr.OWEN, pid, payload={})
    assert status == 200, got
    await approve_live(w.a, vr.OWEN, pid, vr.BEN)
    status, got = await vr._call("install_package", w.a, vr.OWEN, pid, payload={"scope": "org"},
                                 grants=vr.PUBLISHER)
    assert status == 201, got
    status, got = await vr._call("set_install_roles", w.a, vr.OWEN, pid, payload={
        "scope": "org", "role_map": role_map}, grants=vr.PUBLISHER)
    assert status == 200, got
    return pid


class _Said:
    """What one turn of :func:`_chat` gave: the answer of each tool call in order, the tools of
    each request, the apply and the persona."""

    def __init__(self, client: Any, applied: Any, persona: str) -> None:
        from tests.unit.test_unknown_tool_answer import _tool_texts

        self.texts = _tool_texts(client.wire[-1])
        self.tools = [{n for n in names if n.startswith("studio_")} for names in client.tools]
        self.applied, self.persona = applied, persona
        self.context = applied.context() if applied is not None else {}

    def json(self, at: int = -1) -> dict[str, Any]:
        import json

        # A first call that loaded its pack has the rules of the pack after its answer.
        return dict(json.JSONDecoder().raw_decode(self.texts[at])[0])


async def _chat(w: Any, monkeypatch: Any, words: str, calls: list[tuple[str, dict[str, Any]]], *,
                member: str = vr.ANA, surface: str = "", session: str = "chat-share1c2b",
                ) -> _Said:
    """One chat turn of *member* with *words*, whose model makes *calls*, one in each step."""
    from acb_skills.write_artifact import (
        artifact_context_scope,
        bind_artifact_context,
        derive_artifact_context,
    )
    from agent_framework import Agent, Message
    from orchestrator import _tool_injection as ti
    from orchestrator import executor

    from tests.unit.test_unknown_name_first_call import _Batch

    _as(monkeypatch, member)
    vr._tools(w, monkeypatch, member)
    client = _Batch([*([c] for c in calls), "done"])
    agents: list[Any] = [Agent(client=client, name="orchestrator", instructions="BASE", tools=[])]
    with _tenant(w.a):
        turn = dataclasses.replace(await tp.begin_turn(w.a, session, member, words),
                                   surface=surface)
        applied = await ti._apply_tool_packs(
            agents, turn, {"session_id": session, "member": member},
            allowed=tp.with_followers({"studio"}), agent_name="orchestrator", tool_scope=None,
            agent_config=None, bullets={}, offer_loader=True)
        view = executor._unknown_tool_view(agents, step=False)[0]
        with artifact_context_scope():
            bind_artifact_context(run_id=f"r-{uuid.uuid4().hex}", session_id=session,
                                  agent_name="orchestrator", member=member)
            if applied is not None:
                derive_artifact_context(**applied.context())
            await view.run([Message("user", [words])])
    return _Said(client, applied, str(view.default_options["instructions"]))


def _create(pid: str, title: str = "Taxi") -> tuple[str, dict[str, Any]]:
    return "studio_record_create", {"package_id": pid, "object": "claim", "data": {"title": title}}


def _titles(w: Any, pid: str) -> list[str]:
    with w.p.admin_engine.connect() as c:
        return sorted(str(r[0]) for r in c.execute(text(
            "SELECT r.data->>'title' FROM studio_records r JOIN studio_objects o "
            "ON o.id = r.object_id WHERE o.package_id = CAST(:p AS uuid)"), {"p": pid}))


@pytest.fixture
def marks(monkeypatch):
    from tests.unit._egress_mark_store import install_memory_mark_store

    install_memory_mark_store(monkeypatch)


def test_r8_share1c2b_the_role_decides_the_write_tools(sworld, monkeypatch, marks) -> None:
    """Ana is a clerk, and Cat has no role. The skill names a list and a create, so Ana's turn
    holds these two tools and no other Studio tool, also after a load of ``studio-more``. Cat's
    turn holds the list only, with the line of before. The rights are those of the package
    route. A member of org B gets no pack and no rights. Mutation S5 of the section -> red."""
    from gateway.package_host import resolve, viewer

    w = sworld

    async def go() -> dict[str, Any]:
        pid = await _shared_role(w, "Team claims", {"clerk": [vr.ANA_LOW]})
        load = [("load_skill_tools", {"pack": "studio-more"})]
        got = {"pid": pid, "ana": await _chat(w, monkeypatch, "show the Team claims", load),
               "cat": await _chat(w, monkeypatch, "show the Team claims", load, member=vr.CAT)}
        got["route"] = (await vr._call("get_package", w.a, vr.ANA, pid))[1]["package"]["can"]
        async with tenant_session(w.a) as db:
            rows = await resolve.visible_installs(db, viewer=vr.ANA_LOW)
            (row,) = await viewer.app_skills(db, viewer=vr.ANA, rows=rows)
            got["chat"] = await viewer.chat_rights(db, row, viewer=vr.ANA, org=w.a, rows=rows)
            got["old"] = await viewer.chat_rights(
                db, dataclasses.replace(row, version=9), viewer=vr.ANA, org=w.a, rows=rows)
        async with tenant_session(w.b) as db:
            other = await resolve.visible_installs(db, viewer=vr.ZED)
            got["zed"] = (await viewer.app_skills(db, viewer=vr.ZED),
                          await viewer.chat_rights(db, row, viewer=vr.ZED, org=w.b, rows=other))
        return got

    got = _go(w, go)
    ana, cat, pid = got["ana"], got["cat"], got["pid"]
    both = {"studio_record_list", "studio_record_create"}
    assert ana.tools == [both, both], "the load adds no tool"
    assert cat.tools == [{"studio_record_list"}] * 2
    assert "The member may make these changes here: claim (create)." in ana.persona
    assert "the member makes them in the app itself: claim (update, delete)." in ana.persona
    assert "No change can set these keys: claim (ref)." in ana.persona
    assert sp.VIEWER_RULES_LINE not in ana.persona
    assert sp.VIEWER_RULES_LINE in cat.persona and "Another member owns" not in cat.persona
    assert ana.context[sp.APP_SCOPE_KEY] == {pid: frozenset(both)}
    assert cat.context[sp.APP_SCOPE_KEY] == {pid: sp.VIEWER_TOOLS}
    assert got["chat"] == got["route"] and got["route"]["claim"]["closed"] == ["ref"]
    assert got["old"] is None, "another version than the pack holds"
    assert got["zed"] == ([], None)


@pytest.mark.parametrize("load", [True, False], ids=["load", "first_call"])
def test_r8_share1c2b_the_turn_after_the_approval_commits(
        sworld, monkeypatch, marks, load: bool) -> None:
    """Ana asks for a record in the shared app, and the ask saves nothing. She approves the
    card, and the next turn starts with the fixed message of the card, which names no app. That
    turn holds no Studio tool and no sticky pack. The resend commits once, after a load of
    ``studio-more`` or as a first call (``PackAutoload``). Mutation: make the viewer turn
    sticky -> turn 2 holds the tool at its start -> red."""
    w = sworld

    async def go() -> list[Any]:
        pid = await _shared_role(w, "Team claims", {"clerk": [vr.ANA_LOW]})
        first = await _chat(w, monkeypatch, "add a taxi to the Team claims", [_create(pid)])
        asked, before = first.json(), _titles(w, pid)
        rid = asked["request_id"]
        await vr._approve(w, rid)
        resend = ("studio_record_create", {"request_id": rid})
        calls = [*([("load_skill_tools", {"pack": "studio-more"})] if load else []), resend, resend]
        second = await _chat(w, monkeypatch, _CARD_SAID.format(rid=rid), calls)
        return [asked, before, second, _titles(w, pid)]

    asked, before, second, after = _go(w, go)
    assert (asked["saved"], asked["state"], before) == (False, "awaiting", []), asked
    assert "load the pack studio-more with load_skill_tools" in asked["note"]
    assert second.tools[0] == set(), "no sticky pack"
    assert sp.APP_SCOPE_KEY not in second.context
    assert second.json(-2)["saved"] is True, second.texts
    assert second.json()["saved"] is False
    assert after == ["Taxi"], "the approved record, once"


#: The words of a mixed turn whose two skills name no action, so no write tool is there at first.
_BARE = "copy the Own notes to the Bare claims"
#: Each way that the text of a shared app can reach a write tool: the words, the surface, the
#: calls before the ask, and the count of the four asks that reach a tool.
_LOCKS: dict[str, tuple[str, str, list[tuple[str, dict[str, Any]]], int]] = {
    "viewer_turn": ("add a taxi to the Team claims", "", [], 3),
    "viewer_turn_after_a_load_of_the_core": (
        "add a taxi to the Team claims", "", [("load_skill_tools", {"pack": "studio"}),
                                              ("load_skill_tools", {"pack": "studio-more"})], 3),
    "own_app_named": ("copy the Own ledger to the Team claims", "", [], 4),
    "studio_core": ("add a taxi to the Team claims", "studio", [], 4),
    "after_load": (_BARE, "", [("load_skill_tools", {"pack": "studio-more"})], 4),
    "after_find": (_BARE, "", [("find_tools", {"query": "add a record to my studio app"})], 4),
    "first_call": (_BARE, "", [], 4),
}


@pytest.mark.parametrize("case", _LOCKS)
def test_r8_share1c2b_the_scope_locks_each_turn_that_names_a_shared_app(
        sworld, monkeypatch, marks, case: str) -> None:
    """The text of Owen's app tells Mira to write in "Secret pay", another app of Ana that her
    words do not name. Each ask there gets the refusal of the scope and opens no request: the
    plain ask, a PDF, an id in another form and an id that does not read. A turn of Ana that
    names no shared app asks there as before. Mutations S1 and S2 of the section -> red."""
    w = sworld
    words, surface, before, reach = _LOCKS[case]
    if case == "after_find":
        monkeypatch.setattr(get_settings(), "tool_search_orgs", "*", raising=False)

    async def go() -> dict[str, Any]:
        await _shared_role(w, "Team claims", {"clerk": [vr.ANA_LOW]})
        await _shared_role(w, "Bare claims", {"clerk": [vr.ANA_LOW]}, actions=[])
        await _own(w, vr.ANA, "Own ledger")
        await _own(w, vr.ANA, "Own notes", actions=[])
        secret = await _own(w, vr.ANA, "Secret pay")
        calls = [*before, _create(secret), _create(f" {secret.upper()} "), _create("Secret pay"),
                 ("studio_record_update", {"package_id": secret, "object": "claim",
                                           "record_id": str(uuid.uuid4()), "pdf_field": "pdf"})]
        said = await _chat(w, monkeypatch, words, calls, surface=surface)
        cards = vr._cards(w)
        free = await _chat(w, monkeypatch, "add a taxi to my Secret pay", [_create(secret)])
        return {"said": said, "cards": cards, "free": free, "secret": secret}

    got = _go(w, go)
    said = got["said"]
    asks = said.texts[len(before):]
    # A viewer turn holds no update tool, so the PDF call has no tool to run there.
    assert [t.startswith(tp.APP_SCOPE_REFUSED) for t in asks] == [True] * reach + [False] * (
        4 - reach), asks
    if words == _BARE:
        assert "studio_record_create" not in said.tools[0], "non-vacuity: the tool came later"
    elif reach == 3:
        both = {"studio_record_list", "studio_record_create"}
        assert all(t == both for t in said.tools), "no load widens a viewer turn"
    assert got["cards"] == 0 and _titles(w, got["secret"]) == []
    # Non-vacuity: with no shared app named, the same ask opens a card.
    assert got["free"].json()["state"] == "awaiting", got["free"].texts
    assert sp.APP_SCOPE_KEY not in got["free"].context
    assert "studio-more" not in got["free"].json()["note"]


def test_r8_share1c2b_two_shared_apps_take_an_ask_each_and_a_third_takes_none(
        sworld, monkeypatch, marks) -> None:
    """The words name two shared apps, and Ana is a clerk of three. An ask opens in each named
    app and in no third one. In a mixed turn, the named own app takes an ask too. Mutation: keep
    the ids of the apps of other members only in ``_note_app_scope`` -> the own ask -> red."""
    w = sworld
    clerk = {"clerk": [vr.ANA_LOW]}

    async def go() -> list[Any]:
        one, two, three = [await _shared_role(w, f"{n} claims", clerk)
                           for n in ("First", "Second", "Third")]
        own = await _own(w, vr.ANA, "Own ledger")
        both = await _chat(w, monkeypatch, "add a taxi to the First claims and the Second claims",
                           [_create(one), _create(two), _create(three)])
        mixed = await _chat(w, monkeypatch, "copy the First claims to the Own ledger",
                            [_create(own, "Bus"), _create(two, "Bus")])
        return [both, mixed, (one, two, own)]

    both, mixed, (one, two, own) = _go(w, go)
    assert [both.json(0)["state"], both.json(1)["state"]] == ["awaiting"] * 2, both.texts
    assert both.texts[2] == tp.APP_SCOPE_REFUSED
    assert set(both.context[sp.APP_SCOPE_KEY]) == {one, two}
    assert mixed.json(0)["state"] == "awaiting", mixed.texts
    assert mixed.texts[1] == tp.APP_SCOPE_REFUSED
    assert mixed.context[sp.APP_SCOPE_KEY] == {
        one: frozenset({"studio_record_list", "studio_record_create"}), own: frozenset(RECORD_TOOLS)}
    assert vr._cards(w) == 3


async def _record(w: Any, member: str, pid: str, title: str = "Taxi") -> str:
    """The id of a new record of *pid* that *member* adds on the screen of the app."""
    status, got = vr._plain(await vr._write_door(w.a, member, pid, "add",
                                                       {"data": {"title": title}}))
    assert status in (200, 201), got
    with w.p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT r.id::text FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
            "WHERE o.package_id = CAST(:p AS uuid) ORDER BY r.created_at DESC LIMIT 1"),
            {"p": pid}).scalar_one())


def _update(pid: str, rid: str, title: str = "Bus", **more: Any) -> tuple[str, dict[str, Any]]:
    return "studio_record_update", {"package_id": pid, "object": "claim", "record_id": rid,
                                    "data": {"title": title}, **more}


@pytest.mark.parametrize("name", ["Change", "Card", "Request"])
def test_r8_share1c2b_a_resend_of_another_app_still_commits(
        sworld, monkeypatch, marks, name: str) -> None:
    """The name of a shared app is a word of the fixed message of each card, and the role there
    creates only. Ana approved an UPDATE of her own app. The message of the card names no app, so
    its turn has no scope and no viewer pack, and the resend finds its tool and commits. The words
    of the member in another message name the shared app as before: a resend there commits a create,
    and a new ask of another app is refused. Mutation S4 and S16 of the section -> red."""
    w = sworld
    load = ("load_skill_tools", {"pack": "studio-more"})

    async def ask(call: Any, words: str) -> str:
        got = (await _chat(w, monkeypatch, words, [call])).json()
        await vr._approve(w, got["request_id"])
        return str(got["request_id"])

    async def go() -> dict[str, Any]:
        shared = await _shared_role(w, name, {"clerk": [vr.ANA_LOW]})
        own = await _own(w, vr.ANA, "Own ledger",
                         actions=[*_READ_AND_WRITE, "object:claim.update"])
        rec = await _record(w, vr.ANA, own)
        got: dict[str, Any] = {"shared": shared, "own": own}
        rid = await ask(_update(own, rec), "change the taxi of my Own ledger")
        got["update"] = await _chat(w, monkeypatch, _CARD_SAID.format(rid=rid), [
            load, ("studio_record_update", {"request_id": rid})], session="chat-share1c2b-new")
        rid = await ask(_create(own, "Tram"), "add a tram to my Own ledger")
        got["create"] = await _chat(w, monkeypatch, f"{_CARD_SAID.format(rid=rid)} {name} please", [
            _create(own, "Van"), ("studio_record_create", {"request_id": rid})])
        return got

    got = _go(w, go)
    update, create = got["update"], got["create"]
    assert '"saved":true' in update.texts[-1].replace(" ", ""), update.texts
    assert sp.APP_SCOPE_KEY not in update.context and update.applied.skills == ()
    assert set(create.context[sp.APP_SCOPE_KEY]) == {got["shared"]}, "non-vacuity: a scope"
    assert create.texts[0] == tp.APP_SCOPE_REFUSED
    assert create.json(1)["saved"] is True, create.texts
    assert _titles(w, got["own"]) == ["Bus", "Tram"]


def test_r8_share1c2b_an_own_app_with_no_skill_takes_an_ask(sworld, monkeypatch, marks) -> None:
    """The Studio core is held. The words name Ana's live app "Expenses archive", which has no
    skill, and so the shared app "Expenses" too. The ask in the archive opens a card. Her other app
    with no skill, her draft, and a live app of Ben with the same name take none. Mutation S17 of
    the section -> red."""
    w = sworld

    async def plain(member: str, name: str, live: bool = True) -> str:
        doc = _manifest(vr._mid(), name)
        del doc["skill"]
        async with tenant_session(w.a) as db:
            made = await packages_store.create_package(
                db, member, doc, author=packages_store.NO_HISTORY)
            if live:
                assert await packages_store.publish_version(db, member, made.id, "v1", catalog={})
                await objects_store.define_object(db, member, package_id=made.id, name="claim",
                                                  fields=_FIELDS)
        return str(made.id)

    async def go() -> Any:
        shared = await _shared_role(w, "Expenses", {"clerk": [vr.ANA_LOW]})
        own = await plain(vr.ANA, "Expenses archive")
        others = [await plain(vr.ANA, "Secret pay"),
                  await plain(vr.ANA, "Expenses archive", live=False),
                  await plain(vr.BEN, "Expenses archive")]
        said = await _chat(w, monkeypatch, "add a taxi to Expenses archive",
                           [_create(own), *(_create(o) for o in others)], surface="studio")
        return shared, own, said

    shared, own, said = _go(w, go)
    assert said.context[sp.APP_SCOPE_KEY] == {
        shared: frozenset({"studio_record_list", "studio_record_create"}),
        own: frozenset(RECORD_TOOLS)}
    assert said.json(0)["state"] == "awaiting", said.texts
    assert said.texts[1:] == [tp.APP_SCOPE_REFUSED] * 3
    assert "make the change in the app itself" in tp.APP_SCOPE_REFUSED
    assert vr._cards(w) == 1


def test_r8_share1c2b_a_viewer_turn_runs_a_named_action(sworld, monkeypatch, marks) -> None:
    """The shared app updates a claim by the action ``close_claim`` only, which sets the title.
    Ana's viewer turn holds no ``studio_package_get``, so the fixed line gives the id. The plain ask
    is refused. The ask with the id opens a card, and the approved resend saves the set value.
    Mutation S18 of the section -> red."""
    w = sworld

    async def go() -> dict[str, Any]:
        pid = await _shared_role(
            w, "Team claims", {"clerk": [vr.ANA_LOW]},
            actions=["object:claim.list", "object:claim.update"],
            update={"id": "close_claim", "uses": "object:claim.update", "set": {"title": "Closed"}})
        rec = await _record(w, vr.ANA, pid)
        call = {"package_id": pid, "object": "claim", "record_id": rec, "action": "close_claim"}
        got: dict[str, Any] = {"pid": pid}
        got["ask"] = await _chat(w, monkeypatch, "close the taxi of the Team claims", [
            _update(pid, rec), ("studio_record_update", call)])
        rid = got["ask"].json()["request_id"]
        await vr._approve(w, rid)
        got["done"] = await _chat(w, monkeypatch, _CARD_SAID.format(rid=rid), [
            ("load_skill_tools", {"pack": "studio-more"}),
            ("studio_record_update", {"request_id": rid})])
        return got

    got = _go(w, go)
    ask = got["ask"]
    assert ask.tools[0] == {"studio_record_list", "studio_record_update"}
    assert ("The member may make these changes with a named action only: claim (update: "
            "close_claim). Give its id as action") in ask.persona
    assert "the rules of the skill of this app" in ask.texts[0] and "Read the package" not in (
        ask.texts[0])
    assert ask.json()["state"] == "awaiting", ask.texts
    assert got["done"].json()["saved"] is True, got["done"].texts
    assert _titles(w, got["pid"]) == ["Closed"]


@pytest.mark.parametrize("fault", ["rights", "names"])
def test_r8_share1c2b_a_fault_of_the_rights_gives_reads_only(
        sworld, monkeypatch, marks, fault: str) -> None:
    """A statement of the rights fails in the database. The pack of the shared app reads only,
    the turn keeps its scope, and Ana's published skill still loads after it in the same
    session. When the read of the own app names fails, the pack keeps its create and the scope
    keeps the shared app only. Mutation S7 of the section -> the session is dead -> no skill -> red."""
    from gateway.package_host import viewer
    from gateway.studio import skills_store

    w = sworld

    async def broken(db: Any, *_a: Any, **_k: Any) -> Any:
        await db.execute(text("SELECT no_such_column FROM studio_objects"))

    async def go() -> Any:
        pid = await _shared_role(w, "Team claims", {"clerk": [vr.ANA_LOW]})
        async with tenant_session(w.a) as db:
            skill = await skills_store.create_skill(db, vr.ANA, name="Quote desk",
                                                    slug=f"quote-desk-{TAG}")
            await skills_store.add_version(db, vr.ANA, skill.id, {
                "description": "Quotes.", "instructions": "Rules of the quote desk.",
                "actions": []})
            await skills_store.set_state(db, vr.ANA, skill.id, "published")
        where = (viewer, "rights_of") if fault == "rights" else (packages_store, "list_live_names")
        monkeypatch.setattr(*where, broken)
        words = "use the Quote desk for the Team claims"
        return pid, skill.id, await _chat(w, monkeypatch, words, [_create(pid)])

    try:
        pid, skill, said = _go(w, go)
        assert {s.slug for s in said.applied.skills} == {sp.app_slug(pid), sp.skill_slug(skill)}
        tools = {"studio_record_list", *(["studio_record_create"] if fault == "names" else [])}
        assert said.tools[0] == tools
        assert (sp.VIEWER_RULES_LINE in said.persona) is (fault == "rights")
        assert said.context[sp.APP_SCOPE_KEY] == {pid: frozenset(tools)}
        assert vr._cards(w) == (1 if fault == "names" else 0)
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM studio_skills WHERE owner_email = :m"), {"m": vr.ANA_LOW})


def test_r8_share1c2b_the_flag_off_is_the_turn_of_before(sworld, monkeypatch, marks) -> None:
    """``STUDIO_APP_ROLES_ORGS`` off, with the skill flags on, as on the Aroh box. A viewer turn
    and a mixed turn of an owner have the same statements, tools and persona bytes as with the
    rights code taken out. The binding holds no scope, and an ask on the own app that the words
    do not name opens a card, as before. Mutation S6 of the section -> red."""
    from orchestrator import _tool_injection as ti
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    w = sworld
    sent: list[str] = []

    def note(_c: Any, _cur: Any, statement: str, *_a: Any) -> None:
        sent.append(statement)

    async def turn(words: str, calls: Any = ()) -> tuple[_Said, list[str]]:
        sent.clear()
        said = await _chat(w, monkeypatch, words, list(calls))
        return said, list(sent)

    async def go() -> dict[str, Any]:
        await _shared_role(w, "Team claims", {"clerk": [vr.ANA_LOW]})
        await _own(w, vr.ANA, "Own ledger")
        secret = await _own(w, vr.ANA, "Secret pay")
        words = ("show the Team claims", "copy the Own ledger to the Team claims")
        got: dict[str, Any] = {"on": [await turn(x) for x in words]}
        monkeypatch.setattr(get_settings(), "studio_app_roles_orgs", w.b)
        got["off"] = [await turn(x) for x in words]
        got["ask"] = (await turn(words[1], [_create(secret)]))[0]

        async def gone(*_a: Any, **_k: Any) -> None:
            return None

        with monkeypatch.context() as m:
            m.setattr(ti, "_viewer_rights", gone)
            got["without"] = [await turn(x) for x in words]
        return got

    event.listen(Engine, "before_cursor_execute", note)
    try:
        got = _go(w, go)
    finally:
        event.remove(Engine, "before_cursor_execute", note)
    for (off, off_sql), (without, base_sql), (on, on_sql) in zip(
            got["off"], got["without"], got["on"], strict=True):
        assert off_sql == base_sql and len(on_sql) > len(off_sql) > 0
        assert (off.persona, off.tools) == (without.persona, without.tools)
        assert off.persona != on.persona
        assert sp.VIEWER_RULES_LINE in off.persona
        assert sp.APP_SCOPE_KEY not in off.context and sp.APP_SCOPE_KEY in on.context
    assert got["ask"].json()["state"] == "awaiting", got["ask"].texts
    assert "load_skill_tools" not in got["ask"].json()["note"]


def test_r8_share1c2b_the_door_stays_the_authority(sworld, monkeypatch, marks) -> None:
    """The role of Ana goes between the pack and the ask, so the door refuses and opens no card.
    An app that reads the CRM saves nothing for a clerk, so its pack reads only."""
    from orchestrator import _tool_injection as ti

    w = sworld
    monkeypatch.setattr(get_settings(), "studio_core_reads_orgs", w.a, raising=False)

    async def go() -> list[Any]:
        await _shared_role(w, "Core claims", {"clerk": [vr.ANA_LOW]}, core=True)
        core = await _chat(w, monkeypatch, "show the Core claims", [])
        pid = await _shared_role(w, "Team claims", {"clerk": [vr.ANA_LOW]})
        real = ti._offer_pack_loader

        def late(*a: Any, **k: Any) -> bool:
            # The pack is built. The owner takes the role away before the first call.
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE package_install SET role_map = NULL "
                               "WHERE app_id = CAST(:i AS uuid)"), {"i": pid})
            return real(*a, **k)

        with monkeypatch.context() as m:
            m.setattr(ti, "_offer_pack_loader", late)
            return [core, await _chat(w, monkeypatch, "add a taxi to the Team claims",
                                      [_create(pid)])]

    core, said = _go(w, go)
    assert core.tools == [{"studio_record_list"}] and sp.VIEWER_RULES_LINE in core.persona
    assert "studio_record_create" in said.tools[0], "non-vacuity: the pack held the tool"
    assert (said.json()["saved"], said.json()["code"]) == (False, "read_only"), said.texts
    assert vr._cards(w) == 0


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention."""
    assert "tests/unit/test_package_skill_packs_r8.py" in r8_lists.must_run()
