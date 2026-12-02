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
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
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
from fastapi import HTTPException
from gateway.studio import objects_store, packages_store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._native_maf_harness import load_agent_module
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_action_door_r8 import _Request, _user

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
    from orchestrator import _tool_injection as ti
    from orchestrator import in_app_path as iap

    p = promoted
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "studio_app_skills_orgs", p.org_a, raising=False)
    monkeypatch.setattr(settings, "package_host_orgs", "", raising=False)

    async def _features() -> frozenset[str]:
        return frozenset({"studio", "chat"})

    async def _clear(_owner: str, _ctx: Any) -> bool:
        return False

    monkeypatch.setattr(iap, "member_features", _features)
    monkeypatch.setattr(ti, "_studio_requests_open", lambda: True)
    monkeypatch.setattr(ti, "_pack_held", _clear)
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda _name: frozenset())
    monkeypatch.setattr(ti, "_pack_base_count", lambda *_a, **_k: 40)
    monkeypatch.setattr(ti, "_pack_base_names", lambda *_a, **_k: set())
    monkeypatch.setitem(ti._PACK_OWNER_MODULES, STUDIO, load_agent_module(STUDIO_DIR))
    yield SimpleNamespace(p=p, a=p.org_a, b=p.org_b)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_audit WHERE user_email LIKE :t"), {"t": _LIKE})
        c.execute(text(
            "DELETE FROM studio_objects WHERE package_id IN "
            "(SELECT id FROM apps WHERE owner_email LIKE :t)"), {"t": _LIKE})
        c.execute(text("DELETE FROM apps WHERE owner_email LIKE :t"), {"t": _LIKE})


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


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention."""
    assert "tests/unit/test_package_skill_packs_r8.py" in r8_lists.must_run()
