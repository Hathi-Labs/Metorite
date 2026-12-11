"""FO-43c-2a: a write from a tag parks for the asker (task 6099).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the FO-43c
block (done-when 2) and the FO-43c-2 block (done-whens 1, 2, 3, 6 and 7, Q-A
to Q-H). ``front_office_apps.md`` §2.7 rule 3a. FO-43c-2b (task 6100) builds
the settle, done-whens 4 and 5, and this file does not test it.

What this file proves:

* Done-when 1. ``policy.ACTIONS`` is ``("create_task",)``. A save of it with
  ``projects`` in ``scope.apps`` passes. With no ``projects`` it is a 422,
  and so is any other name.
* Done-when 2. A tag run whose policy names ``create_task`` gets the write
  tool of ``run_tools.CHANNEL_WRITE_TOOLS``. Without the name, the run
  withholds and refuses it. A workflow post (no asker) never gets it. An
  admin reader gets nothing more. The family writes stay refused.
* Done-when 3. A call of the tool writes one ``pm_tasks`` row (the private
  subject task, source ``automation``, no ``pm.task.created`` event), one
  decision (the asker decides, source ``channel``, the digest in the
  payload) and one act in ``parked`` with no task. Either flag off, it writes
  nothing.
* Done-when 6 (the 2a half). Another member, an admin with ``data:org:read``
  and a member of org B cannot answer the card (404). A session of org B
  reads no act of org A (RLS), and the org clause of ``acts.read_act``
  holds on its own on the admin engine.
* No tool of ``CHANNEL_RUN_TOOLS`` is a write.

* **Hermetic**: the closed list, the route answer, the tool lists, the
  guard, the digest and the migration text.
* **R8** (a REAL Postgres): the tag runs through ``tenant_session`` under
  FORCE RLS, as the NOSUPERUSER NOBYPASSRLS app role.

Mutation table (R7).

| # | Mutation | Test that fails | Run |
|---|---|---|---|
| W1 | ``policy.ACTIONS`` gains a second name, or ``check_actions`` drops the app check of ``ACTION_APPS`` | ``test_dw2_check_actions_refuses_each_name_with_a_422`` | yes, 2026-12-11 |
| W2 | ``write_tool_admitted`` drops the asker check | ``test_dw2_the_guard_admits_the_write_tool_only_with_an_asker_and_the_action``, ``test_dw2_a_workflow_post_never_gets_the_write_tool`` | yes, 2026-12-11 |
| W3 | ``channel_read_scope`` drops ``action_allowed`` and copies the actions of the policy | ``test_dw2_an_admin_run_gets_no_write_tool`` | yes, 2026-12-11 |
| W4 | ``park_act`` passes ``announce=True`` | ``test_dw3_a_call_parks_one_card_and_one_act``, and ``test_auto_park.py::test_only_the_parked_gate_sends_no_created_event`` | yes, 2026-12-11 |
| W5 | ``park_act`` skips the flag check of ``DECISIONS_ORGS`` | ``test_dw3_either_flag_off_writes_nothing`` | yes, 2026-12-11 |
| W6 | ``acts._READ_SQL`` drops ``organization_id = <bound org>`` | ``test_dw6_the_org_clause_of_read_act_holds_without_rls`` | yes, 2026-12-11 |
| S1 | ``park_act`` writes with no savepoint (``async with db.begin_nested():`` becomes ``if True:``) | ``test_dw3_a_refusal_inside_the_savepoint_leaves_no_row`` | yes, 2026-12-11 |
| W7 | ``park_act`` drops the check of ``current_tenant()`` | ``test_dw3_a_context_of_no_org_or_of_org_b_parks_nothing`` | yes, 2026-12-11 |
| W8 | ``_bound_create_task`` drops the ``__name__`` of the bound tool, so the guard withholds the real tool | ``test_dw2_a_tag_run_with_the_action_gets_the_write_tool`` | yes, 2026-12-11 |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_write_as_asker_r8.py -v -rs

Without the database the R8 tests SKIP, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from acb_skills.team_channel import CHANNEL_REFUSAL
from acb_skills.tool_annotations import get_annotations
from acb_skills.tool_guard import tool_name
from gateway.team_channels import acts, policy
from gateway.team_channels.run_tools import (
    CHANNEL_RUN_TOOLS,
    CHANNEL_WRITE_TOOLS,
    NEVER_CHANNEL_TOOLS,
    NOT_PARKED_TEXT,
    PARKED_TEXT,
    channel_tool_guard,
    create_task_for_asker,
    open_channel_run,
    open_tag_run,
)
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

TAG = uuid.uuid4().hex[:8]
SALES = f"wa{TAG}"
MAKER = "maker@write-as-asker-r8.test"
WRITE_TOOL = "create_task_for_asker"
_REPO = Path(__file__).resolve().parents[2]

#: Writes that the test names, so an empty family list cannot pass.
_KNOWN_WRITES = ("create_task", "update_task", "crm_update_record", "send_email",
                 "delete_task", "set_member_roles", "save_memory")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence (CIV-33c-2)."""
    assert "tests/unit/test_team_channel_write_as_asker_r8.py" in r8_lists.must_run()


