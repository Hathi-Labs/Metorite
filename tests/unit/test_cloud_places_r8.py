"""CLD-3a (task 6562): the cloud places of a member, on a real database (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §19.1, §19.4 and §19.5.

The real routers run on the promoted catalog as the NON-privileged app role,
so FORCE RLS holds. ALICE is a member of both organizations with ONE address.
So only the tenant tells her rows apart, and only the member clause tells her
row from the row of BOB.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_cloud_places_r8.py -v -rs

Without the database the R8 tests SKIP, and a skip is not a pass.

**The mutations (R7).** ``C`` is ``routes/agent_cloud_places.py``, ``A`` is
``routes/agent_access.py``, ``P`` is ``routes/admin/members.py`` and ``M`` is
the migration with ``generated/04_policies.sql``.

* M1. ``C`` ``_LIST_SQL``: drop the member clause.
  ``test_a_colleague_and_an_admin_see_no_row_and_delete_nothing``.
* M2. ``C`` ``_DELETE_SQL``: drop the member clause. The same test.
* M3. ``M``: drop the ENABLE line and the FORCE line, in both files.
  ``test_the_same_address_in_another_org_sees_and_deletes_nothing``.
* M4. ``C`` ``_owner``: drop the agent check. ``test_an_agent_gets_403``.
* M5. ``C`` ``_require_places``: never refuse.
  ``test_with_the_flag_off_both_routes_are_404_and_read_nothing``.
* M6. ``A`` ``list_my_connections``: add the key with no flag test.
  ``test_with_the_flag_off_the_read_is_byte_equal``.
* M7. ``C`` ``_ADD_SQL``: drop the ``ON CONFLICT`` clause.
  ``test_a_repeat_gives_the_same_row`` and ``test_two_adds_at_once_give_one_row``.
* M8. ``P``: drop the ``cloud_places`` row.
  ``test_a_member_purge_deletes_the_row_of_this_org_only``.
* M9. ``P``: drop the org clause of that row. The same test, the superuser case.
* M10. ``A`` ``_cloud_places_of``: let the error through.
  ``test_a_read_that_fails_leaves_the_list``.
* M11. ``M``: add a column. ``test_the_table_has_these_columns_and_no_other``.
* M12. ``agent_oauth.MCP_ROUTES``: add one pair.
  ``test_the_routes_are_mounted_once_and_stay_off_the_edge``.
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session
from fastapi import FastAPI, Request
from gateway.routes import agent_access, agent_cloud_places
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._routes import served_routes
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_run_place_model_r8 import _key
from tests.unit.test_agent_runs_r8 import CLIENT_ID, VIA, _rows
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"

ALICE = "cld3-alice@cloud.test"
BOB = "cld3-bob@cloud.test"
ADMIN = "cld3-admin@cloud.test"

PLACES = "/agent-access/cloud-places"
LIST = "/agent-access/connections"
CLAUDE = {"kind": "claude_cloud"}
PAIRS = (("POST", PLACES), ("DELETE", f"{PLACES}/{{place_id}}"))


def _row_of(place_id: str) -> dict[str, Any]:
    """The row of the list, written out once more by hand (§19.1)."""
    return {
        "cloud_place_id": place_id, "name": "Claude cloud",
        "detail": "Your Claude plan, opens on claude.ai", "group": "cloud",
        "kind": "claude_cloud", "state": "hand_off", "starts": "when_open",
        "starts_text": "You press send", "price": None,
    }


# ── Hermetic ────────────────────────────────────────────────────────────────


def test_the_migration_is_expand_only_and_tenant_scoped() -> None:
    """R5 and R6. The file is found by content (R1)."""
    found = [p for p in sorted(_MIGRATIONS.glob("[0-9]*_*.sql"))
             if "CREATE TABLE IF NOT EXISTS agent_cloud_places" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, [p.name for p in found]
    sql = "\n".join(line for line in found[0].read_text(encoding="utf-8").splitlines()
                    if not line.lstrip().startswith("--"))
    for word in ("DROP TABLE", "DROP COLUMN", "RENAME", "TRUNCATE", "DELETE FROM", "UPDATE ",
                 "ALTER COLUMN", "GRANT"):
        assert word not in sql.upper(), word
    assert set(re.findall(r"ALTER TABLE\s+(\w+)", sql)) == {"agent_cloud_places"}
    assert "FORCE  ROW LEVEL SECURITY" in sql and "ENABLE ROW LEVEL SECURITY" in sql
    clause = r"\(organization_id = NULLIF\(current_setting\('app.tenant_id', true\), ''\)::uuid\)"
    assert re.search(rf"USING\s+{clause}\s+WITH CHECK {clause}", sql)


def test_the_routes_are_mounted_once_and_stay_off_the_edge() -> None:
    main = pytest.importorskip("gateway.main")
    seen = [(m, getattr(r, "path", "")) for r in served_routes(main.app.routes)
            for m in getattr(r, "methods", None) or ()]
    for pair in PAIRS:
        assert seen.count(pair) == 1, pair
    edge = {path for _method, path in agent_oauth.MCP_ROUTES}
    assert not {p for p in edge if p.startswith(PLACES)}
    assert agent_oauth.door_route(PAIRS[0]) is None and agent_oauth.door_route(PAIRS[1]) is None


def test_the_admin_list_has_no_cloud_places() -> None:
    assert "cloud_places" not in agent_access.AgentConnectionsOut.model_fields


def test_only_the_one_module_writes_the_table() -> None:
    """The member purge builds its DELETE from ``_PersonRows``, so no
    statement text of it names the table."""
    write = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+agent_cloud_places\b", re.I)
    root = _MIGRATIONS.parents[1]
    found = [p.name for base in ("apps", "packages") for p in (root / base).rglob("*.py")
             if "node_modules" not in p.parts
             and write.search(p.read_text(encoding="utf-8", errors="replace"))]
    assert found == ["agent_cloud_places.py"]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_cloud_places_r8.py" in r8_lists.must_run()


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    a, b = promoted.org_a, promoted.org_b
    with promoted.admin_engine.begin() as c:
        for org, email in ((a, ALICE), (a, BOB), (a, ADMIN), (b, ALICE)):
            _member_row(c, org, email, email.split("@")[0])
    ns = SimpleNamespace(p=promoted, a=a, b=b)
    ns.conn = _connection(promoted, a, ALICE, CLIENT_ID, "Claude Code")
    ns.alice, ns.bob = _person(ALICE, a), _person(BOB, a)
    ns.admin = _person(ADMIN, a, admin=True)
    ns.alice_b = _person(ALICE, b)
    ns.agent = _agent(ALICE, a, ns.conn, VIA)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    settings = get_settings()
    for name, value in (("agent_access_enabled", True), ("agent_runs_enabled", True),
                        ("forge_places_orgs", "*"), ("forge_orgs", "")):
        monkeypatch.setattr(settings, name, value)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM agent_cloud_places"))
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


@contextlib.asynccontextmanager
async def _client(w: Any):
    """The two ``/agent-access`` routers and the Projects router. The caller is
    the principal that the test names, and the override binds its tenant."""
    from acb_auth import get_current_user
    from gateway.routes import projects as projects_package

    users: dict[str, Any] = {}

    async def _caller(request: Request) -> Any:
        user = users[request.headers["x-test-as"]]
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    for router in (agent_access.router, agent_cloud_places.router, projects_package.router):
        app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller

    async def call(user: Any, method: str, path: str, body: Any = None, **kw) -> httpx.Response:
        users[str(id(user))] = user
        headers = {"x-test-as": str(id(user))}
        if getattr(user, "agent", None) is not None:
            headers["X-Actor-Via"] = VIA
        return await client.request(method, path, json=body, headers=headers, **kw)

    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://gateway.test") as client,
        ):
            yield call
    finally:
        release_tenant(scope)


def _stored(w: Any) -> list[tuple[str, str, str]]:
    return [(str(r.organization_id), r.member_email, r.kind) for r in _rows(
        w.p, "SELECT organization_id, member_email, kind FROM agent_cloud_places"
             " ORDER BY member_email, organization_id")]


async def _listed(call: Any, user: Any) -> list[dict[str, Any]]:
    answer = await call(user, "GET", LIST)
    assert answer.status_code == 200, answer.text
    return answer.json()["cloud_places"]


@_DB_GATE
class TestTheTable:
    def test_the_table_has_these_columns_and_no_other(self, w) -> None:
        """No column holds a secret, an address, a prompt or a free text."""
        got = {r.column_name: r.data_type for r in _rows(
            w.p, "SELECT column_name, data_type FROM information_schema.columns"
                 " WHERE table_schema = 'public' AND table_name = 'agent_cloud_places'")}
        assert got == {
            "id": "uuid", "organization_id": "uuid", "member_email": "text", "kind": "text",
            "created_at": "timestamp with time zone",
        }

    def test_rls_is_enabled_and_forced(self, w) -> None:
        [row] = _rows(w.p, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                           " WHERE oid = to_regclass('agent_cloud_places')")
        assert (row.relrowsecurity, row.relforcerowsecurity) == (True, True)

    @pytest.mark.parametrize(("email", "kind"), [
        ("", "claude_cloud"), ("Alice@cloud.test", "claude_cloud"),
        ("a" * 321, "claude_cloud"), (ALICE, "sandbox"),
    ])
    def test_the_checks_refuse_a_bad_row(self, w, email: str, kind: str) -> None:
        with pytest.raises(DBAPIError), w.p.admin_engine.begin() as c:
            c.execute(text("INSERT INTO agent_cloud_places (organization_id, member_email, kind)"
                           " VALUES (CAST(:o AS uuid), :m, :k)"), {"o": w.a, "m": email, "k": kind})


@_DB_GATE
class TestTheOwner:
    async def test_a_repeat_gives_the_same_row(self, w) -> None:
        async with _client(w) as call:
            first = await call(w.alice, "POST", PLACES, CLAUDE)
            assert first.status_code == 201, first.text
            row = first.json()
            assert row == _row_of(row["cloud_place_id"])
            # The same person, with another case of the address.
            loud = dataclasses.replace(w.alice, email=ALICE.upper())
            again = await call(loud, "POST", PLACES, CLAUDE)
            assert (again.status_code, again.json()) == (200, row)
            assert await _listed(call, w.alice) == [row]
        assert _stored(w) == [(w.a, ALICE, "claude_cloud")]

    async def test_two_adds_at_once_give_one_row(self, w) -> None:
        async with _client(w) as call:
            answers = await asyncio.gather(*(call(w.alice, "POST", PLACES, CLAUDE)
                                             for _ in range(8)))
        assert sorted(a.status_code for a in answers) == [200] * 7 + [201]
        assert len({a.json()["cloud_place_id"] for a in answers}) == 1
        assert len(_stored(w)) == 1

    async def test_a_delete_removes_the_row_and_a_second_one_is_404(self, w) -> None:
        async with _client(w) as call:
            place = (await call(w.alice, "POST", PLACES, CLAUDE)).json()["cloud_place_id"]
            gone = await call(w.alice, "DELETE", f"{PLACES}/{place}")
            assert (gone.status_code, gone.content) == (204, b"")
            assert (await call(w.alice, "DELETE", f"{PLACES}/{place}")).status_code == 404
            assert await _listed(call, w.alice) == []
        assert _stored(w) == []

    @pytest.mark.parametrize("body", [
        {"kind": "codespace"}, {"kind": "computer"}, {}, None,
        {**CLAUDE, "member_email": BOB}, {**CLAUDE, "organization_id": str(uuid.uuid4())},
        {**CLAUDE, "url": "https://claude.ai/code"},
    ])
    async def test_any_other_body_is_422_and_writes_nothing(self, w, body) -> None:
        async with _client(w) as call:
            answer = await call(w.alice, "POST", PLACES, body)
        assert answer.status_code == 422, answer.text
        assert _stored(w) == []

    async def test_a_colleague_and_an_admin_see_no_row_and_delete_nothing(self, w) -> None:
        async with _client(w) as call:
            place = (await call(w.alice, "POST", PLACES, CLAUDE)).json()["cloud_place_id"]
            for other in (w.bob, w.admin):
                assert await _listed(call, other) == []
                assert (await call(other, "DELETE", f"{PLACES}/{place}")).status_code == 404
            assert (await call(w.alice, "DELETE", f"{PLACES}/{uuid.uuid4()}")).status_code == 404
            assert len(await _listed(call, w.alice)) == 1

    async def test_the_same_address_in_another_org_sees_and_deletes_nothing(self, w) -> None:
        async with _client(w) as call:
            place = (await call(w.alice, "POST", PLACES, CLAUDE)).json()["cloud_place_id"]
            assert await _listed(call, w.alice_b) == []
            assert (await call(w.alice_b, "DELETE", f"{PLACES}/{place}")).status_code == 404
            assert _stored(w) == [(w.a, ALICE, "claude_cloud")]
            # Her place of org B is a second row, in org B.
            assert (await call(w.alice_b, "POST", PLACES, CLAUDE)).status_code == 201
        assert sorted(_stored(w)) == sorted((o, ALICE, "claude_cloud") for o in (w.a, w.b))

    async def test_an_agent_gets_403(self, w) -> None:
        async with _client(w) as call:
            place = (await call(w.alice, "POST", PLACES, CLAUDE)).json()["cloud_place_id"]
            assert (await call(w.agent, "POST", PLACES, CLAUDE)).status_code == 403
            assert (await call(w.agent, "DELETE", f"{PLACES}/{place}")).status_code == 403
        assert len(_stored(w)) == 1


@_DB_GATE
class TestTheFlag:
    async def test_with_the_flag_off_both_routes_are_404_and_read_nothing(
        self, w, monkeypatch,
    ) -> None:
        async with _client(w) as call:
            place = (await call(w.alice, "POST", PLACES, CLAUDE)).json()["cloud_place_id"]
            # The other org is on the list, and this one is not.
            monkeypatch.setattr(get_settings(), "forge_places_orgs", w.b)

            def no_read(*_a: Any, **_k: Any) -> Any:
                raise AssertionError("a session opened with the flag off")

            monkeypatch.setattr(agent_cloud_places, "tenant_session", no_read)
            for user in (w.alice, w.agent):
                for body in (CLAUDE, {"kind": "codespace"}):
                    assert (await call(user, "POST", PLACES, body)).status_code == 404
                for tail in (place, "not-an-id"):
                    assert (await call(user, "DELETE", f"{PLACES}/{tail}")).status_code == 404
        assert len(_stored(w)) == 1

    async def test_with_the_flag_off_the_read_is_byte_equal(self, w, monkeypatch) -> None:
        async with _client(w) as call:
            monkeypatch.setattr(get_settings(), "forge_places_orgs", "")
            before = await call(w.alice, "GET", LIST)
            monkeypatch.setattr(get_settings(), "forge_places_orgs", w.a)
            assert (await call(w.alice, "POST", PLACES, CLAUDE)).status_code == 201
            on = await call(w.alice, "GET", LIST)
            monkeypatch.setattr(get_settings(), "forge_places_orgs", "")
            off = await call(w.alice, "GET", LIST)
        assert before.status_code == 200
        assert off.content == before.content
        # The keys of today, in their order.
        assert list(json.loads(off.content)) == ["connections", "change_access", "quick_start"]
        assert list(on.json()) == ["connections", "change_access", "quick_start", "cloud_places"]
        assert [c["id"] for c in on.json()["connections"]] == [w.conn]

    async def test_a_read_that_fails_leaves_the_list(self, w, monkeypatch) -> None:
        async def broken(_member: str) -> Any:
            raise RuntimeError("no table")

        monkeypatch.setattr(agent_cloud_places, "list_cloud_places", broken)
        async with _client(w) as call:
            answer = await call(w.alice, "GET", LIST)
        assert answer.status_code == 200, answer.text
        assert answer.json()["cloud_places"] == []
        assert [c["id"] for c in answer.json()["connections"]] == [w.conn]


@_DB_GATE
class TestTheRun:
    async def test_the_session_claims_its_task_and_its_link_is_on_the_run(self, w) -> None:
        """§19.1. The record opens no run, so the claim of the cloud session
        meets no ``task_held``. A delete of the record leaves the run."""
        task = _seed_task(w.p, w.a, ALICE, n=96_201)
        link = "https://claude.ai/code/session_cld3"
        count = "SELECT count(*) AS n FROM pm_agent_runs"
        async with _client(w) as call:
            place = (await call(w.alice, "POST", PLACES, CLAUDE)).json()["cloud_place_id"]
            assert _rows(w.p, count)[0].n == 0
            claimed = await call(_in_session(w.agent, _key()), "POST",
                                 f"/projects/tasks/{task}/claim",
                                 {"external_link": link, "host_kind": "cloud"})
            assert claimed.status_code == 200, claimed.text
            path = f"/projects/tasks/{task}/agent-runs"
            before = (await call(w.alice, "GET", path)).json()
            [run] = before["rows"] if "rows" in before else before["runs"]
            assert run["external_link"] == link
            assert (await call(w.alice, "DELETE", f"{PLACES}/{place}")).status_code == 204
        rows = _rows(w.p, "SELECT status, external_link FROM pm_agent_runs")
        assert [(r.status, r.external_link) for r in rows] == [(run["status"], link)]


@_DB_GATE
@pytest.mark.parametrize("role", ["app", "superuser"])
def test_a_member_purge_deletes_the_row_of_this_org_only(w, role: str) -> None:
    """The superuser run bypasses RLS, so only the org clause of the purge
    keeps the row of the same address in org B."""
    from gateway.routes.admin.members import _PURGE_DELETES, _purge_params

    [rows] = [r for r in _PURGE_DELETES if r.table == "agent_cloud_places"]
    with w.p.admin_engine.begin() as c:
        for org, email in ((w.a, ALICE), (w.a, BOB), (w.b, ALICE)):
            c.execute(text("INSERT INTO agent_cloud_places (organization_id, member_email, kind)"
                           " VALUES (CAST(:o AS uuid), :m, 'claude_cloud')"), {"o": org, "m": email})
    url = w.p.app_url if role == "app" else w.p.admin_engine.url

    async def purge() -> tuple[int, int]:
        params = _purge_params(rows, uid=str(uuid.uuid4()), email=ALICE)
        dsn = url.render_as_string(hide_password=False)
        async with tenant_engine_scope(dsn), tenant_session(w.a) as db:
            n = (await db.execute(text(rows.count_sql), params)).scalar_one()
            gone = await db.execute(text(rows.delete_sql), params)
            return int(n), int(gone.rowcount)

    assert asyncio.run(purge()) == (1, 1)
    assert sorted(_stored(w)) == sorted([(w.a, BOB, "claude_cloud"), (w.b, ALICE, "claude_cloud")])
