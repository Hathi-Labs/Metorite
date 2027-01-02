"""WS-55 EA-20a (task 7332): the rule for an unused agent sign-in, and its dry run.

Spec: ``project-docs/specs/external_agent_access.md`` §10.10. The rule is
``agent_tokens.unused_signins_sql`` over ``filters.live_run_sql``, and the dry
run is ``scripts/agent_signin_report.py``.

It runs on a REAL Postgres, on the phase-4-promoted catalog and as the
NON-privileged app role, so FORCE RLS holds. Time moves by a backdate.

What it pins:

* 26 days with no use keeps a sign-in, 27 days gives the notice, and 30 days is
  over. A sign-in that was never used gets its notice at day 4 and is over at
  day 7.
* A renewal, or an act of an agent on a run, counts as use. An act of a person
  does not.
* An open run whose lease holds keeps a sign-in. A quiet or a closed run does
  not.
* A sign-in whose refresh token still lives is never over, with any setting.
* A revoked, an expired and a box connection are not in the rule.
* The report reads each organization bound to it, skips one that has no agent
  access, writes nothing, and prints counts and organization ids only.

Named mutations, each one turns a case red: drop ``renew`` from the
``GREATEST`` or from ``never_used``, drop its connection, kind, ``used_at`` or
``revoked_at`` line, read ``min`` for its ``max``, drop ``last_used_at`` or
``acted_at`` from the ``GREATEST``, read ``last_activity_at`` for the act, drop
the lease from ``live_run_sql``, drop ``credential``, ``revoked_at`` or
``expires_at`` from the WHERE, and drop ``SET TRANSACTION READ ONLY``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_unused_signins_r8.py -v -rs
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth, agent_tokens
from acb_common import get_settings
from gateway import agent_run_sweep
from gateway import db as gateway_db
from gateway.routes.projects import filters
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_agent_run_exclusive import _member_row, _seed_task
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "agent_signin_report", _ROOT / "scripts" / "agent_signin_report.py")
assert _SPEC and _SPEC.loader
report = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(report)

ALICE = "alice.unused@example.com"
BOB = "bob.unused@example.com"
DAY = 24 * 3600
TOOL = "Secret Tool Name"
CLIENT = "https://tool.example/client.json"
_numbers = iter(range(70_000, 90_000))


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    with promoted.admin_engine.begin() as c:
        _member_row(c, promoted.org_a, ALICE, "Alice Unused")
        _member_row(c, promoted.org_b, BOB, "Bob Unused")
    return SimpleNamespace(p=promoted, a=promoted.org_a, b=promoted.org_b)


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_access_orgs", "*")
    monkeypatch.delenv(filters.AGENT_RUN_LEASE_ENV, raising=False)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
        c.execute(text("DELETE FROM agent_connection"))
    return world


@asynccontextmanager
async def _app(w: Any):
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        yield


def _signin(w: Any, *, made: float = 100, used: float | None = None, org: str | None = None,
            credential: str = "oauth", revoked: bool = False, ends_in: float = 50,
            scopes: tuple[str, ...] = ("projects:read",)) -> str:
    """A connection made *made* days ago and used *used* days ago."""
    org = org or w.a
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO agent_connection (organization_id, member_email, client_id,"
            " client_name, client_origin, scopes, credential, created_at, last_used_at,"
            " expires_at, revoked_at) VALUES (CAST(:o AS uuid), :m, :client, :name,"
            " 'https://tool.example', CAST(:scopes AS text[]), :cred,"
            " now() - make_interval(secs => :made),"
            " now() - make_interval(secs => CAST(:used AS double precision)),"
            " now() + make_interval(secs => :ends),"
            " CASE WHEN :revoked THEN now() END) RETURNING id"),
            {"o": org, "m": ALICE if org == w.a else BOB, "client": CLIENT, "name": TOOL,
             "scopes": list(scopes), "cred": credential, "made": made * DAY,
             "used": None if used is None else used * DAY, "ends": ends_in * DAY,
             "revoked": revoked}).scalar())


def _run(w: Any, connection: str, *, acted: float, active: float | None = None,
         status: str = "in_progress") -> None:
    """A run of *connection*. The agent acted *acted* days ago. *active* is the
    newest act of anybody, a person too."""
    task = _seed_task(w.p, w.a, ALICE, n=next(_numbers), grant=ALICE)
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_agent_runs (id, organization_id, task_id, member_email,"
            " connection_id, client_via, status, started_by, started_at, last_activity_at,"
            " last_agent_activity_at) VALUES (CAST(:id AS uuid), CAST(:o AS uuid),"
            " CAST(:t AS uuid), :m, CAST(:c AS uuid), 'mcp:tool', :s, 'mcp:tool',"
            " now() - make_interval(secs => :acted), now() - make_interval(secs => :active),"
            " now() - make_interval(secs => :acted))"),
            {"id": str(uuid.uuid4()), "o": w.a, "t": task, "m": ALICE, "c": connection,
             "s": status, "acted": acted * DAY,
             "active": (acted if active is None else active) * DAY})


async def _counts(w: Any, org: str | None = None) -> dict[str, int]:
    """The counts of one organization, with no zero."""
    async with _app(w):
        return {k: v for k, v in (await report.signins(org or w.a)).items() if v}


def _refresh(w: Any, connection: str, ends_in: float, *, used: bool = False,
             revoked: bool = False, kind: str = "refresh") -> None:
    """A token of *connection* that ends in *ends_in* days."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,"
            " expires_at, resource, scope, client_id, code_challenge, redirect_uri, used_at,"
            " revoked_at) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :k, :h,"
            " now() + make_interval(secs => :e), 'r', 's', :code, :code, :code,"
            " CASE WHEN :used THEN now() END, CASE WHEN :revoked THEN now() END)"),
            {"o": w.a, "c": connection, "k": kind, "code": "x" if kind == "code" else None,
             "h": uuid.uuid4().hex * 2,
             "e": ends_in * DAY, "used": used, "revoked": revoked})


