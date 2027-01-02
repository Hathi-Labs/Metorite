"""WS-55 EA-20b and EA-20c (task 7332): the notice and the end of an unused sign-in.

Spec: ``project-docs/specs/external_agent_access.md`` §10.10. The rule itself has
its tests in ``test_agent_unused_signins_r8.py``. This file holds the steps:
``agent_tokens.settle_unused``, the pass ``gateway/agent_signin_sweep.py`` and the
source ``own_agents`` of the bell.

It runs on a REAL Postgres, on the phase-4-promoted catalog and as the
NON-privileged app role, so FORCE RLS holds. Time moves by a backdate.

What it pins:

* One notice, and the end 72 hours later at the earliest. A sign-in that was
  quiet for 60 days gets its notice first too.
* A renewal, an open run with a live lease, and a renewal that holds the lock each
  keep the sign-in. A later idle time gets a new notice.
* The end stores the reason ``unused``, revokes the tokens and writes one audit
  row. It stops no job of a machine.
* The flag, and the switch of agent access, hold both organizations apart.
* The bell shows one row, of the member's own sign-ins only.

One condition has no test of its own. A notice must be newer than the last use.
The 4 days of a notice give the same result: a use after a notice of these days
is a use of these days, and that keeps the sign-in. It stays as a second guard,
because the two numbers can change.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_signin_sweep_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

import acb_audit
from acb_auth import UserContext, UserRole, agent_oauth, agent_tokens, build_access
from acb_common import env_guard, get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway import agent_run_sweep, agent_signin_sweep
from gateway.routes import agent_access
from gateway.routes.projects import filters
from gateway.routes.shell import feed, needs
from sqlalchemy import text

from tests.unit.test_agent_unused_signins_r8 import (  # noqa: F401 — fixtures
    _DB_GATE,
    ALICE,
    BOB,
    TOOL,
    _app,
    _refresh,
    _run,
    _signin,
    app_engine,
    promoted,
    w,
    world,
)

_ROOT = Path(__file__).resolve().parents[2]
CAROL = "carol.unused@example.com"
LIVE_RUN = filters.live_run_sql("r")


@pytest.fixture
def on(w, monkeypatch):  # noqa: F811
    """The flag for organization A only, and each audit row in a list."""
    monkeypatch.setattr(get_settings(), "agent_unused_signin_orgs", w.a)
    monkeypatch.setattr(agent_signin_sweep, "_last", None)
    audits: list[Any] = []
    monkeypatch.setattr(acb_audit, "record", audits.append)
    return SimpleNamespace(p=w.p, a=w.a, b=w.b, audits=audits)


def _row(w: Any, connection: str) -> Any:  # noqa: F811
    with w.p.admin_engine.begin() as c:
        return c.execute(text(
            "SELECT c.idle_notice_at, c.revoked_at, c.revoked_reason,"
            " (SELECT count(*) FROM agent_token t WHERE t.connection_id = c.id"
            "   AND t.revoked_at IS NULL) AS live_tokens"
            " FROM agent_connection c WHERE c.id = CAST(:c AS uuid)"), {"c": connection}).one()


def _noticed(w: Any, connection: str, hours: float) -> None:  # noqa: F811
    """The member got the notice *hours* ago."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE agent_connection SET idle_notice_at = now() - make_interval(secs => :s)"
            " WHERE id = CAST(:c AS uuid)"), {"c": connection, "s": hours * 3600})


def _renew(w: Any, connection: str) -> None:  # noqa: F811
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE agent_connection SET last_used_at = now()"
                       " WHERE id = CAST(:c AS uuid)"), {"c": connection})


async def _pass(w: Any) -> tuple[int, int, int]:  # noqa: F811
    """One pass over both organizations: the notices, the ends and the failures."""
    agent_signin_sweep._last = None
    async with _app(w):
        got = await agent_signin_sweep.run([w.a, w.b], lambda: False)
    return got.noticed, got.ended, got.failed


