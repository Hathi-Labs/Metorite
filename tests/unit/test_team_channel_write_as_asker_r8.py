"""FO-43c-2a and FO-43c-2b: a write from a tag parks for the asker, and the
settle makes it as the asker (tasks 6099 and 6100).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the FO-43c
block (done-when 2) and the FO-43c-2 block (done-whens 1 to 7, Q-A to Q-H).
``front_office_apps.md`` §2.7 rule 3a. FO-43c-2a builds the park, and
FO-43c-2b builds the settle (``team_channels/settle.py``).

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
* Done-when 4 (2b). A ``yes`` from the asker makes ONE task. The asker made
  it, in the personal project, and it sends ``pm.task.created``. A second
  pass, a redelivery and two passes at once make no second task. The tick of
  the workflow scheduler settles it with ``WORKFLOW_UNATTENDED_ORGS`` empty.
* Done-when 5 (2b). A ``no``, expiry, a changed digest, a suspended asker, an
  asker who moved to org B, a lost ``feature:projects``, a project that is
  not personal and a decider who is not the asker make no task. Each settle
  test runs with ``resolve_session_access`` patched to raise.
* Done-when 6 (the 2b half). A pass of org B leaves an act of org A parked,
  under RLS and on the admin engine. Each read of the settle names the
  bound org on its own.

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
| X1 | ``acts._CLAIM_SQL`` drops ``AND state = 'parked'`` (no compare-and-set) | ``test_dw4_a_yes_from_the_asker_makes_one_task``, ``test_dw4_two_passes_at_once_make_one_task`` | yes, 2026-12-11 |
| X2 | ``settle_act`` takes a ``no`` as a ``yes`` | ``test_dw5_no_and_expiry_make_no_task`` | yes, 2026-12-11 |
| X3 | ``settle_act`` drops the expiry branch | ``test_dw5_no_and_expiry_make_no_task`` | yes, 2026-12-11 |
| X4 | ``settle_act`` drops the check that the decider is the asker | ``test_dw5_a_yes_from_another_decider_makes_no_task`` | yes, 2026-12-11 |
| X5 | ``_make_task`` drops the digest check | ``test_dw5_a_changed_digest_makes_no_task`` | yes, 2026-12-11 |
| X6 | ``_make_task`` drops the active member check | ``test_dw5_a_suspended_asker_makes_no_task``, ``test_dw5_a_moved_asker_makes_no_task`` | yes, 2026-12-11 |
| X7 | ``_make_task`` drops the check of ``feature:projects`` | ``test_dw5_a_lost_projects_feature_makes_no_task`` | yes, 2026-12-11 |
| X8 | ``_make_task`` drops the check of the personal project | ``test_dw5_a_project_that_is_not_personal_makes_no_task`` | yes, 2026-12-11 |
| X9 | ``settle_allowed`` drops ``DECISIONS_ORGS`` | ``test_q_b_the_settle_opens_only_with_both_flags``, ``test_dw5_either_flag_off_settles_nothing`` | yes, 2026-12-11 |
| X10 | ``_make_task`` passes ``announce=False`` | ``test_dw4_a_yes_from_the_asker_makes_one_task``, ``test_team_channel_structure.py::test_fo43c2_the_park_is_the_one_quiet_capture_of_the_package`` | yes, 2026-12-11 |
| X11 | ``acts._PARKED_SQL`` drops ``a.organization_id = <bound org>`` | ``test_dw6_an_act_of_org_a_never_settles_in_org_b`` | yes, 2026-12-11 |
| X11b | ``acts._PARKED_SQL`` drops ``d.organization_id = <bound org>`` from the join | none: it survives. The act clause already keeps each act in its org, and the decision of an act is in the same org. It is defence in depth, and no test holds it | yes, 2026-12-11, stays green |
| X12 | ``settle._DECISION_SQL`` drops ``organization_id = <bound org>`` | ``test_dw6_an_act_of_org_a_never_settles_in_org_b`` | yes, 2026-12-11 |
| X13 | ``settle_act`` drops the org check of the act row | ``test_dw6_an_act_of_org_a_never_settles_in_org_b`` | yes, 2026-12-11 |
| X14 | ``_make_task`` calls ``resolve_session_access`` | each settle test (the ``no_rsa`` fixture), and ``test_team_channel_structure.py`` | yes, 2026-12-11 |
| X15 | ``acts._PARKED_SQL`` lists each parked act, ready or not (the readiness filter of the join removed) | ``test_p2_open_cards_never_hold_back_a_newer_yes`` | yes, 2026-12-11 |
| X16 | ``settle_org`` drops ``_end_failed``, so a failed act stays parked | ``test_p2_a_settle_that_raises_ends_the_act_refused`` | yes, 2026-12-11 |
| X17 | ``settle_org`` drops the check of ``current_tenant()`` | ``test_r5_a_context_of_no_org_or_of_org_b_settles_nothing`` | yes, 2026-12-11 |
| OWN_EVENT | ``_make_task`` checks the personal project after ``create_personal_task`` | ``test_dw5_a_project_that_is_not_personal_makes_no_task`` | yes, 2026-12-11 |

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
from gateway.team_channels import acts, policy, settle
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
from tests.unit._tenant_ladder import tenant_engine_scope, triggers_off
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
    # FO-43c-2b: Gil moves to org B, Hal is suspended and Ivy loses Projects,
    # each after the park.
    gil = _person(p, a, "gil", ("feature:projects",))
    hal = _person(p, a, "hal", ("feature:projects",))
    ivy = _person(p, a, "ivy", ("feature:projects",))
    _person(p, b, "bob", ("feature:projects", "data:org:read"))
    gid = _admin_sql(p, a,
                     "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                     "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=SALES)[0]
    for uid in (erin, ana, ben, dan, fay, gil, hal, ivy):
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
    ops = _channel(p, a, "Ops floor", ["ana", "ben", "dan", "fay", "gil", "hal", "ivy"],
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


# ══ FO-43c-2b: the settle as the asker (task 6100) ══════════════════════════

def test_q_b_the_settle_opens_only_with_both_flags(monkeypatch) -> None:
    """Q-B (X9): ``settle_allowed`` needs ``TEAM_CHANNELS_ORGS`` AND
    ``DECISIONS_ORGS``. ``WORKFLOW_UNATTENDED_ORGS`` never decides."""
    from acb_common import get_settings

    org = str(uuid.uuid4())
    s = get_settings()
    monkeypatch.setattr(s, "workflow_unattended_orgs", "*", raising=False)
    for tc, dec, want in (("", "", False), (org, "", False), ("", org, False),
                          (org, org, True), ("*", "*", True)):
        monkeypatch.setattr(s, "team_channels_orgs", tc, raising=False)
        monkeypatch.setattr(s, "decisions_orgs", dec, raising=False)
        assert settle.settle_allowed(org) is want, (tc, dec)
    assert settle.settle_allowed("") is False


async def test_the_moves_of_the_settle_take_only_their_states() -> None:
    """``acts.end_act`` ends a parked or running act as refused or expired,
    and nothing else."""
    for frm, to in (("parked", "done"), ("done", "refused"), ("running", "parked")):
        with pytest.raises(ValueError):
            await acts.end_act(None, str(uuid.uuid4()), from_state=frm, to_state=to)


@pytest.fixture
def no_rsa(monkeypatch):
    """Done-when 5 (D-CHT-2): ``resolve_session_access`` raises, in its
    module and in each loaded module that holds the name."""
    import sys

    import acb_auth.access as access

    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the settle called resolve_session_access")

    monkeypatch.setattr(access, "resolve_session_access", _boom)
    for name, module in list(sys.modules.items()):
        if (name.startswith(("gateway", "acb_auth")) and module is not None
                and hasattr(module, "resolve_session_access")):
            monkeypatch.setattr(module, "resolve_session_access", _boom)


async def _pass(org: str, context: Any = _SAME) -> list[Any]:
    """One pass of ``settle.settle_org`` in its own ``tenant_session(org)``.
    With no *context*, it is ``team_channel_settle_pass.settle_pass``, the
    pass that the scheduler runs. *context* binds another context tenant
    (None leaves it unbound). The caller holds the engine scope."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session
    from gateway.team_channel_settle_pass import settle_pass

    if context is _SAME:
        return await settle_pass(org)
    token = bind_tenant(context) if context else clear_tenant()
    try:
        async with tenant_session(org) as db:
            return await settle.settle_org(db, org)
    finally:
        release_tenant(token)


