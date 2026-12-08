"""R8 — the stored triage verdict against a real Postgres (WS-SF SF-3b, task 4384).

Spec: ``project-docs/specs/software_factory.md`` §3.3b.
Code: ``gateway/align/triage.py``, ``gateway/align/trigger.py``, migration
``pm_alignment_findings``.

Each capture and edit goes through the real ``/projects`` router, and each
job through the real worker, as the NOBYPASSRLS app role of the phase-4
rehearsal, with two orgs. The decide call is a script that counts its calls.
The SF-2 finder is an injected script too: on this branch ``Candidate.of``
cannot parse a real SF-2 row (a separate follow-up fixes it), so a real row
would give no candidate. The finder returns ``Candidate`` values, and the
verdict still runs its own visibility check on each one. A hermetic fake
agrees with any SQL, so only this suite proves the five facts of §3.3b:

1. Two orgs never see each other's rows.
2. The verdict of a private item never reaches another member.
3. An edit runs the check again and rewrites the row.
4. A dismissed row with the same hash blocks a second model call.
5. With the flag off, there is no job, no SQL and no model call.

And: the same-org trigger refuses each cross-org key, the kind CHECK holds
each kind, FORCE RLS and one policy, a replay of the migration changes
nothing, and the read rules (a hidden target, a hidden suggestion, a stale
hash, a shadow row).

Run (a PRIVATE ladder database, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_alignment_findings_r8.py -v -rs

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``triage.read_sql``: drop the ``task_visibility_clause(vis, 't')``
  line. ``test_r8_a_private_item_never_reaches_another_member`` goes red.
* M2. the migration ``*_pm_alignment_findings.sql``: drop ``FORCE ROW LEVEL SECURITY``.
  ``test_r8_force_rls_one_policy_and_a_replay_changes_nothing`` goes red.
* M3. the migration ``*_pm_alignment_findings.sql``: drop ``target_task_id`` from the
  trigger. ``test_r8_the_trigger_refuses_each_cross_org_key`` and
  ``test_every_pm_key_has_a_guard`` of ``test_pm_fk_same_org_r8.py`` go red.
* M4. ``triage._BLOCKING_STATES``: drop ``dismissed``.
  ``test_r8_a_dismissed_row_blocks_a_second_model_call`` goes red.
* M5. ``trigger.triage_enabled``: answer True with the flag off.
  ``test_r8_the_flag_off_makes_no_job_and_no_call`` goes red.
* M6. ``triage._seen_rung``: return the rung always.
  ``test_r8_a_hidden_suggestion_comes_back_as_none`` goes red.
* M7. ``trigger.enqueue_triage``: drop ``db.begin_nested()``.
  ``test_r8_a_failed_enqueue_leaves_the_capture_and_the_edit_intact`` goes red.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.align import triage, trigger
from gateway.align import verdict as v
from gateway.jobs import worker
from gateway.routes.projects import core
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _agent_board_r8
from tests.unit._agent_board_r8 import project, task
from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_agent_runs_r8 import _principal, _session
from tests.unit.test_feed_decide import FakeRedis
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"
DOMAIN = "sf3b-r8.test"
A, C, B = (f"{n}@{DOMAIN}" for n in ("owner-a", "member-c", "owner-b"))


# ── Seeds, as the superuser ──────────────────────────────────────────────────


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


def _exec(p: Any, sql: str, **params: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


def _member_of(p: Any, email: str, org: str) -> None:
    """An active member, in ``app_user`` and in the identity tables that
    ``my_day_loop.departed`` reads."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) ON CONFLICT DO NOTHING"),
            {"e": email, "o": org})
        uid = c.execute(text(
            "INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
            "ON CONFLICT (lower(email)) DO UPDATE SET updated_at = now() "
            "RETURNING id::text"), {"e": email}).scalar()
        c.execute(text(
            "INSERT INTO org_membership (organization_id, user_id, status, joined_at) "
            "VALUES (CAST(:o AS uuid), CAST(:u AS uuid), 'active', now()) "
            "ON CONFLICT (organization_id, user_id) DO NOTHING"), {"o": org, "u": uid})


