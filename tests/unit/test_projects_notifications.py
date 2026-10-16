"""WS-27j — notifications and @mentions.

Spec: `project-docs/specs/project_management_app.md` §11.2 item 2.

The complaint this closes is one sentence: *"assignment is silent."* So the
claims worth testing are the ones that decide whether a person hears about
something, and the three that decide whether they should NOT:

* **never the actor** — a bell that pings you about your own click is a bell
  people mute, and a muted bell notifies nobody about anything;
* **never an agent** — agents are handed work by the dispatch sink, and a row
  addressed to one would sit unread forever inflating a badge nobody can clear;
* **never somebody who cannot open it** — the notification carries the task's
  title, so delivering one outside the grant closure leaks that title and lands
  the recipient on a 404.

The third is the security property, and it is the one that needed new
machinery: `resolve_visibility` reads a `UserContext`, and the recipient of a
mention has no request in flight. `resolve_visibility_for` answers for a third
party out of the same tables `/auth/me` reads, handing them to the REAL
`build_access` so a wildcard grant resolves identically on both paths.

**Why a local double rather than `_projects_fakes`.** That mirror reads
statement text to decide which rows a clause addresses, and these routes emit
shapes it was never built for — a UNION over two tables, a join-plus-count for
the badge, `id = ANY(CAST(:ids AS uuid[]))`. Teaching it those to serve one
suite is how a shared fake becomes a second, worse Postgres, which its own
docstring warns against. The genuinely interesting decisions here are pure and
are tested directly.

Hermetic: no Postgres, no TestClient.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from gateway.routes.projects import activities as pm_activities
from gateway.routes.projects import core as pm_core
from gateway.routes.projects import notifications as pm_notify
from gateway.routes.projects import tasks as pm_tasks
from gateway.routes.projects.notifications import (
    NOTIFICATION_KINDS,
    excerpt_of,
    mention_targets,
    notifiable,
)

from tests.unit._projects_fakes import page

REPO = Path(__file__).resolve().parents[2]
MIGRATION = REPO / "infra" / "postgres" / "152_projects_notifications.sql"


def run(coro):
    return asyncio.run(coro)


def bare(text_: str) -> str:
    """SQL with ``--`` comments stripped.

    Every assertion about what the migration DOES runs against this. Its header
    explains the constraints by name, and a check its own prose can satisfy is
    a check that fails open — the trap this repo has now walked into twice.
    """
    return "\n".join(re.sub(r"--.*$", "", line) for line in text_.splitlines())


# ── The pure half ───────────────────────────────────────────────────────────

def test_a_mention_is_an_address_not_a_name():
    """Migration 148 dropped `UNIQUE(name)` because two real people share one.
    So `@Priya` has no answer, and guessing would notify the wrong person about
    work that is not theirs."""
    assert mention_targets("hey @priya@fracktal.in can you look") == [
        "priya@fracktal.in",
    ]
    assert mention_targets("hey @Priya can you look") == []


def test_mentions_are_lowercased_and_deduped_in_first_seen_order():
    body = "@Ravi@fracktal.in and @priya@fracktal.in — also @RAVI@fracktal.in"
    assert mention_targets(body) == ["ravi@fracktal.in", "priya@fracktal.in"]


def test_an_empty_comment_mentions_nobody():
    assert mention_targets(None) == []
    assert mention_targets("") == []


def test_the_actor_is_never_notified():
    """Rule 1, and the one that decides whether the bell gets muted."""
    assert notifiable(
        ["me@fracktal.in", "you@fracktal.in"], exclude="me@fracktal.in",
    ) == ["you@fracktal.in"]


def test_the_actor_is_excluded_case_insensitively():
    """R10. `actor()` returns the address as the token carried it, which is not
    guaranteed to match the lowercased assignee row."""
    assert notifiable(["ME@Fracktal.IN"], exclude="me@fracktal.in") == []


def test_an_agent_is_never_notified():
    """Rule 2. Agents are dispatched by the WS-27f sink, which starts a run —
    a row addressed to one is an inbox nobody ever opens."""
    assert notifiable(
        ["agent:builder", "you@fracktal.in"], exclude="me@fracktal.in",
    ) == ["you@fracktal.in"]


def test_blanks_and_duplicates_are_dropped():
    assert notifiable(
        ["  ", None, "You@fracktal.in", "you@fracktal.in"], exclude="",
    ) == ["you@fracktal.in"]


def test_an_excerpt_is_one_line():
    """The bell renders one row per line; a comment whose first line is blank
    would otherwise show as an empty notification."""
    assert excerpt_of("first\n\nsecond") == "first second"


def test_an_excerpt_is_ellipsised_not_truncated_silently():
    long = "x" * 400
    got = excerpt_of(long)
    assert len(got) == pm_notify.EXCERPT_CHARS
    assert got.endswith("…")


def test_a_blank_comment_has_no_excerpt():
    assert excerpt_of("   \n  ") is None


def test_notify_refuses_a_kind_the_database_would_refuse():
    with pytest.raises(ValueError):
        run(pm_notify.notify(
            db=None, recipients=["a@b.co"], kind="poked",
            task_id="t", actor_id="me@fracktal.in",
        ))


# ── The double ──────────────────────────────────────────────────────────────

class _Result:
    def __init__(self, rows: list[Any], rowcount: int = 0):
        self._rows = rows
        self.rowcount = rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def scalar(self):
        return self._rows[0] if self._rows else None


def _pg_text(task_id: Any) -> str:
    """A task id as Postgres answers it: a uuid comes back lower case with
    hyphens, whatever spelling the query was handed (fix round 2)."""
    import uuid as _uuid

    try:
        return str(_uuid.UUID(str(task_id)))
    except ValueError:
        return str(task_id)


class FakeDB:
    """Answers by statement fingerprint and records every statement.

    ``visible_to`` is the set of addresses for whom the task-visibility probe
    finds a row — i.e. who can open the task. That is the knob every rule-3
    test turns.
    """

    def __init__(self, *, visible_to: set[str] | None = None,
                 permissions: dict[str, list[tuple[str, str, bool]]] | None = None,
                 groups: dict[str, list[str]] | None = None,
                 audience: list[str] | None = None,
                 silenced: set[str] | None = None):
        self.visible_to = visible_to if visible_to is not None else set()
        #: WS-27aq-1 — who the preference read answers as silenced. The SQL
        #: that decides it (kind and project scope) is proven on a real
        #: database in `test_projects_notification_prefs_r8.py`.
        self.silenced = silenced or set()
        self.permissions = permissions or {}
        self.groups = groups or {}
        self.audience = audience or []
        self.statements: list[str] = []
        self.params: list[dict] = []
        self.inserted: list[dict] = []

    async def execute(self, sql: Any, params: dict | None = None) -> _Result:
        statement = " ".join(str(sql).split())
        args = dict(params or {})
        self.statements.append(statement)
        self.params.append(args)

        if "INSERT INTO pm_notifications" in statement:
            self.inserted.append(args)
            return _Result([SimpleNamespace(id="n1")])
        if "FROM pm_notification_prefs np" in statement:
            return _Result([
                SimpleNamespace(member_email=w, task_id=_pg_text(t))
                for w in args.get("who", []) if w in self.silenced
                for t in args.get("tids", [])
            ])
        # WS-27aq-1's batch visibility read, one statement for many tasks.
        if statement.startswith("SELECT t.id::text AS id FROM pm_tasks t"):
            who = args.get("vis_email")
            seen = who is None or who in self.visible_to
            return _Result(
                [SimpleNamespace(id=_pg_text(t)) for t in args.get("tids", [])] if seen else [],
            )
        if "org_role_permission" in statement:
            rows = self.permissions.get(args.get("email", ""), [])
            return _Result([
                SimpleNamespace(permission=p, effect=e, from_role=r)
                for p, e, r in rows
            ])
        if "org_group_member" in statement:
            return _Result([
                SimpleNamespace(subject=s)
                for s in self.groups.get(args.get("email", ""), [])
            ])
        # ⚠️ FINGERPRINT ORDER AND SPECIFICITY BOTH MATTER HERE.
        #
        # The rule-3 probe now embeds `task_visibility_clause`, which contains
        # BOTH `pm_task_assignees` (the assignee path) and `UNION` (the
        # recursive grant closure). The audience branch used to match on those
        # two substrings and silently swallowed the probe, so `deliverable`
        # got a list of assignees where it expected a visibility answer — four
        # tests failed for a reason that had nothing to do with the code under
        # test. The probe is matched FIRST, and the audience branch keys off
        # `assignee AS who`, which only its own query has.
        if statement.startswith("SELECT 1 FROM pm_tasks"):
            # `vis_email` is absent for an unrestricted caller, whose clause is
            # the literal TRUE.
            who = args.get("vis_email")
            seen = who is None or who in self.visible_to
            return _Result([SimpleNamespace(x=1)] if seen else [])
        # WS-27v's split badge count — one query, two aggregates, so the two
        # numbers can never describe different row sets.
        if "FILTER (WHERE n.kind = 'mention')" in statement:
            return _Result([SimpleNamespace(total=3, mentions=1)])
        if "assignee AS who" in statement:
            # WS-27aq-1: the one audience read takes a SET of tasks, so each
            # row names its task.
            return _Result([
                SimpleNamespace(task_id=_pg_text(t), who=w)
                for t in args.get("tids", []) for w in self.audience
            ])
        if "UPDATE pm_notifications" in statement:
            return _Result([], rowcount=2)
        return _Result([])

    async def commit(self) -> None:
        return None

    async def close(self) -> None:
        return None

    def issued(self, fragment: str) -> bool:
        return any(fragment in s for s in self.statements)


def _user(email: str, *grants: str) -> UserContext:
    return UserContext(
        email=email, role=UserRole.EMPLOYEE, access=build_access(list(grants)),
    )


ACTOR = _user("me@fracktal.in", "feature:projects")


def bind(monkeypatch, db: FakeDB, *modules) -> None:
    # H2: the seam is `_tenant_session`, commit-on-clean-exit.
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _tenant_session(organization_id=None):
        yield db
        await db.commit()

    for module in modules or (pm_notify,):
        monkeypatch.setattr(module, "_tenant_session", _tenant_session)


# ── Rule 3: nobody hears about a task they cannot open ──────────────────────

def test_a_mention_of_somebody_who_cannot_see_the_task_writes_nothing(monkeypatch):
    db = FakeDB(visible_to=set())
    result = run(pm_notify.notify(
        db, recipients=["outsider@fracktal.in"], kind="mention",
        task_id="t1", actor_id="me@fracktal.in",
    ))
    assert db.inserted == []
    assert result["notified"] == []
    # Reported, not swallowed: a mention that reached nobody would otherwise
    # leave the author believing they pulled a colleague in.
    assert result["skipped"] == ["outsider@fracktal.in"]


def test_a_mention_of_somebody_who_can_see_the_task_is_written(monkeypatch):
    db = FakeDB(visible_to={"priya@fracktal.in"})
    result = run(pm_notify.notify(
        db, recipients=["priya@fracktal.in"], kind="mention",
        task_id="t1", actor_id="me@fracktal.in", excerpt="hello",
    ))
    assert result == {"notified": ["priya@fracktal.in"], "skipped": []}
    assert len(db.inserted) == 1
    row = db.inserted[0]
    assert row["recipient"] == "priya@fracktal.in"
    assert row["kind"] == "mention"
    assert row["actor"] == "me@fracktal.in"


def test_deliverability_is_the_RECIPIENTS_visibility_not_the_actors(monkeypatch):
    """The whole reason `resolve_visibility_for` exists. Checking the actor's
    access would let anyone who can see a task mention anyone at all into it."""
    db = FakeDB(visible_to={"insider@fracktal.in"})
    result = run(pm_notify.notify(
        db, recipients=["insider@fracktal.in", "outsider@fracktal.in"],
        kind="mention", task_id="t1", actor_id="me@fracktal.in",
    ))
    assert result["notified"] == ["insider@fracktal.in"]
    assert result["skipped"] == ["outsider@fracktal.in"]
    assert [r["recipient"] for r in db.inserted] == ["insider@fracktal.in"]


def test_the_visibility_probe_uses_the_SAME_predicate_the_read_path_uses(monkeypatch):
    """This test used to assert the probe was scoped to `root_project_id`, on
    the argument that "probing `project_id` would miss a grant made on an
    ancestor". That argument is backwards, and checking it against a real
    Postgres is what showed it:

    * the grant closure is RECURSIVE and expands **downward**, so a grant on an
      ancestor already puts every descendant in the set — `project_id` catches
      it;
    * `root_project_id` is the one that misses a grant made directly on a
      **subproject**, because the task's root is not itself granted.

    So the old scoping silently dropped notifications for anyone granted a
    subproject — a second way to lose an assignment on top of the assignee path
    it also missed. `task_visibility_clause` is the one predicate `list_tasks`
    and `load_visible_task` already use, and its own docstring says a second
    implementation "would drift the moment one is edited alone". It had.
    """
    db = FakeDB(visible_to={"priya@fracktal.in"})
    run(pm_notify.deliverable(db, ["priya@fracktal.in"], "t1"))
    assert db.issued("t.project_id IN")
    assert db.issued("pm_task_assignees"), "the assignee path must be probed too"


# ── resolve_visibility_for — the third-party answer ─────────────────────────

def test_an_org_read_holder_is_unrestricted_even_by_wildcard():
    """The owner holds `*`. Re-deriving the match in SQL is how two answers to
    "may they see this" start disagreeing, so the REAL matcher decides.

    ⚠️ Unrestricted stops at the tenant (WS-29b). The clause used to be the
    literal ``TRUE``; a notification's "can they open the task it names" check
    would then have said yes about another organization's task.
    """
    db = FakeDB(permissions={"owner@fracktal.in": [("*", "allow", True)]})
    vis = run(pm_core.resolve_visibility_for(db, "owner@fracktal.in"))
    assert vis.unrestricted is True
    clause = vis.project_clause("t.root_project_id")
    assert clause != "TRUE"
    assert "pm_project_grants" not in clause
    assert "organization_id = CAST(:vis_org AS uuid)" in clause


def test_a_deny_override_beats_the_role_grant():
    """Allow/deny precedence is `EffectiveAccess`'s, not a re-implementation."""
    db = FakeDB(permissions={"ex@fracktal.in": [
        ("data:org:read", "allow", True),
        ("data:org:read", "deny", False),
    ]})
    vis = run(pm_core.resolve_visibility_for(db, "ex@fracktal.in"))
    assert vis.unrestricted is False