# ── The numbers, with no database ───────────────────────────────────────────


def test_the_numbers_of_the_rule() -> None:
    assert (agent_tokens.UNUSED_NEVER_S, agent_tokens.UNUSED_IDLE_S,
            agent_tokens.UNUSED_NOTICE_S) == (7 * DAY, 30 * DAY, 3 * DAY)


def test_the_report_names_a_longer_refresh_lifetime(monkeypatch) -> None:
    """The default refresh token lives no longer than the rule waits."""
    settings = get_settings()
    default = type(settings).model_fields["agent_refresh_token_ttl_s"].default
    assert default <= agent_tokens.UNUSED_IDLE_S
    monkeypatch.setattr(settings, "agent_refresh_token_ttl_s", agent_tokens.UNUSED_IDLE_S)
    assert "NOTE" not in report.settings_line()
    monkeypatch.setattr(settings, "agent_refresh_token_ttl_s", agent_tokens.UNUSED_IDLE_S + 1)
    assert report.settings_line().endswith("NOTE refresh_s is longer than idle_s")


def test_a_failed_run_prints_the_class_only(monkeypatch, capsys) -> None:
    async def broken(*_: Any) -> None:
        raise RuntimeError(f"postgresql://user:secret@host {ALICE}")

    monkeypatch.setattr(report, "report", broken)
    assert report.main([]) == 1
    assert capsys.readouterr().out == "The run failed: RuntimeError\n"


def test_the_real_process_hides_the_log_on_its_output() -> None:
    """The gateway code logs to stdout, and a failed connection there names the
    host and the user. The script sends that log to stderr."""
    dsn = "://secretuser:secretword@127.0.0.1:1/secretdb"
    got = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "agent_signin_report.py")],
        cwd=_ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120,
        check=False,
        env={**os.environ, "DATABASE_URL": f"postgresql+asyncpg{dsn}",
             "CHECKPOINT_DB_URL": f"postgresql{dsn}"})
    lines = got.stdout.splitlines()
    assert got.returncode == 1, got.stderr
    assert len(lines) == 2, lines
    assert lines[0].startswith("SETTINGS access_s=")
    assert lines[1].startswith("The run failed: ")
    assert "secret" not in got.stdout and "127.0.0.1" not in got.stdout


