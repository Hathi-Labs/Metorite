"""FORGE-W12a (task 6204): the read door of the Foreman on a real database (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2. The hermetic half is
``test_foreman_map_door.py``.

Each call goes to the REAL edge app, and from there to the REAL gateway app.
The rows live in a private promoted catalog, as a role with no BYPASSRLS.

Run::

    uv run pytest tests/unit/test_foreman_map_door_r8.py -v -rxs

Without the database every test SKIPS, and the run reads green. A skip is not
a pass.

**The mutations (R7).** ``D`` is ``packages/acb_auth/acb_auth/deps.py``, ``G``
is ``gateway/routes/foreman_map.py`` and ``E`` is
``agent_edge/foreman_map_door.py``.

* M1. ``D`` drops the credential or the scope test of a box read pair, AND
  ``G`` drops ``_box_caller``. ``test_a_token_that_is_no_runner_gets_403_at_the_gateway``.
  ``D`` alone is fenced by ``test_foreman_map_door.py``
  (``test_branch_0_admits_a_box_read_only_for_a_runner_box``).
* M2. ``G`` drops :func:`own_boxes_only`.
  ``test_a_member_who_reads_the_org_sees_only_own_machines``.
* M3. ``G`` reads the map with the visibility of another member, or ``E``
  drops the map shape. ``test_a_run_on_a_hidden_task_never_shows``.
* M4. ``E`` drops :func:`masked`. ``test_no_full_address_leaves``.
* M5. ``G`` drops ``me``, or sends the address of another member.
  ``test_the_own_address_is_you``.
"""

from __future__ import annotations

import json
import re
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from acb_common import get_settings
from agent_edge import app as edge_app_module
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_writes as w
from tests.unit.r8_roles import alter_role
from tests.unit.test_agent_box_health_r8 import (  # noqa: F401 (two are fixtures)
    ADMIN_A,
    DOMAIN,
    MEMBER_A2,
    OWNER_A,
    RUNNER,
    _connection,
    _in_scope,
    _via,
    live,
    live_app,
)
from tests.unit.test_foreman_sync_r8 import _project
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_DB_GATE = w._DB_GATE
_APP_ROLE = "acb_app_foremanmap"
_APP_PW = "foremanmap_scratch_pw"
NOT_FOUND = (404, {"detail": "Not Found"})
#: A full address: a local part of two or more characters that does not end
#: in the mark of a masked address.
_FULL = re.compile(r"[A-Za-z0-9._%+-]*[A-Za-z0-9_%+-]{2}@")
#: The task titles. Only the first one may show for OWNER_A.
SEEN, HIDDEN, OTHERS = "Seen task", "Hidden task of A2", "Private task of A2"
#: The title of the seen task holds two addresses, so the mask of a longer
#: text shows. Neither one becomes ``you``.
SEEN_TITLE = f"{SEEN} for {MEMBER_A2} and {OWNER_A}"


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog with two tenants. ``live_app`` uses it."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_foremanmap"
    _clone_promoted_database(admin_url, dedicated)
    ded = admin_url.set(database=dedicated)
    eng = create_engine(ded, future=True)
    with create_engine(ded, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
            f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                      "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        for grant in (f'CONNECT ON DATABASE "{dedicated}"', "USAGE ON SCHEMA public",
                      "SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public",
                      "USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public",
                      "EXECUTE ON ALL FUNCTIONS IN SCHEMA public"):
            c.execute(text(f"GRANT {grant} TO {_APP_ROLE}"))
    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid in (org_a, org_b):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"),
                      {"id": oid, "s": f"foremanmap-{uuid.uuid4().hex[:12]}"})
    a, b = w._Seeder(eng, org_a), w._Seeder(eng, org_b)
    a.member(OWNER_A, ["feature:projects"])
    a.member(MEMBER_A2, ["feature:projects"])
    a.member(ADMIN_A, ["feature:projects", "data:org:read"])
    ws = SimpleNamespace(admin=eng, org_a=org_a, org_b=org_b, a=a, b=b, c={}, tok={}, org={})
    write = ("projects:read", "projects:write")
    for name, member, scopes, box in (
            ("seat_a", OWNER_A, (RUNNER,), "vj-pc"),
            ("seat_a2", MEMBER_A2, (RUNNER,), "a2-pc"),
            ("seat_admin", ADMIN_A, (RUNNER,), "admin-pc"),
            # `live` warms the app up with this one. It holds no box:runner.
            ("box_a_projects", OWNER_A, write, "agents-of-vj-pc"),
            ("oauth_a", OWNER_A, write, None)):
        ws.c[name], ws.tok[name] = _connection(a, member, scopes, box=box)
        ws.org[name] = org_a
    ws.project, ws.lane = _project(a, OWNER_A, "Forge")
    ws.private, ws.private_lane = _project(a, MEMBER_A2, "Of A2")
    ws.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield ws

    eng.dispose()
    w._drop_database(admin_url, dedicated)