def _personal(p: Any, org: str, email: str) -> dict[str, Any]:
    node = project(p, org, email, grant=email)
    _exec(p, "UPDATE pm_projects SET personal_owner = :e WHERE id = CAST(:i AS uuid)",
          e=email, i=node["id"])
    return node


def _migration() -> Path:
    found = [f for f in _MIGRATIONS.glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS pm_alignment_findings" in
             f.read_text(encoding="utf-8")]
    assert len(found) == 1, [f.name for f in found]
    return found[0]


@pytest.fixture(scope="module")
def world(promoted):
    """Org A: a team project, and a personal tree of A. Org B: a team project.
    A and B are active members. C is a restricted member of A."""
    p = promoted
    _agent_board_r8._NUMBER[0] = max(_agent_board_r8._NUMBER[0], 4_000_000)
    ns = SimpleNamespace(p=p)
    for email in (A, C):
        _member_of(p, email, p.org_a)
    _member_of(p, B, p.org_b)
    ns.a = _principal(A, p.org_a)
    ns.c = _principal(C, p.org_a, unrestricted=False)
    ns.b = _principal(B, p.org_b)
    space_a = project(p, p.org_a, A, grant="org")
    ns.team_a = project(p, p.org_a, A, parent=space_a)
    ns.own = _personal(p, p.org_a, A)
    space_b = project(p, p.org_b, B, grant="org")
    ns.team_b = project(p, p.org_b, B, parent=space_b)
    ns.known_a = task(p, p.org_a, A, ns.team_a, title="Known bug of A")
    ns.private_a = task(p, p.org_a, A, ns.own, title="SECRET private bug of A")
    ns.known_b = task(p, p.org_b, B, ns.team_b, title="Known bug of B")
    return ns


class Script:
    """The decide call and the finder. ``pick`` names the candidate that the
    model calls a duplicate, or ``new``."""

    def __init__(self) -> None:
        self.calls = 0
        self.candidates: list[str] = []
        self.pick = "dup"

    async def ask(self, feature: str, *, build: Any, read: Any, **_: Any) -> Any:
        from acb_llm import BooleanAnswer, ChoiceAnswer, Decision

        self.calls += 1
        _state, questions = build()
        choice = "dup_c1" if self.pick == "dup" and "verdict" in questions and any(
            k.startswith("dup_") for k in questions["verdict"].criteria) else "new"
        answers: dict[str, Any] = {"verdict": ChoiceAnswer(choice, {choice: 0.9}, 0.9)}
        for flag in v.RUNG_ZERO_FLAGS:
            answers[f"flag.{flag}"] = BooleanAnswer(0.1)
        return read(Decision(answers=answers))[0]

    async def finder(self, db: Any, vis: Any, **_: Any) -> list[v.Candidate]:
        return [v.Candidate(t, 1, "candidate", "p", "s", match="similar")
                for t in self.candidates]


@pytest.fixture
def w(world, monkeypatch):
    """The flag on for both orgs, the worker on with the triage kind alone, a
    scripted decide call and finder, a fake Redis, and no row or job left."""
    p = world.p
    settings = get_settings()
    monkeypatch.setattr(settings, "triage_verdict_orgs", f"{p.org_a},{p.org_b}",
                        raising=False)
    monkeypatch.setattr(settings, "job_queue", True, raising=False)
    monkeypatch.setattr(settings, "align_jobs_orgs", "", raising=False)
    monkeypatch.setattr(settings, "task_vectors_orgs", "", raising=False)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setattr(worker, "_HANDLERS", {})
    monkeypatch.setattr(worker, "prune_hooks", [])
    # An earlier test in the same process can leave the worker stop flag set.
    # run_org then breaks before it claims one job. Clear it, restore it after.
    was_stopping = worker._stopping.is_set()
    worker._stopping.clear()
    triage.register_jobs()
    script = Script()
    world.script = script
    monkeypatch.setattr(triage, "decide_ask", script.ask)
    monkeypatch.setattr(triage, "finder", lambda: script.finder)
    world.mode = "on"
    monkeypatch.setattr(triage, "mode_for", lambda f: world.mode)
    from acb_common import tenant_redis
    from acb_common.tenant_redis import TenantRedis

    redis = FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(redis))

    def wipe() -> None:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM jobs WHERE kind = :k"), {"k": trigger.TRIAGE_KIND})
            c.execute(text("DELETE FROM pm_alignment_findings"))
            c.execute(text(
                "DELETE FROM pm_tasks WHERE project_id = ANY(CAST(:ps AS uuid[])) "
                "AND id <> ALL(CAST(:keep AS uuid[]))"),
                {"ps": [world.team_a["id"], world.own["id"], world.team_b["id"]],
                 "keep": [world.known_a, world.private_a, world.known_b]})

    wipe()
    yield world
    wipe()
    if was_stopping:
        worker._stopping.set()


