"""SW-121a (task 5037): the stand-in record and its routes.

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.8, "The rule" (rows 2
and 3, rules 2, 3 and 7), "The stand-in record", the routes of "The two
surfaces", "The flag" and the SW-121a row. The owner answered Q24a to Q24h with
each recommendation (answer ``8e5baab5``): the stand-in roles are ``owner`` and
``admin``, a new tenant table holds the record, a giver holds at most 5 active
records, and a stand-in who is the run's member gets 403 ``answer_own_run``.

The orchestrator added two points to the brief: the slice is dark behind its
own flag, ``AGENT_ANSWER_STAND_INS_ORGS``, which acts only where
``AGENT_ANSWER_ADDRESSEE_ORGS`` also names the org. And a question that the
asker marks ``giver_only`` (a flag flip, a production act, money or identity)
stays with the giver: a stand-in gets 403 ``answer_giver_only``.

The R8 tests run the real ``/projects`` router on the promoted catalog as the
NON-privileged app role, so FORCE RLS holds. The world is the one of
``test_agent_ask_for_r8.py``, plus the people of :func:`s`.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_answer_stand_ins_r8.py -v -rxs

**The mutations (R7).** Each one turns the named test red. ``R`` is
``routes/projects/agent_runs.py``, ``S`` is ``routes/projects/answer_stand_ins.py``
and ``F`` is ``routes/projects/filters.py``.

The four tests of rule 2:

* M1. The record is active: ``R`` drops ``revoked_at IS NULL`` from the read
  of the record. ``test_a_revoked_record_gets_403``.
* M2. The record is active: ``R`` drops the ``expires_at`` test.
  ``test_an_expired_record_gets_403``.
* M3. The session holds a stand-in role: ``R`` reads the role from the
  record, not from ``UserContext.roles``. ``test_a_lost_role_gets_403``.
* M4. The stand-in can open the task: ``R`` runs the stand-in arm before
  ``_load_visible_run``. ``test_a_stand_in_who_cannot_open_the_task_gets_404``.
* M5. The stand-in is not the run's member: ``R`` drops the member test.
  ``test_a_stand_in_who_is_the_run_member_gets_answer_own_run``.

And the rest:

* M6. Rule 3: ``R`` reads a record of any giver. ``test_no_chain``.
* M7. ``S`` takes ``giver`` from the body.
  ``test_an_admin_who_names_another_giver_writes_only_for_self``.
* M8. ``S`` drops the cap. ``test_the_sixth_active_record_gets_409``.
* M9. ``S`` lets a third person end a record.
  ``test_a_third_person_gets_404_on_the_delete``.
* M10. ``S`` drops the agent test. ``test_an_agent_connection_gets_403_on_each_write``.
* M11. ``S`` inserts a second row for an active pair.
  ``test_a_second_post_for_an_active_pair_gives_200``.
* M12. ``R`` ``_comment`` sends no bell to the addressee of a stand-in answer.
  ``test_each_stand_in_answer_writes_one_notification_for_the_addressee``.
* M13. ``S`` names the failed test in the 422.
  ``test_the_422_has_one_message_for_its_three_cases``.
* M14. ``F`` the stand-in reader ignores ``AGENT_ANSWER_STAND_INS_ORGS``.
  ``test_with_only_the_addressee_flag_the_routes_404_and_a_stand_in_is_refused``.
* M15. ``R`` the stand-in arm ignores ``content.giver_only``.
  ``test_a_giver_only_question_refuses_a_stand_in``.
* M16. Rule 7: ``R`` ``_refuse_a_taker`` drops the giver.
  ``test_the_addressee_withdraws_the_answer_of_a_stand_in``.
* M17. Rule 7: a replace by a stand-in who lost the right. Two places hold
  the refusal: ``R`` ``_refuse_a_taker`` (``replace=True`` runs
  ``answer_right``) and ``R`` ``_stamp_answer`` on the new answer. Only a
  mutation that removes BOTH turns ``test_a_replace_after_the_revoke_gets_403``
  red. ``TestTheTakerAlone`` pins ``_refuse_a_taker`` on its own.
* M18. The migration drops the trigger. ``test_the_trigger_refuses_a_changed_row``.
* M19. The migration drops the policy. ``test_a_record_of_another_organization_never_reads``.
* M20. ``R`` ``_ACTIVE_STAND_IN_SQL`` drops the membership test.
  ``test_a_stand_in_who_left_the_org_is_refused``.
* M21. ``R`` ``_stamp_answer`` stores ``stand_in`` when its own read of the
  record finds none. ``test_a_revoke_between_the_two_reads_gets_403``.
* M22. ``R`` ``_ACTIVE_STAND_IN_SQL`` reads past the tenant (no FORCE RLS).
  ``test_a_record_of_another_org_with_the_same_emails_gives_no_right``.

SW-121c (task 5039) adds one case: the chat tools of ``skill_projects/stand_ins.py``
run through the skill's own client against these routes.

* M23. ``add_answer_stand_in`` sends ``via`` ``settings``.
  ``test_the_chat_tool_writes_one_record_with_via_chat``.
"""

from __future__ import annotations

