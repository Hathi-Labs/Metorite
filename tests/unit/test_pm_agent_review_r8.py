"""WS-MCP SW-18a — a person accepts agent work before it is done (task 349).

Spec: ``project-docs/specs/agent_coordination.md`` SW-18a.

The setting "Agent work needs review" is the policy key ``review_required``
of the SW-94 store (default false), and the default reviewer is the key
``review_reviewer`` (owner, 2026-11-26). ``POST /agent-policies`` writes them,
and ``agent_policies.policy_for`` reads them: the project, each parent, the
org, then the default. With the setting on, a SIGNED agent's move to done
lands in the review lane of the task's own status set: the first
``in_progress`` status with a word of its name that starts with "review"
(the RA-3 rule: "Preview" does not count). With no such lane the move
goes to done, with a note. A person's move is never redirected. The named
reviewer, or a lead of the project or of an ancestor, approves: the task
moves to done and the open agent run closes. Everybody else gets 403. Dark
behind ``agent_review_enabled`` and ``AGENT_POLICY_ORGS``.

Two halves.

**Database-free (always runs).** The records, the migration text, the policy
key, the CI skip guard and the edge texts of the flag.

**R8 (a real database, as a NON-privileged NOBYPASSRLS role).** The edge and
the person both call the REAL gateway app.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_pm_agent_review_r8.py -v -rs

**The mutations (R7).** ``G`` is ``apps/services/gateway/gateway/routes/projects``.

* R1. ``G/agent_review.py``: ``redirect_for`` ignores ``user.agent``. ``test_a_person_done_is_never_redirected``.
* R2. ``G/agent_review.py``: ``redirect_for`` ignores the setting. ``test_an_agent_done_is_unchanged_with_the_setting_off``.
* R3. ``G/agent_review.py``: ``review_lane_of_set`` ignores the name. ``test_with_no_review_lane_the_done_stays_with_a_note``.
* R4. ``G/authority.py``: ``may_approve_agent_work`` returns True. ``test_a_member_who_is_not_the_reviewer_gets_403``.
* R5. ``G/agent_review.py``: ``_CLAIM_SQL`` drops the wait guard. ``test_a_second_approve_changes_nothing``.
* R6. ``G/agent_review.py``: the approve skips ``close_reviewed_run``. ``test_the_reviewer_approves_and_the_run_closes``.
* R7. ``G/tasks.py``: the PATCH skips ``redirect_for``. ``test_an_agent_done_lands_in_review``.
* R8. ``G/checks.py``: the pass skips ``redirect_for``. ``test_a_passed_check_of_an_agent_lands_in_review``.
* R9. ``G/move.py``: no ``refuse_agent_move``. ``test_an_agent_move_does_not_skip_the_review``.
* R10. ``G/agent_review.py``: ``settle_after_move`` keeps the wait. ``test_a_person_move_ends_the_wait``.
* R11. ``G/agent_review.py``: ``redirect_for`` reads no current category. ``test_a_done_task_never_opens_again_into_review``.
* R12. ``G/agent_review.py``: ``redirect_for`` skips a cancelled task. ``test_an_agent_done_of_a_cancelled_task_lands_in_review``.
* R13. ``G/move.py``: ``_plan`` skips ``refuse_agent_move_out``. ``test_an_agent_moves_no_work_into_a_new_child_project`` and ``test_a_carried_subtask_keeps_the_review``.
* R14. ``G/core.py``: ``apply_status_transition`` keeps the wait. ``test_mark_done_by_a_person_ends_the_wait``.
* R15. ``G/agent_review.py``: ``needs_review`` reads ``policy_for`` with the
  key ``review_cap`` or returns False. ``test_a_project_row_turns_review_on``.
* R16. ``apps/services/gateway/gateway/routes/agent_policies.py``: ``policy_for``
  reads the project only (``levels`` without the org).
  ``test_an_org_row_turns_it_on_for_every_project``.
* R17. ``G/agent_review.py``: ``needs_review`` passes the task's project
  alone, with no walk. ``test_a_parent_row_reaches_a_child_project``.
* R18. ``G/agent_review.py``: ``reviewer_for`` skips ``_reviewer_sees``.
  ``test_a_reviewer_who_cannot_open_the_project_is_dropped``.
* R19. ``G/agent_review.py``: ``needs_review`` ignores *project_id*.
  ``test_an_agent_move_does_not_skip_the_review`` (the landing in done).
* R20. ``G/agent_review.py``: ``_review_lane_sql`` matches "review" as a
  substring (``strpos``). ``test_a_preview_lane_is_not_the_review_lane`` and
  ``test_a_board_with_only_a_preview_lane_has_no_review_lane``.
* R21. ``G/agent_review.py``: ``_REQUEST_SQL`` drops the lane guard.
  ``test_an_approve_first_leaves_no_wait_on_a_done_task``.
* R22. ``G/agent_review.py``: ``attach_review_outcome`` ignores the status of
  the answer. ``test_the_answer_claims_no_wait_for_a_task_out_of_the_lane``.

**SW-18b, Request changes** (``agent_coordination.md`` SW-18b). The same
route takes ``request_changes`` with a comment. It clears the wait, moves the
task to the work lane, and wakes the run of G1 with one member prompt. The
cases below the SW-18b banner hold one case for each row of G2.

* B1. ``G/agent_review.py``: ``decide_agent_review`` skips
  ``assert_may_approve_agent_work``. ``test_only_the_reviewer_or_a_lead_asks_for_changes``.
* B2. ``G/agent_runs.py``: ``review_wake_skip`` drops the plain question
  row, so the comment answers it.
  ``test_the_comment_never_answers_an_open_question``.
* B3. ``G/agent_review.py``: ``_request_changes_in`` skips the G2 rule and
  wakes no run. ``test_a_completed_run_wakes_and_reads_answered``.
* B4. ``G/agent_review.py``: ``_work_lane_sql`` drops ``NOT`` of the review
  rule. ``test_the_work_lane_is_never_a_review_lane``.
* B5. ``G/agent_review.py``: ``_request_changes_in`` skips ``_task_closed``.
  ``test_a_closed_task_with_a_wait_gets_409``.
* B6. ``G/agent_runs.py``: ``lock_review_run`` loads the run with
  ``_load_run`` and takes no lock.
  ``test_a_question_that_commits_while_the_request_waits_refuses``.
* B7. ``G/agent_review.py``: ``_request_changes_in`` drops the second
  ``_task_closed`` check after the claim.
  ``test_an_archive_that_commits_while_the_claim_waits_refuses``.
* B8. ``G/agent_runs.py``: ``_REVIEW_RUN_SQL`` drops the open run from its
  ``ORDER BY``. ``test_the_open_run_wins_over_a_newer_ended_run``.

**SW-18c, the bell of the reviewer and the wait on the task read**
(``agent_coordination.md`` SW-18c, G1 and G4).

* C1. ``G/agent_review.py``: ``record_request`` skips ``_bell_reviewer``.
  ``test_one_bell_for_each_wait``.
* C2. ``G/agent_review.py``: ``_bell_reviewer`` calls ``notify`` also when the
  wait was there before (move it above the ``started`` test).
  ``test_one_bell_for_each_wait``.
* C3. ``G/agent_review.py``: ``_bell_reviewer`` skips the lead.
  ``test_with_no_reviewer_the_lead_gets_the_bell``.
* C4. ``G/agent_review.py``: ``_bell_reviewer`` sets ``actor_id`` to the
  member's email. ``test_the_member_of_the_agent_gets_the_bell_as_the_reviewer``.
* C5. ``G/agent_review.py``: ``attach_review_wait`` ignores ``review_on()``.
  ``test_the_task_read_shows_the_wait_only_under_the_flag``.

**SW-18d, a decision or a move by hand closes the bell** (task 5833). The
mutations D1 to D5 are in the docstring of ``TestADecisionClosesTheBell``, and
H1 and H2 in the docstring of ``TestAHandMoveClosesTheBell``.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from agent_edge import tools
from skill_projects import manifest as m
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit import test_mcp_edge_task_writes as t
from tests.unit import test_mcp_edge_writes as w

_DB_GATE = w._DB_GATE
live_app = t.live_app
live = t.live
redis_fake = t.redis_fake
_mcp = t._mcp
_send = t._send

_ROOT = Path(__file__).resolve().parents[2]
APPROVE = "/projects/tasks/{task_id}/agent-review"
#: The route of the first build. The rework of 2026-11-27 removed it.
OLD_SETTING = "/projects/nodes/{project_id}/agent-review"
POLICIES = "/agent-policies"
MEMBER = w.MEMBER
REVIEWER = "reviewer@mcpwrites.test"
LEAD = "lead@mcpwrites.test"
OTHER = "other@mcpwrites.test"
ADMIN = "admin@mcpwrites.test"
STRANGER = "stranger@mcpwrites.test"
_APP_ROLE = "acb_app_agentreview"
_APP_PW = "agentreview_scratch_pw"


@pytest.fixture
def review_on(monkeypatch, world):
    """Both gates on: the review flag, and the policy store for this org only."""
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_review_enabled", True)
    monkeypatch.setattr(settings, "agent_policy_orgs", world.org)


def _migration() -> str:
    """The migration of SW-18a, found by CONTENT, never by number (R1)."""
    for path in sorted((_ROOT / "infra" / "postgres").glob("*.sql")):
        body = path.read_text(encoding="utf-8")
        if "ADD COLUMN IF NOT EXISTS agent_review_requested_at" in body:
            return body
    raise AssertionError("no migration adds pm_tasks.agent_review_requested_at")


# ═══════════════════════════════════════════════════════════════════════════
# Database-free
# ═══════════════════════════════════════════════════════════════════════════


class TestTheRecords:
    def test_the_approve_is_a_persons_act_off_the_edge(self):
        rows = {(r.method, r.path): r for r in m.MANIFEST}
        assert rows[("POST", APPROVE)].cls == "C"
        assert rows[("POST", APPROVE)].tool == "approve_agent_work"
        # SW-18c built the chat tool. It stays off the MCP edge.
        assert "approve_agent_work" not in m.PLANNED
        assert ("POST", APPROVE) not in agent_oauth.MCP_ROUTES
        assert ("POST", APPROVE) not in agent_oauth.MCP_WRITE_ROUTES

    def test_the_setting_route_is_gone(self):
        """Owner, 2026-11-26: the policy store holds the setting. No route of
        the Projects router writes it, and no chat tool is planned for it."""
        from gateway.routes.projects import agent_review

        assert ("PUT", OLD_SETTING) not in {(r.method, r.path) for r in m.MANIFEST}
        assert "set_agent_review" not in m.PLANNED
        assert not hasattr(agent_review, "set_agent_review")
        from gateway.routes.projects import authority
        assert not hasattr(authority, "assert_may_set_agent_review")

    def test_the_setting_is_read_from_the_policy_store(self):
        """The one reader (``policy_for``) and the one walk: no SQL of
        ``agent_review.py`` names a project column of the setting."""
        import inspect

        from gateway.routes.projects import agent_review

        src = inspect.getsource(agent_review)
        assert "agent_work_needs_review" not in src
        assert "agent_review_default_reviewer" not in src
        assert "WITH RECURSIVE" not in src.upper() and "parent_project_id" not in src
        assert "from gateway.routes.agent_policies import policy_for" in src
        assert agent_review.REVIEW_KEY == "review_required"
        assert agent_review.REVIEWER_KEY == "review_reviewer"

    def test_the_store_imports_first_with_no_cycle(self):
        """``agent_policies`` imports the projects package, which imports
        ``agent_review`` through ``tasks.py``. So ``agent_review`` imports the
        store inside the read. A module import makes a cycle, and this fresh
        interpreter then fails."""
        import subprocess
        import sys

        done = subprocess.run(
            [sys.executable, "-c", "import gateway.routes.agent_policies"],
            capture_output=True, text=True, timeout=300, cwd=_ROOT, check=False)
        assert done.returncode == 0, done.stderr[-2000:]

    def test_the_reviewer_key_takes_an_email_or_null(self):
        from gateway.routes import agent_policies as ap

        spec = ap.REGISTRY["review_reviewer"]
        assert (spec.form, spec.kind, spec.default, spec.tiers) == (
            "task", "member_or_null", None, False)
        assert set(spec.scopes) == {"organization", "project"}
        # A lead writes it for the lead's own project, as the PUT of the first
        # build let a lead do. So it is not on the auth path.
        assert not spec.auth_path and not spec.admin_only
        assert ap.REGISTRY["review_required"].tiers is spec.tiers
        assert ap.check_value(spec, " Reviewer@MCPWrites.TEST ") == REVIEWER
        assert ap.check_value(spec, None) is None
        for bad in ("", "  ", "no-at-sign", 5, True, ["a@b.c"], "a@b.c\x00"):
            with pytest.raises(ValueError):
                ap.check_value(spec, bad)

    def test_the_review_word_and_codes(self):
        import inspect

        from gateway.routes.projects import agent_review, checks

        # The review lane takes the one word-start rule of RA-3, not a word
        # of its own (SW-18a fix round 2).
        assert not hasattr(agent_review, "REVIEW_WORD")
        src = inspect.getsource(agent_review)
        assert "from gateway.routes.projects.analytics_waiting import review_lane_sql" in src
        assert "strpos(" not in src
        assert checks.WAITING_REVIEW in tools.CHECK_NOT_CLOSED
        assert agent_review.OUTCOME_REVIEW_REQUESTED == "review_requested"
        assert agent_review.OUTCOME_NO_REVIEW_LANE == "no_review_lane"
        # The edge maps each code to its own text (``tools.review_note``).
        assert set(tools.REVIEW_OUTCOME_TEXTS) == {
            agent_review.OUTCOME_REVIEW_REQUESTED, agent_review.OUTCOME_NO_REVIEW_LANE}

    def test_the_migration_is_expand_only(self):
        body = _migration()
        for column in ("agent_reviewer", "agent_review_requested_at"):
            assert f"ALTER TABLE pm_tasks ADD COLUMN IF NOT EXISTS {column}" in body, column
        assert "SET lock_timeout" in body
        sql = body.split("-- ===")[-1]
        assert "DROP " not in sql.upper()
        # Owner, 2026-11-26: the setting is in the policy store, so the file
        # adds no project column and no project CHECK.
        assert "pm_projects" not in sql
        assert "agent_work_needs_review" not in sql
        assert sql.count("NOT VALID") == 1 and sql.count("VALIDATE CONSTRAINT") == 1

    def test_this_suite_is_named_in_the_ci_skip_guard(self):
        """An R8 suite that CI does not list skips in silence when the database
        gate is disarmed. Both workflows read the ``r8`` lists of
        ``tests/fences.json``, and the suite asks the shared reader
        (``tests/unit/_r8_lists.py``) and never reads a workflow."""
        assert "tests/unit/test_pm_agent_review_r8.py" in r8_lists.must_run()


class TestTheAnswer:
    def test_the_answer_claims_no_wait_for_a_task_out_of_the_lane(self):
        """A person's approve can commit while an agent's PATCH runs. The
        answer then shows the task out of the review lane, and it must not
        say that the task waits."""
        from gateway.routes.projects import agent_review

        lane = SimpleNamespace(id="11111111-1111-1111-1111-111111111111")
        redirect = agent_review.Redirect(lane=lane, reviewer=REVIEWER)
        waits = {"status_id": lane.id}
        agent_review.attach_review_outcome(waits, redirect)
        assert waits["agent_review"]["outcome"] == "review_requested"
        left = {"status_id": "22222222-2222-2222-2222-222222222222"}
        agent_review.attach_review_outcome(left, redirect)
        assert "agent_review" not in left
        # With no review lane the note says so, whatever the status.
        none = {"status_id": left["status_id"]}
        agent_review.attach_review_outcome(none, agent_review.Redirect(lane=None, reviewer=None))
        assert none["agent_review"]["outcome"] == "no_review_lane"
        quiet: dict[str, Any] = {"status_id": lane.id}
        agent_review.attach_review_outcome(quiet, None)
        assert "agent_review" not in quiet


class TestTheEdgeTexts:
    def test_the_flag_fills_the_review_sentences(self, monkeypatch):
        settings = get_settings()
        monkeypatch.setattr(settings, "agent_access_writes_enabled", True)
        monkeypatch.setattr(settings, "agent_task_checks_enabled", True)
        monkeypatch.setattr(settings, "agent_review_enabled", False)
        status_off = tools.TOOLS["set_task_status"].describe()["description"]
        check_off = tools.TOOLS["report_check"].describe()["description"]
        for described in (status_off, check_off):
            assert "review" not in described and "[[" not in described
        monkeypatch.setattr(settings, "agent_review_enabled", True)
        status_on = tools.TOOLS["set_task_status"].describe()["description"]
        check_on = tools.TOOLS["report_check"].describe()["description"]
        assert "lands in its in progress status whose name says review" in status_on
        assert "the move goes to done" in status_on
        assert "waiting_review" in check_on
        assert "the result also holds review" in check_on
        assert "[[" not in status_on and "[[" not in check_on


# ═══════════════════════════════════════════════════════════════════════════
# R8: the real gateway app
# ═══════════════════════════════════════════════════════════════════════════


def _grant(seeder: Any, project: str, who: str) -> None:
    seeder.one("INSERT INTO pm_project_grants (project_id, subject, created_by,"
               " organization_id) VALUES (CAST(:p AS uuid), :s, :a, CAST(:o AS uuid))"
               " RETURNING project_id", p=project, s=who, a=w.OWNER, o=seeder.org)


def _policy(key: str, scope_kind: str, scope_id: str | None, value: Any, *,
            clear: bool = False) -> dict[str, Any]:
    """The body of one save of ``POST /agent-policies``, tier ``any``."""
    body: dict[str, Any] = {"key": key, "scope_kind": scope_kind, "scope_id": scope_id,
                            "tier": "any", "value": value}
    if clear:
        body["clear"] = True
    return body


async def _save(world, email: str, body: dict[str, Any], *, expect: int = 201
                ) -> httpx.Response:
    """One save through the real route, as the person *email*."""
    sent = await _person(world, email, "POST", POLICIES, body=body)
    assert sent.status_code == expect, (body, sent.text)
    return sent


@pytest.fixture
async def seeded(live, review_on):
    """The project rows of the four projects of :func:`world`, saved once
    through ``POST /agent-policies`` by the lead (a lead of an ancestor).
    "Off" gets no row, so it reads the default, false."""
    if not getattr(live, "policies_saved", False):
        for project, reviewer in ((live.team, REVIEWER), (live.plain, REVIEWER),
                                  (live.open, None), (live.preview, None),
                                  (live.preview_only, None)):
            await _save(live, LEAD, _policy("review_required", "project", project, True))
            if reviewer is not None:
                await _save(live, LEAD, _policy("review_reviewer", "project", project, reviewer))
        live.policies_saved = True
    return live


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog: two tenants. The first has the agent's
    member, a reviewer, a lead, a member with no say and an org admin, and
    four projects. The policy rows come from :func:`seeded`. The app role is
    NOSUPERUSER NOBYPASSRLS, so FORCE RLS binds each request."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_agentreview"
    w._clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                       "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))
    org, other_org = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org, "agentreview"), (other_org, "agentreview-b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
    a = w._Seeder(eng, org)
    a.number = 100_000
    for who in (MEMBER, REVIEWER, LEAD, OTHER):
        a.member(who, ["feature:projects"])
    a.member(ADMIN, ["feature:projects", "admin:settings:manage"])
    names = ("Team", "Plain", "Off", "Open", "Preview", "Preview only")
    projects = {name: a.project(name, in_space=True) for name in names}
    for project in projects.values():
        space = a.root(project)
        for who in (REVIEWER, LEAD, OTHER):
            _grant(a, space, who)
        a.one("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid) RETURNING id",
              l=LEAD, p=space)
    team, plain, off, open_, preview, preview_only = (projects[n] for n in names)
    s = SimpleNamespace(
        todo=a.status(team, "To do", "todo", 0),
        doing=a.status(team, "Doing", "in_progress", 1),
        review=a.status(team, "In Review", "in_progress", 2),
        done=a.status(team, "Done", "done", 3),
        cancelled=a.status(team, "Dropped", "cancelled", 4),
        p_todo=a.status(plain, "To do", "todo", 0),
        p_doing=a.status(plain, "Doing", "in_progress", 1),
        p_done=a.status(plain, "Done", "done", 3),
        o_doing=a.status(off, "Doing", "in_progress", 1),
        o_review=a.status(off, "Code review", "in_progress", 2),
        o_done=a.status(off, "Done", "done", 3),
        n_doing=a.status(open_, "Doing", "in_progress", 1),
        n_review=a.status(open_, "Needs review", "in_progress", 2),
        n_done=a.status(open_, "Done", "done", 3),
        # RA-3: "Preview" and "In preview" come first and are not review lanes.
        v_doing=a.status(preview, "Doing", "in_progress", 1),
        v_preview=a.status(preview, "Preview", "in_progress", 2),
        v_in_preview=a.status(preview, "In preview", "in_progress", 3),
        v_review=a.status(preview, "In review", "in_progress", 4),
        v_done=a.status(preview, "Done", "done", 5),
        q_doing=a.status(preview_only, "Doing", "in_progress", 1),
        q_preview=a.status(preview_only, "Preview", "in_progress", 2),
        q_done=a.status(preview_only, "Done", "done", 3),
    )
    b = w._Seeder(eng, other_org)
    b.number = 200_000
    b_project = b.project("Elsewhere")
    b_status = b.status(b_project, "Doing", "in_progress", 1)
    b.status(b_project, "Done", "done", 3)
    b_task = b.task(b_project, b_status, "sw18a another tenant")
    b.one("UPDATE pm_tasks SET agent_review_requested_at = now(), agent_reviewer = :r"
          " WHERE id = CAST(:t AS uuid) RETURNING id", r=REVIEWER, t=b_task)
    world_ = SimpleNamespace(admin=eng, org=org, seeder=a, team=team, plain=plain, off=off,
                             open=open_, preview=preview, preview_only=preview_only,
                             s=s, c={}, tok={}, task=a.task, b_task=b_task)
    for name, scopes in (("write", w.WRITE_SCOPES), ("read", ("projects:read",))):
        world_.c[name], world_.tok[name] = a.connection(scopes=scopes)
    world_.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield world_

    eng.dispose()
    w._drop_database(admin_url, dedicated)


async def _person(world, email: str, method: str, path: str, *,
                  body: dict[str, Any] | None = None,
                  headers: dict[str, str] | None = None) -> httpx.Response:
    """One request to the gateway app as the member *email*, through the
    internal bearer: a person, never a signed agent."""
    from gateway.main import app as gateway_app

    raw = json.dumps(body).encode() if body is not None else b""
    sent = {**(headers or {}), "Authorization": f"Bearer {t.INTERNAL}", "X-User-Email": email}
    if body is not None:
        sent["Content-Type"] = "application/json"

    async def go() -> httpx.Response:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway_app),
                                     base_url="http://gateway.test") as client:
            return await client.request(method, path, headers=sent, content=raw)
    return await t._in_scope(world, go)


def _row(world, task: str) -> Any:
    return t._row(world, task)


def _version(world, task: str) -> str:
    return _row(world, task).updated_at.isoformat()


async def _agent_done(world, task: str, status: str) -> dict[str, Any]:
    result = await _mcp(world, "write", "set_task_status", {
        "task_id": task, "status_id": status, "expected_version": _version(world, task)})
    assert result["isError"] is False, result
    return result["structuredContent"]


async def _approve(world, email: str, task: str) -> httpx.Response:
    return await _person(world, email, "POST", APPROVE.format(task_id=task),
                         body={"decision": "approve"})


def _status_changes(world, task: str) -> int:
    with world.admin.begin() as c:
        return int(c.execute(text(
            "SELECT count(*) FROM pm_activities WHERE task_id = CAST(:t AS uuid)"
            " AND type = 'status_change'"), {"t": task}).scalar() or 0)


@pytest.mark.usefixtures("review_on", "seeded")
class TestTheRedirectOnARealDatabase:
    pytestmark = _DB_GATE

    async def test_an_agent_done_lands_in_review(self, live):
        task = live.task(live.team, live.s.doing, "sw18a agent done")
        got = await _agent_done(live, task, live.s.done)
        assert got["status"]["id"] == live.s.review
        assert got["status"]["name"] == {"untrusted_text": "In Review"}
        # The tool says why the done landed in review (SW-18a fix round 1).
        assert got["review"] == {"outcome": "review_requested",
                                 "note": tools.REVIEW_OUTCOME_TEXTS["review_requested"]}
        row = _row(live, task)
        assert str(row.status_id) == live.s.review and row.completed_at is None
        assert row.agent_reviewer == REVIEWER and row.agent_review_requested_at is not None
        assert got["version"] == row.updated_at.isoformat()
        # The gateway answer of the same PATCH names the outcome.
        again = await _send(live, "PATCH", f"/projects/tasks/{task}",
                            body={"status_id": live.s.done},
                            headers={"If-Match": _version(live, task)})
        assert again.status_code == 200, again.text
        body = again.json()
        assert body["status_id"] == live.s.review
        assert body["agent_review"]["outcome"] == "review_requested"
        assert body["agent_review"]["reviewer"] == REVIEWER
        # A second done keeps the first wait.
        assert _row(live, task).agent_review_requested_at == row.agent_review_requested_at

    async def test_an_agent_done_of_a_cancelled_task_lands_in_review(self, live):
        """P1-a: a person's Cancel is not undone by an agent's done that skips
        the review."""
        task = live.task(live.team, live.s.cancelled, "sw18a cancelled")
        got = await _agent_done(live, task, live.s.done)
        assert got["status"]["id"] == live.s.review
        row = _row(live, task)
        assert str(row.status_id) == live.s.review and row.completed_at is None
        assert row.agent_reviewer == REVIEWER and row.agent_review_requested_at is not None

    async def test_a_done_task_never_opens_again_into_review(self, live):
        task = live.task(live.team, live.s.done, "sw18a done already")
        sent = await _send(live, "PATCH", f"/projects/tasks/{task}",
                           body={"status_id": live.s.done})
        assert sent.status_code == 200, sent.text
        assert sent.json()["status_id"] == live.s.done and "agent_review" not in sent.json()
        row = _row(live, task)
        assert str(row.status_id) == live.s.done and row.agent_review_requested_at is None

    async def test_an_agent_done_is_unchanged_with_the_setting_off(self, live):
        task = live.task(live.off, live.s.o_doing, "sw18a setting off")
        got = await _agent_done(live, task, live.s.o_done)
        assert got["status"]["id"] == live.s.o_done and "review" not in got
        row = _row(live, task)
        assert str(row.status_id) == live.s.o_done and row.completed_at is not None
        assert row.agent_review_requested_at is None
        other = live.task(live.off, live.s.o_doing, "sw18a setting off again")
        sent = await _send(live, "PATCH", f"/projects/tasks/{other}",
                           body={"status_id": live.s.o_done})
        assert sent.status_code == 200 and "agent_review" not in sent.json()

    async def test_an_agent_done_is_unchanged_with_the_flag_off(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_review_enabled", False)
        task = live.task(live.team, live.s.doing, "sw18a flag off")
        got = await _agent_done(live, task, live.s.done)
        assert got["status"]["id"] == live.s.done
        assert _row(live, task).agent_review_requested_at is None
        approve = await _approve(live, REVIEWER, task)
        assert approve.status_code == 404, approve.text

    async def test_with_the_store_off_the_setting_reads_false(self, live, monkeypatch):
        """``AGENT_POLICY_ORGS`` does not name the org: ``policy_for`` reads no
        row and gives the default, so an agent's done goes to done although
        the project row says true. The store's route answers 404 too."""
        monkeypatch.setattr(get_settings(), "agent_policy_orgs", "")
        task = live.task(live.team, live.s.doing, "sw18a store off")
        got = await _agent_done(live, task, live.s.done)
        assert got["status"]["id"] == live.s.done
        row = _row(live, task)
        assert row.completed_at is not None and row.agent_review_requested_at is None
        other = live.task(live.team, live.s.doing, "sw18a store off again")
        sent = await _send(live, "PATCH", f"/projects/tasks/{other}",
                           body={"status_id": live.s.done})
        assert sent.status_code == 200 and "agent_review" not in sent.json()
        saved = await _person(live, LEAD, "POST", POLICIES,
                              body=_policy("review_required", "project", live.team, False))
        assert saved.status_code == 404, saved.text

    async def test_with_no_review_lane_the_done_stays_with_a_note(self, live):
        through_mcp = live.task(live.plain, live.s.p_doing, "sw18a no lane mcp")
        got = await _agent_done(live, through_mcp, live.s.p_done)
        assert got["status"]["id"] == live.s.p_done
        assert got["review"]["outcome"] == "no_review_lane"
        assert "So the task moved to done" in got["review"]["note"]
        task = live.task(live.plain, live.s.p_doing, "sw18a no lane")
        sent = await _send(live, "PATCH", f"/projects/tasks/{task}",
                           body={"status_id": live.s.p_done},
                           headers={"If-Match": _version(live, task)})
        assert sent.status_code == 200, sent.text
        body = sent.json()
        assert body["status_id"] == live.s.p_done
        assert body["agent_review"]["outcome"] == "no_review_lane"
        assert "no in progress status whose name says review" in body["agent_review"]["note"]
        row = _row(live, task)
        assert row.completed_at is not None and row.agent_review_requested_at is None

    async def test_a_preview_lane_is_not_the_review_lane(self, live):
        """RA-3: the review lane is a word that starts with "review", not a
        substring. "Preview" and "In preview" come first in lane order, and
        the done still lands in "In review"."""
        task = live.task(live.preview, live.s.v_doing, "sw18a preview first")
        got = await _agent_done(live, task, live.s.v_done)
        assert got["status"]["id"] == live.s.v_review
        assert got["review"]["outcome"] == "review_requested"
        row = _row(live, task)
        assert str(row.status_id) == live.s.v_review and row.completed_at is None
        assert row.agent_review_requested_at is not None

    async def test_a_board_with_only_a_preview_lane_has_no_review_lane(self, live):
        task = live.task(live.preview_only, live.s.q_doing, "sw18a preview only")
        got = await _agent_done(live, task, live.s.q_done)
        assert got["status"]["id"] == live.s.q_done
        assert got["review"]["outcome"] == "no_review_lane"
        row = _row(live, task)
        assert str(row.status_id) == live.s.q_done and row.completed_at is not None
        assert row.agent_review_requested_at is None

    async def test_an_approve_first_leaves_no_wait_on_a_done_task(self, live):
        """P2-3 of the review, the race made exact. An agent's second done
        read the task in the review lane with a wait. A person's approve then
        committed: no wait, and the task is done. The late wait write must
        match nothing, write no system line, and the answer must claim no
        wait. Without the lane guard, READ COMMITTED lets the write match."""
        from acb_common.db import bind_tenant, release_tenant
        from gateway.db import tenant_session
        from gateway.routes.projects import agent_review

        task = live.task(live.team, live.s.done, "sw18a approve first")
        # The row as the PATCH read it, before the approve.
        stale = SimpleNamespace(id=task, status_id=live.s.review)
        redirect = agent_review.Redirect(lane=SimpleNamespace(id=live.s.review),
                                         reviewer=REVIEWER)
        agent = SimpleNamespace(email=MEMBER, agent=object())

        async def go() -> tuple[bool, Any]:
            token = bind_tenant(live.org)
            try:
                async with tenant_session() as db:
                    wrote = await agent_review.record_request(db, agent, task, redirect)
                    row = await agent_review.settle_review(
                        db, agent, task, stale, redirect, None, stale)
                    return wrote, row
            finally:
                release_tenant(token)
        wrote, row = await t._in_scope(live, go)
        assert wrote is False
        assert str(row.status_id) == live.s.done
        answer: dict[str, Any] = {"status_id": str(row.status_id)}
        agent_review.attach_review_outcome(answer, redirect)
        assert "agent_review" not in answer
        after = _row(live, task)
        assert str(after.status_id) == live.s.done
        assert after.agent_reviewer is None and after.agent_review_requested_at is None
        with live.admin.begin() as c:
            lines = c.execute(text(
                "SELECT count(*) FROM pm_activities WHERE task_id = CAST(:t AS uuid)"
                " AND type = 'system'"), {"t": task}).scalar()
        assert lines == 0

    async def test_a_person_done_is_never_redirected(self, live):
        task = live.task(live.team, live.s.doing, "sw18a person done")
        sent = await _person(live, MEMBER, "PATCH", f"/projects/tasks/{task}",
                             body={"status_id": live.s.done})
        assert sent.status_code == 200, sent.text
        assert sent.json()["status_id"] == live.s.done and "agent_review" not in sent.json()
        row = _row(live, task)
        assert str(row.status_id) == live.s.done and row.agent_review_requested_at is None

    async def test_a_passed_check_of_an_agent_lands_in_review(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_task_checks_enabled", True)
        task = live.task(live.team, live.s.doing, "sw18a check")
        live.seeder.one("UPDATE pm_tasks SET check_text = 'gh pr view 9'"
                        " WHERE id = CAST(:t AS uuid) RETURNING id", t=task)
        result = await _mcp(live, "write", "report_check", {
            "task_id": task, "result": "passed", "evidence": "state MERGED",
            "expected_version": _version(live, task)})
        assert result["isError"] is False, result
        got = result["structuredContent"]
        assert (got["closed"], got["not_closed"]) == (False, "waiting_review")
        assert got["review"] == {"outcome": "review_requested",
                                 "note": tools.REVIEW_OUTCOME_TEXTS["review_requested"]}
        row = _row(live, task)
        assert str(row.status_id) == live.s.review and row.agent_reviewer == REVIEWER
        assert row.check_last_result == "passed"

    async def test_a_passed_check_with_no_review_lane_closes_with_a_note(
            self, live, monkeypatch):
        """P2 of the review: the note of no review lane reaches the agent that
        reported the Check, as it does for ``set_task_status``."""
        monkeypatch.setattr(get_settings(), "agent_task_checks_enabled", True)
        task = live.task(live.plain, live.s.p_doing, "sw18a check no lane")
        live.seeder.one("UPDATE pm_tasks SET check_text = 'gh pr view 9'"
                        " WHERE id = CAST(:t AS uuid) RETURNING id", t=task)
        result = await _mcp(live, "write", "report_check", {
            "task_id": task, "result": "passed", "evidence": "state MERGED",
            "expected_version": _version(live, task)})
        assert result["isError"] is False, result
        got = result["structuredContent"]
        assert (got["closed"], got["not_closed"]) == (True, None)
        assert got["review"] == {"outcome": "no_review_lane",
                                 "note": tools.REVIEW_OUTCOME_TEXTS["no_review_lane"]}
        assert "a lead adds a review status" in got["review"]["note"]
        row = _row(live, task)
        assert str(row.status_id) == live.s.p_done and row.completed_at is not None
        assert row.agent_review_requested_at is None


@pytest.mark.usefixtures("review_on", "seeded")
class TestTheApproveOnARealDatabase:
    pytestmark = _DB_GATE

    async def test_a_member_who_is_not_the_reviewer_gets_403(self, live):
        task = live.task(live.team, live.s.doing, "sw18a not yours")
        await _agent_done(live, task, live.s.done)
        before = _row(live, task)
        refused = await _approve(live, OTHER, task)
        assert refused.status_code == 403, refused.text
        # The agent's own member is not the reviewer either.
        assert (await _approve(live, MEMBER, task)).status_code == 403
        # A signed agent never approves: the pair is off the edge.
        signed = await _send(live, "POST", APPROVE.format(task_id=task),
                             body={"decision": "approve"})
        assert signed.status_code in (401, 403), signed.text
        row = _row(live, task)
        assert str(row.status_id) == live.s.review
        assert row.agent_review_requested_at == before.agent_review_requested_at

    async def test_the_reviewer_approves_and_the_run_closes(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
        task = live.task(live.team, live.s.todo, "sw18a approve")
        claimed = await _mcp(live, "write", "claim_task", {
            "task_id": task, "expected_version": _version(live, task)})
        assert claimed["isError"] is False, claimed
        run_id = claimed["structuredContent"]["agent_run_id"]
        await _agent_done(live, task, live.s.done)
        approved = await _approve(live, REVIEWER, task)
        assert approved.status_code == 200, approved.text
        body = approved.json()
        assert (body["approved"], body["status_id"], body["closed_run_id"]) == (
            True, live.s.done, run_id)
        row = _row(live, task)
        assert str(row.status_id) == live.s.done and row.completed_at is not None
        assert row.agent_reviewer is None and row.agent_review_requested_at is None
        with live.admin.begin() as c:
            run = c.execute(text("SELECT status, ended_at FROM pm_agent_runs"
                                 " WHERE id = CAST(:r AS uuid)"), {"r": run_id}).one()
            line = c.execute(text(
                "SELECT content FROM pm_agent_run_activities WHERE run_id = CAST(:r AS uuid)"
                " ORDER BY seq DESC LIMIT 1"), {"r": run_id}).scalar()
        assert run.status == "completed" and run.ended_at is not None
        assert line["server_close"] == "review" and line["system"] is True

    async def test_a_lead_of_an_ancestor_approves_a_task_with_no_reviewer(self, live):
        task = live.task(live.open, live.s.n_doing, "sw18a lead")
        got = await _agent_done(live, task, live.s.n_done)
        assert got["status"]["id"] == live.s.n_review
        row = _row(live, task)
        assert row.agent_reviewer is None and row.agent_review_requested_at is not None
        # No reviewer is named, so the reviewer of another project has no say.
        assert (await _approve(live, REVIEWER, task)).status_code == 403
        approved = await _approve(live, LEAD, task)
        assert approved.status_code == 200, approved.text
        assert approved.json()["closed_run_id"] is None
        assert str(_row(live, task).status_id) == live.s.n_done

    async def test_a_second_approve_changes_nothing(self, live):
        task = live.task(live.team, live.s.doing, "sw18a twice")
        await _agent_done(live, task, live.s.done)
        first = await _approve(live, REVIEWER, task)
        assert first.status_code == 200, first.text
        moves = _status_changes(live, task)
        version = _version(live, task)
        second = await _approve(live, REVIEWER, task)
        assert second.status_code == 409 and second.json()["detail"] == "not_waiting"
        assert _status_changes(live, task) == moves and _version(live, task) == version

    async def test_a_task_of_another_tenant_reads_as_a_task_that_does_not_exist(self, live):
        refused = await _approve(live, REVIEWER, live.b_task)
        assert refused.status_code == 404, refused.text
        with live.admin.begin() as c:
            still = c.execute(text("SELECT agent_review_requested_at FROM pm_tasks"
                                   " WHERE id = CAST(:t AS uuid)"), {"t": live.b_task}).scalar()
        assert still is not None

    async def test_a_person_move_ends_the_wait(self, live):
        task = live.task(live.team, live.s.doing, "sw18a person move")
        await _agent_done(live, task, live.s.done)
        sent = await _person(live, MEMBER, "PATCH", f"/projects/tasks/{task}",
                             body={"status_id": live.s.doing})
        assert sent.status_code == 200, sent.text
        row = _row(live, task)
        assert row.agent_review_requested_at is None and row.agent_reviewer is None
        refused = await _approve(live, REVIEWER, task)
        assert refused.status_code == 409 and refused.json()["detail"] == "not_waiting"

    async def test_an_agent_move_does_not_skip_the_review(self, live):
        """The member made both tasks, so the move rule of D-OP-14 passes and
        the review rule is the one that refuses."""
        async def made(title: str) -> str:
            result = await _mcp(live, "write", "create_task",
                                {"project_id": live.team, "title": title})
            assert result["isError"] is False, result
            return result["structuredContent"]["task"]["id"]

        waiting = await made("sw18a move waiting")
        await _agent_done(live, waiting, live.s.done)
        moved = await _send(live, "POST", "/projects/tasks/move", body={
            "task_ids": [waiting], "destination_project_id": live.off, "accepted_drops": []})
        assert moved.status_code == 403, moved.text
        assert moved.json()["detail"]["error"] == "review_waiting"
        fresh = await made("sw18a move out")
        out = await _send(live, "POST", "/projects/tasks/move", body={
            "task_ids": [fresh], "destination_project_id": live.off, "accepted_drops": [],
            "status_map": {live.s.todo: live.s.o_done}})
        assert out.status_code == 403, out.text
        assert out.json()["detail"]["error"] == "review_project"
        assert str(_row(live, fresh).project_id) == live.team
        assert str(_row(live, waiting).project_id) == live.team
        # Into a reviewed project from one with the setting off: no landing in done.
        made_off = await _mcp(live, "write", "create_task",
                              {"project_id": live.off, "title": "sw18a move in"})
        assert made_off["isError"] is False, made_off
        incoming = made_off["structuredContent"]["task"]["id"]
        landed = await _send(live, "POST", "/projects/tasks/move", body={
            "task_ids": [incoming], "destination_project_id": live.team, "accepted_drops": [],
            "status_map": {live.s.o_doing: live.s.done}})
        assert landed.status_code == 403, landed.text
        assert landed.json()["detail"]["error"] == "review_needed"
        assert str(_row(live, incoming).project_id) == live.off

    async def test_an_agent_moves_no_work_into_a_new_child_project(self, live):
        """Gap (a): an agent makes a child project and moves its own task
        there. A row on the child can turn the policy off, so the move out of
        the reviewed project is a person's act, in the preview and in the
        apply."""
        child = await _send(live, "POST", "/projects/nodes", body={
            "name": "sw18a child", "parent_project_id": live.team})
        assert child.status_code in (200, 201), child.text
        child_id = child.json()["id"]
        made = await _mcp(live, "write", "create_task",
                          {"project_id": live.team, "title": "sw18a to the child"})
        assert made["isError"] is False, made
        task = made["structuredContent"]["task"]["id"]
        body = {"task_ids": [task], "destination_project_id": child_id, "accepted_drops": []}
        preview = await _send(live, "POST", "/projects/tasks/move/preview", body=body)
        assert preview.status_code == 403, preview.text
        assert preview.json()["detail"]["error"] == "review_project"
        moved = await _send(live, "POST", "/projects/tasks/move", body=body)
        assert moved.status_code == 403, moved.text
        assert moved.json()["detail"]["error"] == "review_project"
        assert str(_row(live, task).project_id) == live.team

    async def test_a_carried_subtask_keeps_the_review(self, live):
        """Gap (b): the parent sits in a project with the setting off, and its
        subtask in a reviewed project. A move that carries the subtask out is
        refused, for a wait and for the project alike."""
        seeder = live.seeder
        off2 = seeder.project("sw18a off two", in_space=True)
        for who in (REVIEWER, LEAD, OTHER):
            _grant(seeder, seeder.root(off2), who)
        seeder.status(off2, "Doing", "in_progress", 1)
        seeder.status(off2, "Done", "done", 3)
        parent = live.task(live.off, live.s.o_doing, "sw18a parent")
        seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                   " RETURNING id", m=MEMBER, t=parent)
        child = live.task(live.team, live.s.review, "sw18a carried child")
        seeder.one("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid),"
                   " agent_review_requested_at = now(), agent_reviewer = :r"
                   " WHERE id = CAST(:t AS uuid) RETURNING id", p=parent, r=REVIEWER, t=child)
        body = {"task_ids": [parent], "destination_project_id": off2, "accepted_drops": [],
                "include_subtasks": True}
        waiting = await _send(live, "POST", "/projects/tasks/move", body=body)
        assert waiting.status_code == 403, waiting.text
        assert waiting.json()["detail"]["error"] == "review_waiting"
        preview = await _send(live, "POST", "/projects/tasks/move/preview", body=body)
        assert preview.status_code == 403 and preview.json()["detail"]["error"] == "review_waiting"
        seeder.one("UPDATE pm_tasks SET agent_review_requested_at = NULL, agent_reviewer = NULL"
                   " WHERE id = CAST(:t AS uuid) RETURNING id", t=child)
        out = await _send(live, "POST", "/projects/tasks/move", body=body)
        assert out.status_code == 403, out.text
        assert out.json()["detail"]["error"] == "review_project"
        assert str(_row(live, parent).project_id) == live.off
        assert str(_row(live, child).project_id) == live.team
        # Without the subtask, the parent leaves a project with the setting off.
        alone = await _send(live, "POST", "/projects/tasks/move", body={
            **body, "include_subtasks": False})
        assert alone.status_code == 200, alone.text
        assert str(_row(live, parent).project_id) == off2

    async def test_mark_done_by_a_person_ends_the_wait(self, live):
        """P2: every status move ends a wait, Mark done too
        (``core.apply_status_transition``)."""
        task = live.task(live.team, live.s.doing, "sw18a mark done")
        await _agent_done(live, task, live.s.done)
        assert _row(live, task).agent_review_requested_at is not None
        done = await _person(live, MEMBER, "POST", f"/projects/tasks/{task}/complete")
        assert done.status_code == 200, done.text
        row = _row(live, task)
        assert str(row.status_id) == live.s.done
        assert row.agent_review_requested_at is None and row.agent_reviewer is None
        refused = await _approve(live, REVIEWER, task)
        assert refused.status_code == 409 and refused.json()["detail"] == "not_waiting"


def _fresh(live, name: str) -> SimpleNamespace:
    """A new project in its own space, with a lane named for review. LEAD leads
    the space, and REVIEWER, LEAD and OTHER may open it. No policy row."""
    seeder = live.seeder
    project = seeder.project(name, in_space=True)
    space = seeder.root(project)
    for who in (REVIEWER, LEAD, OTHER):
        _grant(seeder, space, who)
    seeder.one("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid) RETURNING id",
               l=LEAD, p=space)
    return SimpleNamespace(
        id=project, space=space,
        doing=seeder.status(project, "Doing", "in_progress", 1),
        review=seeder.status(project, "In review", "in_progress", 2),
        done=seeder.status(project, "Done", "done", 3),
    )


@pytest.mark.usefixtures("review_on", "seeded")
class TestTheSettingOnARealDatabase:
    """The setting is the policy store of SW-94 (owner, 2026-11-26). Each row
    here goes through the real ``POST /agent-policies``."""

    pytestmark = _DB_GATE

    async def test_a_project_row_turns_review_on(self, live):
        p = _fresh(live, "sw18a project row")
        before = live.task(p.id, p.doing, "sw18a before the row")
        assert (await _agent_done(live, before, p.done))["status"]["id"] == p.done
        body = _policy("review_required", "project", p.id, True)
        await _save(live, OTHER, body, expect=403)
        signed = await _send(live, "POST", POLICIES, body=body)
        assert signed.status_code in (401, 403), signed.text
        saved = await _save(live, LEAD, body)
        assert saved.json()["value"] is True and saved.json()["written_by"] == LEAD
        after = live.task(p.id, p.doing, "sw18a after the row")
        got = await _agent_done(live, after, p.done)
        assert got["status"]["id"] == p.review
        row = _row(live, after)
        # No reviewer row, so a lead decides.
        assert row.agent_review_requested_at is not None and row.agent_reviewer is None
        approved = await _approve(live, LEAD, after)
        assert approved.status_code == 200, approved.text

    async def test_an_org_row_turns_it_on_for_every_project(self, live):
        p, q = _fresh(live, "sw18a org one"), _fresh(live, "sw18a org two")
        on = _policy("review_required", "organization", None, True)
        await _save(live, LEAD, on, expect=403)
        try:
            await _save(live, ADMIN, on)
            await _save(live, ADMIN, _policy("review_reviewer", "organization", None, REVIEWER))
            for project in (p, q):
                task = live.task(project.id, project.doing, "sw18a org row")
                assert (await _agent_done(live, task, project.done))["status"]["id"] == (
                    project.review)
                assert _row(live, task).agent_reviewer == REVIEWER
            # A nearer row wins: a project row turns it off under the org row.
            await _save(live, LEAD, _policy("review_required", "project", q.id, False))
            task = live.task(q.id, q.doing, "sw18a project off under org on")
            assert (await _agent_done(live, task, q.done))["status"]["id"] == q.done
        finally:
            await _save(live, ADMIN, _policy("review_required", "organization", None, None,
                                             clear=True))
            await _save(live, ADMIN, _policy("review_reviewer", "organization", None, None,
                                             clear=True))
        cleared = live.task(p.id, p.doing, "sw18a org row cleared")
        assert (await _agent_done(live, cleared, p.done))["status"]["id"] == p.done

    async def test_a_parent_row_reaches_a_child_project(self, live):
        """A child of Team has no row. Team's rows reach it through the one
        walk, the reviewer too. A row on the child turns it off there."""
        child = await _send(live, "POST", "/projects/nodes", body={
            "name": "sw18a reached child", "parent_project_id": live.team})
        assert child.status_code in (200, 201), child.text
        child_id = child.json()["id"]

        async def made(title: str) -> str:
            result = await _mcp(live, "write", "create_task",
                                {"project_id": child_id, "title": title})
            assert result["isError"] is False, result
            return result["structuredContent"]["task"]["id"]

        task = await made("sw18a in the child")
        got = await _agent_done(live, task, live.s.done)
        assert got["status"]["id"] == live.s.review
        row = _row(live, task)
        assert str(row.project_id) == child_id and row.agent_reviewer == REVIEWER
        await _save(live, LEAD, _policy("review_required", "project", child_id, False))
        other = await made("sw18a child turned off")
        assert (await _agent_done(live, other, live.s.done))["status"]["id"] == live.s.done

    async def test_a_reviewer_who_cannot_open_the_project_is_dropped(self, live):
        """The store checks the shape of the email only. The redirect records
        a reviewer only when that member can open the project."""
        p = _fresh(live, "sw18a reviewer")
        await _save(live, LEAD, _policy("review_required", "project", p.id, True))
        await _save(live, LEAD, _policy("review_reviewer", "project", p.id, "no-email"),
                    expect=422)
        await _save(live, LEAD, _policy("review_reviewer", "project", p.id, STRANGER))
        task = live.task(p.id, p.doing, "sw18a stranger")
        assert (await _agent_done(live, task, p.done))["status"]["id"] == p.review
        assert _row(live, task).agent_reviewer is None
        named = await _save(live, LEAD, _policy(
            "review_reviewer", "project", p.id, " Reviewer@MCPWrites.TEST "))
        assert named.json()["value"] == REVIEWER
        again = live.task(p.id, p.doing, "sw18a named")
        await _agent_done(live, again, p.done)
        assert _row(live, again).agent_reviewer == REVIEWER
        approved = await _approve(live, REVIEWER, again)
        assert approved.status_code == 200, approved.text

    async def test_a_tier_on_a_review_key_gets_422(self, live):
        """No tier row of a review key: ``pm_tasks`` has no ``risk_tier``, so
        such a row would never be read, and an agent's done would skip the
        review. SW-91 turns the tiers on."""
        p = _fresh(live, "sw18a tier")
        for key, value in (("review_required", True), ("review_reviewer", REVIEWER)):
            for who, scope_kind, scope_id in ((LEAD, "project", p.id),
                                              (ADMIN, "organization", None)):
                body = {**_policy(key, scope_kind, scope_id, value), "tier": "HIGH"}
                refused = await _save(live, who, body, expect=422)
                assert "takes no risk tier" in refused.text
        task = live.task(p.id, p.doing, "sw18a tier refused")
        assert (await _agent_done(live, task, p.done))["status"]["id"] == p.done

    async def test_an_archived_project_refuses_the_approve(self, live):
        """ARC-2b: the approve moves the task to done, so an archived project
        refuses it (409), and the wait stays."""
        from gateway.routes.projects.core import ARCHIVED_PROJECT_REFUSAL

        p = _fresh(live, "sw18a archived")
        await _save(live, LEAD, _policy("review_required", "project", p.id, True))
        task = live.task(p.id, p.doing, "sw18a archived approve")
        await _agent_done(live, task, p.done)
        seen = _row(live, task).agent_review_requested_at
        assert seen is not None
        live.seeder.one("UPDATE pm_projects SET archived_at = now() WHERE id = CAST(:p AS uuid)"
                        " RETURNING id", p=p.id)
        refused = await _approve(live, LEAD, task)
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"] == ARCHIVED_PROJECT_REFUSAL
        row = _row(live, task)
        assert row.agent_review_requested_at == seen and str(row.status_id) == p.review

    async def test_the_old_setting_route_is_gone(self, live):
        sent = await _person(live, LEAD, "PUT", OLD_SETTING.format(project_id=live.team),
                             body={"needs_review": False})
        assert sent.status_code in (404, 405), sent.text


class TestTheSchemaOnARealDatabase:
    pytestmark = _DB_GATE

    def test_pm_projects_has_no_setting_column(self, world):
        """Owner, 2026-11-26: the setting is a policy row, never a column."""
        with world.admin.begin() as c:
            columns = {r[0]: r[1] for r in c.execute(text(
                "SELECT column_name, table_name FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name IN ('pm_projects', 'pm_tasks')"
                " AND column_name IN ('agent_work_needs_review',"
                " 'agent_review_default_reviewer', 'agent_reviewer',"
                " 'agent_review_requested_at')"))}
            checks = {r[0] for r in c.execute(text(
                "SELECT conname FROM pg_constraint WHERE conname IN"
                " ('pm_tasks_agent_review_whole', 'pm_projects_agent_reviewer_not_blank')"))}
        assert columns == {"agent_reviewer": "pm_tasks", "agent_review_requested_at": "pm_tasks"}
        assert checks == {"pm_tasks_agent_review_whole"}

    def test_the_database_refuses_a_reviewer_with_no_wait(self, world):
        task = world.task(world.team, world.s.doing, "sw18a schema")
        app = create_engine(world.app_dsn, future=True)
        try:
            with pytest.raises(IntegrityError), app.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.org})
                c.execute(text("UPDATE pm_tasks SET agent_reviewer = 'x@y.z'"
                               " WHERE id = CAST(:t AS uuid)"), {"t": task})
        finally:
            app.dispose()