# ── Calls ────────────────────────────────────────────────────────────────────


def _call(p: Any, user: Any, method: str, path: str, body: dict | None = None) -> Any:
    async def go() -> Any:
        async with _session(p) as call:
            return await call(user, method, path, body)
    return asyncio.run(go())


def _capture(w: Any, user: Any, proj: dict, title: str) -> str:
    made = _call(w.p, user, "POST", "/projects/intake", {
        "title": title, "description": "It happens each morning.",
        "project_id": proj["id"]})
    assert made.status_code == 201, made.text
    return str(made.json()["task"]["id"])


def _drain(p: Any, org: str) -> Any:
    async def go() -> Any:
        async with _session(p):
            return await worker.run_org(org, datetime.now(UTC) + timedelta(minutes=1))
    return asyncio.run(go())


def _read(p: Any, user: Any, tid: str, *, include_shadow: bool = False) -> Any:
    async def go() -> Any:
        async with _session(p), tenant_session(user.organization_id) as db:
            vis = await core.resolve_visibility(db, user)
            return await triage.read_triage_finding(db, vis, tid,
                                                    include_shadow=include_shadow)
    return asyncio.run(go())


def _rows(p: Any, tid: str | None = None) -> list[Any]:
    where = "WHERE subject_id = CAST(:t AS uuid)" if tid else ""
    return _q(p, "SELECT id::text, organization_id::text, subject_id::text, verdict, "
                 "target_task_id::text, content_hash, state, visibility, raised_at, "
                 f"surfaced_at FROM pm_alignment_findings {where} ORDER BY raised_at",
              **({"t": tid} if tid else {}))


def _jobs(p: Any, org: str) -> list[Any]:
    return _q(p, "SELECT id, state FROM jobs WHERE kind = :k AND organization_id = "
                 "CAST(:o AS uuid)", k=trigger.TRIAGE_KIND, o=org)


def _finding(p: Any, org: str, subject: str, **cols: Any) -> dict[str, Any]:
    """A triage row for a direct insert, as the admin."""
    row = {"organization_id": org, "project_id": cols.pop("project_id"),
           "subject_id": subject, "check_kind": "triage_verdict",
           "content_hash": "h", "verdict": "new"}
    row.update(cols)
    return row


def _insert(p: Any, row: dict[str, Any]) -> None:
    cols = ", ".join(row)
    vals = ", ".join(f":{c}" for c in row)
    _exec(p, f"INSERT INTO pm_alignment_findings ({cols}) VALUES ({vals})", **row)


# ── 0. The table ─────────────────────────────────────────────────────────────


def test_r8_the_suite_runs_as_a_role_that_cannot_bypass_rls(w: Any) -> None:
    async def go() -> Any:
        async with _session(w.p), tenant_session(w.p.org_a) as db:
            return (await db.execute(text(
                "SELECT rolbypassrls, rolsuper FROM pg_roles "
                "WHERE rolname = current_user"))).fetchone()

    bypass, superuser = asyncio.run(go())
    assert bypass is False and superuser is False


