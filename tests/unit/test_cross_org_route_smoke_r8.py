"""MT-1j-v0 (task 2899): two organizations read every simple GET route, and
neither sees a marker of the other.

Spec: ``project-docs/specs/saas_multitenancy.md`` §11, MT-1j-v0.

The other two-organization suites call one handler or one SQL text. This one
sends real requests through ``gateway.main.app``: the internal token, the member
header, the access lookup, the tenant middleware and the route. It takes its
routes from the live route table, so a new route enters by itself.

* The database is a phase-4 promoted catalog of its own, read as a role that
  cannot bypass RLS. ``generated/04`` runs after the ladder there, so this suite
  proves nothing about the catalog of production.
* Each organization gets a marker in eight tables, and a colleague of the member
  that signs in. The rows of ``email_accounts``, ``user_settings`` and
  ``pm_task_assignees`` exist twice. The second row names the member of the OTHER
  organization, so only the tenant wall can hide it.
* A Python socket and a psycopg connection reach the scratch database only. The
  files of the agents go to a temporary folder.

One verdict for each route, the worst of the two organizations:

=============  ==============================================================
LEAK           a marker of the other organization is in the answer
ERROR          a 5xx, a time-out or an exception
REFUSED        a 3xx or a 4xx
NO EVIDENCE    a 200 without a seeded marker of its own organization
ISOLATED       a 200 with its own marker, and none of the other
EXCLUDED       not called, for the reason in ``EXCLUDED``
NOT CALLED     needs a path parameter or a required input
=============  ==============================================================

**Only ISOLATED is a proof**, and a narrow one: no seeded marker of the other
organization is in the default answer. The sweep cannot see

* a wrong count or total, or a value that is cut, hashed or changed,
* a foreign row of a table that has no marker here,
* a leak behind an optional query value, or one that only a member who is not
  the owner meets,
* the address of the owner of the other organization. The trap rows name it.

An empty answer proves nothing, so it never counts as a pass. LEAK fails for each route. The other verdicts fail only for the routes
of ``MUST_PROVE``. The report shows them all. A route behind a flag that is off
reads REFUSED. The sweep cannot read a marker inside a zip or an xlsx file.
Run it with ``-s``::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_cross_org_route_smoke_r8.py -v -rs -s

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.
"""
from __future__ import annotations

import asyncio
import errno
import json
import os
import socket
import time
import uuid
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import access as access_module
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings
from acb_graph import db as graph_db
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from tests.unit._routes import served_routes
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit._warm_gateway import warm
from tests.unit.r8_roles import alter_role
from tests.unit.test_agent_connections_r8 import _drop_database
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (_SNAPSHOT if _SNAPSHOT is not None
        else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()

_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset: R8 needs a real Postgres with "
           "pgvector. A skip here is not a pass.")

INTERNAL = "cross-org-smoke-internal-token"
_APP_ROLE = "acb_app_xorgsmoke"
_APP_PW = "xorgsmoke_scratch_pw"
#: Seconds for one request. A route that needs more is an ERROR in the report. A
#: sync route runs in a thread, and a time-out waits for the thread to end.
_REQUEST_S = 30.0
#: Seconds for the sweep. The routes after it are an ERROR. It stays under the
#: 600 s of pytest, so a slow box still gets the report.
_SWEEP_S = 400.0
_GAP = Path(__file__).with_name("tenancy_ladder_gap.json")

#: These routes must show their own marker to both organizations.
MUST_PROVE = ("/observability/runs", "/observability/avatars",
              "/email/accounts", "/tasks/settings", "/projects/tasks",
              "/projects/assigned-to-me")

#: Routes that the sweep does not call, and why. A stale entry fails.
EXCLUDED = {
    "/observability/activity/stream": "a stream with no end",
    "/crm/oauth/zoho/callback": "the return leg of an outside sign-in",
    "/integrations/api/zoho/callback": "the return leg of an outside sign-in",
    "/integrations/github/app/callback": "the return leg of an outside sign-in",
    "/integrations/mcp/oauth/callback": "the return leg of an outside sign-in",
    "/knowledge/sources/google_drive/callback": "the return leg of an outside sign-in",
    "/settings/llm/health": "calls the model providers",
}

LEAK, ERROR, REFUSED = "LEAK", "ERROR", "REFUSED"
NO_EVIDENCE, ISOLATED = "NO EVIDENCE", "ISOLATED"
#: The worst first.
_ORDER = (LEAK, ERROR, REFUSED, NO_EVIDENCE, ISOLATED)