# ═══════════════════════════════════════════════════════════════════════════
# SW-18b — a person asks for changes (agent_coordination.md SW-18b)
# ═══════════════════════════════════════════════════════════════════════════

CHANGES = "request_changes"
COMMENT = "Add a test for the empty list."
#: A session key of SW-7: 22 base64url characters.
SESSION_A, SESSION_B = "SW18bSessionA_22chars_", "SW18bSessionB_22chars_"


class TestTheChangesBody:
    """G4: the model holds the rules of the body, so each 422 comes before
    any read."""

    def test_the_comment_rules(self):
        from gateway.routes.projects.agent_review import MAX_CHANGES_COMMENT, AgentReviewIn
        from pydantic import ValidationError

        assert MAX_CHANGES_COMMENT == 4_000
        ok = AgentReviewIn(decision=CHANGES, comment="  \x00Fix it.\x00 \n")
        assert ok.comment == "Fix it."
        edge = AgentReviewIn(decision=CHANGES, comment="x" * 4_000 + "   ")
        assert edge.comment is not None and len(edge.comment) == 4_000
        assert AgentReviewIn(decision="approve").comment is None
        for bad in ({"decision": CHANGES}, {"decision": CHANGES, "comment": None},
                    {"decision": CHANGES, "comment": ""},
                    {"decision": CHANGES, "comment": " \n\x00 "},
                    {"decision": CHANGES, "comment": "x" * 4_001},
                    {"decision": CHANGES, "comment": 7},
                    {"decision": "approve", "comment": "nice"},
                    {"decision": "approve", "comment": ""},
                    {"decision": CHANGES, "comment": COMMENT, "reviewer": REVIEWER},
                    {"decision": "reject", "comment": COMMENT}):
            with pytest.raises(ValidationError):
                AgentReviewIn(**bad)

    def test_the_codes_and_their_next_steps(self):
        """Each 409 of a request for changes names a next step (G2), and no
        code is left without one."""
        from gateway.routes.projects import agent_review, agent_runs

        assert set(agent_review.CHANGES_REFUSALS) == {
            agent_review.TASK_CLOSED, agent_review.NO_WORK_LANE,
            *agent_runs.REVIEW_WAKE_REFUSALS}
        assert set(agent_runs.REVIEW_WAKE_REFUSALS) == {
            "run_queued", "run_stopping", "question_open", "archive_pending"}
        assert (agent_runs.REVIEW_RUN_ENDED, agent_runs.REVIEW_CONNECTION_GONE) == (
            "run_ended", "connection_gone")
        assert (agent_review.WAKE_RUNS_OFF, agent_review.WAKE_NO_RUN) == ("runs_off", "no_run")
        assert agent_review.CHANGES_PROMPT.endswith("The reviewer wrote:")

    def test_the_field_is_recorded_for_the_chat(self):
        """SW-18c built the chat tool, so the chat sends each field now."""
        key = ("POST", APPROVE)
        assert key not in m.FIELD_EXEMPT
        assert m.SENDS[key] == {"decision": "approve_agent_work.decision",
                                "comment": "approve_agent_work.comment",
                                "If-Match": "approve_agent_work"}
        assert "approve_agent_work" not in m.PLANNED

    def test_the_rule_never_reads_started_by(self):
        """G1: a member start writes the member's email into ``started_by``,
        and the agent works on that run. So the rule reads no ``started_by``."""
        from gateway.routes.projects import agent_runs

        sql = agent_runs._REVIEW_RUN_SQL
        assert "started_by" not in sql
        assert "task_id IS NOT NULL" in sql