def test_r8_the_columns_the_keys_and_the_indexes(w: Any) -> None:
    cols = {r[0] for r in _q(w.p, "SELECT column_name FROM information_schema.columns "
                                  "WHERE table_name = 'pm_alignment_findings'")}
    assert cols == {
        "id", "organization_id", "project_id", "subject_kind", "subject_id", "check_kind",
        "rule_id", "rule_version", "content_hash", "verdict", "task_quote",
        "target_task_id", "suggested_project_id", "suggested_epic_id", "suggested_rung",
        "reason", "origin", "score", "state", "visibility", "raised_at", "surfaced_at",
        "answered_by", "answered_at", "answer_reason", "decision_id"}
    fks = sorted((r[0], r[1], r[2]) for r in _q(w.p, (
        "SELECT a.attname, c.confrelid::regclass::text, c.confdeltype "
        "FROM pg_constraint c JOIN pg_attribute a ON a.attrelid = c.conrelid "
        "AND a.attnum = c.conkey[1] WHERE c.conrelid = "
        "to_regclass('public.pm_alignment_findings') AND c.contype = 'f'")))
    assert ("organization_id", "organization", "c") in fks
    assert ("project_id", "pm_projects", "c") in fks
    assert ("subject_id", "pm_tasks", "c") in fks
    assert ("rule_id", "pm_agent_guidance", "c") in fks
    assert ("target_task_id", "pm_tasks", "c") in fks
    assert ("suggested_project_id", "pm_projects", "n") in fks
    assert ("suggested_epic_id", "pm_tasks", "n") in fks
    idx = {r[0]: r[1] for r in _q(w.p, "SELECT indexname, indexdef FROM pg_indexes "
                                       "WHERE tablename = 'pm_alignment_findings'")}
    uq = idx["pm_alignment_findings_open_triage_uq"]
    assert "UNIQUE" in uq and "'open'" in uq and "'triage_verdict'" in uq
    assert "(organization_id, project_id, state)" in idx[
        "pm_alignment_findings_project_state_idx"]
    assert "content_hash" in idx["pm_alignment_findings_hash_idx"]
    assert "target_task_id" in idx["pm_alignment_findings_pair_idx"]


def test_r8_force_rls_one_policy_and_a_replay_changes_nothing(w: Any) -> None:
    """Strip the RLS, replay the migration twice, and read it back."""
    with w.p.admin_engine.begin() as c:
        c.execute(text("DROP POLICY IF EXISTS pm_alignment_findings_tenant_isolation "
                       "ON pm_alignment_findings"))
        c.execute(text("ALTER TABLE pm_alignment_findings NO FORCE ROW LEVEL SECURITY"))
        c.execute(text("ALTER TABLE pm_alignment_findings DISABLE ROW LEVEL SECURITY"))
    for _ in range(2):  # a replay changes nothing
        with w.p.admin_engine.begin() as c:
            _exec_file(c, str(_migration()))
    assert _q(w.p, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                   "WHERE oid = to_regclass('public.pm_alignment_findings')") == [(True, True)]
    assert _q(w.p, "SELECT qual IS NOT NULL, with_check IS NOT NULL FROM pg_policies "
                   "WHERE policyname <> 'r8_owner_parity' AND tablename = 'pm_alignment_findings'") == [(True, True)]
    assert len(_q(w.p, "SELECT 1 FROM pg_trigger WHERE tgname = "
                       "'pm_alignment_findings_same_org'")) == 1


def test_r8_the_trigger_refuses_each_cross_org_key(w: Any) -> None:
    """R5. The admin bypasses RLS, so only the trigger can refuse a key of
    another org. Each key in turn names a row of org B."""
    p = w.p
    guidance: dict[str, str] = {}
    # A rule row needs a guidance row of each org, written as the admin.
    for org, proj in ((p.org_a, w.team_a), (p.org_b, w.team_b)):
        with p.admin_engine.begin() as c:
            guidance[org] = str(c.execute(text(
                "INSERT INTO pm_agent_guidance (organization_id, project_id, body, "
                "written_by) VALUES (CAST(:o AS uuid), CAST(:p AS uuid), 'A rule', :e) "
                "RETURNING id"),
                {"o": org, "p": proj["id"], "e": A}).scalar())
    own = {"project_id": w.team_a["id"], "subject_id": w.known_a}
    other = {"project_id": w.team_b["id"], "subject_id": w.known_b}
    cases = {
        "project_id": {"project_id": other["project_id"]},
        "subject_id": {"subject_id": other["subject_id"]},
        "target_task_id": {"verdict": "duplicate_of", "target_task_id": w.known_b},
        "suggested_project_id": {"suggested_project_id": w.team_b["id"]},
        "suggested_epic_id": {"suggested_epic_id": w.known_b},
        "rule_id": {"check_kind": "rule", "verdict": "deviates",
                    "rule_id": guidance[p.org_b], "rule_version": 1, "task_quote": "q"},
    }
    for column, change in cases.items():
        row = _finding(p, p.org_a, own["subject_id"], project_id=own["project_id"])
        row.update(change)
        with pytest.raises(DBAPIError) as caught:
            _insert(p, row)
        assert f"{column} is not a row of this organization" in str(caught.value), column
    # Each key of its own org is fine, and an UPDATE to another org's key is refused.
    _insert(p, _finding(p, p.org_a, w.known_a, project_id=w.team_a["id"],
                        suggested_project_id=w.team_a["id"]))
    with pytest.raises(DBAPIError):
        _exec(p, "UPDATE pm_alignment_findings SET suggested_epic_id = CAST(:e AS uuid)",
              e=w.known_b)
    rule = _finding(p, p.org_a, w.known_a, project_id=w.team_a["id"])
    rule.update({"check_kind": "rule", "verdict": "unclear", "rule_id": guidance[p.org_a],
                 "rule_version": 1, "task_quote": "q"})
    _insert(p, rule)