def _family_tools() -> list[str]:
    from acb_skills.skill_families import SKILL_FAMILIES

    return sorted({str(t) for fam in SKILL_FAMILIES.values() for t in fam.get("tools") or ()})


def _writes() -> list[str]:
    """Each tool of the families that does not say ``read_only``. A tool
    with no annotation counts as a write, so the list fails closed."""
    return [t for t in _family_tools() if (get_annotations(t) or {}).get("read_only") is not True
            and t not in CHANNEL_RUN_TOOLS]


# ── Hermetic: done-when 1, the closed list ──────────────────────────────────

def test_dw2_check_actions_refuses_each_name_with_a_422() -> None:
    """Done-when 1 (Q-F, W1). The closed list holds ``create_task`` only. Each
    other name is a 422, and ``create_task`` needs ``projects`` in
    ``scope.apps``. The name of the test stays from FO-43c."""
    from gateway.routes.admin.team_channel_policy import _unprocessable

    assert policy.ACTIONS == ("create_task",)
    assert policy.ACTION_APPS == {"create_task": "projects"}
    for raw, scope in ((["anything"], {"apps": ["projects"]}),
                       (["update_task"], {"apps": ["projects"]}),
                       ([""], {"apps": ["projects"]}),
                       (["create_task"], {}),
                       (["create_task"], {"apps": ["crm"]}),
                       (["create_task"], None)):
        with pytest.raises(policy.PolicyError) as caught:
            policy.check_actions(raw, scope)
        assert caught.value.code == "bad_actions"
        assert _unprocessable(str(caught.value)).status_code == 422
    assert policy.check_actions([]) == []
    assert policy.check_actions(["create_task"], {"apps": ["projects", "crm"]}) == [
        "create_task"]


# ── Hermetic: done-when 2, the lists and the guard ──────────────────────────

def test_dw2_no_listed_tool_is_a_write() -> None:
    """A tool on the channel list never says that it writes."""
    for name in CHANNEL_RUN_TOOLS:
        assert (get_annotations(name) or {}).get("read_only") is not False, name
        assert (get_annotations(name) or {}).get("destructive") is not True, name


def test_dw2_the_write_list_holds_the_known_writes() -> None:
    writes = set(_writes())
    assert set(_KNOWN_WRITES) <= writes
    assert not writes & set(CHANNEL_RUN_TOOLS)


def test_dw2_the_write_tools_are_a_list_apart() -> None:
    """Q-H: the write tool is on its own gated list. It is on no read list,
    it is no family tool, and each maps to an action of the closed list."""
    assert set(CHANNEL_WRITE_TOOLS) == {WRITE_TOOL}
    assert set(CHANNEL_WRITE_TOOLS.values()) <= set(policy.ACTIONS)
    assert not set(CHANNEL_WRITE_TOOLS) & set(CHANNEL_RUN_TOOLS)
    assert not set(CHANNEL_WRITE_TOOLS) & set(NEVER_CHANNEL_TOOLS)
    assert not set(CHANNEL_WRITE_TOOLS) & set(_family_tools())


def _tool(name: str) -> Any:
    return SimpleNamespace(name=name)