def test_a_restricted_person_carries_their_groups():
    db = FakeDB(
        permissions={"ravi@fracktal.in": [("feature:projects", "allow", True)]},
        groups={"ravi@fracktal.in": ["group:ops"]},
    )
    vis = run(pm_core.resolve_visibility_for(db, "ravi@fracktal.in"))
    assert vis.unrestricted is False
    assert vis.email == "ravi@fracktal.in"
    assert vis.groups == ("group:ops",)


def test_a_directory_only_colleague_resolves_to_nothing_rather_than_erroring():
    """§2's two-store split: somebody with no `app_user` row can be assigned
    work and mentioned. They simply have nothing to open it with."""
    db = FakeDB()
    vis = run(pm_core.resolve_visibility_for(db, "contractor@example.com"))
    assert vis.unrestricted is False
    assert vis.groups == ()


def test_an_empty_address_asks_the_database_nothing():
    db = FakeDB()
    vis = run(pm_core.resolve_visibility_for(db, "  "))
    assert vis.unrestricted is False
    assert db.statements == []


def test_the_lookup_is_case_insensitive_on_both_sides():
    """R10 — the query lowercases the column, so the parameter must match."""
    db = FakeDB()
    run(pm_core.resolve_visibility_for(db, " Ravi@Fracktal.IN "))
    assert db.params[0]["email"] == "ravi@fracktal.in"