def test_r8_the_kind_check_holds_each_kind(w: Any) -> None:
    p = w.p
    base = {"project_id": w.team_a["id"]}
    bad = [
        {"verdict": "duplicate_of"},                          # no target
        {"verdict": "new", "target_task_id": w.private_a},     # a target on new
        {"verdict": "deviates"},                               # a rule word
        {"verdict": "new", "task_quote": "q"},                 # a quote on triage
        {"verdict": "new", "suggested_rung": 10},              # rung out of range
        {"verdict": "new", "reason": "x" * 201},              # reason too long
        {"verdict": "new", "origin": "guess"},                 # a bad origin
        {"verdict": "new", "state": "gone"},                   # a bad state
        {"verdict": "new", "visibility": "public"},            # a bad visibility
        {"check_kind": "rule", "verdict": "deviates"},         # a rule with no rule
    ]
    for change in bad:
        row = _finding(p, p.org_a, w.known_a, **base)
        row.update(change)
        with pytest.raises(DBAPIError):
            _insert(p, row)
    # One open triage row for each item: the partial unique index.
    _insert(p, _finding(p, p.org_a, w.known_a, **base))
    with pytest.raises(DBAPIError):
        _insert(p, _finding(p, p.org_a, w.known_a, **base))
    _insert(p, _finding(p, p.org_a, w.known_a, state="dismissed", **base))


def test_r8_a_project_or_epic_delete_sets_null_and_passes_the_trigger(w: Any) -> None:
    """A SET NULL of a cascade fires the trigger on UPDATE. It must pass."""
    p = w.p
    epic = task(p, p.org_a, A, w.team_a, title="An epic that goes")
    _insert(p, _finding(p, p.org_a, w.known_a, project_id=w.team_a["id"],
                        suggested_epic_id=epic, suggested_project_id=w.team_a["id"]))
    _exec(p, "DELETE FROM pm_tasks WHERE id = CAST(:t AS uuid)", t=epic)
    assert _q(p, "SELECT suggested_epic_id FROM pm_alignment_findings") == [(None,)]


# ── 1. Two orgs ──────────────────────────────────────────────────────────────


