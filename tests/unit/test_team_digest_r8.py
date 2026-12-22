"""CH-TEAM-3a — the body of a team digest against a real Postgres (task 6434).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-3,
and Q-CHT-5. Code: ``gateway/team_channels/digest.py`` and
``routes/shell/prefs.digest_lines_off``. The hermetic half is
``test_team_digest.py``.

The catalog is the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``,
read as its NOSUPERUSER NOBYPASSRLS role, through ``tenant_session`` under
FORCE RLS. Org A holds Asha and Ben, members of the bound group, and Carl, a
member of the org who is not in the group. The channel holds all three. The
reader of the scope is Asha.

| Project | Who reads it | In the policy |
|---|---|---|
| P1 | the group | yes |
| P2 | the group | no |
| P_ASHA | Asha alone | yes |
| P_PRIV | the private tree of Asha, with a grant to the group | yes |
| P_NONE | nobody | no. Asha holds a task there as its assignee |

Done-when of the slice → test:

| # | Test |
|---|---|
| 1. A private task never shows | ``test_dw1_a_private_task_never_shows`` |
| 2. A task outside ``channel_read_scope`` never shows | ``test_dw2_a_task_outside_the_scope_never_shows`` |
| 3. A member with ``team_digest_line_off`` true has no line | ``test_dw3_a_member_with_the_line_off_has_no_line`` |
| 4. The output holds no label key | ``test_dw4_the_body_holds_no_label_key`` |

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_team_digest_r8.py -v -rs

Without the database each R8 test SKIPS, and the run reads green. A skip is
not a pass.
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from gateway.team_channels.digest import LABEL_KEYS, team_digest_body
from gateway.team_channels.read_scope import ChannelReadScope, channel_read_scope
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

TAG = uuid.uuid4().hex[:8]
SALES = f"sales{TAG}"
MAKER = f"maker.{TAG}@digest-r8.test"
#: Tuesday. The last working day before it is Monday, 2026-12-21.
DAY = date(2026, 12, 22)
#: The next task number. A number is unique in its root project.
_NUMBER = iter(range(1, 10_000))


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """An R8 suite that CI does not list still skips in silence (CIV-33c-2)."""
    assert "tests/unit/test_team_digest_r8.py" in r8_lists.must_run()


# ── The fixtures ────────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner, bound to *org* first."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _email(key: str) -> str:
    return f"{key}.{TAG}@digest-r8.test"


def _person(p: Any, org: str, key: str) -> str:
    row = _admin_sql(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key), n=key.title())
    _admin_sql(p, org,
               "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
               "set_by, organization_id) VALUES (CAST(:u AS uuid), 'feature:projects', 'allow', "
               "'CH-TEAM-3a R8', :m, CAST(:o AS uuid))", u=row[0], m=MAKER)
    return row[0]


def _group(p: Any, org: str, slug: str, members: list[str]) -> None:
    gid = _admin_sql(p, org,
                     "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                     "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=slug)[0]
    for uid in members:
        _admin_sql(p, org,
                   "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
                   "organization_id) VALUES (CAST(:g AS uuid), CAST(:u AS uuid), 'member', "
                   "'seed', CAST(:o AS uuid))", g=gid, u=uid)


def _project(p: Any, org: str, grants: tuple[str, ...], owner: str | None = None) -> str:
    pid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses, "
               "personal_owner) VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'board', :e, true, "
               ":own)", id=pid, e=MAKER, own=owner)
    for grant in grants:
        _admin_sql(p, org,
                   "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
                   "created_by) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :s, :e)",
                   pid=pid, s=grant, e=MAKER)
    return pid


def _task(p: Any, org: str, project: str, title: str, *, category: str = "todo",
          who: str | None = None, completed_at: str | None = None) -> str:
    status = _admin_sql(p, org,
                        "INSERT INTO pm_task_statuses (organization_id, project_id, name, "
                        "category) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :n, :c) "
                        "RETURNING id::text", pid=project, n=f"{category} {uuid.uuid4().hex[:6]}",
                        c=category)[0]
    tid = _admin_sql(p, org,
                     "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id, "
                     "created_by, organization_id, task_number, completed_at) VALUES (:t, "
                     "CAST(:pid AS uuid), CAST(:pid AS uuid), CAST(:s AS uuid), :e, "
                     "CAST(:o AS uuid), :n, CAST(:done AS timestamptz)) RETURNING id::text",
                     t=title, pid=project, s=status, e=MAKER, done=completed_at,
                     n=next(_NUMBER))[0]
    if who is not None:
        _admin_sql(p, org,
                   "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, "
                   "organization_id) VALUES (CAST(:t AS uuid), :a, :e, CAST(:o AS uuid))",
                   t=tid, a=who, e=MAKER)
    return tid


def _blocks(p: Any, org: str, blocker: str, blocked: str) -> None:
    _admin_sql(p, org,
               "INSERT INTO pm_task_links (source_task_id, target_task_id, link_type, "
               "created_by, organization_id) VALUES (CAST(:s AS uuid), CAST(:t AS uuid), "
               "'blocks', :e, CAST(:o AS uuid))", s=blocker, t=blocked, e=MAKER)


def _channel(p: Any, org: str, emails: list[str]) -> str:
    cid = _admin_sql(p, org,
                     "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                     "created_by, state) VALUES (CAST(:o AS uuid), 'email', NULL, 'Standup', "
                     ":m, 'active') RETURNING id::text", m=MAKER)[0]
    for address in emails:
        _admin_sql(p, org,
                   "INSERT INTO team_channel_participants (organization_id, channel_id, "
                   "address_kind, address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
                   "'email', :a, 'maker')", c=cid, a=address.lower())
    return cid


def _policy(p: Any, org: str, channel: str, projects: list[str]) -> None:
    _admin_sql(p, org,
               "INSERT INTO team_channel_policies (organization_id, channel_id, group_subject, "
               "scope, updated_by) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), :s, "
               "CAST(:sc AS jsonb), :m)", c=channel, s=f"group:{SALES}",
               sc=json.dumps({"apps": ["projects"], "projects": projects}), m=MAKER)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    """Org A of the module docstring: the people, the projects, the tasks,
    the channel and its policy."""
    p = promoted
    a = p.org_a
    asha = _person(p, a, "asha")
    ben = _person(p, a, "ben")
    _person(p, a, "carl")
    _group(p, a, SALES, [asha, ben])
    group = f"group:{SALES}"
    w = SimpleNamespace(p=p, a=a, dsn=p.app_url.render_as_string(hide_password=False))
    w.asha, w.ben, w.carl = _email("asha"), _email("ben"), _email("carl")
    w.p1 = _project(p, a, (group,))
    w.p2 = _project(p, a, (group,))
    w.p_asha = _project(p, a, (w.asha,))
    w.p_priv = _project(p, a, (w.asha, group), owner=w.asha)
    w.p_none = _project(p, a, ())
    # P1: the work that shows.
    w.t_done = _task(p, a, w.p1, "Shipped the brochure", category="done", who=w.ben,
                     completed_at="2026-12-21T10:00:00+00:00")
    w.t_done_old = _task(p, a, w.p1, "Shipped last week", category="done", who=w.ben,
                         completed_at="2026-12-17T10:00:00+00:00")
    w.t_focus = _task(p, a, w.p1, "Draft the launch post", category="in_progress", who=w.asha)
    w.t_blocked = _task(p, a, w.p1, "Book the venue", who=w.asha)
    w.t_blocker = _task(p, a, w.p1, "Approve the budget")
    _blocks(p, a, w.t_blocker, w.t_blocked)
    w.t_carl = _task(p, a, w.p1, "Carl's own work", category="in_progress", who=w.carl)
    # The work that never shows.
    w.t_p2 = _task(p, a, w.p2, "Board work out of the policy", category="in_progress",
                   who=w.asha)
    w.t_asha = _task(p, a, w.p_asha, "Asha alone", category="in_progress", who=w.asha)
    w.t_priv = _task(p, a, w.p_priv, "Private errand", category="in_progress", who=w.asha)
    w.t_none = _task(p, a, w.p_none, "Assigned past the grant", category="in_progress",
                     who=w.asha)
    w.channel = _channel(p, a, [w.asha, w.ben, w.carl])
    _policy(p, a, w.channel, [w.p1, w.p_asha, w.p_priv])
    w.hidden = {w.t_done_old, w.t_p2, w.t_asha, w.t_priv, w.t_none}
    yield w
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
        c.execute(text("DELETE FROM user_settings WHERE lower(user_id) LIKE :t"),
                  {"t": f"%.{TAG}@%"})
        c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
        c.execute(text("DELETE FROM pm_tasks WHERE created_by = :m"), {"m": MAKER})
        c.execute(text("DELETE FROM pm_projects WHERE created_by = :m"), {"m": MAKER})
        c.execute(text("DELETE FROM org_group WHERE slug = :s"), {"s": SALES})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@%"})


@pytest.fixture
def ns(world):
    """No line-off row at the start of each test."""
    _admin_sql(world.p, world.a, "DELETE FROM user_settings WHERE lower(user_id) LIKE :t",
               t=f"%.{TAG}@%")
    return world


async def _in(w: Any, fn: Any) -> Any:
    """Run *fn(db)* in one ``tenant_session`` of org A, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(w.dsn), tenant_session(w.a) as db:
        return await fn(db)