async def _bell(w: Any, email: str, org: str | None = None) -> tuple[list[dict], str]:  # noqa: F811
    org = org or w.a
    user = UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access([], roles=["member"]))
    token = bind_tenant(org)
    try:
        async with _app(w):
            run = await needs.run_providers(
                user, [needs.REGISTRY["own_agents"]], budget_s=20.0, timeout_s=20.0,
                event="shell.needs")
    finally:
        release_tenant(token)
    answer = needs.needs_answer(run, needs.DEFAULT_LIMIT)
    return answer["items"], answer["sources"]["own_agents"]


# ── With no database ────────────────────────────────────────────────────────


def test_the_flag_is_off_and_needs_agent_access(monkeypatch) -> None:
    settings = get_settings()
    org = "11111111-1111-4111-8111-111111111111"
    monkeypatch.setattr(settings, "agent_access_enabled", True)
    monkeypatch.setattr(settings, "agent_access_orgs", "*")
    assert type(settings).model_fields["agent_unused_signin_orgs"].default == ""
    monkeypatch.setattr(settings, "agent_unused_signin_orgs", "")
    assert not agent_oauth.unused_signins_allowed(org)
    monkeypatch.setattr(settings, "agent_unused_signin_orgs", org)
    assert agent_oauth.unused_signins_allowed(org)
    assert not agent_oauth.unused_signins_allowed(org.replace("1", "2"))
    monkeypatch.setattr(settings, "agent_unused_signin_orgs", "*")
    assert agent_oauth.unused_signins_allowed(org)
    monkeypatch.setattr(settings, "agent_access_orgs", "")
    assert not agent_oauth.unused_signins_allowed(org)
    assert env_guard.is_platform_env("AGENT_UNUSED_SIGNIN_ORGS")


def test_the_reason_stops_no_job_of_a_machine() -> None:
    assert agent_tokens.REVOKE_UNUSED in agent_tokens.REVOKE_REASONS
    assert agent_tokens.REVOKE_UNUSED not in agent_tokens.PERSON_REVOKE_REASONS


async def test_with_the_flag_off_the_pass_reads_nothing(monkeypatch) -> None:
    async def no_read(*_: Any, **__: Any) -> list[str]:
        raise AssertionError("a pass with the flag off read the sign-ins")

    monkeypatch.setattr(get_settings(), "agent_unused_signin_orgs", "")
    monkeypatch.setattr(agent_tokens, "unused_due", no_read)
    monkeypatch.setattr(agent_signin_sweep, "_last", None)
    got = await agent_signin_sweep.run(["11111111-1111-4111-8111-111111111111"], lambda: False)
    assert got == agent_signin_sweep.Result()


async def test_a_pass_runs_once_an_hour_and_one_failure_hides_no_other(monkeypatch) -> None:
    seen: list[str] = []

    async def due(org: str, *_: Any, **__: Any) -> list[str]:
        seen.append(org)
        if org == "a":
            raise RuntimeError("no database")
        return ["one", "two"]

    async def settle(_org: str, connection: str, _live: str) -> str:
        if connection == "one":
            raise RuntimeError("one bad row")
        return "notice"

    monkeypatch.setattr(agent_oauth, "unused_signins_allowed", lambda _org: True)
    monkeypatch.setattr(agent_tokens, "unused_due", due)
    monkeypatch.setattr(agent_tokens, "settle_unused", settle)
    monkeypatch.setattr(agent_signin_sweep, "_last", None)
    first = await agent_signin_sweep.run(["a", "b"], lambda: False)
    assert seen == ["a", "b"] and (first.noticed, first.failed) == (1, 2)
    await agent_signin_sweep.run(["a", "b"], lambda: False)
    assert seen == ["a", "b"], "a second pass ran in the same hour"
    monkeypatch.setattr(agent_signin_sweep, "_last",
                        time.monotonic() - agent_signin_sweep.EVERY_SECS - 1)
    await agent_signin_sweep.run(["a", "b"], lambda: True)
    assert seen == ["a", "b"], "a pass ran while the gateway stops"


async def test_a_stop_ends_the_pass_between_two_sign_ins(monkeypatch) -> None:
    done: list[str] = []

    async def due(*_: Any, **__: Any) -> list[str]:
        return ["one", "two"]

    async def settle(_org: str, connection: str, _live: str) -> str:
        done.append(connection)
        return "notice"

    monkeypatch.setattr(agent_tokens, "unused_due", due)
    monkeypatch.setattr(agent_tokens, "settle_unused", settle)
    await agent_signin_sweep.run_org("a", agent_signin_sweep.Result(), lambda: bool(done))
    assert done == ["one"]