class Answer(NamedTuple):
    """One answer of one route. ``status`` 0 is an exception or a time-out."""

    status: int
    raw: str
    note: str = ""


def verdict(answer: Answer, own: list[str], foreign: list[str]) -> str:
    """What one answer proves. A leak counts at any status."""
    if any(m in answer.raw for m in foreign):
        return LEAK
    if answer.status == 0 or answer.status >= 500:
        return ERROR
    if answer.status != 200:
        return REFUSED
    return ISOLATED if any(m in answer.raw for m in own) else NO_EVIDENCE


def _rows(raw_body: str) -> str:
    """The number of rows, when the body is a list or holds lists."""
    try:
        body = json.loads(raw_body)
    except ValueError:
        return "-"
    if isinstance(body, dict):
        lists = [v for v in body.values() if isinstance(v, list)]
        return str(sum(map(len, lists))) if lists else "-"
    return str(len(body)) if isinstance(body, list) else "-"


# ---------------------------------------------------------------------------
# The two organizations.
# ---------------------------------------------------------------------------

class Org:
    """One organization, its owner, and the strings that belong to it only."""

    def __init__(self, letter: str) -> None:
        tag = uuid.uuid4().hex[:12]
        self.slug = f"xorg-{letter}-{tag}"
        self.email = f"owner-{tag}@xorg-{letter}.test"
        self.colleague = f"colleague-{tag}@xorg-{letter}.test"
        self.project = f"xorg-project-{tag}"
        self.task = f"xorg-task-{tag}"
        self.id = ""
        self.run = f"xorg-run-{tag}"
        self.agent = f"xorg-agent-{tag}"
        self.app = f"xorg-app-{tag}"
        self.dynamic = f"xorg-dyn-{tag}"
        self.mailbox = f"xorg-box-{tag}"
        self.model = f"xorg-model-{tag}"

    def seeded(self) -> list[str]:
        """Only a stored row can put one of these in an answer."""
        return [self.run, self.agent, self.app, self.dynamic, self.mailbox, self.model,
                self.colleague, self.project, self.task]

    def secrets(self) -> list[str]:
        """What the other organization must never see. The address of the owner is
        not here: a trap row of the other organization names it on purpose."""
        return [*self.seeded(), self.id, self.slug]


def _seed(c, org: Org, other: Org) -> None:
    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org.id})

    def put(sql: str, **params: Any) -> None:
        c.execute(text(sql), {"o": org.id, **params})

    put("INSERT INTO app_user (email, display_name, organization_id, status) VALUES "
        "(:e, :e, CAST(:o AS uuid), 'active')", e=org.colleague)
    # IDENTITY_CUTOVER finds the organization of a member through these two rows.
    for member in (org.email, org.colleague):
        put("INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
            "ON CONFLICT DO NOTHING", e=member)
        put("INSERT INTO org_membership (organization_id, user_id, status) "
            "SELECT CAST(:o AS uuid), id, 'active' FROM user_identity WHERE email = :e "
            "ON CONFLICT DO NOTHING", e=member)
    put("INSERT INTO agent_run (run_id, thread_id, agent_name, user_id, status, "
        "organization_id) VALUES (:r, :r, :a, :e, 'completed', CAST(:o AS uuid))",
        r=org.run, a=org.agent, e=org.colleague)
    put("INSERT INTO agent_avatars (agent_name, config, organization_id) VALUES "
        "(:a, CAST(:c AS jsonb), CAST(:o AS uuid))",
        a=org.agent, c=json.dumps({"colour": org.agent}))
    put("INSERT INTO apps (slug, name, owner_email, workspace_path, organization_id) "
        "VALUES (:s, :s, :e, '/nonexistent/' || :s, CAST(:o AS uuid))",
        s=org.app, e=org.email)
    put("INSERT INTO dynamic_agents (name, description, organization_id) VALUES "
        "(:n, :n, CAST(:o AS uuid))", n=org.dynamic)
    project, status, task = (str(uuid.uuid4()) for _ in range(3))
    put("INSERT INTO pm_projects (id, name, created_by, owns_statuses, organization_id) "
        "VALUES (CAST(:p AS uuid), :n, :e, true, CAST(:o AS uuid))",
        p=project, n=org.project, e=org.colleague)
    put("INSERT INTO pm_task_statuses (id, project_id, name, category, organization_id) "
        "VALUES (CAST(:s AS uuid), CAST(:p AS uuid), 'To do', 'todo', CAST(:o AS uuid))",
        s=status, p=project)
    put("INSERT INTO pm_tasks (id, project_id, root_project_id, task_number, status_id, "
        "title, created_by, organization_id) VALUES (CAST(:t AS uuid), CAST(:p AS uuid), "
        "CAST(:p AS uuid), 1, CAST(:s AS uuid), :n, :e, CAST(:o AS uuid))",
        t=task, p=project, s=status, n=org.task, e=org.colleague)
    # Its own member, and the trap: the member of the OTHER organization.
    for who, member in (("own", org.email), ("trap", other.email)):
        put("INSERT INTO email_accounts (user_id, provider, email_address, label, "
            "credentials_encrypted, sync_enabled, organization_id) VALUES (:u, 'gmail', "
            ":m, :l, 'x', false, CAST(:o AS uuid))",
            u=member, m=f"{who}-{org.mailbox}@box.test", l=org.mailbox)
        put("INSERT INTO user_settings (user_id, chat_model, organization_id) VALUES "
            "(:u, :m, CAST(:o AS uuid))", u=member, m=org.model)
        put("INSERT INTO pm_task_assignees (task_id, assignee, assigned_by, "
            "organization_id) VALUES (CAST(:t AS uuid), :u, :e, CAST(:o AS uuid))",
            t=task, u=member, e=org.colleague)