async def _changes(world, email: str, task: str, comment: Any = COMMENT, *,
                   headers: dict[str, str] | None = None) -> httpx.Response:
    return await _person(world, email, "POST", APPROVE.format(task_id=task),
                         body={"decision": CHANGES, "comment": comment}, headers=headers)


def _plant_wait(live, title: str, *, project: str | None = None,
                status: str | None = None) -> str:
    """A task in a review lane (Team's "In Review" by default) with a wait for
    REVIEWER, planted by the admin."""
    task = live.task(project or live.team, status or live.s.review, title)
    live.seeder.one("UPDATE pm_tasks SET agent_review_requested_at = now(),"
                    " agent_reviewer = :r WHERE id = CAST(:t AS uuid) RETURNING id",
                    r=REVIEWER, t=task)
    return task


_TERMINAL = {"completed", "stopped", "failed", "abandoned", "released"}


def _plant_run(live, task: str, status: str, *, agent: bool = True,
               connection: str | None = None, session: str | None = None) -> str:
    """One run of MEMBER on the write connection, quiet for ten minutes. With
    *agent* false, no agent ever wrote on it."""
    ended = "now() - interval '5 minutes'" if status in _TERMINAL else "NULL"
    wrote = "now() - interval '10 minutes'" if agent else "NULL"
    return str(live.seeder.one(
        "INSERT INTO pm_agent_runs (organization_id, task_id, member_email, connection_id,"
        " client_via, status, started_by, started_at, last_activity_at,"
        " last_agent_activity_at, ended_at, session_key) VALUES (CAST(:o AS uuid),"
        " CAST(:t AS uuid), :m, CAST(:c AS uuid), :via, :s, :via,"
        " now() - interval '10 minutes', now() - interval '10 minutes', "
        + wrote + ", " + ended + ", :sk) RETURNING id",
        o=live.org, t=task, m=MEMBER, c=connection or live.c["write"], via=t.R8_VIA,
        s=status, sk=session))