async def _assert_guarded(names: list[str], run: Any = None) -> None:
    """The guard pair of *run* withholds each name, and refuses a call of each."""
    withhold, refuse = channel_tool_guard(run)
    ctx = SimpleNamespace(options={"tools": [_tool(n) for n in names]})

    async def _next() -> None:
        return None

    await withhold.process(ctx, _next)
    assert ctx.options["tools"] == []

    async def _never() -> None:
        raise AssertionError("a refused tool ran")

    for name in names:
        call = SimpleNamespace(function=_tool(name), result=None)
        await refuse.process(call, _never)
        assert call.result == f"{CHANNEL_REFUSAL} Tool: {name}.", name


async def _assert_admitted(name: str, run: Any, tool: Any = None) -> None:
    """The guard pair of *run* keeps *tool* (a stand-in named *name* when
    None), and lets a call of it run. The guard reads the name with
    ``tool_guard.tool_name``, so a real bound tool must carry *name*."""
    tool = _tool(name) if tool is None else tool
    assert tool_name(tool) == name
    withhold, refuse = channel_tool_guard(run)
    ctx = SimpleNamespace(options={"tools": [tool]})

    async def _next() -> None:
        return None

    await withhold.process(ctx, _next)
    assert ctx.options["tools"] == [tool]
    ran: list[str] = []

    async def _run() -> None:
        ran.append(name)

    call = SimpleNamespace(function=tool, result=None)
    await refuse.process(call, _run)
    assert ran == [name] and call.result is None


async def test_dw2_the_guard_withholds_and_refuses_each_write() -> None:
    await _assert_guarded([*_writes(), WRITE_TOOL])


def _fake_run(asker: str | None, actions: frozenset[str], reason: str | None = None) -> Any:
    return SimpleNamespace(asker=asker, scope=SimpleNamespace(reason=reason, actions=actions))


async def test_dw2_the_guard_admits_the_write_tool_only_with_an_asker_and_the_action() -> None:
    """Q-H (W2): the write tool passes only for a run with an asker, a scope
    that reads, and the action in the scope. The family writes, also
    ``create_task``, stay refused for that run."""
    both = _fake_run("ana@x.test", frozenset({"create_task"}))
    await _assert_admitted(WRITE_TOOL, both)
    await _assert_guarded(_writes(), both)
    for run in (None,
                _fake_run(None, frozenset({"create_task"})),
                _fake_run("", frozenset({"create_task"})),
                _fake_run("ana@x.test", frozenset()),
                _fake_run("ana@x.test", frozenset({"create_task"}), reason="paused:outsider")):
        await _assert_guarded([WRITE_TOOL], run)


# ── Hermetic: the digest, the card and the migration ────────────────────────

def test_q_e_the_digest_binds_the_five_fields_only() -> None:
    base = {"channel_id": str(uuid.uuid4()), "asker": "ana@x.test",
            "project_id": str(uuid.uuid4()), "title": "Call the supplier",
            "description": "About the price"}
    digest = acts.act_digest(**base)
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert acts.act_digest(**{**base, "asker": " ANA@X.test "}) == digest
    for key in base:
        changed = {**base, key: base[key] + "x"}
        assert acts.act_digest(**changed) != digest, key


def test_the_card_has_the_shape_of_the_spec() -> None:
    from gateway.routes.workflows import park

    assert [o["key"] for o in acts.OPTIONS] == [o["key"] for o in park.OPTIONS]
    assert acts.QUESTION == "Make this task in your personal project?"
    assert len(acts.QUESTION) <= 140
    assert acts.ACT_LIFE.days == 7
    assert acts.asked_by("c1") == "system:team-channel:c1"
    detail = acts.act_detail("Call the supplier", "About the price")
    assert "Title: Call the supplier" in detail and "Description: About the price" in detail


def test_the_task_text_is_checked_and_never_cut() -> None:
    assert acts.clean_task("  Call   the supplier ", " notes ") == ("Call the supplier", "notes")
    for title, description in (("", ""), ("   ", ""), ("x" * 301, ""), ("ok", "y" * 4001),
                               (None, ""), ("ok", 5)):
        with pytest.raises(acts.ActRefused):
            acts.clean_task(title, description)