def test_r8_two_orgs_never_see_each_other(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    ia = _capture(w, w.a, w.team_a, "Login spins for ever")
    ib = _capture(w, w.b, w.team_b, "Login spins for ever")
    _drain(p, p.org_a)
    _drain(p, p.org_b)
    (ra,), (rb,) = _rows(p, ia), _rows(p, ib)
    assert ra[1] == p.org_a and rb[1] == p.org_b
    assert ra[3] == rb[3] == "new" and ra[7] == "live"
    assert _read(p, w.a, ia) is not None
    assert _read(p, w.b, ia) is None, "org B never reads A's verdict"
    assert _read(p, w.a, ib) is None

    async def go() -> tuple[int, str]:
        async with _session(p):
            async with tenant_session(p.org_b) as db:
                seen = (await db.execute(text(
                    "SELECT count(*) FROM pm_alignment_findings"))).scalar_one()
            try:
                async with tenant_session(p.org_b) as db:
                    await db.execute(text(
                        "INSERT INTO pm_alignment_findings (organization_id, project_id, "
                        "subject_id, check_kind, content_hash, verdict) VALUES "
                        "(CAST(:o AS uuid), CAST(:p AS uuid), CAST(:t AS uuid), "
                        "'triage_verdict', 'h', 'new')"),
                        {"o": p.org_a, "p": w.team_a["id"], "t": w.known_a})
            except DBAPIError as exc:
                return seen, type(exc.orig).__name__
        return seen, "inserted"

    seen, refused = asyncio.run(go())
    assert seen == 1, "org B reads its own row only"
    assert refused != "inserted", "WITH CHECK refuses a row of another org"


# ── 2. A private item ────────────────────────────────────────────────────────


def test_r8_a_private_item_never_reaches_another_member(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    private_item = _capture(w, w.a, w.own, "My own note about the pump")
    _drain(p, p.org_a)
    assert len(_rows(p, private_item)) == 1
    assert _read(p, w.a, private_item) is not None, "the owner reads it"
    assert _read(p, w.c, private_item) is None, "another member never does"


def test_r8_a_hidden_target_hides_the_verdict(w: Any) -> None:
    """A's team item is a duplicate of A's private task. A sees the verdict.
    C sees the item but not the target, so C reads nothing."""
    p = w.p
    w.script.candidates = [w.private_a]
    item = _capture(w, w.a, w.team_a, "The pump leaks again")
    _drain(p, p.org_a)
    (row,) = _rows(p, item)
    assert row[3] == "duplicate_of" and row[4] == w.private_a
    assert _read(p, w.a, item).target_task_id == w.private_a
    assert _read(p, w.c, item) is None


def test_r8_a_hidden_suggestion_comes_back_as_none(w: Any) -> None:
    p = w.p
    epic = task(p, p.org_a, A, w.own, title="A private epic")
    _insert(p, _finding(p, p.org_a, w.known_a, project_id=w.team_a["id"],
                        content_hash=trigger.content_hash(SimpleNamespace(
                            title="Known bug of A", description=None)),
                        suggested_project_id=w.own["id"], suggested_epic_id=epic,
                        suggested_rung=3, visibility="live"))
    mine = _read(p, w.a, w.known_a)
    assert mine.suggested_project_id == w.own["id"] and mine.suggested_epic_id == epic
    assert mine.suggested_rung == 3, "the owner sees the epic, so the rung of its tag"
    theirs = _read(p, w.c, w.known_a)
    assert theirs is not None
    assert theirs.suggested_project_id is None and theirs.suggested_epic_id is None
    assert theirs.suggested_rung is None, "a rung 1 to 9 is the tag of the hidden epic"
    # Rung 0 comes from the closed flags of the item, never from an epic, so it stays.
    _exec(p, "UPDATE pm_alignment_findings SET suggested_rung = 0")
    assert _read(p, w.c, w.known_a).suggested_rung == 0
    assert _read(p, w.a, w.known_a).suggested_rung == 0


def test_r8_a_shadow_row_reaches_only_include_shadow(w: Any) -> None:
    p = w.p
    w.mode = "shadow"
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "A shadow verdict")
    _drain(p, p.org_a)
    (row,) = _rows(p, item)
    assert row[7] == "shadow"
    assert _read(p, w.a, item) is None
    assert _read(p, w.a, item, include_shadow=True).verdict == "new"


# ── 3. An edit ───────────────────────────────────────────────────────────────


def test_r8_an_edit_rewrites_the_row(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "First words")
    _drain(p, p.org_a)
    (first,) = _rows(p, item)
    _exec(p, "UPDATE pm_alignment_findings SET surfaced_at = now(), "
             "raised_at = now() - interval '1 hour'")
    w.script.candidates = [w.known_a]
    w.script.pick = "dup"
    edited = _call(p, w.a, "PATCH", f"/projects/tasks/{item}", {"title": "Second words"})
    assert edited.status_code == 200, edited.text
    _drain(p, p.org_a)
    (second,) = _rows(p, item)
    assert second[0] == first[0], "the open row is written again, not a second row"
    assert second[5] != first[5] and second[3] == "duplicate_of"
    assert second[4] == w.known_a
    assert second[8] > first[8] and second[9] is None
    assert w.script.calls == 2
    found = _read(p, w.a, item)
    assert found.verdict == "duplicate_of" and found.target_task_id == w.known_a


def test_r8_a_stale_hash_reads_none(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "Words at the check")
    _drain(p, p.org_a)
    assert _read(p, w.a, item) is not None
    # A write path that queues no job (the flag off at the edit).
    _exec(p, "UPDATE pm_tasks SET title = 'Words after' WHERE id = CAST(:t AS uuid)", t=item)
    assert _read(p, w.a, item) is None


# ── 4. A dismissal ───────────────────────────────────────────────────────────


def test_r8_a_dismissed_row_blocks_a_second_model_call(w: Any) -> None:
    p = w.p
    w.script.pick = "new"
    item = _capture(w, w.a, w.team_a, "Dismiss me")
    _drain(p, p.org_a)
    assert w.script.calls == 1
    _exec(p, "UPDATE pm_alignment_findings SET state = 'dismissed'")
    row = SimpleNamespace(title="Dismiss me", description="It happens each morning.")

    async def again() -> Any:
        async with _session(p), tenant_session(p.org_a) as db:
            return await trigger.enqueue_triage(db, item, p.org_a, row=row)

    assert asyncio.run(again()) is not None
    _drain(p, p.org_a)
    assert w.script.calls == 1, "no second model call on the same hash"
    assert [r[6] for r in _rows(p, item)] == ["dismissed"]


# ── 5. The flag off ──────────────────────────────────────────────────────────


def test_r8_the_flag_off_makes_no_job_and_no_call(w: Any, monkeypatch: Any) -> None:
    p = w.p
    monkeypatch.setattr(get_settings(), "triage_verdict_orgs", "", raising=False)
    item = _capture(w, w.a, w.team_a, "Nothing runs")
    _call(p, w.a, "PATCH", f"/projects/tasks/{item}", {"title": "Still nothing"})
    assert _jobs(p, p.org_a) == []
    _drain(p, p.org_a)
    assert w.script.calls == 0 and _rows(p) == []

    class NoDatabase:
        def __getattr__(self, name: str) -> Any:
            raise AssertionError(f"the gate sent SQL ({name})")

    row = SimpleNamespace(title="x", description=None)
    assert asyncio.run(trigger.enqueue_triage(NoDatabase(), item, p.org_a, row=row)) is None


def test_r8_a_payer_who_left_spends_nothing(w: Any) -> None:
    p = w.p
    gone = f"gone@{DOMAIN}"
    _member_of(p, gone, p.org_a)
    item = _capture(w, _principal(gone, p.org_a), w.team_a, "From a member who left")
    _exec(p, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=gone)
    _drain(p, p.org_a)
    assert w.script.calls == 0 and _rows(p, item) == []


def test_r8_a_task_id_that_is_not_a_uuid_never_reads(w: Any) -> None:
    assert _read(w.p, w.a, "not-a-uuid") is None
    assert _read(w.p, w.a, str(uuid.uuid4())) is None


# ── 6. A failed enqueue ──────────────────────────────────────────────────────


def test_r8_a_failed_enqueue_leaves_the_capture_and_the_edit_intact(
        w: Any, monkeypatch: Any) -> None:
    """A real Postgres error inside the savepoint of ``enqueue_triage``. The
    capture and the edit still commit. Without the savepoint, the next
    statement of the request fails with InFailedSqlTransaction."""
    p = w.p

    async def broken(db: Any, *args: Any, **kwargs: Any) -> Any:
        await db.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(trigger.queue, "enqueue", broken)
    item = _capture(w, w.a, w.team_a, f"Kept {uuid.uuid4().hex}")
    assert _q(p, "SELECT status FROM pm_intake WHERE task_id = CAST(:t AS uuid)",
              t=item) == [("pending",)]
    assert _q(p, "SELECT count(*) FROM pm_activities WHERE task_id = CAST(:t AS uuid) "
                 "AND body = 'Captured to intake'", t=item) == [(1,)]
    edited = _call(p, w.a, "PATCH", f"/projects/tasks/{item}", {"title": "Second title"})
    assert edited.status_code == 200, edited.text
    assert _q(p, "SELECT title FROM pm_tasks WHERE id = CAST(:t AS uuid)",
              t=item) == [("Second title",)]
    assert _jobs(p, p.org_a) == []
