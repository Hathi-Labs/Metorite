"""WS-39 EM-6: the word "Milestone" and the state of a milestone (task 7179).

Spec: ``project-docs/specs/project_management_app.md`` §13.10.4 (rules 3 to 5)
and §13.10.8. The state: ``rollup.milestone_states``. The word:
``core.type_label`` and ``core.epic_words``.

**Hermetic.** The word of each type with the flag on and off, each refusal text
against a literal, and the maps of the edge, which hold both forms.

**R8** (each class with ``_DB_GATE``). The real ``/projects`` router on a
promoted catalog of its own, as a NON-privileged role, with two organizations.
The clock stands at 20 Jan 2027, 12:00 UTC. ALICE makes each space. BOB is a
plain member, and a closed space hides its tasks from him.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<slot> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_milestone_state_r8.py -v -rs

**The mutations (R7).** Commit first, and restore from HEAD. ``R`` is
``rollup.py``, ``C`` is ``core.py``.

* M1. ``R`` ``_state_of``: the row of the date before the row of the checks ->
  ``test_the_first_row_that_fits_wins``.
* M2. ``R`` ``_state_of``: no test of ``cancelled`` ->
  ``test_a_cancelled_milestone_has_no_state``.
* M3. ``R`` ``_STATE_TASKS_SQL``: ``cancelled`` is always false ->
  ``test_each_state_has_its_line``.
* M4. ``R`` ``_STATE_TASKS_SQL``: no ``_HAS_CHILD_SQL`` ->
  ``test_only_the_deepest_live_tasks_count``.
* M5. ``R`` ``_MILESTONES_SQL``: the zone of ``t.project_id`` ->
  ``test_the_day_is_the_day_of_the_space``.
* M6. ``R`` ``milestone_states``: the instant of the date and not the start of
  the next day -> ``test_a_time_on_the_same_day_is_not_after``.
* M7. ``R`` ``_STATE_TASKS_SQL``: ``title`` with no ``seen`` ->
  ``test_a_hidden_task_moves_the_state_and_gives_no_name``.
* M8. ``R`` ``_STATE_TASKS_SQL``: only seen tasks -> the same test.
* M9. ``R`` ``milestone_states``: no test of ``with_checks`` ->
  ``test_the_checks_count_only_while_their_flag_is_on``.
* M10. ``C`` ``type_label``: no ``is_system`` ->
  ``test_only_the_system_type_takes_the_word``.
* M11. ``C`` ``type_label``: no ``plan_view_allowed`` ->
  ``test_each_refusal_says_epic_while_the_flag_is_off``.
* M12. ``E/tools.py`` ``both_words``: *details* alone ->
  ``test_the_edge_maps_both_forms``.
* M13. ``R`` ``milestone_states``: one call for each root ->
  ``test_the_reads_are_two_for_any_number_of_milestones``.
* M14. ``tasks.py`` ``get_task``: no test of the flag ->
  ``test_the_task_read_gives_the_state_of_the_plan_read``.
* M15. ``R`` ``_state_of``: the row "Late" after the row "At risk" ->
  ``test_the_first_row_that_fits_wins``.
* M16. ``R`` ``_today``: always UTC -> ``test_the_day_is_the_day_of_the_space``.
* M17. ``R`` ``_DESCENDANTS_CTE``: walk through an archived task ->
  ``test_an_archived_task_takes_its_branch_out_of_both_reads``.
* M18. ``C`` ``assert_epic_has_no_parent``: the plain text ->
  ``test_a_person_reads_each_refusal_in_the_word_of_the_flag``.
* M19. ``C`` ``type_wire``: ``label`` is ``name`` ->
  ``test_each_read_of_a_type_has_its_label``.
* M20. ``R`` ``_day_of``: ``local_date`` of the raw instant ->
  ``test_a_date_at_the_end_of_the_calendar_is_no_error``.
* M21. ``R`` ``_day_after``: no test of the last instant -> the same test.
* M22. ``filters.py``: only the stored name ->
  ``test_the_filter_takes_the_word_and_the_stored_name``.
* M23. ``admin.py``: no ``_refuse_system_label`` in the create, or in the
  rename -> ``test_no_second_type_takes_the_word``.
* M24. ``admin.py``, ``plan_analysis.py`` or ``tasks.py``: the plain text ->
  ``test_a_person_reads_each_refusal_in_the_word_of_the_flag`` or
  ``test_a_claim_warns_in_the_word_of_the_flag``.
* M25. ``E/tools.py`` ``_SUBTASKS_WARNING_RE``: "epic" alone ->
  ``test_the_edge_reads_the_claim_warning_in_both_forms``.
* M26. ``export.py``: ``r.name`` -> ``test_both_exports_hold_the_word``.
* M27. ``activities.py``: no ``word_type_changes`` ->
  ``test_the_timeline_says_the_word_and_the_row_keeps_the_name``.
* M28. ``C`` ``word_type_changes``: each "Epic" takes the word, whatever its
  id -> the same test.
* M29. ``templates.py`` ``_apply_types``: no test of ``is_system_label`` ->
  ``test_a_template_makes_no_second_type_with_the_word``.
* M30. ``templates.py`` ``_apply_tasks``: no test of ``as_system`` -> the same.
* M31. ``import_writer.py`` ``_types_by_root``: no ``type_label`` ->
  ``test_an_import_makes_no_second_type_with_the_word``.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from agent_edge import tools
from gateway.routes.projects import admin, core, plan_analysis, plan_apply, rollup, tasks
from gateway.routes.projects import epic_contract as ec
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from tests.unit import test_h3_rls_promotion_rehearsal as h3
from tests.unit.r8_roles import alter_role
from tests.unit.test_decisions import _principal
from tests.unit.test_projects_plan_apply_r8 import (
    _add,
    _all,
    _exec,
    _node,
    _ok,
    _place,
    _session,
)

_DB_GATE = h3._DB_GATE
_APP_ROLE = "acb_app_em6state"
_APP_PW = "em6state_scratch_pw"
NOW = datetime(2027, 1, 20, 12, 0, tzinfo=UTC)

#: Each refusal that names an epic: the text of before, and the text while the
#: flag is on. Literals on purpose, so no function checks itself.
REFUSALS = {
    core.EPIC_PARENT_DETAIL: (
        "An Epic cannot have a parent task; it is the top level.",
        "A Milestone cannot have a parent task; it is the top level."),
    core.NOT_EPIC_DETAIL: (
        "This task is not an epic, so it takes no epic contract. Nothing changed. "
        "Make it an epic first: set its type to Epic, then save the contract.",
        "This task is not a milestone, so it takes no milestone contract. Nothing changed. "
        "Make it a milestone first: set its type to Milestone, then save the contract."),
    ec.CHECK_COUNT_DETAIL: (
        "An epic contract takes at most 7 acceptance checks. "
        "Nothing changed. Send 7 checks or fewer.",
        "A milestone contract takes at most 7 acceptance checks. "
        "Nothing changed. Send 7 checks or fewer."),
    ec.ACCEPTANCE_REQUIRED_DETAIL: (
        "The epic contract has no acceptance list, and a save replaces the whole "
        "contract. Nothing changed. Send acceptance with each check to keep, or an "
        "empty list for no checks.",
        "The milestone contract has no acceptance list, and a save replaces the whole "
        "contract. Nothing changed. Send acceptance with each check to keep, or an "
        "empty list for no checks."),
    ec.CONTRACTS_OFF_DETAIL: (
        "Epic contracts are not on for this organization.",
        "Milestone contracts are not on for this organization."),
}
GOAL = ("Only an Epic can have a Goal.", "Only a Milestone can have a Goal.")
BOTH = ("A task type cannot be a Goal and an Epic.",
        "A task type cannot be a Goal and a Milestone.")
RENAME = ("'Epic' is a system type and cannot be renamed; the hierarchy rule keys off it.",
          "'Milestone' is a system type and cannot be renamed; the hierarchy rule keys off it.")
STAYS = (
    "'Epic' is a system type and stays the top level; the hierarchy rule keys off it.",
    "'Milestone' is a system type and stays the top level; the hierarchy rule keys off it.")
DELETE = ("'Epic' is a system type and cannot be deleted.",
          "'Milestone' is a system type and cannot be deleted.")
CAP = ("This tree has more than 1 tasks. Plan a smaller epic.",
       "This tree has more than 1 tasks. Plan a smaller milestone.")
OPEN = ("This task has 1 open subtasks. Claim the slice, not the epic.",
        "This task has 1 open subtasks. Claim the slice, not the milestone.")
SKIP = ("The plan has a higher ready slice in this epic: task 7. This claim skips it."
        " Claim again with skip_reason to say why.",
        "The plan has a higher ready slice in this milestone: task 7. This claim skips it."
        " Claim again with skip_reason to say why.")
LINKS = ("1 epic links to this Goal, so unlink them first.",
         "1 milestone links to this Goal, so unlink them first.")


def _row(name: str, *, system: bool = False, epic: bool = False) -> SimpleNamespace:
    return SimpleNamespace(name=name, is_system=system, is_epic=epic)


# ── Hermetic ────────────────────────────────────────────────────────────────


def test_only_the_system_type_takes_the_word(monkeypatch) -> None:
    org, other = str(uuid.uuid4()), str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", org)
    assert core.type_label(_row("Epic", system=True), org) == "Milestone"
    # A team made each of these. The word of the team stays.
    assert core.type_label(_row("Initiative", epic=True), org) == "Initiative"
    assert core.type_label(_row("Epic", epic=True), org) == "Epic"
    assert core.type_label(_row("Task", system=True), org) == "Task"
    for elsewhere in (other, None, ""):
        assert core.type_label(_row("Epic", system=True), elsewhere) == "Epic"


def test_each_refusal_says_epic_while_the_flag_is_off(monkeypatch) -> None:
    org = str(uuid.uuid4())
    for text_, (off, on) in REFUSALS.items():
        for flag, said in (("", off), (str(uuid.uuid4()), off), (org, on), ("*", on)):
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
            assert core.epic_words(text_, org) == said
            assert core.epic_words(text_, None) == off
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "*")
    assert core.epic_words("2 epics link to this Goal.", org) == "2 milestones link to this Goal."


def test_the_edge_maps_both_forms(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "*")
    org = str(uuid.uuid4())
    for text_, (off, on) in REFUSALS.items():
        assert text_ == off
        # The copy of the edge says what the gateway says.
        assert tools.milestone_words(off) == core.epic_words(off, org) == on
    for details, wanted in (
        (tools._EPIC_DETAILS, {
            (422, core.NOT_EPIC_DETAIL): tools.TEXT_NOT_EPIC,
            (422, ec.CHECK_COUNT_DETAIL): tools.TEXT_EPIC_CHECK_COUNT,
            (422, ec.ACCEPTANCE_REQUIRED_DETAIL): tools.TEXT_EPIC_ACCEPTANCE_REQUIRED,
            (404, ec.CONTRACTS_OFF_DETAIL): tools.TEXT_EPIC_CONTRACTS_OFF}),
        (tools._CREATE_EPIC_DETAILS, {
            (422, core.NOT_EPIC_DETAIL): tools.TEXT_CREATE_NOT_EPIC,
            (422, ec.CHECK_COUNT_DETAIL): tools.TEXT_EPIC_CHECK_COUNT,
            (404, ec.CONTRACTS_OFF_DETAIL): tools.TEXT_CREATE_CONTRACTS_OFF}),
        (tools._MOVE_DETAILS, {(422, core.EPIC_PARENT_DETAIL): tools.TEXT_MOVE_EPIC}),
    ):
        for (status, detail), said in wanted.items():
            assert details[(status, detail)] == said
            assert details[(status, REFUSALS[detail][1])] == said


def test_the_edge_reads_the_claim_warning_in_both_forms() -> None:
    for text_, skip in zip(OPEN, SKIP, strict=True):
        assert tools._SUBTASKS_WARNING_RE.match(text_).group(0) == text_
        assert tools._SUBTASKS_WARNING_RE.match(f"{text_} {skip}").group(0) == text_
    assert tools._SUBTASKS_WARNING_RE.match(OPEN[0].replace("epic", "secret")) is None


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world():
    if not h3._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(h3._URL)
    dedicated = f"{admin_url.database}_em6state"
    h3._clone_promoted_database(admin_url, dedicated)
    mine = admin_url.set(database=dedicated)
    with create_engine(mine, isolation_level="AUTOCOMMIT", poolclass=NullPool).connect() as c:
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
    eng = create_engine(mine, future=True, poolclass=NullPool)
    ns = SimpleNamespace(
        eng=eng, org_a=str(uuid.uuid4()), org_b=str(uuid.uuid4()),
        app_url=admin_url.set(database=dedicated, username=_APP_ROLE, password=_APP_PW))
    for org, slug, people in (
        (ns.org_a, "em6-a", ("alice", "bob")), (ns.org_b, "em6-b", ("eve",)),
    ):
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("INSERT INTO organization (id, slug, display_name)"
                           " VALUES (:o, :s, :s)"), {"o": org, "s": slug})
            for name in people:
                email = f"{name}@em6.test"
                c.execute(text(
                    "INSERT INTO app_user (email, display_name, role, status, organization_id)"
                    " VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid))"),
                    {"e": email, "n": name.title(), "o": org})
                setattr(ns, name, _principal(email, org))
    yield ns
    eng.dispose()
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with maint.connect() as c:
        c.execute(text(h3._TERMINATE_SQL), {"d": dedicated})
        c.execute(text(f'DROP DATABASE IF EXISTS "{dedicated}"'))
    maint.dispose()


class _Clock(datetime):
    """The clock of ``rollup``. A test moves it."""

    at = NOW

    @classmethod
    def now(cls, tz: Any = None) -> datetime:
        return cls.at.astimezone(tz)


@pytest.fixture
def w(world, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "projects_plan_view_orgs", "*")
    monkeypatch.setattr(settings, "epic_contract_orgs", "*")
    monkeypatch.setattr(settings, "projects_goals_orgs", "*")
    monkeypatch.setattr(settings, "project_members_orgs", "")
    monkeypatch.setattr(_Clock, "at", NOW)
    monkeypatch.setattr(rollup, "datetime", _Clock)

    async def quiet(kind: str, payload: dict[str, Any]) -> None:
        return None

    monkeypatch.setattr(plan_apply, "emit", quiet)
    return world


def _status(w: Any, space: str, category: str) -> str:
    """A status of the space in *category*. A new space has no cancelled one."""
    found = _all(w, "SELECT id FROM pm_task_statuses WHERE project_id = CAST(:s AS uuid)"
                    " AND category = :c ORDER BY position LIMIT 1", s=space, c=category)
    if found:
        return str(found[0].id)
    _exec(w, "INSERT INTO pm_task_statuses (project_id, organization_id, name, category, position)"
             " SELECT id, organization_id, 'Dropped', :c, 90 FROM pm_projects"
             " WHERE id = CAST(:s AS uuid)", s=space, c=category)
    return _status(w, space, category)


def _put(w: Any, task: str, **columns: Any) -> None:
    """Set columns of a task as the owner of the tables."""
    casts = {"due_at": "timestamptz", "status_id": "uuid", "parent_task_id": "uuid",
             "archived_at": "timestamptz", "project_id": "uuid", "root_project_id": "uuid",
             "type_id": "uuid"}
    sets = ", ".join(f"{k} = CAST(:{k} AS {casts[k]})" for k in columns)
    _exec(w, f"UPDATE pm_tasks SET {sets} WHERE id = CAST(:t AS uuid)", t=task, **columns)


def _type(w: Any, space: str, name: str) -> str:
    return str(_all(w, "SELECT id FROM pm_task_types WHERE project_id = CAST(:s AS uuid)"
                       " AND name = :n", s=space, n=name)[0].id)


async def _make(call: Any, w: Any, at: Any, name: str, due: str | None = None,
                tasks: dict[str, Any] | None = None, checks: tuple[str, ...] = (),
                user: Any = None, project: str | None = None) -> tuple[str, dict[str, str]]:
    """One milestone through the plan door. *tasks* gives each title its due
    day, or ``done``, or ``cancelled``, or None for no day."""
    keys = {f"k{i}": (title, how) for i, (title, how) in enumerate((tasks or {}).items())}
    got = await _ok(call, user or w.alice, project or at.id, milestones=[{
        "name": name, **({"date": due} if due else {}), **({"checks": list(checks)} if checks else {}),
        "tasks": [{"key": k, "title": title,
                   **({"due": how} if how and how[0].isdigit() else {})}
                  for k, (title, how) in keys.items()]}])
    ids = {keys[t["key"]][0]: t["id"] for t in got["tasks"]}
    for title, how in keys.values():
        if how in ("done", "cancelled"):
            _put(w, ids[title], status_id=_status(w, at.space, how))
    return got["milestones"][0]["id"], ids


def _tick(w: Any, milestone: str, count: int) -> None:
    """Tick the first *count* checks."""
    row = _all(w, "SELECT acceptance FROM pm_epic_contracts WHERE task_id = CAST(:t AS uuid)",
               t=milestone)[0]
    checks = [{**c, "done": i < count} for i, c in enumerate(row.acceptance)]
    _exec(w, "UPDATE pm_epic_contracts SET acceptance = CAST(:a AS jsonb)"
             " WHERE task_id = CAST(:t AS uuid)", t=milestone, a=json.dumps(checks))


async def _plan(call: Any, user: Any, project: str) -> dict[str, Any]:
    got = await call(user, "GET", f"/nodes/{project}/plan")
    assert got.status_code == 200, got.text
    return got.json()


async def _states(call: Any, user: Any, project: str) -> dict[str, Any]:
    """The state of each milestone by its name, as ``(code, line)`` or None."""
    out = {}
    for m in (await _plan(call, user, project))["milestones"]:
        state = m["state"]
        if state is not None:
            assert set(state) == {"code", "word", "line"}
            assert state["word"] == rollup.STATE_WORDS[state["code"]]
        out[m["title"]] = None if state is None else (state["code"], state["line"])
    return out


@_DB_GATE
class TestTheState:
    async def test_each_state_has_its_line(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            done = _status(w, at.space, "done")
            m, _ = await _make(call, w, at, "Closed", "2027-01-05", {"a": "done"})
            _put(w, m, status_id=done)
            m, _ = await _make(call, w, at, "Closed, one open", None, {"b": None, "c": "done"})
            _put(w, m, status_id=done)
            m, _ = await _make(call, w, at, "Closed, two open", None, {"d": None, "e": None})
            _put(w, m, status_id=done)
            await _make(call, w, at, "Empty", "2027-02-01")
            await _make(call, w, at, "All cancelled", "2027-02-01", {"f": "cancelled"})
            m, _ = await _make(call, w, at, "Two checks", "2027-02-01",
                               {"g": "done", "h": "cancelled"}, ("one", "two", "three"))
            _tick(w, m, 1)
            m, _ = await _make(call, w, at, "One check", None, {"i": "done"}, ("one", "two"))
            _tick(w, m, 1)
            m, _ = await _make(call, w, at, "Ticked", "2027-02-01", {"j": "done"}, ("one",))
            _tick(w, m, 1)
            await _make(call, w, at, "No checks", "2027-02-01", {"k": "done"})
            await _make(call, w, at, "No date", None, {"l": "2027-03-01"}, ("one",))
            await _make(call, w, at, "Late, one", "2027-01-15", {"n": None, "o": "done"})
            await _make(call, w, at, "Late, three", "2027-01-15",
                        {"p": None, "q": None, "r": "2027-01-10"})
            await _make(call, w, at, "Risk, one", "2027-02-10",
                        {"Payment test": "2027-02-18", "s": None})
            await _make(call, w, at, "Risk, two", "2027-02-10",
                        {"Early one": "2027-02-11", "Payment test": "2027-02-18"})
            await _make(call, w, at, "Risk, three", "2027-02-10",
                        {"t": "2027-02-11", "u": "2027-02-12", "Last one": "2027-03-02"})
            await _make(call, w, at, "Fine", "2027-02-10", {"v": "2027-02-10", "x": None})
            await _make(call, w, at, "Late work is done", "2027-02-10",
                        {"y": None, "z": None})
            await _make(call, w, at, "Today", "2027-01-20", {"aa": None})
            assert await _states(call, w.alice, at.id) == {
                "Closed": ("met", None),
                "Closed, one open": ("met", "Marked done with 1 task open."),
                "Closed, two open": ("met", "Marked done with 2 tasks open."),
                "Empty": ("no_tasks", None),
                "All cancelled": ("no_tasks", None),
                "Two checks": (
                    "ready_to_check", "All tasks are done. 2 checks are still open."),
                "One check": ("ready_to_check", "All tasks are done. 1 check is still open."),
                "Ticked": ("met", None),
                "No checks": ("met", None),
                "No date": None,
                "Late, one": ("late", "The date was 15 Jan, and 1 task is still open."),
                "Late, three": ("late", "The date was 15 Jan, and 3 tasks are still open."),
                "Risk, one": (
                    "at_risk", "Payment test is due on 18 Feb, after the milestone date."),
                "Risk, two": (
                    "at_risk",
                    "Payment test is due on 18 Feb, after the milestone date. 1 more like it."),
                "Risk, three": (
                    "at_risk",
                    "Last one is due on 2 Mar, after the milestone date. 2 more like it."),
                "Fine": ("on_track", None),
                "Late work is done": ("on_track", None),
                "Today": ("on_track", None),
            }

    async def test_the_first_row_that_fits_wins(self, w):
        """Each milestone fits its row and a lower one."""
        async with _session(w) as call:
            at = await _place(call, w)
            past, soon, after = "2027-01-15", "2027-02-10", "2027-02-18"
            m, _ = await _make(call, w, at, "Done, and late", past, {"a": None})
            _put(w, m, status_id=_status(w, at.space, "done"))
            m, _ = await _make(call, w, at, "Done, and empty", past)
            _put(w, m, status_id=_status(w, at.space, "done"))
            await _make(call, w, at, "Empty, and late", past, {}, ("one",))
            await _make(call, w, at, "Ready, and late", past, {"b": "done"}, ("one",))
            await _make(call, w, at, "Met, and late", past, {"c": "done"})
            await _make(call, w, at, "Ready, no date", None, {"d": "done"}, ("one",))
            await _make(call, w, at, "Met, no date", None, {"e": "done"})
            await _make(call, w, at, "Late, and at risk", past, {"f": after})
            await _make(call, w, at, "Work after, but closed", soon, {"g": None})
            _m, ids = await _make(call, w, at, "Closed work after", soon, {"h": after, "i": None})
            _put(w, ids["h"], status_id=_status(w, at.space, "done"))
            got = {k: v and v[0] for k, v in (await _states(call, w.alice, at.id)).items()}
            assert got == {
                "Done, and late": "met", "Done, and empty": "met", "Empty, and late": "no_tasks",
                "Ready, and late": "ready_to_check", "Met, and late": "met",
                "Ready, no date": "ready_to_check", "Met, no date": "met",
                "Late, and at risk": "late", "Work after, but closed": "on_track",
                "Closed work after": "on_track"}

    async def test_a_cancelled_milestone_has_no_state(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            m, _ = await _make(call, w, at, "Dropped", "2027-01-05", {"a": None})
            _put(w, m, status_id=_status(w, at.space, "cancelled"))
            assert await _states(call, w.alice, at.id) == {"Dropped": None}

    async def test_only_the_deepest_live_tasks_count(self, w):
        """A task with subtasks is not one of the tasks that a line counts."""
        async with _session(w) as call:
            at = await _place(call, w)
            _m, ids = await _make(call, w, at, "Deep", "2027-01-15", {"Parent": "2027-05-01"})
            mid = await _add(call, w.alice, at.id, "Mid", parent_task_id=ids["Parent"])
            deep = await _add(call, w.alice, at.id, "Deep leaf", parent_task_id=mid)
            late = ("late", "The date was 15 Jan, and 1 task is still open.")
            assert await _states(call, w.alice, at.id) == {"Deep": late}
            # With its one subtask archived, a task is a task of the milestone again.
            _put(w, deep, archived_at="2027-01-01T00:00:00Z")
            assert await _states(call, w.alice, at.id) == {"Deep": late}
            # All work is done, so the open parent holds nothing back, also with a late date.
            _put(w, mid, status_id=_status(w, at.space, "done"))
            assert await _states(call, w.alice, at.id) == {"Deep": ("met", None)}

    async def test_an_open_task_with_subtasks_puts_the_milestone_at_risk(self, w):
        """Task 7426. The date of a parent counts, also with no late subtask."""
        async with _session(w) as call:
            at = await _place(call, w)
            _m, ids = await _make(call, w, at, "Beta", "2027-02-10", {"Loose one": "2027-02-18"})
            sub = await _add(call, w.alice, at.id, "Step", parent_task_id=ids["Loose one"],
                             due_at="2027-02-05")
            assert await _states(call, w.alice, at.id) == {"Beta": (
                "at_risk", "Loose one is due on 18 Feb, after the milestone date.")}
            _put(w, sub, due_at="2027-02-12T12:00:00Z")
            assert await _states(call, w.alice, at.id) == {"Beta": (
                "at_risk",
                "Loose one is due on 18 Feb, after the milestone date. 1 more like it.")}
            # A closed parent counts for nothing, and its open subtask still counts.
            _put(w, ids["Loose one"], status_id=_status(w, at.space, "done"))
            assert await _states(call, w.alice, at.id) == {"Beta": (
                "at_risk", "Step is due on 12 Feb, after the milestone date.")}
            _put(w, sub, due_at="2027-02-05T12:00:00Z")
            assert await _states(call, w.alice, at.id) == {"Beta": ("on_track", None)}

    async def test_an_archived_task_takes_its_branch_out_of_both_reads(self, w):
        """The count of the plan read and the state see the same tasks."""
        async with _session(w) as call:
            at = await _place(call, w)
            _m, ids = await _make(call, w, at, "M", "2027-02-10", {"Shelf": None, "b": "done"})
            await _add(call, w.alice, at.id, "Below the shelf", parent_task_id=ids["Shelf"],
                       due_at="2027-04-01")
            assert (await _states(call, w.alice, at.id))["M"][0] == "at_risk"
            _put(w, ids["Shelf"], archived_at="2027-01-01T00:00:00Z")
            [m] = (await _plan(call, w.alice, at.id))["milestones"]
            assert m["slices"] == {"done": 1, "total": 1}
            assert m["state"] == {"code": "met", "word": "Met", "line": None}

    async def test_the_checks_count_only_while_their_flag_is_on(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            await _make(call, w, at, "M", None, {"a": "done"}, ("one",))
            assert (await _states(call, w.alice, at.id))["M"][0] == "ready_to_check"
            monkeypatch.setattr(get_settings(), "epic_contract_orgs", "")
            assert (await _states(call, w.alice, at.id))["M"] == ("met", None)


@_DB_GATE
class TestTheDay:
    async def test_the_day_is_the_day_of_the_space(self, w, monkeypatch):
        """The zone sits on the space. The milestone is in a sub-project."""
        async with _session(w) as call:
            at = await _place(call, w)
            sub = await _node(call, w.alice, "Website content", at.id)
            await _make(call, w, at, "Launch", "2027-01-20", {"a": None}, project=sub)

            async def seen(zone: str, *clock: int) -> Any:
                _exec(w, "UPDATE pm_projects SET timezone = :z WHERE id = CAST(:s AS uuid)",
                      z=zone, s=at.space)
                monkeypatch.setattr(_Clock, "at", datetime(2027, 1, *clock, tzinfo=UTC))
                one = (await _states(call, w.alice, sub))["Launch"]
                assert (await _states(call, w.alice, at.id))["Launch"] == one
                return one

            late = ("late", "The date was 20 Jan, and 1 task is still open.")
            assert await seen("UTC", 20, 23, 59) == ("on_track", None)
            assert await seen("UTC", 21, 0, 0) == late
            # 00:00 of 21 January in India is 18:30 UTC.
            assert await seen("Asia/Kolkata", 20, 18, 29) == ("on_track", None)
            assert await seen("Asia/Kolkata", 20, 18, 30) == late
            # New York is behind UTC, so its 20 January is not over.
            assert await seen("America/New_York", 21, 4, 59) == ("on_track", None)
            assert await seen("America/New_York", 21, 5, 0) == late
            # A zone that no longer exists reads as UTC, and the read still answers.
            assert await seen("Nowhere/Else", 21, 0, 0) == late

    async def test_a_time_on_the_same_day_is_not_after(self, w):
        async with _session(w) as call:
            at = await _place(call, w)
            _exec(w, "UPDATE pm_projects SET timezone = 'Asia/Kolkata'"
                     " WHERE id = CAST(:s AS uuid)", s=at.space)
            m, ids = await _make(call, w, at, "M", "2027-02-10", {"Payment test": None})
            # 23:59 of 10 February in India, then the first minute of the 11th.
            _put(w, ids["Payment test"], due_at="2027-02-10T18:29:00Z")
            assert (await _states(call, w.alice, at.id))["M"] == ("on_track", None)
            _put(w, ids["Payment test"], due_at="2027-02-10T18:30:00Z")
            line = "Payment test is due on 11 Feb, after the milestone date."
            assert (await _states(call, w.alice, at.id))["M"] == ("at_risk", line)
            # The milestone holds a time too: its day ends at midnight.
            _put(w, m, due_at="2027-02-10T01:00:00Z")
            _put(w, ids["Payment test"], due_at="2027-02-10T15:00:00Z")
            assert (await _states(call, w.alice, at.id))["M"] == ("on_track", None)


    @pytest.mark.parametrize("zone", ["Asia/Kolkata", "America/New_York", "UTC"])
    async def test_a_date_at_the_end_of_the_calendar_is_no_error(self, w, zone):
        """The task routes store each year from 1 to 9999."""
        first, last = "0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z"
        # The driver writes this one as ``infinity``, and *first* as ``-infinity``.
        never = "9999-12-31T23:59:59.999999Z"
        async with _session(w) as call:
            at = await _place(call, w)
            _exec(w, "UPDATE pm_projects SET timezone = :z WHERE id = CAST(:s AS uuid)",
                  z=zone, s=at.space)
            made = {}
            for name, due, task_due in (
                ("Last milestone", last, None), ("First milestone", first, None),
                ("Last task", "2027-02-10T12:00:00Z", last),
                ("First task", "2027-02-10T12:00:00Z", first),
                ("Both last", "9999-12-31T00:00:00Z", last),
                ("Never", never, never), ("Task never", "2027-02-10T12:00:00Z", never),
            ):
                m, ids = await _make(call, w, at, name, None, {"Far work": None})
                made[name] = m
                sent = {m: due, **({ids["Far work"]: task_due} if task_due else {})}
                for task, value in sent.items():
                    put = await call(w.alice, "PATCH", f"/tasks/{task}", {"due_at": value})
                    assert put.status_code == 200, put.text
            states = await _states(call, w.alice, at.id)
            assert states == {
                "Last milestone": ("on_track", None),
                "First milestone": ("late", "The date was 1 Jan, and 1 task is still open."),
                "Last task": (
                    "at_risk", "Far work is due on 31 Dec, after the milestone date."),
                "First task": ("on_track", None), "Both last": ("on_track", None),
                "Never": ("on_track", None),
                "Task never": (
                    "at_risk", "Far work is due on 31 Dec, after the milestone date.")}
            for name, m in made.items():
                one = await call(w.alice, "GET", f"/tasks/{m}")
                assert one.status_code == 200, one.text
                assert one.json()["rollup"]["state"]["code"] == states[name][0]


@_DB_GATE
class TestWhatTheReaderCannotSee:
    async def _hide(self, call: Any, w: Any, *tasks: str) -> None:
        """Put *tasks* in a closed space that BOB cannot open."""
        dark = await _place(call, w, closed=True)
        for task in tasks:
            _put(w, task, project_id=dark.id, root_project_id=dark.space)

    async def test_a_hidden_task_moves_the_state_and_gives_no_name(self, w, caplog):
        caplog.set_level(logging.DEBUG)
        async with _session(w) as call:
            at = await _place(call, w)
            made = {}
            for name, due, tasks in (
                ("Hidden only", "2027-02-10", {"Secret buyer": "2027-06-18", "a": None}),
                ("Both", "2027-02-10", {"Secret merger": "2027-07-19",
                                        "Payment test": "2027-02-18"}),
                ("Late", "2027-01-15", {"Secret audit": None, "b": None}),
                ("Only hidden work", None, {"Secret plan": None}),
            ):
                made[name] = await _make(call, w, at, name, due, tasks)
            closed, _ = await _make(call, w, at, "Marked", None, {"Secret rest": None})
            _put(w, closed, status_id=_status(w, at.space, "done"))
            secrets = {t: i for _m, ids in made.values() for t, i in ids.items() if "Secret" in t}
            rest = _all(w, "SELECT id FROM pm_tasks WHERE title = 'Secret rest'"
                           " AND parent_task_id = CAST(:p AS uuid)", p=closed)[0].id
            await self._hide(call, w, *secrets.values(), str(rest))
            caplog.clear()

            alice, bob = [await _states(call, u, at.id) for u in (w.alice, w.bob)]
            assert {k: v and v[0] for k, v in alice.items()} == {
                k: v and v[0] for k, v in bob.items()}
            assert alice["Hidden only"] == (
                "at_risk", "Secret buyer is due on 18 Jun, after the milestone date.")
            assert bob["Hidden only"] == (
                "at_risk", "Work that you cannot see is due after the milestone date.")
            # A visible task comes first, and the number still counts the hidden one.
            assert alice["Both"][1] == (
                "Secret merger is due on 19 Jul, after the milestone date. 1 more like it.")
            assert bob["Both"][1] == (
                "Payment test is due on 18 Feb, after the milestone date. 1 more like it.")
            assert alice["Late"] == bob["Late"] == (
                "late", "The date was 15 Jan, and 2 tasks are still open.")
            assert "Only hidden work" in bob and bob["Only hidden work"] is None
            assert bob["Marked"] == ("met", "Marked done with 1 task open.")

            answers = [json.dumps(await _plan(call, w.bob, at.id))]
            for mid, _ids in made.values():
                one = await call(w.bob, "GET", f"/tasks/{mid}")
                assert one.status_code == 200, one.text
                answers.append(one.text)
            for said in (*answers, caplog.text):
                assert "Secret" not in said and "Jun" not in said and "Jul" not in said
                assert "2027-06-18" not in said and "2027-07-19" not in said
                assert not [i for i in (*secrets.values(), str(rest)) if i in said]

    async def test_two_organizations_never_meet(self, w, monkeypatch):
        async with _session(w) as call:
            ours, theirs = await _place(call, w), await _place(call, w, who=w.eve)
            m, _ = await _make(call, w, ours, "Launch", "2027-01-15", {"Ours": None})
            await _make(call, w, theirs, "Launch", "2027-02-15", {"Theirs": None}, user=w.eve)
            assert (await _states(call, w.alice, ours.id))["Launch"][0] == "late"
            assert (await _states(call, w.eve, theirs.id))["Launch"][0] == "on_track"
            for path in (f"/nodes/{ours.id}/plan", f"/tasks/{m}", f"/nodes/{ours.id}/types"):
                assert (await call(w.eve, "GET", path)).status_code == 404, path
            # The word is of each organization.
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", w.org_a)
            for user, at, word in ((w.alice, ours, "Milestone"), (w.eve, theirs, "Epic")):
                rows = (await call(user, "GET", f"/nodes/{at.id}/types")).json()["rows"]
                assert {r["name"]: r["label"] for r in rows}["Epic"] == word


@_DB_GATE
class TestTheReads:
    async def test_the_task_read_gives_the_state_of_the_plan_read(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            m, ids = await _make(call, w, at, "M", "2027-01-15", {"a": None})
            [row] = (await _plan(call, w.alice, at.id))["milestones"]
            one = (await call(w.alice, "GET", f"/tasks/{m}")).json()
            assert row["state"] == one["rollup"]["state"] == {
                "code": "late", "word": "Late",
                "line": "The date was 15 Jan, and 1 task is still open."}
            assert "rollup" not in (await call(w.alice, "GET", f"/tasks/{ids['a']}")).json()
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", w.org_b)
            assert "state" not in (await call(w.alice, "GET", f"/tasks/{m}")).json()["rollup"]

    async def test_the_reads_are_two_for_any_number_of_milestones(self, w, monkeypatch):
        reads: list[int] = []
        real = rollup.milestone_states

        async def counted(db: Any, vis: Any, roots: list[str]) -> Any:
            class Counting:
                n = 0

                async def execute(self, *args: Any, **kwargs: Any) -> Any:
                    self.n += 1
                    return await db.execute(*args, **kwargs)

            spy = Counting()
            out = await real(spy, vis, roots)
            reads.append(spy.n)
            return out

        monkeypatch.setattr(plan_apply, "milestone_states", counted)
        async with _session(w) as call:
            at = await _place(call, w)
            await _plan(call, w.alice, at.id)
            await _make(call, w, at, "M0", None, {"a": None})
            await _plan(call, w.alice, at.id)
            for i in range(1, 5):
                await _make(call, w, at, f"M{i}", "2027-02-01", {"a": None, "b": "done"})
            assert len(await _states(call, w.alice, at.id)) == 5
        assert reads == [0, 2, 2]


@_DB_GATE
class TestTheWord:
    async def test_each_read_of_a_type_has_its_label(self, w, monkeypatch):
        async with _session(w) as call:
            at, far = await _place(call, w), await _place(call, w)
            made = await call(w.alice, "POST", f"/nodes/{at.id}/types",
                              {"name": "Initiative", "is_epic": True})
            assert (made.status_code, made.json()["label"]) == (201, "Initiative")
            _exec(w, "INSERT INTO pm_task_types (organization_id, name, is_system, is_epic)"
                     " VALUES (:o, 'Epic', true, true)", o=w.org_a)
            epic = _type(w, at.space, "Epic")
            task = await _add(call, w.alice, at.id, "Typed", type_id=epic)
            await _add(call, w.alice, at.id, "Own word", type_id=made.json()["id"])
            await _add(call, w.alice, at.id, "Plain")
            try:
                for flag, word in (("*", "Milestone"), ("", "Epic")):
                    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                    rows = (await call(w.alice, "GET", f"/nodes/{at.id}/types")).json()["rows"]
                    assert {r["name"]: r["label"] for r in rows} == {
                        "Bug": "Bug", "Epic": word, "Initiative": "Initiative", "Task": "Task"}
                    shared = (await call(w.alice, "GET", "/vocabulary")).json()["types"]
                    assert [(r["name"], r["label"]) for r in shared] == [("Epic", word)]
                    for body in ({"color": "blue"}, {}):
                        one = await call(w.alice, "PATCH", f"/types/{epic}", body)
                        assert (one.json()["name"], one.json()["label"]) == ("Epic", word)
                    listed = await call(
                        w.alice, "GET", f"/tasks?project_id={at.id}&compact=true")
                    assert {r["title"]: (r["type_name"], r["type_label"])
                            for r in listed.json()["rows"]} == {
                        "Typed": ("Epic", word), "Own word": ("Initiative", "Initiative"),
                        "Plain": (None, None)}
                    move = await call(w.alice, "POST", "/tasks/move/preview", {
                        "task_ids": [task], "destination_project_id": far.id})
                    [one] = move.json()["types"]
                    assert one["from"] == {"id": epic, "name": "Epic", "label": word}
                    base = f"/analytics/dataset?project_id={at.id}"
                    table = (await call(w.alice, "GET", f"{base}&columns=title,type")).json()
                    assert word in json.dumps(table["rows"])
                    groups = (await call(
                        w.alice, "GET", f"{base}&group_by=type&measure=count")).json()
                    assert word in json.dumps(groups)
                    other = {"Milestone", "Epic"} - {word}
                    assert not [o for o in other if o in json.dumps([table, groups])]
            finally:
                _exec(w, "DELETE FROM pm_task_types WHERE project_id IS NULL AND name = 'Epic'")
            # The store keeps the word that the code reads.
            assert _all(w, "SELECT name FROM pm_task_types WHERE id = CAST(:i AS uuid)",
                        i=epic)[0].name == "Epic"

    async def test_a_person_reads_each_refusal_in_the_word_of_the_flag(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            epic, bug = _type(w, at.space, "Epic"), _type(w, at.space, "Bug")
            goal_type = (await call(w.alice, "POST", f"/nodes/{at.id}/types",
                                    {"name": "Goal", "is_goal": True})).json()["id"]
            top = await _add(call, w.alice, at.id, "Top", type_id=epic)
            goal = await _add(call, w.alice, at.id, "Why", type_id=goal_type)
            await _add(call, w.alice, at.id, "Linked", type_id=epic, goal_task_id=goal)
            plain = await _add(call, w.alice, at.id, "Plain")
            below = await _add(call, w.alice, at.id, "Below", parent_task_id=plain)
            contract = {"outcome": "X", "acceptance": []}
            many = {"acceptance": [{"text": f"c{i}"} for i in range(8)]}

            def new(**more: Any) -> tuple[str, str, dict[str, Any]]:
                return ("POST", "/tasks", {"project_id": at.id, "title": "New", **more})

            put = f"/tasks/{top}/epic-contract"
            cases = [
                (*new(type_id=epic, parent_task_id=plain), 422, REFUSALS[core.EPIC_PARENT_DETAIL]),
                ("PATCH", f"/tasks/{below}", {"type_id": epic}, 422,
                 REFUSALS[core.EPIC_PARENT_DETAIL]),
                ("POST", f"/tasks/{top}/move", {"parent_task_id": plain}, 422,
                 REFUSALS[core.EPIC_PARENT_DETAIL]),
                (*new(type_id=bug, goal_task_id=goal), 422, GOAL),
                ("PATCH", f"/tasks/{goal}", {"type_id": bug}, 409, LINKS),
                (*new(epic_contract=contract), 422, REFUSALS[core.NOT_EPIC_DETAIL]),
                (*new(type_id=bug, epic_contract=contract), 422, REFUSALS[core.NOT_EPIC_DETAIL]),
                (*new(type_id=epic, epic_contract=many), 422, REFUSALS[ec.CHECK_COUNT_DETAIL]),
                ("PUT", f"/tasks/{plain}/epic-contract", {"epic_contract": contract}, 422,
                 REFUSALS[core.NOT_EPIC_DETAIL]),
                ("PUT", put, {"epic_contract": many}, 422, REFUSALS[ec.CHECK_COUNT_DETAIL]),
                ("PUT", put, {"epic_contract": {"outcome": "X"}}, 422,
                 REFUSALS[ec.ACCEPTANCE_REQUIRED_DETAIL]),
            ]
            initiative = (await call(w.alice, "POST", f"/nodes/{at.id}/types",
                                     {"name": "Initiative", "is_epic": True})).json()["id"]
            types = f"/nodes/{at.id}/types"
            cases += [
                ("POST", types, {"name": "New", "is_goal": True, "is_epic": True}, 422, BOTH),
                ("PATCH", f"/types/{goal_type}", {"is_epic": True}, 422, BOTH),
                ("PATCH", f"/types/{initiative}", {"is_goal": True}, 422, BOTH),
                ("PATCH", f"/types/{epic}", {"name": "Phase"}, 409, RENAME),
                ("PATCH", f"/types/{epic}", {"is_epic": False}, 409, STAYS),
                ("DELETE", f"/types/{epic}", None, 409, DELETE),
                ("GET", f"/plan/analysis?root_task_id={plain}", None, 422, CAP),
            ]
            monkeypatch.setattr(plan_analysis, "MAX_PLAN_TASKS", 1)
            off = [("GET", put, None, 404, REFUSALS[ec.CONTRACTS_OFF_DETAIL]),
                   (*new(type_id=epic, epic_contract=contract), 404,
                    REFUSALS[ec.CONTRACTS_OFF_DETAIL])]
            for flag, form in (("", 0), (w.org_b, 0), (w.org_a, 1)):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                for contracts, rows in (("*", cases), ("", off)):
                    monkeypatch.setattr(get_settings(), "epic_contract_orgs", contracts)
                    for method, path, body, status, texts in rows:
                        no = await call(w.alice, method, path, body)
                        assert (no.status_code, no.json()["detail"]) == (status, texts[form]), (
                            flag, method, path)

    async def test_a_claim_warns_in_the_word_of_the_flag(self, w, monkeypatch):
        async def skipped(*_a: Any, **_k: Any) -> dict[str, Any]:
            return {"task_id": str(uuid.uuid4()), "number": 7}

        monkeypatch.setattr(get_settings(), "my_work_plan_order_orgs", "*")
        monkeypatch.setattr(tasks, "skipped_slice", skipped)
        async with _session(w) as call:
            at = await _place(call, w)
            for flag, form in (("", 0), (w.org_b, 0), (w.org_a, 1)):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                top = await _add(call, w.alice, at.id, "Top")
                await _add(call, w.alice, at.id, "Below", parent_task_id=top)
                got = await call(w.alice, "POST", f"/tasks/{top}/claim", {})
                assert got.status_code == 200, got.text
                assert got.json()["warning"] == f"{OPEN[form]} {SKIP[form]}"

    async def test_the_filter_takes_the_word_and_the_stored_name(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            settings = get_settings()
            monkeypatch.setattr(settings, "projects_plan_view_orgs", "")
            # A team type that had the name before the flag came on.
            old = await call(w.alice, "POST", f"/nodes/{at.id}/types", {"name": "Milestone"})
            assert old.status_code == 201, old.text
            await _add(call, w.alice, at.id, "System", type_id=_type(w, at.space, "Epic"))
            await _add(call, w.alice, at.id, "Team", type_id=old.json()["id"])
            await _add(call, w.alice, at.id, "Bug", type_id=_type(w, at.space, "Bug"))
            await _add(call, w.alice, at.id, "None")

            async def found(name: str) -> list[str]:
                got = await call(w.alice, "GET", f"/tasks?project_id={at.id}&type_name={name}")
                assert got.status_code == 200, got.text
                return sorted(r["title"] for r in got.json()["rows"])

            for flag, both in (("", ["Team"]), (w.org_b, ["Team"]), (w.org_a, ["System", "Team"])):
                monkeypatch.setattr(settings, "projects_plan_view_orgs", flag)
                for name in ("Milestone", "milestone", "%20MILESTONE%20"):
                    assert await found(name) == both, (flag, name)
                assert await found("Epic") == await found("epic") == ["System"]
                assert await found("Bug") == ["Bug"]
                assert await found("Mile") == []

    async def test_no_second_type_takes_the_word(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            settings, types = get_settings(), f"/nodes/{at.id}/types"
            # The permission of a shared type is not the subject here.
            for gate in ("require_org_vocabulary_write", "require_org_vocabulary_edit"):
                monkeypatch.setattr(admin, gate, lambda *_a: None)
            monkeypatch.setattr(settings, "projects_plan_view_orgs", w.org_b)
            old = await call(w.alice, "POST", types, {"name": "Milestone"})
            assert old.status_code == 201, old.text
            old_id, bug = old.json()["id"], _type(w, at.space, "Bug")
            shared = str(uuid.uuid4())
            _exec(w, "INSERT INTO pm_task_types (id, organization_id, name)"
                     " VALUES (CAST(:i AS uuid), CAST(:o AS uuid), 'Shared one')",
                  i=shared, o=w.org_a)
            try:
                monkeypatch.setattr(settings, "projects_plan_view_orgs", w.org_a)
                for method, path, body in (
                    ("POST", types, {"name": "milestone"}),
                    ("POST", types, {"name": " Milestone "}),
                    ("POST", types, {"name": "milestone", "scope": "org"}),
                    ("PATCH", f"/types/{bug}", {"name": "milestone"}),
                    ("PATCH", f"/types/{shared}", {"name": "milestone"}),
                ):
                    no = await call(w.alice, method, path, body)
                    said = body["name"].strip()
                    assert (no.status_code, no.json()["detail"]) == (
                        409, f"'{said}' is the name of a built-in task type. Pick another name.",
                    ), (method, path, body)
                # The old one stays usable: a save, a task and a new name.
                kept = await call(w.alice, "PATCH", f"/types/{old_id}",
                                  {"name": "Milestone", "color": "blue"})
                assert (kept.status_code, kept.json()["color"]) == (200, "blue"), kept.text
                await _add(call, w.alice, at.id, "Still typed", type_id=old_id)
                moved = await call(w.alice, "PATCH", f"/types/{old_id}", {"name": "Phase"})
                assert (moved.status_code, moved.json()["name"]) == (200, "Phase"), moved.text
                back = await call(w.alice, "PATCH", f"/types/{old_id}", {"name": "Milestone"})
                assert back.status_code == 409, back.text
                assert (await call(w.alice, "POST", types, {"name": "Milestones"})
                        ).status_code == 201
                monkeypatch.setattr(settings, "projects_plan_view_orgs", "")
                back = await call(w.alice, "PATCH", f"/types/{old_id}", {"name": "Milestone"})
                assert back.status_code == 200, back.text
            finally:
                _exec(w, "DELETE FROM pm_task_types WHERE id = CAST(:i AS uuid)", i=shared)


def _words(w: Any, space: str) -> list[str]:
    """The stored names of the types of *space* that a person can read as an
    epic or as a milestone."""
    return sorted(r.name for r in _all(
        w, "SELECT name FROM pm_task_types WHERE project_id = CAST(:s AS uuid)"
           " AND lower(name) IN ('epic', 'milestone')", s=space))


def _typed(w: Any, project: str) -> dict[str, str | None]:
    """The stored type name of each task of *project*, by title."""
    return {r.title: r.name for r in _all(
        w, "SELECT t.title, ty.name FROM pm_tasks t"
           " LEFT JOIN pm_task_types ty ON ty.id = t.type_id"
           " WHERE t.project_id = CAST(:p AS uuid)", p=project)}


@_DB_GATE
class TestTheOtherReads:
    async def test_both_exports_hold_the_word(self, w, monkeypatch):
        from openpyxl import load_workbook

        async with _session(w) as call:
            at = await _place(call, w)
            team = (await call(w.alice, "POST", f"/nodes/{at.id}/types",
                               {"name": "Initiative", "is_epic": True})).json()["id"]
            await _add(call, w.alice, at.id, "System", type_id=_type(w, at.space, "Epic"))
            await _add(call, w.alice, at.id, "Team", type_id=team)
            await _add(call, w.alice, at.id, "Plain")
            for flag, word in (("", "Epic"), (w.org_b, "Epic"), (w.org_a, "Milestone")):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                query = f"?project_id={at.id}&shown_fields=type"
                got = await call(w.alice, "GET", f"/export/tasks.csv{query}")
                assert got.status_code == 200, got.text
                table = list(csv.reader(io.StringIO(got.content.decode("utf-8-sig"))))
                assert table[0][1:] == ["Title", "Type"]
                wanted = {"System": word, "Team": "Initiative", "Plain": ""}
                assert {r[1]: r[2] for r in table[1:]} == wanted
                got = await call(w.alice, "GET", f"/export/tasks.xlsx{query}")
                assert got.status_code == 200, got.text
                sheet = load_workbook(io.BytesIO(got.content)).active
                cells = [[c.value for c in row] for row in sheet.iter_rows()]
                assert {r[1]: r[2] or "" for r in cells[1:]} == wanted

    async def test_the_timeline_says_the_word_and_the_row_keeps_the_name(self, w, monkeypatch):
        async with _session(w) as call:
            at = await _place(call, w)
            epic, bug = _type(w, at.space, "Epic"), _type(w, at.space, "Bug")
            # A team's own type that a team named "Epic", in a space with no seed.
            far = await _place(call, w)
            _exec(w, "UPDATE pm_task_types SET is_system = false WHERE id = CAST(:i AS uuid)",
                  i=_type(w, far.space, "Epic"))
            own, far_bug = _type(w, far.space, "Epic"), _type(w, far.space, "Bug")
            stored = {}
            for flag in ("", w.org_a):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                task = await _add(call, w.alice, at.id, "Typed", type_id=bug)
                mine = await _add(call, w.alice, far.id, "Own", type_id=far_bug)
                for one, to in ((task, epic), (task, bug), (mine, own)):
                    put = await call(w.alice, "PATCH", f"/tasks/{one}", {"type_id": to})
                    assert put.status_code == 200, put.text
                stored[task] = mine

            async def read(task: str) -> list[tuple[Any, Any]]:
                got = await call(w.alice, "GET", f"/tasks/{task}/timeline?kind=events")
                assert got.status_code == 200, got.text
                return [(c["old_label"], c["new_label"]) for r in got.json()["rows"]
                        for c in (r.get("meta") or {}).get("changes") or []
                        if c.get("field") == "type_id"]

            # A row of each flag reads right with the flag on, and with it off again.
            for flag, word in ((w.org_a, "Milestone"), ("", "Epic"), (w.org_b, "Epic")):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                for task, mine in stored.items():
                    assert await read(task) == [(word, "Bug"), ("Bug", word)]
                    assert await read(mine) == [("Bug", "Epic")]
            for task in stored:
                kept = [r.meta for r in _all(
                    w, "SELECT meta FROM pm_activities WHERE task_id = CAST(:t AS uuid)"
                       " AND type = 'field_change'", t=task)]
                assert len(kept) == 2 and "Milestone" not in json.dumps(kept)

    async def test_a_template_makes_no_second_type_with_the_word(self, w, monkeypatch):
        from tests.unit.test_pm_templates_r8 import _payload, _store, _task

        monkeypatch.setattr(get_settings(), "projects_templates_orgs", "*")
        shape = _payload(
            tasks=[_task("Launch", [_task("Below", type="Milestone"), _task("Fix", type="Bug")],
                         type="Milestone"), _task("Old top", type="Epic")],
            types=[{"name": n, "icon": None, "color": None, "is_epic": n == "Epic",
                    "is_goal": False} for n in ("Milestone", "Epic", "Bug")])
        tid = _store(SimpleNamespace(admin_engine=w.eng), w.org_a, w.alice.email, f"T {uuid.uuid4().hex[:8]}", shape)

        async def apply(space: str) -> dict[str, Any]:
            made = await call(w.alice, "POST", f"/templates/{tid}/apply", {
                "idempotency_key": uuid.uuid4().hex, "parent_project_id": space})
            assert made.status_code == 201, made.text
            return made.json()

        async with _session(w) as call:
            for flag in ("", w.org_b):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                at = await _place(call, w)
                made = await apply(at.space)
                assert _words(w, at.space) == ["Epic", "Milestone"]
                assert (made["created"]["types"], made["types_left_out"]) == (1, 0)
                assert _typed(w, made["project"]["id"]) == {
                    "Launch": "Milestone", "Below": "Milestone", "Fix": "Bug", "Old top": "Epic"}
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", w.org_a)
            # The space above has a team type of that name, and it stays in use.
            again = await apply(at.space)
            assert (again["created"]["types"], again["types_left_out"]) == (0, 0)
            assert _typed(w, again["project"]["id"])["Below"] == "Milestone"
            new = await _place(call, w)
            made = await apply(new.space)
            assert _words(w, new.space) == ["Epic"]
            assert made["created"] == {**made["created"], "types": 0, "tasks": 4}
            assert made["types_left_out"] == 1
            assert _typed(w, made["project"]["id"]) == {
                "Launch": "Epic", "Below": None, "Fix": "Bug", "Old top": "Epic"}

    async def test_an_import_makes_no_second_type_with_the_word(self, w, monkeypatch, tmp_path):
        from gateway.db import tenant_session
        from gateway.routes.projects import import_writer, imports
        from gateway.routes.projects.core import resolve_visibility_for
        from gateway.routes.projects.importer import clickup
        from gateway.routes.projects.importer.plan import ImportMapping, Target, build_plan

        from tests.unit.test_projects_import_routes import FIXTURE

        monkeypatch.setenv(imports.IMPORT_DIR_ENV, str(tmp_path))
        table = list(csv.DictReader(io.StringIO(FIXTURE.read_text(encoding="utf-8-sig"))))

        async def run(space: str) -> dict[str, Any]:
            """What the plan and the apply routes do, for a file of three tasks."""
            tag = uuid.uuid4().hex[:8]
            rows = []
            for name, parent, kind in (("Launch", None, "Milestone"), ("Below", "Launch", "milestone"),
                                       ("Fix", "Launch", "Bug")):
                rows.append({**table[0], "Task ID": f"{tag}{name}", "Task Name": name,
                             "Task Type": kind, "Subtasks IDs": "null",
                             "Parent ID": f"{tag}{parent}" if parent else "null"})
            out = io.StringIO()
            sheet = csv.DictWriter(out, fieldnames=list(table[0]))
            sheet.writeheader()
            sheet.writerows(rows)
            raw = out.getvalue().encode("utf-8")
            mapping = ImportMapping(target=Target(kind="existing", project_id=space))
            bundle = clickup.parse([("tasks.csv", raw)])
            run_id, lease = str(uuid.uuid4()), str(uuid.uuid4())
            async with tenant_session(w.org_a) as db:
                vis = await resolve_visibility_for(db, w.alice.email)
                plan = build_plan(bundle, mapping, **await imports._facts(
                    db, bundle, mapping, vis, w.org_a))
                assert plan["ready"], plan["errors"]
                await db.execute(text(imports.INSERT_RUN_SQL), {
                    "id": run_id, "org": w.org_a, "who": w.alice.email, "source": "clickup",
                    "files": json.dumps(imports._store(w.org_a, run_id, [("tasks.csv", raw)])),
                    "mapping": mapping.model_dump_json(), "plan": json.dumps(plan, default=str)})
                assert (await db.execute(text(imports.START_SQL), {
                    "org": w.org_a, "id": run_id, "lease": lease})).fetchone()
            await import_writer.apply_run(w.org_a, run_id, lease)
            made = {r.title: r.name for r in _all(
                w, "SELECT t.title, ty.name FROM pm_tasks t"
                   " LEFT JOIN pm_task_types ty ON ty.id = t.type_id"
                   " WHERE t.root_project_id = CAST(:s AS uuid)"
                   " ORDER BY t.created_at", s=space)}
            report = _all(w, "SELECT report FROM pm_import_runs WHERE id = CAST(:i AS uuid)",
                          i=run_id)[0].report
            return {"types": made, "demoted": report["epic_demoted"]}

        async with _session(w) as call:
            for flag in ("", w.org_b):
                monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", flag)
                old = await _place(call, w)
                assert await run(old.space) == {"demoted": 0, "types": {
                    "Launch": "Milestone", "Below": "Milestone", "Fix": "Bug"}}
                assert _words(w, old.space) == ["Epic", "Milestone"]
            monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", w.org_a)
            new = await _place(call, w)
            assert await run(new.space) == {"demoted": 1, "types": {
                "Launch": "Epic", "Below": None, "Fix": "Bug"}}
            assert _words(w, new.space) == ["Epic"]
            # A space that has a team type of that name keeps it in use.
            _exec(w, "DELETE FROM pm_tasks WHERE root_project_id = CAST(:s AS uuid)", s=old.space)
            assert (await run(old.space))["types"]["Below"] == "Milestone"