def _run(ws: Any, task: str, member: str, seat: str) -> str:
    """One open run of *member* on *task*, from the box *seat*."""
    return str(ws.a.one(
        "INSERT INTO pm_agent_runs (organization_id, task_id, member_email, client_via,"
        " connection_id, status, started_by) VALUES (CAST(:o AS uuid), CAST(:t AS uuid),"
        " :m, :v, CAST(:c AS uuid), 'in_progress', :m) RETURNING id",
        o=ws.org_a, t=task, m=member, v=_via(ws, seat), c=ws.c[seat]))


@pytest.fixture
async def fm(live, monkeypatch):  # noqa: F811 (a fixture)
    """The live app with the map on, three runs and three machines."""
    for name, value in (("agent_runs_enabled", True), ("agents_view_orgs", "*"),
                        ("agent_map_orgs", "*"), ("foreman_map_orgs", "*")):
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    with live.admin.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    seen = live.a.task(live.project, live.lane, SEEN_TITLE)
    hidden = live.a.task(live.private, live.private_lane, HIDDEN)
    others = live.a.task(live.private, live.private_lane, OTHERS)
    live.runs = {"seen": _run(live, seen, OWNER_A, "seat_a"),
                 # OWNER_A's own run, on a task that OWNER_A cannot see.
                 "hidden": _run(live, hidden, OWNER_A, "seat_a"),
                 "others": _run(live, others, MEMBER_A2, "seat_a2")}
    for seat in ("seat_a", "seat_a2", "seat_admin"):
        assert (await sync(live, seat))[0] == 200
    return live


async def _edge(ws: Any, method: str, path: str, raw: str,
                body: dict[str, Any] | None = None) -> httpx.Response:
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url="http://edge.test") as client:
            headers = {"authorization": f"Bearer {raw}"}
            if body is None:
                return await client.request(method, path, headers=headers)
            return await client.request(method, path, content=json.dumps(body), headers={
                **headers, "content-type": "application/json"})
    return await _in_scope(ws, go)


async def sync(ws: Any, seat: str) -> tuple[int, Any]:
    """One report of the Foreman of *seat*, so it has a machine record."""
    r = await _edge(ws, "POST", agent_oauth.FOREMAN_SYNC_ROUTE, ws.tok[seat], {
        "instance": "1" * 16, "machine": "a" * 32, "foreman_version": "0.4.0"})
    return r.status_code, r.json()


async def read(ws: Any, name: str = "seat_a") -> tuple[int, Any]:
    r = await _edge(ws, "GET", agent_oauth.FOREMAN_MAP_ROUTE, ws.tok[name])
    assert r.headers["cache-control"] == "no-store"
    return r.status_code, r.json()


def _titles(out: dict[str, Any]) -> set[str]:
    return {run["title"]["untrusted_text"] for run in out["map"]["runs"]}