def _act_migration() -> Path:
    found = [p for p in sorted((_REPO / "infra" / "postgres").glob("*.sql"))
             if "CREATE TABLE IF NOT EXISTS team_channel_acts" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, [p.name for p in found]
    return found[0]


def test_the_migration_is_expand_only() -> None:
    """Q-C and Q-D. The source CHECK widens with NOT VALID and VALIDATE, the
    table has FORCE RLS, and the file never quotes the text that
    ``test_person_asks_r8._migration`` finds 359 by."""
    raw = _act_migration().read_text(encoding="utf-8")
    sql = re.sub(r"--.*", "", raw)
    assert "('align', 'auto', 'person')" not in raw
    assert re.search(r"ADD CONSTRAINT pm_decisions_source\s+CHECK \(source IN "
                     r"\('align', 'auto', 'person', 'channel'\)\) NOT VALID;", sql)
    assert "VALIDATE CONSTRAINT pm_decisions_source;" in sql
    assert "SET LOCAL lock_timeout" in sql
    assert "FORCE  ROW LEVEL SECURITY" in sql
    assert re.search(r"REFERENCES organization \(id\) ON DELETE CASCADE\s+DEFAULT current_setting",
                     sql)
    for state in acts.STATES:
        assert f"'{state}'" in sql, state
    assert not re.search(r"\bGRANT\b", sql)
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN)\b|\bRENAME\b", sql, re.IGNORECASE)


def test_channel_is_a_decision_source() -> None:
    from gateway.routes.projects.decisions import SOURCES

    assert SOURCES == ("align", "auto", "person", "channel")


# ── R8: the world ───────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _email(key: str) -> str:
    return f"{key}.{TAG}@write-as-asker-r8.test"


def _person(p: Any, org: str, key: str, permissions: tuple[str, ...]) -> str:
    uid = _admin_sql(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key))[0]
    for permission in permissions:
        _admin_sql(p, org,
                   "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
                   "set_by, organization_id) VALUES (CAST(:u AS uuid), :perm, 'allow', "
                   "'FO-43c R8', 'seed@write-as-asker-r8.test', CAST(:o AS uuid))",
                   u=uid, perm=permission)
    return uid


def _channel(p: Any, org: str, title: str, keys: list[str], scope: dict[str, Any],
             actions: list[str]) -> str:
    cid = _admin_sql(p, org,
                     "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                     "created_by, state) VALUES (CAST(:o AS uuid), 'email', NULL, :t, "
                     ":m, 'active') RETURNING id::text", t=title, m=MAKER)[0]
    for key in keys:
        _admin_sql(p, org,
                   "INSERT INTO team_channel_participants (organization_id, channel_id, "
                   "address_kind, address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
                   "'email', :a, 'maker')", c=cid, a=_email(key))
    _admin_sql(p, org,
               "INSERT INTO team_channel_policies (organization_id, channel_id, group_subject, "
               "scope, actions, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :s, "
               "CAST(:sc AS jsonb), CAST(:ac AS text[]), :m)", c=cid, s=f"group:{SALES}",
               sc=json.dumps(scope), ac=actions, m=MAKER)
    return cid


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """Org A: Erin, an admin, in a CRM channel whose stored policy names
    ``create_task`` with no ``projects`` app. Ana, Ben and Dan (an admin with
    ``data:org:read``) in a Projects channel that names ``create_task``.
    Org B: Bob."""
    p = promoted
    a, b = p.org_a, p.org_b
    erin = _person(p, a, "erin", ("admin:access:manage", "data:org:read", "feature:crm"))
    ana = _person(p, a, "ana", ("feature:projects",))
    ben = _person(p, a, "ben", ("feature:projects",))
    dan = _person(p, a, "dan", ("feature:projects", "data:org:read", "admin:access:manage"))
    # Fay has no personal project until a park makes one.
    fay = _person(p, a, "fay", ("feature:projects",))
    _person(p, b, "bob", ("feature:projects", "data:org:read"))
    gid = _admin_sql(p, a,
                     "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                     "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=SALES)[0]
    for uid in (erin, ana, ben, dan, fay):
        _admin_sql(p, a,
                   "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
                   "organization_id) VALUES (CAST(:g AS uuid), CAST(:u AS uuid), 'member', "
                   "'seed', CAST(:o AS uuid))", g=gid, u=uid)
    pid = str(uuid.uuid4())
    _admin_sql(p, a,
               "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
               "VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'board', :e, true)",
               id=pid, e=MAKER)
    _admin_sql(p, a,
               "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
               "created_by) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :s, :e)",
               pid=pid, s=f"group:{SALES}", e=MAKER)
    # A stored row that a save refuses: the action with no Projects app.
    ch = _channel(p, a, "Admins", ["erin"], {"apps": ["crm"], "crm_kinds": ["deals"]},
                  ["create_task"])
    ops = _channel(p, a, "Ops floor", ["ana", "ben", "dan", "fay"],
                   {"apps": ["projects"], "projects": [pid]}, ["create_task"])
    w = SimpleNamespace(p=p, a=a, b=b, ch=ch, ops=ops, p1=pid,
                        dsn=p.app_url.render_as_string(hide_password=False),
                        admin_dsn=p.admin_engine.url.render_as_string(hide_password=False))
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM org_group WHERE slug = :s"), {"s": SALES})