async def _settle(w: Any, org: str, *, dsn: str | None = None,
                  context: Any = _SAME) -> list[Any]:
    """One pass of ``settle.settle_org`` as the app role (or as the role of
    *dsn*)."""
    async with tenant_engine_scope(dsn or w.dsn):
        return await _pass(org, context)


def _mine(results: list[Any], act_id: str) -> Any:
    got = [r for r in results if r.act_id == act_id]
    assert len(got) <= 1
    return got[0] if got else None


def _act_row(w: Any, act_id: str) -> Any:
    return _admin_sql(w.p, w.a,
                      "SELECT state, task_id::text, settled_at FROM team_channel_acts "
                      "WHERE id = CAST(:i AS uuid)", i=act_id)


def _made(w: Any, who: str, title: str) -> list[Any]:
    """The tasks of org A named *title* that *who* made, as the owner."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.a})
        return c.execute(text(
            "SELECT id::text, created_by, project_id::text, description, source "
            "FROM pm_tasks WHERE title = :t AND organization_id = CAST(:o AS uuid)"),
            {"t": title, "o": w.a}).fetchall()


def _forge_decision(w: Any, sql: str, **params: Any) -> None:
    """Change a decision row as the owner. The guard trigger of migration 332
    refuses each such change for each role, so the write skips the triggers
    of ``pm_decisions`` for this one statement (as ``test_auto_park._expire``
    does). Production code can never do this, so it tests the settle's own
    checks."""
    with w.p.admin_engine.begin() as c, triggers_off(c, "pm_decisions"):
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.a})
        c.execute(text(sql), params)


async def _answer(w: Any, parked: Any, key: str, who: str = "") -> None:
    from gateway.routes.projects.decisions import answer_decision

    user = _user(_email(who), w.a, ["feature:projects"])
    await _in(w, w.a, lambda db: answer_decision(db, user, parked.decision_id, key, None))


def _title(word: str) -> str:
    return f"{word} {uuid.uuid4().hex[:6]}"


@_DB_GATE
async def test_dw4_a_yes_from_the_asker_makes_one_task(ns, no_rsa) -> None:
    """Done-when 4 (X1, X10): a yes from Ana makes ONE task. Ana made it,
    in her personal project, with the planned text, and it announces itself.
    A second pass and a redelivery of the same act make none."""
    title = _title("Order the steel")
    parked = await _park(ns, "ana", title)
    await _answer(ns, parked, "yes", "ana")
    ns.events.clear()
    got = _mine(await _settle(ns, ns.a), parked.act_id)
    assert got is not None and (got.state, got.reason) == ("done", settle.MADE)
    tasks = _made(ns, "ana", title)
    assert len(tasks) == 1
    task_id, created_by, project, description, source = tasks[0]
    assert (task_id, created_by, project, source) == (
        got.task_id, _email("ana"), parked.project_id, "manual")
    assert description == ""
    owner = _admin_sql(ns.p, ns.a, "SELECT personal_owner FROM pm_projects "
                                   "WHERE id = CAST(:pid AS uuid)", pid=project)[0]
    assert owner == _email("ana")
    state, act_task, settled_at = _act_row(ns, parked.act_id)
    assert (state, act_task) == ("done", task_id) and settled_at is not None
    assert ns.events == ["pm.task.created"]
    # A second pass finds no parked act.
    assert _mine(await _settle(ns, ns.a), parked.act_id) is None
    # A redelivery of the act row: the compare-and-set lets nothing through.
    act = {"id": parked.act_id, "organization_id": ns.a, "decision_id": parked.decision_id,
           "asker": _email("ana")}
    again = await _in(ns, ns.a, lambda db: settle.settle_act(db, ns.a, act))
    assert (again.state, again.reason) == (None, settle.LOST)
    assert len(_made(ns, "ana", title)) == 1
    assert ns.events == ["pm.task.created"]


@_DB_GATE
async def test_dw4_two_passes_at_once_make_one_task(ns, no_rsa) -> None:
    """Done-when 4 (X1): two settles of the same org at the same time make
    one task. The loser of the compare-and-set writes nothing."""
    import asyncio

    title = _title("Book the crane")
    parked = await _park(ns, "ben", title)
    await _answer(ns, parked, "yes", "ben")
    # Each pass has its own session and its own bound context.
    async with tenant_engine_scope(ns.dsn):
        one, two = await asyncio.gather(_pass(ns.a), _pass(ns.a))
    states = sorted(str(r.state) for r in (_mine(one, parked.act_id), _mine(two, parked.act_id))
                    if r is not None)
    assert states.count("done") == 1 and set(states) <= {"done", "None"}
    assert len(_made(ns, "ben", title)) == 1


@_DB_GATE
async def test_dw4_the_scheduler_tick_settles_the_act(ns, no_rsa, monkeypatch) -> None:
    """Q-B: the tick of the workflow scheduler settles the act, with
    ``WORKFLOW_UNATTENDED_ORGS`` empty."""
    from acb_common import get_settings
    from acb_common.db import clear_tenant, release_tenant
    from gateway.routes.workflows import scheduler

    monkeypatch.setattr(get_settings(), "workflow_unattended_orgs", "", raising=False)
    title = _title("Pay the hauler")
    parked = await _park(ns, "ana", title)
    await _answer(ns, parked, "yes", "ana")
    token = clear_tenant()
    try:
        async with tenant_engine_scope(ns.dsn):
            ended = await scheduler.scan_channel_acts()
    finally:
        release_tenant(token)
    assert ended >= 1
    assert _act_row(ns, parked.act_id)[0] == "done"
    assert len(_made(ns, "ana", title)) == 1


@_DB_GATE
async def test_dw5_no_and_expiry_make_no_task(ns, no_rsa) -> None:
    """Done-when 5 (X2, X3): a no ends the act ``refused``, and expiry ends it
    ``expired``. Neither makes a task. An open card waits, and the pass does
    not list it."""
    no, late, open_ = _title("Say no"), _title("Too late"), _title("Still open")
    p_no = await _park(ns, "ana", no)
    p_late = await _park(ns, "ana", late)
    p_open = await _park(ns, "ana", open_)
    await _answer(ns, p_no, "no", "ana")
    _forge_decision(ns, "UPDATE pm_decisions SET created_at = now() - interval '2 hours', "
                        "expires_at = now() - interval '1 second' "
                        "WHERE id = CAST(:d AS uuid)", d=p_late.decision_id)
    results = await _settle(ns, ns.a)
    assert (_mine(results, p_no.act_id).state, _mine(results, p_no.act_id).reason) == (
        "refused", settle.DECLINED)
    assert (_mine(results, p_late.act_id).state, _mine(results, p_late.act_id).reason) == (
        "expired", settle.EXPIRED)
    # An open card is not ready, so the pass does not list it.
    assert _mine(results, p_open.act_id) is None
    for parked, state in ((p_no, "refused"), (p_late, "expired"), (p_open, "parked")):
        row = _act_row(ns, parked.act_id)
        assert (row[0], row[1]) == (state, None)
        assert (row[2] is None) == (state == "parked")
    for title in (no, late, open_):
        assert _made(ns, "ana", title) == []
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw5_a_yes_from_another_decider_makes_no_task(ns, no_rsa) -> None:
    """X4: the decision row names Ben as the decider and holds his yes, and
    the act is Ana's. The settle refuses it: the decider must be the asker."""
    title = _title("Not Ben's card")
    parked = await _park(ns, "ana", title)
    _forge_decision(ns,
               "UPDATE pm_decisions SET decider = :b, answered_by = :b, answer_key = 'yes', "
               "answered_at = now() WHERE id = CAST(:d AS uuid)",
               b=_email("ben"), d=parked.decision_id)
    got = _mine(await _settle(ns, ns.a), parked.act_id)
    assert (got.state, got.reason) == ("refused", settle.NOT_THE_ASKER)
    assert _made(ns, "ana", title) == [] and _made(ns, "ben", title) == []
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw5_a_changed_digest_makes_no_task(ns, no_rsa) -> None:
    """Done-when 5 (X5, Q-E): a changed title in the act, or a changed digest
    in the payload, voids the act after the yes."""
    t1, t2 = _title("Digest one"), _title("Digest two")
    p1 = await _park(ns, "ana", t1)
    p2 = await _park(ns, "ana", t2)
    for parked in (p1, p2):
        await _answer(ns, parked, "yes", "ana")
    _admin_sql(ns.p, ns.a, "UPDATE team_channel_acts SET title = :t WHERE id = CAST(:i AS uuid)",
               t=t1 + " changed", i=p1.act_id)
    _forge_decision(ns,
               "UPDATE pm_decisions SET payload = jsonb_set(payload, '{write_digest}', "
               "to_jsonb(CAST(:g AS text))) WHERE id = CAST(:d AS uuid)",
               g="0" * 64, d=p2.decision_id)
    results = await _settle(ns, ns.a)
    for parked, title in ((p1, t1 + " changed"), (p2, t2)):
        got = _mine(results, parked.act_id)
        assert (got.state, got.reason) == ("refused", settle.DIGEST_CHANGED)
        assert _act_row(ns, parked.act_id)[:2] == ("refused", None)
        assert _made(ns, "ana", title) == []
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw5_a_project_that_is_not_personal_makes_no_task(ns, no_rsa) -> None:
    """X8: the act names the shared board, with a digest that matches it. The
    settle makes the task only in the personal project of the asker."""
    title = _title("Into the board")
    parked = await _park(ns, "ana", title)
    digest = acts.act_digest(channel_id=ns.ops, asker=_email("ana"), project_id=ns.p1,
                             title=title, description="")
    _admin_sql(ns.p, ns.a, "UPDATE team_channel_acts SET project_id = CAST(:pid AS uuid), "
                           "write_digest = :g WHERE id = CAST(:i AS uuid)",
               pid=ns.p1, g=digest, i=parked.act_id)
    _forge_decision(ns,
               "UPDATE pm_decisions SET payload = jsonb_set(payload, '{write_digest}', "
               "to_jsonb(CAST(:g AS text))) WHERE id = CAST(:d AS uuid)", g=digest, d=parked.decision_id)
    await _answer(ns, parked, "yes", "ana")
    got = _mine(await _settle(ns, ns.a), parked.act_id)
    assert (got.state, got.reason) == ("refused", settle.NOT_PERSONAL)
    assert _made(ns, "ana", title) == []
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw5_a_suspended_asker_makes_no_task(ns, no_rsa) -> None:
    """Done-when 5 (X6): Hal is suspended after his yes. No task."""
    title = _title("Suspended")
    parked = await _park(ns, "hal", title)
    await _answer(ns, parked, "yes", "hal")
    _admin_sql(ns.p, ns.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
               e=_email("hal"))
    try:
        got = _mine(await _settle(ns, ns.a), parked.act_id)
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE app_user SET status = 'active' WHERE email = :e",
                   e=_email("hal"))
    assert (got.state, got.reason) == ("refused", settle.NOT_MEMBER)
    assert _made(ns, "hal", title) == []
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw5_a_moved_asker_makes_no_task(ns, no_rsa) -> None:
    """Done-when 5 (X6): Gil moves to org B after his yes. No task in either
    org."""
    title = _title("Moved")
    parked = await _park(ns, "gil", title)
    await _answer(ns, parked, "yes", "gil")
    _admin_sql(ns.p, ns.a, "UPDATE app_user SET organization_id = CAST(:b AS uuid) "
                           "WHERE email = :e", b=ns.b, e=_email("gil"))
    try:
        got = _mine(await _settle(ns, ns.a), parked.act_id)
    finally:
        _admin_sql(ns.p, ns.a, "UPDATE app_user SET organization_id = CAST(:o AS uuid) "
                               "WHERE email = :e", e=_email("gil"))
    assert (got.state, got.reason) == ("refused", settle.NOT_MEMBER)
    assert _made(ns, "gil", title) == []
    found = _admin_sql(ns.p, ns.b, "SELECT count(*) FROM pm_tasks WHERE title = :t", t=title)
    assert found[0] == 0
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw5_a_lost_projects_feature_makes_no_task(ns, no_rsa) -> None:
    """Done-when 5 (X7): Ivy loses ``feature:projects`` after her yes."""
    title = _title("No Projects")
    parked = await _park(ns, "ivy", title)
    await _answer(ns, parked, "yes", "ivy")
    _admin_sql(ns.p, ns.a,
               "UPDATE user_permission_override SET effect = 'deny' WHERE permission = "
               "'feature:projects' AND user_id = (SELECT id FROM app_user WHERE email = :e)",
               e=_email("ivy"))
    try:
        got = _mine(await _settle(ns, ns.a), parked.act_id)
    finally:
        _admin_sql(ns.p, ns.a,
                   "UPDATE user_permission_override SET effect = 'allow' WHERE permission = "
                   "'feature:projects' AND user_id = (SELECT id FROM app_user WHERE email = :e)",
                   e=_email("ivy"))
    assert (got.state, got.reason) == ("refused", settle.NO_PROJECTS)
    assert _made(ns, "ivy", title) == []
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_dw5_either_flag_off_settles_nothing(ns, no_rsa, monkeypatch) -> None:
    """Q-B (X9): with ``TEAM_CHANNELS_ORGS`` or ``DECISIONS_ORGS`` off for the
    org, a yes waits, and no task exists."""
    from acb_common import get_settings

    title = _title("Flag off")
    parked = await _park(ns, "ana", title)
    await _answer(ns, parked, "yes", "ana")
    for flag in ("decisions_orgs", "team_channels_orgs"):
        with monkeypatch.context() as m:
            m.setattr(get_settings(), flag, "", raising=False)
            assert await _settle(ns, ns.a) == [], flag
        assert _act_row(ns, parked.act_id)[0] == "parked", flag
    assert _made(ns, "ana", title) == []
    assert "pm.task.created" not in ns.events
    assert _mine(await _settle(ns, ns.a), parked.act_id).state == "done"