# ── Reading ─────────────────────────────────────────────────────────────────

def test_the_list_is_scoped_to_the_caller_and_takes_no_recipient_parameter():
    """R3. A `?recipient=` would be an inbox readable by guessing an address."""
    import inspect

    params = set(inspect.signature(pm_notify.list_notifications).parameters)
    assert "recipient" not in params


def test_the_list_filters_by_the_readers_visibility(monkeypatch):
    """The audience is fixed when the event happens, but a person who has since
    lost the project stops seeing the row: a notification is a pointer to a
    task, and a pointer that outlives the permission is a title leak."""
    db = FakeDB()
    bind(monkeypatch, db, pm_notify, pm_core)
    run(pm_notify.list_notifications(user=ACTOR, page=page()))
    listed = next(s for s in db.statements if "FROM pm_notifications n" in s
                  and "ORDER BY" in s)
    assert "pm_project_grants" in listed
    assert "n.recipient = :me" in listed


def test_the_badge_count_cannot_promise_more_than_the_list_shows(monkeypatch):
    """Counted through the SAME clause. A count over the raw table would show a
    badge that never clears, because the rows behind it are unreachable."""
    db = FakeDB()
    bind(monkeypatch, db, pm_notify, pm_core)
    run(pm_notify.list_notifications(user=ACTOR, page=page()))
    counted = next(s for s in db.statements if "count(*)" in s)
    assert "pm_project_grants" in counted
    assert "read_at IS NULL" in counted


def test_the_unread_count_is_split_into_total_and_mentions(monkeypatch):
    """WS-27v. `{total, mentions}` rather than a bare number: "you were named"
    is a stronger claim on attention than "something you follow moved", and the
    bell draws the two distinctly. Counted in ONE query with a FILTER, through
    the same visibility clause and unread predicate as before, so mentions is a
    subset of total by construction."""
    db = FakeDB()
    bind(monkeypatch, db, pm_notify, pm_core)
    result = run(pm_notify.list_notifications(user=ACTOR, page=page()))
    assert result["unread"] == {"total": 3, "mentions": 1}
    counted = next(
        s for s in db.statements if "FILTER (WHERE n.kind = 'mention')" in s
    )
    assert "pm_project_grants" in counted
    assert "read_at IS NULL" in counted


def test_unread_only_narrows_the_list(monkeypatch):
    db = FakeDB()
    bind(monkeypatch, db, pm_notify, pm_core)
    run(pm_notify.list_notifications(unread_only=True, user=ACTOR, page=page()))
    listed = next(s for s in db.statements if "ORDER BY n.created_at" in s)
    assert "n.read_at IS NULL" in listed


def test_marking_read_never_moves_an_existing_timestamp(monkeypatch):
    """`read_at IS NULL` in the WHERE is not an optimisation: without it every
    page refresh that cleared the bell would rewrite when you first saw it."""
    db = FakeDB()
    bind(monkeypatch, db, pm_notify, pm_core)
    run(pm_notify.mark_read(pm_notify.ReadIn(all=True), user=ACTOR))
    updated = next(s for s in db.statements if "UPDATE pm_notifications" in s)
    assert "read_at IS NULL" in updated


def test_marking_read_is_scoped_to_your_own_rows(monkeypatch):
    db = FakeDB()
    bind(monkeypatch, db, pm_notify, pm_core)
    run(pm_notify.mark_read(
        pm_notify.ReadIn(ids=["11111111-1111-1111-1111-111111111111"]),
        user=ACTOR,
    ))
    updated = next(s for s in db.statements if "UPDATE pm_notifications" in s)
    assert "recipient = :me" in updated


