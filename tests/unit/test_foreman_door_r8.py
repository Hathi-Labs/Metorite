"""FORGE-4b (task 5957): the edge door of the Foreman on a real database (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §14.2 FORGE-4, criteria C1, C3,
C4, C5 and C9. The hermetic half is ``test_foreman_door.py``.

Each call goes to the REAL edge app, and from there to the REAL gateway app.
The rows live in a private promoted catalog, as a role with no BYPASSRLS. Each
revoke is the real function of ``agent_tokens``.

Run::

    ~/lanes/r8run uv run pytest tests/unit/test_foreman_door_r8.py -v -rxs

Without the database every test SKIPS, and the run reads green. A skip is not
a pass.

**The mutations (R7).** ``T`` is ``packages/acb_auth/acb_auth/agent_tokens.py``.

* M1. ``T`` ``_BOX_REVOKED_BY_PERSON_SQL`` drops ``revoked_reason``.
  ``test_another_reason_is_plain`` and ``test_a_revoke_with_no_reason_is_plain``.
* M2. ``T`` reads ``agent_token.revoked_at`` in place of the connection.
  ``test_a_dead_token_of_a_live_connection_is_plain``.
* M3. ``T`` ``_BOX_REVOKED_BY_PERSON_SQL`` drops the scope.
  ``test_a_box_that_is_no_runner_is_plain``.
* M4. ``T`` ``_ANY_ACCESS_TOKEN_SQL`` drops the kind.
  ``test_a_token_of_another_kind_is_plain``.
* M5. ``T`` ``_BOX_REVOKED_BY_PERSON_SQL`` drops the credential.
  ``test_a_connection_that_is_no_box_is_plain``.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth, agent_tokens
from acb_common import get_settings
from agent_edge import app as edge_app_module
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_mcp_edge_writes as w
from tests.unit.r8_roles import alter_role
from tests.unit.test_agent_box_health_r8 import (  # noqa: F401 (two are fixtures)
    DOMAIN,
    MEMBER_B,
    OWNER_A,
    RUNNER,
    _connection,
    _in_scope,
    _mcp,
    live,
    live_app,
)
from tests.unit.test_foreman_sync_r8 import (  # noqa: F401 (one is a fixture)
    _body,
    _ids,
    _machine,
    _project,
    _sql,
    fw,
    order,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_DB_GATE = w._DB_GATE
_APP_ROLE = "acb_app_foremandoor"
_APP_PW = "foremandoor_scratch_pw"
OWNER_C = f"owner-c@{DOMAIN}"
PLAIN, REVOKED = (401, {"error": "invalid_token"}), (401, {"error": "revoked"})


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog with three tenants. ``live_app`` uses it."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_foremandoor"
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
    orgs = [str(uuid.uuid4()) for _ in range(3)]
    with eng.begin() as c:
        for oid in orgs:
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :s, :s)"),
                      {"id": oid, "s": f"foremandoor-{uuid.uuid4().hex[:12]}"})
    a, b, c_ = (w._Seeder(eng, oid) for oid in orgs)
    a.member(OWNER_A, ["feature:projects"])
    b.member(MEMBER_B, ["feature:projects"])
    c_.member(OWNER_C, ["feature:projects"])
    ws = SimpleNamespace(admin=eng, org_a=orgs[0], org_b=orgs[1], org_c=orgs[2],
                         a=a, b=b, o=c_, c={}, tok={}, org={})
    write = ("projects:read", "projects:write")
    for name, scopes, box in (("seat_a", (RUNNER,), "vj-pc"),
                              ("seat_a_two", (RUNNER,), "vj-laptop"),
                              # `live` warms the app up with this one.
                              ("box_a_projects", write, "agents-of-vj-pc"),
                              ("oauth_a", write, None)):
        ws.c[name], ws.tok[name] = _connection(a, OWNER_A, scopes, box=box)
        ws.org[name] = a.org
    ws.project, ws.lane = _project(a, OWNER_A, "Forge")
    ws.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield ws

    eng.dispose()
    w._drop_database(admin_url, dedicated)


async def door(ws: Any, raw: str, **over: Any) -> tuple[int, Any]:
    """One call of a Foreman with the token *raw*, through the edge."""
    async def go() -> httpx.Response:
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url="http://edge.test") as client:
            return await client.post(
                agent_oauth.FOREMAN_SYNC_ROUTE, content=json.dumps(_body(ws, **over)),
                headers={"authorization": f"Bearer {raw}",
                         "content-type": "application/json"})
    r = await _in_scope(ws, go)
    return r.status_code, r.json()


async def orders(ws: Any, name: str = "seat_a", **over: Any) -> dict[str, Any]:
    status, out = await door(ws, ws.tok[name], **over)
    assert status == 200, out
    assert set(out) == {"start", "stop", "wait_s"}
    return out


def fresh(ws: Any, *, scopes: tuple[str, ...] = (RUNNER,), seeder: Any = None,
          member: str = OWNER_A, live: str = "1 day") -> tuple[str, str]:  # noqa: F811
    """A new box connection and its token: ``(id, raw token)``."""
    return _connection(seeder or ws.a, member, scopes,
                       box=f"pc-{uuid.uuid4().hex[:8]}", live=live)


async def by_member(ws: Any, cid: str) -> None:
    assert await _in_scope(ws, lambda: agent_tokens.revoke_connection_scoped(
        ws.org_a, cid, member_email=OWNER_A, reason=agent_tokens.REVOKE_MEMBER))


# ── C1 and C9 ───────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheDoor:

    async def test_a_seat_gets_its_order_and_another_seat_gets_none(self, fw) -> None:  # noqa: F811
        assert (await orders(fw))["start"] == []
        await orders(fw)
        row, = _machine(fw)
        assert str(row.connection_id) == fw.c["seat_a"] and row.foreman_version == "0.4.0"
        await orders(fw, "seat_a_two")
        made = await order(fw)
        assert _ids(await orders(fw, "seat_a_two")) == []
        out = await orders(fw)
        assert _ids(out) == [made["id"]] and out["wait_s"] == agent_oauth.FOREMAN_WAIT_S

    async def test_a_token_that_is_no_runner_gets_403(self, fw) -> None:  # noqa: F811
        for name in ("box_a_projects", "oauth_a"):
            assert await door(fw, fw.tok[name]) == (403, {"error": "box_only"})
        assert _machine(fw) == []

    async def test_a_body_that_the_gateway_refuses_is_422(self, fw) -> None:  # noqa: F811
        out = await door(fw, fw.tok["seat_a"], organization_id=fw.org_b)
        assert out == (422, {"error": "invalid_request"}) and _machine(fw) == []

    async def test_the_health_flag_off_is_404_and_never_revoked(
            self, fw, monkeypatch) -> None:  # noqa: F811
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        monkeypatch.setattr(get_settings(), "agent_box_health_orgs", fw.org_b)
        assert await door(fw, fw.tok["seat_a"]) == (404, {"detail": "Not Found"})
        assert await door(fw, raw) == PLAIN

    async def test_the_forge_flag_off_gives_stops_only(self, fw, monkeypatch) -> None:  # noqa: F811
        await orders(fw)
        made = await order(fw)
        assert _ids(await orders(fw)) == [made["id"]]
        job = {"start_id": made["id"], "state": "running"}
        await orders(fw, jobs=[job])
        await order(fw)
        _sql(fw, "UPDATE pm_agent_runs SET status = 'stopping' WHERE id = CAST(:r AS uuid)",
             r=made["run_id"])
        monkeypatch.setattr(get_settings(), "forge_orgs", "")
        out = await orders(fw, jobs=[job])
        assert out["start"] == [] and _ids(out, "stop") == [made["id"]]


# ── C3: a person revoked the machine ────────────────────────────────────────


@_DB_GATE
class TestRevoked:

    async def test_the_member_or_an_admin_revoked_it(self, fw) -> None:  # noqa: F811
        for member, reason in ((OWNER_A, agent_tokens.REVOKE_MEMBER),
                               (None, agent_tokens.REVOKE_ADMIN)):
            cid, raw = fresh(fw)
            assert (await door(fw, raw))[0] == 200
            assert await _in_scope(fw, lambda m=member, r=reason, i=cid:
                                   agent_tokens.revoke_connection_scoped(
                                       fw.org_a, i, member_email=m, reason=r))
            assert await door(fw, raw) == REVOKED, reason
        # The other machines of the member continue.
        assert (await door(fw, fw.tok["seat_a"]))[0] == 200

    async def test_an_admin_revoked_all_box_tokens(self, fw) -> None:  # noqa: F811
        """Organization C only, so the seats of the other tests live."""
        cid, raw = fresh(fw, seeder=fw.o, member=OWNER_C)
        assert (await door(fw, raw))[0] == 200
        ids = await _in_scope(fw, lambda: agent_tokens.revoke_box_connections(
            fw.org_c, reason=agent_tokens.REVOKE_FLAG_OFF))
        assert cid in ids
        assert await door(fw, raw) == REVOKED
        assert (await door(fw, fw.tok["seat_a"]))[0] == 200

    async def test_the_box_flag_off_hides_no_revoke(self, fw, monkeypatch) -> None:  # noqa: F811
        """A leak: the admin turns the flag off, then revokes all."""
        cid, raw = fresh(fw, seeder=fw.o, member=OWNER_C)
        monkeypatch.setattr(get_settings(), "agent_box_tokens_enabled", False)
        assert await door(fw, raw) == PLAIN
        assert cid in await _in_scope(fw, lambda: agent_tokens.revoke_box_connections(
            fw.org_c, reason=agent_tokens.REVOKE_FLAG_OFF))
        assert await door(fw, raw) == REVOKED
        assert await door(fw, fw.tok["seat_a"]) == PLAIN

    async def test_each_token_of_a_revoked_connection_says_revoked(self, fw) -> None:  # noqa: F811
        cid, old = fresh(fw)
        new = await _rotate(fw, cid, now=False)
        await by_member(fw, cid)
        assert await door(fw, old) == REVOKED and await door(fw, new) == REVOKED

    async def test_the_mcp_endpoint_shows_no_difference(self, fw) -> None:  # noqa: F811
        """C5. ``/mcp`` answers a revoked token as it answers an unknown one."""
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        assert await door(fw, raw) == REVOKED
        other = SimpleNamespace(app_dsn=fw.app_dsn, tok={
            "revoked": raw, "unknown": agent_tokens.new_box_token()})
        seen = [await _mcp(other, name, "tools/list", {}) for name in ("revoked", "unknown")]
        assert [r.status_code for r in seen] == [401, 401]
        assert seen[0].content == seen[1].content
        assert seen[0].headers["www-authenticate"] == seen[1].headers["www-authenticate"]


async def _rotate(ws: Any, cid: str, *, now: bool) -> str:
    made = await _in_scope(ws, lambda: agent_tokens.rotate_box_token(
        ws.org_a, cid, member_email=OWNER_A, now=now))
    assert isinstance(made, agent_tokens.BoxToken), made
    return made.token


# ── C4: never `revoked` ─────────────────────────────────────────────────────


@_DB_GATE
class TestNeverRevoked:

    @pytest.mark.parametrize("now", [True, False])
    async def test_a_rotated_token_is_plain(self, fw, now) -> None:  # noqa: F811
        """The main trap: "Rotate now" revokes a token, and the machine is
        still welcome. Without ``now`` the old token ends in 24 hours."""
        cid, old = fresh(fw)
        new = await _rotate(fw, cid, now=now)
        if not now:
            assert (await door(fw, old))[0] == 200
            _sql(fw, "UPDATE agent_token SET expires_at = now() - interval '1 second'"
                     " WHERE token_hash = :h", h=agent_tokens.hash_token(old))
        assert await door(fw, old) == PLAIN
        assert (await door(fw, new))[0] == 200

    async def test_a_dead_token_of_a_live_connection_is_plain(self, fw) -> None:  # noqa: F811
        """The connection holds a reason and no ``revoked_at``. No code
        writes that today, and only ``revoked_at`` is the fact."""
        cid, raw = fresh(fw)
        _sql(fw, "UPDATE agent_connection SET revoked_reason = 'member'"
                 " WHERE id = CAST(:c AS uuid)", c=cid)
        _sql(fw, "UPDATE agent_token SET revoked_at = now()"
                 " WHERE connection_id = CAST(:c AS uuid)", c=cid)
        assert await door(fw, raw) == PLAIN

    @pytest.mark.parametrize("reason", sorted(
        agent_tokens.REVOKE_REASONS - agent_tokens.PERSON_REVOKE_REASONS))
    async def test_another_reason_is_plain(self, fw, reason) -> None:  # noqa: F811
        cid, raw = fresh(fw)
        await _in_scope(fw, lambda: agent_tokens.revoke_connection(
            fw.org_a, cid, reason=reason))
        assert await door(fw, raw) == PLAIN

    @pytest.mark.parametrize("reason", [None, "", "a_later_reason", "MEMBER"])
    async def test_a_revoke_with_no_reason_is_plain(self, fw, reason) -> None:  # noqa: F811
        """NULL is a row from before migration 348. No real function writes
        one of these, so the test writes the row itself."""
        cid, raw = fresh(fw)
        _sql(fw, "UPDATE agent_connection SET revoked_at = now(), revoked_reason = :r"
                 " WHERE id = CAST(:c AS uuid)", c=cid, r=reason)
        assert await door(fw, raw) == PLAIN

    async def test_an_expired_connection_is_plain(self, fw) -> None:  # noqa: F811
        _, raw = fresh(fw, live="-1 minute")
        assert await door(fw, raw) == PLAIN

    async def test_an_unknown_token_is_plain(self, fw) -> None:  # noqa: F811
        assert await door(fw, agent_tokens.new_box_token()) == PLAIN

    async def test_a_deleted_connection_is_plain(self, fw) -> None:  # noqa: F811
        """A deleted organization removes its connections and their tokens."""
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        _sql(fw, "DELETE FROM agent_connection WHERE id = CAST(:c AS uuid)", c=cid)
        assert await door(fw, raw) == PLAIN

    async def test_a_box_that_is_no_runner_is_plain(self, fw) -> None:  # noqa: F811
        cid, raw = fresh(fw, scopes=("projects:read", "projects:write"))
        await by_member(fw, cid)
        assert await door(fw, raw) == PLAIN

    async def test_a_token_of_another_audience_is_plain(self, fw) -> None:  # noqa: F811
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        _sql(fw, "UPDATE agent_token SET resource = 'https://other.example/mcp'"
                 " WHERE connection_id = CAST(:c AS uuid)", c=cid)
        assert await door(fw, raw) == PLAIN

    async def test_a_token_of_another_kind_is_plain(self, fw) -> None:  # noqa: F811
        """Only an access token speaks for a machine (C3)."""
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        _sql(fw, "UPDATE agent_token SET kind = 'refresh'"
                 " WHERE connection_id = CAST(:c AS uuid)", c=cid)
        assert await door(fw, raw) == PLAIN

    async def test_a_connection_that_is_no_box_is_plain(self, fw) -> None:  # noqa: F811
        """The row names ``box:runner``, and it is not a box (C3)."""
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        _sql(fw, "UPDATE agent_connection SET credential = 'oauth'"
                 " WHERE id = CAST(:c AS uuid)", c=cid)
        assert await door(fw, raw) == PLAIN

    async def test_the_access_list_off_is_plain(self, fw, monkeypatch) -> None:  # noqa: F811
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        monkeypatch.setattr(get_settings(), "agent_access_orgs",
                            "00000000-0000-0000-0000-000000000001")
        assert await door(fw, raw) == PLAIN
        assert await door(fw, fw.tok["seat_a"]) == PLAIN

    async def test_a_revoke_during_a_call_is_plain_once(self, fw, monkeypatch) -> None:  # noqa: F811
        """The gateway gives a plain 401. The next call says ``revoked``."""
        from agent_edge import foreman_door

        cid, raw = fresh(fw)
        real = foreman_door.gateway_write

        async def late(*args: Any, **kwargs: Any) -> Any:
            await asyncio.create_task(agent_tokens.revoke_connection_scoped(
                fw.org_a, cid, reason=agent_tokens.REVOKE_ADMIN))
            return await real(*args, **kwargs)

        monkeypatch.setattr(foreman_door, "gateway_write", late)
        assert await door(fw, raw) == PLAIN
        assert await door(fw, raw) == REVOKED

    async def test_the_read_binds_the_tenant_of_the_token(self, fw) -> None:  # noqa: F811
        """RLS proof: the read runs as a role with no BYPASSRLS, and it finds
        the row with no tenant bound by the caller. Another org never sees it."""
        cid, raw = fresh(fw)
        await by_member(fw, cid)
        found = await _in_scope(fw, lambda: agent_tokens.box_revoked_by_person(raw))
        assert found == agent_tokens.RevokedBox(cid, fw.org_a, w.RESOURCE)
