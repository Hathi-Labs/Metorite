"""The world of the R8 suites of USG-2: made-up people, on the promoted database.

The product connects as ``acb_app_h3rls``, a role that RLS binds. The admin
engine only seeds and counts, and it binds each org first.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from acb_auth import build_access
from acb_auth.roles import UserContext, UserRole
from acb_common.db import tenant_session
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

INDIA = ZoneInfo("Asia/Kolkata")
#: The clock of these suites: 14:00 on 28 December 2026 in India.
NOW = datetime(2026, 12, 28, 14, 0, tzinfo=INDIA)
TODAY = date(2026, 12, 28)
LONG_AGO = NOW - timedelta(days=400)


def at(hour: int, minute: int = 0, *, day: date = TODAY, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=INDIA)


class World:
    def __init__(self, ns: Any) -> None:
        self.ns = ns
        self.a, self.b = ns.org_a, ns.org_b
        self.dsn = ns.app_url.render_as_string(hide_password=False)

    # ── As the owner, for the seed and the count ────────────────────────────

    def run(self, org: str, sql: str, **params: Any) -> list[dict[str, Any]]:
        with self.ns.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            out = c.execute(text(sql), {"org": org, **params} if ":org" in sql else params)
            return [dict(r) for r in out.mappings()] if out.returns_rows else []

    def person(self, org: str | None = None, *, email: str | None = None,
               status: str = "active", created: datetime = LONG_AGO,
               invited_by: str | None = None, invited_at: datetime | None = None) -> dict[str, str]:
        email = email or f"Usg.{uuid.uuid4().hex[:10]}@usg.test"
        row = self.run(org or self.a, (
            "INSERT INTO app_user (email, display_name, role, status, organization_id, "
            "created_at, invited_by, invited_at) VALUES (:e, :e, 'employee', :s, "
            "CAST(:org AS uuid), :c, :by, :iat) RETURNING CAST(id AS text) AS id"),
            e=email, s=status, c=created, by=invited_by, iat=invited_at)[0]
        return {"id": row["id"], "email": email, "org": org or self.a}

    def app(self, who: dict[str, str], when: datetime = LONG_AGO) -> str:
        return self.run(who["org"], (
            "INSERT INTO apps (slug, name, owner_email, workspace_path, organization_id, "
            "created_at) VALUES (:s, 'Zz Secret App', :e, '/tmp/usg', CAST(:org AS uuid), :c) "
            "RETURNING CAST(id AS text) AS id"),
            s=f"zz-secret-{uuid.uuid4().hex[:8]}", e=who["email"].upper(), c=when)[0]["id"]

    def audit(self, who: dict[str, str], app: str, kind: str, when: datetime,
              *, by: str | None = None, **detail: Any) -> None:
        self.run(who["org"], (
            "INSERT INTO app_audit (app_id, user_email, kind, detail, at, organization_id) "
            "VALUES (CAST(:a AS uuid), :e, :k, CAST(:d AS jsonb), :t, CAST(:org AS uuid))"),
            a=app, e=who["email"] if by is None else by, k=kind, d=json.dumps(detail), t=when)

    def seen(self, who: dict[str, str], module: str, when: datetime, app: str | None = None) -> None:
        """One presence row, as the route writes it."""
        self.run(who["org"], (
            "INSERT INTO usage_minute (organization_id, user_id, minute, module, app_id, at) "
            "VALUES (CAST(:org AS uuid), CAST(:u AS uuid), date_trunc('minute', "
            "CAST(:t AS timestamptz)), :m, CAST(:a AS uuid), :t)"),
            u=who["id"], t=when, m=module, a=app)

    def minutes(self, who: dict[str, str]) -> list[dict[str, Any]]:
        return self.run(who["org"], (
            "SELECT module, CAST(app_id AS text) AS app_id, minute, at FROM usage_minute "
            "WHERE user_id = CAST(:u AS uuid) ORDER BY minute, at, module"), u=who["id"])

    def totals(self, who: dict[str, str], kind: str = "module") -> list[tuple]:
        """``(day, key, app_id, count, minutes)`` of the person, sorted."""
        return [(r["day"], r["key"], r["app_id"], r["count"], r["minutes"]) for r in self.run(
            who["org"], (
                "SELECT day, key, CAST(app_id AS text) AS app_id, count, minutes FROM usage_day "
                "WHERE user_id = CAST(:u AS uuid) AND kind = :k ORDER BY day, key, app_id"),
            u=who["id"], k=kind)]

    # ── As the product ──────────────────────────────────────────────────────

    def user(self, who: dict[str, str], org: str | None = None, **extra: Any) -> UserContext:
        return UserContext(email=who["email"].upper(), role=UserRole.EMPLOYEE,
                           organization_id=org or who["org"],
                           access=build_access(["feature:crm"], roles=["member"]), **extra)

    async def send(self, user: UserContext, module: str, app: str | None = None) -> bool:
        from gateway.usage_presence import PresenceBody, record_presence

        async with tenant_engine_scope(self.dsn):
            return (await record_presence(PresenceBody(module=module, app_id=app), user)).on

    async def in_org(self, org: str, call: Any) -> Any:
        async with tenant_engine_scope(self.dsn), tenant_session(org) as db:
            return await call(db)


def clean(w: World) -> None:
    """Take out what a test made. The people go last, and take their usage rows."""
    for org in (w.a, w.b):
        for sql in (
            "DELETE FROM jobs WHERE kind LIKE 'usage%'",
            "DELETE FROM app_audit WHERE user_email ILIKE '%@usg.test'",
            "DELETE FROM apps WHERE slug LIKE 'zz-secret-%'",
            "DELETE FROM workflow_runs WHERE workflow_name = 'usg'",
            "DELETE FROM workflows WHERE name = 'usg'",
            "DELETE FROM integration_connections WHERE provider LIKE 'usg%'",
            "DELETE FROM agent_connection WHERE client_id = 'usg'",
            "DELETE FROM app_user WHERE email ILIKE '%@usg.test'",
            "DELETE FROM usage_forget",
            "DELETE FROM usage_push_refused",
        ):
            w.run(org, sql)