def test_marking_nothing_touches_the_database(monkeypatch):
    db = FakeDB()
    bind(monkeypatch, db, pm_notify, pm_core)
    assert run(pm_notify.mark_read(pm_notify.ReadIn(), user=ACTOR)) == {"marked": 0}
    assert db.statements == []


def _task(project_id: str = "p-team", **kw):
    """A task row faithful enough for the write sites under test.

    ⚠️ `project_id` is here because `pm_tasks.project_id` is NOT NULL on the real
    table and `assert_assignable_here` (D62/requirement 5) reads it to find out
    whether the task lives in somebody's personal project. A fake without it
    passed for as long as nothing looked — which is the standing hazard of
    hand-built row fakes, and the reason the boundary rules are ALSO proven
    against real Postgres in `tests/live/live_ws39_personal_boundary.sql`.

    The default is a TEAM project, because that is what these tests are about:
    notifications on ordinary assignment.
    """
    return SimpleNamespace(id="t1", project_id=project_id, **kw)


# ── Wiring: the write sites that produce notifications ─────────────────────

def test_assigning_somebody_notifies_them(monkeypatch):
    db = FakeDB(visible_to={"priya@fracktal.in"})
    bind(monkeypatch, db, pm_tasks, pm_notify, pm_core)
    monkeypatch.setattr(pm_tasks, "load_visible_task",
                        _async(_task()))
    monkeypatch.setattr(pm_tasks, "resolve_visibility",
                        _async(pm_core.Visibility(True, "", ())))
    monkeypatch.setattr(pm_tasks, "record_activity", _async(None))
    monkeypatch.setattr(pm_tasks, "emit", _async(None))
    run(pm_tasks.set_assignees(
        "t1", pm_tasks.AssigneesIn(assignees=["priya@fracktal.in"]), ACTOR,
    ))
    assert [r["kind"] for r in db.inserted] == ["assigned"]
    assert db.inserted[0]["recipient"] == "priya@fracktal.in"


def test_the_notification_is_written_inside_the_assignment_transaction(monkeypatch):
    """Not emitted on the bus afterwards. `emit` swallows failures by
    construction so a broken workflow can never fail a task edit — right for
    agent dispatch, wrong here. An assignment that committed while its
    notification did not is the silent assignment this ticket closes."""
    db = FakeDB(visible_to={"priya@fracktal.in"})
    bind(monkeypatch, db, pm_tasks, pm_notify, pm_core)
    monkeypatch.setattr(pm_tasks, "load_visible_task",
                        _async(_task()))
    monkeypatch.setattr(pm_tasks, "resolve_visibility",
                        _async(pm_core.Visibility(True, "", ())))
    monkeypatch.setattr(pm_tasks, "record_activity", _async(None))

    order: list[str] = []
    orig_commit = db.commit

    async def _commit():
        order.append("commit")
        return await orig_commit()

    async def _emit(*_a, **_k):
        order.append("emit")

    db.commit = _commit
    monkeypatch.setattr(pm_tasks, "emit", _emit)
    run(pm_tasks.set_assignees(
        "t1", pm_tasks.AssigneesIn(assignees=["priya@fracktal.in"]), ACTOR,
    ))
    assert db.inserted, "no notification was written"
    assert order == ["commit", "emit"]


def test_assigning_yourself_notifies_nobody(monkeypatch):
    db = FakeDB(visible_to={"me@fracktal.in"})
    bind(monkeypatch, db, pm_tasks, pm_notify, pm_core)
    monkeypatch.setattr(pm_tasks, "load_visible_task",
                        _async(_task()))
    monkeypatch.setattr(pm_tasks, "resolve_visibility",
                        _async(pm_core.Visibility(True, "", ())))
    monkeypatch.setattr(pm_tasks, "record_activity", _async(None))
    monkeypatch.setattr(pm_tasks, "emit", _async(None))
    run(pm_tasks.set_assignees(
        "t1", pm_tasks.AssigneesIn(assignees=["me@fracktal.in"]), ACTOR,
    ))
    assert db.inserted == []


def test_a_mention_outranks_the_comment_notification(monkeypatch):
    """Somebody who is both mentioned and an assignee gets ONE row, and it is
    the mention — "you were named" is a stronger claim on attention than "the
    task you hold got a comment"."""
    db = FakeDB(
        visible_to={"priya@fracktal.in"},
        audience=["priya@fracktal.in"],
    )
    bind(monkeypatch, db, pm_activities, pm_notify, pm_core)
    monkeypatch.setattr(pm_activities, "load_visible_task",
                        _async(SimpleNamespace(id="t1")))
    monkeypatch.setattr(pm_activities, "resolve_visibility",
                        _async(pm_core.Visibility(True, "", ())))
    monkeypatch.setattr(pm_activities, "record_activity",
                        _async(SimpleNamespace(id="a1", type="comment")))
    monkeypatch.setattr(pm_activities, "row_to_dict", lambda row, model: {})
    monkeypatch.setattr(pm_activities, "emit", _async(None))
    run(pm_activities.add_comment(
        "t1", pm_activities.CommentIn(body="ping @priya@fracktal.in"), ACTOR,
    ))
    assert [r["kind"] for r in db.inserted] == ["mention"]


def test_a_plain_comment_reaches_the_tasks_assignees(monkeypatch):
    db = FakeDB(
        visible_to={"priya@fracktal.in"},
        audience=["priya@fracktal.in", "me@fracktal.in"],
    )
    bind(monkeypatch, db, pm_activities, pm_notify, pm_core)
    monkeypatch.setattr(pm_activities, "load_visible_task",
                        _async(SimpleNamespace(id="t1")))
    monkeypatch.setattr(pm_activities, "resolve_visibility",
                        _async(pm_core.Visibility(True, "", ())))
    monkeypatch.setattr(pm_activities, "record_activity",
                        _async(SimpleNamespace(id="a1", type="comment")))
    monkeypatch.setattr(pm_activities, "row_to_dict", lambda row, model: {})
    monkeypatch.setattr(pm_activities, "emit", _async(None))
    run(pm_activities.add_comment(
        "t1", pm_activities.CommentIn(body="no names here"), ACTOR,
    ))
    # The commenter is in the audience and is still excluded.
    assert [r["recipient"] for r in db.inserted] == ["priya@fracktal.in"]
    assert db.inserted[0]["kind"] == "comment"
    assert db.inserted[0]["excerpt"] == "no names here"


def _async(value):
    async def _fn(*_a, **_k):
        return value
    return _fn


