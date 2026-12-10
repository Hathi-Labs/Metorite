"""WS-STU F3: the reads of the skill packs on a real database (R8).

Spec: ``project-docs/specs/ai_studio.md`` §7 "Runtime" and the §14 F3 row.
Code: ``gateway/studio/skills_store.list_loadable`` and
``loadable_versions``, and ``orchestrator/_tool_injection._turn_with_skills``,
which reads through them.

The store runs on a phase-4 promoted scratch database, as the non-privileged
app role, so FORCE RLS binds. Two organizations, two members.

Run (a PRIVATE ladder database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_skill_packs_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (F3).**

a. A member loads a published skill that the member owns, and a published
   skill that the org shares (``visibility = 'org'``).
b. A skill of another member that is not shared never loads: private, and
   ``group`` until J2 adds the group.
c. A draft, a paused and an archived skill never load, and nor does a
   published skill that a new version took back to draft.
d. Org B's skill never loads for org A, also when the caller names its id.
e. A turn that names a skill loads its rules and its tools. A turn that names
   a skill that the member may not load gets none.
f. TOF-1c (``ai_studio_rows/TOF-1c.md``): a turn loads a skill by its
   description only when the member may load that skill.
g. TOF-5a-1 (``ai_studio_rows/TOF-5a.md``): an approval of org B never
   serves an ``mcp:`` action of a skill of org A.
h. I1c (``ai_studio_rows/I1c.md``): with ``STUDIO_CONNECTION_GATE_ORGS``
   on, a skill with a missing connection is not in the pack of a turn, and a
   skill whose connections are met loads as before. The met set is the set of
   the member of the turn: a row of another member, and a row of org B, meet
   no need. An ``org`` need fails closed. With the flag off, the turn reads
   no row of the registry.
i. I10c-1 (``ai_studio_rows/I10c.md``): the reader of the broken rows gives
   only the member's own member rows in the bound org, and a turn whose
   skill needs a broken own row notes the skill for the reconnect line.

**The mutations (R7).** Commit before each, and restore with git after.

* M1. ``skills_store._LOADABLE_WHERE``: drop ``s.state = 'published'``.
  ``test_r8_only_a_published_skill_loads`` goes red.
* M2. ``_LOADABLE_WHERE``: drop ``s.owner_email = :m OR``, or widen it to
  ``OR s.visibility <> 'private'``.
  ``test_r8_another_members_unshared_skill_never_loads`` goes red.
* M3. ``_LOADABLE_WHERE`` and ``_LOADABLE_VERSIONS_SQL``: drop each
  ``organization_id = _BOUND_ORG`` filter AND the FORCE RLS lines of both
  tables. ``test_r8_org_b_skill_never_loads_for_org_a`` goes red.
* M4. ``_LOADABLE_VERSIONS_SQL``: drop ``AND v.version = _LOADABLE_VERSION``.
  ``test_r8_a_turn_loads_the_rules_of_its_skill`` reads two rows → red.
* M5 (TOF-1c). ``_LOADABLE_WHERE``: widen ``OR s.visibility = 'org'`` to
  ``OR s.visibility <> 'private'``. Ben's group skill loads for Ana by its
  description, so ``test_r8_a_description_loads_only_a_skill_the_member_may_load``
  goes red. Run on 2026-11-16: red as expected.
* M6 (TOF-5a-1). See ``test_r8_an_approval_of_org_b_never_serves_org_a``.
* M7 (I1c). ``_tool_injection._turn_with_skills``: drop the
  ``_connection_gated`` call. ``test_r8_a_skill_with_a_missing_connection_never_loads``
  goes red.
* M8 (I1c). ``connections/store._MET_SQL``: drop ``AND member_email =
  :member``. Ben's row meets Ana's need, so the same test goes red.
* M9 (I1c). ``_connection_gated``: pass ``org_approved=True``.
  ``test_r8_an_org_need_of_a_skill_fails_closed`` goes red.
* M10 (I10c-1). ``connections/store._OWN_BROKEN_SQL``: drop ``AND
  member_email = :member``. Ben's broken row answers for Ana, so
  ``test_r8_the_reconnect_reader_reads_only_the_own_rows_of_the_bound_org``
  goes red. Run on 2026-12-05: red as expected.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_skills import tool_packs as tp
from gateway.studio import skills_store as store
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ANA = f"ana.{TAG}@stuf3.test"
BEN = f"ben.{TAG}@stuf3.test"
_LIKE = f"%.{TAG}@stuf3.test"


def _dsn(url: Any) -> str:
    return url.render_as_string(hide_password=False)


@pytest.fixture
def world(promoted):  # noqa: F811
    p = promoted
    yield SimpleNamespace(p=p)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM studio_skills WHERE owner_email LIKE :t"), {"t": _LIKE})


def _go(world: Any, fn: Any) -> Any:
    async def go() -> Any:
        async with tenant_engine_scope(_dsn(world.p.app_url)):
            return await fn()
    return asyncio.run(go())


def _body(name: str) -> dict[str, Any]:
    return {
        "description": f"Use this for {name}.",
        "instructions": f"Rules of {name}: read the price list, then fill the template.",
        "actions": ["knowledge.get_page"],
    }


async def _make(org: str, member: str, name: str, *, state: str = "published",
                versions: int = 1, description: str = "") -> str:
    slug = f"{name.lower().replace(' ', '-')}-{TAG}"
    async with tenant_session(org) as db:
        skill = await store.create_skill(db, member, name=name, slug=slug,
                                         description=description)
        for _ in range(versions):
            await store.add_version(db, member, skill.id, _body(name))
        await store.set_state(db, member, skill.id, state)
    return skill.id


def _share(world: Any, skill_id: str, visibility: str) -> None:
    """The superuser sets the visibility, so this suite needs no holder. For
    ``org`` it pins the current version too, as an approve of J2c does
    (``skills_store.approve_share``). The share routes have their own suite:
    ``test_studio_skill_share_r8.py``."""
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE studio_skills SET visibility = :v, shared_version = CASE "
            "WHEN :v = 'org' THEN current_version END WHERE id = CAST(:i AS uuid)"),
            {"v": visibility, "i": skill_id})


async def _loadable(org: str, member: str, ids: list[str]) -> tuple[list[str], list[str]]:
    async with tenant_session(org) as db:
        heads = [s.id for s in await store.list_loadable(db, member)]
        pairs = await store.loadable_versions(db, member, ids)
    return heads, [s.id for s, _v in pairs]


def test_r8_only_a_published_skill_loads(world) -> None:
    """c. A draft, a paused and an archived skill never load. A new version
    of a published skill takes it back to draft, so it stops loading."""
    a = world.p.org_a

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        out["live"] = await _make(a, ANA, "Live one")
        out["draft"] = await _make(a, ANA, "Draft one", state="draft")
        out["paused"] = await _make(a, ANA, "Paused one", state="paused")
        out["archived"] = await _make(a, ANA, "Archived one", state="archived")
        out["none"] = await _make(a, ANA, "No version", versions=0, state="draft")
        out["before"] = await _loadable(a, ANA, list(out.values()))
        # The F2a route moves a published skill with a new version to draft.
        async with tenant_session(a) as db:
            await store.add_version(db, ANA, out["live"], _body("Live one v2"))
            await store.set_state(db, ANA, out["live"], "draft")
        out["after"] = await _loadable(a, ANA, [out["live"]])
        return out

    out = _go(world, go)
    assert out["before"] == ([out["live"]], [out["live"]])
    assert out["after"] == ([], [])


def test_r8_another_members_unshared_skill_never_loads(world) -> None:
    """a and b. Ana loads her own skill and the skill that Ben shared with the
    org. Ben's private skill and his group skill never load for Ana."""
    a = world.p.org_a

    async def go() -> dict[str, str]:
        return {
            "mine": await _make(a, ANA, "Ana quotes"),
            "private": await _make(a, BEN, "Ben private"),
            "group": await _make(a, BEN, "Ben group"),
            "org": await _make(a, BEN, "Ben shared"),
        }

    ids = _go(world, go)
    _share(world, ids["group"], "group")
    _share(world, ids["org"], "org")
    heads, pairs = _go(world, lambda: _loadable(a, ANA, list(ids.values())))
    want = sorted([ids["mine"], ids["org"]])
    assert sorted(heads) == want and sorted(pairs) == want
    # Ben loads his own three. The group share reaches its owner.
    bheads, _ = _go(world, lambda: _loadable(a, BEN, []))
    assert sorted(bheads) == sorted([ids["private"], ids["group"], ids["org"]])