def _plant_question(live, run: str, task: str, *, archive: str | None = None) -> str:
    """One open elicitation on *run*. *archive* is ``live`` or ``expired`` for
    a typed archive request, else a plain question."""
    options = ([{"id": "approve", "label": "Approve"}, {"id": "decline", "label": "Decline"}]
               if archive else [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}])
    cmeta = None
    if archive is not None:
        when = "now() + interval '1 hour'" if archive == "live" else "now() - interval '1 hour'"
        with live.admin.begin() as c:
            expires = c.execute(text(f"SELECT {when}")).scalar()
        cmeta = json.dumps({"request": {"kind": "archive_task",
                                        "expires_at": expires.isoformat()}})
    return str(live.seeder.one(
        "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
        " content, content_metadata, signal, signal_metadata, actor, actor_via)"
        " VALUES (CAST(:o AS uuid), CAST(:r AS uuid), CAST(:t AS uuid), 'elicitation',"
        " CAST(:c AS jsonb), CAST(:cm AS jsonb), 'select', CAST(:sm AS jsonb), :m, :via)"
        " RETURNING id",
        o=live.org, r=run, t=task, c=json.dumps({"body": "Which way?"}), cm=cmeta,
        sm=json.dumps({"options": options, "allow_multiple": False}), m=MEMBER,
        via=t.R8_VIA))


def _snapshot(live, task: str, run: str | None = None) -> tuple[Any, ...]:
    """The task, its timeline count, and the run with its activity count."""
    with live.admin.begin() as c:
        row = c.execute(text(
            "SELECT status_id, agent_review_requested_at, agent_reviewer, updated_at,"
            " archived_at FROM pm_tasks WHERE id = CAST(:t AS uuid)"), {"t": task}).one()
        lines = c.execute(text("SELECT count(*) FROM pm_activities"
                               " WHERE task_id = CAST(:t AS uuid)"), {"t": task}).scalar()
        if run is None:
            return tuple(row), lines, None, None
        state = c.execute(text(
            "SELECT status, last_activity_at, last_agent_activity_at, session_key, ended_at"
            " FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"), {"r": run}).one()
        acts = c.execute(text("SELECT count(*) FROM pm_agent_run_activities"
                              " WHERE run_id = CAST(:r AS uuid)"), {"r": run}).scalar()
    return tuple(row), lines, tuple(state), acts


def _run_row(live, run: str) -> Any:
    with live.admin.begin() as c:
        return c.execute(text("SELECT * FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"),
                         {"r": run}).one()


def _prompts(live, run: str) -> list[Any]:
    with live.admin.begin() as c:
        return c.execute(text(
            "SELECT content, in_reply_to, pm_activity_id FROM pm_agent_run_activities"
            " WHERE run_id = CAST(:r AS uuid) AND type = 'prompt' ORDER BY seq"),
            {"r": run}).fetchall()


def _timeline(live, task: str, kind: str) -> list[Any]:
    with live.admin.begin() as c:
        return c.execute(text(
            "SELECT body, meta, created_by FROM pm_activities WHERE task_id = CAST(:t AS uuid)"
            " AND type = :k ORDER BY created_at, id"), {"t": task, "k": kind}).fetchall()


def _bells(live, task: str) -> int:
    with live.admin.begin() as c:
        return int(c.execute(text("SELECT count(*) FROM pm_notifications"
                                  " WHERE task_id = CAST(:t AS uuid)"), {"t": task}).scalar())


def _assert_moved_no_wake(live, task: str, got: httpx.Response, code: str,
                          run: str | None) -> None:
    """A 200 that moved the task to Team's work lane, woke nothing, and kept
    the comment on the task."""
    assert got.status_code == 200, got.text
    body = got.json()
    assert (body["changes_requested"], body["woken"], body["wake_skipped"]) == (
        True, False, code)
    assert body["run_id"] == run and body["status_id"] == live.s.doing
    row = _row(live, task)
    assert str(row.status_id) == live.s.doing
    assert row.agent_review_requested_at is None and row.agent_reviewer is None
    assert body["version"] == row.updated_at.isoformat()
    [comment] = _timeline(live, task, "comment")
    assert (comment.body, comment.created_by) == (COMMENT, REVIEWER)
    [line] = _timeline(live, task, "system")[-1:]
    assert line.meta["agent_review"] == "changes_requested"
    assert (line.meta["agent_run_id"], line.meta["woken"], line.meta["wake_skipped"]) == (
        run, False, code)


@pytest.fixture
def runs_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)