import contextlib
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.projects import agent_runs, filters
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit.test_agent_ask_for_r8 import (  # noqa: F401 — fixtures
    B_ADMIN,
    BLIND_ADMIN,
    LEAD,
    MEMBER,
    NAMED_ADMIN,
    OUTSIDER,
    _person,
    _role,
    world,
)
from tests.unit.test_agent_ask_for_r8 import w as ask_for_w  # noqa: F401 — a fixture
from tests.unit.test_agent_runs_r8 import (
    _act,
    _key,
    _principal,
    _seed_connection,
    _select,
    _session,
    _start,
    _status,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ROUTE = "/projects/answer-stand-ins"

#: A second admin of the org, for the chain and the body tests.
SECOND_ADMIN = "sw121a-admin2@askfor.test"
#: An admin who runs an agent of their own on the task (Q24h).
OWN_RUN_ADMIN = "sw121a-own@askfor.test"
#: Six admins, for the cap of 5 (Q24c).
CAP_ADMINS = tuple(f"sw121a-cap{n}@askfor.test" for n in range(1, 7))

ADDRESSEE_ONLY = "answer_addressee_only"
OWN_RUN = "answer_own_run"
GIVER_ONLY = "answer_giver_only"
REFUSED = "stand_in_refused"
CAP = "stand_in_cap"

#: The kinds of question that stay with the giver, as the asker marks them.
GIVER_ONLY_KINDS = ("flag_flip", "production", "money", "identity")


def _admin_engine(w: Any) -> Any:
    return w.p.admin_engine


@pytest.fixture
def s(ask_for_w, monkeypatch):  # noqa: F811 — a fixture
    """The world of AP-16, the answer field on, both flags of SW-121 and
    SW-121a on, and no stand-in record of the last test. The people of this
    file are made once for the module."""
    w = ask_for_w
    if getattr(w, "sw121a", None) is None:
        from tests.unit import _agent_board_r8 as b

        for who in (SECOND_ADMIN, OWN_RUN_ADMIN, *CAP_ADMINS):
            b.member(w.p, w.org, who)
            _role(w.p, w.org, who, "admin")
        w.second_admin = _person(SECOND_ADMIN, w.org, roles=("admin",))
        w.own_admin = _person(OWN_RUN_ADMIN, w.org, roles=("admin",))
        w.own_agent = _principal(OWN_RUN_ADMIN, w.org,
                                 agent_connection=_seed_connection(w.p, w.org, OWN_RUN_ADMIN))
        w.blind_admin = _person(BLIND_ADMIN, w.org, roles=("admin",))
        w.b_admin = _person(B_ADMIN, w.org_b, roles=("admin",))
        w.sw121a = True
    settings = get_settings()
    monkeypatch.setattr(settings, "agent_answer_change_enabled", True)
    monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "*")
    monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", "*")
    with _admin_engine(w).begin() as c:
        c.execute(text("DELETE FROM pm_answer_stand_ins"))
    return w


@pytest.fixture
def addressee_only(s, monkeypatch):
    """Only ``AGENT_ANSWER_ADDRESSEE_ORGS`` is on. The stand-in flag is off."""
    monkeypatch.setattr(get_settings(), "agent_answer_stand_ins_orgs", "")
    return s


# ═══════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════


async def _give(call: Any, by: Any, stand_in: str, **body: Any) -> Any:
    """*by* posts a record. *body* may hold a key that the route ignores."""
    return await call(by, "POST", ROUTE, {"stand_in": stand_in, **body})


async def _given(call: Any, by: Any, stand_in: str, **body: Any) -> str:
    sent = await _give(call, by, stand_in, **body)
    assert sent.status_code == 201, sent.text
    return sent.json()["id"]


async def _end(call: Any, who: Any, record: str) -> Any:
    return await call(who, "DELETE", f"{ROUTE}/{record}")


async def _ask(w: Any, call: Any, named: str, *, task: str | None = None,
               agent: Any = None, **extra: Any) -> tuple[str, str]:
    """A new run asks one question for *named*. Returns the run and the question."""
    agent = agent or w.agent
    run = await _start(w, call, user=agent, task=task or w.task)
    body = _select("Merge it?")
    body["for"] = named
    body.update(extra)
    asked = await _act(call, agent, run["id"], **body)
    assert asked.status_code == 201, asked.text
    return run["id"], asked.json()["activity"]["id"]


async def _send(call: Any, user: Any, run: str) -> Any:
    return await _act(call, user, run, type="prompt", selected=["pg"])


def _refused(sent: Any, code: str) -> dict[str, Any]:
    assert sent.status_code == 403, sent.text
    detail = sent.json()["detail"]
    assert detail["error"] == code, detail
    return detail


def _rows(w: Any, sql: str, **params: Any) -> list[Any]:
    with _admin_engine(w).connect() as c:
        return list(c.execute(text(sql), params))


def _records(w: Any) -> list[Any]:
    return _rows(w, "SELECT * FROM pm_answer_stand_ins ORDER BY created_at")