def test_r8_org_b_skill_never_loads_for_org_a(world) -> None:
    """d. Org B's skill, also one that org B shares with its org, never loads
    in org A, also for the same member address and when the caller names its
    id."""
    a, b = world.p.org_a, world.p.org_b

    async def go() -> dict[str, str]:
        return {"b": await _make(b, ANA, "Org b quotes"),
                "a": await _make(a, ANA, "Org a quotes")}

    ids = _go(world, go)
    _share(world, ids["b"], "org")
    heads, pairs = _go(world, lambda: _loadable(a, ANA, [ids["b"], ids["a"]]))
    assert heads == [ids["a"]] and pairs == [ids["a"]]
    other = _go(world, lambda: _loadable(a, BEN, [ids["b"]]))
    assert other == ([], [])
    # Non-vacuity: org B reads its own skill.
    assert _go(world, lambda: _loadable(b, ANA, [ids["b"]])) == ([ids["b"]], [ids["b"]])


@contextlib.contextmanager
def _tenant(org: str) -> Iterator[None]:
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def test_r8_a_turn_loads_the_rules_of_its_skill(world, monkeypatch) -> None:
    """e. Through ``_turn_with_skills`` on the real database: a turn that
    names Ana's skill and Ben's shared skill loads both. A turn that names
    Ben's private skill and org B's skill loads neither."""
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    a, b = world.p.org_a, world.p.org_b

    async def seed() -> dict[str, str]:
        return {
            "mine": await _make(a, ANA, "Quote desk"),
            "org": await _make(a, BEN, "Price check"),
            "private": await _make(a, BEN, "Payroll notes"),
            "orgb": await _make(b, ANA, "Layoff plan"),
        }

    ids = _go(world, seed)
    _share(world, ids["org"], "org")
    _share(world, ids["orgb"], "org")
    monkeypatch.setattr(ti, "_studio_open", lambda: True)

    async def _open() -> bool:
        return True

    monkeypatch.setattr(ti, "_studio_member_open", _open)
    monkeypatch.setattr(ex, "_verified_run_member", lambda: ANA)

    def _turn(words: str) -> tp.PackTurn:
        return tp.PackTurn(a, "chat-stuf3-r8", tp._member_part(ANA), 1, (), words, True)

    async def go(words: str) -> Any:
        with _tenant(a):
            return await ti._turn_with_skills(_turn(words))

    hit = _go(world, lambda: go("Use the quote desk and the price check for Acme"))
    got = {s.skill_id: s for s in hit.skills}
    assert sorted(got) == sorted([ids["mine"], ids["org"]])
    assert "Rules of Quote desk" in got[ids["mine"]].rules
    assert got[ids["mine"]].tools == ("read_page",)
    assert got[ids["mine"]].version == 1
    miss = _go(world, lambda: go("Open the payroll notes and the layoff plan"))
    assert miss.skills == ()