async def test_the_sweep_of_the_runs_calls_the_pass(monkeypatch) -> None:
    called: list[list[str]] = []

    async def orgs() -> list[str]:
        return ["a", "b"]

    async def run_org(_org: str, _result: Any) -> None:
        return None

    async def run(mine: list[str], _stopping: Any) -> None:
        called.append(mine)

    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_run_sweep_enabled", True)
    monkeypatch.setattr(agent_run_sweep, "_organization_ids", orgs)
    monkeypatch.setattr(agent_run_sweep, "run_org", run_org)
    monkeypatch.setattr(agent_signin_sweep, "run", run)
    agent_run_sweep._stopping.clear()
    await agent_run_sweep.run_tick()
    assert called == [["a", "b"]]


def test_the_migration_adds_one_nullable_column() -> None:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD COLUMN IF NOT EXISTS idle_notice_at" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1
    sql = hits[0].read_text(encoding="utf-8")
    assert "SET lock_timeout = '5s';" in sql
    assert "ADD COLUMN IF NOT EXISTS idle_notice_at TIMESTAMPTZ;" in sql


def test_the_card_names_why() -> None:
    for own, why in needs.OWN_AGENTS_WHY.items():
        assert feed._attention_line({"own": own}) == why


@pytest.mark.parametrize(("origin", "name", "want"), [
    ("https://claude.ai", "Claude Code", "claude.ai (Claude Code)"),
    ("https://claude.ai/", "claude.ai", "claude.ai"),
    ("https://claude.ai", "", "claude.ai"),
    ("", "Claude", "Unknown agent (Claude)"),
])
def test_the_verified_host_comes_before_the_claimed_name(origin, name, want) -> None:
    assert needs._agent_program(
        SimpleNamespace(client_origin=origin, client_name=name)) == want


# ── R8: the steps ───────────────────────────────────────────────────────────