# ── R8 ──────────────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheRule:

    @pytest.mark.parametrize(("made", "used", "want"), [
        (100, 26.9, "keep"), (100, 27.1, "notice"), (100, 29.9, "notice"), (100, 30.1, "over"),
        (60, 60, "over"), (1, 1, "keep"),
    ])
    async def test_a_used_sign_in_by_the_days_since_its_use(self, w, made, used, want):
        _signin(w, made=made, used=used)
        assert await _counts(w) == {"live": 1, want: 1}

    @pytest.mark.parametrize(("made", "want"), [
        (3.9, {"keep": 1}), (4.1, {"notice": 1, "never_used": 1}),
        (6.9, {"notice": 1, "never_used": 1}), (7.1, {"over": 1, "never_used": 1}),
    ])
    async def test_a_sign_in_that_was_never_used(self, w, made, want):
        _signin(w, made=made)
        assert await _counts(w) == {"live": 1, **want}

    async def test_an_act_of_an_agent_is_use_and_an_act_of_a_person_is_not(self, w):
        _run(w, _signin(w, used=40), acted=10, status="completed")
        assert await _counts(w) == {"live": 1, "keep": 1}
        _run(w, _signin(w, used=41), acted=40, active=0, status="completed")
        assert await _counts(w) == {"live": 2, "keep": 1, "over": 1}

    @pytest.mark.parametrize(("ends_in", "want"), [
        (20, "keep"), (2, "notice"), (-1, "over"),
    ])
    async def test_a_live_refresh_token_keeps_the_sign_in(self, w, ends_in, want):
        """A box gave longer tokens, and then it lowered the setting again."""
        _refresh(w, _signin(w, used=40), ends_in)
        assert await _counts(w) == {"live": 1, want: 1}

    async def test_a_live_refresh_token_keeps_its_own_sign_in_only(self, w):
        _signin(w, used=40)
        _refresh(w, _signin(w, used=40), 20)
        assert await _counts(w) == {"live": 2, "keep": 1, "over": 1}

    async def test_the_last_of_two_live_refresh_tokens_counts(self, w):
        """The grace window can leave two live tokens on one sign-in."""
        both = _signin(w, used=40)
        _refresh(w, both, 1)
        _refresh(w, both, 20)
        assert await _counts(w) == {"live": 1, "keep": 1}

    async def test_a_live_refresh_token_with_no_stamp_is_no_unused_sign_in(self, w):
        """No path writes this row. The rule holds for it too."""
        _refresh(w, _signin(w), 5)
        assert await _counts(w) == {"live": 1, "keep": 1}
        _refresh(w, _signin(w), 2)
        assert await _counts(w) == {"live": 2, "keep": 1, "notice": 1}

    @pytest.mark.parametrize("dead", [
        {"used": True}, {"revoked": True}, {"kind": "access"}])
    async def test_a_dead_token_keeps_nothing(self, w, dead):
        _refresh(w, _signin(w, used=40), 20, **dead)
        assert await _counts(w) == {"live": 1, "over": 1}

    async def test_an_open_run_with_a_live_lease_keeps_the_sign_in(self, w):
        """The lease reads each activity, so an answer of a person keeps it."""
        _run(w, _signin(w, used=40), acted=40, active=0.01)
        assert await _counts(w) == {"live": 1, "held": 1}

    async def test_one_live_run_of_two_keeps_the_sign_in(self, w):
        both = _signin(w, used=40)
        _run(w, both, acted=40, active=0.01)
        _run(w, both, acted=41, status="completed")
        assert await _counts(w) == {"live": 1, "held": 1}

    async def test_the_newest_act_of_two_runs_counts(self, w):
        both = _signin(w, used=60)
        _run(w, both, acted=10, status="completed")
        _run(w, both, acted=50, status="completed")
        assert await _counts(w) == {"live": 1, "keep": 1}

    async def test_an_act_on_a_run_makes_a_sign_in_a_used_one(self, w):
        """No stamp, and an act 28 days ago: 30 days count, and not 7."""
        _run(w, _signin(w), acted=28, status="completed")
        assert await _counts(w) == {"live": 1, "notice": 1}

    async def test_a_quiet_run_and_a_closed_run_do_not_keep_it(self, w):
        _run(w, _signin(w, used=40), acted=40, active=1)
        _run(w, _signin(w, used=40), acted=40, active=0.01, status="completed")
        assert await _counts(w) == {"live": 2, "over": 2}

    async def test_an_ended_and_a_box_connection_are_not_in_the_rule(self, w):
        _signin(w, used=40, revoked=True)
        _signin(w, used=40, ends_in=-1)
        _signin(w, used=40, credential="box")
        assert await _counts(w) == {}

    async def test_one_organization_never_counts_another(self, w):
        _signin(w, used=40)
        _signin(w, used=28, org=w.b)
        assert await _counts(w, w.a) == {"live": 1, "over": 1}
        assert await _counts(w, w.b) == {"live": 1, "notice": 1}


