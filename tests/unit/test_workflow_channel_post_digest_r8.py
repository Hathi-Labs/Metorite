"""CH-TEAM-3b — the computed post on a real Postgres (task 6435). R8.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-3,
the CH-TEAM-3b block, and the owner answer 5bdbbf8a (2026-12-22,
``report_group``). The hermetic half, with the config rule, the text, the
local day and the mutation table, is
``tests/unit/test_workflow_channel_post_digest.py``.

The database is the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``,
as its NOSUPERUSER NOBYPASSRLS role, under FORCE RLS, with two orgs. The real
seams run: ``service.start_run``, ``_hold_at_gate``, ``park_post``,
``park.park_with_decision``, ``decisions.answer_decision``,
``scheduler.scan_due_waits``, ``resume_run``, ``channel_post.run_post``,
``team_channels.digest.standup_post``, ``channel_read_scope``,
``active_memberships``, ``team_digest_body``, ``send_to_channel`` and the real
email adapter. Only the decrypt and the mail provider are fakes, so no mail
leaves the test. The clock of the step (``channel_post._now``) is fixed.

The world. Org A holds Asha (the workflow owner, with one mailbox), Ben and
Dora, the three members of the bound group, and Carl, a member of the org
who is not in the group. The channel holds all four. The policy reads P1,
and each of the four has a task there. Org B holds Bob.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflow_channel_post_digest_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

import action_broker.broker as broker
from acb_common import get_settings
from gateway.routes.projects import decisions
from gateway.routes.workflows import channel_post, park, scheduler, service, unattended
from gateway.routes.workflows.engine.graph import compile_graph
from gateway.team_channels import digest, post_levels, posts
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
SALES = f"standup{TAG}"
MAKER = f"maker.{TAG}@post-digest-r8.test"
TITLE = f"Standup floor {TAG}"
#: Tuesday 09:00 UTC. The last working day before it is Monday, 2026-12-21.
TUESDAY = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
#: Saturday.
SATURDAY = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
_WAIT = 60
_NUMBER = iter(range(1, 10_000))


def _email(key: str) -> str:
    return f"{key}.{TAG}@post-digest-r8.test"


OWNER = _email("asha")


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_workflow_channel_post_digest_r8.py" in r8_lists.must_run()


# ── The seed ───────────────────────────────────────────────────────────────

def _admin_sql(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write as the owner of the database, bound to *org* first."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.first() if result.returns_rows else None


def _admin_rows(p: Any, org: str, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        return list(c.execute(text(sql), {"o": org, **params}).fetchall())


def _person(p: Any, org: str, key: str) -> str:
    uid = _admin_sql(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :n, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key), n=key.title())[0]
    _admin_sql(p, org,
               "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
               "set_by, organization_id) VALUES (CAST(:u AS uuid), 'feature:projects', 'allow', "
               "'CH-TEAM-3b R8', 'seed', CAST(:o AS uuid))", u=uid)
    return uid


def _group(p: Any, org: str, members: list[str]) -> None:
    gid = _admin_sql(p, org,
                     "INSERT INTO org_group (organization_id, slug, display_name, created_by) "
                     "VALUES (CAST(:o AS uuid), :s, :s, 'seed') RETURNING id::text", s=SALES)[0]
    for uid in members:
        _admin_sql(p, org,
                   "INSERT INTO org_group_member (group_id, user_id, role, added_by, "
                   "organization_id) VALUES (CAST(:g AS uuid), CAST(:u AS uuid), 'member', "
                   "'seed', CAST(:o AS uuid))", g=gid, u=uid)


def _project(p: Any, org: str) -> str:
    pid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
               "VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'board', :e, true)",
               id=pid, e=MAKER)
    _admin_sql(p, org,
               "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
               "created_by) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :s, :e)",
               pid=pid, s=f"group:{SALES}", e=MAKER)
    return pid


def _task(p: Any, org: str, project: str, title: str, who: str, *, category: str,
          completed_at: str | None = None) -> str:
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
    _admin_sql(p, org,
               "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, "
               "organization_id) VALUES (CAST(:t AS uuid), :a, :e, CAST(:o AS uuid))",
               t=tid, a=who, e=MAKER)
    return tid


def _channel(p: Any, org: str, title: str, emails: list[str]) -> str:
    cid = _admin_sql(p, org,
                     "INSERT INTO team_channels (organization_id, kind, provider_id, title, "
                     "created_by, state) VALUES (CAST(:o AS uuid), 'email', NULL, :t, "
                     ":m, 'active') RETURNING id::text", t=title, m=MAKER)[0]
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


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _serialized(channel: str) -> dict:
    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
             _node("post", "channel_post", {"channel_id": channel, "digest": "standup"}),
             _node("done", "output", {"value": "end"})]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b}
             for a, b in (("start", "gate"), ("gate", "post"), ("post", "done"))]
    return compile_graph({"nodes": nodes, "edges": edges})


def _workflow(p: Any, org: str, owner: str, serialized: dict) -> str:
    wid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO workflows (id, name, description, owner_email, status, "
               "latest_version, organization_id) VALUES (:id, 'Standup', '', :ow, 'published', "
               "1, CAST(:o AS uuid))", id=wid, ow=owner)
    _admin_sql(p, org,
               "INSERT INTO workflow_versions (workflow_id, version, serialized, published_by, "
               "organization_id) VALUES (:w, 1, CAST(:s AS jsonb), 'seed', CAST(:o AS uuid))",
               w=wid, s=json.dumps(serialized))
    return wid


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 - a fixture
    p = promoted
    a, b = p.org_a, p.org_b
    asha, ben, dora = (_person(p, a, k) for k in ("asha", "ben", "dora"))
    _person(p, a, "carl")
    _person(p, b, "bob")
    _group(p, a, [asha, ben, dora])
    w = SimpleNamespace(p=p, a=a, b=b, dsn=p.app_url.render_as_string(hide_password=False),
                        asha=asha)
    w.p1 = _project(p, a)
    w.t_done = _task(p, a, w.p1, "Shipped the brochure", _email("asha"), category="done",
                     completed_at="2026-12-21T10:00:00+00:00")
    w.t_asha = _task(p, a, w.p1, "Draft the launch post", _email("asha"),
                     category="in_progress")
    w.t_ben = _task(p, a, w.p1, "Call the bank", _email("ben"), category="in_progress")
    w.t_dora = _task(p, a, w.p1, "Book the venue", _email("dora"), category="in_progress")
    w.t_carl = _task(p, a, w.p1, "Carl's own errand", _email("carl"), category="in_progress")
    w.ch = _channel(p, a, TITLE, [_email(k) for k in ("asha", "ben", "dora", "carl")])
    _policy(p, a, w.ch, [w.p1])
    _admin_sql(p, a,
               "INSERT INTO email_accounts (user_id, provider, email_address, "
               "credentials_encrypted, sync_enabled, organization_id) VALUES (:u, 'microsoft', "
               ":a, :b, true, CAST(:o AS uuid))",
               u=OWNER, a=f"box-{TAG}@box.post-digest-r8.test", b=f"box-asha-{TAG}")
    w.serialized = _serialized(w.ch)
    w.wf = _workflow(p, a, OWNER, w.serialized)
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM workflows WHERE owner_email LIKE :t"), {"t": f"%.{TAG}@%"})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM pm_tasks WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM pm_projects WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM email_accounts WHERE credentials_encrypted LIKE :t"),
                      {"t": f"%-{TAG}"})
            c.execute(text("DELETE FROM user_settings WHERE lower(user_id) LIKE :t"),
                      {"t": f"%.{TAG}@%"})
            c.execute(text("DELETE FROM org_group WHERE slug = :s"), {"s": SALES})


class _Provider:
    """A fake provider that records each send. No mail leaves the test."""

    def __init__(self, state: dict[str, Any], blob: str) -> None:
        self.state = state
        self.blob = blob
        self.last_refused: list[str] = []

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    async def send_message(self, **kw: Any) -> str:
        self.state["sends"].append((self.blob, kw))
        return f"provider-{len(self.state['sends'])}"


def _clean(w: Any) -> None:
    for org in (w.a, w.b):
        with w.p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM workflow_runs"))
            c.execute(text("DELETE FROM pm_decisions"))
            c.execute(text("DELETE FROM pm_tasks WHERE source = 'automation'"))
            c.execute(text("DELETE FROM team_channel_posts"))
            c.execute(text("DELETE FROM workflow_channel_post_levels"))
            c.execute(text("DELETE FROM org_settings WHERE key = ANY(CAST(:k AS text[]))"),
                      {"k": [posts.PAUSE_KEY, post_levels.CAP_KEY, "work_schedule"]})
            c.execute(text("DELETE FROM user_settings WHERE lower(user_id) LIKE :t"),
                      {"t": f"%.{TAG}@%"})
            c.execute(text("UPDATE app_user SET status = 'active' WHERE email LIKE :t"),
                      {"t": f"%.{TAG}@%"})


@pytest.fixture
def w(world, monkeypatch):
    """The three lists on for org A only, the fake provider, the broker spy,
    a clock on Tuesday 09:00 UTC, and nothing left from the last test."""
    from gateway.routes.email import core
    from gateway.team_channels.email_adapter import unregister_email_adapter

    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", world.a, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", world.a, raising=False)
    monkeypatch.setattr(settings, "auto_park_orgs", "", raising=False)
    monkeypatch.delenv("WORKFLOW_SCHEDULER_ENABLED", raising=False)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=world.a))
    world.state = {"sends": []}
    monkeypatch.setattr(core, "_decrypt_credentials", lambda blob: ({"blob": blob}, None))
    monkeypatch.setattr(core, "_instantiate_provider",
                        lambda name, creds: _Provider(world.state, creds["blob"]))
    world.proposals = []

    async def _submit(proposal: Any) -> dict:
        world.proposals.append(proposal)
        return {"action_id": str(uuid.uuid4())}

    monkeypatch.setattr(broker, "submit", _submit)
    world.now = TUESDAY
    monkeypatch.setattr(channel_post, "_now", lambda: world.now)
    unregister_email_adapter()
    _clean(world)
    yield world
    unregister_email_adapter()


# ── The steps of a test ────────────────────────────────────────────────────

async def _drain() -> None:
    for prefix in (("workflow-run:", "workflow-resume:"), (channel_post.REPORT_TASK_PREFIX,)):
        tasks = [t for t in asyncio.all_tasks() if t.get_name().startswith(prefix)]
        if tasks:
            await asyncio.wait(tasks, timeout=30)


async def _on_app(w: Any, body: Any) -> Any:
    async with tenant_engine_scope(w.dsn):
        try:
            return await asyncio.wait_for(body(), _WAIT)
        finally:
            await _drain()


async def _start(w: Any, serialized: dict | None = None, version: int = 1) -> str:
    async def body() -> str:
        return await service.start_run(
            workflow_id=w.wf, workflow_name="Standup", version=version,
            serialized=serialized or w.serialized, trigger_kind="schedule",
            trigger_payload={"x": 1}, started_by="scheduler", organization_id=w.a)

    return await _on_app(w, body)


def _run(w: Any, run_id: str) -> Any:
    return _admin_sql(w.p, w.a, "SELECT status, error, node_results FROM workflow_runs "
                                "WHERE id = CAST(:r AS uuid)", r=run_id)


def _results(w: Any, run_id: str) -> dict:
    raw = _run(w, run_id).node_results
    return raw if isinstance(raw, dict) else json.loads(raw or "{}")


def _decisions(w: Any, run_id: str) -> list[Any]:
    return _admin_rows(w.p, w.a, "SELECT * FROM pm_decisions WHERE payload ->> 'run_id' = :r",
                       r=run_id)


def _posts(w: Any) -> list[Any]:
    return _admin_rows(w.p, w.a, "SELECT * FROM team_channel_posts ORDER BY created_at")


def _pauses(w: Any, run_id: str) -> list[Any]:
    return _admin_rows(w.p, w.a, "SELECT id FROM workflow_run_pauses "
                                 "WHERE run_id = CAST(:r AS uuid)", r=run_id)


def _principal(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:projects"]), organization_id=org)


async def _answer(w: Any, decision_id: str) -> None:
    from gateway.db import tenant_session

    async def body() -> Any:
        async with tenant_session(w.a) as db:
            return await decisions.answer_decision(
                db, _principal(OWNER, w.a), str(decision_id), "yes", None)

    await _on_app(w, body)


async def _scan(w: Any) -> int:
    return await _on_app(w, lambda: scheduler.scan_due_waits(None))


def _schedule(w: Any, policy: dict) -> None:
    _admin_sql(w.p, w.a, "INSERT INTO org_settings (organization_id, key, value) VALUES "
                         "(CAST(:o AS uuid), 'work_schedule', CAST(:v AS jsonb))",
               v=json.dumps(policy))


def _person_lines(body: str) -> list[str]:
    return [line for line in body.split("\n") if " — done: " in line]


def _payload(made: Any) -> dict:
    return made.payload if isinstance(made.payload, dict) else json.loads(made.payload)


# ── Done-when 1 and 3: one post, three lines, the exact text ───────────────

async def test_dw1_a_team_of_three_gets_one_post_with_three_lines(w) -> None:
    """The run parks with the computed text. The text holds one line for
    each member of the bound group, and Carl, who is not in the group, has
    no line. After the yes, ONE mail goes with that text."""
    run_id = await _start(w)
    assert _run(w, run_id).status == "paused", _run(w, run_id)
    [made] = _decisions(w, run_id)
    sent_text = _payload(made)[park.POST_TEXT]
    lines = _person_lines(sent_text)
    assert sent_text.split("\n")[0] == "Standup for 2026-12-22"
    assert [line.split(" — ")[0] for line in lines] == ["Asha", "Ben", "Dora"]
    assert lines[0] == ("Asha — done: 1 (Shipped the brochure), focus: 1 (Draft the launch "
                        "post), blocked: none")
    assert "Carl" not in sent_text and "errand" not in sent_text
    await _answer(w, made.id)
    await _scan(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    [(blob, sent)] = w.state["sends"]
    assert blob == f"box-asha-{TAG}" and sent["subject"] == TITLE
    assert sent["body_text"].startswith(sent_text)
    assert len(_person_lines(sent["body_text"])) == 3
    [row] = _posts(w)
    assert (row.state, row.level, str(row.decision_id)) == ("sent", "ask_each_run",
                                                           str(made.id))
    out = _results(w, run_id)["post"]["output"]
    assert out["digest"] == "standup" and "text" not in out
    assert "Shipped the brochure" not in json.dumps(_results(w, run_id))
    assert w.proposals == []


async def _compute_now(w: Any) -> digest.DigestPost:
    """The standup that a new computation gives now, on a real session."""
    from gateway.db import tenant_session

    async def body() -> Any:
        async with tenant_session(w.a) as db:
            return await digest.standup_post(db, w.ch, OWNER, now=w.now)

    return await _on_app(w, body)


async def test_dw3_the_card_shows_the_text_and_the_yes_sends_it(w, monkeypatch) -> None:
    """The subject task shows the whole text, and the payload binds it. A
    task that changes between the park and the yes does not change the
    post: the yes sends the text that the owner saw, byte for byte. The
    clock stays on the working day of the park, so a new computation at the
    yes would give another text that is not empty. The yes computes nothing."""
    run_id = await _start(w)
    [made] = _decisions(w, run_id)
    shown = _payload(made)[park.POST_TEXT]
    assert _payload(made)[park.POST_DAY] == "2026-12-22"
    [task] = _admin_rows(w.p, w.a, "SELECT description FROM pm_tasks WHERE id = :t",
                         t=made.subject_id)
    assert shown in task.description and TITLE in task.description
    assert made.question.startswith(f'Post to "{TITLE}": "Standup for 2026-12-22')
    _admin_sql(w.p, w.a, "UPDATE pm_tasks SET title = 'Renamed after the park' WHERE id = :t",
               t=w.t_ben)
    try:
        fresh = await _compute_now(w)
        assert fresh.text and fresh.text != shown and "Renamed after the park" in fresh.text
        bodies: list[Any] = []
        real_body = digest.team_digest_body

        async def _spy(*a: Any, **k: Any) -> Any:
            bodies.append(1)
            return await real_body(*a, **k)

        monkeypatch.setattr(digest, "team_digest_body", _spy)
        await _answer(w, made.id)
        await _scan(w)
    finally:
        _admin_sql(w.p, w.a, "UPDATE pm_tasks SET title = 'Call the bank' WHERE id = :t",
                   t=w.t_ben)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    assert bodies == [], "the yes computed the standup again"
    [(_blob, sent)] = w.state["sends"]
    assert sent["body_text"] == shown
    assert "Renamed after the park" not in sent["body_text"]


async def test_a_yes_on_a_later_day_sends_nothing(w) -> None:
    """P2 of the review. The run parks on Friday, and the owner says yes on
    Monday. The text tells of Friday, so no mail goes. The run fails with
    ``digest_stale``, and the ledger holds one ``refused`` row."""
    w.now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)  # Friday
    run_id = await _start(w)
    [made] = _decisions(w, run_id)
    assert _payload(made)[park.POST_DAY] == "2026-12-18"
    w.now = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)  # Monday
    await _answer(w, made.id)
    await _scan(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(digest_stale)" in run.error, run
    assert w.state["sends"] == []
    [row] = _posts(w)
    assert (row.state, row.reason) == ("refused", channel_post.DIGEST_STALE)


async def _climb(w: Any) -> None:
    """The admin allows Act and report, and Asha moves the step up."""
    from acb_auth import UserContext, UserRole, build_access
    from acb_common.db import bind_tenant, release_tenant
    from gateway.db import tenant_session
    from gateway.routes.workflows import channel_post_level as route

    class _Request:
        async def json(self) -> Any:
            return {"level": post_levels.ACT_AND_REPORT}

    async def climb() -> Any:
        async with tenant_session(w.a) as db:
            await post_levels.set_cap(db, level=post_levels.ACT_AND_REPORT, by="admin@a.test")
        token = bind_tenant(w.a)
        try:
            user = UserContext(email=OWNER, role=UserRole.EMPLOYEE,
                               access=build_access(["feature:workflows"]), organization_id=w.a)
            return await route.put_channel_post_level(w.wf, "post", _Request(), user)
        finally:
            release_tenant(token)

    done = await _on_app(w, climb)
    assert done["level"] == post_levels.ACT_AND_REPORT, done


async def test_act_and_report_posts_at_once_and_reports_the_exact_text(w) -> None:
    """The owner answer: at Act and report a computed standup posts at once,
    and the report after the run holds the exact text that went."""
    await _climb(w)
    run_id = await _start(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    assert _decisions(w, run_id) == []
    [(_blob, sent)] = w.state["sends"]
    body = sent["body_text"]
    assert len(_person_lines(body)) == 3
    [row] = _posts(w)
    assert (row.state, row.level, row.decision_id) == ("sent", "act_and_report", None)
    assert row.reported_at is not None and row.digest_text is None, "the report kept the text"
    [report] = _admin_rows(
        w.p, w.a,
        "SELECT t.title, t.description FROM pm_tasks t JOIN pm_projects p "
        "ON p.id = t.project_id WHERE p.personal_owner = :ow AND t.source = 'automation' "
        "AND t.title LIKE 'Posted to%'", ow=OWNER)
    posted = body.split("\n")[: 4]
    assert "\n".join(posted) in report.description
    assert channel_post.DIGEST_LABELS["standup"] not in report.description


async def test_act_and_report_a_lost_report_comes_from_the_sweep_with_the_text(
    w, monkeypatch,
) -> None:
    """CH-TEAM-3d (task 6437, migration 795). The real standup posts at Act
    and report, and the process stops before the report. The ledger row
    holds the exact text that went, so the sweep files it to Asha."""
    monkeypatch.setattr(channel_post, "_spawn_report", lambda *_a, **_k: None)
    await _climb(w)
    run_id = await _start(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    [(_blob, sent)] = w.state["sends"]
    [row] = _posts(w)
    assert (row.state, row.level, row.reported_at) == ("sent", "act_and_report", None)
    assert len(_person_lines(row.digest_text)) == 3
    assert channel_post.post_text(channel_post.PinnedPost(
        channel_id=w.ch, text=row.digest_text, refs=())) in sent["body_text"]
    _admin_sql(w.p, w.a, "UPDATE team_channel_posts SET updated_at = now() - interval '11 minutes'")
    assert await _on_app(w, scheduler.scan_channel_reports) == 1
    [report] = _admin_rows(
        w.p, w.a,
        "SELECT t.title, t.description FROM pm_tasks t JOIN pm_projects p "
        "ON p.id = t.project_id WHERE p.personal_owner = :ow AND t.source = 'automation' "
        "AND t.title LIKE 'Posted to%'", ow=OWNER)
    assert row.digest_text in report.description
    assert channel_post.REPORT_NO_DIGEST_TEXT not in report.description
    assert channel_post.DIGEST_LABELS["standup"] not in report.description
    assert _posts(w)[0].digest_text is None, "the swept report kept the text"


async def test_an_ask_each_run_row_keeps_no_text(w) -> None:
    """CH-TEAM-3d, review P3. At Ask each run the decision holds the text
    that the owner approved, so the ledger row of the real standup keeps
    NULL."""
    run_id = await _start(w)
    [made] = _decisions(w, run_id)
    await _answer(w, made.id)
    await _scan(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    assert len(w.state["sends"]) == 1
    [row] = _posts(w)
    assert (row.state, row.level, row.digest_text) == ("sent", "ask_each_run", None)
    assert row.decision_id is not None


# ── Done-when 2: no post on a day that is not a working day ────────────────

@pytest.mark.parametrize("case", ["weekend", "holiday", "local_weekend"])
async def test_dw2_no_post_on_a_day_off(w, case: str) -> None:
    """A Saturday, a holiday of the org, and a Friday evening in UTC that is
    Saturday in the org's own zone. The run ends ``succeeded`` with no park,
    no decision, no ledger row and no mail, and the node result names the
    reason."""
    if case == "weekend":
        w.now = SATURDAY
        day = "2026-12-26"
    elif case == "holiday":
        _schedule(w, {"holidays": ["2026-12-22"]})
        day = "2026-12-22"
    else:
        _schedule(w, {"default_timezone": "Asia/Kolkata"})
        w.now = datetime(2026, 12, 25, 19, 0, tzinfo=UTC)
        day = "2026-12-26"
    run_id = await _start(w)
    run = _run(w, run_id)
    assert (run.status, run.error) == ("succeeded", None), run
    assert _decisions(w, run_id) == [] and _pauses(w, run_id) == []
    assert _posts(w) == [] and w.state["sends"] == []
    out = _results(w, run_id)["post"]["output"]
    assert out == channel_post.skip_result(digest.NOT_A_WORKING_DAY, day)
    assert "not a working day" in out["reason"]


# ── The other fences ───────────────────────────────────────────────────────

async def test_a_member_with_the_line_off_is_not_in_the_post(w) -> None:
    _admin_sql(w.p, w.a,
               "INSERT INTO user_settings (user_id, organization_id, my_day_prefs) VALUES "
               "(:u, CAST(:o AS uuid), CAST(:v AS jsonb))", u=_email("dora"),
               v=json.dumps({"team_digest_line_off": True}))
    run_id = await _start(w)
    [made] = _decisions(w, run_id)
    lines = _person_lines(_payload(made)[park.POST_TEXT])
    assert [line.split(" — ")[0] for line in lines] == ["Asha", "Ben"]


async def test_a_withheld_body_posts_nothing(w, monkeypatch) -> None:
    """The read of the line-off setting fails. The body is withheld, so the
    run ends with no park and no post."""
    from gateway.routes.shell import prefs

    async def _broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("the settings read failed")

    monkeypatch.setattr(prefs, "digest_lines_off", _broken)
    run_id = await _start(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    assert _decisions(w, run_id) == [] and _posts(w) == [] and w.state["sends"] == []
    assert _results(w, run_id)["post"]["output"]["skipped"] == digest.DIGEST_WITHHELD


async def test_a_post_with_no_line_posts_nothing(w) -> None:
    """Each member of the group left the line out. No empty standup goes."""
    for key in ("asha", "ben", "dora"):
        _admin_sql(w.p, w.a,
                   "INSERT INTO user_settings (user_id, organization_id, my_day_prefs) VALUES "
                   "(:u, CAST(:o AS uuid), CAST(:v AS jsonb))", u=_email(key),
                   v=json.dumps({"team_digest_line_off": True}))
    run_id = await _start(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    assert _decisions(w, run_id) == [] and w.state["sends"] == []
    assert _results(w, run_id)["post"]["output"]["skipped"] == digest.DIGEST_EMPTY


async def test_a_scope_that_reads_nothing_fails_the_run_with_no_park(w) -> None:
    """A member of the channel left the org, so the audience pauses the
    channel. This is no skip: the run fails with words, as a refusal does."""
    _admin_sql(w.p, w.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e",
               e=_email("dora"))
    run_id = await _start(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(digest_no_scope)" in run.error, run
    assert _decisions(w, run_id) == [] and _posts(w) == [] and w.state["sends"] == []


@pytest.mark.parametrize("case", ["no_feature", "unreadable_project"])
async def test_a_scope_with_no_project_fails_the_run_with_no_park(w, case: str) -> None:
    """P1 of the review. The scope has no reason, and it reads no project:
    the owner lost ``feature:projects``, or the policy names only a project
    that the group cannot read. The run fails with ``digest_no_scope``. It
    does not end as a success with an empty body."""
    if case == "no_feature":
        _admin_sql(w.p, w.a, "DELETE FROM user_permission_override WHERE user_id = "
                             "CAST(:u AS uuid) AND permission = 'feature:projects'", u=w.asha)
    else:
        _admin_sql(w.p, w.a, "UPDATE team_channel_policies SET scope = CAST(:sc AS jsonb) "
                             "WHERE channel_id = CAST(:c AS uuid)", c=w.ch,
                   sc=json.dumps({"apps": ["projects"], "projects": [str(uuid.uuid4())]}))
    try:
        run_id = await _start(w)
        run = _run(w, run_id)
    finally:
        if case == "no_feature":
            _admin_sql(w.p, w.a,
                       "INSERT INTO user_permission_override (user_id, permission, effect, "
                       "reason, set_by, organization_id) VALUES (CAST(:u AS uuid), "
                       "'feature:projects', 'allow', 'CH-TEAM-3b R8', 'seed', "
                       "CAST(:o AS uuid))", u=w.asha)
        else:
            _admin_sql(w.p, w.a, "UPDATE team_channel_policies SET scope = CAST(:sc AS jsonb) "
                                 "WHERE channel_id = CAST(:c AS uuid)", c=w.ch,
                       sc=json.dumps({"apps": ["projects"], "projects": [w.p1]}))
    assert run.status == "failed" and "(digest_no_scope)" in run.error, run
    assert _decisions(w, run_id) == [] and _posts(w) == [] and w.state["sends"] == []


# ── The 2d offer of a computed post ────────────────────────────────────────

async def _approved(w: Any, serialized: dict | None = None, version: int = 1) -> str:
    """One run that parks, gets the owner's yes and sends."""
    run_id = await _start(w, serialized, version)
    [made] = _decisions(w, run_id)
    await _answer(w, made.id)
    await _scan(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    return run_id


def _offers(w: Any) -> list[Any]:
    return _admin_rows(
        w.p, w.a,
        "SELECT t.title, t.description FROM pm_tasks t JOIN pm_projects p "
        "ON p.id = t.project_id WHERE p.personal_owner = :ow AND t.source = 'automation' "
        "AND t.title LIKE 'Let %' ORDER BY t.created_at", ow=OWNER)


async def test_the_offer_counts_five_standups_with_new_texts_and_an_edit_resets_it(w) -> None:
    """F2 of the review. Each approved standup has another text, because a
    task changes its title before each run. The digest binds the config
    (the label), so five in a row are a streak, and Mira offers once. Then an
    edit of the config (a ref added) starts a new row: four more runs bring
    no second offer, and the fifth brings it. The channel takes ten posts,
    its daily cap."""
    from gateway.db import tenant_session

    async def cap() -> Any:
        async with tenant_session(w.a) as db:
            await post_levels.set_cap(db, level=post_levels.ACT_AND_REPORT, by="admin@a.test")

    await _on_app(w, cap)
    edited = compile_graph({
        "nodes": [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
                  _node("post", "channel_post", {"channel_id": w.ch, "digest": "standup",
                                                 "refs": [{"kind": "task", "id": w.t_asha}]}),
                  _node("done", "output", {"value": "end"})],
        "edges": [{"id": f"{a}->{b}", "source": a, "target": b}
                  for a, b in (("start", "gate"), ("gate", "post"), ("post", "done"))]})
    try:
        for n in range(5):
            _admin_sql(w.p, w.a, "UPDATE pm_tasks SET title = :t WHERE id = :id",
                       t=f"Call the bank, try {n}", id=w.t_ben)
            await _approved(w)
        rows = _posts(w)
        assert len(rows) == 5 and len({r.post_digest for r in rows}) == 1
        texts = [kw["body_text"] for _blob, kw in w.state["sends"]]
        assert len(set(texts)) == 5, "the five texts are not different"
        [made] = _offers(w)
        assert made.title == 'Let "Standup" post with no ask?'
        assert channel_post.DIGEST_LABELS["standup"] in made.description
        assert "Call the bank" not in made.description
        _admin_sql(w.p, w.a,
                   "INSERT INTO workflow_versions (workflow_id, version, serialized, "
                   "published_by, organization_id) VALUES (:w, 2, CAST(:s AS jsonb), 'seed', "
                   "CAST(:o AS uuid))", w=w.wf, s=json.dumps(edited))
        _admin_sql(w.p, w.a, "UPDATE workflows SET latest_version = 2 WHERE id = :w", w=w.wf)
        for n in range(4):
            _admin_sql(w.p, w.a, "UPDATE pm_tasks SET title = :t WHERE id = :id",
                       t=f"Call the bank, edit {n}", id=w.t_ben)
            await _approved(w, edited, 2)
        assert len({r.post_digest for r in _posts(w)}) == 2
        assert len(_offers(w)) == 1, "an offer came before five runs of the new config"
        await _approved(w, edited, 2)
        assert len(_offers(w)) == 2, "the edit did not start a new row"
    finally:
        _admin_sql(w.p, w.a, "UPDATE pm_tasks SET title = 'Call the bank' WHERE id = :t",
                   t=w.t_ben)
        _admin_sql(w.p, w.a, "UPDATE workflows SET latest_version = 1 WHERE id = :w", w=w.wf)
        _admin_sql(w.p, w.a, "DELETE FROM workflow_runs WHERE workflow_id = :w", w=w.wf)
        _admin_sql(w.p, w.a, "DELETE FROM workflow_versions WHERE workflow_id = :w "
                             "AND version = 2", w=w.wf)


async def test_org_b_never_reads_the_people_of_org_a(w) -> None:
    """The org of the group read comes from the bound session. Bound to org
    B, the group of org A has no member."""
    from gateway.db import tenant_session
    from gateway.team_channels.read_scope import ChannelReadScope

    scope = ChannelReadScope(channel_id=w.ch, reader=OWNER, participants_version=1,
                             reason=None, group_subject=f"group:{SALES}")

    async def body() -> tuple[list[str], list[str]]:
        async with tenant_session(w.b) as db:
            b = await digest.bound_group_people(db, scope)
        async with tenant_session(w.a) as db:
            a = await digest.bound_group_people(db, scope)
        return b, a

    in_b, in_a = await _on_app(w, body)
    assert in_b == []
    assert in_a == sorted(_email(k) for k in ("asha", "ben", "dora"))
