"""ORG-USAGE-3a on a real database (R8): ``GET /auth/me/usage``.

Spec: ``project-docs/specs/launch_surface.md`` §12.8, slice ORG-USAGE-3,
items (a) and (c). D273. Metorite task 6261. Items (b) and (e) are the
visit writer of ``GET /auth/me`` (ORG-USAGE-3b, task 6313), at the end of
this file. ``GET /auth/me/usage`` itself writes nothing.

The route runs on a phase-4 promoted scratch database, as the non-privileged
app role, through asyncpg, with the org bound and ``IDENTITY_CUTOVER`` on, so
FORCE RLS binds. The roles are the REAL system roles of
``provision_org_roles``. The Console hop is a stub that records each call,
because the Console is another plane with its own R8 suite
(``test_customer_console_usage_range.py``, ``TestTheSelfDoorWindow``).

Run (a PRIVATE database, one R8 suite at a time, because the ``promoted``
fixture drops ``<db>_h3rls``)::

    eval "$(METORITE_SCRATCH_SLOT=16 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_org_usage_self_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Mutations (R7).** Rows M1 to M4 were run on 2026-12-13, and M5 on
2026-12-14. The test of each row went red.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | ``my_usage`` passes ``member=None`` to ``_read_counts`` | ``test_a_no_statement_of_the_own_read_reads_a_colleague`` |
| M2 | ``my_usage`` drops ``Depends(require_member_usage_flag)`` | ``test_c_an_org_off_the_flag_gets_404_no_read_and_no_write`` |
| M3 | ``_own_credits`` sends ``scope="org"`` | ``test_a_the_ai_number_is_the_self_scope_of_the_session_member`` |
| M4 | ``_own_credits`` drops the check of the echoed member | ``test_the_console_out_shows_the_counts_and_no_credits[org]`` |
| M5 | ``my_usage_status`` reads the counts (``_read_counts``) | ``test_the_status_check_answers_on_with_no_sql_and_no_console`` |
| M6 | ``me.VISIT_SQL`` loses its India-day guard (``TRUE OR ...``), 2026-12-21 | ``test_b_two_loads_on_one_india_day_give_one_write``, ``test_b_a_stamp_from_earlier_today_is_kept`` |
| M7 | ``_stamp_visit`` drops the ``user.agent`` check, 2026-12-21 | ``test_b_a_signed_agent_call_gets_no_stamp`` |
| M8 | ``_stamp_visit`` drops the ``user.run_agent`` check, 2026-12-21 | ``test_b_a_dispatched_run_gets_no_stamp`` |
| M9 | ``_stamp_visit`` drops the ``user.sandbox`` check, 2026-12-21 | ``test_org_usage_sql.py::TestTheWriterOffTheFlag::test_an_agent_path_runs_no_statement[sandbox-...]`` (hermetic) |
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.admin", reason="gateway not installed")

import httpx
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
IST = ZoneInfo("Asia/Kolkata")
PATH = "/auth/me/usage"
REPORT = "/admin/usage/members"

#: The people of org A: their system role and their status.
PEOPLE: dict[str, tuple[str, str]] = {
    "admin": ("admin", "active"),
    "member": ("member", "active"),
    "mixed": ("member", "active"),
    "colleague": ("member", "active"),
    "idle": ("member", "active"),
    "gone": ("member", "removed"),
    "paused": ("member", "suspended"),
}


def _email(key: str) -> str:
    return f"{key}.{TAG}@self.test"


MEMBER_B = f"memberb.{TAG}@selfb.test"
#: The spelling of the mixed member in ``chat_message.author_email``. The
#: roster and the session hold the lower-cased address.
MIXED_AUTHOR = f"Mixed.{TAG}@Self.TEST"


def _ist(days_ago: int, hour: int = 12) -> datetime:
    """A time ``days_ago`` India days before today, at ``hour`` India time."""
    today = datetime.now(IST).date()
    day = today - timedelta(days=days_ago)
    return datetime(day.year, day.month, day.day, hour, tzinfo=IST)


def _seed_person(c: Any, org: str, email: str, role: str, status: str) -> None:
    rid = str(c.execute(text(
        "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) AND slug = :s"),
        {"o": org, "s": role}).scalar())
    uid = str(c.execute(text(
        "INSERT INTO app_user (email, display_name, role, status, organization_id) "
        "VALUES (:e, :e, 'employee', :st, CAST(:o AS uuid)) RETURNING id"),
        {"e": email, "o": org, "st": status}).scalar())
    c.execute(text(
        "INSERT INTO user_role (user_id, role_id, organization_id) "
        "VALUES (CAST(:u AS uuid), CAST(:r AS uuid), CAST(:o AS uuid))"),
        {"u": uid, "r": rid, "o": org})


def _session(c: Any, org: str, owner: str) -> str:
    sid = f"self-{TAG}-{uuid.uuid4().hex[:8]}"
    c.execute(text(
        "INSERT INTO chat_session (id, user_id, organization_id) "
        "VALUES (:i, :u, CAST(:o AS uuid))"), {"i": sid, "u": owner, "o": org})
    return sid


def _turn(c: Any, org: str, sid: str, author: str, at: datetime, *,
          typed: bool | None = True) -> None:
    c.execute(text(
        "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
        "created_at, author_email, author_kind, member_typed, organization_id) "
        "VALUES (:i, :s, 'user', 'never shown', :ts, :at, :a, 'human', :t, "
        "CAST(:o AS uuid))"),
        {"i": uuid.uuid4().hex, "s": sid, "ts": int(at.timestamp() * 1000),
         "at": at, "a": author, "t": typed, "o": org})


def _project(c: Any, org: str, owner: str) -> tuple[str, str]:
    pid, sid = str(uuid.uuid4()), str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
        "VALUES (:id, CAST(:o AS uuid), 'self', :e, true)"),
        {"id": pid, "o": org, "e": owner})
    c.execute(text(
        "INSERT INTO pm_task_statuses (id, organization_id, project_id, name, category, "
        "position) VALUES (:id, CAST(:o AS uuid), :p, 'To do', 'todo', 10)"),
        {"id": sid, "o": org, "p": pid})
    return pid, sid


_NUMBER = [0]


def _task(c: Any, org: str, proj: tuple[str, str], by: str, at: datetime) -> None:
    _NUMBER[0] += 1
    c.execute(text(
        "INSERT INTO pm_tasks (id, organization_id, project_id, root_project_id, "
        "task_number, status_id, title, created_by, created_at, source) "
        "VALUES (:id, CAST(:o AS uuid), :p, :p, :n, :s, 'never shown', :e, :at, "
        "'manual')"),
        {"id": str(uuid.uuid4()), "o": org, "p": proj[0], "n": 910000 + _NUMBER[0],
         "s": proj[1], "e": by, "at": at})


def _tool_run(c: Any, org: str, member: str, at: datetime) -> None:
    c.execute(text(
        "INSERT INTO user_tool_runs (organization_id, member_email, run_id, phase, "
        "backend, outcome, started_at) VALUES (CAST(:o AS uuid), :m, :r, 'build', "
        "'docker-runc', 'succeeded', :at)"),
        {"o": org, "m": member, "r": f"run-{uuid.uuid4().hex[:8]}", "at": at})


@pytest.fixture(scope="module")
def people(promoted):  # noqa: F811 - a fixture
    """Two orgs with the real roles, and activity for each person.

    Org A, in the window of the last 7 India days:

    * ``member``: a TRUE turn today, a NULL turn 2 days ago, a FALSE turn (a
      tap) today, a manual task 4 days ago, and a turn 8 days ago.
    * ``colleague``: five turns today, two tasks and a ``build`` step. The
      own read of ``member`` must never count one of them.
    * ``mixed``: one turn with a mixed-case ``author_email``.
    * ``idle``: one turn 30 days ago. ``gone`` is removed.

    Org B: ``memberb`` asks one question today, and one org B turn names the
    org A member as its author. No count of org A may read it.
    """
    a, b = promoted.org_a, promoted.org_b
    with promoted.admin_engine.begin() as c:
        for org in (a, b):
            c.execute(text("SELECT provision_org_roles(:o)"), {"o": org})
        for key, (role, status) in PEOPLE.items():
            _seed_person(c, a, _email(key), role, status)
        _seed_person(c, b, MEMBER_B, "member", "active")

        sa = _session(c, a, _email("member"))
        _turn(c, a, sa, _email("member"), _ist(0, 10), typed=True)
        _turn(c, a, sa, _email("member"), _ist(2, 9), typed=None)
        _turn(c, a, sa, _email("member"), _ist(0, 11), typed=False)
        _turn(c, a, sa, _email("member"), _ist(8, 12), typed=True)
        for hour in range(8, 13):
            _turn(c, a, sa, _email("colleague"), _ist(0, hour), typed=True)
        _turn(c, a, sa, MIXED_AUTHOR, _ist(1, 15), typed=True)
        _turn(c, a, sa, _email("idle"), _ist(30, 12), typed=True)
        _turn(c, a, sa, _email("gone"), _ist(1, 12), typed=True)

        proj = _project(c, a, _email("admin"))
        _task(c, a, proj, _email("member"), _ist(4, 14))
        _task(c, a, proj, _email("colleague"), _ist(1, 14))
        _task(c, a, proj, _email("colleague"), _ist(3, 14))
        _tool_run(c, a, _email("colleague"), _ist(0, 9))

        sb = _session(c, b, MEMBER_B)
        _turn(c, b, sb, MEMBER_B, _ist(0, 10), typed=True)
        # The same address as the org A member, in org B. Org A never counts it.
        _turn(c, b, sb, _email("member"), _ist(0, 12), typed=True)
    yield SimpleNamespace(
        p=promoted, a=a, b=b,
        dsn=promoted.app_url.render_as_string(hide_password=False),
    )
    with promoted.admin_engine.begin() as c:
        for org in (a, b):
            c.execute(text("DELETE FROM user_tool_runs WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM pm_tasks WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
            c.execute(text("DELETE FROM pm_task_statuses WHERE organization_id = "
                           "CAST(:o AS uuid)"), {"o": org})
            c.execute(text("DELETE FROM pm_projects WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})
        c.execute(text("DELETE FROM chat_session WHERE id LIKE :t"), {"t": f"self-{TAG}-%"})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


class _Console:
    """A stub of the Console hop. It records each call, and answers by door.

    ``usage_activity`` echoes the actor as the Console's ``self`` scope does,
    unless a test sets ``activity`` to another answer.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.activity: Any = None
        self.members: Any = (200, {"rows": [], "windowDays": 7})
        self.wired = True

    async def read(self, door: str, *, actor_email: str, scope: str | None = None,
                   window: Any = None) -> tuple[int, dict[str, Any]]:
        self.calls.append({"door": door, "actor": actor_email, "scope": scope,
                           "window": window})
        reply = self.members if door == "usage_members" else self.activity
        if reply is None:
            reply = (200, {"rows": [{"activity": "chat", "calls": 2, "credits": "1.5000"},
                                    {"activity": "mail", "calls": 1, "credits": "0.2500"}],
                           "windowDays": 7, "member": actor_email})
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def ns(people, monkeypatch):
    """The flag on for both orgs, the cutover on, an empty cache, the Console stubbed."""
    import acb_auth.access as access_mod
    from acb_common import get_settings
    from gateway.routes.admin import usage

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "member_usage_orgs", f"{people.a},{people.b}",
                        raising=False)
    console = _Console()
    monkeypatch.setattr(usage, "billing_read_on_console", console.read)
    monkeypatch.setattr(usage, "is_wired", lambda: console.wired)
    access_mod.invalidate()
    people.console = console
    yield people
    access_mod.invalidate()