@_DB_GATE
class TestTheSteps:

    @pytest.mark.parametrize(("made", "used", "want"), [
        (100, 26.9, 0), (100, 27.1, 1), (3.9, None, 0), (4.1, None, 1), (100, 60, 1)])
    async def test_the_notice_comes_first(self, on, made, used, want):
        one = _signin(on, made=made, used=used)
        assert await _pass(on) == (want, 0, 0)
        assert (_row(on, one).idle_notice_at is not None) == bool(want)
        assert _row(on, one).revoked_at is None
        assert await _pass(on) == (0, 0, 0), "a second pass wrote a second notice"

    @pytest.mark.parametrize(("hours", "ends"), [(71, False), (73, True)])
    async def test_the_end_comes_72_hours_after_the_notice(self, on, hours, ends):
        one = _signin(on, used=60)
        _refresh(on, one, -20)
        _noticed(on, one, hours)
        assert await _pass(on) == (0, int(ends), 0)
        row = _row(on, one)
        assert (row.revoked_reason, row.live_tokens) == (
            ("unused", 0) if ends else (None, 1))
        assert [(a.actor, a.action, a.target, a.payload, str(a.organization_id))
                for a in on.audits] == ([(
                    "system:agent-signins", "agent_connection.revoke",
                    f"agent_connection:{one}", {"reason": "unused"}, on.a)] if ends else [])
        assert await _pass(on) == (0, 0, 0)
        assert len((await _bell(on, ALICE))[0]) == (0 if ends else 1)

    async def test_a_ripe_notice_ends_nothing_before_the_limit(self, on):
        one = _signin(on, used=29)
        _noticed(on, one, 80)
        assert await _pass(on) == (0, 0, 0)
        assert _row(on, one).revoked_at is None

    async def test_a_use_after_the_notice_cancels_it(self, on):
        one = _signin(on, used=40)
        _noticed(on, one, 80)
        _renew(on, one)
        assert await _pass(on) == (0, 0, 0)
        assert _row(on, one).revoked_at is None

    async def test_a_later_idle_time_gets_a_new_notice(self, on):
        """The old notice is from before the last use, so it ends nothing."""
        one = _signin(on, used=31)
        _noticed(on, one, 32 * 24)
        assert await _pass(on) == (1, 0, 0)

    async def test_a_notice_of_five_days_ago_does_not_count(self, on):
        """The sweep was off. The member gets a new notice first."""
        one = _signin(on, used=60)
        _noticed(on, one, 5 * 24)
        assert await _pass(on) == (1, 0, 0)
        assert _row(on, one).revoked_at is None

    async def test_an_open_run_with_a_live_lease_keeps_it(self, on):
        one = _signin(on, used=60)
        _run(on, one, acted=60, active=0.01)
        _noticed(on, one, 80)
        assert await _pass(on) == (0, 0, 0)
        assert _row(on, one).revoked_at is None

    async def test_a_box_token_is_never_touched(self, on):
        box = _signin(on, used=60, credential="box")
        _noticed(on, box, 80)
        assert await _pass(on) == (0, 0, 0)
        assert _row(on, box).revoked_at is None

    async def test_an_organization_off_the_flag_or_off_access_stays(self, on, monkeypatch):
        other = _signin(on, used=60, org=on.b)
        _noticed(on, other, 80)
        assert await _pass(on) == (0, 0, 0)
        mine = _signin(on, used=60)
        _noticed(on, mine, 80)
        monkeypatch.setattr(get_settings(), "agent_access_orgs", on.b)
        assert await _pass(on) == (0, 0, 0)
        assert _row(on, other).revoked_at is None and _row(on, mine).revoked_at is None

    async def test_a_sign_in_of_another_organization_is_out_of_reach(self, on):
        other = _signin(on, used=60, org=on.b)
        _noticed(on, other, 80)
        async with _app(on):
            assert await agent_tokens.settle_unused(on.a, other, LIVE_RUN) is None
        assert _row(on, other).revoked_at is None

    async def test_a_renewal_that_holds_the_lock_keeps_the_sign_in(self, on):
        """The pass does not wait, and it does not end the sign-in later."""
        one = _signin(on, used=60)
        _noticed(on, one, 80)
        async with _app(on):
            async with tenant_session(on.a) as db:
                await db.execute(text(
                    "UPDATE agent_connection SET last_used_at = now()"
                    " WHERE id = CAST(:c AS uuid)"), {"c": one})
                got = await asyncio.wait_for(
                    agent_tokens.settle_unused(on.a, one, LIVE_RUN), timeout=5)
                assert got is None
            assert await agent_tokens.settle_unused(on.a, one, LIVE_RUN) is None
        assert _row(on, one).revoked_at is None

    async def test_a_use_between_the_read_and_the_step_keeps_it(self, on):
        """The list of the pass is old. The step reads the whole rule again."""
        one = _signin(on, used=60)
        _noticed(on, one, 80)
        async with _app(on):
            assert await agent_tokens.unused_due(on.a, LIVE_RUN, limit=5) == [one]
            _renew(on, one)
            assert await agent_tokens.settle_unused(on.a, one, LIVE_RUN) is None
        assert _row(on, one).revoked_at is None

    @pytest.mark.parametrize(("spent", "age_s", "ends"), [
        (False, 30, False), (True, 30, False), (True, 7200, True)])
    async def test_a_member_who_signs_in_now_keeps_it(self, on, spent, age_s, ends):
        """A first-party client signs in again on its old connection. The code
        stamps nothing until the exchange."""
        one = _signin(on, used=60)
        _noticed(on, one, 80)
        _refresh(on, one, 1, used=spent, kind="code")
        with on.p.admin_engine.begin() as c:
            c.execute(text("UPDATE agent_token SET created_at = now() - make_interval(secs => :s)"
                           " WHERE connection_id = CAST(:c AS uuid)"), {"s": age_s, "c": one})
        assert await _pass(on) == (0, int(ends), 0)

    async def test_two_sweeps_do_one_step(self, on):
        one = _signin(on, used=60)
        async with _app(on):
            got = await asyncio.gather(*(
                agent_tokens.settle_unused(on.a, one, LIVE_RUN) for _ in range(4)))
            assert sorted(g for g in got if g) == ["notice"]
            _noticed(on, one, 80)
            got = await asyncio.gather(*(
                agent_tokens.settle_unused(on.a, one, LIVE_RUN) for _ in range(4)))
        assert sorted(g for g in got if g) == ["end"]

    async def test_the_step_reads_only_its_own_sign_in(self, on):
        """Another sign-in has a live run. It keeps itself and no other."""
        one, other = _signin(on, used=60), _signin(on, used=60)
        _run(on, other, acted=60, active=0.01)
        _noticed(on, one, 80)
        assert await _pass(on) == (0, 1, 0)
        assert _row(on, one).revoked_reason == "unused"
        assert _row(on, other).revoked_at is None

    async def test_the_foreman_does_not_stop_on_it(self, on):
        one = _signin(on, used=60, credential="box")
        with on.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,"
                " expires_at, resource, scope) VALUES (CAST(:o AS uuid), CAST(:c AS uuid),"
                " 'access', :h, now() + interval '9 days', 'r', 's')"),
                {"o": on.a, "c": one, "h": agent_tokens.hash_token("raw-7332")})
            c.execute(text("UPDATE agent_connection SET revoked_at = now(),"
                           " revoked_reason = 'unused' WHERE id = CAST(:c AS uuid)"), {"c": one})
        async with _app(on):
            assert await agent_tokens.box_revoked_by_person("raw-7332") is None