_REFUND = "Use this when a customer asks for a refund of a delayed shipment."


def test_r8_a_description_loads_only_a_skill_the_member_may_load(world, monkeypatch) -> None:
    """TOF-1c, decision 8, through ``_turn_with_skills`` on the real database
    with ``STUDIO_CHAT_TOOLS_ORGS`` open. The description pass reads the
    heads of ``list_loadable`` only. So Ben's private skill and his group
    skill never load for Ana by their description, and org B's skill never
    loads in org A. Ana's own skill loads by its description, and Ben's turn
    loads his private skill, so the words do match. Mutation M5 of the header
    turns it red."""
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    a, b = world.p.org_a, world.p.org_b
    repair = "Use this to plan the repair of a broken machine."
    chase = "Use this to chase an overdue supplier order."

    async def seed() -> dict[str, str]:
        return {
            "mine": await _make(a, ANA, "Desk one", description=repair),
            "private": await _make(a, BEN, "Desk two", description=_REFUND),
            "group": await _make(a, BEN, "Desk three", description=chase),
            "orgb": await _make(b, ANA, "Desk four", description=_REFUND),
        }

    ids = _go(world, seed)
    _share(world, ids["group"], "group")
    _share(world, ids["orgb"], "org")
    monkeypatch.setattr(ti, "_studio_open", lambda: True)
    monkeypatch.setattr(ti, "_chat_tools_open", lambda: True)

    async def _open() -> bool:
        return True

    monkeypatch.setattr(ti, "_studio_member_open", _open)

    def _ids(member: str, words: str) -> list[str]:
        monkeypatch.setattr(ex, "_verified_run_member", lambda: member)

        async def go() -> Any:
            with _tenant(a):
                turn = tp.PackTurn(a, "chat-tof1c-r8", tp._member_part(member), 1, (), words,
                                   True)
                return await ti._turn_with_skills(turn)

        return [s.skill_id for s in _go(world, go).skills]

    assert _ids(ANA, "My customer wants a refund for the delayed shipment") == []
    assert _ids(ANA, "Chase the overdue supplier order") == []
    assert _ids(ANA, "The broken machine needs a repair") == [ids["mine"]]
    assert _ids(BEN, "My customer wants a refund for the delayed shipment") == [ids["private"]]
    assert _ids(BEN, "Chase the overdue supplier order") == [ids["group"]]