@pytest.fixture
def ns(world, monkeypatch):
    """Both flags on for org A, and each event of a capture recorded."""
    from acb_common import get_settings
    from gateway.routes.projects import personal

    monkeypatch.setattr(get_settings(), "team_channels_orgs", world.a, raising=False)
    monkeypatch.setattr(get_settings(), "decisions_orgs", world.a, raising=False)
    world.events = []

    async def _emit(event: str, *_a: Any, **_k: Any) -> None:
        world.events.append(event)

    monkeypatch.setattr(personal, "emit", _emit)
    return world


_SAME = object()


async def _in(w: Any, org: str, fn: Any, *, dsn: str | None = None,
              context: Any = _SAME) -> Any:
    """Run *fn(db)* in one ``tenant_session`` of *org*, as the app role (or
    as the role of *dsn*). The tenant of the context is *org*, or *context*
    when given (None leaves it unbound)."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session

    bound = org if context is _SAME else context
    token = bind_tenant(bound) if bound else clear_tenant()
    try:
        async with tenant_engine_scope(dsn or w.dsn), tenant_session(org) as db:
            return await fn(db)
    finally:
        release_tenant(token)


async def _tag(w: Any, channel: str, key: str) -> Any:
    run = await _in(w, w.a, lambda db: open_tag_run(db, channel, "email", _email(key)))
    assert run is not None and run.asker == _email(key)
    return run


def _counts(w: Any, who: str) -> tuple[int, int, int, int]:
    """The tasks that *who* made, the decisions that *who* decides, the
    acts that *who* asked for, and the personal projects of *who*, in org A,
    as the owner."""
    row = _admin_sql(w.p, w.a,
                     "SELECT (SELECT count(*) FROM pm_tasks WHERE created_by = :e "
                     "        AND organization_id = CAST(:o AS uuid)),"
                     "       (SELECT count(*) FROM pm_decisions WHERE decider = :e "
                     "        AND organization_id = CAST(:o AS uuid)),"
                     "       (SELECT count(*) FROM team_channel_acts WHERE asker = :e "
                     "        AND organization_id = CAST(:o AS uuid)),"
                     "       (SELECT count(*) FROM pm_projects WHERE personal_owner = :e "
                     "        AND organization_id = CAST(:o AS uuid))", e=_email(who))
    return tuple(row)


# ── R8: done-when 2 ─────────────────────────────────────────────────────────

@_DB_GATE
async def test_dw2_an_admin_run_gets_no_write_tool(ns) -> None:
    """Done-when 2 (W3): Erin's run reads as an admin. Her stored policy
    names ``create_task`` with no Projects app, so the scope holds no
    action, and the run gets no write tool. The pin allows none, and the
    guard refuses each."""
    run = await _tag(ns, ns.ch, "erin")
    assert run.scope.reason is None
    assert run.scope.actions == frozenset()
    assert dict(run.write_tools) == {}
    writes = _writes()
    assert writes
    with run.pinned() as pin:
        assert not [t for t in [*writes, WRITE_TOOL] if pin.allows(t)]
    await _assert_guarded([*writes, WRITE_TOOL], run)


@_DB_GATE
async def test_dw2_a_tag_run_with_the_action_gets_the_write_tool(ns) -> None:
    """Done-when 2: Ana's policy names ``create_task`` with Projects. Her run
    gets the write tool and no other write. Dan, an admin reader, gets the
    same actions and nothing more."""
    ana = await _tag(ns, ns.ops, "ana")
    assert ana.scope.actions == frozenset({"create_task"})
    assert set(ana.write_tools) == {WRITE_TOOL}
    # The REAL bound tool: the guard reads its name, and admits it.
    for name, tool in ana.write_tools.items():
        assert tool_name(tool) == name
        await _assert_admitted(name, ana, tool)
    await _assert_admitted(WRITE_TOOL, ana)
    # With no run, the guard withholds the real bound tool.
    withhold, _refuse = channel_tool_guard(None)
    ctx = SimpleNamespace(options={"tools": list(ana.write_tools.values())})

    async def _next() -> None:
        return None

    await withhold.process(ctx, _next)
    assert ctx.options["tools"] == []
    await _assert_guarded(_writes(), ana)
    with ana.pinned() as pin:
        assert not pin.allows(WRITE_TOOL)
    dan = await _tag(ns, ns.ops, "dan")
    assert dan.scope.actions == ana.scope.actions
    assert set(dan.write_tools) == set(ana.write_tools)
    await _assert_guarded(_writes(), dan)
    # The bound tool takes no run at call time, so a call cannot swap it.
    before = _counts(ns, "dan")
    with pytest.raises(TypeError):
        await _in(ns, ns.a, lambda db: ana.write_tools[WRITE_TOOL](
            db, run=dan, title="Swapped", description=""))
    assert _counts(ns, "dan") == before


@_DB_GATE
async def test_dw2_a_workflow_post_never_gets_the_write_tool(ns) -> None:
    """Done-when 2 (W2): a workflow post has no asker. Its scope can name the
    action, and still the run gets no tool, the guard refuses it, and a call
    with the run writes nothing."""
    run = await _in(ns, ns.a, lambda db: open_channel_run(db, ns.ops, _email("ana")))
    assert run is not None and run.asker is None
    assert run.scope.actions == frozenset({"create_task"})
    assert dict(run.write_tools) == {}
    await _assert_guarded([WRITE_TOOL], run)
    before = _counts(ns, "ana")
    said = await _in(ns, ns.a, lambda db: create_task_for_asker(
        db, run=run, title="Not from a post", description=""))
    assert said == NOT_PARKED_TEXT
    assert _counts(ns, "ana") == before


# ── R8: done-when 3 ─────────────────────────────────────────────────────────

@_DB_GATE
async def test_dw3_a_call_parks_one_card_and_one_act(ns) -> None:
    """Done-when 3 (W4): one subject task, one decision and one act."""
    run = await _tag(ns, ns.ops, "ben")
    before = _counts(ns, "ben")
    said = await _in(ns, ns.a, lambda db: run.write_tools[WRITE_TOOL](
        db, title="Call the supplier", description="About the price of steel."))
    assert said == PARKED_TEXT
    assert _counts(ns, "ben")[:3] == (before[0] + 1, before[1] + 1, before[2] + 1)
    assert _counts(ns, "ben")[3] == 1
    assert "pm.task.created" not in ns.events

    act = _admin_sql(ns.p, ns.a,
                     "SELECT id::text, channel_id::text, decision_id::text, write_digest, "
                     "project_id::text, title, description, state, task_id "
                     "FROM team_channel_acts WHERE asker = :e", e=_email("ben"))
    act_id, channel, decision_id, digest, project, title, description, state, task_id = act
    assert (channel, title, description, state, task_id) == (
        ns.ops, "Call the supplier", "About the price of steel.", "parked", None)
    assert digest == acts.act_digest(channel_id=channel, asker=_email("ben"),
                                     project_id=project, title=title,
                                     description=description)
    owner = _admin_sql(ns.p, ns.a, "SELECT personal_owner FROM pm_projects "
                                   "WHERE id = CAST(:pid AS uuid)", pid=project)[0]
    assert owner == _email("ben")

    d = _admin_sql(ns.p, ns.a,
                   "SELECT decider, source, asked_by, question, payload, options, subject_id::text, "
                   "expires_at - created_at FROM pm_decisions WHERE id = CAST(:d AS uuid)",
                   d=decision_id)
    assert (d[0], d[1], d[2], d[3]) == (_email("ben"), "channel",
                                        f"system:team-channel:{ns.ops}", acts.QUESTION)
    assert d[4] == {"act_id": act_id, "channel_id": ns.ops, "write_digest": digest}
    assert [o["key"] for o in d[5]] == ["yes", "no"]
    assert d[7].days == 7

    task = _admin_sql(ns.p, ns.a,
                      "SELECT title, description, source, project_id::text, created_by "
                      "FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=d[6])
    assert (task[0], task[2], task[3], task[4]) == (acts.QUESTION, "automation", project,
                                                    _email("ben"))
    assert "Call the supplier" in task[1] and "About the price of steel." in task[1]
    # The personal project is private: no grant names the org or a group.
    grants = _admin_sql(ns.p, ns.a,
                        "SELECT array_agg(subject) FROM pm_project_grants "
                        "WHERE project_id = CAST(:pid AS uuid)", pid=project)[0]
    assert grants == [_email("ben")]


@_DB_GATE
async def test_dw3_either_flag_off_writes_nothing(ns, monkeypatch) -> None:
    """Done-when 3 (W5): with ``DECISIONS_ORGS`` or ``TEAM_CHANNELS_ORGS``
    off for the org, the park writes nothing."""
    from acb_common import get_settings

    run = await _tag(ns, ns.ops, "ana")
    before = _counts(ns, "ana")
    for flag in ("decisions_orgs", "team_channels_orgs"):
        with monkeypatch.context() as m:
            m.setattr(get_settings(), flag, "", raising=False)
            said = await _in(ns, ns.a, lambda db: create_task_for_asker(
                db, run=run, title="Off", description=""))
            assert said == NOT_PARKED_TEXT, flag
            got = await _in(ns, ns.a, lambda db: acts.park_act(db, run, title="Off"))
            assert got is None, flag
        assert _counts(ns, "ana") == before, flag
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw3_a_refusal_writes_nothing(ns) -> None:
    """A bad title, a session of another org and a policy that lost the
    action each park nothing. The savepoint takes back each row."""
    run = await _tag(ns, ns.ops, "ana")
    before = _counts(ns, "ana")
    for title in ("", "x" * 301):
        said = await _in(ns, ns.a, lambda db, t=title: create_task_for_asker(
            db, run=run, title=t, description=""))
        assert said == NOT_PARKED_TEXT
    with pytest.raises(acts.ActRefused) as caught:
        await _in(ns, ns.b, lambda db: acts.park_act(db, run, title="Other org"))
    assert caught.value.reason == acts.WRONG_ORG
    _admin_sql(ns.p, ns.a, "UPDATE team_channel_policies SET actions = '{}' "
                           "WHERE channel_id = CAST(:c AS uuid)", c=ns.ops)
    try:
        with pytest.raises(acts.ActRefused) as caught:
            await _in(ns, ns.a, lambda db: acts.park_act(db, run, title="Lost"))
        assert caught.value.reason == acts.NOT_ALLOWED
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE team_channel_policies SET actions = '{create_task}' "
                               "WHERE channel_id = CAST(:c AS uuid)", c=ns.ops)
    assert _counts(ns, "ana") == before


@_DB_GATE
async def test_dw3_a_refusal_inside_the_savepoint_leaves_no_row(ns, monkeypatch) -> None:
    """S1: ``ask_decision`` refuses AFTER the personal project and the
    subject task exist in the transaction. The savepoint takes them back:
    Fay keeps no task, no decision, no act and no personal project, and the
    tool tells the model that nothing was made."""
    from gateway.routes.projects import decisions

    calls: list[str] = []

    async def _refuse(db: Any, **kw: Any) -> Any:
        made = (await db.execute(text(
            "SELECT count(*) FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
            {"t": kw["task_id"]})).scalar()
        calls.append(f"task rows {made}")
        raise decisions.DecisionRefused("decider_cannot_open", "refused for the test")

    monkeypatch.setattr(decisions, "ask_decision", _refuse)
    run = await _tag(ns, ns.ops, "fay")
    before = _counts(ns, "fay")
    assert before == (0, 0, 0, 0)
    said = await _in(ns, ns.a, lambda db: run.write_tools[WRITE_TOOL](
        db, title="Inside the savepoint", description="It never stays."))
    assert said == NOT_PARKED_TEXT
    # The refusal came after the first write, inside the savepoint.
    assert calls == ["task rows 1"]
    assert _counts(ns, "fay") == before
    with pytest.raises(decisions.DecisionRefused):
        await _in(ns, ns.a, lambda db: acts.park_act(db, run, title="Again"))
    assert _counts(ns, "fay") == before


@_DB_GATE
async def test_dw3_a_context_of_no_org_or_of_org_b_parks_nothing(ns) -> None:
    """W7: the session binds org A, and the tenant of the context is unbound
    or org B. The park refuses before its first write."""
    run = await _tag(ns, ns.ops, "ana")
    before = _counts(ns, "ana")
    for context in (None, ns.b):
        with pytest.raises(acts.ActRefused) as caught:
            await _in(ns, ns.a, lambda db: acts.park_act(db, run, title="Wrong context"),
                      context=context)
        assert caught.value.reason == acts.WRONG_ORG, context
        said = await _in(ns, ns.a, lambda db: run.write_tools[WRITE_TOOL](
            db, title="Wrong context", description=""), context=context)
        assert said == NOT_PARKED_TEXT, context
    assert _counts(ns, "ana") == before


# ── R8: done-when 6, the 2a half ────────────────────────────────────────────

def _user(email: str, org: str, permissions: list[str]) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, access=build_access(permissions),
                       organization_id=org)


async def _park(w: Any, key: str, title: str) -> Any:
    run = await _tag(w, w.ops, key)
    return await _in(w, w.a, lambda db: acts.park_act(db, run, title=title))


@_DB_GATE
async def test_dw6_no_one_but_the_asker_answers_the_card(ns) -> None:
    """Done-when 6: another member, an admin with ``data:org:read`` and a
    member of org B get 404. The decision stays open."""
    from fastapi import HTTPException
    from gateway.routes.projects.decisions import answer_decision

    parked = await _park(ns, "ana", "Only Ana answers")
    for who, org, perms in (("ben", ns.a, ["feature:projects"]),
                            ("dan", ns.a, ["feature:projects", "data:org:read"]),
                            ("bob", ns.b, ["feature:projects", "data:org:read"])):
        user = _user(_email(who), org, perms)
        with pytest.raises(HTTPException) as caught:
            await _in(ns, org, lambda db, u=user: answer_decision(
                db, u, parked.decision_id, "yes", None))
        assert caught.value.status_code == 404, who
    row = _admin_sql(ns.p, ns.a, "SELECT answered_at FROM pm_decisions "
                                 "WHERE id = CAST(:d AS uuid)", d=parked.decision_id)
    assert row[0] is None


@_DB_GATE
async def test_dw6_an_act_of_org_a_is_not_read_in_org_b(ns, app_engine) -> None:  # noqa: F811
    """Done-when 6, the 2a half: a session of org B reads no act of org A,
    under FORCE RLS, as the app role."""
    parked = await _park(ns, "ana", "Stays in org A")
    with app_engine.begin() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
        assert tuple(role) == (False, False)
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.b})
        assert c.execute(text("SELECT count(*) FROM team_channel_acts")).scalar() == 0
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": ns.a})
        assert c.execute(text("SELECT count(*) FROM team_channel_acts WHERE id = "
                              "CAST(:i AS uuid)"), {"i": parked.act_id}).scalar() == 1
    assert await _in(ns, ns.b, lambda db: acts.read_act(db, parked.act_id)) is None
    got = await _in(ns, ns.a, lambda db: acts.read_act(db, parked.act_id))
    assert got is not None and got["state"] == "parked" and got["task_id"] is None


@_DB_GATE
async def test_dw6_the_org_clause_of_read_act_holds_without_rls(ns) -> None:
    """W6: on the admin engine, which skips RLS, the org clause of
    ``acts.read_act`` alone keeps an act of org A out of org B."""
    parked = await _park(ns, "ana", "The org clause")
    with ns.p.admin_engine.connect() as c:
        role = c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).scalar()
    assert role is True, "the admin engine must skip RLS, or this test proves nothing"
    assert await _in(ns, ns.b, lambda db: acts.read_act(db, parked.act_id),
                     dsn=ns.admin_dsn) is None
    got = await _in(ns, ns.a, lambda db: acts.read_act(db, parked.act_id), dsn=ns.admin_dsn)
    assert got is not None and got["id"] == parked.act_id