# ── R8: the bell ────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheBell:

    OLD = f"tool.example ({TOOL}): "

    async def test_old_sign_ins_ask_for_nothing(self, on):
        """The refresh token of each one ended, so to open the tool helps nothing."""
        old = _signin(on, used=60)
        _refresh(on, old, -5)
        _refresh(on, old, 1, used=True)
        _refresh(on, old, 1, revoked=True)
        _refresh(on, old, 1, kind="access")
        never = _signin(on, made=5)
        _signin(on, used=1)
        assert await _bell(on, ALICE) == ([], "ok"), "a row with no notice"
        assert await _pass(on) == (2, 0, 0)
        [row], source = await _bell(on, ALICE)
        assert source == "ok"
        assert row["id"] == "own_account:integrations:agent_signins"
        assert row["title"] == "2 old agent sign-ins leave your list"
        assert row["detail"] == (self.OLD + "they can no longer sign in, so you need to do"
                                 " nothing. The first one ends in 3 days.")
        assert row["href"] == "/integrations?view=agents"
        _renew(on, never)
        [row], _ = await _bell(on, ALICE)
        assert row["title"] == "1 old agent sign-in leaves your list"
        assert row["detail"] == (self.OLD + "it can no longer sign in, so you need to do"
                                 " nothing. It ends in 3 days.")

    async def test_a_sign_in_that_still_works_says_how_to_keep_it(self, on):
        """It comes before the old ones, because only there can the member act.
        The row names the old one too, because that one ends as well."""
        one = _signin(on, used=28)
        _refresh(on, one, 2)
        assert await _pass(on) == (1, 0, 0)
        [row], _ = await _bell(on, ALICE)
        assert row["title"] == "1 agent sign-in ends soon"
        assert row["detail"] == (self.OLD + "no use lately. To keep it, open the tool."
                                 " It ends in 3 days.")
        two = _signin(on, used=28.5)
        _refresh(on, two, 1.5)
        _noticed(on, two, 49)
        [row], _ = await _bell(on, ALICE)
        assert row["title"] == "2 agent sign-ins end soon"
        assert row["detail"].endswith("To keep them, open the tool. The first one ends in 2 days.")
        _signin(on, used=60)
        assert await _pass(on) == (1, 0, 0)
        [row], _ = await _bell(on, ALICE)
        assert row["title"] == "3 agent sign-ins end soon"
        assert row["detail"] == (
            self.OLD + "no use lately. To keep them, open the tool. " + self.OLD
            + "it can no longer sign in, so you need to do nothing. The first one ends in 2 days.")

    async def test_the_row_goes_with_a_use_and_with_an_old_notice(self, on):
        one = _signin(on, used=60)
        _noticed(on, one, 5 * 24)
        assert await _bell(on, ALICE) == ([], "ok"), "a notice counts for 4 days"
        _noticed(on, one, 80)
        assert len((await _bell(on, ALICE))[0]) == 1
        _renew(on, one)
        assert await _bell(on, ALICE) == ([], "ok")
        with on.p.admin_engine.begin() as c:  # a renewal that waited on the sweep
            c.execute(text("UPDATE agent_connection SET idle_notice_at = now(),"
                           " last_used_at = now() - interval '1 second'"
                           " WHERE id = CAST(:c AS uuid)"), {"c": one})
        assert await _bell(on, ALICE) == ([], "ok"), "a used sign-in reads as unused"

    @pytest.mark.parametrize("run", [
        {"acted": 0.1, "status": "completed"}, {"acted": 50, "active": 0.01}])
    async def test_a_use_of_its_run_takes_the_row_away(self, on, run):
        """That use stamps the run and not the sign-in."""
        one = _signin(on, used=60)
        _noticed(on, one, 10)
        assert len((await _bell(on, ALICE))[0]) == 1
        _run(on, one, **run)
        assert await _pass(on) == (0, 0, 0)
        assert await _bell(on, ALICE) == ([], "ok")

    async def test_a_card_holds_no_text_of_the_program(self, on):
        _signin(on, used=60)
        assert await _pass(on) == (1, 0, 0)
        token = bind_tenant(on.a)
        try:
            async with _app(on):
                found = await needs._own_agents(UserContext(
                    email=ALICE, role=UserRole.EMPLOYEE, organization_id=on.a,
                    access=build_access([], roles=["member"])))
        finally:
            release_tenant(token)
        [card] = found.signals()
        assert TOOL not in str(card) and "tool.example" not in str(card)

    async def test_nobody_else_sees_it(self, on, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_unused_signin_orgs", "*")
        _signin(on, used=60)
        assert await _pass(on) == (1, 0, 0)
        assert await _bell(on, CAROL) == ([], "ok")
        assert await _bell(on, BOB, on.b) == ([], "ok")
        assert await _bell(on, ALICE, on.b) == ([], "ok")
        assert len((await _bell(on, f" {ALICE.upper()} "))[0]) == 1

    async def test_with_the_flag_off_the_source_is_absent(self, on, monkeypatch):
        _noticed(on, _signin(on, used=60), 1)
        monkeypatch.setattr(get_settings(), "agent_unused_signin_orgs", "")
        assert await _bell(on, ALICE) == ([], "absent")


async def _cards(w: Any, email: str) -> dict[str, dict]:  # noqa: F811
    """The answer of ``GET /agent-access/connections``, by the id of the sign-in."""
    user = UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=w.a,
                       access=build_access([], roles=["member"]))
    token = bind_tenant(w.a)
    try:
        async with _app(w):
            answer = await agent_access.list_my_connections(user, None, None)
    finally:
        release_tenant(token)
    return {row["id"]: row for row in json.loads(answer.body)["connections"]}