async def _digest(w: Any, people: list[str] | None = None) -> tuple[ChannelReadScope, dict]:
    async def _run(db: Any) -> tuple[ChannelReadScope, dict]:
        scope = await channel_read_scope(db, w.channel, w.asha)
        body = await team_digest_body(db, scope, people or [w.asha, w.ben, w.carl], DAY)
        return scope, body

    return await _in(w, _run)


def _ids(body: dict[str, Any]) -> set[str]:
    return {t["id"] for line in body["lines"] for s in ("done", "focus", "blocked")
            for t in line[s]["items"]}


def _line(body: dict[str, Any], who: str) -> dict[str, Any]:
    [line] = [x for x in body["lines"] if x["person"] == who]
    return line


# ── The digest ──────────────────────────────────────────────────────────────

@_DB_GATE
async def test_r8_the_digest_of_a_team(ns) -> None:
    """Each person gets one line: done since Monday, focus and blocked work.
    Each count is the number of rows that passed."""
    scope, body = await _digest(ns)
    assert scope.reason is None and ns.p1 in scope.projects
    assert body["day"] == "2026-12-22" and body["since"] == "2026-12-21"
    assert [x["person"] for x in body["lines"]] == [ns.asha, ns.ben, ns.carl]
    asha = _line(body, ns.asha)
    assert asha["name"] == "Asha"
    assert [t["id"] for t in asha["focus"]["items"]] == [ns.t_focus]
    assert [t["id"] for t in asha["blocked"]["items"]] == [ns.t_blocked]
    assert asha["focus"]["count"] == 1 and asha["blocked"]["count"] == 1
    assert asha["done"] == {"count": 0, "items": []}
    ben = _line(body, ns.ben)
    assert [t["id"] for t in ben["done"]["items"]] == [ns.t_done]
    assert ben["done"]["count"] == 1
    assert [t["id"] for t in _line(body, ns.carl)["focus"]["items"]] == [ns.t_carl]
    assert body["partial"] is False and body["withheld"] is False


