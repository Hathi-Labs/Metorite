"""IDLE-6d, R8: the ``idle_work`` card on a REAL Postgres
(``agent_coordination.md`` §3.12.21, the row IDLE-6d).

The provider sums the machine record through its one read,
``box_health.list_agent_machines``. A hermetic fake agrees with any read it
is handed, so this runs the REAL provider, the REAL read and its SQL on the
phase-4-promoted catalog of ``test_h3_rls_promotion_rehearsal.py``.

* **Two orgs, as the app role with RLS forced.** Org B holds a box of the
  same address as a member of org A, with a large count. Org A never sees it,
  as a member or as a holder of ``data:org:read``.
* **Two orgs, on a session that bypasses RLS.** Production connects as the
  role that owns the tables, so RLS does not hold it there. Only the org
  predicate of the read keeps org B out, and this test fences it.
* **The read decides who sees which counts.** A member sums the boxes of the
  member's own connections. A holder of ``data:org:read`` sums every box of
  the org. An offline row never counts.
* **The flag.** With the org off ``AGENT_BOX_HEALTH_ORGS``, the source is
  ``SourceAbsent``, also when another org is on the list.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_feed_idle_work_r8.py -v -rs
"""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.shell", reason="gateway not installed")

from acb_auth import UserContext, UserRole, agent_oauth, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from gateway.db import tenant_session
from gateway.routes.shell import feed, needs
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

# The catalog, the app role and the binding, shared rather than copied.
# Fixtures are used by name, so the import is load-bearing.
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _as_member,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ME = f"idle-me-{TAG}@idle6d.test"        # a member of org A, and the same address in org B
OTHER = f"idle-other-{TAG}@idle6d.test"  # a second member of org A
ADMIN = f"idle-admin-{TAG}@idle6d.test"  # a holder of data:org:read in org A
NOBODY = f"idle-none-{TAG}@idle6d.test"  # a member of org A with no box
B_ONLY = f"idle-b-{TAG}@idle6d.test"     # a member of org B


def _idle(**would: int) -> str:
    return json.dumps({k: {"did": 9, "would": v} for k, v in would.items()})


def _box(c, org: str, member: str, idle: str, *, at: str = "now()") -> None:
    """One box connection and its row of the machine record, written by the
    superuser, which stamps the org directly."""
    cid = c.execute(text(
        "INSERT INTO agent_connection (organization_id, member_email, client_id,"
        " client_name, client_origin, scopes, pinned_projects, include_personal,"
        " credential, expires_at) VALUES (CAST(:o AS uuid), :m, :cid, 'idle-box',"
        " 'https://idle6d.test', CAST(:scopes AS text[]), CAST(:pins AS uuid[]), false,"
        " 'box', now() + interval '1 day') RETURNING id"),
        {"o": org, "m": member, "cid": agent_oauth.BOX_CLIENT_ID,
         "scopes": [agent_oauth.BOX_RUNNER], "pins": []}).scalar_one()
    c.execute(text(
        "INSERT INTO agent_box_health (organization_id, connection_id, member_email,"
        f" reported_at, sessions, quota_state, idle_counts) VALUES (CAST(:o AS uuid),"
        f" CAST(:c AS uuid), :m, {at}, 1, 'ok', CAST(:idle AS jsonb))"),
        {"o": org, "c": str(cid), "m": member, "idle": idle})


def _delete(p) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM agent_box_health WHERE member_email LIKE :t"),
                  {"t": f"%-{TAG}@idle6d.test"})
        c.execute(text("DELETE FROM agent_connection WHERE member_email LIKE :t"),
                  {"t": f"%-{TAG}@idle6d.test"})