@_DB_GATE
async def test_dw6_an_act_of_org_a_never_settles_in_org_b(ns, no_rsa, monkeypatch) -> None:
    """Done-when 6, the settle half (X11, X12, X13): both flags hold both
    orgs. A pass of org B leaves the act of org A parked, as the app role
    under RLS and on the admin engine that skips RLS. Each read of the settle
    names the bound org on its own."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "team_channels_orgs", f"{ns.a},{ns.b}", raising=False)
    monkeypatch.setattr(get_settings(), "decisions_orgs", f"{ns.a},{ns.b}", raising=False)
    title = _title("Stays in org A")
    parked = await _park(ns, "ana", title)
    await _answer(ns, parked, "yes", "ana")
    for dsn in (ns.dsn, ns.admin_dsn):
        assert _mine(await _settle(ns, ns.b, dsn=dsn), parked.act_id) is None
        assert _act_row(ns, parked.act_id)[0] == "parked"
    # The org clause of each read holds on the admin engine, alone.
    listed = await _in(ns, ns.b, lambda db: acts.parked_acts(db, 10_000), dsn=ns.admin_dsn)
    assert parked.act_id not in {r["id"] for r in listed}
    act = await _in(ns, ns.a, lambda db: acts.read_act(db, parked.act_id))
    act = {**act, "organization_id": ns.a}
    assert await _in(ns, ns.b, lambda db: settle.read_decision(db, act),
                     dsn=ns.admin_dsn) is None
    # An act row of org A handed to a pass of org B: it never touches it.
    got = await _in(ns, ns.b, lambda db: settle.settle_act(db, ns.b, act), dsn=ns.admin_dsn)
    assert (got.state, got.reason) == (None, settle.WRONG_ORG)
    assert _act_row(ns, parked.act_id)[0] == "parked"
    assert _made(ns, "ana", title) == []
    # The pass of org A settles it.
    assert _mine(await _settle(ns, ns.a), parked.act_id).state == "done"
    assert len(_made(ns, "ana", title)) == 1


@_DB_GATE
async def test_p2_open_cards_never_hold_back_a_newer_yes(ns, no_rsa, monkeypatch) -> None:
    """X15: the batch holds 2 acts, and more open cards than that are older.
    A newer act with a yes still settles in one pass, because the read lists
    only the acts whose decision is ready."""
    await _settle(ns, ns.a)  # settle each act that is ready now
    for n in range(3):
        await _park(ns, "ben", _title(f"Open card {n}"))
    title = _title("The newer yes")
    parked = await _park(ns, "ben", title)
    await _answer(ns, parked, "yes", "ben")
    monkeypatch.setattr(acts, "SETTLE_BATCH", 2)
    got = _mine(await _settle(ns, ns.a), parked.act_id)
    assert got is not None and (got.state, got.reason) == ("done", settle.MADE)
    assert len(_made(ns, "ben", title)) == 1


@_DB_GATE
async def test_p2_a_settle_that_raises_ends_the_act_refused(ns, no_rsa, monkeypatch) -> None:
    """X16: ``create_personal_task`` raises a RuntimeError after the claim.
    The savepoint takes back the claim, and a second savepoint ends the act
    ``refused`` (``settle_failed``). No task exists, and a second pass does
    nothing with the act."""
    from gateway.routes.projects import personal

    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("a fault for the test")

    title = _title("Poison")
    parked = await _park(ns, "ana", title)
    await _answer(ns, parked, "yes", "ana")
    monkeypatch.setattr(personal, "create_personal_task", _boom)
    got = _mine(await _settle(ns, ns.a), parked.act_id)
    assert got is not None and (got.state, got.reason) == ("refused", settle.SETTLE_FAILED)
    row = _act_row(ns, parked.act_id)
    assert (row[0], row[1]) == ("refused", None) and row[2] is not None
    assert _mine(await _settle(ns, ns.a), parked.act_id) is None
    assert _act_row(ns, parked.act_id)[0] == "refused"
    assert _made(ns, "ana", title) == []
    assert "pm.task.created" not in ns.events


@_DB_GATE
async def test_r5_a_context_of_no_org_or_of_org_b_settles_nothing(ns, no_rsa) -> None:
    """X17: the session binds org A, and the context tenant is unbound or
    org B. ``settle_org`` reads and writes nothing, and the yes waits."""
    title = _title("Wrong context")
    parked = await _park(ns, "ana", title)
    await _answer(ns, parked, "yes", "ana")
    for context in (None, ns.b):
        assert await _settle(ns, ns.a, context=context) == [], context
        assert _act_row(ns, parked.act_id)[0] == "parked", context
    assert _made(ns, "ana", title) == []
    assert _mine(await _settle(ns, ns.a), parked.act_id).state == "done"