async def _resolve(ns: Any, email: str, org: str) -> Any:
    """``resolve_access`` as the request path runs it: the org bound, on the
    app role, through asyncpg."""
    import acb_auth.access as access_mod
    from acb_common.db import bind_tenant, release_tenant

    async with tenant_engine_scope(ns.dsn):
        token = bind_tenant(org)
        try:
            return await access_mod.resolve_access(email, use_cache=False)
        finally:
            release_tenant(token)


async def _get(ns: Any, email: str, org: str | None = None, path: str = PATH,
               agent: Any = None, run_agent: str | None = None,
               **request: Any) -> httpx.Response:
    """The route as a request runs it. ``user.access`` is the resolver's answer."""
    from acb_auth import UserContext, UserRole, get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes.admin import me_router, router

    org = org or ns.a
    access = await _resolve(ns, email, org)
    user = UserContext(email=email, role=UserRole.EMPLOYEE, access=access,
                       organization_id=org, agent=agent, run_agent=run_agent)

    async def _caller() -> Any:
        bind_tenant(org)
        return user

    app = FastAPI()
    app.include_router(router)
    app.include_router(me_router)
    app.dependency_overrides[get_current_user] = _caller
    async with tenant_engine_scope(ns.dsn):
        scope = clear_tenant()
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://gateway.test") as client:
                return await client.request("GET", path, **request)
        finally:
            release_tenant(scope)