# ── Migration 152 ───────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def sql() -> str:
    return bare(MIGRATION.read_text(encoding="utf-8"))


def test_the_table_and_its_indexes_are_guarded(sql: str):
    assert "CREATE TABLE IF NOT EXISTS pm_notifications" in sql
    for match in re.finditer(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(\w+)?", sql):
        assert match.group(1) == "IF", sql[match.start():match.start() + 80]


def test_an_agent_cannot_be_a_recipient(sql: str):
    """Rule 2 at the schema, not only in Python. A row that reached the table
    another way would still be refused."""
    assert re.search(r"recipient\s+NOT\s+LIKE\s+'agent:%'", sql)


def test_the_recipient_is_stored_lowercased(sql: str):
    """The badge query looks up by exact match; a mixed-case row would be
    invisible to its own owner."""
    assert re.search(r"recipient\s*=\s*lower\s*\(\s*recipient\s*\)", sql)


def test_a_deleted_task_takes_its_notifications_with_it(sql: str):
    """Otherwise the badge counts links to a 404."""
    block = sql.split("CREATE TABLE IF NOT EXISTS pm_notifications", 1)[1]
    block = block.split(");", 1)[0]
    assert re.search(
        r"task_id\s+UUID\s+NOT\s+NULL\s+REFERENCES\s+pm_tasks\s*\(id\)"
        r"\s+ON\s+DELETE\s+CASCADE",
        block, re.I,
    )


def test_the_badge_index_is_partial(sql: str):
    """The unread tail, not every notification the org has ever produced."""
    assert re.search(
        r"idx_pm_notifications_unread.*?WHERE\s+read_at\s+IS\s+NULL",
        sql, re.S,
    )


def _effective_kind_vocabulary() -> set[str]:
    """The kinds the CHECK allows after the WHOLE ladder has run.

    🔴 **This used to read migration 152 alone, and that stopped being the
    answer the moment a later migration widened the constraint.** 213 adds
    `nudge` for the follow-up, and against 152 the assertion below failed while
    both files were correct — the test was measuring a superseded statement.

    A CHECK is not owned by the migration that created it. It is owned by the
    LAST migration that defines it, exactly as the served schema is. So this
    walks the ladder in apply order and keeps the final definition, which is
    what `apply_migrations.sh` leaves in the database.
    """
    ladder = sorted(
        (p for p in (REPO / "infra" / "postgres").glob("*.sql")
         if re.match(r"^\d+_", p.name)),
        key=lambda p: int(p.name.split("_", 1)[0]),
    )
    # Either shape counts: 152's inline column CHECK, or a later
    # `ADD CONSTRAINT pm_notifications_kind_check CHECK (...)`.
    patterns = (
        r"kind\s+TEXT\s+NOT\s+NULL\s+CHECK\s*\(kind\s+IN\s*\((.*?)\)\)",
        r"ADD\s+CONSTRAINT\s+pm_notifications_kind_check\s+"
        r"CHECK\s*\(\s*kind\s+IN\s*\((.*?)\)\s*\)",
    )
    found: set[str] | None = None
    for path in ladder:
        body = bare(path.read_text(encoding="utf-8"))
        if "pm_notifications" not in body:
            continue
        for pattern in patterns:
            for match in re.finditer(pattern, body, re.S | re.I):
                found = set(re.findall(r"'([a-z_]+)'", match.group(1)))
    assert found is not None, "no migration defines pm_notifications.kind"
    return found


def test_the_kind_vocabulary_matches_the_module():
    """The Python tuple and the database CHECK are ONE rule in two places.

    A kind in the tuple but not the CHECK raises `IntegrityError` on insert,
    which surfaces as a 500 rather than as a missing migration. A kind in the
    CHECK but not the tuple is dead vocabulary `notify()` refuses by name.
    """
    assert _effective_kind_vocabulary() == set(NOTIFICATION_KINDS)


# ── Rule 3 uses the SAME clause the read path uses (found by WS-27n) ────────

def test_deliverable_asks_the_one_visibility_predicate_not_a_second_one():
    """A shipped bug, found while building bulk assignment.

    There are TWO ways to see a task — a grant on its project, or being an
    assignee of it — and `task_visibility_clause` says so in one place, with a
    docstring warning that a second implementation "would drift the moment one
    is edited alone". `deliverable` had drifted exactly that way: it checked
    only `project_clause`, so anybody assigned work in a project they hold no
    grant on was judged undeliverable. They could open the task; the assignment
    that put them there notified nobody; and the response told the assigner
    they could not see it. That is the silent assignment WS-27j exists to end,
    still open for the most common case in a grant-scoped app.

    Asserted against the SOURCE rather than by simulating a grant, because the
    claim is "there is one implementation" — which a passing behavioural test
    could satisfy while a copy quietly grew beside it.
    """
    from pathlib import Path

    import gateway.routes.projects.notifications as notif

    source = Path(notif.__file__).read_text(encoding="utf-8")
    body = source.split("async def deliverable", 1)[1].split("\nasync def ", 1)[0]
    assert "task_visibility_clause(" in body, (
        "deliverable must use the shared task predicate, not a private one"
    )
    assert "project_clause(" not in body, (
        "project_clause alone misses the assignee path — the drift this test "
        "exists to prevent"
    )


def test_the_shared_clause_really_carries_both_ways_in():
    """The other half: the test above is only meaningful if the clause it
    points at is the one with both branches."""
    from gateway.routes.projects.core import Visibility, task_visibility_clause

    clause = task_visibility_clause(
        Visibility(unrestricted=False, email="priya@fracktal.in", groups=())
    )
    assert "pm_project_grants" in clause or "project_id IN" in clause
    assert "pm_task_assignees" in clause, "the assignee path is gone"


# ── WS-27aq-1: preferences and `status_changed` ────────────────────────────
#
# Spec: `project_management_app.md`, the box "Audit outcome 2026-10-16 —
# WS-27aq-1". The SQL that decides a preference (kind scope, project chain,
# NULLS NOT DISTINCT) runs against a real database in
# `test_projects_notification_prefs_r8.py`. These are the pure and structural
# halves.

_CONTROL_PLANE = REPO / "workbench" / "control_plane" / "src" / "app" / "projects" / "lib"


def test_a_silenced_recipient_gets_no_row_and_is_not_skipped():
    """Item 8 (D-b). `skipped` means "cannot see the task". A member who chose
    not to hear can see it, and reporting them as skipped would tell the
    author a colleague lost access."""
    db = FakeDB(
        visible_to={"priya@fracktal.in", "ravi@fracktal.in"},
        silenced={"priya@fracktal.in"},
    )
    result = run(pm_notify.notify(
        db, recipients=["priya@fracktal.in", "ravi@fracktal.in"],
        kind="comment", task_id="t1", actor_id="me@fracktal.in",
    ))
    assert result == {"notified": ["ravi@fracktal.in"], "skipped": []}
    assert [r["recipient"] for r in db.inserted] == ["ravi@fracktal.in"]


def test_the_preference_is_read_after_the_visibility_check():
    """D-b: AFTER rule 3, so an invisible person stays in `skipped` whatever
    they silenced, and the preference read asks only about the deliverable."""
    db = FakeDB(visible_to={"ravi@fracktal.in"}, silenced={"outsider@fracktal.in"})
    result = run(pm_notify.notify(
        db, recipients=["outsider@fracktal.in", "ravi@fracktal.in"],
        kind="status_changed", task_id="t1", actor_id="me@fracktal.in",
    ))
    assert result == {
        "notified": ["ravi@fracktal.in"], "skipped": ["outsider@fracktal.in"],
    }
    asked = [p for s, p in zip(db.statements, db.params, strict=True)
             if "FROM pm_notification_prefs np" in s]
    assert [p["who"] for p in asked] == [["ravi@fracktal.in"]]


@pytest.mark.parametrize("kind", ["assigned", "mention", "nudge", "agent_question"])
def test_an_unsilenceable_kind_never_reads_the_preferences(kind):
    """D-c. An assignment or a mention always arrives, whatever rows the table
    holds: the read is not even asked, so no row can silence one."""
    db = FakeDB(visible_to={"priya@fracktal.in"}, silenced={"priya@fracktal.in"})
    result = run(pm_notify.notify(
        db, recipients=["priya@fracktal.in"], kind=kind,
        task_id="t1", actor_id="me@fracktal.in",
    ))
    assert result["notified"] == ["priya@fracktal.in"]
    assert not db.issued("pm_notification_prefs")


def test_the_silenceable_kinds_are_comment_and_status_changed():
    """D-c, written out by hand. Widening it is the owner's call."""
    assert pm_notify.SILENCEABLE_KINDS == ("comment", "status_changed")
    assert set(pm_notify.SILENCEABLE_KINDS) <= set(NOTIFICATION_KINDS)


def test_the_status_excerpt_is_the_activity_body():
    """D-f. The same text `apply_status_transition` writes as the activity."""
    assert pm_notify.status_excerpt("To do", "Done") == "To do → Done"
    core_src = Path(pm_core.__file__).read_text(encoding="utf-8")
    assert 'body=f"{old_status.name} → {new_status.name}"' in core_src


def _move(task_id: str, before: str, after: str) -> Any:
    """A StatusMove whose lane ids follow the lane names."""
    return pm_notify.StatusMove(task_id, f"s-{before}", f"s-{after}", before, after)


def _flag(monkeypatch, on: bool) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "pm_status_notifications_enabled", on)


