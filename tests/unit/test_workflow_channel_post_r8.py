"""CH-TEAM-2b — the step ``channel.post`` on a real Postgres (task 6008). R8.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the
CH-TEAM-2 block and ``CH-TEAM-2b``. The hermetic half, with the graph rules,
the palette gate, the source scans and the mutation table, is
``tests/unit/test_workflow_channel_post.py``.

The database is the phase-4 catalog of ``test_h3_rls_promotion_rehearsal``,
as its NOSUPERUSER NOBYPASSRLS role, under FORCE RLS, with two orgs. The real
seams run: ``service.start_run``, ``_hold_at_gate``, ``park.park_with_decision``,
``decisions.answer_decision``, ``scheduler.scan_due_waits``, ``resume_run``,
``channel_post.run_post``, ``team_channels.posts``, ``send_to_channel`` and the
real email adapter. Only the decrypt and the mail provider are fakes, on the
pattern of ``test_team_channel_email_adapter_r8.py``, so no mail leaves the
test. The broker store is a spy that must stay empty.

The world. Org A holds Asha (the workflow owner, with one private mailbox),
Ben and Dora. The three are the members of the email channel and of the
bound group. The policy reads project P1 and not P2. Org B holds Bob and its
own channel.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_workflow_channel_post_r8.py -v -rs

Without the database each test SKIPS, and the run reads green. A skip is not
a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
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
from gateway.routes.workflows.engine.handlers import NodeExecutionError
from gateway.team_channels import posts
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
SALES = f"postsales{TAG}"
MAKER = "maker@channel-post-r8.test"
TITLE = f"Sales floor {TAG}"
TEXT = "The weekly price list is out."
_WAIT = 60


def _email(key: str) -> str:
    return f"{key}.{TAG}@channel-post-r8.test"


OWNER = _email("asha")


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
                     "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=_email(key))[0]
    _admin_sql(p, org,
               "INSERT INTO user_permission_override (user_id, permission, effect, reason, "
               "set_by, organization_id) VALUES (CAST(:u AS uuid), 'feature:projects', 'allow', "
               "'CH-TEAM-2b R8', 'seed', CAST(:o AS uuid))", u=uid)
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


def _project_with_task(p: Any, org: str, title: str) -> tuple[str, str]:
    pid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO pm_projects (id, organization_id, name, created_by, owns_statuses) "
               "VALUES (CAST(:id AS uuid), CAST(:o AS uuid), 'board', :e, true)",
               id=pid, e=MAKER)
    _admin_sql(p, org,
               "INSERT INTO pm_project_grants (organization_id, project_id, subject, "
               "created_by) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), :s, :e)",
               pid=pid, s=f"group:{SALES}", e=MAKER)
    status = _admin_sql(p, org,
                        "INSERT INTO pm_task_statuses (organization_id, project_id, name, "
                        "category) VALUES (CAST(:o AS uuid), CAST(:pid AS uuid), 'Open', 'todo') "
                        "RETURNING id::text", pid=pid)[0]
    task = _admin_sql(p, org,
                      "INSERT INTO pm_tasks (title, project_id, root_project_id, status_id, "
                      "created_by, organization_id, task_number) VALUES (:t, CAST(:pid AS uuid), "
                      "CAST(:pid AS uuid), CAST(:s AS uuid), :e, CAST(:o AS uuid), 1) "
                      "RETURNING id::text", t=title, pid=pid, s=status, e=MAKER)[0]
    return pid, task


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


def _mailbox(p: Any, org: str, owner: str, blob: str) -> None:
    _admin_sql(p, org,
               "INSERT INTO email_accounts (user_id, provider, email_address, "
               "credentials_encrypted, sync_enabled, organization_id) VALUES (:u, 'microsoft', "
               ":a, :b, true, CAST(:o AS uuid))",
               u=owner, a=f"{blob}@box.channel-post-r8.test", b=blob)


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _serialized(channel: str, refs: list[str], body: str = TEXT) -> dict:
    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
             _node("post", "channel_post", {"channel_id": channel, "text": body,
                                            "refs": [{"kind": "task", "id": r} for r in refs]}),
             _node("done", "output", {"value": "end"})]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b}
             for a, b in (("start", "gate"), ("gate", "post"), ("post", "done"))]
    return compile_graph({"nodes": nodes, "edges": edges})


def _workflow(p: Any, org: str, owner: str, name: str, serialized: dict) -> str:
    wid = str(uuid.uuid4())
    _admin_sql(p, org,
               "INSERT INTO workflows (id, name, description, owner_email, status, "
               "latest_version, organization_id) VALUES (:id, :n, '', :ow, 'published', 1, "
               "CAST(:o AS uuid))", id=wid, n=name, ow=owner)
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
    bob = _person(p, b, "bob")
    _group(p, a, [asha, ben, dora])
    _group(p, b, [bob])
    w = SimpleNamespace(p=p, a=a, b=b, dsn=p.app_url.render_as_string(hide_password=False))
    w.p1, w.t1 = _project_with_task(p, a, "Ship the brochure")
    w.p2, w.t2 = _project_with_task(p, a, "Price list draft")
    w.members = sorted(_email(k) for k in ("asha", "ben", "dora"))
    w.ch = _channel(p, a, TITLE, [_email("dora"), _email("asha"), _email("ben")])
    _policy(p, a, w.ch, [w.p1])
    w.ch_b = _channel(p, b, "B floor", [_email("bob")])
    _mailbox(p, a, OWNER, f"box-asha-{TAG}")
    w.serialized = _serialized(w.ch, [w.t1, w.t2])
    w.wf = _workflow(p, a, OWNER, "Weekly post", w.serialized)
    yield w
    for org in (a, b):
        with p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM workflows WHERE owner_email LIKE :t"), {"t": f"%.{TAG}@%"})
            c.execute(text("DELETE FROM team_channels WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM pm_projects WHERE created_by = :m"), {"m": MAKER})
            c.execute(text("DELETE FROM email_accounts WHERE credentials_encrypted LIKE :t"),
                      {"t": f"%-{TAG}"})
            c.execute(text("DELETE FROM org_group WHERE slug = :s"), {"s": SALES})


class _Provider:
    """A fake provider that records each send. No mail leaves the test."""

    def __init__(self, state: dict[str, Any], blob: str) -> None:
        self.state = state
        self.blob = blob
        self.last_refused: list[str] = []

    def _look(self) -> None:
        """Keep the count of the connections that are out of the pool now."""
        from acb_common.db import get_engine

        self.state["open"].append(get_engine().sync_engine.pool.checkedout())

    async def authenticate(self) -> bool:
        self._look()
        return True

    def credentials_dirty(self) -> bool:
        return False

    async def send_message(self, **kw: Any) -> str:
        self._look()
        self.state["sends"].append((self.blob, kw))
        if self.state["during"] is not None:
            await self.state["during"]()
        return f"provider-{len(self.state['sends'])}"


@pytest.fixture
def w(world, monkeypatch):
    """The three lists on for org A only. The fake provider, the broker spy,
    and no run, decision, post or pause left from the last test."""
    from gateway.routes.email import core
    from gateway.team_channels.email_adapter import unregister_email_adapter

    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", world.a, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", world.a, raising=False)
    monkeypatch.setattr(settings, "auto_park_orgs", "", raising=False)
    monkeypatch.delenv("WORKFLOW_SCHEDULER_ENABLED", raising=False)
    world.listed = world.a
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=world.listed))
    world.state = {"sends": [], "open": [], "during": None}
    monkeypatch.setattr(core, "_decrypt_credentials", lambda blob: ({"blob": blob}, None))
    monkeypatch.setattr(core, "_instantiate_provider",
                        lambda name, creds: _Provider(world.state, creds["blob"]))
    world.proposals = []

    async def _submit(proposal: Any) -> dict:
        world.proposals.append(proposal)
        return {"action_id": str(uuid.uuid4())}

    monkeypatch.setattr(broker, "submit", _submit)
    unregister_email_adapter()
    for org in (world.a, world.b):
        with world.p.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            c.execute(text("DELETE FROM workflow_runs"))
            c.execute(text("DELETE FROM pm_decisions"))
            c.execute(text("DELETE FROM pm_tasks WHERE source = 'automation'"))
            c.execute(text("DELETE FROM team_channel_posts"))
            c.execute(text("DELETE FROM org_settings WHERE key = :k"), {"k": posts.PAUSE_KEY})
            c.execute(text("UPDATE app_user SET status = 'active' WHERE email LIKE :t"),
                      {"t": f"%.{TAG}@%"})
            c.execute(text("UPDATE workflows SET owner_email = :o WHERE id = :w"),
                      {"o": OWNER, "w": world.wf})
    yield world
    unregister_email_adapter()


# ── The steps of a test ────────────────────────────────────────────────────

async def _drain() -> None:
    """Wait for each run, and then for each report that a run left behind.
    A post at Act and report files its report after the node (CH-TEAM-2e)."""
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


async def _start(w: Any, *, kind: str = "schedule", serialized: dict | None = None) -> str:
    async def body() -> str:
        return await service.start_run(
            workflow_id=w.wf, workflow_name="Weekly post", version=1,
            serialized=serialized or w.serialized, trigger_kind=kind,
            trigger_payload={"x": 1}, started_by="scheduler", organization_id=w.a)

    return await _on_app(w, body)


def _run(w: Any, run_id: str) -> Any:
    return _admin_sql(w.p, w.a, "SELECT status, error FROM workflow_runs "
                                "WHERE id = CAST(:r AS uuid)", r=run_id)


def _decisions(w: Any, run_id: str) -> list[Any]:
    return _admin_rows(w.p, w.a, "SELECT * FROM pm_decisions WHERE payload ->> 'run_id' = :r",
                       r=run_id)


def _posts(w: Any) -> list[Any]:
    return _admin_rows(w.p, w.a, "SELECT * FROM team_channel_posts ORDER BY created_at")


async def _park(w: Any, **kw: Any) -> tuple[str, Any]:
    run_id = await _start(w, **kw)
    assert _run(w, run_id).status == "paused", _run(w, run_id)
    [made] = _decisions(w, run_id)
    return run_id, made


def _principal(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:projects"]), organization_id=org)


async def _answer(w: Any, decision_id: str, key: str = "yes") -> None:
    from gateway.db import tenant_session

    async def body() -> Any:
        async with tenant_session(w.a) as db:
            return await decisions.answer_decision(
                db, _principal(OWNER, w.a), str(decision_id), key, None)

    await _on_app(w, body)


async def _scan(w: Any) -> int:
    return await _on_app(w, lambda: scheduler.scan_due_waits(None))


async def _park_yes_scan(w: Any, **kw: Any) -> str:
    run_id, made = await _park(w, **kw)
    await _answer(w, made.id)
    await _scan(w)
    return run_id


def _set_snapshot_text(w: Any, run_id: str, body: str) -> None:
    [pause] = _admin_rows(w.p, w.a, "SELECT id, snapshot FROM workflow_run_pauses "
                                    "WHERE run_id = CAST(:r AS uuid)", r=run_id)
    snap = pause.snapshot if isinstance(pause.snapshot, dict) else json.loads(pause.snapshot)
    for block in snap["serialized"]["blocks"]:
        if block["id"] == "post":
            block["config"]["text"] = body
    _admin_sql(w.p, w.a, "UPDATE workflow_run_pauses SET snapshot = CAST(:s AS jsonb) "
                         "WHERE id = :id", s=json.dumps(snap), id=pause.id)


def _seed_posts(w: Any, n: int, state: str = posts.SENT) -> None:
    for _ in range(n):
        _admin_sql(w.p, w.a,
                   "INSERT INTO team_channel_posts (organization_id, channel_id, workflow_id, "
                   "run_id, node_id, reader, decision_id, post_digest, state) VALUES "
                   "(CAST(:o AS uuid), CAST(:c AS uuid), CAST(:w AS uuid), gen_random_uuid(), "
                   "'post', :r, gen_random_uuid(), :d, :s)",
                   c=w.ch, w=w.wf, r=OWNER, d="0" * 64, s=state)


# ── RLS ────────────────────────────────────────────────────────────────────

def test_the_ledger_is_tenant_scoped_under_force_rls(w, app_engine) -> None:  # noqa: F811
    """R5: the app role bound to org A reads no row of org B and cannot
    write one."""
    _seed_posts(w, 1)
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.b})
        assert c.execute(text("SELECT count(*) FROM team_channel_posts")).scalar() == 0
    with pytest.raises(Exception, match="row-level security"), app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.a})
        c.execute(text(
            "INSERT INTO team_channel_posts (organization_id, channel_id, workflow_id, run_id, "
            "node_id, reader, decision_id, post_digest) VALUES (CAST(:b AS uuid), "
            "gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), 'post', 'x@y.test', "
            "gen_random_uuid(), :d)"), {"b": w.b, "d": "0" * 64})


# ── Done-when 1 and 2: the park, the answer and one mail ───────────────────

async def test_dw1_a_published_run_parks_and_one_mail_goes_to_the_three(w) -> None:
    """DW1 from a workflow. The card names the channel, and the payload
    binds the digest. After the owner's yes, the fake records ONE mail to the
    three member addresses, from Asha's private mailbox. T2 is outside the
    policy, so its line comes out of the mail (decision 4)."""
    run_id, made = await _park(w)
    assert made.decider == OWNER and made.source == "auto"
    payload = made.payload if isinstance(made.payload, dict) else json.loads(made.payload)
    assert payload[park.POST_DIGEST] == channel_post.post_digest(
        w.ch, TEXT, [("task", w.t1), ("task", w.t2)], OWNER)
    assert TITLE in made.question
    [task] = _admin_rows(w.p, w.a, "SELECT description FROM pm_tasks WHERE id = :t",
                         t=made.subject_id)
    assert TEXT in task.description and TITLE in task.description
    assert w.state["sends"] == [] and _posts(w) == []
    await _answer(w, made.id)
    await _scan(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    [(blob, sent)] = w.state["sends"]
    assert blob == f"box-asha-{TAG}"
    assert sent["to"] == w.members and sent["subject"] == TITLE
    assert sent["body_text"].startswith(TEXT)
    assert f"/projects?task={w.t1}" in sent["body_text"]
    assert w.t2 not in sent["body_text"]
    [row] = _posts(w)
    assert (row.state, row.reason, row.reader, row.node_id) == ("sent", "", OWNER, "post")
    assert str(row.run_id) == run_id and str(row.decision_id) == str(made.id)
    assert w.proposals == []


@pytest.mark.parametrize("kind", ["manual", "schedule"])
async def test_dw2_an_attended_and_an_unattended_run_each_park_for_the_owner(w, kind) -> None:
    """DW3 of the old list: an attended and an unattended run each park for
    the owner. No broker proposal, no admin-inbox card, no send."""
    run_id, made = await _park(w, kind=kind)
    assert made.decider == OWNER
    assert w.proposals == []
    assert _admin_rows(w.p, w.a, "SELECT 1 FROM pending_actions WHERE payload::text LIKE :r",
                       r=f"%{run_id}%") == []
    assert w.state["sends"] == []


# ── Done-when 3: a change after the park voids the approval ────────────────

async def test_dw3_a_changed_text_after_the_park_sends_nothing(w) -> None:
    run_id, made = await _park(w)
    _set_snapshot_text(w, run_id, TEXT + " Also the old one.")
    await _answer(w, made.id)
    await _scan(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(digest_changed)" in run.error, run
    assert w.state["sends"] == []
    [row] = _posts(w)
    assert (row.state, row.reason) == ("refused", channel_post.DIGEST_CHANGED)


async def test_dw3_a_new_owner_after_the_park_sends_nothing(w) -> None:
    """The reader is in the digest, and the decider must be the owner now."""
    run_id, made = await _park(w)
    await _answer(w, made.id)
    _admin_sql(w.p, w.a, "UPDATE workflows SET owner_email = :b WHERE id = :w",
               b=_email("ben"), w=w.wf)
    await _scan(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(not_approved)" in run.error, run
    assert w.state["sends"] == []
    [row] = _posts(w)
    assert (row.state, row.reason) == ("refused", channel_post.NOT_APPROVED)


async def test_a_reader_who_left_the_org_sends_nothing(w) -> None:
    run_id, made = await _park(w)
    await _answer(w, made.id)
    _admin_sql(w.p, w.a, "UPDATE app_user SET status = 'suspended' WHERE email = :e", e=OWNER)
    await _scan(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(reader_not_in_org)" in run.error, run
    assert w.state["sends"] == []
    [row] = _posts(w)
    assert (row.state, row.reason) == ("refused", channel_post.READER_NOT_IN_ORG)


# ── Done-when 4: the daily cap ─────────────────────────────────────────────

async def test_dw4_the_eleventh_post_of_the_day_stops_with_a_refused_row(w) -> None:
    """Nine posts today, and refused and failed rows that do not count. The
    10th post goes. The 11th stops with a ``refused`` row, and the run
    console names the cap."""
    _seed_posts(w, 8, posts.SENT)
    _seed_posts(w, 1, posts.SENDING)
    _seed_posts(w, 3, posts.REFUSED)
    _seed_posts(w, 2, posts.FAILED)
    tenth = await _park_yes_scan(w)
    assert _run(w, tenth).status == "succeeded", _run(w, tenth)
    assert len(w.state["sends"]) == 1
    eleventh = await _park_yes_scan(w)
    run = _run(w, eleventh)
    assert run.status == "failed" and "daily cap" in run.error, run
    assert "(daily_cap)" in run.error
    assert len(w.state["sends"]) == 1
    rows = [r for r in _posts(w) if str(r.run_id) == eleventh]
    assert [(r.state, r.reason) for r in rows] == [("refused", posts.CAP_REACHED)]


async def test_a_post_of_yesterday_does_not_count(w) -> None:
    _seed_posts(w, 10, posts.SENT)
    _admin_sql(w.p, w.a, "UPDATE team_channel_posts SET created_at = now() - interval '1 day'")
    run_id = await _park_yes_scan(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)


# ── Done-when 5: the pause ─────────────────────────────────────────────────

async def test_dw5_a_post_parked_before_the_pause_stays_unsent(w) -> None:
    from gateway.db import tenant_session

    run_id, made = await _park(w)

    async def pause() -> Any:
        async with tenant_session(w.a) as db:
            return await posts.set_pause(db, paused=True, by="admin@a.test")

    old, new = await _on_app(w, pause)
    assert (old.paused, new.paused) == (False, True)
    await _answer(w, made.id)
    await _scan(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(paused)" in run.error, run
    assert w.state["sends"] == []
    [row] = _posts(w)
    assert (row.state, row.reason) == ("refused", posts.PAUSED)


async def test_the_pause_of_org_a_never_pauses_org_b(w) -> None:
    from gateway.db import tenant_session

    async def go() -> tuple[bool, bool]:
        async with tenant_session(w.a) as db:
            await posts.set_pause(db, paused=True, by="admin@a.test")
        async with tenant_session(w.b) as db:
            in_b = (await posts.read_pause(db)).paused
        async with tenant_session(w.a) as db:
            in_a = (await posts.read_pause(db)).paused
        return in_a, in_b

    assert await _on_app(w, go) == (True, False)


# ── Done-when 6: one row for each post, one mail for each run ──────────────

async def test_dw6_each_post_leaves_one_row_and_a_resume_sends_no_second_mail(w) -> None:
    run_id, made = await _park(w)
    await _answer(w, made.id)
    await _scan(w)
    assert len(w.state["sends"]) == 1
    assert await _scan(w) == 0
    [pause] = _admin_rows(w.p, w.a, "SELECT id FROM workflow_run_pauses "
                                    "WHERE run_id = CAST(:r AS uuid)", r=run_id)
    parked = service.ParkedApproval(decision_id=str(made.id), pause_id=str(pause.id),
                                    gate="gate")

    async def again() -> Any:
        return await channel_post.run_post(
            organization_id=w.a, run_id=run_id, workflow_id=w.wf, node_id="post",
            serialized=w.serialized, parked=parked, test_run=False,
            owner_of=service._workflow_owner, spent=set())

    with pytest.raises(NodeExecutionError, match=r"\(duplicate\)"):
        await _on_app(w, again)
    assert len(w.state["sends"]) == 1
    assert [(r.state, str(r.run_id)) for r in _posts(w)] == [("sent", run_id)]


# ── Done-when 7 and 8: the palette gate and the text rule at run time ──────

async def test_dw7_an_org_off_the_flag_starts_no_run(w, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "team_channels_orgs", w.b, raising=False)
    with pytest.raises(service.ChannelPostRefused, match=r"\(flag_off\)"):
        await _start(w)
    assert _admin_rows(w.p, w.a, "SELECT id FROM workflow_runs") == []


async def test_dw8_a_template_in_the_pinned_text_sends_nothing(w) -> None:
    run_id, made = await _park(w)
    _set_snapshot_text(w, run_id, "Hello {{trigger.x}}")
    await _answer(w, made.id)
    await _scan(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(bad_config)" in run.error, run
    assert w.state["sends"] == [] and _posts(w) == []


async def test_a_no_answer_sends_nothing(w) -> None:
    run_id, made = await _park(w)
    await _answer(w, made.id, "no")
    await _scan(w)
    assert _run(w, run_id).status == "cancelled"
    assert w.state["sends"] == [] and _posts(w) == []


# ── Fix round 1: the lock, the end states and the cancel ───────────────────

def _facts(w: Any, run_id: str) -> Any:
    return posts.PostFacts(
        organization_id=w.a, channel_id=w.ch, workflow_id=w.wf, run_id=run_id,
        node_id="post", reader=OWNER, decision_id=str(uuid.uuid4()), digest="0" * 64)


async def _count_today(w: Any) -> int:
    from gateway.db import tenant_session

    async def body() -> int:
        async with tenant_session(w.a) as db:
            return await posts.posts_today(db, w.ch)

    return await _on_app(w, body)


async def test_two_claims_at_once_make_one_post_past_nine(w) -> None:
    """Verify round 1 (R7). Nine counted posts, then two claims of the same
    channel at once. The channel row lock makes them take turns: the first
    commits its ``sending`` row after a short sleep, and the second then
    counts ten. So exactly one may send. Without the lock, both count nine
    and the day gets an eleventh post (mutant M12)."""
    from gateway.db import tenant_session

    _seed_posts(w, 9, posts.SENT)

    async def one() -> Any:
        async with tenant_session(w.a) as db:
            claim = await posts.claim_post(db, _facts(w, str(uuid.uuid4())))
            await asyncio.sleep(0.5)
            return claim

    async def both() -> list[Any]:
        return list(await asyncio.gather(one(), one()))

    claims = await _on_app(w, both)
    assert sorted((c.state, c.reason) for c in claims) == [
        ("refused", posts.CAP_REACHED), ("sending", "")]
    assert sorted(r.state for r in _posts(w)) == ["refused", "sending"] + ["sent"] * 9
    assert await _count_today(w) == 10


# ── EM-T4a-4 slice 4d: the real adapter, with no session at the send ────────

async def test_4d_the_step_holds_no_session_while_the_mailbox_sends(w) -> None:
    """Through the whole run: the ledger row is ``sending`` and committed, and
    the pool has zero connections out at the sign-in and at the send."""
    seen: list[str] = []

    async def _during() -> None:
        seen.extend(r.state for r in _posts(w))

    w.state["during"] = _during
    run_id = await _park_yes_scan(w)
    assert _run(w, run_id).status == "succeeded", _run(w, run_id)
    assert w.state["open"] == [0, 0] and seen == [posts.SENDING]
    assert [(r.state, r.reason) for r in _posts(w)] == [("sent", "")]


async def test_4d_a_drop_or_a_cancel_during_the_real_send_ends_unsure(w, monkeypatch) -> None:
    """The mail may have gone. The row counts, and nothing sends again."""
    from gateway.routes.workflows.engine import handlers

    async def _drop() -> None:
        raise ConnectionError("the line dropped")

    async def _hang() -> None:
        await asyncio.sleep(30)

    w.state["during"] = _drop
    assert _run(w, await _park_yes_scan(w)).status == "failed"
    w.state["during"] = _hang
    monkeypatch.setitem(handlers.NODE_TIMEOUTS, "channel_post", 3.0)
    assert _run(w, await _park_yes_scan(w)).status == "failed"
    assert [(r.state, r.reason) for r in _posts(w)] == [
        ("unsure", "send_error:ConnectionError"), ("unsure", posts.CANCELLED)]
    assert len(w.state["sends"]) == 2 and await _count_today(w) == 2


class _FakeAdapter:
    """An email adapter that sends nothing. *act* says how it ends."""

    kind = "email"

    def __init__(self, act: Any) -> None:
        self.act = act
        self.calls = 0

    async def deliver_checked(self, channel: Any, message: Any, sender: str, *, db: Any) -> None:
        self.calls += 1
        await self.act()


def _use_adapter(act: Any) -> _FakeAdapter:
    from gateway.team_channels.adapters import register_adapter
    from gateway.team_channels.email_adapter import unregister_email_adapter

    unregister_email_adapter()
    fake = _FakeAdapter(act)
    register_adapter(fake)
    return fake


async def test_a_partial_send_counts_and_says_it_went(w) -> None:
    """Review P2 of round 1. The mail server refused one address, and the
    mail went to the others. The row is ``sent`` with the reason, it counts,
    and the run console does not say that nothing went (mutant M13)."""
    from gateway.team_channels.adapters import ChannelSendRefused

    async def partly() -> None:
        raise ChannelSendRefused("partial_refused:1")

    fake = _use_adapter(partly)
    run_id = await _park_yes_scan(w)
    assert fake.calls == 1
    run = _run(w, run_id)
    assert run.status == "failed" and "(partial_refused:1)" in run.error, run
    assert "went to the channel" in run.error and "Nothing was sent" not in run.error
    [row] = _posts(w)
    assert (row.state, row.reason) == ("sent", "partial_refused:1")
    assert await _count_today(w) == 1


async def test_a_send_error_after_the_claim_counts(w) -> None:
    """Review P2 of round 1. A raise inside the adapter may come after the
    mail left. The row is ``unsure``, and it counts (mutants M13 and M14)."""

    async def boom() -> None:
        raise RuntimeError("the line dropped after the send")

    _use_adapter(boom)
    run_id = await _park_yes_scan(w)
    run = _run(w, run_id)
    assert run.status == "failed" and "(send_error:RuntimeError)" in run.error, run
    assert "may have gone" in run.error
    [row] = _posts(w)
    assert (row.state, row.reason) == ("unsure", "send_error:RuntimeError")
    assert await _count_today(w) == 1


async def test_a_refusal_before_the_send_does_not_count(w) -> None:
    """The other side of M13: a refusal before the send started is
    ``failed``, and it does not count."""
    from gateway.team_channels.adapters import ChannelSendRefused

    async def not_started() -> None:
        raise ChannelSendRefused("no_mailbox")

    _use_adapter(not_started)
    run_id = await _park_yes_scan(w)
    assert _run(w, run_id).status == "failed"
    [row] = _posts(w)
    assert (row.state, row.reason) == ("failed", "no_mailbox")
    assert await _count_today(w) == 0


async def test_a_send_that_the_engine_cancels_ends_unsure_and_counts(w, monkeypatch) -> None:
    """Review P2 of round 1. The engine cancels the node at its timeout.
    ``CancelledError`` is no ``Exception``, so the cancel branch of
    ``_send`` closes the row as ``unsure`` (``cancelled``). It counts, and
    the unique key stops a second send (mutant M15)."""
    from gateway.routes.workflows.engine import handlers

    async def hang() -> None:
        await asyncio.sleep(30)

    fake = _use_adapter(hang)
    monkeypatch.setitem(handlers.NODE_TIMEOUTS, "channel_post", 1.0)
    run_id = await _park_yes_scan(w)
    assert fake.calls == 1
    run = _run(w, run_id)
    assert run.status == "failed" and "timed out" in run.error, run
    [row] = _posts(w)
    assert (row.state, row.reason) == ("unsure", posts.CANCELLED)
    assert await _count_today(w) == 1