def test_r8_an_approval_of_org_b_never_serves_org_a(world, monkeypatch) -> None:
    """g. TOF-5a-1 (``ai_studio_rows/TOF-5a.md``): through
    ``_turn_with_skills`` on the real database. Org A's skill names
    ``mcp:<server>.<tool>``. Org B approves that same tool with the right
    hash, and org A does not. The approvals read runs in the tenant session
    of the turn, so FORCE RLS and the org filter give org A no row: the skill
    fails with ``mcp_not_approved``. Once org A approves the tool, the skill
    loads with the local name. The flags, the lookahead and the cache are
    stubs, because this case tests the approvals read.

    Mutation M6: drop the ``organization_id = _BOUND_ORG`` filter of
    ``mcp_approvals._READ_SQL`` AND the FORCE RLS of the table, or read the
    approvals outside the tenant session. Org B's row serves org A → red."""
    from gateway.connections import mcp_tools
    from gateway.studio import mcp_actions, mcp_approvals
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    a, b = world.p.org_a, world.p.org_b
    server = f"r8-{TAG}"
    tool = {"name": "lookup_deal", "description": "Find one deal.",
            "annotations": {"readOnlyHint": True}}
    good = mcp_actions.tool_text_hash_v2(tool)
    mcp_id = f"mcp:{server}.lookup_deal"

    async def seed() -> str:
        slug = f"deal-desk-{TAG}"
        async with tenant_session(a) as db:
            skill = await store.create_skill(db, ANA, name="Deal desk", slug=slug)
            await store.add_version(db, ANA, skill.id, {
                "description": "Use this for a deal.",
                "instructions": "Look up the deal, then answer.",
                "actions": [mcp_id]})
            await store.set_state(db, ANA, skill.id, "published")
        async with tenant_session(b) as db:
            await mcp_approvals.upsert(db, server=server, tool="lookup_deal",
                                       text_hash=good, member=BEN)
        return skill.id

    skill_id = _go(world, seed)
    meta = SimpleNamespace(name=server)
    monkeypatch.setattr(ti, "_studio_open", lambda: True)
    monkeypatch.setattr(ti, "_chat_tools_open", lambda: True)
    monkeypatch.setattr(ti, "_skill_mcp_flag_open", lambda org: org == a)

    async def _open() -> bool:
        return True

    async def _rows(*_a: Any, **_k: Any) -> list[Any]:
        return [meta]

    async def _lists(org: str, servers: Any) -> dict[str, list[dict[str, Any]]]:
        assert org == a
        return {server: [tool]} if list(servers) == [meta] else {}

    monkeypatch.setattr(ti, "_studio_member_open", _open)
    monkeypatch.setattr(ti, "_mcp_reach_rows", _rows)
    monkeypatch.setattr(mcp_tools, "skill_tools", _lists)
    monkeypatch.setattr(ex, "_verified_run_member", lambda: ANA)
    lines: list[Any] = []
    monkeypatch.setattr(ti._log, "info", lambda event, **kw: lines.append((event, kw)))
    reach = ti.McpReach(agent=object(), agent_name="orchestrator", no_egress=False,
                        is_authorized=lambda _svc: True)

    async def go() -> Any:
        with _tenant(a):
            turn = tp.PackTurn(a, "chat-tof5a-r8", tp._member_part(ANA), 1, (),
                               "use the deal desk", True)
            return await ti._turn_with_skills(turn, reach=reach)

    try:
        assert _go(world, go).skills == ()
        assert [kw["reason"] for e, kw in lines if e == "executor.skill_refused"] == [
            "mcp_not_approved"]

        async def approve_a() -> None:
            async with tenant_session(a) as db:
                await mcp_approvals.upsert(db, server=server, tool="lookup_deal",
                                           text_hash=good, member=ANA)

        _go(world, approve_a)
        got = _go(world, go).skills
        assert [(s.skill_id, s.tools) for s in got] == [(skill_id, (f"{server}_lookup_deal",))]
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM studio_mcp_tool_approvals WHERE server = :s"),
                      {"s": server})