@_DB_GATE
async def test_dw1_a_private_task_never_shows(ns) -> None:
    """Done-when 1: the policy names P_PRIV, a project of Asha's private
    tree with a grant to the group. Her task there never shows."""
    scope, body = await _digest(ns)
    assert ns.t_priv not in _ids(body)
    assert "Private errand" not in json.dumps(body)

    # The scope of CH-TEAM-1b drops P_PRIV already (the build saw it). A
    # scope that holds it proves the digest's own cut of a private tree.
    forced = ChannelReadScope(
        channel_id=scope.channel_id, reader=scope.reader,
        participants_version=scope.participants_version, reason=None,
        group_subject=scope.group_subject, projects=scope.projects | {ns.p_priv})

    async def _run(db: Any) -> dict:
        return await team_digest_body(db, forced, [ns.asha], DAY)

    body = await _in(ns, _run)
    assert ns.t_priv not in _ids(body)
    assert [t["id"] for t in _line(body, ns.asha)["focus"]["items"]] == [ns.t_focus]


@_DB_GATE
async def test_dw2_a_task_outside_the_scope_never_shows(ns) -> None:
    """Done-when 2: P2 is out of the policy, the group cannot read P_ASHA,
    and nobody reads P_NONE. Asha holds a task in each, as its assignee. The
    reader's own read would show P_ASHA and P_NONE. The digest does not."""
    scope, body = await _digest(ns)
    assert not {ns.p2, ns.p_asha, ns.p_none} & scope.projects
    assert not _ids(body) & ns.hidden
    for title in ("Board work out of the policy", "Asha alone", "Assigned past the grant",
                  "Shipped last week"):
        assert title not in json.dumps(body)


@_DB_GATE
async def test_dw3_a_member_with_the_line_off_has_no_line(ns) -> None:
    """Done-when 3: Carl turns his line off through the write of the prefs
    route, under another spelling of his address. He has no line. The others
    keep theirs."""
    from gateway.routes.shell import prefs

    spelled = ns.carl.replace("carl", "Carl")

    async def _write(db: Any) -> Any:
        return await prefs._write(db, spelled, "team_digest_line_off", True)

    stored = await _in(ns, _write)
    assert prefs.stored_prefs(stored)["team_digest_line_off"] is True
    _, body = await _digest(ns)
    assert [x["person"] for x in body["lines"]] == [ns.asha, ns.ben]
    assert ns.t_carl not in _ids(body)

    # A stored string "true" under the plain spelling hides the line too.
    _admin_sql(ns.p, ns.a, "DELETE FROM user_settings WHERE lower(user_id) = :u", u=ns.carl)
    _admin_sql(ns.p, ns.a,
               "INSERT INTO user_settings (user_id, organization_id, my_day_prefs) VALUES "
               "(:u, CAST(:o AS uuid), CAST(:v AS jsonb))", u=ns.ben,
               v=json.dumps({"team_digest_line_off": "true"}))
    _, body = await _digest(ns)
    assert [x["person"] for x in body["lines"]] == [ns.asha, ns.carl]