def _insert(w: Any, giver: str, stand_in: str, *, org: str | None = None,
            ended: bool = False) -> str:
    """A record written as the owner of the table. *ended* writes one whose end
    date passed."""
    when = ("now() - interval '2 days'", "now() - interval '1 day'") if ended else ("now()", "NULL")
    with _admin_engine(w).begin() as c:
        return str(c.execute(text(
            "INSERT INTO pm_answer_stand_ins (organization_id, giver, stand_in,"
            " created_at, created_via, expires_at)"
            f" VALUES (CAST(:o AS uuid), :g, :s, {when[0]}, 'settings', {when[1]})"
            " RETURNING id"), {"o": org or w.org, "g": giver, "s": stand_in}).scalar())


def _content(w: Any, activity: str) -> dict[str, Any]:
    (row,) = _rows(w, "SELECT content FROM pm_agent_run_activities WHERE id = CAST(:a AS uuid)",
                   a=activity)
    return dict(row[0])


# ═══════════════════════════════════════════════════════════════════════════
# Hermetic: the flag, the roles and the body
# ═══════════════════════════════════════════════════════════════════════════


class TestTheFlagAndTheNames:

    def test_the_stand_in_flag_needs_the_addressee_flag(self, monkeypatch) -> None:
        settings = get_settings()
        monkeypatch.setattr(settings, "agent_questions_orgs", "*")
        monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", "*")
        monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "")
        assert not filters.answer_stand_ins_on("org-1")
        monkeypatch.setattr(settings, "agent_answer_addressee_orgs", "org-1")
        assert filters.answer_stand_ins_on("org-1")
        assert not filters.answer_stand_ins_on("org-2")
        assert not filters.answer_stand_ins_on(None)
        monkeypatch.setattr(settings, "agent_answer_stand_ins_orgs", "")
        assert not filters.answer_stand_ins_on("org-1")

    def test_the_stand_in_roles_are_owner_and_admin(self) -> None:
        """Q24a."""
        assert frozenset({"owner", "admin"}) == agent_runs.STAND_IN_ROLES

    def test_a_question_takes_giver_only_and_no_stamp_key(self) -> None:
        fields = set(agent_runs.ActivityIn.model_fields)
        assert "giver_only" in fields
        for key in ("on_behalf_of", "stand_in_id", "answered_as"):
            assert key not in fields, key
        assert set(agent_runs.GIVER_ONLY_KINDS) == set(GIVER_ONLY_KINDS)


# ═══════════════════════════════════════════════════════════════════════════
# R8: the routes
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
async def test_a_giver_creates_lists_and_revokes(s) -> None:
    async with _session(s.p) as call:
        sent = await _give(call, s.lead, NAMED_ADMIN.upper(), via="card")
        assert sent.status_code == 201, sent.text
        record = sent.json()["id"]
        mine = await call(s.lead, "GET", ROUTE)
        theirs = await call(s.named_admin, "GET", ROUTE)
        ended = await _end(call, s.lead, record)
        after = await call(s.lead, "GET", ROUTE)
    assert sent.json()["stand_in"] == NAMED_ADMIN and sent.json()["giver"] == LEAD
    assert mine.status_code == 200, mine.text
    (row,) = mine.json()["mine"]
    assert row["id"] == record and row["stand_in"] == NAMED_ADMIN
    assert row["holds_role"] is True and row["expires_at"] is None
    assert row["created_via"] == "card" and row["display_name"]
    assert mine.json()["for_others"] == []
    assert [r["id"] for r in theirs.json()["for_others"]] == [record]
    assert ended.status_code == 200, ended.text
    assert after.json()["mine"] == []
    (stored,) = _records(s)
    assert stored.revoked_at is not None and stored.revoked_by == LEAD


@_DB_GATE
async def test_the_candidates_are_the_admins_without_the_caller(s) -> None:
    async with _session(s.p) as call:
        got = await call(s.named_admin, "GET", f"{ROUTE}/candidates")
    assert got.status_code == 200, got.text
    emails = {r["email"] for r in got.json()["rows"]}
    assert SECOND_ADMIN in emails and BLIND_ADMIN in emails
    assert NAMED_ADMIN not in emails and OUTSIDER not in emails
    assert LEAD not in emails and B_ADMIN not in emails


@_DB_GATE
async def test_the_422_has_one_message_for_its_three_cases(s) -> None:
    """A member with no role, the giver themself and a person of another
    organization each get the same 422."""
    async with _session(s.p) as call:
        no_role = await _give(call, s.lead, OUTSIDER)
        self_ = await _give(call, s.lead, LEAD)
        outside = await _give(call, s.lead, B_ADMIN)
    bodies = [r.json()["detail"] for r in (no_role, self_, outside)]
    for sent in (no_role, self_, outside):
        assert sent.status_code == 422, sent.text
    assert bodies[0]["error"] == REFUSED
    assert bodies[0] == bodies[1] == bodies[2]
    assert _records(s) == []


@_DB_GATE
async def test_an_admin_who_names_another_giver_writes_only_for_self(s) -> None:
    async with _session(s.p) as call:
        sent = await _give(call, s.named_admin, SECOND_ADMIN, giver=LEAD)
    assert sent.status_code == 201, sent.text
    (stored,) = _records(s)
    assert (stored.giver, stored.stand_in) == (NAMED_ADMIN, SECOND_ADMIN)