# ── h. I1c: a skill with a missing connection does not load ───────────────

CRM = f"mcp:crm-{TAG}"


def _connect(world: Any, org: str, *, member: str | None = None) -> None:
    """One ``connected`` row of :data:`CRM`: a member row of *member*, or an
    org row. The superuser writes it, so this suite needs no connect flow."""
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status, scopes) VALUES (CAST(:o AS uuid), :p, "
            "'integrations', :k, :m, 'connected', CAST('{}' AS text[]))"),
            {"o": org, "p": CRM, "k": "member" if member else "org",
             "m": member.lower() if member else None})


@pytest.fixture
def gate(world, monkeypatch):
    """The world of this suite, with the switches of a skill turn open, the
    connection gate on for every org, and a list of the log lines. The rows
    of :data:`CRM` go after the test."""
    from acb_common import get_settings
    from orchestrator import _tool_injection as ti

    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")
    monkeypatch.setattr(ti, "_studio_open", lambda: True)

    async def _open() -> bool:
        return True

    monkeypatch.setattr(ti, "_studio_member_open", _open)
    world.lines = []
    monkeypatch.setattr(ti._log, "info", lambda event, **kw: world.lines.append((event, kw)))
    yield world
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE provider = :p"), {"p": CRM})


async def _make_with(org: str, member: str, name: str, connections: list[Any]) -> str:
    """A published skill of *member* whose body names *connections*."""
    slug = f"{name.lower().replace(' ', '-')}-{TAG}"
    async with tenant_session(org) as db:
        skill = await store.create_skill(db, member, name=name, slug=slug)
        await store.add_version(db, member, skill.id,
                                {**_body(name), "connections": connections})
        await store.set_state(db, member, skill.id, "published")
    return skill.id


def _skills_of(world: Any, monkeypatch: Any, org: str, member: str, words: str) -> list[str]:
    """The skill ids in the pack of one turn of *member* in *org*."""
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    monkeypatch.setattr(ex, "_verified_run_member", lambda: member)

    async def go() -> Any:
        with _tenant(org):
            turn = tp.PackTurn(org, "chat-i1c-r8", tp._member_part(member), 1, (), words, True)
            return await ti._turn_with_skills(turn)

    return sorted(s.skill_id for s in _go(world, go).skills)


def _refusals(world: Any) -> list[tuple[str, str]]:
    return [(kw["reason"], kw.get("unmet", "")) for e, kw in world.lines
            if e == "executor.skill_refused"]


def test_r8_a_skill_with_a_missing_connection_never_loads(gate, monkeypatch) -> None:
    """h. Ana's skill needs her own CRM account. A member row of Ben in org
    A, and a member row of Ana in org B, meet no need of hers. So the skill
    is not in the pack, and the log says why. A skill with no connections
    loads beside it as before. Once Ana connects in org A, her skill loads.
    Mutations M7 and M8 of the header turn it red."""
    w = gate
    a, b = w.p.org_a, w.p.org_b

    async def seed() -> dict[str, str]:
        return {
            "needs": await _make_with(a, ANA, "Lead desk", [{"name": CRM, "as": "member"}]),
            "plain": await _make(a, ANA, "Quote desk"),
        }

    ids = _go(w, seed)
    _connect(w, a, member=BEN)
    _connect(w, b, member=ANA)
    _connect(w, b)
    words = "Use the lead desk and the quote desk for Acme"
    assert _skills_of(w, monkeypatch, a, ANA, words) == [ids["plain"]]
    assert _refusals(w) == [("needs_connection", "missing")]
    # Non-vacuity: Ana's own row in org A meets the need, so the words match.
    _connect(w, a, member=ANA)
    w.lines.clear()
    assert _skills_of(w, monkeypatch, a, ANA, words) == sorted([ids["needs"], ids["plain"]])
    assert _refusals(w) == []


def test_r8_an_org_need_of_a_skill_fails_closed(gate, monkeypatch) -> None:
    """h. An ``org`` need fails closed until I9b-2: a skill is no approved
    org install. So an org row in org A does not load it. Mutation M9 turns
    it red."""
    w = gate
    a = w.p.org_a
    sid = _go(w, lambda: _make_with(a, ANA, "Org ledger", [{"name": CRM, "as": "org"}]))
    _connect(w, a)
    assert _skills_of(w, monkeypatch, a, ANA, "Open the org ledger") == []
    assert _refusals(w) == [("needs_connection", "org_approval")]
    assert sid