@_DB_GATE
async def test_dw3_the_line_comes_back_when_turned_on_under_the_other_spelling(ns) -> None:
    """Review P2-1: Ben turns his line off as ``Ben@``, then on again as
    ``ben@``. The read takes the union of every spelling, so the write of
    ``false`` must reach the row of ``Ben@`` too. His line shows again."""
    from gateway.routes.shell import prefs

    spelled = ns.ben.replace("ben", "Ben")
    assert spelled != ns.ben and spelled.lower() == ns.ben

    async def _write(who: str, value: bool) -> Any:
        async def _run(db: Any) -> Any:
            return await prefs._write(db, who, "team_digest_line_off", value)

        return await _in(ns, _run)

    await _write(spelled, True)
    _, body = await _digest(ns)
    assert ns.ben not in [x["person"] for x in body["lines"]]
    await _write(ns.ben, False)
    _, body = await _digest(ns)
    assert [x["person"] for x in body["lines"]] == [ns.asha, ns.ben, ns.carl]
    assert [t["id"] for t in _line(body, ns.ben)["done"]["items"]] == [ns.t_done]
    with ns.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT user_id, my_day_prefs -> 'team_digest_line_off' FROM user_settings "
            "WHERE lower(user_id) = :u"), {"u": ns.ben}).all()
    assert dict((r[0], r[1]) for r in rows) == {spelled: False, ns.ben: False}


@_DB_GATE
async def test_r8_a_prefs_fault_leaves_the_transaction_usable(ns, monkeypatch) -> None:
    """Review P2-2: the read of the line-off setting fails in Postgres. The
    body says ``withheld`` with no line, and the caller's transaction still
    runs the next statement. With no SAVEPOINT, Postgres aborts it."""
    from gateway.routes.shell import prefs

    monkeypatch.setattr(prefs, "_DIGEST_PREFS_SQL",
                        "SELECT lower(user_id) AS member, my_day_prefs FROM user_settings "
                        "WHERE organization_id = {org} "
                        "AND CAST(array_length(CAST(:uids AS text[]), 1) / 0 AS int) = 1")

    async def _run(db: Any) -> tuple[dict, Any]:
        scope = await channel_read_scope(db, ns.channel, ns.asha)
        body = await team_digest_body(db, scope, [ns.asha, ns.ben], DAY)
        after = (await db.execute(text(
            "SELECT count(*) FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
            {"t": ns.t_focus})).scalar()
        return body, after

    body, after = await _in(ns, _run)
    assert body["withheld"] is True and body["lines"] == []
    assert after == 1


@_DB_GATE
async def test_dw4_the_body_holds_no_label_key(ns) -> None:
    """Done-when 4: no ``pill``, ``status``, ``needs_help`` or
    ``help_reasons`` key, and no score, at any depth."""
    _, body = await _digest(ns)

    def _keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {k for v in value.values() for k in _keys(v)}
        if isinstance(value, list):
            return {k for v in value for k in _keys(v)}
        return set()

    assert body["lines"]
    assert not _keys(body) & set(LABEL_KEYS)


@_DB_GATE
async def test_r8_a_paused_channel_gives_no_line(ns) -> None:
    """An outsider pauses the channel. The scope reads nothing, so no line."""
    outsider = f"stranger.{TAG}@elsewhere.test"
    _admin_sql(ns.p, ns.a,
               "INSERT INTO team_channel_participants (organization_id, channel_id, "
               "address_kind, address, source) VALUES (CAST(:o AS uuid), CAST(:c AS uuid), "
               "'email', :a, 'maker')", c=ns.channel, a=outsider)
    try:
        scope, body = await _digest(ns)
        assert scope.paused
        assert body["lines"] == []
    finally:
        _admin_sql(ns.p, ns.a,
                   "DELETE FROM team_channel_participants WHERE channel_id = CAST(:c AS uuid) "
                   "AND address = :a", c=ns.channel, a=outsider)


@_DB_GATE
async def test_r8_the_read_of_another_org_holds_no_row(ns) -> None:
    """The scope of org A, read in a session of org B, finds no task and no
    member, so it gives no line (R5)."""
    from acb_common.db import tenant_session

    async def _scope(db: Any) -> ChannelReadScope:
        return await channel_read_scope(db, ns.channel, ns.asha)

    scope = await _in(ns, _scope)
    async with tenant_engine_scope(ns.dsn), tenant_session(ns.p.org_b) as db:
        body = await team_digest_body(db, scope, [ns.asha, ns.ben], DAY)
    assert body["lines"] == []