@_DB_GATE
async def test_the_sixth_active_record_gets_409(s) -> None:
    async with _session(s.p) as call:
        for who in CAP_ADMINS[:5]:
            await _given(call, s.lead, who)
        sixth = await _give(call, s.lead, CAP_ADMINS[5])
    assert sixth.status_code == 409, sixth.text
    assert sixth.json()["detail"]["error"] == CAP
    assert len(_records(s)) == 5


@_DB_GATE
async def test_a_stand_in_ends_their_own_record_with_200(s) -> None:
    async with _session(s.p) as call:
        record = await _given(call, s.lead, NAMED_ADMIN)
        ended = await _end(call, s.named_admin, record)
        again = await _end(call, s.named_admin, record)
    assert ended.status_code == 200, ended.text
    assert again.status_code == 200, again.text
    (stored,) = _records(s)
    assert stored.revoked_by == NAMED_ADMIN


@_DB_GATE
async def test_a_third_person_gets_404_on_the_delete(s) -> None:
    async with _session(s.p) as call:
        record = await _given(call, s.lead, NAMED_ADMIN)
        third = await _end(call, s.second_admin, record)
    assert third.status_code == 404, third.text
    (stored,) = _records(s)
    assert stored.revoked_at is None


@_DB_GATE
async def test_an_agent_connection_gets_403_on_each_write(s) -> None:
    async with _session(s.p) as call:
        record = await _given(call, s.member, NAMED_ADMIN)
        create = await _give(call, s.agent, SECOND_ADMIN)
        delete = await _end(call, s.agent, record)
    assert create.status_code == 403, create.text
    assert delete.status_code == 403, delete.text
    (stored,) = _records(s)
    assert stored.revoked_at is None


@_DB_GATE
async def test_an_agent_connection_gets_403_on_each_read(s) -> None:
    async with _session(s.p) as call:
        listed = await call(s.agent, "GET", ROUTE)
        picks = await call(s.agent, "GET", f"{ROUTE}/candidates")
    assert listed.status_code == 403, listed.text
    assert picks.status_code == 403, picks.text


@_DB_GATE
async def test_a_second_post_for_an_active_pair_gives_200(s) -> None:
    async with _session(s.p) as call:
        first = await _give(call, s.lead, NAMED_ADMIN)
        second = await _give(call, s.lead, NAMED_ADMIN)
    assert first.status_code == 201, first.text
    assert second.status_code == 200, second.text
    assert second.json()["id"] == first.json()["id"]
    assert len(_records(s)) == 1


@_DB_GATE
async def test_a_post_after_the_end_date_writes_a_new_record(s) -> None:
    """The unique index holds one row with no ``revoked_at`` for a pair. A
    record whose end date passed is not active, so a new POST ends it and
    writes a new one."""
    old = _insert(s, LEAD, NAMED_ADMIN, ended=True)
    async with _session(s.p) as call:
        sent = await _give(call, s.lead, NAMED_ADMIN)
    assert sent.status_code == 201, sent.text
    assert sent.json()["id"] != old
    stored = {str(r.id): r for r in _records(s)}
    assert stored[old].revoked_at is not None
    assert stored[sent.json()["id"]].revoked_at is None


@_DB_GATE
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "SW-121a task 5037: pm_notifications needs a task (task_id NOT NULL, the kind"
    " CHECK, the org trigger of 161). A record has no task. A decision is open."))
async def test_a_create_and_a_revoke_each_write_one_notification(s) -> None:
    async with _session(s.p) as call:
        record = await _given(call, s.lead, NAMED_ADMIN)
        created = _rows(s, "SELECT count(*) FROM pm_notifications WHERE recipient = :r",
                        r=NAMED_ADMIN)[0][0]
        await _end(call, s.named_admin, record)
        revoked = _rows(s, "SELECT count(*) FROM pm_notifications WHERE recipient = :r",
                        r=LEAD)[0][0]
    assert (created, revoked) == (1, 1)


# ═══════════════════════════════════════════════════════════════════════════
# R8: the table
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
def test_the_table_has_force_rls_and_the_app_role_cannot_bypass_it(s, app_engine) -> None:  # noqa: F811
    with _admin_engine(s).connect() as c:
        rel = c.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
            " WHERE oid = to_regclass('pm_answer_stand_ins')")).one()
    assert tuple(rel) == (True, True)
    with app_engine.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
    assert tuple(role) == (False, False)


@_DB_GATE
async def test_a_record_of_another_organization_never_reads(s, app_engine) -> None:  # noqa: F811
    other = _insert(s, B_ADMIN, "sw121a-b2@askfor.test", org=s.org_b)
    mine = _insert(s, LEAD, NAMED_ADMIN)
    async with _session(s.p) as call:
        listed = await call(s.named_admin, "GET", ROUTE)
        ended = await _end(call, s.named_admin, other)
    with app_engine.begin() as c:
        unbound = c.execute(text("SELECT count(*) FROM pm_answer_stand_ins")).scalar()
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": s.org})
        seen = [str(r[0]) for r in c.execute(text("SELECT id FROM pm_answer_stand_ins"))]
    assert listed.status_code == 200, listed.text
    assert [r["id"] for r in listed.json()["for_others"]] == [mine]
    assert ended.status_code == 404, ended.text
    assert unbound == 0
    assert seen == [mine]