@_DB_GATE
class TestTheCard:
    """EA-20e: the list of the member says which sign-in ends, and when."""

    async def test_only_a_sign_in_with_a_notice_has_the_day(self, on):
        old, new = _signin(on, used=60), _signin(on, used=1)
        works = _signin(on, used=28)
        _refresh(on, works, 2)
        assert all("unused_end" not in row for row in (await _cards(on, ALICE)).values())
        assert await _pass(on) == (2, 0, 0)
        cards = await _cards(on, ALICE)
        assert "unused_end" not in cards[new]
        assert cards[old]["unused_end"]["works"] is False
        assert cards[works]["unused_end"]["works"] is True
        assert cards[old]["unused_end"]["ends_at"] > cards[old]["last_used_at"]
        _renew(on, old)
        assert "unused_end" not in (await _cards(on, ALICE))[old]

    async def test_the_flag_off_and_a_failed_read_keep_the_list(self, on, monkeypatch):
        one = _signin(on, used=60)
        assert await _pass(on) == (1, 0, 0)

        async def broken(*_: Any) -> list[Any]:
            raise RuntimeError("no answer")

        with monkeypatch.context() as m:
            m.setattr(agent_tokens, "unused_notices", broken)
            assert "unused_end" not in (await _cards(on, ALICE))[one]
        with monkeypatch.context() as m:
            m.setattr(get_settings(), "agent_unused_signin_orgs", "")
            assert "unused_end" not in (await _cards(on, ALICE))[one]
        assert "unused_end" in (await _cards(on, ALICE))[one]