@pytest.fixture
def seeded(promoted, monkeypatch):  # noqa: F811
    """Org A: a box of ME (5 idle items, did 9 each, never counted), an
    offline box of ME (50), and a box of OTHER (4). Org B: a box of the SAME
    address ME (1000) and a box of B_ONLY (100)."""
    p = promoted
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "*")
    _delete(p)
    with p.admin_engine.begin() as c:
        _box(c, p.org_a, ME, _idle(S1=2, UNKNOWN=3))
        _box(c, p.org_a, ME, _idle(S2=50), at="now() - interval '1 hour'")
        _box(c, p.org_a, OTHER, _idle(S7=4))
        _box(c, p.org_b, ME, _idle(S1=1000))
        _box(c, p.org_b, B_ONLY, _idle(S3=100))
    yield p
    _delete(p)


def _user(email: str, org: str, *grants: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:projects", *grants]))


async def _count(user: UserContext) -> tuple[int, list]:
    found = await needs.REGISTRY["idle_work"].run(user)
    return found.total, found.signals()


@asynccontextmanager
async def _as_owner(p, org: str):
    """Bind ``org`` and point the shared engine at the SUPERUSER, which RLS
    does not hold. So only the read's own org predicate can filter."""
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(
                p.admin_engine.url.render_as_string(hide_password=False)):
            yield
    finally:
        release_tenant(token)


class TestTheReadDecidesTheCount:
    async def test_a_member_sums_only_own_boxes_that_are_not_offline(self, seeded):
        async with _as_member(seeded, seeded.org_a):
            total, signals = await _count(_user(ME, seeded.org_a))
        assert total == 5
        [signal] = signals
        assert signal.facts["total"] == 5 and signal.facts["machines"] == 1
        [card] = feed.build_cards(signals, feed.needs._now(), feed.ZoneInfo("UTC"),
                                  feed.needs._now().date())
        assert card["kind"] == "idle_work" and card["group"] == "needs_you"

    async def test_a_holder_of_org_read_sums_every_box_of_the_org(self, seeded):
        admin = _user(ADMIN, seeded.org_a, "data:org:read")
        assert admin.has_permission("data:org:read")
        async with _as_member(seeded, seeded.org_a):
            total, [signal] = await _count(admin)
        assert total == 9 and signal.facts["machines"] == 2

    async def test_a_member_with_no_box_gets_no_card(self, seeded):
        async with _as_member(seeded, seeded.org_a):
            total, signals = await _count(_user(NOBODY, seeded.org_a))
        assert total == 0 and signals == []


class TestTheTenancyBoundary:
    async def test_org_b_counts_never_show_in_org_a_as_the_app_role(self, seeded):
        p = seeded
        async with _as_member(p, p.org_a):
            mine, _ = await _count(_user(ME, p.org_a))
            every, _ = await _count(_user(ADMIN, p.org_a, "data:org:read"))
        assert (mine, every) == (5, 9)
        # Org B sees its own counts, and none of org A.
        async with _as_member(p, p.org_b):
            b_me, _ = await _count(_user(ME, p.org_b))
            b_all, _ = await _count(_user(B_ONLY, p.org_b, "data:org:read"))
        assert (b_me, b_all) == (1000, 1100)

    async def test_the_org_predicate_holds_on_a_session_that_bypasses_rls(self, seeded):
        p = seeded
        async with _as_owner(p, p.org_a):
            async with tenant_session() as db:
                both = (await db.execute(text(
                    "SELECT count(DISTINCT organization_id) FROM agent_box_health "
                    "WHERE member_email = :m"), {"m": ME})).scalar_one()
            mine, _ = await _count(_user(ME, p.org_a))
            every, _ = await _count(_user(ADMIN, p.org_a, "data:org:read"))
        assert both == 2, "the owner session must see both orgs, or this proves nothing"
        assert (mine, every) == (5, 9)


class TestTheFlag:
    async def test_the_org_off_the_list_reads_absent(self, seeded, monkeypatch):
        p = seeded
        monkeypatch.setattr(get_settings(), "agent_box_health_orgs", p.org_b)
        async with _as_member(p, p.org_a):
            with pytest.raises(needs.SourceAbsent):
                await needs.REGISTRY["idle_work"].run(_user(ME, p.org_a))
        async with _as_member(p, p.org_b):
            total, _ = await _count(_user(ME, p.org_b))
        assert total == 1000