@_DB_GATE
def test_the_trigger_refuses_a_changed_row(s, app_engine) -> None:  # noqa: F811
    record = _insert(s, LEAD, NAMED_ADMIN)

    def write(sql: str) -> None:
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": s.org})
            c.execute(text(sql), {"id": record})

    for sql in (
        "UPDATE pm_answer_stand_ins SET stand_in = 'x@askfor.test' WHERE id = CAST(:id AS uuid)",
        "UPDATE pm_answer_stand_ins SET expires_at = now() + interval '1 day'"
        " WHERE id = CAST(:id AS uuid)",
        "UPDATE pm_answer_stand_ins SET giver = 'x@askfor.test' WHERE id = CAST(:id AS uuid)",
    ):
        with pytest.raises(DBAPIError):
            write(sql)
    write("UPDATE pm_answer_stand_ins SET revoked_at = now(), revoked_by = 'ap16-lead@askfor.test'"
          " WHERE id = CAST(:id AS uuid)")
    with pytest.raises(DBAPIError):
        write("UPDATE pm_answer_stand_ins SET revoked_at = now(), revoked_by = 'x@askfor.test'"
              " WHERE id = CAST(:id AS uuid)")
    write("DELETE FROM pm_answer_stand_ins WHERE id = CAST(:id AS uuid)")
    assert _records(s) == []


# ═══════════════════════════════════════════════════════════════════════════
# R8: the stand-in answers (rule 2, rule 3, rule 7)
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
async def test_a_stand_in_answers_and_the_row_holds_both_identities(s) -> None:
    async with _session(s.p) as call:
        record = await _given(call, s.lead, NAMED_ADMIN)
        run, q = await _ask(s, call, LEAD)
        before = await call(s.named_admin, "GET", f"/projects/agent-runs/{run}")
        sent = await _send(call, s.named_admin, run)
        got = await call(s.agent, "GET", f"/projects/agent-runs/{run}")
    assert before.json()["run"]["can_answer"] is True
    assert sent.status_code == 201, sent.text
    activity = sent.json()["activity"]
    assert activity["in_reply_to"] == q and activity["steers"] is True
    stored = _content(s, activity["id"])
    assert stored["answered_as"] == "stand_in" and stored["rule_bound"] is True
    assert stored["on_behalf_of"] == LEAD and stored["stand_in_id"] == record
    (actor,) = _rows(s, "SELECT actor FROM pm_agent_run_activities WHERE id = CAST(:a AS uuid)",
                     a=activity["id"])
    assert actor[0] == NAMED_ADMIN
    answer = got.json()["run"]["answer"]
    assert answer is not None and answer["id"] == activity["id"], answer
    assert (answer["by"], answer["answered_as"], answer["on_behalf_of"], answer["steers"]) == (
        NAMED_ADMIN, "stand_in", LEAD, True)
    # The timeline comment has the stand-in as its author, and names the addressee.
    (comment,) = _rows(s, "SELECT p.created_by, p.body FROM pm_activities p JOIN"
                       " pm_agent_run_activities a ON a.pm_activity_id = p.id"
                       " WHERE a.id = CAST(:a AS uuid)", a=activity["id"])
    assert comment[0] == NAMED_ADMIN and LEAD in comment[1]