def test_with_the_flag_off_a_move_writes_nothing_and_asks_nothing(monkeypatch):
    """Item 9 (D-g). The R8 suite proves it through the real PATCH route."""
    _flag(monkeypatch, False)
    db = FakeDB(visible_to={"priya@fracktal.in"}, audience=["priya@fracktal.in"])
    heard = run(pm_notify.notify_status_moves(
        db, [_move("t1", "To do", "Done")], actor_id="me@fracktal.in",
    ))
    assert heard == []
    assert db.statements == []


def test_a_single_move_rings_the_audience_with_both_lanes(monkeypatch):
    _flag(monkeypatch, True)
    db = FakeDB(
        visible_to={"priya@fracktal.in"},
        audience=["priya@fracktal.in", "me@fracktal.in", "agent:builder"],
    )
    heard = run(pm_notify.notify_status_moves(
        db, [_move("t1", "To do", "Done")], actor_id="me@fracktal.in",
    ))
    assert heard == ["priya@fracktal.in"]
    assert [(r["recipient"], r["kind"], r["excerpt"]) for r in db.inserted] == [
        ("priya@fracktal.in", "status_changed", "To do → Done"),
    ]


def test_a_batch_rings_each_person_once_and_counts_the_others(monkeypatch):
    """Item 6 (D-e). "Ring once and say fifty": three moves, one row."""
    _flag(monkeypatch, True)
    db = FakeDB(visible_to={"priya@fracktal.in"}, audience=["priya@fracktal.in"])
    moves = [_move("t1", "To do", "Done"), _move("t2", "To do", "Done"),
             _move("t3", "Doing", "Done")]
    heard = run(pm_notify.notify_status_moves(db, moves, actor_id="me@fracktal.in"))
    assert heard == ["priya@fracktal.in"]
    assert len(db.inserted) == 1
    assert db.inserted[0]["task_id"] == "t1"
    assert db.inserted[0]["excerpt"] == "To do → Done, and 2 other task(s)"


def test_a_move_into_the_lane_it_holds_rings_nobody(monkeypatch):
    """Fix round 1, P1. "Mark done" on a done task runs the transition again,
    Done to Done. The producer drops a move whose two lane ids are equal, in
    a single door and in a batch, and asks the database nothing for it."""
    _flag(monkeypatch, True)
    db = FakeDB(visible_to={"priya@fracktal.in"}, audience=["priya@fracktal.in"])
    same = pm_notify.StatusMove("t1", "s-done", "s-done", "Done", "Done")
    assert run(pm_notify.notify_status_moves(db, [same], actor_id="me@fracktal.in")) == []
    assert run(pm_notify.notify_status_moves(
        db, [same, same], actor_id="me@fracktal.in")) == []
    assert db.statements == [] and db.inserted == []


def test_status_move_reads_both_lane_ids():
    moved = {"from": SimpleNamespace(id="s1", name="To do"),
             "to": SimpleNamespace(id="s2", name="Done")}
    assert pm_notify.status_move("t1", moved) == pm_notify.StatusMove(
        "t1", "s1", "s2", "To do", "Done")


@pytest.mark.parametrize("people", [1, 5])
def test_a_batch_asks_a_count_of_queries_that_does_not_grow_with_its_tasks(
    monkeypatch, people,
):
    """Fix round 1, perf. A bulk edit of 500 tasks must not pay a read for
    each task. The count may grow with the PEOPLE, never with the tasks."""
    _flag(monkeypatch, True)
    audience = [f"p{i}@fracktal.in" for i in range(people)]

    def count(tasks: int) -> int:
        db = FakeDB(visible_to=set(audience), audience=audience)
        moves = [_move(f"t{i}", "To do", "Done") for i in range(tasks)]
        run(pm_notify.notify_status_moves(db, moves, actor_id="me@fracktal.in"))
        assert len(db.inserted) == people
        return len(db.statements)

    assert count(3) == count(60)