@pytest.fixture(scope="module")
def world():
    """A promoted catalog of its own, a plain role, and two organizations."""
    if not _URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_xorgsmoke"
    _clone_promoted_database(admin_url, dedicated)
    mine = admin_url.set(database=dedicated)
    with create_engine(mine, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname="
            f"'{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        for grant in (f'CONNECT ON DATABASE "{dedicated}"', "USAGE ON SCHEMA public",
                      "SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public",
                      "USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public",
                      "EXECUTE ON ALL FUNCTIONS IN SCHEMA public"):
            c.execute(text(f"GRANT {grant} TO {_APP_ROLE}"))
    admin = create_engine(mine, future=True, poolclass=NullPool)
    a, b = Org("a"), Org("b")
    with admin.begin() as c:
        for org in (a, b):
            org.id = str(c.execute(text(
                "SELECT provision_organization(:s, :s, :e)"),
                {"s": org.slug, "e": org.email}).scalar_one())
    for org, other in ((a, b), (b, a)):
        with admin.begin() as c:
            _seed(c, org, other)
    app_url = mine.set(username=_APP_ROLE, password=_APP_PW)
    yield SimpleNamespace(admin=admin, a=a, b=b,
                          dsn=app_url.render_as_string(hide_password=False))
    admin.dispose()
    _drop_database(admin_url, dedicated)


# ---------------------------------------------------------------------------
# The gateway, with all three database paths on the plain role.
# ---------------------------------------------------------------------------