@_DB_GATE
async def test_a_body_with_a_stand_in_key_changes_no_stamp(s) -> None:
    async with _session(s.p) as call:
        await _given(call, s.lead, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        sent = await _act(call, s.lead, run, type="prompt", selected=["pg"],
                          on_behalf_of=NAMED_ADMIN, stand_in_id=_key())
    assert sent.status_code == 422, sent.text


@_DB_GATE
async def test_each_stand_in_answer_writes_one_notification_for_the_addressee(s) -> None:
    async with _session(s.p) as call:
        await _given(call, s.lead, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
    assert sent.status_code == 201, sent.text
    rows = _rows(s, "SELECT n.kind FROM pm_notifications n JOIN pm_agent_run_activities a"
                 " ON a.pm_activity_id = n.activity_id"
                 " WHERE a.id = CAST(:a AS uuid) AND n.recipient = :r",
                 a=sent.json()["activity"]["id"], r=LEAD)
    assert len(rows) == 1, rows


@_DB_GATE
async def test_a_revoked_record_gets_403(s) -> None:
    """Rule 2, test 1: the record is active."""
    async with _session(s.p) as call:
        record = await _given(call, s.lead, NAMED_ADMIN)
        assert (await _end(call, s.lead, record)).status_code == 200
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
        status, _state = await _status(call, s.agent, run)
    detail = _refused(sent, ADDRESSEE_ONLY)
    assert NAMED_ADMIN not in detail["message"]
    assert status == "awaiting"


@_DB_GATE
async def test_an_expired_record_gets_403(s) -> None:
    """Rule 2, test 1: the end date passed."""
    _insert(s, LEAD, NAMED_ADMIN, ended=True)
    async with _session(s.p) as call:
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
    _refused(sent, ADDRESSEE_ONLY)


@_DB_GATE
async def test_a_lost_role_gets_403(s) -> None:
    """Rule 2, test 2: the session holds a stand-in role. The record stays."""
    async with _session(s.p) as call:
        await _given(call, s.lead, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        no_role = _person(NAMED_ADMIN, s.org)
        sent = await _send(call, no_role, run)
        manager = _person(NAMED_ADMIN, s.org, roles=("manager",))
        as_manager = await _send(call, manager, run)
    _refused(sent, ADDRESSEE_ONLY)
    _refused(as_manager, ADDRESSEE_ONLY)


@_DB_GATE
async def test_a_stand_in_who_cannot_open_the_task_gets_404(s) -> None:
    """Rule 2, test 3. The question is on a task that only the run's member
    sees, and it names the member. The member's stand-in cannot open it."""
    async with _session(s.p) as call:
        await _given(call, s.member, BLIND_ADMIN)
        run, _q = await _ask(s, call, MEMBER, task=s.task_hidden)
        sent = await _send(call, s.blind_admin, run)
        status, _state = await _status(call, s.agent, run)
    assert sent.status_code == 404, sent.text
    assert status == "awaiting"


@_DB_GATE
async def test_a_stand_in_who_is_the_run_member_gets_answer_own_run(s) -> None:
    """Rule 2, test 4 (Q24h)."""
    async with _session(s.p) as call:
        await _given(call, s.lead, OWN_RUN_ADMIN)
        run, _q = await _ask(s, call, LEAD, agent=s.own_agent)
        sent = await _send(call, s.own_admin, run)
        status, _state = await _status(call, s.own_agent, run)
    _refused(sent, OWN_RUN)
    assert status == "awaiting"


@_DB_GATE
async def test_a_stand_in_who_left_the_org_is_refused(s) -> None:
    """Rule 2: the stand-in must still be an active member. The record stays
    active, and the session still says admin.

    On the route the answer never reaches the rule: the visibility of the
    task needs an active member (``core._MY_ORGANIZATION_SQL``), so the route
    gives 404 and the run stays ``awaiting``. The rule itself is pinned by a
    call of ``answer_right`` under the same tenant, past the visibility: it
    gives no right, and the refusal is 403 ``answer_addressee_only``. M20
    turns the second half red."""
    from gateway.db import tenant_session

    def status(value: str) -> None:
        with _admin_engine(s).begin() as c:
            c.execute(text("UPDATE app_user SET status = :v WHERE email = :e"),
                      {"v": value, "e": SECOND_ADMIN})

    status("active")
    try:
        async with _session(s.p) as call:
            await _given(call, s.lead, SECOND_ADMIN)
            run, _q = await _ask(s, call, LEAD)
            status("removed")
            sent = await _send(call, s.second_admin, run)
            state, _state = await _status(call, s.agent, run)
            async with tenant_session(s.org) as db:
                row = await agent_runs._load_run(db, run)
                question = await agent_runs._newest_open_question(db, run)
                right = await agent_runs.answer_right(db, row, question, s.second_admin)
                refusal = await agent_runs._answer_refusal(db, row, question, s.second_admin)
    finally:
        status("active")
    assert sent.status_code in (403, 404), sent.text
    assert state == "awaiting"
    assert right is None
    assert refusal.status_code == 403 and refusal.detail["error"] == ADDRESSEE_ONLY
    (stored,) = _records(s)
    assert stored.revoked_at is None


@_DB_GATE
async def test_a_record_of_another_org_with_the_same_emails_gives_no_right(s) -> None:
    """Org B holds a record for the same giver and stand-in. Org A holds
    none, so the stand-in has no right in org A."""
    _insert(s, LEAD, NAMED_ADMIN, org=s.org_b)
    async with _session(s.p) as call:
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
    _refused(sent, ADDRESSEE_ONLY)


@_DB_GATE
async def test_a_revoke_between_the_two_reads_gets_403(s, monkeypatch) -> None:
    """The route reads the record in ``answer_right`` and again in the stamp.
    A revoke that commits between the two reads gives the 403 of a revoked
    record, and no answer is stored as ``stand_in`` without a record. The
    revoke runs after the second ``answer_right`` (the first is the write
    rule, the second is the stamp)."""
    real = agent_runs.answer_right
    seen = {"calls": 0}

    async def racing(db: Any, run: Any, question: Any, user: Any) -> Any:
        right = await real(db, run, question, user)
        seen["calls"] += 1
        if seen["calls"] == 2 and right == "stand_in":
            with _admin_engine(s).begin() as c:
                c.execute(text("UPDATE pm_answer_stand_ins SET revoked_at = now(),"
                               " revoked_by = :g WHERE revoked_at IS NULL"
                               " AND giver = :g AND stand_in = :si"),
                          {"g": LEAD, "si": NAMED_ADMIN})
        return right

    async with _session(s.p) as call:
        await _given(call, s.lead, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        monkeypatch.setattr(agent_runs, "answer_right", racing)
        sent = await _send(call, s.named_admin, run)
    assert seen["calls"] >= 2
    _refused(sent, ADDRESSEE_ONLY)
    stamped = _rows(s, "SELECT count(*) FROM pm_agent_run_activities"
                    " WHERE content ->> 'answered_as' = 'stand_in'")
    assert stamped[0][0] == 0


@_DB_GATE
async def test_no_chain(s) -> None:
    """Rule 3. The addressee gave SECOND_ADMIN a record, and SECOND_ADMIN gave
    NAMED_ADMIN one. NAMED_ADMIN has no right on the addressee's question."""
    async with _session(s.p) as call:
        await _given(call, s.lead, SECOND_ADMIN)
        await _given(call, s.second_admin, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
    _refused(sent, ADDRESSEE_ONLY)


@_DB_GATE
@pytest.mark.parametrize("kind", GIVER_ONLY_KINDS)
async def test_a_giver_only_question_refuses_a_stand_in(s, kind: str) -> None:
    """The orchestrator reading of Q24c: a flag flip, a production act, money
    and identity stay with the giver, also for a stand-in. The addressee still
    answers with 201."""
    async with _session(s.p) as call:
        await _given(call, s.lead, NAMED_ADMIN)
        run, q = await _ask(s, call, LEAD, giver_only=kind)
        read = await call(s.named_admin, "GET", f"/projects/agent-runs/{run}")
        sent = await _send(call, s.named_admin, run)
        theirs = await _send(call, s.lead, run)
    assert read.json()["run"]["can_answer"] is False
    _refused(sent, GIVER_ONLY)
    assert theirs.status_code == 201, theirs.text
    assert theirs.json()["activity"]["in_reply_to"] == q
    assert _content(s, theirs.json()["activity"]["id"])["answered_as"] == "addressee"


@_DB_GATE
async def test_giver_only_needs_for_and_a_known_kind(s) -> None:
    async with _session(s.p) as call:
        run = await _start(s, call, user=s.agent, task=s.task)
        plain = await _act(call, s.agent, run["id"], **_select("Merge?"), giver_only="money")
        odd = await _act(call, s.agent, run["id"], **_select("Merge?"), giver_only="weather",
                         **{"for": LEAD})
    assert plain.status_code == 422, plain.text
    assert odd.status_code == 422, odd.text


@_DB_GATE
async def test_the_addressee_withdraws_the_answer_of_a_stand_in(s) -> None:
    """Rule 7."""
    async with _session(s.p) as call:
        await _given(call, s.lead, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
        answer = sent.json()["activity"]["id"]
        by_member = await call(s.member, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                               {"answer_id": answer, "idempotency_key": _key()})
        by_giver = await call(s.lead, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                              {"answer_id": answer, "idempotency_key": _key()})
    _refused(by_member, ADDRESSEE_ONLY)
    assert by_giver.status_code == 200, by_giver.text
    assert by_giver.json()["withdrawn"] is True


@_DB_GATE
async def test_a_stand_in_withdraws_their_own_answer(s) -> None:
    async with _session(s.p) as call:
        await _given(call, s.lead, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
        took = await call(s.named_admin, "POST", f"/projects/agent-runs/{run}/answer/withdraw",
                          {"answer_id": sent.json()["activity"]["id"], "idempotency_key": _key()})
    assert took.status_code == 200, took.text


@_DB_GATE
async def test_a_replace_after_the_revoke_gets_403(s) -> None:
    """Rule 7. A replace runs ``answer_right`` again. The old answer stays."""
    async with _session(s.p) as call:
        record = await _given(call, s.lead, NAMED_ADMIN)
        run, _q = await _ask(s, call, LEAD)
        sent = await _send(call, s.named_admin, run)
        answer = sent.json()["activity"]["id"]
        assert (await _end(call, s.lead, record)).status_code == 200
        again = await call(s.named_admin, "POST", f"/projects/agent-runs/{run}/answer/replace",
                           {"answer_id": answer, "selected": ["my"], "idempotency_key": _key()})
        got = await call(s.agent, "GET", f"/projects/agent-runs/{run}")
    _refused(again, ADDRESSEE_ONLY)
    assert got.json()["run"]["answer"]["id"] == answer


class TestTheTakerAlone:
    """Hermetic. ``_refuse_a_taker`` refuses a replace by a stand-in who lost
    the right, on its own, before the stamp of the new answer runs (M17)."""

    async def test_a_replace_by_a_stand_in_who_lost_the_right(self, monkeypatch) -> None:
        from types import SimpleNamespace

        from fastapi import HTTPException

        row = SimpleNamespace(question_id="q1", addressed=True, bound=True,
                              taker=NAMED_ADMIN, giver=LEAD)
        question = SimpleNamespace(id="q1", content={"for": LEAD}, addressee=LEAD)

        class _Result:
            def __init__(self, value: Any) -> None:
                self.value = value

            def fetchone(self) -> Any:
                return self.value

        class _Db:
            def __init__(self) -> None:
                self.calls = 0

            async def execute(self, *_: Any, **__: Any) -> _Result:
                self.calls += 1
                return _Result(row if self.calls == 1 else question)

        async def no_right(*_: Any) -> None:
            return None

        async def refusal(*_: Any) -> HTTPException:
            return HTTPException(status_code=403, detail={"error": ADDRESSEE_ONLY})

        monkeypatch.setattr(agent_runs, "answer_right", no_right)
        monkeypatch.setattr(agent_runs, "_answer_refusal", refusal)
        run = SimpleNamespace(id="r1", member_email=MEMBER)
        user = _person(NAMED_ADMIN, "org-1", roles=("admin",))
        with pytest.raises(HTTPException) as caught:
            await agent_runs._refuse_a_taker(_Db(), run, user, "a1", replace=True)
        assert caught.value.status_code == 403
        # A withdraw by the same stand-in passes the taker test.
        await agent_runs._refuse_a_taker(_Db(), run, user, "a1", replace=False)


# ═══════════════════════════════════════════════════════════════════════════
# R8: only the addressee flag
# ═══════════════════════════════════════════════════════════════════════════


@_DB_GATE
async def test_with_only_the_addressee_flag_the_routes_404_and_a_stand_in_is_refused(
        addressee_only) -> None:
    s = addressee_only
    record = _insert(s, LEAD, NAMED_ADMIN)
    async with _session(s.p) as call:
        listed = await call(s.lead, "GET", ROUTE)
        picks = await call(s.lead, "GET", f"{ROUTE}/candidates")
        create = await _give(call, s.lead, SECOND_ADMIN)
        delete = await _end(call, s.lead, record)
        run, _q = await _ask(s, call, LEAD, giver_only="money")
        sent = await _send(call, s.named_admin, run)
    for got in (listed, picks, create, delete):
        assert got.status_code == 404, got.text
    _refused(sent, ADDRESSEE_ONLY)
    (stored,) = _records(s)
    assert stored.revoked_at is None


# ═══════════════════════════════════════════════════════════════════════════
# R8: the chat tools (SW-121c, task 5039)
# ═══════════════════════════════════════════════════════════════════════════


@contextlib.asynccontextmanager
async def _chat_as(p: Any, user: Any, monkeypatch: Any):
    """The member in the chat: each call of a ``skill_projects`` tool goes
    through the skill's own client to the real ``/projects`` router, as
    *user*, on the app role under FORCE RLS."""
    import skill_projects.client as client
    from acb_common.db import clear_tenant, release_tenant

    from tests.unit._tenant_ladder import tenant_engine_scope
    from tests.unit.test_agent_runs_r8 import _app

    app = _app({"chat": user})
    real = httpx.AsyncClient
    monkeypatch.setattr(client, "httpx", SimpleNamespace(
        AsyncClient=lambda **kw: real(transport=httpx.ASGITransport(app=app),
                                      headers={"x-test-as": "chat"}, **kw),
        TransportError=httpx.TransportError, Response=httpx.Response))
    monkeypatch.setattr(client, "gateway_url", lambda: "http://projects.test")
    monkeypatch.setattr(client, "current_user_email", lambda: user.email)
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            yield
    finally:
        release_tenant(scope)


@_DB_GATE
async def test_the_chat_tool_writes_one_record_with_via_chat(s, monkeypatch) -> None:
    """SW-121c "Done when": the member asks the chat to let an admin answer.
    One card shows. Approve writes one record with ``via`` ``chat``, and the
    session names the giver. Decline writes nothing. A run with no person
    present writes nothing. The remove tool then ends the record.

    Mutation: ``stand_ins.add_answer_stand_in`` sends ``via`` ``settings`` ->
    red. Mutation: it drops the ``no_person_present()`` check -> red, because
    the stub card approves."""
    from acb_common.no_person import no_person_scope
    from skill_projects import stand_ins

    from tests.unit._projects_agent_fakes import approve, deny

    declined = deny(monkeypatch)
    async with _chat_as(s.p, s.lead, monkeypatch):
        await stand_ins.add_answer_stand_in(NAMED_ADMIN)
    assert len(declined) == 1 and _records(s) == []

    asked = approve(monkeypatch)
    with no_person_scope():
        async with _chat_as(s.p, s.lead, monkeypatch):
            nobody = await stand_ins.add_answer_stand_in(NAMED_ADMIN)
    assert nobody.startswith("Refused:") and asked == [] and _records(s) == []

    async with _chat_as(s.p, s.lead, monkeypatch):
        said = await stand_ins.add_answer_stand_in(NAMED_ADMIN)
        listed = await stand_ins.answer_stand_ins()
    assert len(asked) == 1, said
    assert "can then answer agent questions that are addressed to you" in asked[0]["context"]
    (row,) = _records(s)
    assert (row.giver, row.stand_in, row.created_via) == (LEAD, NAMED_ADMIN, "chat")
    assert row.organization_id is not None and str(row.organization_id) == str(s.org)
    assert row.revoked_at is None and row.expires_at is None
    assert f"record_id: {row.id}" in said and f"record_id: {row.id}" in listed

    async with _chat_as(s.p, s.lead, monkeypatch):
        ended = await stand_ins.remove_answer_stand_in(record_id=str(row.id))
    assert ended.startswith("Ended."), ended
    (row,) = _records(s)
    assert row.revoked_at is not None and row.revoked_by == LEAD