# ── Item 3: every word table names every kind ──────────────────────────────

def _ts_verb_keys() -> set[str]:
    src = (_CONTROL_PLANE / "notifications.ts").read_text(encoding="utf-8")
    body = src.split("const VERB", 1)[1].split("};", 1)[0]
    return set(re.findall(r"^\s*([a-z_]+):", body, re.M))


def _ts_kind_union() -> set[str]:
    src = (_CONTROL_PLANE / "api.ts").read_text(encoding="utf-8")
    block = src.split("export interface NotificationRow", 1)[1].split("task_id:", 1)[0]
    return set(re.findall(r'"([a-z_]+)"', block))


def test_every_word_table_names_every_kind():
    """Item 3. A kind with no word in one table reads as "updated" or "changed
    this task" in that surface, and nobody notices until a member asks what
    happened. One fence for all five tables, so a seventh kind fails here."""
    from gateway.reach import plan
    from gateway.routes.shell import feed, needs

    tables = {
        "needs._VERB": set(needs._VERB),
        "feed._NOTE_WORDS": set(feed._NOTE_WORDS),
        "plan._NOTE_VERBS": set(plan._NOTE_VERBS),
        "notifications.ts VERB": _ts_verb_keys(),
        "api.ts NotificationRow.kind": _ts_kind_union(),
    }
    for name, words in tables.items():
        missing = sorted(set(NOTIFICATION_KINDS) - words)
        assert not missing, f"{name} has no word for {missing}"
    # The two TypeScript readers found something. A reader that finds
    # nothing would pass the check above for an empty kind tuple.
    assert {"assigned", "status_changed"} <= _ts_verb_keys()
    assert {"assigned", "status_changed"} <= _ts_kind_union()


def test_a_status_move_asks_for_nothing_and_never_interrupts():
    """Item 4. A lane move is a thing to know: `fyi` in My Day, and never an
    interrupt on Reach."""
    from datetime import UTC, date, datetime

    from gateway.reach import classes
    from gateway.routes.shell import feed_rank, needs

    assert "status_changed" not in needs.ASKING_NOTIFICATIONS
    assert "status_changed" not in classes.INTERRUPTING_NOTIFICATIONS
    facts = {"notification": "status_changed"}
    now = datetime(2026, 10, 16, 9, tzinfo=UTC)
    assert feed_rank.group("notification", facts, now, date(2026, 10, 16)) == "fyi"
    assert classes._kind_class("notification", facts) not in classes.REACHING


# ── Item 12: every caller of a status move is classified ───────────────────

_GATEWAY = REPO / "apps" / "services" / "gateway" / "gateway"

#: Every function that calls `core.apply_status_transition`, with what it does
#: about `status_changed` (D-e). A door is excluded BY NAME, never by the
#: `automation` flag, because a member's bulk edit sets that flag too.
STATUS_DOORS: dict[tuple[str, str], str] = {
    ("routes/projects/tasks.py", "patch_task"): "notify",
    ("routes/projects/tasks.py", "claim_task"): "notify",
    ("routes/projects/personal.py", "complete_for_member"): "notify",
    ("routes/projects/personal.py", "reopen_if_closed"): "notify",
    ("routes/projects/intake.py", "accept_intake"): "notify",
    # Its callers decide. They are classified in PATCH_DOORS.
    ("routes/projects/automation.py", "apply_task_patch"): "delegate",
    ("routes/projects/cascade.py", "complete_subtree"):
        "excluded: a cascade child. The parent's own door rings.",
    ("routes/projects/automation.py", "run_lifecycle_sweep"):
        "excluded: the lifecycle sweep.",
}

#: Every function that calls `automation.apply_task_patch`.
PATCH_DOORS: dict[tuple[str, str], str] = {
    # It collects the move, and `bulk_edit` rings once per person.
    ("routes/projects/bulk.py", "_apply_to_one"): "notify",
    ("routes/workflows/service.py", "_update"): "excluded: a workflow automation.",
}


def _trees() -> dict[str, Any]:
    import ast

    out = {}
    for path in sorted(_GATEWAY.rglob("*.py")):
        rel = path.relative_to(_GATEWAY).as_posix()
        # The CRM has its OWN `pipeline.apply_status_transition`, a different
        # function with its own fence (`test_crm_pipeline.py`).
        if rel.startswith("routes/crm/"):
            continue
        out[rel] = ast.parse(path.read_text(encoding="utf-8"))
    return out