@pytest.mark.usefixtures("review_on", "seeded")
class TestTheRequestForChangesOnARealDatabase:
    """The rows of G2 in order of precedence, the checks before them, and the
    writes. Each refusal leaves the wait, the lane and the run as they were."""

    pytestmark = _DB_GATE

    # ── The body, the person and the authority (G4, G5) ──────────────────

    async def test_a_bad_body_gets_422_before_any_read(self, live):
        task = _plant_wait(live, "sw18b body")
        before = _snapshot(live, task)
        nowhere = str(uuid.uuid4())
        for target in (task, nowhere):
            for body in ({"decision": CHANGES}, {"decision": CHANGES, "comment": "  "},
                         {"decision": CHANGES, "comment": "x" * 4_001},
                         {"decision": "approve", "comment": COMMENT}):
                sent = await _person(live, REVIEWER, "POST", APPROVE.format(task_id=target),
                                     body=body)
                assert sent.status_code == 422, (target, body, sent.text)
        assert _snapshot(live, task) == before

    async def test_only_the_reviewer_or_a_lead_asks_for_changes(self, live):
        task = _plant_wait(live, "sw18b who")
        before = _snapshot(live, task)
        for who in (OTHER, MEMBER):
            refused = await _changes(live, who, task)
            assert refused.status_code == 403, refused.text
        signed = await _send(live, "POST", APPROVE.format(task_id=task),
                             body={"decision": CHANGES, "comment": COMMENT})
        assert signed.status_code in (401, 403), signed.text
        assert _snapshot(live, task) == before
        # A lead of an ancestor decides too.
        got = await _changes(live, LEAD, task)
        assert got.status_code == 200, got.text

    async def test_a_run_with_no_person_present_gets_403(self, live):
        from acb_common.no_person import no_person_scope
        from fastapi import HTTPException
        from gateway.routes.projects import agent_review

        payload = agent_review.AgentReviewIn(decision=CHANGES, comment=COMMENT)
        user = SimpleNamespace(email=REVIEWER, agent=None)
        with no_person_scope(), pytest.raises(HTTPException) as refused:
            await agent_review.decide_agent_review(str(uuid.uuid4()), payload, user, None)
        assert refused.value.status_code == 403
        assert refused.value.detail["error"] == "no_person_present"

    # ── The task and its lane ─────────────────────────────────────────────

    async def test_with_the_runs_flag_off_the_task_moves_and_nothing_wakes(
            self, live, monkeypatch):
        """G2 row 1. The run store is dark, so the route reads no run."""
        monkeypatch.setattr(get_settings(), "agent_runs_enabled", False)
        task = _plant_wait(live, "sw18b runs off")
        run = _plant_run(live, task, "in_progress")
        seen = _snapshot(live, task, run)[2]
        got = await _changes(live, REVIEWER, task)
        _assert_moved_no_wake(live, task, got, "runs_off", None)
        assert _snapshot(live, task, run)[2] == seen and _prompts(live, run) == []

    async def test_with_no_work_lane_nothing_changes(self, live):
        """No fall back to a To Do lane (G3)."""
        p = _fresh_board(live, "sw18b no work lane", (
            ("To do", "todo"), ("In review", "in_progress"), ("Done", "done")))
        task = _plant_wait(live, "sw18b no work lane", project=p.id,
                           status=p.lanes["In review"])
        before = _snapshot(live, task)
        refused = await _changes(live, LEAD, task)
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["error"] == "no_work_lane"
        assert "Ask a lead" in refused.json()["detail"]["message"]
        assert _snapshot(live, task) == before

    async def test_the_work_lane_is_never_a_review_lane(self, live):
        """G3. "Code review" and "In review" come first in lane order, so the
        task skips both and goes to "Doing". A "Preview" lane fails the
        review rule of RA-3, so it is a work lane."""
        p = _fresh_board(live, "sw18b review first", (
            ("To do", "todo"), ("Code review", "in_progress"),
            ("In review", "in_progress"), ("Doing", "in_progress"), ("Done", "done")))
        task = _plant_wait(live, "sw18b review first", project=p.id, status=p.lanes["In review"])
        got = await _changes(live, LEAD, task)
        assert got.status_code == 200, got.text
        assert got.json()["status_id"] == p.lanes["Doing"]
        assert str(_row(live, task).status_id) == p.lanes["Doing"]
        q = _fresh_board(live, "sw18b preview first", (
            ("Preview", "in_progress"), ("In review", "in_progress"), ("Done", "done")))
        task = _plant_wait(live, "sw18b preview first", project=q.id, status=q.lanes["In review"])
        got = await _changes(live, LEAD, task)
        assert got.status_code == 200, got.text
        assert got.json()["status_id"] == q.lanes["Preview"]

    async def test_a_closed_task_with_a_wait_gets_409(self, live, runs_on):
        """A task in a done lane after a move across projects, and an
        archived task, can each hold a wait. Neither goes back to work."""
        done = _plant_wait(live, "sw18b done lane", status=live.s.done)
        archived = _plant_wait(live, "sw18b archived")
        live.seeder.one("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", t=archived)
        for task in (done, archived):
            run = _plant_run(live, task, "completed")
            before = _snapshot(live, task, run)
            refused = await _changes(live, REVIEWER, task)
            assert refused.status_code == 409, refused.text
            assert refused.json()["detail"]["error"] == "task_closed"
            assert _snapshot(live, task, run) == before

    # ── G2, in order of precedence ───────────────────────────────────────

    async def test_no_run_moves_the_task_and_wakes_nothing(self, live, runs_on):
        task = _plant_wait(live, "sw18b no run")
        got = await _changes(live, REVIEWER, task)
        _assert_moved_no_wake(live, task, got, "no_run", None)
        # A run that no agent wrote on, and that is not open, is no run either.
        quiet = _plant_wait(live, "sw18b no agent run")
        _plant_run(live, quiet, "completed", agent=False)
        got = await _changes(live, REVIEWER, quiet)
        _assert_moved_no_wake(live, quiet, got, "no_run", None)
        assert _bells(live, quiet) == 0

    async def test_a_gone_connection_moves_the_task_and_keeps_the_run(self, live, runs_on):
        gone, _ = live.seeder.connection(scopes=w.WRITE_SCOPES)
        live.seeder.one("UPDATE agent_connection SET revoked_at = now()"
                        " WHERE id = CAST(:c AS uuid) RETURNING id", c=gone)
        for status in ("in_progress", "created", "completed"):
            task = _plant_wait(live, f"sw18b gone {status}")
            run = _plant_run(live, task, status, connection=gone)
            seen = _snapshot(live, task, run)[2:]
            got = await _changes(live, REVIEWER, task)
            _assert_moved_no_wake(live, task, got, "connection_gone", run)
            assert _snapshot(live, task, run)[2:] == seen

    async def test_a_queued_or_stopping_run_refuses(self, live, runs_on):
        for status, code in (("created", "run_queued"), ("stopping", "run_stopping")):
            task = _plant_wait(live, f"sw18b {status}")
            run = _plant_run(live, task, status, agent=status != "created")
            before = _snapshot(live, task, run)
            refused = await _changes(live, REVIEWER, task)
            assert refused.status_code == 409, refused.text
            detail = refused.json()["detail"]
            assert detail["error"] == code and "then ask again" in detail["message"]
            assert _snapshot(live, task, run) == before

    async def test_an_ended_run_moves_the_task_and_wakes_nothing(self, live, runs_on):
        for status in ("released", "abandoned", "failed", "stopped"):
            task = _plant_wait(live, f"sw18b ended {status}")
            run = _plant_run(live, task, status)
            seen = _snapshot(live, task, run)[2:]
            got = await _changes(live, REVIEWER, task)
            _assert_moved_no_wake(live, task, got, "run_ended", run)
            assert _snapshot(live, task, run)[2:] == seen

    async def test_the_comment_never_answers_an_open_question(self, live, runs_on):
        """A plain open question on a run that takes a prompt: 409, no prompt
        row, and the question stays open."""
        from gateway.routes.projects import agent_runs

        for status in ("completed", "awaiting", "in_progress"):
            task = _plant_wait(live, f"sw18b question {status}")
            run = _plant_run(live, task, status)
            question = _plant_question(live, run, task)
            before = _snapshot(live, task, run)
            refused = await _changes(live, REVIEWER, task)
            assert refused.status_code == 409, refused.text
            assert refused.json()["detail"]["error"] == "question_open"
            assert _snapshot(live, task, run) == before and _prompts(live, run) == []
            with live.admin.begin() as c:
                still = c.execute(text(agent_runs._OPEN_ELICITATIONS_SQL),
                                  {"ids": [run]}).fetchall()
            assert [str(r.id) for r in still] == [question]

    async def test_a_live_archive_request_on_a_waiting_run_refuses(self, live, runs_on):
        task = _plant_wait(live, "sw18b archive pending")
        run = _plant_run(live, task, "awaiting")
        _plant_question(live, run, task, archive="live")
        before = _snapshot(live, task, run)
        refused = await _changes(live, REVIEWER, task)
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["error"] == "archive_pending"
        assert _snapshot(live, task, run) == before and _prompts(live, run) == []

    async def test_a_completed_run_wakes_and_reads_answered(self, live, runs_on):
        """Done-when 2: the prompt opens the run again, so it reads
        ``needs_agent`` ``answered``, with no session key."""
        task = _plant_wait(live, "sw18b wake completed")
        run = _plant_run(live, task, "completed")
        got = await _changes(live, REVIEWER, task)
        assert got.status_code == 200, got.text
        body = got.json()
        assert (body["run_id"], body["woken"], body["wake_skipped"]) == (run, True, None)
        assert body["status_id"] == live.s.doing
        row = _row(live, task)
        assert str(row.status_id) == live.s.doing and row.agent_review_requested_at is None
        state = _run_row(live, run)
        assert state.status == "in_progress" and state.session_key is None
        assert state.ended_at is None
        [prompt] = _prompts(live, run)
        assert prompt.content["body"].startswith(
            "A reviewer asked for changes before this task is done.")
        assert prompt.content["body"].endswith(f"The reviewer wrote:\n\n{COMMENT}")
        assert prompt.content["review_changes"] is True and prompt.in_reply_to is None
        read = await _person(live, MEMBER, "GET", f"/projects/agent-runs/{run}")
        assert read.status_code == 200, read.text
        assert read.json()["run"]["needs_agent"] == "answered"
        # The timeline keeps the prompt as one comment, with no bell and no
        # second task comment.
        comments = _timeline(live, task, "comment")
        assert len(comments) == 1 and comments[0].meta["agent_run_id"] == run
        assert _bells(live, task) == 0
        line = _timeline(live, task, "system")[-1]
        assert (line.meta["agent_run_id"], line.meta["woken"], line.meta["wake_skipped"]) == (
            run, True, None)

    async def test_an_in_progress_run_wakes_and_keeps_its_key(self, live, runs_on):
        task = _plant_wait(live, "sw18b wake in progress")
        run = _plant_run(live, task, "in_progress", session=SESSION_A)
        got = await _changes(live, REVIEWER, task)
        assert got.status_code == 200 and got.json()["woken"] is True, got.text
        state = _run_row(live, run)
        assert (state.status, state.session_key) == ("in_progress", SESSION_A)
        assert state.last_activity_at > state.last_agent_activity_at
        assert len(_prompts(live, run)) == 1

    async def test_an_archive_request_that_holds_no_wait_stays_unanswered(
            self, live, runs_on):
        """An archive request on an ``in_progress`` run, and an expired one on
        an ``awaiting`` run: the prompt answers nothing, and the run wakes."""
        for status, archive in (("in_progress", "live"), ("awaiting", "expired")):
            task = _plant_wait(live, f"sw18b archive {status}")
            run = _plant_run(live, task, status)
            request = _plant_question(live, run, task, archive=archive)
            got = await _changes(live, REVIEWER, task)
            assert got.status_code == 200, got.text
            assert (got.json()["woken"], got.json()["wake_skipped"]) == (True, None)
            assert _run_row(live, run).status == "in_progress"
            [prompt] = _prompts(live, run)
            assert prompt.in_reply_to is None
            from gateway.routes.projects import agent_runs
            with live.admin.begin() as c:
                still = c.execute(text(agent_runs._OPEN_ELICITATIONS_SQL),
                                  {"ids": [run]}).fetchall()
            assert [str(r.id) for r in still] == [request]

    # ── Idempotency, If-Match and the release (G6) ──────────────────────

    async def test_a_second_request_or_an_approve_after_it_gets_409(self, live, runs_on):
        task = _plant_wait(live, "sw18b twice")
        run = _plant_run(live, task, "completed")
        first = await _changes(live, REVIEWER, task)
        assert first.status_code == 200, first.text
        after = _snapshot(live, task, run)
        second = await _changes(live, REVIEWER, task)
        assert second.status_code == 409 and second.json()["detail"] == "not_waiting"
        approve = await _approve(live, REVIEWER, task)
        assert approve.status_code == 409 and approve.json()["detail"] == "not_waiting"
        assert _snapshot(live, task, run) == after

    async def test_a_stale_if_match_gets_412(self, live, runs_on):
        task = _plant_wait(live, "sw18b if match")
        stale = _version(live, task)
        live.seeder.one("UPDATE pm_tasks SET title = 'sw18b if match moved', updated_at ="
                        " updated_at + interval '1 second' WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", t=task)
        before = _snapshot(live, task)
        refused = await _changes(live, REVIEWER, task, headers={"If-Match": stale})
        assert refused.status_code == 412, refused.text
        assert _snapshot(live, task) == before
        fresh = await _changes(live, REVIEWER, task,
                               headers={"If-Match": _version(live, task)})
        assert fresh.status_code == 200, fresh.text

    async def test_a_release_that_moves_the_task_ends_the_wait(self, live, runs_on):
        """The agent claims a To do task, sets done (the review lane), then
        releases with nothing started: the release moves the task back to
        To do, the move ends the wait, and the request finds none."""
        task = live.task(live.team, live.s.todo, "sw18b release")
        claimed = await _mcp(live, "write", "claim_task", {
            "task_id": task, "expected_version": _version(live, task)})
        assert claimed["isError"] is False, claimed
        run = claimed["structuredContent"]["agent_run_id"]
        await _agent_done(live, task, live.s.done)
        assert _row(live, task).agent_review_requested_at is not None
        released = await _send(live, "POST", f"/projects/agent-runs/{run}/release", body={})
        assert released.status_code == 200, released.text
        row = _row(live, task)
        assert str(row.status_id) == live.s.todo and row.agent_review_requested_at is None
        refused = await _changes(live, REVIEWER, task)
        assert refused.status_code == 409 and refused.json()["detail"] == "not_waiting"

    # ── The next session, and the next done (done-whens 3 and 4) ─────────

    async def test_a_new_session_claims_the_woken_run_and_its_done_waits_again(
            self, live, runs_on, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_mcp_sessions_enabled", True)
        task = live.task(live.team, live.s.todo, "sw18b next session")
        claimed = await _mcp_in(live, SESSION_A, "claim_task", {
            "task_id": task, "expected_version": _version(live, task)})
        assert claimed["isError"] is False, claimed
        run = claimed["structuredContent"]["agent_run_id"]
        assert _run_row(live, run).session_key == SESSION_A
        done = await _mcp_in(live, SESSION_A, "set_task_status", {
            "task_id": task, "status_id": live.s.done, "expected_version": _version(live, task)})
        assert done["isError"] is False and done["structuredContent"]["status"]["id"] == (
            live.s.review), done
        finished = await _mcp_in(live, SESSION_A, "finish_agent_run",
                                 {"run_id": run, "summary": "Done, see the PR.",
                                  "idempotency_key": "sw18b-finish-a"})
        assert finished["isError"] is False, finished
        assert (_run_row(live, run).status, _run_row(live, run).session_key) == (
            "completed", None)

        got = await _changes(live, REVIEWER, task)
        assert got.status_code == 200, got.text
        assert (got.json()["run_id"], got.json()["woken"]) == (run, True)
        assert _run_row(live, run).session_key is None

        work = await _mcp_in(live, SESSION_B, "my_work", {})
        assert work["isError"] is False, work
        rows = [r for r in work["structuredContent"]["rows"] if r["task_id"] == task]
        assert [r["reason"] for r in rows] == ["run_answered"], work["structuredContent"]
        again = await _mcp_in(live, SESSION_B, "claim_task", {
            "task_id": task, "expected_version": _version(live, task)})
        assert again["isError"] is False, again
        assert again["structuredContent"]["agent_run_id"] == run
        assert _run_row(live, run).session_key == SESSION_B
        assert str(_row(live, task).status_id) == live.s.doing

        # Done-when 4: the next done of the agent lands in review, with a new wait.
        redone = await _mcp_in(live, SESSION_B, "set_task_status", {
            "task_id": task, "status_id": live.s.done, "expected_version": _version(live, task)})
        assert redone["isError"] is False, redone
        assert redone["structuredContent"]["status"]["id"] == live.s.review
        row = _row(live, task)
        assert row.agent_review_requested_at is not None and row.agent_reviewer == REVIEWER
        approved = await _approve(live, REVIEWER, task)
        assert approved.status_code == 200 and approved.json()["closed_run_id"] == run


def _fresh_board(live, name: str, lanes: tuple[tuple[str, str], ...]) -> SimpleNamespace:
    """A project in its own space with *lanes* (name, category) in this lane
    order. LEAD leads the space, and REVIEWER, LEAD and OTHER may open it."""
    seeder = live.seeder
    project = seeder.project(name, in_space=True)
    space = seeder.root(project)
    for who in (REVIEWER, LEAD, OTHER):
        _grant(seeder, space, who)
    seeder.one("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid) RETURNING id",
               l=LEAD, p=space)
    return SimpleNamespace(id=project, lanes={
        lane: seeder.status(project, lane, category, position)
        for position, (lane, category) in enumerate(lanes)})


async def _mcp_in(world, session: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """One ``tools/call`` in the MCP session *session* of the write connection
    (SW-7): the edge signs its key into each gateway call."""
    from acb_auth import agent_signing
    from agent_edge import app as edge_app_module
    from agent_edge import mcp

    handle = agent_signing.mint_mcp_session_for(t.KEY, world.c["write"], session)

    async def go() -> dict[str, Any]:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url=w.ISSUER) as client:
            r = await client.post("/mcp", content=json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": tool, "arguments": arguments}}),
                headers={"authorization": f"Bearer {world.tok['write']}",
                         "content-type": "application/json",
                         "mcp-protocol-version": "2025-11-25",
                         mcp.SESSION_HEADER: handle})
        assert r.status_code == 200, r.text
        return r.json()["result"]
    return await t._in_scope(world, go)


async def _until_a_backend_waits_on_a_lock(live, request: asyncio.Task,
                                           deadline_s: float = 60.0) -> None:
    """Return once a backend of the test database waits on a lock: the
    request blocks on the row that the test holds. No fixed sleep: it polls
    ``pg_stat_activity`` and fails at the deadline, or when the request
    ends first."""
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        if request.done():
            raise AssertionError(f"the request never waited: {request.result().text}")
        with live.admin.connect() as c:
            waiting = c.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                " AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()")).scalar()
        if waiting:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("no backend waited on a lock before the deadline")


@pytest.mark.usefixtures("review_on", "seeded")
class TestTheRequestForChangesRaces:
    """The lock and the order of the read of G1, against a writer that
    commits while the request waits (verifier P2, 2026-12-01)."""

    pytestmark = _DB_GATE

    async def test_a_question_that_commits_while_the_request_waits_refuses(
            self, live, runs_on):
        """The test holds the run row. The request blocks on the lock of
        ``lock_review_run``. The holder writes a plain question, sets the run
        ``awaiting`` and commits. The request then reads the run after the
        lock, so it answers 409 ``question_open`` and writes no prompt."""
        task = _plant_wait(live, "sw18b race question")
        run = _plant_run(live, task, "in_progress")
        seen = _row(live, task).agent_review_requested_at
        holder = live.admin.connect()
        held = holder.begin()
        try:
            holder.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": live.org})
            holder.execute(text("SELECT id FROM pm_agent_runs WHERE id = CAST(:r AS uuid)"
                                " FOR UPDATE"), {"r": run})
            request = asyncio.create_task(_changes(live, REVIEWER, task))
            await _until_a_backend_waits_on_a_lock(live, request)
            holder.execute(text(
                "INSERT INTO pm_agent_run_activities (organization_id, run_id, task_id, type,"
                " content, signal, signal_metadata, actor, actor_via) VALUES"
                " (CAST(:o AS uuid), CAST(:r AS uuid), CAST(:t AS uuid), 'elicitation',"
                " CAST(:c AS jsonb), 'select', CAST(:sm AS jsonb), :m, :via)"),
                {"o": live.org, "r": run, "t": task, "c": json.dumps({"body": "Which way?"}),
                 "sm": json.dumps({"options": [{"id": "a", "label": "A"}],
                                   "allow_multiple": False}),
                 "m": MEMBER, "via": t.R8_VIA})
            holder.execute(text("UPDATE pm_agent_runs SET status = 'awaiting'"
                                " WHERE id = CAST(:r AS uuid)"), {"r": run})
            held.commit()
            refused = await asyncio.wait_for(request, 60)
        finally:
            if held.is_active:
                held.rollback()
            holder.close()
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["error"] == "question_open"
        assert _prompts(live, run) == []
        assert _run_row(live, run).status == "awaiting"
        row = _row(live, task)
        assert row.agent_review_requested_at == seen and str(row.status_id) == live.s.review

    async def test_an_archive_that_commits_while_the_claim_waits_refuses(
            self, live, runs_on):
        """The test archives the task in an open transaction. The first
        closed check reads the task as open, and the claim of the wait blocks
        on the row. The archive commits, so the check after the claim reads
        it: 409 ``task_closed``, and the wait stays."""
        task = _plant_wait(live, "sw18b race archive")
        seen = _row(live, task).agent_review_requested_at
        holder = live.admin.connect()
        held = holder.begin()
        try:
            holder.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": live.org})
            holder.execute(text("UPDATE pm_tasks SET archived_at = now()"
                                " WHERE id = CAST(:t AS uuid)"), {"t": task})
            request = asyncio.create_task(_changes(live, REVIEWER, task))
            await _until_a_backend_waits_on_a_lock(live, request)
            held.commit()
            refused = await asyncio.wait_for(request, 60)
        finally:
            if held.is_active:
                held.rollback()
            holder.close()
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["error"] == "task_closed"
        row = _row(live, task)
        assert row.archived_at is not None and str(row.status_id) == live.s.review
        assert row.agent_review_requested_at == seen and row.agent_reviewer == REVIEWER
        assert _timeline(live, task, "comment") == []

    async def test_the_open_run_wins_over_a_newer_ended_run(self, live, runs_on):
        """G1 rule 1 before rule 2: an older open run wins over a newer run
        that an agent wrote on and that has ended."""
        task = _plant_wait(live, "sw18b open run first")
        open_run = _plant_run(live, task, "in_progress")
        ended = _plant_run(live, task, "released")
        live.seeder.one("UPDATE pm_agent_runs SET created_at = now() - interval '1 hour'"
                        " WHERE id = CAST(:r AS uuid) RETURNING id", r=open_run)
        got = await _changes(live, REVIEWER, task)
        assert got.status_code == 200, got.text
        body = got.json()
        assert (body["run_id"], body["woken"], body["wake_skipped"]) == (open_run, True, None)
        assert len(_prompts(live, open_run)) == 1 and _prompts(live, ended) == []


# ═══════════════════════════════════════════════════════════════════════════
# SW-18c: the bell of the reviewer, and the wait on the task read
# ═══════════════════════════════════════════════════════════════════════════


def _review_bells(live, task: str) -> list[Any]:
    """The ``agent_review`` bell rows of *task*, read by the admin."""
    with live.admin.begin() as c:
        return c.execute(text(
            "SELECT recipient, actor, activity_id, organization_id FROM pm_notifications"
            " WHERE task_id = CAST(:t AS uuid) AND kind = 'agent_review'"
            " ORDER BY created_at, id"), {"t": task}).fetchall()


def _bells_as_tenant(live, task: str, org: str) -> int:
    """How many bell rows of *task* the app role reads with *org* bound. The
    role is NOBYPASSRLS, so FORCE RLS binds the read (R5)."""
    app = create_engine(live.app_dsn, future=True)
    try:
        with app.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            return int(c.execute(text(
                "SELECT count(*) FROM pm_notifications WHERE task_id = CAST(:t AS uuid)"),
                {"t": task}).scalar() or 0)
    finally:
        app.dispose()