def _stamps(ns: Any) -> list[tuple[str, Any]]:
    """``app_user.last_active_at`` of each person of both orgs, read as the admin."""
    with ns.p.admin_engine.begin() as c:
        rows = c.execute(text(
            "SELECT email, last_active_at FROM app_user WHERE email LIKE :t ORDER BY email"),
            {"t": f"%.{TAG}@%"}).all()
    return [(r[0], r[1]) for r in rows]


# ── (a) a member gets only their own row ────────────────────────────────────


async def test_a_a_plain_member_gets_their_own_row(ns) -> None:
    r = await _get(ns, _email("member"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"window", "row", "ai"}
    row = body["row"]
    assert row["email"] == _email("member")
    # TRUE today and NULL 2 days ago count. FALSE today, the turn of 8 days
    # ago and the org B turn with the same address do not.
    assert row["questions"] == 2
    # Days: today, 2 days ago (questions) and 4 days ago (the task).
    assert row["days_active"] == 3
    assert row["apps"] == ["chat", "projects"]
    assert row["last_active"] == _ist(0, 10).date().isoformat()
    today = datetime.now(IST).date()
    assert body["window"] == {
        "start": (today - timedelta(days=6)).isoformat(), "end": today.isoformat(),
        "days": 7, "tz": "Asia/Kolkata",
    }


async def test_a_a_parameter_or_a_body_that_names_another_email_changes_nothing(ns) -> None:
    plain = await _get(ns, _email("member"))
    assert plain.status_code == 200, plain.text
    named = await _get(
        ns, _email("member"),
        params={"email": _email("colleague"), "member": _email("colleague"),
                "org": ns.b, "organization_id": ns.b},
        json={"email": _email("colleague"), "member": MEMBER_B, "org": ns.b},
    )
    assert named.status_code == 200, named.text
    assert named.json() == plain.json()
    assert named.json()["row"]["email"] == _email("member")
    # Each Console call named the session member, never the colleague.
    assert {c["actor"] for c in ns.console.calls} == {_email("member")}


async def test_a_the_read_reads_no_colleague(ns) -> None:
    """The colleague asked five questions today, and made two tasks and a
    build. None of them reaches the own row of ``member``, and the answer
    holds no colleague's address."""
    body = (await _get(ns, _email("member"))).json()
    assert body["row"]["questions"] == 2
    assert "studio" not in body["row"]["apps"]
    text_of = json.dumps(body).lower()
    for other in ("colleague", "admin", "mixed", "idle", "memberb"):
        assert f"{other}.{TAG}" not in text_of, other
    # The colleague reads their own numbers.
    mine = (await _get(ns, _email("colleague"))).json()["row"]
    assert (mine["questions"], mine["apps"]) == (5, ["chat", "projects", "studio"])


async def test_a_no_statement_of_the_own_read_reads_a_colleague(ns, monkeypatch) -> None:
    """The member key is fixed in the SQL, so each statement answers the
    caller's key only. A filter in Python after the read would pass every
    HTTP test, so this test reads what the statements answered."""
    from gateway.routes.admin import usage

    seen: list[tuple[Any, Any]] = []
    real = usage._read_counts

    async def _spy(db: Any, org_id: str, lo: Any, hi: Any, *, member: Any = None) -> Any:
        counts = await real(db, org_id, lo, hi, member=member)
        seen.append((member, counts))
        return counts

    monkeypatch.setattr(usage, "_read_counts", _spy)
    r = await _get(ns, _email("member"))
    assert r.status_code == 200, r.text
    key = _email("member")
    [(member, counts)] = seen
    assert member == key
    assert [m["email_key"] for m in counts.roster] == [key]
    # The colleague asked and made tasks in the window. No statement read them.
    assert set(counts.asked) == {key}
    assert set(counts.made) == {key}
    assert set(counts.latest) == {key}


async def test_a_the_own_row_is_the_row_of_the_report(ns) -> None:
    """One query serves both routes, so the member reads what an admin reads."""
    ns.console.members = (200, {"windowDays": 7, "rows": [
        {"member": _email("member"), "calls": 3, "credits": "1.7500"}]})
    own = (await _get(ns, _email("member"))).json()["row"]
    report = (await _get(ns, _email("admin"), path=REPORT)).json()
    theirs = next(r for r in report["rows"] if r["email"] == _email("member"))
    assert own == theirs


async def test_a_a_mixed_case_author_counts_for_the_member(ns) -> None:
    row = (await _get(ns, _email("mixed"))).json()["row"]
    assert (row["questions"], row["days_active"], row["apps"]) == (1, 1, ["chat"])


async def test_a_the_ai_number_is_the_self_scope_of_the_session_member(ns) -> None:
    body = (await _get(ns, _email("member"))).json()
    assert body["ai"] == {"available": True}
    assert body["row"]["credits"] == "1.7500"
    today = datetime.now(IST).date()
    assert ns.console.calls == [{
        "door": "usage_activity", "actor": _email("member"), "scope": "self",
        "window": (today - timedelta(days=6), today),
    }]


async def test_a_two_orgs_never_leak(ns) -> None:
    row_b = (await _get(ns, MEMBER_B, org=ns.b)).json()["row"]
    assert (row_b["email"], row_b["questions"]) == (MEMBER_B, 1)
    # The org B turn that names the org A member counts in no org A row.
    assert (await _get(ns, _email("member"))).json()["row"]["questions"] == 2


async def test_a_a_suspended_member_reads_nothing(ns) -> None:
    """Access that is not active reads nothing, as ``my_integrations``."""
    r = await _get(ns, _email("paused"))
    assert r.status_code == 403, r.text
    assert ns.console.calls == []


async def test_a_a_removed_member_reads_no_row(ns) -> None:
    """A removed member has no active access, so the read refuses before any
    count and before the Console hop."""
    r = await _get(ns, _email("gone"))
    assert r.status_code == 403, r.text
    assert ns.console.calls == []


# ── (c) an org off the flag: a 404, no read and no write ────────────────────


async def test_c_an_org_off_the_flag_gets_404_no_read_and_no_write(ns, monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.routes.admin import usage

    before = _stamps(ns)

    def _no_session() -> Any:
        raise AssertionError("the own read opened a database session off the flag")

    monkeypatch.setattr(usage, "_tenant_session", _no_session)
    monkeypatch.setattr(get_settings(), "member_usage_orgs", ns.b, raising=False)
    r = await _get(ns, _email("member"))
    assert r.status_code == 404, r.text
    assert ns.console.calls == []
    monkeypatch.setattr(get_settings(), "member_usage_orgs", "", raising=False)
    assert (await _get(ns, MEMBER_B, org=ns.b)).status_code == 404
    assert _stamps(ns) == before


async def test_c_the_flag_on_reads_and_still_writes_nothing(ns, monkeypatch) -> None:
    """Positive control of (c), and this slice has no writer (3b owns it)."""
    from acb_common import get_settings

    before = _stamps(ns)
    monkeypatch.setattr(get_settings(), "member_usage_orgs", "*", raising=False)
    assert (await _get(ns, _email("member"))).status_code == 200
    assert _stamps(ns) == before


# ── The status check of the menu: the gates, and no SQL (fix round 1) ──────


async def test_the_status_check_answers_on_with_no_sql_and_no_console(ns, monkeypatch) -> None:
    """The account menu asks the check on each load of the shell, so it opens
    no session and makes no Console call."""
    from gateway.routes.admin import usage

    def _no_session() -> Any:
        raise AssertionError("the status check opened a database session")

    monkeypatch.setattr(usage, "_tenant_session", _no_session)
    r = await _get(ns, _email("member"), path=f"{PATH}/status")
    assert r.status_code == 200, r.text
    assert r.json() == {"on": True}
    assert ns.console.calls == []


async def test_the_status_check_is_404_off_the_flag(ns, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "member_usage_orgs", ns.b, raising=False)
    r = await _get(ns, _email("member"), path=f"{PATH}/status")
    assert r.status_code == 404, r.text
    # A member of an org that the flag holds gets 200.
    assert (await _get(ns, MEMBER_B, org=ns.b, path=f"{PATH}/status")).status_code == 200


@pytest.mark.parametrize("key", ["paused", "gone"])
async def test_the_status_check_refuses_access_that_is_not_active(ns, key) -> None:
    r = await _get(ns, _email(key), path=f"{PATH}/status")
    assert r.status_code == 403, r.text


# ── The Console out: the counts still show, and no credit ──────────────────


@pytest.mark.parametrize("outage", ["unwired", "raise", "refused", "window", "org", "page"])
async def test_the_console_out_shows_the_counts_and_no_credits(ns, outage) -> None:
    from acb_auth.console_resolve import ConsoleBillingUnavailable

    if outage == "unwired":
        ns.console.wired = False
    elif outage == "raise":
        ns.console.activity = ConsoleBillingUnavailable("down")
    elif outage == "refused":
        ns.console.activity = (403, {"detail": "deployment key lacks the billing_read"})
    elif outage == "window":
        ns.console.activity = (200, {"rows": [], "windowDays": 30,
                                     "member": _email("member")})
    elif outage == "org":
        # An answer for the whole org echoes no member. It must never show as
        # the member's own number.
        ns.console.activity = (200, {"windowDays": 7, "member": None, "rows": [
            {"activity": "chat", "calls": 9, "credits": "9.0000"}]})
    else:
        ns.console.activity = (200, {"windowDays": 7, "member": _email("member"), "rows": [
            {"activity": f"a{i}", "calls": 1, "credits": "0.0100"} for i in range(100)]})
    r = await _get(ns, _email("member"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ai"] == {"available": False}
    assert body["row"]["credits"] is None
    assert body["row"]["questions"] == 2


# ── §12.5 rule 1: no content in the answer ──────────────────────────────────


async def test_the_answer_holds_no_content(ns) -> None:
    body = (await _get(ns, _email("member"))).json()
    assert "never shown" not in json.dumps(body)
    assert set(body["row"]) == {"email", "name", "status", "days_active", "questions",
                                "credits", "apps", "last_active"}


# ── ORG-USAGE-3b (task 6313): the visit stamp of GET /auth/me ───────────────
#
# Items (b) and (e) of §12.8. ``GET /auth/me`` writes
# ``app_user.last_active_at`` of the session member once each India day, in
# the tenant session, as the app role, so FORCE RLS binds the write.

ME_PATH = "/auth/me"


def _stamp_of(ns: Any, email: str) -> Any:
    return dict(_stamps(ns)).get(email)


def _stamp_b(ns: Any) -> Any:
    with ns.p.admin_engine.begin() as c:
        return c.execute(text("SELECT last_active_at FROM app_user WHERE email = :e"),
                         {"e": MEMBER_B}).scalar()


def _set_stamp(ns: Any, email: str, at: datetime | None) -> None:
    with ns.p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET last_active_at = :at WHERE email = :e"),
                  {"at": at, "e": email})


@pytest.fixture
def clean_stamps(ns):
    """Each visit test starts and ends with no stamp in either org."""
    def _clear() -> None:
        with ns.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_user SET last_active_at = NULL "
                           "WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})
    _clear()
    yield ns
    _clear()


async def test_b_two_loads_on_one_india_day_give_one_write(clean_stamps) -> None:
    ns = clean_stamps
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    first = _stamp_of(ns, _email("member"))
    assert first is not None, "the first load of the day wrote no stamp"
    assert first.astimezone(IST).date() == datetime.now(IST).date()
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    # The second load matched no row: the stamp is the same instant.
    assert _stamp_of(ns, _email("member")) == first


async def test_b_a_load_on_the_next_day_gives_a_second_write(clean_stamps) -> None:
    ns = clean_stamps
    yesterday = _ist(1, 23)
    _set_stamp(ns, _email("member"), yesterday)
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    after = _stamp_of(ns, _email("member"))
    assert after > yesterday
    assert after.astimezone(IST).date() == datetime.now(IST).date()


async def test_b_a_stamp_from_earlier_today_is_kept(clean_stamps) -> None:
    """The guard is the India day: a stamp at 00:30 India time today stays."""
    ns = clean_stamps
    today = datetime.now(IST).replace(hour=0, minute=30, second=0, microsecond=0)
    _set_stamp(ns, _email("member"), today)
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    assert _stamp_of(ns, _email("member")) == today


async def test_b_a_write_in_org_a_never_touches_org_b(clean_stamps) -> None:
    ns = clean_stamps
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    stamps = dict(_stamps(ns))
    assert stamps[_email("member")] is not None
    # Only the session member changed: no colleague, and no row of org B.
    assert [e for e, at in stamps.items() if at is not None] == [_email("member")]
    assert _stamp_b(ns) is None
    # And the other way: a load in org B writes only the org B member.
    assert (await _get(ns, MEMBER_B, org=ns.b, path=ME_PATH)).status_code == 200
    after = dict(_stamps(ns))
    assert after.pop(MEMBER_B) is not None
    stamps.pop(MEMBER_B)
    assert after == stamps


async def test_c_the_visit_writes_nothing_off_the_flag(clean_stamps, monkeypatch) -> None:
    from acb_common import get_settings

    ns = clean_stamps
    monkeypatch.setattr(get_settings(), "member_usage_orgs", ns.b, raising=False)
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    assert all(at is None for _, at in _stamps(ns))


async def test_b_a_signed_agent_call_gets_no_stamp(clean_stamps) -> None:
    """Review round 1: an MCP lane reads ``/auth/me`` for the member each day.
    The member did not visit, so no stamp."""
    from acb_auth.roles import AgentScope

    ns = clean_stamps
    scope = AgentScope(connection_id=str(uuid.uuid4()))
    r = await _get(ns, _email("member"), path=ME_PATH, agent=scope)
    assert r.status_code == 200
    assert _stamp_of(ns, _email("member")) is None
    # Positive control: the same member, as a human request, gets the stamp.
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    assert _stamp_of(ns, _email("member")) is not None


async def test_b_a_dispatched_run_gets_no_stamp(clean_stamps) -> None:
    """Review round 2: a dispatched Projects run reads ``/auth/me`` as the
    member (branch 1a, ``run_agent``). The member did not visit, so no stamp."""
    ns = clean_stamps
    r = await _get(ns, _email("member"), path=ME_PATH, run_agent="builder")
    assert r.status_code == 200
    assert _stamp_of(ns, _email("member")) is None
    assert (await _get(ns, _email("member"), path=ME_PATH)).status_code == 200
    assert _stamp_of(ns, _email("member")) is not None


async def test_b_a_suspended_member_gets_no_stamp(clean_stamps) -> None:
    ns = clean_stamps
    await _get(ns, _email("paused"), path=ME_PATH)
    assert _stamp_of(ns, _email("paused")) is None


async def test_e_the_report_shows_the_stamp_when_it_is_the_latest(clean_stamps) -> None:
    """``idle`` last asked 30 days ago. A visit today makes today the last active."""
    ns = clean_stamps
    report = (await _get(ns, _email("admin"), path=REPORT)).json()
    idle = next(r for r in report["rows"] if r["email"] == _email("idle"))
    assert idle["last_active"] == _ist(30).date().isoformat()

    assert (await _get(ns, _email("idle"), path=ME_PATH)).status_code == 200
    report = (await _get(ns, _email("admin"), path=REPORT)).json()
    idle = next(r for r in report["rows"] if r["email"] == _email("idle"))
    assert idle["last_active"] == datetime.now(IST).date().isoformat()
    # The stamp is not an act: days active stays 0 (§12.3).
    assert idle["days_active"] == 0
    own = (await _get(ns, _email("idle"))).json()["row"]
    assert own["last_active"] == idle["last_active"]


async def test_e_a_later_act_wins_over_an_older_stamp(clean_stamps) -> None:
    ns = clean_stamps
    _set_stamp(ns, _email("member"), _ist(5))
    report = (await _get(ns, _email("admin"), path=REPORT)).json()
    row = next(r for r in report["rows"] if r["email"] == _email("member"))
    assert row["last_active"] == _ist(0, 10).date().isoformat()