def test_r8_the_gate_off_reads_no_registry_row(gate, monkeypatch) -> None:
    """h. With ``STUDIO_CONNECTION_GATE_ORGS`` off for the org, the turn
    sends no statement to the registry, and the skill loads as before I1c.
    A spy on ``met_providers``, the one reader of the registry for a
    connection need, counts the calls. With the flag on, the same turn reads
    once and drops the skill."""
    from acb_common import get_settings
    from gateway.connections import store as connections

    w = gate
    a = w.p.org_a
    sid = _go(w, lambda: _make_with(a, ANA, "Lead board", [{"name": CRM, "as": "member"}]))
    calls: list[str] = []
    real = connections.met_providers

    async def spy(db: Any, org: str, member: str) -> Any:
        calls.append(member)
        return await real(db, org, member)

    monkeypatch.setattr(connections, "met_providers", spy)
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", w.p.org_b)
    assert _skills_of(w, monkeypatch, a, ANA, "Open the lead board") == [sid]
    assert calls == [] and _refusals(w) == []
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", a)
    assert _skills_of(w, monkeypatch, a, ANA, "Open the lead board") == []
    assert calls == [ANA]


def _broken(world: Any, org: str, member: str | None, status: str) -> None:
    """One :data:`CRM` row of *status*: a member row of *member*, or an org row."""
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status, scopes) VALUES (CAST(:o AS uuid), :p, "
            "'integrations', :k, :m, :s, CAST('{}' AS text[]))"),
            {"o": org, "p": CRM, "k": "member" if member else "org",
             "m": member.lower() if member else None, "s": status})


def test_r8_the_reconnect_reader_reads_only_the_own_rows_of_the_bound_org(gate) -> None:
    """i. I10c-1 (``ai_studio_rows/I10c.md``). ``own_broken_providers`` gives
    the provider of Ana's own broken member row in org A only. Ben's broken
    row, an org row and Ana's broken row in org B give nothing in org A. A
    ``connected`` row is not broken. Mutation: drop ``AND member_email =
    :member`` from ``_OWN_BROKEN_SQL``, and Ben's row answers for Ana."""
    from gateway.connections import store as connections

    w = gate
    a, b = w.p.org_a, w.p.org_b
    _broken(w, a, BEN, "needs_reconnect")
    _broken(w, a, None, "needs_reset")
    _broken(w, b, ANA, "disconnected")

    async def read(org: str, member: str) -> frozenset[str]:
        async with tenant_session(org) as db:
            return await connections.own_broken_providers(db, org, member, [CRM])

    assert _go(w, lambda: read(a, ANA)) == frozenset()
    assert _go(w, lambda: read(b, ANA)) == frozenset({CRM})
    _connect(w, a, member=ANA)
    assert _go(w, lambda: read(a, ANA)) == frozenset()
    for status in ("needs_reconnect", "needs_reset", "disconnected"):
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM integration_connections WHERE provider = :p "
                           "AND organization_id = CAST(:o AS uuid) AND member_email = :m"),
                      {"p": CRM, "o": a, "m": ANA.lower()})
        _broken(w, a, ANA, status)
        assert _go(w, lambda: read(a, ANA)) == frozenset({CRM}), status


def test_r8_a_broken_own_row_gives_the_reconnect_line(gate, monkeypatch) -> None:
    """i. I10c-1. Ana's skill needs her own CRM account, and her own row in
    org A is broken. The turn loads no skill, and the holder of the turn names
    the skill and the label."""
    from orchestrator import _tool_injection as ti

    w = gate
    a = w.p.org_a
    _go(w, lambda: _make_with(a, ANA, "Lead desk", [{"name": CRM, "as": "member"}]))
    _broken(w, a, ANA, "needs_reconnect")

    def entries(member: str) -> tuple[list[str], list[Any]]:
        with ti.skill_reconnect_scope() as holder:
            got = _skills_of(w, monkeypatch, a, member, "Use the lead desk for Acme")
            return got, list(holder)

    assert entries(ANA) == ([], [("Lead desk", CRM[len("mcp:"):])])
    assert "Reconnect " + CRM[len("mcp:"):] in ti.skill_reconnect_line(
        (("Lead desk", CRM[len("mcp:"):]),))


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence when the
    database gate is disarmed. Match the argument line, not a mention."""
    assert "tests/unit/test_skill_packs_r8.py" in r8_lists.must_run()
