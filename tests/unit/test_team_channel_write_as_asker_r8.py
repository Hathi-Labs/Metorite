"""FO-43c: the guard half of done-when 2, and the default of no action (task 5513).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the FO-43c
block (done-when 2 and the defaults Q1 and Q2), and ``front_office_apps.md``
§2.7 rule 3a. Rule 3a itself is FO-43c-2 (task 6067). It waits on the owner,
and this file does not build it.

What this file proves now:

* No action exists. ``policy.ACTIONS`` is empty, so ``check_actions`` refuses
  each name, and the route answers 422 (Q1).
* A channel run never gets a write tool. The guard pair of
  ``run_tools.channel_tool_guard`` withholds each tool of
  ``skill_families.SKILL_FAMILIES`` that is not on ``CHANNEL_RUN_TOOLS``, and
  it refuses a call of one. That holds when the reader is an admin.
* No tool of ``CHANNEL_RUN_TOOLS`` is a write.

* **Hermetic**: the closed list, the route answer and the tool list.
* **R8** (a REAL Postgres): a tag run as Erin, an admin with
  ``admin:access:manage`` and ``data:org:read``, through ``tenant_session``
  under FORCE RLS.

Mutation table (R7).

| # | Mutation | Test that fails | Run |
|---|---|---|---|
| W1 | ``policy.ACTIONS`` holds ``create_task`` | ``test_dw2_check_actions_refuses_each_name_with_a_422`` | yes, 2026-12-10 |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_channel_write_as_asker_r8.py -v -rs

Without the database the R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from acb_skills.team_channel import CHANNEL_REFUSAL
from acb_skills.tool_annotations import get_annotations
from gateway.team_channels import policy
from gateway.team_channels.run_tools import CHANNEL_RUN_TOOLS, channel_tool_guard, open_tag_run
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


def test_dw2_check_actions_refuses_each_name_with_a_422() -> None:
    """Q1: no action exists, so each name is refused, also an empty one."""
    from gateway.routes.admin.team_channel_policy import _unprocessable

    assert policy.ACTIONS == ()
    for raw in (["anything"], ["create_task"], [""]):
        with pytest.raises(policy.PolicyError) as caught:
            policy.check_actions(raw)
        assert caught.value.code == "bad_actions"
        assert _unprocessable(str(caught.value)).status_code == 422
    assert policy.check_actions([]) == []


def test_dw2_no_listed_tool_is_a_write() -> None:
    """A tool on the channel list never says that it writes."""
    for name in CHANNEL_RUN_TOOLS:
        assert (get_annotations(name) or {}).get("read_only") is not False, name
        assert (get_annotations(name) or {}).get("destructive") is not True, name


def test_dw2_the_write_list_holds_the_known_writes() -> None:
    writes = set(_writes())
    assert set(_KNOWN_WRITES) <= writes
    assert not writes & set(CHANNEL_RUN_TOOLS)


def _tool(name: str) -> Any:
    return SimpleNamespace(name=name)


async def _assert_guarded(names: list[str]) -> None:
    """The guard pair withholds each name, and refuses a call of each."""
    withhold, refuse = channel_tool_guard()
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


async def test_dw2_the_guard_withholds_and_refuses_each_write() -> None:
    await _assert_guarded(_writes())


# ── R8: a run as an admin ───────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _email(key: str) -> str:
    return f"{key}.{TAG}@write-as-asker-r8.test"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """Erin, an admin of org A, in the bound group and in one channel."""
    p = promoted
    a = p.org_a
    uid = _admin_sql(p, a,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email("erin"))[0]
    for permission in ("admin:access:manage", "data:org:read", "feature:crm"):
        _admin_sql(p, a,
                   "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
                   "set_by, organization_id) VALUES (CAST(:u AS uuid), :perm, 'allow', "
                   "'FO-43c R8', 'seed@write-as-asker-r8.test', CAST(:o AS uuid))",
                   u=uid, perm=permission)
    gid = _admin_sql(p, a,
                     "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                     "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=SALES)[0]
    _admin_sql(p, a,
               "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
               "organization_id) VALUES (CAST(:g AS uuid), CAST(:u AS uuid), 'member', "
               "'seed', CAST(:o AS uuid))", g=gid, u=uid)
    cid = _admin_sql(p, a,
                     "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                     "created_by, state) VALUES (CAST(:o AS uuid), 'email', NULL, 'Admins', "
                     ":m, 'active') RETURNING id::text", m=MAKER)[0]
    _admin_sql(p, a,
               "INSERT INTO team_channel_participants (organization_id, channel_id, "
               "address_kind, address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
               "'email', :a, 'maker')", c=cid, a=_email("erin"))
    _admin_sql(p, a,
               "INSERT INTO team_channel_policies (organization_id, channel_id, group_subject, "
               "scope, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :s, "
               "CAST(:sc AS jsonb), :m)", c=cid, s=f"group:{SALES}",
               sc=json.dumps({"apps": ["crm"], "crm_kinds": ["deals"]}), m=MAKER)
    w = SimpleNamespace(p=p, a=a, ch=cid, dsn=p.app_url.render_as_string(hide_password=False))
    yield w
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
        c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
        c.execute(text("DELETE FROM org_group WHERE slug = :s"), {"s": SALES})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


@_DB_GATE
async def test_dw2_an_admin_run_gets_no_write_tool(world, monkeypatch) -> None:
    """Done-when 2, the guard half: Erin's run reads as an admin, and still
    gets no write tool. The pin allows none, and the guard refuses each."""
    from acb_common import get_settings
    from acb_common.db import tenant_session

    monkeypatch.setattr(get_settings(), "team_channels_orgs", world.a, raising=False)
    async with tenant_engine_scope(world.dsn), tenant_session(world.a) as db:
        run = await open_tag_run(db, world.ch, "email", _email("erin"))
    assert run is not None and run.asker == _email("erin")
    assert run.scope.reason is None
    writes = _writes()
    assert writes
    with run.pinned() as pin:
        assert not [t for t in writes if pin.allows(t)]
    await _assert_guarded(writes)