def _no_way_out(mp: pytest.MonkeyPatch, dsn: str) -> None:
    """Refuse each Python socket and each psycopg connection that does not go to
    the scratch database. libpq opens its own sockets, so it needs its own gate."""
    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    url = make_url(dsn)
    host, port, name = url.host or "localhost", url.port or 5432, url.database
    homes = {info[4][:2] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    real_connect, real_psycopg = socket.socket.connect, psycopg.Connection.connect

    def connect(self, address):
        if isinstance(address, tuple) and address[:2] in homes | {(host, port)}:
            return real_connect(self, address)
        raise ConnectionRefusedError(f"the smoke test lets no call out: {address}")

    def connect_ex(self, address):
        try:
            connect(self, address)
        except OSError as exc:
            return exc.errno or errno.ECONNREFUSED
        return 0

    def psycopg_connect(conninfo="", **kw):
        keys = ("host", "port", "dbname")
        target = conninfo_to_dict(conninfo, **{k: kw[k] for k in keys if k in kw})
        if [str(target.get(k)) for k in keys] != [host, str(port), name]:
            raise psycopg.OperationalError("the smoke test lets no call out")
        return real_psycopg(conninfo, **kw)

    mp.setattr(socket.socket, "connect", connect)
    mp.setattr(socket.socket, "connect_ex", connect_ex)
    mp.setattr(psycopg, "connect", psycopg_connect)
    mp.setattr(psycopg.Connection, "connect", staticmethod(psycopg_connect))


@pytest.fixture(scope="module")
def gateway(world, tmp_path_factory):
    """The real app, warm. Its lifespan does not run, so no loop starts."""
    from gateway.main import app
    from gateway.routes import agent as agent_routes

    engine = create_engine(world.dsn, poolclass=NullPool, future=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    files = tmp_path_factory.mktemp("xorg")
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(graph_db, "_session_factory", lambda: factory)
            mp.setattr(get_settings(), "database_url", world.dsn)
            # `GET /agent/artifacts` makes a folder for the member that asks.
            mp.setattr(get_settings(), "agents_clone_dir", str(files))
            mp.setattr(agent_routes, "_get_agents_file", lambda: files / "agents.json")
            mp.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
            mp.setenv("IDENTITY_CUTOVER", "1")
            mp.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
            mp.setattr(access_module, "_tables_missing", False)
            # The sign-in is real, also when another file left an override behind.
            mp.setattr(app, "dependency_overrides", {})
            invalidate_access()
            warm(app)
            _no_way_out(mp, world.dsn)
            yield app
    finally:
        invalidate_access()
        engine.dispose()


async def _get(app, org: Org, path: str) -> Answer:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    headers = {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": org.email}
    async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as client:
        try:
            r = await asyncio.wait_for(client.get(path, headers=headers), _REQUEST_S)
        except Exception as exc:  # the report names it, and the sweep goes on
            return Answer(0, "", type(exc).__name__)
    return Answer(r.status_code, r.text + "\n" + str(r.headers.multi_items()), _rows(r.text))


def _ask(app, world, pairs: list[tuple[Org, str]]) -> list[Answer]:
    """Each request in turn, in one loop, on the plain role."""
    async def go() -> list[Answer]:
        end = time.monotonic() + _SWEEP_S
        async with tenant_engine_scope(world.dsn):
            return [await _get(app, org, path) if time.monotonic() < end
                    else Answer(0, "", "no time left") for org, path in pairs]

    return asyncio.run(go())


def _needs_input(route: Any) -> bool:
    """A path parameter, or a required query, header, cookie or body value."""
    if "{" in route.path:
        return True
    pending = [route.dependant] if getattr(route, "dependant", None) else []
    while pending:
        dep = pending.pop()
        pending += dep.dependencies
        if any(p.field_info.is_required() for p in (
                *dep.query_params, *dep.header_params, *dep.cookie_params,
                *dep.body_params)):
            return True
    return False


class Sweep(NamedTuple):
    total: int
    not_called: list[str]
    excluded: dict[str, str]
    verdicts: dict[str, str]
    answers: dict[str, tuple[Answer, Answer]]


@pytest.fixture(scope="module")
def sweep(gateway, world) -> Sweep:
    """Every simple GET route, one time for each organization."""
    from gateway.main import PUBLIC_ROUTES

    routes = {r.path: r for r in served_routes(gateway.routes) if "GET" in (r.methods or ())}
    skip = {p: "public: it needs no member" for p in PUBLIC_ROUTES if p in routes}
    skip |= {p: why for p, why in EXCLUDED.items() if p in routes}
    skip |= {p: "the API document" for p in routes
             if p in (gateway.docs_url, gateway.redoc_url, gateway.openapi_url)}
    not_called = sorted(p for p, r in routes.items() if p not in skip and _needs_input(r))
    paths = sorted(set(routes) - set(skip) - set(not_called))
    got = _ask(gateway, world, [(o, p) for p in paths for o in (world.a, world.b)])
    answers = dict(zip(paths, zip(got[::2], got[1::2], strict=True), strict=True))
    a, b = world.a, world.b
    verdicts = {
        p: min(verdict(in_a, a.seeded(), b.secrets()),
               verdict(in_b, b.seeded(), a.secrets()), key=_ORDER.index)
        for p, (in_a, in_b) in answers.items()}
    result = Sweep(len(routes), not_called, skip, verdicts, answers)
    print(_report(result))
    return result


def _report(s: Sweep) -> str:
    lines = ["", f"{'VERDICT':12} {'STATUS':8} {'ROWS':8} ROUTE"]
    for path, v in sorted(s.verdicts.items(), key=lambda kv: (_ORDER.index(kv[1]), kv[0])):
        x, y = s.answers[path]
        lines.append(f"{v:12} {x.status}/{y.status:<4} {x.note + '/' + y.note:8} {path}")
    lines += [f"{'EXCLUDED':12} {path}: {why}" for path, why in sorted(s.excluded.items())]
    gap = sorted(json.loads(_GAP.read_text(encoding="utf-8")))
    count = Counter(s.verdicts.values())
    lines += [
        "", f"{s.total} GET routes: {len(s.not_called)} need an input and were not called, "
            f"{len(s.excluded)} excluded, "
            + ", ".join(f"{count[v]} {v}" for v in _ORDER) + ". Only ISOLATED is a proof.",
        f"Ladder gap, not a measurement of production: {len(gap)} tables whose tenancy the "
        "migrations alone do not make: " + ", ".join(gap)]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# The tests.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(("answer", "expected"), [
    (Answer(200, "mine"), ISOLATED),
    (Answer(200, "[]"), NO_EVIDENCE),
    (Answer(200, "mine and theirs"), LEAK),
    (Answer(404, "no such row: theirs"), LEAK),
    (Answer(500, "theirs"), LEAK),
    (Answer(500, "mine"), ERROR),
    (Answer(0, "", "TimeoutError"), ERROR),
    (Answer(403, "mine"), REFUSED),
    (Answer(307, ""), REFUSED),
])
def test_the_verdict_of_an_answer(answer, expected):
    """An empty or broken answer never reads as isolated."""
    assert verdict(answer, ["mine"], ["theirs"]) == expected


@_DB_GATE
def test_all_three_database_paths_use_a_role_that_rls_binds(gateway, world):
    """A superuser on one path would make each verdict of that path empty."""
    import psycopg
    from acb_common.db import get_session_factory

    sql = "SELECT current_user::text, rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"

    async def shared():
        async with tenant_engine_scope(world.dsn), get_session_factory()() as s:
            return tuple((await s.execute(text(sql))).one())

    with graph_db._session_factory()() as s:
        sync = tuple(s.execute(text(sql)).one())
    raw_dsn = make_url(get_settings().database_url).set(drivername="postgresql")
    with psycopg.connect(raw_dsn.render_as_string(hide_password=False)) as c:
        raw = c.execute(sql).fetchone()
    assert [asyncio.run(shared()), sync, raw] == [(_APP_ROLE, False)] * 3


@_DB_GATE
def test_the_guard_refuses_each_other_address(gateway, world):
    """Another host on the same port, and another database of the same server."""
    import psycopg

    url = make_url(world.dsn)
    with socket.socket() as s, pytest.raises(ConnectionRefusedError):
        s.connect(("192.0.2.1", url.port))
    for other in (url.set(database="postgres"), url.set(port=5432)):
        dsn = other.set(drivername="postgresql").render_as_string(hide_password=False)
        with pytest.raises(psycopg.OperationalError, match="lets no call out"):
            psycopg.connect(dsn)


@_DB_GATE
def test_each_get_route_has_one_place_in_the_report(sweep):
    """The parts add up, so no route drops out in silence."""
    assert sweep.total == len(sweep.not_called) + len(sweep.excluded) + len(sweep.verdicts)
    stale = sorted(set(EXCLUDED) - set(sweep.excluded))
    assert not stale, f"no live GET route has this path: {stale}"
    assert len(sweep.verdicts) > 200, "the walk of the route table lost most routes"


@_DB_GATE
def test_no_route_shows_the_other_organization(sweep):
    leaks = [p for p, v in sweep.verdicts.items() if v == LEAK]
    assert not leaks, f"these routes show data of another organization: {leaks}"


@_DB_GATE
@pytest.mark.parametrize("path", MUST_PROVE)
def test_the_route_is_proven_isolated(sweep, path):
    assert sweep.verdicts[path] == ISOLATED, sweep.answers[path]


@_DB_GATE
def test_a_table_without_rls_shows_as_a_leak(gateway, world):
    """The red proof: ``/observability/runs`` has no organization in its SQL, so
    RLS is its only wall. Without it, the sweep must say LEAK."""
    def flip(word: str) -> None:
        with world.admin.begin() as c:
            c.execute(text(f"ALTER TABLE agent_run {word} ROW LEVEL SECURITY"))

    path = "/observability/runs"
    flip("DISABLE")
    try:
        (open_wall,) = _ask(gateway, world, [(world.b, path)])
    finally:
        flip("ENABLE")
    (wall,) = _ask(gateway, world, [(world.b, path)])
    own, foreign = world.b.seeded(), world.a.secrets()
    assert (verdict(open_wall, own, foreign), verdict(wall, own, foreign)) == (LEAK, ISOLATED)