def _called(node: Any) -> str | None:
    import ast

    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _callers(name: str, *, keyword: str | None = None) -> set[tuple[str, str]]:
    """``(file, innermost function)`` of every call of ``name``. With
    ``keyword``, only the calls that pass that keyword."""
    import ast

    found: set[tuple[str, str]] = set()

    def walk(node: Any, rel: str, stack: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk(child, rel, [*stack, child.name])
                continue
            if (isinstance(child, ast.Call) and _called(child) == name
                    and (keyword is None
                         or any(kw.arg == keyword for kw in child.keywords))):
                found.add((rel, stack[-1] if stack else "<module>"))
            walk(child, rel, stack)

    for rel, tree in _trees().items():
        walk(tree, rel, [])
    return found


def _calls_inside(rel: str, function: str) -> set[str]:
    """The names a function calls, nested functions included."""
    import ast

    tree = _trees()[rel]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function:
            return {
                name for call in ast.walk(node)
                if isinstance(call, ast.Call) and (name := _called(call))
            }
    raise AssertionError(f"{rel} has no function {function}")


def test_no_import_hides_a_status_move_under_another_name():
    """The walk matches the NAME of the call. An alias would hide a caller."""
    import ast

    for rel, tree in _trees().items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name in ("apply_status_transition", "apply_task_patch"):
                        assert alias.asname is None, f"{rel} renames {alias.name}"


def test_every_caller_of_a_status_move_is_a_classified_door():
    """Item 12. A new caller of `apply_status_transition` fails here until
    somebody decides whether its move rings the task's audience."""
    assert _callers("apply_status_transition") == set(STATUS_DOORS), (
        "Classify the new caller in STATUS_DOORS: does its move notify?"
    )
    assert _callers("apply_task_patch") == set(PATCH_DOORS), (
        "Classify the new caller in PATCH_DOORS: does its move notify?"
    )


def test_each_notifying_door_rings_and_each_excluded_door_does_not():
    """The classification is checked against the code, both ways."""
    bulk = "routes/projects/bulk.py"
    for (rel, function), verdict in {**STATUS_DOORS, **PATCH_DOORS}.items():
        calls = _calls_inside(rel, function)
        if verdict.startswith("excluded"):
            assert "notify_status_moves" not in calls, (rel, function)
        elif verdict == "notify" and rel != bulk:
            assert "notify_status_moves" in calls, (rel, function)
    # The bulk door collects, and the endpoint rings once for the batch.
    assert "notify_status_moves" not in _calls_inside(bulk, "_apply_to_one")
    assert "notify_status_moves" in _calls_inside(bulk, "bulk_edit")


#: Every function that calls `personal.complete_for_member`. The helper rings
#: by itself (it is in STATUS_DOORS), so each caller states that it accepts
#: one ring for each completed task.
COMPLETE_CALLERS: dict[tuple[str, str], str] = {
    ("routes/projects/personal.py", "complete_task"): "rings: POST /tasks/{id}/complete",
    ("routes/projects/personal.py", "_organize"): "rings: organize marks one task done",
    ("routes/projects/item_lens.py", "mark_done_by_thread"):
        "rings: a closed email thread completes its task",
}

#: Every function that calls `personal.reopen_if_closed`.
REOPEN_CALLERS: dict[tuple[str, str], str] = {
    ("routes/projects/personal.py", "set_personal"): "rings: one overlay write",
    ("routes/projects/personal.py", "_organize"): "rings: organize reopens one task",
    ("routes/projects/bulk.py", "_act_on_one"): "batched: announce=False, bulk_edit rings",
}


def test_every_caller_of_the_inner_doors_is_classified():
    """Fix round 1, fence gap. `complete_for_member` and `reopen_if_closed`
    ring from inside, so a new caller rings too. A bulk path that loops over
    either one would ring once for each task, so a new caller fails here
    until somebody decides."""
    assert _callers("complete_for_member") == set(COMPLETE_CALLERS), (
        "Classify the new caller in COMPLETE_CALLERS: one ring for each task?"
    )
    assert _callers("reopen_if_closed") == set(REOPEN_CALLERS), (
        "Classify the new caller in REOPEN_CALLERS: one ring for each task?"
    )


def test_only_the_bulk_batch_reopens_without_ringing():
    """`reopen_if_closed(..., announce=False)` is for the bulk `personal`
    action, which rings once for the batch. Any other door that passes it
    would reopen a task silently."""
    assert _callers("reopen_if_closed", keyword="announce") == {
        ("routes/projects/bulk.py", "_act_on_one"),
    }


# ── Fix round 2: a task id in any spelling Postgres accepts ────────────────

_LOWER = "9f1c2d3e-4a5b-4c6d-8e7f-a0b1c2d3e4f5"
_SPELLINGS = [
    _LOWER,
    _LOWER.upper(),
    "{" + _LOWER + "}",
    _LOWER.replace("-", ""),
]


@pytest.mark.parametrize("spelling", _SPELLINGS)
def test_any_spelling_of_a_task_id_reads_the_same_audience(spelling):
    """Postgres answers every spelling with the canonical text. Read back
    with the caller's raw string, an upper-case id found an EMPTY audience,
    and a comment rang nobody with no error."""
    db = FakeDB(audience=["priya@fracktal.in", "ravi@fracktal.in"])
    canonical = run(pm_notify.task_audience(db, _LOWER))
    assert canonical == ["priya@fracktal.in", "ravi@fracktal.in"]
    assert run(pm_notify.task_audience(db, spelling)) == canonical
    batch = run(pm_notify.task_audiences(db, [spelling, _LOWER]))
    assert batch[spelling] == batch[_LOWER] == canonical


def test_a_row_that_names_no_task_is_given_to_no_task():
    """The old fallback gave such a row to the FIRST task of the batch."""
    class NoTask(FakeDB):
        async def execute(self, sql: Any, params: dict | None = None) -> _Result:
            if "assignee AS who" in " ".join(str(sql).split()):
                return _Result([SimpleNamespace(who="stray@fracktal.in")])
            return await super().execute(sql, params)

    assert run(pm_notify.task_audience(NoTask(), _LOWER)) == []


def test_an_upper_case_id_rings_the_comment_audience(monkeypatch):
    """The comment door, end to end on the fake, with an UPPER-CASE id."""
    rows = {}
    for spelling in (_LOWER, _LOWER.upper()):
        db = FakeDB(visible_to={"priya@fracktal.in"}, audience=["priya@fracktal.in"])
        bind(monkeypatch, db, pm_activities, pm_notify, pm_core)
        monkeypatch.setattr(pm_activities, "load_visible_task",
                            _async(SimpleNamespace(id=spelling)))
        monkeypatch.setattr(pm_activities, "resolve_visibility",
                            _async(pm_core.Visibility(True, "", ())))
        monkeypatch.setattr(pm_activities, "record_activity",
                            _async(SimpleNamespace(id="a1", type="comment")))
        monkeypatch.setattr(pm_activities, "row_to_dict", lambda row, model: {})
        monkeypatch.setattr(pm_activities, "emit", _async(None))
        run(pm_activities.add_comment(
            spelling, pm_activities.CommentIn(body="no names here"), ACTOR,
        ))
        rows[spelling] = [(r["recipient"], r["kind"]) for r in db.inserted]
    assert rows[_LOWER.upper()] == rows[_LOWER] == [("priya@fracktal.in", "comment")]


@pytest.mark.parametrize("count", [1, 2])
def test_an_upper_case_id_rings_the_status_audience(monkeypatch, count):
    """The status producer, on the single path and on the batch path."""
    _flag(monkeypatch, True)
    other = "0a1b2c3d-4e5f-4a6b-8c7d-e8f9a0b1c2d3"
    ids = [_LOWER, other][:count]
    heard = {}
    for case in (str.lower, str.upper):
        db = FakeDB(visible_to={"priya@fracktal.in"}, audience=["priya@fracktal.in"])
        moves = [pm_notify.StatusMove(case(t), "s1", "s2", "To do", "Done") for t in ids]
        heard[case] = (
            run(pm_notify.notify_status_moves(db, moves, actor_id="me@fracktal.in")),
            [(r["recipient"], r["kind"]) for r in db.inserted],
        )
    assert heard[str.upper] == heard[str.lower]
    assert heard[str.upper][1] == [("priya@fracktal.in", "status_changed")]