@_DB_GATE
class TestTheRead:

    async def test_the_answer_has_the_two_keys(self, fm) -> None:
        status, out = await read(fm)
        assert status == 200, out
        assert set(out) == {"map", "machines"}
        assert set(out["map"]) >= {"people", "sessions", "runs", "count", "viewer"}
        assert set(out["machines"]) == {"machines", "offline_after_s", "truncated"}

    async def test_a_run_on_a_hidden_task_never_shows(self, fm) -> None:
        """OWNER_A sees the run on a seen task only. The own run on a task of
        a private project of A2, and the run of A2, never show."""
        _, out = await read(fm)
        assert _titles(out) == {f"{SEEN} for m...@{DOMAIN} and o...@{DOMAIN}"}
        ids = {run["run_id"] for run in out["map"]["runs"]}
        assert ids == {fm.runs["seen"]}
        assert HIDDEN not in json.dumps(out) and OTHERS not in json.dumps(out)
        _, a2 = await read(fm, "seat_a2")
        assert _titles(a2) == {OTHERS}

    async def test_the_machines_are_the_own_boxes(self, fm) -> None:
        _, out = await read(fm)
        assert [m["connection_id"] for m in out["machines"]["machines"]] == [fm.c["seat_a"]]

    async def test_a_member_who_reads_the_org_sees_only_own_machines(self, fm) -> None:
        """ADMIN_A holds ``data:org:read``. The Foreman token never widens."""
        _, out = await read(fm, "seat_admin")
        assert [m["connection_id"] for m in out["machines"]["machines"]] == [
            fm.c["seat_admin"]]

    async def test_no_full_address_leaves(self, fm) -> None:
        _, out = await read(fm)
        flat = json.dumps(out)
        assert "@" in flat, "the test needs an address to mask"
        for full in (OWNER_A, MEMBER_A2, ADMIN_A):
            assert full not in flat
        assert not _FULL.search(flat), flat
        assert f"o...@{DOMAIN}" in flat and f"m...@{DOMAIN}" in flat

    async def test_the_own_address_is_you(self, fm) -> None:
        """The person of the own run and session, and the member of the own
        machine, read ``you``. The address inside the title stays masked."""
        _, out = await read(fm)
        you = {"untrusted_text": "you"}
        assert [p["person"] for p in out["map"]["people"]] == [you]
        assert {s["person"]["untrusted_text"] for s in out["map"]["sessions"]} == {"you"}
        assert [m["member"] for m in out["machines"]["machines"]] == ["you"]
        _, a2 = await read(fm, "seat_a2")
        assert [p["person"] for p in a2["map"]["people"]] == [you]

    async def test_a_token_that_is_no_runner_gets_403(self, fm) -> None:
        for name in ("box_a_projects", "oauth_a"):
            assert await read(fm, name) == (403, {"error": "box_only"})

    async def test_a_token_that_is_no_runner_gets_403_at_the_gateway(self, fm) -> None:
        """Branch 0 and the route refuse a box read pair to any other
        connection (M1)."""
        from tests.unit.test_agent_box_health_r8 import _signed

        for name in ("box_a_projects", "oauth_a"):
            r = await _signed(fm, name, "GET", agent_oauth.FOREMAN_MAP_ROUTE)
            assert r.status_code == 403, r.text
            assert r.json()["detail"] == agent_oauth.BOX_ONLY_CODE

    async def test_an_unknown_token_is_401(self, fm) -> None:
        from acb_auth import agent_tokens

        fm.tok["unknown"] = agent_tokens.new_box_token()
        assert await read(fm, "unknown") == (401, {"error": "invalid_token"})

    @pytest.mark.parametrize("flag", ["agent_box_health_orgs", "agents_view_orgs",
                                      "agent_map_orgs", "foreman_map_orgs"])
    async def test_each_flag_off_is_the_one_404(self, fm, monkeypatch, flag) -> None:
        monkeypatch.setattr(get_settings(), flag, fm.org_b)
        assert await read(fm) == NOT_FOUND

    @pytest.mark.parametrize("value", ["", "org_b"])
    async def test_the_gateway_route_is_dark_without_the_map_flag(
            self, fm, monkeypatch, value) -> None:
        """The gateway checks ``FOREMAN_MAP_ORGS`` too, past the edge."""
        from tests.unit.test_agent_box_health_r8 import _signed

        monkeypatch.setattr(get_settings(), "foreman_map_orgs",
                            fm.org_b if value else "")
        r = await _signed(fm, "seat_a", "GET", agent_oauth.FOREMAN_MAP_ROUTE)
        assert (r.status_code, r.json()) == NOT_FOUND
        monkeypatch.setattr(get_settings(), "foreman_map_orgs", fm.org_a)
        r = await _signed(fm, "seat_a", "GET", agent_oauth.FOREMAN_MAP_ROUTE)
        assert r.status_code == 200 and set(r.json()) == {"map", "machines", "me"}