@_DB_GATE
class TestTheReport:

    async def _lines(self, w: Any, monkeypatch: Any, only: str | None = None) -> list[str]:
        async def orgs() -> list[str]:
            return [w.a, w.b]

        monkeypatch.setattr(agent_run_sweep, "_organization_ids", orgs)
        lines: list[str] = []
        async with _app(w):
            await report.report(lines.append, only)
        return lines

    async def test_it_prints_counts_and_no_name(self, w, monkeypatch):
        over = _signin(w, used=40)
        _signin(w, made=5)
        _signin(w, used=1)
        held = _signin(w, used=40)
        _run(w, held, acted=40, active=0.01)
        _signin(w, used=28, org=w.b)
        box = _signin(w, made=31, credential="box", scopes=(agent_oauth.BOX_RUNNER,))
        _signin(w, made=10, credential="box")
        _signin(w, made=40, used=35, credential="box")
        lines = await self._lines(w, monkeypatch)
        assert lines[0].startswith("SETTINGS access_s=")
        assert lines[1:] == [
            f"ORG id={w.a} live=4 keep=1 notice=1 over=1 held=1 never_used=1",
            f"BOX id={w.a} live=3 never_used=2 never_used_30d=1 runner=1",
            f"ORG id={w.b} live=1 keep=0 notice=1 over=0 held=0 never_used=0",
            "SKIPPED organizations=0",
            "TOTAL live=5 keep=1 notice=2 over=1 held=1 never_used=1 would_end=3"]
        for value in (ALICE, BOB, TOOL, CLIENT, over, held, box):
            assert value not in "\n".join(lines)
        assert (await self._lines(w, monkeypatch, w.b.upper()))[1:] == [
            f"ORG id={w.b} live=1 keep=0 notice=1 over=0 held=0 never_used=0",
            "SKIPPED organizations=0",
            "TOTAL live=1 keep=0 notice=1 over=0 held=0 never_used=0 would_end=1"]

    async def test_an_id_of_no_organization_is_an_error_and_no_zero(self, w, monkeypatch):
        with pytest.raises(LookupError):
            await self._lines(w, monkeypatch, str(uuid.uuid4()))

    async def test_a_new_token_of_an_old_box_starts_its_age_again(self, w):
        box = _signin(w, made=40, credential="box")
        with w.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO agent_token (organization_id, connection_id, kind, token_hash,"
                " expires_at, resource, scope, created_at) VALUES (CAST(:o AS uuid),"
                " CAST(:c AS uuid), 'access', :h, now() + interval '9 days', 'r', 's',"
                " now() - interval '2 days')"),
                {"o": w.a, "c": box, "h": uuid.uuid4().hex * 2})
        async with _app(w):
            got = await report.boxes(w.a)
        assert (got["never_used"], got["never_used_30d"]) == (1, 0)

    async def test_a_box_with_a_run_or_a_health_report_is_in_use(self, w):
        ran, seen = (_signin(w, made=40, credential="box") for _ in range(2))
        async with _app(w):
            assert (await report.boxes(w.a))["never_used"] == 2
        _run(w, ran, acted=39, status="completed")
        with w.p.admin_engine.begin() as c:
            c.execute(text("INSERT INTO agent_box_health (organization_id, connection_id,"
                           " member_email) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :m)"),
                      {"o": w.a, "c": seen, "m": ALICE})
        async with _app(w):
            assert (await report.boxes(w.a))["never_used"] == 0

    async def test_an_organization_with_no_agent_access_is_skipped(self, w, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_access_orgs", w.b)
        _signin(w, used=40)
        lines = await self._lines(w, monkeypatch)
        assert lines[1:] == [
            "SKIPPED organizations=1",
            "TOTAL live=0 keep=0 notice=0 over=0 held=0 never_used=0 would_end=0"]

    async def test_each_read_of_an_organization_can_write_nothing(self, w, monkeypatch):
        """The server itself refuses a write, in each session of an organization."""
        modes: list[str] = []
        real = gateway_db.tenant_session

        @asynccontextmanager
        async def spy(org: str):
            async with real(org) as db:
                yield db
                modes.append((await db.execute(text("SHOW transaction_read_only"))).scalar())

        monkeypatch.setattr(gateway_db, "tenant_session", spy)
        _signin(w, used=40)
        await self._lines(w, monkeypatch)
        assert modes == ["on"] * 4