def _other_org(live) -> str:
    with live.admin.begin() as c:
        return str(c.execute(text(
            "SELECT organization_id FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
            {"t": live.b_task}).scalar())


class TestTheBellRecords:
    def test_the_kind_is_in_the_tuple_and_out_of_the_push(self):
        from gateway.routes.projects import agent_review, notifications

        assert agent_review.BELL_KIND == "agent_review"
        assert "agent_review" in notifications.NOTIFICATION_KINDS
        assert "agent_review" not in notifications._PUSHED_KINDS

    def test_the_migration_widens_the_check(self):
        """Found by CONTENT, never by number (R1)."""
        found = [p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
                 if "'agent_review'" in p.read_text(encoding="utf-8")
                 and "pm_notifications_kind_check" in p.read_text(encoding="utf-8")]
        assert len(found) == 1, found
        body = found[0].read_text(encoding="utf-8")
        assert "lock_timeout" in body and "NOT VALID" in body
        assert "VALIDATE CONSTRAINT pm_notifications_kind_check" in body

    def test_the_bell_asks_and_a_later_comment_never_hides_it(self):
        """SW-18d. ``agent_review`` is an asking kind, so the task's one card
        in My Day reads "needs you" with the review as its reason, also when
        a ``comment`` row on the task is newer. Mutation: drop
        ``"agent_review"`` from ``needs.ASKING_NOTIFICATIONS`` -> the comment
        leads and the card is "fyi" -> red."""
        from datetime import UTC, date, datetime

        from gateway.routes.shell import feed_rank, needs

        assert "agent_review" in needs.ASKING_NOTIFICATIONS
        task = str(uuid.uuid4())
        now = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
        [signal] = needs._note_signals([
            {"id": "n-review", "task_id": task, "kind": "agent_review",
             "actor": "mcp:agent", "task_title": "T", "excerpt": "waits",
             "created_at": datetime(2026, 12, 10, 8, 0, tzinfo=UTC)},
            {"id": "n-comment", "task_id": task, "kind": "comment",
             "actor": "sam@x.test", "task_title": "T", "excerpt": "ok",
             "created_at": datetime(2026, 12, 10, 9, 0, tzinfo=UTC)},
        ])
        assert signal.facts["notification"] == "agent_review"
        assert signal.facts["note_ids"] == ["n-comment", "n-review"]
        assert feed_rank.group("notification", signal.facts, now, date(2026, 12, 10)) \
            == "needs_you"


@pytest.mark.usefixtures("review_on", "seeded")
class TestTheBellOnARealDatabase:
    pytestmark = _DB_GATE

    async def test_one_bell_for_each_wait(self, live):
        """Done-when 2: an agent's done that starts a wait writes ONE bell to
        the reviewer. A second done keeps the wait, so it writes none."""
        task = live.task(live.team, live.s.doing, "sw18c one bell")
        await _agent_done(live, task, live.s.done)
        [bell] = _review_bells(live, task)
        assert bell.recipient == REVIEWER
        assert str(bell.actor).startswith("mcp:")
        assert str(bell.organization_id) == live.org
        lines = [r for r in _timeline(live, task, "system")
                 if (r.meta or {}).get("agent_review") == "review_requested"]
        assert len(lines) == 1 and bell.activity_id is not None
        await _agent_done(live, task, live.s.done)
        assert len(_review_bells(live, task)) == 1
        # The reviewer reads it in the bell, under the real route.
        got = await _person(live, REVIEWER, "GET", "/projects/notifications")
        assert got.status_code == 200, got.text
        mine = [r for r in got.json()["rows"] if r["task_id"] == task]
        assert [r["kind"] for r in mine] == ["agent_review"]

    async def test_a_new_wait_after_a_decision_rings_again(self, live):
        task = live.task(live.team, live.s.doing, "sw18c bell again")
        await _agent_done(live, task, live.s.done)
        moved = await _person(live, REVIEWER, "PATCH", f"/projects/tasks/{task}",
                              body={"status_id": live.s.doing},
                              headers={"If-Match": _version(live, task)})
        assert moved.status_code == 200, moved.text
        assert _row(live, task).agent_review_requested_at is None
        await _agent_done(live, task, live.s.done)
        assert [b.recipient for b in _review_bells(live, task)] == [REVIEWER, REVIEWER]

    async def test_with_no_reviewer_the_lead_gets_the_bell(self, live):
        """"Open" has no reviewer, so the nearest lead (of the space) hears it."""
        task = live.task(live.open, live.s.n_doing, "sw18c lead bell")
        await _agent_done(live, task, live.s.n_done)
        assert _row(live, task).agent_reviewer is None
        assert [b.recipient for b in _review_bells(live, task)] == [LEAD]

    async def test_the_member_of_the_agent_gets_the_bell_as_the_reviewer(self, live):
        """G4: the actor is the agent's stamp, not the member's email. So the
        member who reviews the work of the member's own agent gets the bell."""
        board = _fresh(live, "sw18c own agent")
        await _save(live, LEAD, _policy("review_required", "project", board.id, True))
        await _save(live, LEAD, _policy("review_reviewer", "project", board.id, MEMBER))
        task = live.task(board.id, board.doing, "sw18c own agent task")
        await _agent_done(live, task, board.done)
        assert _row(live, task).agent_reviewer == MEMBER
        [bell] = _review_bells(live, task)
        assert bell.recipient == MEMBER and bell.actor != MEMBER

    async def test_a_lead_who_cannot_open_the_task_gets_no_row(self, live):
        """Rule 3 of ``notify``: a recipient who cannot open the task gets no
        row. Here the lead is not a member of the tenant at all."""
        board = _fresh(live, "sw18c hidden lead")
        await _save(live, LEAD, _policy("review_required", "project", board.id, True))
        live.seeder.one("UPDATE pm_projects SET lead = :l WHERE id = CAST(:p AS uuid)"
                        " RETURNING id", l=STRANGER, p=board.space)
        task = live.task(board.id, board.doing, "sw18c hidden lead task")
        await _agent_done(live, task, board.done)
        row = _row(live, task)
        assert row.agent_review_requested_at is not None and row.agent_reviewer is None
        assert _review_bells(live, task) == []

    async def test_another_tenant_reads_no_bell(self, live):
        """R5: the bell row takes the org of the session. The app role reads it
        with org A bound, and reads nothing with org B bound."""
        task = live.task(live.team, live.s.doing, "sw18c tenant bell")
        await _agent_done(live, task, live.s.done)
        assert _bells_as_tenant(live, task, live.org) == 1
        assert _bells_as_tenant(live, task, _other_org(live)) == 0

    async def test_with_the_flag_off_no_bell_goes_out(self, live, monkeypatch):
        """Done-when 3: the flag off, no redirect, so no wait and no bell."""
        monkeypatch.setattr(get_settings(), "agent_review_enabled", False)
        task = live.task(live.team, live.s.doing, "sw18c flag off")
        await _agent_done(live, task, live.s.done)
        assert str(_row(live, task).status_id) == live.s.done
        assert _review_bells(live, task) == []

    async def test_a_person_done_rings_no_bell(self, live):
        task = live.task(live.team, live.s.doing, "sw18c person done")
        got = await _person(live, MEMBER, "PATCH", f"/projects/tasks/{task}",
                            body={"status_id": live.s.done},
                            headers={"If-Match": _version(live, task)})
        assert got.status_code == 200, got.text
        assert _review_bells(live, task) == []

    async def test_the_task_read_shows_the_wait_only_under_the_flag(self, live, monkeypatch):
        """G1: ``agent_review`` on ``GET /projects/tasks/{id}`` while a wait
        holds and the flag is on. ``can_decide`` is the rule of the route."""
        task = live.task(live.team, live.s.doing, "sw18c task read")
        before = await _person(live, REVIEWER, "GET", f"/projects/tasks/{task}")
        assert before.status_code == 200 and "agent_review" not in before.json()
        await _agent_done(live, task, live.s.done)
        seen = {}
        for who in (REVIEWER, LEAD, OTHER):
            got = await _person(live, who, "GET", f"/projects/tasks/{task}")
            assert got.status_code == 200, got.text
            seen[who] = got.json()["agent_review"]
        assert seen[REVIEWER]["reviewer"] == REVIEWER
        assert seen[REVIEWER]["waiting_since"]
        assert {w: v["can_decide"] for w, v in seen.items()} == {
            REVIEWER: True, LEAD: True, OTHER: False}
        monkeypatch.setattr(get_settings(), "agent_review_enabled", False)
        off = await _person(live, REVIEWER, "GET", f"/projects/tasks/{task}")
        assert off.status_code == 200 and "agent_review" not in off.json()


# ═══════════════════════════════════════════════════════════════════════════
# SW-18d (task 5833): a decision closes the bell of the wait
# ═══════════════════════════════════════════════════════════════════════════


def _fresh_title(name: str) -> str:
    """A title with a uuid suffix, so a rerun in one database reads fresh rows."""
    return f"{name} {uuid.uuid4().hex[:8]}"


def _bell_states(live, task: str, kind: str = "agent_review") -> list[tuple[str, bool]]:
    """``(recipient, unread)`` of each bell row of *kind* on *task*, oldest first."""
    with live.admin.begin() as c:
        return [(str(r.recipient), r.read_at is None) for r in c.execute(text(
            "SELECT recipient, read_at FROM pm_notifications"
            " WHERE task_id = CAST(:t AS uuid) AND kind = :k ORDER BY created_at, id"),
            {"t": task, "k": kind}).fetchall()]


def _plant_bell(live, task: str, recipient: str, kind: str = "agent_review") -> None:
    """One unread bell row, written by the admin. The trigger of the table
    takes the org from the task, so a row of tenant B is a row of tenant B."""
    with live.admin.begin() as c:
        c.execute(text(
            "INSERT INTO pm_notifications (recipient, kind, task_id, actor, excerpt)"
            " VALUES (:r, :k, CAST(:t AS uuid), 'agent:planted', 'planted')"),
            {"r": recipient, "k": kind, "t": task})


@pytest.fixture
def bumped(monkeypatch) -> list[str]:
    """Each member whose My Day the route moves after its commit
    (``personal.bump_my_day``, through ``agent_runs.bump_cleared``)."""
    from gateway.routes.projects import personal

    seen: list[str] = []

    async def record(_org: Any, email: str) -> None:
        seen.append(email)

    monkeypatch.setattr(personal, "bump_my_day", record)
    return seen


@pytest.mark.usefixtures("review_on", "seeded")
class TestADecisionClosesTheBell:
    """SW-18d. The mutations:

    * D1. ``G/agent_review.py``: ``_approve_in`` skips ``close_review_bells``.
      ``test_the_approve_closes_the_bell``.
    * D2. ``G/agent_review.py``: ``_request_changes_in`` skips
      ``close_review_bells``. ``test_a_request_for_changes_then_a_new_wait_leaves_one_unread``.
    * D3. ``G/agent_review.py``: ``close_review_bells`` reads only the rows of
      the decider (``n.recipient = :me``).
      ``test_a_lead_decides_and_every_recipient_row_closes``.
    * D4. ``G/agent_review.py``: ``_REVIEW_BELLS_SQL`` drops the task arm or
      the kind arm. ``test_a_row_of_another_task_or_kind_stays_unread``.
    * D5. ``G/agent_review.py``: the approve drops the closed recipients from
      ``cleared``. ``test_the_approve_closes_the_bell`` (the My Day bump).
    """

    pytestmark = _DB_GATE

    async def test_the_approve_closes_the_bell(self, live, bumped):
        """(a) After the approve, the bell row of the wait is read, in the
        same transaction, and the reviewer's My Day moves. Mutation D1 or D5
        -> red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d approve"))
        await _agent_done(live, task, live.s.done)
        assert _bell_states(live, task) == [(REVIEWER, True)]
        bumped.clear()  # the bell itself may move My Day; count the decision only
        approved = await _approve(live, REVIEWER, task)
        assert approved.status_code == 200, approved.text
        assert _bell_states(live, task) == [(REVIEWER, False)]
        assert REVIEWER in bumped

    async def test_a_request_for_changes_then_a_new_wait_leaves_one_unread(self, live):
        """(b) A request for changes closes the bell of the old wait. The next
        done of the agent starts a new wait with a new bell, so exactly the
        new row is unread. Mutation D2 -> two unread rows -> red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d changes"))
        await _agent_done(live, task, live.s.done)
        sent = await _changes(live, REVIEWER, task)
        assert sent.status_code == 200, sent.text
        assert _bell_states(live, task) == [(REVIEWER, False)]
        await _agent_done(live, task, live.s.done)
        assert _row(live, task).agent_review_requested_at is not None
        assert _bell_states(live, task) == [(REVIEWER, False), (REVIEWER, True)]

    async def test_a_lead_decides_and_every_recipient_row_closes(self, live, bumped):
        """(c) The bell went to the reviewer, and a lead decides. The
        reviewer's row closes, and so does a row of a second recipient, and
        the My Day of each moves. Mutation D3 -> the reviewer's row stays
        unread -> red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d lead decides"))
        await _agent_done(live, task, live.s.done)
        _plant_bell(live, task, OTHER)
        bumped.clear()  # count the decision only
        approved = await _approve(live, LEAD, task)
        assert approved.status_code == 200, approved.text
        assert sorted(_bell_states(live, task)) == [(OTHER, False), (REVIEWER, False)]
        assert {REVIEWER, OTHER} <= set(bumped)
        assert LEAD not in bumped

    async def test_a_row_of_another_task_or_kind_stays_unread(self, live):
        """(d) A decision closes only the ``agent_review`` rows of its task. A
        ``comment`` row on the same task and an ``agent_review`` row of
        another task stay unread. Mutation D4 -> red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d this task"))
        other = live.task(live.team, live.s.doing, _fresh_title("sw18d other task"))
        await _agent_done(live, task, live.s.done)
        await _agent_done(live, other, live.s.done)
        _plant_bell(live, task, REVIEWER, kind="comment")
        approved = await _approve(live, REVIEWER, task)
        assert approved.status_code == 200, approved.text
        assert _bell_states(live, task) == [(REVIEWER, False)]
        assert _bell_states(live, task, "comment") == [(REVIEWER, True)]
        assert _bell_states(live, other) == [(REVIEWER, True)]

    async def test_a_row_of_another_tenant_stays_unread(self, live):
        """(e) R5: a decision in tenant A never marks a row of tenant B. The
        app role is NOBYPASSRLS, so FORCE RLS binds the read and the write.
        The org arm of ``_REVIEW_BELLS_SQL`` is defence in depth beside it.
        Mutation: drop both the task arm and the org arm of the read -> the
        row of B still stays unread, because RLS hides it (this case proves
        the RLS half)."""
        _plant_bell(live, live.b_task, REVIEWER)
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d tenant"))
        await _agent_done(live, task, live.s.done)
        approved = await _approve(live, REVIEWER, task)
        assert approved.status_code == 200, approved.text
        assert (REVIEWER, True) in _bell_states(live, live.b_task)
        assert _bells_as_tenant(live, live.b_task, live.org) == 0

    async def test_a_lead_asks_for_changes_and_the_reviewers_row_closes(self, live, bumped):
        """The bell went to the reviewer, and a lead asks for changes. The
        reviewer's row closes, and the reviewer's My Day moves. Mutation D2
        -> red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d lead changes"))
        await _agent_done(live, task, live.s.done)
        bumped.clear()  # count the decision only
        sent = await _changes(live, LEAD, task)
        assert sent.status_code == 200, sent.text
        assert _bell_states(live, task) == [(REVIEWER, False)]
        assert REVIEWER in bumped


async def _hand_move(live, email: str, task: str, status: str) -> None:
    """A person's PATCH of the status, through the real route."""
    moved = await _person(live, email, "PATCH", f"/projects/tasks/{task}",
                          body={"status_id": status},
                          headers={"If-Match": _version(live, task)})
    assert moved.status_code == 200, moved.text


@pytest.mark.usefixtures("review_on", "seeded")
class TestAHandMoveClosesTheBell:
    """SW-18d. A move by hand ends a wait in ``core.apply_status_transition``,
    the one seam of every move, and the bell of the wait closes there. The
    mutations:

    * H1. ``G/core.py``: ``apply_status_transition`` drops the call of
      ``close_review_bells``. ``test_a_lead_moves_the_task_to_done_and_the_bell_closes``
      and ``test_a_move_back_then_a_new_done_leaves_one_unread``.
    * H2. ``G/core.py``: the call moves out of the ``if`` of the wait, so each
      move closes the review rows of the task.
      ``test_a_move_with_no_wait_touches_no_bell``.
    """

    pytestmark = _DB_GATE

    async def test_a_lead_moves_the_task_to_done_and_the_bell_closes(self, live):
        """(1) An agent's done starts a wait and a bell. A lead moves the
        task to done by hand, so the wait ends and the bell row is read.
        Mutation H1 -> the row stays unread -> red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d hand done"))
        await _agent_done(live, task, live.s.done)
        assert _bell_states(live, task) == [(REVIEWER, True)]
        await _hand_move(live, LEAD, task, live.s.done)
        row = _row(live, task)
        assert str(row.status_id) == live.s.done and row.agent_review_requested_at is None
        assert _bell_states(live, task) == [(REVIEWER, False)]

    async def test_a_move_back_then_a_new_done_leaves_one_unread(self, live):
        """(2) A move by hand back to the work lane ends the wait. The next
        done of the agent starts a new wait, so exactly the new row is
        unread. Mutation H1 -> two unread rows -> red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d hand back"))
        await _agent_done(live, task, live.s.done)
        await _hand_move(live, REVIEWER, task, live.s.doing)
        assert _bell_states(live, task) == [(REVIEWER, False)]
        await _agent_done(live, task, live.s.done)
        assert _bell_states(live, task) == [(REVIEWER, False), (REVIEWER, True)]

    async def test_a_move_with_no_wait_touches_no_bell(self, live):
        """(3) A move of a task with no wait closes no bell: not a review row
        of the task itself, not a ``comment`` row of it, and not a review row
        of another task. Mutation H2 -> the review row of the task closes ->
        red."""
        task = live.task(live.team, live.s.doing, _fresh_title("sw18d no wait"))
        other = live.task(live.team, live.s.doing, _fresh_title("sw18d no wait other"))
        _plant_bell(live, task, REVIEWER)
        _plant_bell(live, task, REVIEWER, kind="comment")
        _plant_bell(live, other, REVIEWER)
        assert _row(live, task).agent_review_requested_at is None
        await _hand_move(live, LEAD, task, live.s.done)
        assert _bell_states(live, task) == [(REVIEWER, True)]
        assert _bell_states(live, task, "comment") == [(REVIEWER, True)]
        assert _bell_states(live, other) == [(REVIEWER, True)]


# ═══════════════════════════════════════════════════════════════════════════
# SW-18e: the index of the bell read, the move and the remap, the archive
# ═══════════════════════════════════════════════════════════════════════════

#: The index of SW-18e item 1. The tests find its file by this name, never by
#: number (R1).
BELL_INDEX = "idx_pm_notifications_unread_task"


def _bell_index_file() -> str:
    found = [p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
             if f"CONCURRENTLY IF NOT EXISTS {BELL_INDEX}" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def _sql_only(body: str) -> str:
    """The SQL of a migration with each ``--`` comment line dropped."""
    return "\n".join(line for line in body.splitlines()
                     if not line.lstrip().startswith("--"))


class TestTheBellIndexFile:
    """SW-18e item 1, the file (R6, R7). Expand only, and lock safe."""

    def test_the_file_is_expand_only(self):
        """Mutation: add a ``DROP TABLE``, an ``ALTER TYPE`` or a ``SET NOT
        NULL`` to the file -> red. The one ``DROP INDEX`` is the leftover of a
        failed CONCURRENTLY build, inside the DO block, as 674 does."""
        import re

        sql = _sql_only(_bell_index_file())
        for banned in (r"\bDROP\s+(TABLE|COLUMN|CONSTRAINT)\b", r"\bALTER\s+TYPE\b",
                       r"\bSET\s+NOT\s+NULL\b", r"\bALTER\s+COLUMN\b", r"\bRENAME\b"):
            assert not re.search(banned, sql, re.I), banned
        assert sql.count("DROP INDEX") == 1 and "NOT i.indisvalid" in sql
        assert not re.search(r"^\s*BEGIN\s*;", sql, re.M | re.I)
        assert "SET lock_timeout = '10min'" in sql and "RESET lock_timeout" in sql

    def test_the_index_keys_on_the_task_of_an_unread_row(self):
        """Mutation: key the index on ``recipient`` or drop its ``WHERE`` -> red."""
        import re

        sql = " ".join(_sql_only(_bell_index_file()).split())
        assert re.search(
            rf"CREATE INDEX CONCURRENTLY IF NOT EXISTS {BELL_INDEX}"
            r" ON pm_notifications \(task_id\) WHERE read_at IS NULL;", sql), sql


@pytest.mark.usefixtures("review_on", "seeded")
class TestTheBellIndexOnARealDatabase:
    """SW-18e item 1 (R8). The plan of the real bell read, as the app role.

    The role is NOBYPASSRLS, so FORCE RLS binds the read, and the tenant is
    bound with ``set_config``. The seed is 10 000 rows over 2 000 tasks, and
    nine rows in ten are read. Mutation: ``_REVIEW_BELLS_SQL`` drops its task
    arm -> the plan scans ``idx_pm_notifications_unread`` -> red (run
    2026-12-10). The measured numbers on 50 000 rows, with the index and
    without it, are in the spec row of SW-18e.
    """

    pytestmark = _DB_GATE

    def _seed(self, live) -> str:
        """A fresh project with 2 000 tasks and 10 000 bell rows. Returns a task."""
        project = live.seeder.project(_fresh_title("sw18e index"), in_space=True)
        status = live.seeder.status(project, "Doing", "in_progress", 1)
        root = live.seeder.root(project)
        with live.admin.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": live.org})
            c.execute(text(
                "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id,"
                " created_by, organization_id, task_number)"
                " SELECT 'sw18e index ' || g, CAST(:p AS uuid), CAST(:r AS uuid),"
                " CAST(:s AS uuid), 'owner@mcpwrites.test', CAST(:o AS uuid), 500000 + g"
                " FROM generate_series(1, 2000) g"),
                {"p": project, "r": root, "s": status, "o": live.org})
            c.execute(text(
                "INSERT INTO pm_notifications (recipient, kind, task_id, actor, excerpt,"
                " read_at)"
                " SELECT 'r' || (g % 7) || '@mcpwrites.test',"
                "  (ARRAY['comment','mention','assigned','agent_review'])[1 + g % 4],"
                "  t.id, 'agent:seed', 'seed',"
                "  CASE WHEN (g * 7 + t.task_number) % 10 = 0 THEN NULL ELSE now() END"
                " FROM pm_tasks t CROSS JOIN generate_series(1, 5) g"
                " WHERE t.project_id = CAST(:p AS uuid)"), {"p": project})
            c.execute(text("ANALYZE pm_notifications"))
            return str(c.execute(text(
                "SELECT id FROM pm_tasks WHERE project_id = CAST(:p AS uuid)"
                " ORDER BY task_number LIMIT 1 OFFSET 7"), {"p": project}).scalar())

    def test_the_review_bell_read_uses_the_index(self, live):
        from gateway.routes.projects.agent_review import _REVIEW_BELLS_SQL

        task = self._seed(live)
        app = create_engine(live.app_dsn, future=True)
        try:
            with app.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": live.org})
                plan = "\n".join(r[0] for r in c.execute(
                    text("EXPLAIN " + _REVIEW_BELLS_SQL), {"tid": task}).fetchall())
        finally:
            app.dispose()
        # An Index Scan or a Bitmap Index Scan, each on the task arm.
        assert BELL_INDEX in plan, plan
        assert "Cond: (task_id = " in plan, plan


def _waiting_with_bell(live, project: str, status: str, name: str) -> str:
    """A task in *status* with a wait for REVIEWER and one unread bell row."""
    task = _plant_wait(live, _fresh_title(name), project=project, status=status)
    # MEMBER made it, so MEMBER may move it to another project.
    live.seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                    " RETURNING id", m=MEMBER, t=task)
    _plant_bell(live, task, REVIEWER)
    return task


#: SW-18e. A member who may change the settings of a project.
SETTINGS = "settings@mcpwrites.test"


def _settings_member(live, project: str) -> str:
    """:data:`SETTINGS`, made once, with a grant on the space of *project*."""
    if not getattr(live, "settings_member", False):
        live.seeder.member(SETTINGS, ["feature:projects", "projects:settings:write"])
        live.settings_member = True
    _grant(live.seeder, live.seeder.root(project), SETTINGS)
    return SETTINGS


def _assert_wait(live, task: str, *, held: bool) -> None:
    """The wait and its bell agree: both held, or both ended."""
    row = _row(live, task)
    assert (row.agent_review_requested_at is not None) is held, row
    assert (row.agent_reviewer is not None) is held, row
    assert _bell_states(live, task) == [(REVIEWER, held)]


async def _bulk_move(live, task: str, dest: str, status_map: dict[str, str] | None = None
                     ) -> None:
    """The person's bulk move (``move.move_tasks``), as MEMBER."""
    body: dict[str, Any] = {"task_ids": [task], "destination_project_id": dest,
                            "accepted_drops": []}
    if status_map is not None:
        body["status_map"] = status_map
    moved = await _send(live, "POST", "/projects/tasks/move", body=body, signed=None)
    assert moved.status_code == 200, moved.text


_NO_REVIEW = (("Doing", "in_progress"), ("Done", "done"))
_WITH_REVIEW = (("Doing", "in_progress"), ("Needs review", "in_progress"), ("Done", "done"))


@pytest.mark.usefixtures("review_on", "seeded")
class TestADirectStatusWriteEndsAWait:
    """SW-18e item 2. A write of ``status_id`` that skips
    ``core.apply_status_transition`` ends a wait that it leaves out of the
    review lane of the task's own set, and closes its bells. A wait that stays
    in the review lane holds. ``agent_review.end_waits_out_of_lane`` is the
    one helper. The mutations:

    * M1. ``G/move.py``: ``move_tasks`` drops its call of
      ``end_waits_out_of_lane``. ``test_a_bulk_move_out_of_the_lane_ends_the_wait``.
    * M2. ``G/agent_review.py``: ``end_waits_out_of_lane`` skips the lane test
      (it ends every wait). ``test_a_bulk_move_into_a_review_lane_keeps_the_wait``
      and ``test_a_deleted_review_lane_hands_its_wait_to_the_next_review_lane``.
    * M3. ``G/tasks.py``: ``move_task_in`` drops its call.
      ``test_a_single_move_across_sets_ends_the_wait``.
    * M4. ``G/admin.py``: ``delete_status`` calls the helper BEFORE the
      DELETE. ``test_a_deleted_review_lane_hands_its_wait_to_the_next_review_lane``.
    * M5. ``G/admin.py``: ``delete_status`` drops its call.
      ``test_a_deleted_review_lane_hands_its_work_to_doing_ends_the_wait``.
    * M6. ``G/core.py``: ``remap_task_statuses`` drops its call.
      ``test_a_switch_of_the_status_set_ends_a_wait_out_of_the_lane``.
    """

    pytestmark = _DB_GATE

    async def test_a_bulk_move_out_of_the_lane_ends_the_wait(self, live):
        """A person moves a waiting task to a project whose set has no review
        lane. The wait ends and the bell is read. A waiting task of the same
        project that does NOT move keeps both. Mutation M1 -> red."""
        src = _fresh(live, _fresh_title("sw18e move src"))
        dest = _fresh_board(live, _fresh_title("sw18e move plain"), _NO_REVIEW)
        task = _waiting_with_bell(live, src.id, src.review, "sw18e moved")
        stays = _waiting_with_bell(live, src.id, src.review, "sw18e stays")
        await _bulk_move(live, task, dest.id)
        assert str(_row(live, task).status_id) == dest.lanes["Doing"]
        _assert_wait(live, task, held=False)
        _assert_wait(live, stays, held=True)

    async def test_a_bulk_move_into_a_review_lane_keeps_the_wait(self, live):
        """The person maps the review lane to the review lane of the new set.
        The task still waits, so the wait and the bell hold. Mutation M2 ->
        red."""
        src = _fresh(live, _fresh_title("sw18e keep src"))
        dest = _fresh_board(live, _fresh_title("sw18e keep dest"), _WITH_REVIEW)
        task = _waiting_with_bell(live, src.id, src.review, "sw18e kept")
        await _bulk_move(live, task, dest.id, {src.review: dest.lanes["Needs review"]})
        assert str(_row(live, task).status_id) == dest.lanes["Needs review"]
        _assert_wait(live, task, held=True)

    async def test_a_single_move_across_sets_ends_the_wait(self, live):
        """The narrow move (``POST /tasks/{id}/move``) to a set with no review
        lane ends the wait, and the answer shows no wait. Mutation M3 -> red."""
        src = _fresh(live, _fresh_title("sw18e one src"))
        dest = _fresh_board(live, _fresh_title("sw18e one dest"), _NO_REVIEW)
        task = _waiting_with_bell(live, src.id, src.review, "sw18e one")
        moved = await _send(live, "POST", f"/projects/tasks/{task}/move",
                            body={"project_id": dest.id}, signed=None)
        assert moved.status_code == 200, moved.text
        _assert_wait(live, task, held=False)

    async def test_a_deleted_review_lane_hands_its_wait_to_the_next_review_lane(self, live):
        """An admin deletes "In review" and hands its tasks to "Code review".
        After the DELETE, "Code review" is the review lane, so the wait and
        the bell hold. Mutation M2 or M4 -> red."""
        board = _fresh_board(live, _fresh_title("sw18e delete keep"), (
            ("Doing", "in_progress"), ("In review", "in_progress"),
            ("Code review", "in_progress"), ("Done", "done")))
        task = _waiting_with_bell(live, board.id, board.lanes["In review"], "sw18e del keep")
        gone = await _person(live, _settings_member(live, board.id), "DELETE",
                             f"/projects/statuses/{board.lanes['In review']}"
                             f"?move_to={board.lanes['Code review']}")
        assert gone.status_code == 200, gone.text
        assert str(_row(live, task).status_id) == board.lanes["Code review"]
        _assert_wait(live, task, held=True)

    async def test_a_deleted_review_lane_hands_its_work_to_doing_ends_the_wait(self, live):
        """An admin deletes "In review" and hands its tasks to "Doing". The
        task leaves the review lane, so the wait ends and the bell is read.
        Mutation M5 -> red."""
        board = _fresh_board(live, _fresh_title("sw18e delete end"), (
            ("Doing", "in_progress"), ("In review", "in_progress"),
            ("Code review", "in_progress"), ("Done", "done")))
        task = _waiting_with_bell(live, board.id, board.lanes["In review"], "sw18e del end")
        gone = await _person(live, _settings_member(live, board.id), "DELETE",
                             f"/projects/statuses/{board.lanes['In review']}"
                             f"?move_to={board.lanes['Doing']}")
        assert gone.status_code == 200, gone.text
        _assert_wait(live, task, held=False)

    async def test_a_switch_of_the_status_set_ends_a_wait_out_of_the_lane(self, live):
        """A child project with its own lanes switches to the set of its
        parent (``core.remap_task_statuses``). The task in "In review" lands
        in the parent's "In review" by name, so it keeps its wait. The task
        mapped to "Doing" loses its wait. Mutation M6 -> red, and M2 -> red."""
        parent = _fresh(live, _fresh_title("sw18e switch parent"))
        child = str(live.seeder.one(
            "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
            " timezone, owns_statuses, parent_project_id) VALUES (:n, 'active', 'manual',"
            " :a, CAST(:o AS uuid), 'Asia/Kolkata', true, CAST(:p AS uuid)) RETURNING id",
            n=_fresh_title("sw18e switch child"), a=w.OWNER, o=live.org, p=parent.id))
        live.seeder.root_of[child] = parent.space
        c_doing = live.seeder.status(child, "Doing", "in_progress", 1)
        c_review = live.seeder.status(child, "In review", "in_progress", 2)
        c_qa = live.seeder.status(child, "QA", "in_progress", 3)
        live.seeder.status(child, "Done", "done", 4)
        keeps = _waiting_with_bell(live, child, c_review, "sw18e switch keeps")
        ends = _waiting_with_bell(live, child, c_qa, "sw18e switch ends")
        switched = await _person(live, _settings_member(live, child), "POST",
                                 f"/projects/nodes/{child}/status-set",
                                 body={"mode": "inherit", "mapping": {c_qa: "Doing"}})
        assert switched.status_code == 200, switched.text
        assert str(_row(live, keeps).status_id) == parent.review
        assert str(_row(live, ends).status_id) == parent.doing
        _assert_wait(live, keeps, held=True)
        _assert_wait(live, ends, held=False)
        del c_doing

    async def test_a_task_of_another_tenant_stays_untouched(self, live):
        """R5. The helper, called in tenant A with the id of a waiting task of
        tenant B, ends nothing: FORCE RLS and the org arm hide the row.
        Mutation: drop the org arm of ``_WAITING_SQL`` and of
        ``_END_WAIT_SQL`` -> still green, because RLS binds the app role (this
        case proves the RLS half)."""
        from acb_common.db import bind_tenant, release_tenant
        from gateway.db import tenant_session
        from gateway.routes.projects import agent_review

        _plant_bell(live, live.b_task, REVIEWER)

        async def go() -> list[str]:
            token = bind_tenant(live.org)
            try:
                async with tenant_session() as db:
                    return await agent_review.end_waits_out_of_lane(db, [live.b_task])
            finally:
                release_tenant(token)
        assert await t._in_scope(live, go) == []
        row = _row(live, live.b_task)
        assert row.agent_review_requested_at is not None
        assert (REVIEWER, True) in _bell_states(live, live.b_task)


@pytest.mark.usefixtures("review_on", "seeded")
class TestAnArchivedTaskAsksNoReview:
    """SW-18e item 3. Nobody decides the review of an archived task: the
    approve and the request for changes both refuse it. So each task archive
    closes the review bells of the task, and keeps the wait. A restore puts
    the task back, and a decision works again. The mutations:

    * A1. ``G/tasks.py``: ``archive_task_in`` drops its call of
      ``close_review_bells``. ``test_an_archive_closes_the_bell_and_keeps_the_wait``.
    * A2. ``G/cascade.py``: ``archive_subtree`` drops its call.
      ``test_an_archive_with_its_subtasks_closes_the_bell_of_a_subtask``.
    * A3. ``G/bulk.py``: the bulk ``archive`` drops its call.
      ``test_a_bulk_archive_closes_the_bell``.
    * A4. ``G/agent_review.py``: ``_approve_in`` drops the archive refusal.
      ``test_the_approve_refuses_an_archived_task_as_the_request_does``.
    """

    pytestmark = _DB_GATE

    async def test_an_archive_closes_the_bell_and_keeps_the_wait(self, live):
        """The archive route closes the bell. The wait stays, so a restore
        brings the question back to the task. Mutation A1 -> red."""
        src = _fresh(live, _fresh_title("sw18e archive"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18e archived")
        stays = _waiting_with_bell(live, src.id, src.review, "sw18e not archived")
        done = await _send(live, "POST", f"/projects/tasks/{task}/archive", signed=None)
        assert done.status_code == 200, done.text
        row = _row(live, task)
        assert row.archived_at is not None and row.agent_review_requested_at is not None
        assert _bell_states(live, task) == [(REVIEWER, False)]
        _assert_wait(live, stays, held=True)

    async def test_an_archive_with_its_subtasks_closes_the_bell_of_a_subtask(self, live):
        """``include_subtasks`` archives a waiting subtask through
        ``cascade.archive_subtree``, and its bell closes. Mutation A2 -> red."""
        src = _fresh(live, _fresh_title("sw18e cascade"))
        parent = live.task(src.id, src.doing, _fresh_title("sw18e cascade parent"))
        live.seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", m=MEMBER, t=parent)
        child = _waiting_with_bell(live, src.id, src.review, "sw18e cascade child")
        live.seeder.one("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid)"
                        " WHERE id = CAST(:t AS uuid) RETURNING id", p=parent, t=child)
        done = await _send(live, "POST", f"/projects/tasks/{parent}/archive",
                           query="include_subtasks=true", signed=None)
        assert done.status_code == 200, done.text
        assert _row(live, child).archived_at is not None
        assert _bell_states(live, child) == [(REVIEWER, False)]

    async def test_a_bulk_archive_closes_the_bell(self, live):
        """The bulk ``archive`` action closes the bell. Mutation A3 -> red."""
        src = _fresh(live, _fresh_title("sw18e bulk archive"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18e bulk archived")
        done = await _send(live, "POST", "/projects/tasks/bulk",
                           body={"task_ids": [task], "action": "archive"}, signed=None)
        assert done.status_code == 200, done.text
        assert _row(live, task).archived_at is not None
        assert _bell_states(live, task) == [(REVIEWER, False)]

    async def test_the_approve_refuses_an_archived_task_as_the_request_does(self, live):
        """Both decisions refuse an archived task with 409, and nothing
        changes. After a restore, the approve works. Mutation A4 -> the
        approve moves the archived task to done -> red."""
        src = _fresh(live, _fresh_title("sw18e archived decide"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18e archived decide")
        live.seeder.one("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", t=task)
        refused = await _approve(live, LEAD, task)
        assert refused.status_code == 409, refused.text
        assert refused.json()["detail"]["error"] == "task_archived"
        changes = await _changes(live, LEAD, task)
        assert changes.status_code == 409, changes.text
        assert changes.json()["detail"]["error"] == "task_closed"
        row = _row(live, task)
        assert str(row.status_id) == src.review and row.agent_review_requested_at is not None
        live.seeder.one("UPDATE pm_tasks SET archived_at = NULL WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", t=task)
        approved = await _approve(live, LEAD, task)
        assert approved.status_code == 200, approved.text
        assert str(_row(live, task).status_id) == src.done


@pytest.mark.usefixtures("review_on", "seeded")
class TestOneRequestEndsAWaitAndStartsOne:
    """SW-18e item 4. One PATCH of an agent's done both ends an old wait
    (``core.apply_status_transition``) and starts a new one
    (``agent_review.record_request``), in one transaction. The old bell is
    read, and the new bell stays unread.

    The state is a task that holds a wait but sits OUTSIDE the review lane.
    After item 2 no route makes it (a move or a remap out of the lane ends the
    wait), so the admin plants it with direct SQL. The mutations:

    * I1. ``G/core.py``: ``apply_status_transition`` drops its call of
      ``close_review_bells`` -> two unread rows -> red.
    * I2. ``G/agent_review.py``: ``record_request`` calls
      ``close_review_bells`` after ``_bell_reviewer`` (a close that runs after
      the new bell) -> no unread row -> red.
    """

    pytestmark = _DB_GATE

    async def test_the_new_bell_stays_unread_and_the_old_one_is_read(self, live):
        task = _waiting_with_bell(live, live.team, live.s.doing, "sw18e one request")
        old = _row(live, task).agent_review_requested_at
        await _agent_done(live, task, live.s.done)
        row = _row(live, task)
        assert str(row.status_id) == live.s.review
        assert row.agent_review_requested_at is not None
        assert row.agent_review_requested_at != old
        assert _bell_states(live, task) == [(REVIEWER, False), (REVIEWER, True)]


# ═══════════════════════════════════════════════════════════════════════════
# SW-18f (task 5946): the bell after an Undo, a project archive, an intake
# ruling, and the order of the lock of a close of many tasks
# ═══════════════════════════════════════════════════════════════════════════


def _unread(live, task: str) -> int:
    return sum(1 for _who, unread in _bell_states(live, task) if unread)


async def _archive(live, task: str) -> None:
    done = await _send(live, "POST", f"/projects/tasks/{task}/archive", signed=None)
    assert done.status_code == 200, done.text


async def _unarchive(live, task: str) -> httpx.Response:
    undone = await _send(live, "POST", f"/projects/tasks/{task}/unarchive", signed=None)
    assert undone.status_code == 200, undone.text
    return undone


@pytest.mark.usefixtures("review_on", "seeded")
class TestAnUndoSendsTheBellAgain:
    """SW-18f item 1. An archive closes the bell and keeps the wait. The Undo
    brings the wait back, so it sends ONE new bell, in the same transaction.
    The mutations:

    * U1. ``G/tasks.py``: ``unarchive_task`` drops its call of
      ``restore_review_bell``. ``test_an_archive_then_an_undo_gives_one_unread_bell``
      and ``test_a_bulk_undo_gives_one_unread_bell``.
    * U2. ``G/agent_review.py``: ``restore_review_bell`` skips the test of an
      unread bell. ``test_an_undo_with_an_unread_bell_gives_no_second_bell``.
    * U3. ``G/agent_review.py``: ``restore_review_bell`` skips the test of the
      wait. ``test_a_task_with_no_wait_gets_no_bell_on_undo``.
    * U4. ``G/agent_review.py``: ``restore_review_bell`` skips ``review_on()``.
      ``test_the_flag_off_sends_no_bell_on_undo``.
    * U5. ``G/agent_review.py``: ``_send_bell`` drops the fallback to the lead.
      ``test_a_reviewer_who_cannot_open_the_task_falls_back_to_the_lead``.
    """

    pytestmark = _DB_GATE

    async def test_an_archive_then_an_undo_gives_one_unread_bell(self, live, bumped):
        """(a) Archive, then Undo: the first row is read, one new row is
        unread, and the reviewer's My Day moves. Mutation U1 -> red."""
        src = _fresh(live, _fresh_title("sw18f undo"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f undo")
        await _archive(live, task)
        assert _bell_states(live, task) == [(REVIEWER, False)]
        bumped.clear()
        await _unarchive(live, task)
        assert _bell_states(live, task) == [(REVIEWER, False), (REVIEWER, True)]
        assert REVIEWER in bumped
        row = _row(live, task)
        assert row.archived_at is None and row.agent_review_requested_at is not None
        # A second Undo restores nothing and sends nothing.
        await _unarchive(live, task)
        assert _unread(live, task) == 1

    async def test_an_undo_with_an_unread_bell_gives_no_second_bell(self, live):
        """(b) A task that no archive closed still holds its unread bell. The
        Undo adds none. Mutation U2 -> two unread rows -> red."""
        src = _fresh(live, _fresh_title("sw18f unread"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f unread")
        live.seeder.one("UPDATE pm_tasks SET archived_at = now() WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", t=task)
        await _unarchive(live, task)
        assert _bell_states(live, task) == [(REVIEWER, True)]

    async def test_a_task_with_no_wait_gets_no_bell_on_undo(self, live):
        """(c) No wait, no bell. Mutation U3 -> a bell for a task that waits
        for nothing -> red."""
        src = _fresh(live, _fresh_title("sw18f no wait"))
        task = live.task(src.id, src.doing, _fresh_title("sw18f no wait task"))
        live.seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", m=MEMBER, t=task)
        await _archive(live, task)
        await _unarchive(live, task)
        assert _bell_states(live, task) == []

    async def test_the_flag_off_sends_no_bell_on_undo(self, live, monkeypatch):
        """The flag ``agent_review_enabled`` stays the gate: with it off, the
        Undo sends no bell. Mutation U4 -> red."""
        src = _fresh(live, _fresh_title("sw18f dark"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f dark")
        await _archive(live, task)
        monkeypatch.setattr(get_settings(), "agent_review_enabled", False)
        await _unarchive(live, task)
        assert _bell_states(live, task) == [(REVIEWER, False)]

    async def test_a_bulk_undo_gives_one_unread_bell(self, live):
        """The bulk ``archive`` and ``unarchive`` actions are the other Undo.
        Mutation U1 on ``bulk_edit`` -> red."""
        src = _fresh(live, _fresh_title("sw18f bulk undo"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f bulk undo")
        for action in ("archive", "unarchive"):
            done = await _send(live, "POST", "/projects/tasks/bulk",
                               body={"task_ids": [task], "action": action}, signed=None)
            assert done.status_code == 200, done.text
        assert _bell_states(live, task) == [(REVIEWER, False), (REVIEWER, True)]

    async def test_a_reviewer_who_cannot_open_the_task_falls_back_to_the_lead(self, live):
        """SW-18d item 6. The named reviewer lost the grant after the wait
        began, so the Undo bell goes to the lead. Mutation U5 -> no row."""
        src = _fresh(live, _fresh_title("sw18f fallback"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f fallback")
        await _archive(live, task)
        live.seeder.one("DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)"
                        " AND subject = :s RETURNING project_id", p=src.space, s=REVIEWER)
        await _unarchive(live, task)
        assert _bell_states(live, task) == [(REVIEWER, False), (LEAD, True)]


@pytest.mark.usefixtures("review_on", "seeded")
class TestAProjectArchiveAndAnIntakeRuling:
    """SW-18f item 2. The archive of a project keeps each task row (D-PM-26),
    but both decisions refuse a task in an archived project. So the archive
    closes the bells of the waits below it, and the restore sends them again.
    An intake ruling archives its task, so it closes the bell, and the undo of
    a duplicate sends it again. The mutations:

    * P1. ``G/tree.py``: ``archive_node`` drops its close.
      ``test_a_project_archive_closes_the_bell_and_the_restore_sends_it_again``.
    * P2. ``G/tree.py``: ``unarchive_node`` drops its restore.
      The same test.
    * I1. ``G/intake.py``: the decline drops its close.
      ``test_a_decline_closes_the_bell``.
    * I2. ``G/intake.py``: the duplicate drops its close, or the undo drops its
      restore. ``test_a_duplicate_closes_the_bell_and_its_undo_sends_it_again``.
    """

    pytestmark = _DB_GATE

    async def test_a_project_archive_closes_the_bell_and_the_restore_sends_it_again(self, live):
        src = _fresh(live, _fresh_title("sw18f project"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f project")
        archived = await _person(live, LEAD, "POST", f"/projects/nodes/{src.id}/archive")
        assert archived.status_code == 200, archived.text
        row = _row(live, task)
        assert row.agent_review_requested_at is not None and row.archived_at is None
        assert _bell_states(live, task) == [(REVIEWER, False)]
        refused = await _approve(live, LEAD, task)
        assert refused.status_code == 409, refused.text
        restored = await _person(live, LEAD, "POST", f"/projects/nodes/{src.id}/unarchive")
        assert restored.status_code == 200, restored.text
        assert _bell_states(live, task) == [(REVIEWER, False), (REVIEWER, True)]
        approved = await _approve(live, LEAD, task)
        assert approved.status_code == 200, approved.text
        assert _unread(live, task) == 0

    def _intake(self, live, task: str) -> None:
        live.seeder.one("INSERT INTO pm_intake (task_id, created_by) VALUES"
                        " (CAST(:t AS uuid), :m) RETURNING id", t=task, m=MEMBER)

    async def test_a_decline_closes_the_bell(self, live):
        """Mutation I1 -> the bell of a declined task stays unread -> red."""
        src = _fresh(live, _fresh_title("sw18f decline"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f decline")
        self._intake(live, task)
        done = await _send(live, "POST", f"/projects/intake/{task}/decline", signed=None)
        assert done.status_code == 200, done.text
        assert _row(live, task).archived_at is not None
        assert _bell_states(live, task) == [(REVIEWER, False)]

    async def test_a_duplicate_closes_the_bell_and_its_undo_sends_it_again(self, live):
        """Mutation I2 -> red."""
        src = _fresh(live, _fresh_title("sw18f duplicate"))
        task = _waiting_with_bell(live, src.id, src.review, "sw18f duplicate")
        known = live.task(src.id, src.doing, _fresh_title("sw18f known"))
        self._intake(live, task)
        done = await _send(live, "POST", f"/projects/intake/{task}/duplicate",
                           body={"duplicate_of_task_id": known}, signed=None)
        assert done.status_code == 200, done.text
        assert _bell_states(live, task) == [(REVIEWER, False)]
        undone = await _send(live, "POST", f"/projects/intake/{task}/undo-duplicate",
                             signed=None)
        assert undone.status_code == 200, undone.text
        assert _bell_states(live, task) == [(REVIEWER, False), (REVIEWER, True)]


@pytest.mark.usefixtures("review_on", "seeded")
class TestACloseOfManyTasksLocksInOneOrder:
    """SW-18f item 3. ``close_review_bells_many`` selects the rows with
    ``FOR UPDATE`` in the order recipient, then id, and then writes. The test
    holds the lock of the LOWER bell id. A bulk archive of two tasks, named in
    the reverse order, blocks on that row and holds no other. The holder then
    writes the HIGHER row at once. The mutations:

    * L1. ``G/agent_review.py``: ``_REVIEW_BELLS_MANY_SQL`` drops
      ``ORDER BY``. The request then locks the higher row first (the order of
      the table), and the holder waits for it: red. Dropping only
      ``FOR UPDATE OF n`` stays green, because the update then scans by id.
      ``FOR UPDATE`` stays as a guard against another plan.
    """

    pytestmark = _DB_GATE

    async def test_two_requests_never_wait_on_each_other_in_a_circle(self, live):
        src = _fresh(live, _fresh_title("sw18f lock order"))
        low_id, high_id = sorted((str(uuid.uuid4()), str(uuid.uuid4())))
        tasks = {}
        for name, bell in (("high", high_id), ("low", low_id)):
            task = _plant_wait(live, _fresh_title(f"sw18f {name}"), project=src.id,
                               status=src.review)
            live.seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                            " RETURNING id", m=MEMBER, t=task)
            # The higher id goes into the table first, so a scan finds it first.
            with live.admin.begin() as c:
                c.execute(text(
                    "INSERT INTO pm_notifications (id, recipient, kind, task_id, actor, excerpt)"
                    " VALUES (CAST(:i AS uuid), :r, 'agent_review', CAST(:t AS uuid),"
                    " 'agent:planted', 'planted')"), {"i": bell, "r": REVIEWER, "t": task})
            tasks[name] = (task, bell)
        holder = live.admin.connect()
        held = holder.begin()
        try:
            holder.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": live.org})
            holder.execute(text("SET LOCAL lock_timeout = '5s'"))
            holder.execute(text("SELECT id FROM pm_notifications WHERE id = CAST(:i AS uuid)"
                                " FOR UPDATE"), {"i": low_id})
            request = asyncio.create_task(_send(
                live, "POST", "/projects/tasks/bulk", signed=None,
                body={"task_ids": [tasks["high"][0], tasks["low"][0]], "action": "archive"}))
            await _until_a_backend_waits_on_a_lock(live, request)
            # The request holds no lock on the higher row, so this does not wait.
            holder.execute(text("UPDATE pm_notifications SET excerpt = 'held'"
                                " WHERE id = CAST(:i AS uuid)"), {"i": high_id})
            held.commit()
            done = await asyncio.wait_for(request, 60)
        finally:
            if held.is_active:
                held.rollback()
            holder.close()
        assert done.status_code == 200, done.text
        for name in ("high", "low"):
            assert _bell_states(live, tasks[name][0]) == [(REVIEWER, False)]


# ═══════════════════════════════════════════════════════════════════════════
# SW-18h (task 6006): the archive of an area and a merge keep the bell true
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.usefixtures("review_on", "seeded")
class TestAnAreaArchiveAndAMergeKeepTheBellTrue:
    """SW-18h. The archive of a personal area stamps only the area row, but a
    decision on a task in an archived project is refused, so the archive
    closes the bell of each waiting task directly in the area. The restore
    (``tree.unarchive_node``) sends it again. A merge archives its source, so
    the source closes its bell before ``_move_satellites`` moves the rows to
    the survivor. The mutations:

    * A1. ``G/personal.py``: ``remove_my_area`` drops its close.
      ``test_an_area_archive_closes_the_bell_and_the_restore_sends_it_again``.
    * M1. ``G/merge.py``: ``merge_tasks`` drops its close.
      ``test_a_merge_leaves_no_unread_bell_on_a_survivor_that_does_not_wait``
      and ``test_a_merge_keeps_the_own_bell_of_a_survivor_that_waits``.
    * F1. ``G/agent_review.py``: ``restore_review_bell`` ignores ``review_on()``.
      ``test_with_the_flag_off_a_restore_of_an_area_sends_no_bell``.
    """

    pytestmark = _DB_GATE

    async def _area_with_wait(self, live, name: str) -> tuple[str, str]:
        made = await _person(live, MEMBER, "POST", "/projects/my/areas",
                             body={"name": _fresh_title(name)[:40]})
        assert made.status_code == 201, made.text
        area = made.json()["id"]
        root = live.seeder.one("SELECT parent_project_id FROM pm_projects"
                              " WHERE id = CAST(:a AS uuid)", a=area)
        # The area inherits the lanes of the root of the member.
        status = live.seeder.one(
            "SELECT id FROM pm_task_statuses WHERE project_id = CAST(:r AS uuid)"
            " ORDER BY position LIMIT 1", r=str(root))
        task = _waiting_with_bell(live, area, str(status), name)
        # A private area has no reader but its owner, so the owner is the
        # reviewer. The bell of a restore has the stamp ``agent:review``, so
        # the owner who restores still gets it.
        live.seeder.one("UPDATE pm_tasks SET agent_reviewer = :m WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", m=MEMBER, t=task)
        live.seeder.one("UPDATE pm_notifications SET recipient = :m"
                        " WHERE task_id = CAST(:t AS uuid) RETURNING id", m=MEMBER, t=task)
        return area, task

    async def test_an_area_archive_closes_the_bell_and_the_restore_sends_it_again(self, live):
        """Mutation A1 -> the bell stays unread after the archive -> red."""
        area, task = await self._area_with_wait(live, "sw18h area")
        gone = await _person(live, MEMBER, "DELETE", f"/projects/my/areas/{area}")
        assert gone.status_code == 200, gone.text
        assert gone.json()["outcome"] == "archived"
        assert _row(live, task).agent_review_requested_at is not None
        assert _bell_states(live, task) == [(MEMBER, False)]
        back = await _person(live, MEMBER, "POST", f"/projects/nodes/{area}/unarchive")
        assert back.status_code == 200, back.text
        assert _bell_states(live, task) == [(MEMBER, False), (MEMBER, True)]

    async def test_with_the_flag_off_a_restore_of_an_area_sends_no_bell(
            self, live, monkeypatch):
        """Mutation F1 -> a bell with the flag off -> red."""
        area, task = await self._area_with_wait(live, "sw18h flag")
        gone = await _person(live, MEMBER, "DELETE", f"/projects/my/areas/{area}")
        assert gone.status_code == 200, gone.text
        monkeypatch.setattr(get_settings(), "agent_review_enabled", False)
        back = await _person(live, MEMBER, "POST", f"/projects/nodes/{area}/unarchive")
        assert back.status_code == 200, back.text
        assert _bell_states(live, task) == [(MEMBER, False)]

    async def _merge(self, live, target: str, source: str) -> None:
        done = await _person(live, MEMBER, "POST", f"/projects/tasks/{target}/merge",
                             body={"sources": [source]})
        assert done.status_code == 200, done.text

    async def test_a_merge_leaves_no_unread_bell_on_a_survivor_that_does_not_wait(self, live):
        """Mutation M1 -> the unread bell moves to the survivor -> red."""
        src = _fresh(live, _fresh_title("sw18h merge one"))
        source = _waiting_with_bell(live, src.id, src.review, "sw18h source")
        target = live.task(src.id, src.doing, _fresh_title("sw18h target"))
        live.seeder.one("UPDATE pm_tasks SET created_by = :m WHERE id = CAST(:t AS uuid)"
                        " RETURNING id", m=MEMBER, t=target)
        await self._merge(live, target, source)
        assert _unread(live, target) == 0
        assert _unread(live, source) == 0
        assert _row(live, source).agent_review_requested_at is not None

    async def test_a_merge_keeps_the_own_bell_of_a_survivor_that_waits(self, live):
        """Mutation M1 -> the survivor holds two unread bells -> red."""
        src = _fresh(live, _fresh_title("sw18h merge two"))
        source = _waiting_with_bell(live, src.id, src.review, "sw18h source two")
        target = _waiting_with_bell(live, src.id, src.review, "sw18h target two")
        await self._merge(live, target, source)
        # The read bell of the source moves to the survivor, beside its own.
        assert _bell_states(live, target) == [(REVIEWER, False), (REVIEWER, True)]
        assert _unread(live, source) == 0
