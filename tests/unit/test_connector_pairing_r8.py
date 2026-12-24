"""R8 — the pairing of a local connector on a real database (WS-LNK LNK-2).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.4, §3.8.6 (revoke),
§3.8.7 rules a, h, i and k, §3.8.8, §3.8.14 and §3.9. Migration 582.

Every test runs on a phase-4-promoted catalog with two orgs, as the
NON-privileged app role (NOBYPASSRLS). The edge app and the console routes run
in process, through ``httpx.ASGITransport``.

What this proves:

- the start answers four keys, the row holds two hashes and no code, and no
  org. A domain that an org claims and one that none claims get one shape;
- the start limit: 10 an hour from one source, another address passes, one
  IPv6 /64 shares a count, and 20 starts at once give exactly 10;
- the poll: pending, slow_down that grows by 5, expired_token for an unknown
  and an expired code. After a real approval it answers 200 once, the table
  holds only the SHA-256, and 10 polls at once give one 200 and one row;
- ``lookup_link_credential`` finds org A, and None for a revoked, an idle, a
  non-link, a disconnected and a deleted row. The composite key refuses a
  connection of another org;
- THE HOLE FENCE: a link credential gets nothing from ``agent_tokens``, the
  bearer check of ``/mcp`` and the sandbox door, and a box token gets nothing
  from ``lookup_link_credential``;
- the lookup route, the lockout of one org, 20 wrong codes at once that
  record exactly 5 misses, the pause of each org with a miss in the window
  (LCJ-10: a clean org passes) with one ERROR line, and
  the sweep;
- the approve: a row in org A only, single use, 409 over a URL row, the
  domain warning, the notice, the access rule and its rights, a failed rule
  write that writes nothing, the revoke of a re-pair, two orgs at once, the
  audit line, the cascade of a delete, and Disconnect;
- the deadlock of ``mcp.remove`` and ``mcp.save_link`` is gone;
- the program's own ``pair()`` drives the edge to ``Paired``;
- no captured log line holds a code or a credential.

Run::

    # Slots are shared between lanes, and the H3 fixture drops a database.
    # Pick a free slot: one whose containers `docker ps` does not list.
    export METORITE_SCRATCH_SLOT=<a free slot>
    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_connector_pairing_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from sqlalchemy import text

# ``promoted``, ``app_engine``, ``graph_on_promoted``, ``registry_on_promoted``
# and ``ns`` are fixtures, used by name. The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import (  # noqa: F401
    _assert_non_priv,
    _seed_legacy,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)

pytestmark = _DB_GATE

REPO = Path(__file__).resolve().parents[2]
KEY = "lnk2-r8-current-signing-key-0123456789abcdef"
OLD_KEY = "lnk2-r8-previous-signing-key-0123456789abcd"
DOMAIN_A = "lnk2-a.example"
ADMIN_A = "admin-a@lnk2-r8.test"
ADMIN_B = "admin-b@lnk2-r8.test"
START = {"domain": DOMAIN_A, "machine": "OFFICE-PC", "version": "0.1.0", "kind": "tally"}
REAL_CLIENT = httpx.AsyncClient


def _sha(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _admin(email: str, org: str, *more: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:integrations", "integrations:manage",
                             "admin:members:read", *more]),
        organization_id=org,
    )


def _wipe(p: Any) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM connector_link_credential"))
        c.execute(text("DELETE FROM connector_pairing"))
        for org in (p.org_a, p.org_b):
            c.execute(text(
                "UPDATE organization SET settings = settings - 'integration_access' "
                "WHERE id = CAST(:o AS uuid)"), {"o": org})


@pytest.fixture
async def lnk(ns, monkeypatch):  # noqa: F811 - a fixture
    """The two orgs on the app role, the flag on for both, the keys, a
    domain for org A, and an audit recorder. Each table starts empty."""
    from acb_auth import connector_pairing as cp
    from gateway.routes import integrations_connectors

    # Each test starts with no ERROR line of the ceiling in this process.
    monkeypatch.setattr(cp, "_ceiling_alert_at", None)
    settings = get_settings()
    monkeypatch.setattr(settings, "link_connector_orgs", f"{ns.org_a},{ns.org_b}", raising=False)
    monkeypatch.setattr(settings, "agent_edge_signing_key", KEY, raising=False)
    monkeypatch.setattr(settings, "agent_edge_signing_key_previous", OLD_KEY, raising=False)
    monkeypatch.setattr(settings, "agent_access_enabled", True, raising=False)
    audit: list[tuple[str, str, dict[str, Any]]] = []
    monkeypatch.setattr(
        integrations_connectors, "record_admin_change",
        lambda actor, action, target, **kw: audit.append((action, target, kw)))
    ns.audit = audit
    _wipe(ns)
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE organization SET domain = :d WHERE id = CAST(:o AS uuid)"),
                  {"d": DOMAIN_A, "o": ns.org_a})
        c.execute(text("UPDATE organization SET domain = NULL WHERE id = CAST(:o AS uuid)"),
                  {"o": ns.org_b})
    try:
        yield ns
    finally:
        _wipe(ns)


# ── Doors ───────────────────────────────────────────────────────────────────


async def _edge(path: str, body: Any, *, addr: str = "198.51.100.9") -> httpx.Response:
    from agent_edge.app import create_app

    transport = httpx.ASGITransport(app=create_app(), client=(addr, 40000))
    async with REAL_CLIENT(transport=transport, base_url="http://edge.test") as client:
        return await client.post(path, json=body)


async def _start(addr: str = "198.51.100.9", **over: Any) -> dict[str, Any]:
    res = await _edge("/connectors/pair/start", {**START, **over}, addr=addr)
    assert res.status_code == 200, res.text
    return res.json()


async def _poll(device_code: str) -> httpx.Response:
    return await _edge("/connectors/pair/poll", {"device_code": device_code})


async def _console(user: Any, path: str, body: Any, *, params: dict[str, str] | None = None,
                   headers: dict[str, str] | None = None) -> httpx.Response:
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from gateway.routes import integrations, integrations_connections, integrations_connectors

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(integrations.router)
    app.include_router(integrations_connections.router)
    app.include_router(integrations_connectors.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with REAL_CLIENT(transport=httpx.ASGITransport(app=app),
                               base_url="http://gateway.test") as client:
            return await client.post(path, json=body, params=params, headers=headers)
    finally:
        release_tenant(scope)


def _approve_body(code: str, name: str, **over: Any) -> dict[str, Any]:
    from acb_auth import connector_pairing as cp

    body = {"user_code": code, "name": name, "notice_version": cp.DATA_NOTICE_VERSION,
            "access": {"mode": "admins", "groups": [], "people": []},
            "confirm_other_domain": False}
    body.update(over)
    return body


async def _approve(user: Any, code: str, name: str, **over: Any) -> httpx.Response:
    return await _console(user, "/integrations/connectors/pair/approve",
                          _approve_body(code, name, **over))


async def _lookup(user: Any, code: str) -> httpx.Response:
    return await _console(user, "/integrations/connectors/pair/lookup", {"user_code": code})


def _age(p: Any, device_code: str, secs: int = 60) -> None:
    """Move the last poll back, as if *secs* seconds passed."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE connector_pairing SET last_polled_at = now() - make_interval(secs => :s) "
            "WHERE device_code_hash = :h"), {"s": secs, "h": _sha(device_code)})


def _q(p: Any, sql: str, **params: Any) -> list[Any]:
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).mappings().all())


def _name(tag: str) -> str:
    return f"lnk2-{tag}-{uuid.uuid4().hex[:6]}"


async def _pair(p: Any, org: str, name: str, *, admin: str = ADMIN_A,
                addr: str = "198.51.100.9") -> tuple[str, str, dict[str, Any]]:
    """Start, approve and poll once. ``(credential, connection id, start)``."""
    started = await _start(addr=addr, domain=DOMAIN_A)
    res = await _approve(_admin(admin, org), started["user_code"], name,
                         confirm_other_domain=org != p.org_a)
    assert res.status_code == 200, res.text
    _age(p, started["device_code"])
    polled = await _poll(started["device_code"])
    assert polled.status_code == 200, polled.text
    body = polled.json()
    return body["credential"], body["connector_id"], started


# ── The start ───────────────────────────────────────────────────────────────


async def test_the_start_answers_four_keys_and_stores_two_hashes(lnk, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    body = await _start()
    assert set(body) == {"device_code", "user_code", "expires_in", "interval"}
    assert body["expires_in"] == 600 and body["interval"] == 5
    assert len(body["user_code"]) == 8 and len(body["device_code"]) >= 32
    [row] = _q(lnk, "SELECT *, row_to_json(t)::text AS whole FROM connector_pairing t")
    assert row["kind"] == "pairing" and row["organization_id"] is None
    assert row["approved_at"] is None and row["connection_id"] is None
    assert row["device_code_hash"] == _sha(body["device_code"])
    assert len(row["user_code_hash"]) == 64
    assert body["user_code"] not in row["whole"] and body["device_code"] not in row["whole"]
    assert row["source_addr"] == "198.51.100.9" and row["typed_domain"] == DOMAIN_A


async def test_a_claimed_and_an_unclaimed_domain_get_one_shape(lnk) -> None:
    claimed = await _start(domain=DOMAIN_A)
    unclaimed = await _start(domain="nobody-uses-this.example")
    assert set(claimed) == set(unclaimed)
    assert {k: type(v) for k, v in claimed.items()} == {k: type(v) for k, v in unclaimed.items()}
    assert (claimed["expires_in"], claimed["interval"]) == (unclaimed["expires_in"],
                                                            unclaimed["interval"])


async def test_the_start_limit_counts_one_source(lnk) -> None:
    for _ in range(10):
        await _start(addr="198.51.100.20")
    res = await _edge("/connectors/pair/start", START, addr="198.51.100.20")
    assert res.status_code == 429 and res.headers["cache-control"] == "no-store"
    await _start(addr="198.51.100.21")
    for i in range(10):
        await _start(addr=f"2001:db8:5:6::{i + 1:x}")
    res = await _edge("/connectors/pair/start", START, addr="2001:db8:5:6:ffff::1")
    assert res.status_code == 429
    await _start(addr="2001:db8:5:7::1")


async def test_twenty_starts_at_once_give_exactly_ten(lnk) -> None:
    answers = await asyncio.gather(*[
        _edge("/connectors/pair/start", START, addr="198.51.100.30") for _ in range(20)])
    codes = sorted(a.status_code for a in answers)
    assert codes == [200] * 10 + [429] * 10, codes
    [row] = _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE source_key = '198.51.100.30'")
    assert row["n"] == 10


def _fill_starts(p: Any, n: int, *, minutes: int = 10) -> None:
    """*n* pairing rows of *minutes* ago, each of its own source. Each one
    expired one minute after its start."""
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO connector_pairing (kind, device_code_hash, user_code_hash, "
            "connector_kind, machine, program_version, typed_domain, source_addr, source_key, "
            "created_at, expires_at) "
            "SELECT 'pairing', md5('d' || i || '-' || CAST(:m AS text)) || md5('e' || i), "
            "md5('u' || i || '-' || CAST(:m AS text)) || md5('v' || i), "
            "'tally', 'PC', '1', 'x.example', '', 'fill-' || CAST(:m AS text) || '-' || i, "
            "now() - make_interval(mins => CAST(:m AS integer)), "
            "now() - make_interval(mins => CAST(:m AS integer) - 1) "
            "FROM generate_series(1, :n) AS i"), {"n": n, "m": minutes})


def _ceiling_lines(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in logs if e.get("event") == "connector_pair.start_ceiling"]


async def test_the_alert_at_2000_refuses_nothing_and_writes_one_error_line(lnk) -> None:
    """Row b, the owner's numbers: the start that takes all sources to 2000
    in the hour succeeds, and writes one ERROR line. The next start succeeds
    too, and the throttle holds back a second line."""
    from acb_auth import connector_pairing as cp

    assert (cp.START_ALERT, cp.START_CEILING) == (2000, 20000)
    _fill_starts(lnk, cp.START_ALERT - 2)
    with structlog.testing.capture_logs() as logs:
        await _start(addr="198.51.100.49")
        assert _ceiling_lines(logs) == []
        await _start(addr="198.51.100.50")
        await _start(addr="198.51.100.51")
    errors = _ceiling_lines(logs)
    assert len(errors) == 1 and errors[0]["log_level"] == "error", errors
    assert errors[0]["starts"] == cp.START_ALERT and errors[0]["refused"] is False
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing "
                   "WHERE kind = 'pairing'")[0]["n"] == cp.START_ALERT + 1


async def test_the_ceiling_refuses_every_source_with_the_true_retry_after(lnk,
                                                                        monkeypatch) -> None:
    """Row b with small numbers: alert at 2, refuse at 4. Four starts of 50,
    40, 30 and 20 minutes ago fill the hour, so the oldest one frees a place
    in 10 minutes. A Retry-After from the alert (2) would say 30 minutes."""
    from acb_auth import connector_pairing as cp

    monkeypatch.setattr(cp, "START_ALERT", 2)
    monkeypatch.setattr(cp, "START_CEILING", 4)
    for minutes in (50, 40, 30, 20):
        _fill_starts(lnk, 1, minutes=minutes)
    with structlog.testing.capture_logs() as logs:
        for addr in ("198.51.100.52", "2001:db8:9::1", "198.51.100.52"):
            res = await _edge("/connectors/pair/start", START, addr=addr)
            assert res.status_code == 429 and res.json() == {"error": "rate_limited"}
            assert 590 <= int(res.headers["retry-after"]) <= 601, res.headers["retry-after"]
    errors = _ceiling_lines(logs)
    assert len(errors) == 1 and errors[0]["refused"] is True, errors
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing "
                   "WHERE kind = 'pairing'")[0]["n"] == 4


async def test_over_the_ceiling_the_retry_after_counts_from_the_ceiling(lnk,
                                                                       monkeypatch) -> None:
    """Six starts in the hour and a ceiling of 4: three starts must leave the
    hour before a start fits, so the answer waits for the third oldest start
    (30 minutes ago). A Retry-After from the alert (2) would say 45 minutes."""
    from acb_auth import connector_pairing as cp

    monkeypatch.setattr(cp, "START_ALERT", 2)
    monkeypatch.setattr(cp, "START_CEILING", 4)
    for minutes in (50, 40, 30, 20, 15, 12):
        _fill_starts(lnk, 1, minutes=minutes)
    res = await _edge("/connectors/pair/start", START, addr="198.51.100.53")
    assert res.status_code == 429
    assert 1790 <= int(res.headers["retry-after"]) <= 1801, res.headers["retry-after"]


async def test_starts_of_many_sources_at_once_stop_at_the_ceiling(lnk, monkeypatch) -> None:
    """20 starts at once from 20 sources, 10 under the ceiling and over the
    alert: exactly 10 pass, and the throttle lets exactly one ERROR line out."""
    from acb_auth import connector_pairing as cp

    monkeypatch.setattr(cp, "START_ALERT", 15)
    monkeypatch.setattr(cp, "START_CEILING", 30)
    _fill_starts(lnk, 20)
    with structlog.testing.capture_logs() as logs:
        answers = await asyncio.gather(*[
            _edge("/connectors/pair/start", START, addr=f"198.51.100.{100 + i}")
            for i in range(20)])
    codes = sorted(a.status_code for a in answers)
    assert codes == [200] * 10 + [429] * 10, codes
    assert len(_ceiling_lines(logs)) == 1
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing "
                   "WHERE kind = 'pairing'")[0]["n"] == 30


async def test_old_starts_leave_the_ceiling_after_one_hour(lnk, monkeypatch) -> None:
    from acb_auth import connector_pairing as cp

    monkeypatch.setattr(cp, "START_ALERT", 5)
    monkeypatch.setattr(cp, "START_CEILING", 8)
    _fill_starts(lnk, 8)
    res = await _edge("/connectors/pair/start", START, addr="198.51.100.60")
    assert res.status_code == 429
    with lnk.admin_engine.begin() as c:
        c.execute(text("UPDATE connector_pairing SET created_at = now() - interval '61 minutes', "
                       "expires_at = now() - interval '60 minutes' "
                       "WHERE source_key = 'fill-10-1'"))
    await _start(addr="198.51.100.60")


async def test_a_refill_at_the_alert_writes_no_second_line_in_ten_minutes(lnk,
                                                                          monkeypatch) -> None:
    """Review round 1: when old starts leave the hour, the next start reaches
    the alert again. One process writes the line at most once in 10 minutes,
    for a start that passes and for a start that the ceiling refuses."""
    from acb_auth import connector_pairing as cp

    monkeypatch.setattr(cp, "START_ALERT", 5)
    monkeypatch.setattr(cp, "START_CEILING", 6)
    _fill_starts(lnk, 4)
    with structlog.testing.capture_logs() as logs:
        await _start(addr="198.51.100.70")
        with lnk.admin_engine.begin() as c:
            c.execute(text("UPDATE connector_pairing SET created_at = now() - interval '61 minutes', "
                           "expires_at = now() - interval '60 minutes' "
                           "WHERE source_key = 'fill-10-1'"))
        await _start(addr="198.51.100.71")
        await _start(addr="198.51.100.72")
        res = await _edge("/connectors/pair/start", START, addr="198.51.100.73")
        assert res.status_code == 429
    errors = _ceiling_lines(logs)
    assert len(errors) == 1, errors


# ── The poll ────────────────────────────────────────────────────────────────


async def test_the_poll_before_the_approval(lnk) -> None:
    started = await _start()
    code = started["device_code"]
    first = await _poll(code)
    assert first.status_code == 400 and first.json() == {"error": "slow_down"}
    [row] = _q(lnk, "SELECT interval_s FROM connector_pairing")
    assert row["interval_s"] == 10
    second = await _poll(code)
    assert second.json() == {"error": "slow_down"}
    assert _q(lnk, "SELECT interval_s FROM connector_pairing")[0]["interval_s"] == 15
    _age(lnk, code)
    pending = await _poll(code)
    assert pending.status_code == 400 and pending.json() == {"error": "authorization_pending"}
    unknown = await _poll("x" * 43)
    assert unknown.status_code == 400 and unknown.json() == {"error": "expired_token"}
    with lnk.admin_engine.begin() as c:
        c.execute(text("UPDATE connector_pairing SET created_at = now() - interval '11 minutes', "
                       "expires_at = now() - interval '1 minute'"))
    _age(lnk, code)
    expired = await _poll(code)
    assert expired.json() == {"error": "expired_token"}


async def test_after_a_real_approval_the_poll_answers_200_once(lnk) -> None:
    from acb_auth import connector_pairing as cp

    name = _name("once")
    credential, connection_id, started = await _pair(lnk, lnk.org_a, name)
    assert cp.well_formed_credential(credential)
    again = await _poll(started["device_code"])
    assert again.status_code == 400 and again.json() == {"error": "expired_token"}
    [row] = _q(lnk, "SELECT *, row_to_json(t)::text AS whole FROM connector_link_credential t")
    assert row["credential_hash"] == _sha(credential)
    assert credential not in row["whole"]
    assert str(row["organization_id"]) == lnk.org_a and str(row["connection_id"]) == connection_id
    [pairing] = _q(lnk, "SELECT * FROM connector_pairing WHERE kind = 'pairing'")
    assert pairing["claimed_at"] is not None


async def test_ten_polls_at_once_give_one_200_and_one_credential(lnk) -> None:
    started = await _start()
    res = await _approve(_admin(ADMIN_A, lnk.org_a), started["user_code"], _name("ten"))
    assert res.status_code == 200, res.text
    _age(lnk, started["device_code"])
    answers = await asyncio.gather(*[_poll(started["device_code"]) for _ in range(10)])
    assert sorted(a.status_code for a in answers) == [200] + [400] * 9
    assert {a.json()["error"] for a in answers if a.status_code == 400} == {"expired_token"}
    [row] = _q(lnk, "SELECT count(*) AS n FROM connector_link_credential")
    assert row["n"] == 1


# ── The credential ──────────────────────────────────────────────────────────


async def test_lookup_link_credential_finds_org_a_and_refuses_the_rest(lnk) -> None:
    from acb_auth import connector_pairing as cp

    name = _name("look")
    credential, connection_id, _ = await _pair(lnk, lnk.org_a, name)
    found = await cp.lookup_link_credential(credential)
    assert found is not None
    assert (found.organization_id, found.connection_id, found.name) == (
        lnk.org_a, connection_id, name)
    assert credential not in repr(found)

    def _set(sql: str) -> None:
        with lnk.admin_engine.begin() as c:
            c.execute(text(sql), {"id": connection_id})

    # Idle for 91 days.
    _set("UPDATE connector_link_credential SET created_at = now() - interval '91 days' "
         "WHERE connection_id = CAST(:id AS uuid)")
    assert await cp.lookup_link_credential(credential) is None
    _set("UPDATE connector_link_credential SET created_at = now() "
         "WHERE connection_id = CAST(:id AS uuid)")
    assert await cp.lookup_link_credential(credential) is not None
    # A row that is not a link row.
    _set("UPDATE integration_connections SET provider_meta = provider_meta || "
         "'{\"transport\": \"http-sse\"}'::jsonb WHERE id = CAST(:id AS uuid)")
    assert await cp.lookup_link_credential(credential) is None
    _set("UPDATE integration_connections SET provider_meta = provider_meta || "
         "'{\"transport\": \"link\"}'::jsonb WHERE id = CAST(:id AS uuid)")
    # A disconnected row.
    _set("UPDATE integration_connections SET status = 'disconnected' WHERE id = CAST(:id AS uuid)")
    assert await cp.lookup_link_credential(credential) is None
    _set("UPDATE integration_connections SET status = 'needs_reconnect' "
         "WHERE id = CAST(:id AS uuid)")
    assert await cp.lookup_link_credential(credential) is not None
    # Revoked.
    live = await cp.lookup_link_credential(credential)
    ended = await cp.revoke_link(credential, reason=cp.REVOKE_PROGRAM)
    assert ended == cp.RevokedLink(credential_id=live.credential_id,
                                   organization_id=live.organization_id,
                                   connection_id=live.connection_id)
    assert await cp.lookup_link_credential(credential) is None
    assert await cp.revoke_link(credential, reason=cp.REVOKE_PROGRAM) is None
    assert await cp.revoke_link_credential(credential, reason=cp.REVOKE_PROGRAM) is False
    # Deleted: the cascade takes the credential row.
    credential2, connection2, _ = await _pair(lnk, lnk.org_a, _name("gone"))
    with lnk.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE id = CAST(:id AS uuid)"),
                  {"id": connection2})
    assert await cp.lookup_link_credential(credential2) is None
    assert _q(lnk, "SELECT 1 FROM connector_link_credential WHERE connection_id = "
                   "CAST(:id AS uuid)", id=connection2) == []


async def test_the_composite_key_refuses_a_connection_of_another_org(lnk) -> None:
    from sqlalchemy.exc import IntegrityError

    _, connection_id, _ = await _pair(lnk, lnk.org_a, _name("fk"))
    with pytest.raises(IntegrityError), lnk.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO connector_link_credential (credential_hash, organization_id, "
            "connection_id) VALUES (:h, CAST(:o AS uuid), CAST(:c AS uuid))"),
            {"h": "0" * 64, "o": lnk.org_b, "c": connection_id})
    with pytest.raises(IntegrityError), lnk.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO connector_pairing (kind, device_code_hash, user_code_hash, "
            "connector_kind, machine, program_version, typed_domain, source_addr, source_key, "
            "expires_at, organization_id, approved_at, connection_id) VALUES ('pairing', :h, "
            ":h, 'tally', 'PC', '1', 'x.example', '', '', now() + interval '5 minutes', "
            "CAST(:o AS uuid), now(), CAST(:c AS uuid))"),
            {"h": "1" * 64, "o": lnk.org_b, "c": connection_id})


async def test_the_hole_fence_a_link_credential_opens_no_other_door(lnk) -> None:
    """D2: the credential is in its own table. It never authenticates on
    ``/mcp``, as an agent token, or at the sandbox door. A box token never
    passes the link lookup."""
    from acb_auth import agent_tokens, sandbox_capabilities
    from acb_auth import connector_pairing as cp
    from agent_edge import bearer

    credential, _, _ = await _pair(lnk, lnk.org_a, _name("hole"))
    for kind in (agent_tokens.ACCESS, agent_tokens.REFRESH, agent_tokens.CODE):
        assert await agent_tokens.lookup_token(credential, kind=kind) is None
    with pytest.raises(bearer.BearerRefused) as refused:
        await bearer.authenticate(f"Bearer {credential}", "198.51.100.9")
    assert refused.value.status == 401
    assert await sandbox_capabilities.lookup(credential) is None
    box = agent_tokens.BOX_TOKEN_PREFIX + "a" * 43
    assert await cp.lookup_link_credential(box) is None
    # The hash of a link credential is not in any agent table either.
    assert _q(lnk, "SELECT 1 FROM agent_token WHERE token_hash = :h", h=_sha(credential)) == []


# ── The lookup and the limits ───────────────────────────────────────────────


async def test_the_lookup_route_shows_the_fields_twice_and_takes_nothing(lnk, monkeypatch) -> None:
    from acb_auth import UserContext, UserRole, build_access

    started = await _start(domain="other.example", addr="203.0.113.5")
    admin = _admin(ADMIN_A, lnk.org_a)
    first = await _lookup(admin, started["user_code"].lower())
    second = await _lookup(admin, started["user_code"])
    assert first.status_code == 200 and first.json() == second.json()
    body = first.json()
    assert set(body) == {"kind", "machine", "version", "domain", "domain_matches", "org_domain",
                         "source_addr", "started_at", "expires_at"}
    assert (body["kind"], body["machine"], body["version"]) == ("tally", "OFFICE-PC", "0.1.0")
    assert (body["domain"], body["org_domain"], body["domain_matches"]) == (
        "other.example", DOMAIN_A, False)
    assert body["source_addr"] == "203.0.113.5"
    member = UserContext(email="m@lnk2-r8.test", role=UserRole.EMPLOYEE,
                         access=build_access(["feature:integrations"]),
                         organization_id=lnk.org_a)
    assert (await _lookup(member, started["user_code"])).status_code == 403
    monkeypatch.setattr(get_settings(), "link_connector_orgs", lnk.org_b, raising=False)
    assert (await _lookup(admin, started["user_code"])).status_code == 404
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'miss'")[0]["n"] == 0


def _wrong(right: str) -> str:
    from acb_auth import connector_pairing as cp

    while True:
        code = cp.new_user_code()
        if code != right:
            return code


async def test_five_misses_lock_the_form_even_for_a_right_code(lnk) -> None:
    started = await _start()
    other = await _start(addr="198.51.100.40")
    admin_a = _admin(ADMIN_A, lnk.org_a)
    for _ in range(5):
        res = await _lookup(admin_a, _wrong(started["user_code"]))
        assert res.status_code == 422 and res.json()["detail"] == {"code": "wrong_code"}
    locked = await _approve(admin_a, started["user_code"], _name("lock"))
    assert locked.status_code == 429 and locked.json()["detail"] == {"code": "locked"}
    assert 1 <= int(locked.headers["retry-after"]) <= 900
    assert _q(lnk, "SELECT approved_at FROM connector_pairing WHERE device_code_hash = :h",
              h=_sha(started["device_code"]))[0]["approved_at"] is None
    open_b = await _lookup(_admin(ADMIN_B, lnk.org_b), other["user_code"])
    assert open_b.status_code == 200, open_b.text
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'miss' "
                   "AND organization_id = CAST(:o AS uuid)", o=lnk.org_a)[0]["n"] == 5


async def test_twenty_wrong_codes_at_once_record_exactly_five(lnk) -> None:
    started = await _start()
    admin_a = _admin(ADMIN_A, lnk.org_a)
    answers = await asyncio.gather(*[
        _approve(admin_a, _wrong(started["user_code"]), _name("burst")) for _ in range(20)])
    assert sorted(a.status_code for a in answers) == [422] * 5 + [429] * 15
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'miss'")[0]["n"] == 5


def _misses(c: Any, org: str, n: int, minutes: int) -> None:
    c.execute(text(
        "INSERT INTO connector_pairing (kind, organization_id, created_at) "
        "SELECT 'miss', CAST(:o AS uuid), now() - make_interval(mins => :m) "
        "FROM generate_series(1, :n)"), {"o": org, "m": minutes, "n": n})


@pytest.fixture
def more_orgs(lnk, monkeypatch):
    """Twenty more orgs on the flag, so the misses of every org can pass 200
    with each org in its share of 10 (row a). The delete cascades to their
    misses."""
    ids = [str(uuid.uuid4()) for _ in range(20)]
    monkeypatch.setattr(get_settings(), "link_connector_orgs",
                        ",".join([lnk.org_a, lnk.org_b, *ids]), raising=False)
    with lnk.admin_engine.begin() as c:
        for org in ids:
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (CAST(:id AS uuid), :s, :s)"),
                      {"id": org, "s": f"lnk-open-ab-{org[:8]}"})
    try:
        yield ids
    finally:
        with lnk.admin_engine.begin() as c:
            c.execute(text("DELETE FROM organization WHERE id = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": ids})


def test_the_share_is_ten() -> None:
    from acb_auth import connector_pairing as cp

    assert cp.ORG_PAUSE_SHARE == 10


class _Orgs:
    """Extra orgs, made by the admin role and deleted at the end. The delete
    cascades to their miss rows."""

    def __init__(self, p: Any, n: int) -> None:
        self.p = p
        self.ids = [str(uuid.uuid4()) for _ in range(n)]

    def __enter__(self) -> list[str]:
        with self.p.admin_engine.begin() as c:
            for oid in self.ids:
                slug = f"lcj10-{oid[:8]}"
                c.execute(text("INSERT INTO organization (id, slug, display_name) "
                               "VALUES (CAST(:id AS uuid), :s, :s)"), {"id": oid, "s": slug})
        return self.ids

    def __exit__(self, *exc: Any) -> None:
        with self.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM organization WHERE id = ANY(CAST(:ids AS uuid[]))"),
                      {"ids": self.ids})


async def test_more_than_200_misses_pause_each_org_with_a_miss_and_one_error_line(
        lnk, more_orgs) -> None:
    """LCJ-10 with the share of 10 (row a): 19 orgs at their share of 10 and
    org B with 30 (counts 10) make a capped count of 200. The next miss of
    org A crosses it. Org A and org B have misses, so they pause. A clean org
    passes. The ERROR line comes once."""
    clean = more_orgs[19]
    started = await _start()
    with lnk.admin_engine.begin() as c:
        for org in more_orgs[:19]:
            _misses(c, org, 10, 30)
        _misses(c, lnk.org_b, 30, 30)
    admin_a = _admin(ADMIN_A, lnk.org_a)
    with structlog.testing.capture_logs() as logs:
        crossing = await _lookup(admin_a, _wrong(started["user_code"]))
        assert crossing.status_code == 422, crossing.text
        for admin in (admin_a, _admin(ADMIN_B, lnk.org_b)):
            paused = await _lookup(admin, started["user_code"])
            assert paused.status_code == 429 and paused.json()["detail"] == {"code": "paused"}
        open_c = await _lookup(_admin("admin-c@lnk2-r8.test", clean), started["user_code"])
        assert open_c.status_code == 200, open_c.text
    errors = [e for e in logs if e.get("event") == "connector_pair.paused"]
    assert len(errors) == 1 and errors[0]["log_level"] == "error"
    assert errors[0]["misses"] == 201


async def test_orgs_with_misses_do_not_pause_a_clean_org(lnk) -> None:
    """LCJ-10 with the share of 10: 22 other orgs hold 10 misses each, 20
    minutes old, and org B holds 1 miss, 50 minutes old. The capped count is
    221. Org A has none, so it passes: the right code is 200 and a wrong one
    is 422. Org B has a miss, so it pauses. Its newest miss is 50 minutes
    old, so its pause ends in 10 minutes. The capped count falls to 200 in
    40, so the earlier time is the 10 of org B."""
    started = await _start()
    with _Orgs(lnk, 22) as others:
        with lnk.admin_engine.begin() as c:
            _misses(c, lnk.org_b, 1, 50)
            for org in others:
                _misses(c, org, 10, 20)
        admin_a = _admin(ADMIN_A, lnk.org_a)
        open_a = await _lookup(admin_a, started["user_code"])
        assert open_a.status_code == 200, open_a.text
        paused = await _lookup(_admin(ADMIN_B, lnk.org_b), started["user_code"])
        assert paused.status_code == 429 and paused.json()["detail"] == {"code": "paused"}
        assert 590 <= int(paused.headers["retry-after"]) <= 601, paused.headers["retry-after"]
        # The remainder: in a pause, a new org gets one guess, then it pauses.
        guess = await _lookup(admin_a, _wrong(started["user_code"]))
        assert guess.status_code == 422 and guess.json()["detail"] == {"code": "wrong_code"}
        after = await _lookup(admin_a, started["user_code"])
        assert after.status_code == 429 and after.json()["detail"] == {"code": "paused"}


async def test_one_org_counts_at_most_its_share_toward_the_pause(lnk) -> None:
    """Row a: 300 wrong codes of org B count 10, so no org is paused."""
    started = await _start()
    with lnk.admin_engine.begin() as c:
        _misses(c, lnk.org_b, 300, 30)
    for admin in (_admin(ADMIN_A, lnk.org_a), _admin(ADMIN_B, lnk.org_b)):
        res = await _lookup(admin, started["user_code"])
        assert res.status_code == 200, res.text


async def test_a_miss_of_an_org_over_its_share_does_not_cross(lnk, more_orgs) -> None:
    """At a capped count of 200, a miss of org B (already at 10) adds nothing.
    No ERROR line, and the form stays open."""
    started = await _start()
    with lnk.admin_engine.begin() as c:
        for org in more_orgs[:19]:
            _misses(c, org, 10, 30)
        _misses(c, lnk.org_b, 15, 30)
    admin_b = _admin(ADMIN_B, lnk.org_b)
    with structlog.testing.capture_logs() as logs:
        miss = await _lookup(admin_b, _wrong(started["user_code"]))
        assert miss.status_code == 422, miss.text
        res = await _lookup(_admin(ADMIN_A, lnk.org_a), started["user_code"])
        assert res.status_code == 200, res.text
    assert not [e for e in logs if e.get("event") == "connector_pair.paused"]


async def test_the_retry_after_of_a_pause_is_when_the_rolling_count_falls(lnk, more_orgs) -> None:
    """The pause lasts until the rolling 60-minute count is 200 or less. With
    203 misses, the third oldest decides: 50 minutes old, so 10 minutes are
    left, not a fixed 15. Org B asks: since LCJ-10, only an org with a miss in
    the window pauses. Its newest miss ends in 40 minutes, so the earlier
    time is still the 10 minutes of the count."""
    started = await _start()
    with lnk.admin_engine.begin() as c:
        _misses(c, lnk.org_b, 2, 55)
        _misses(c, lnk.org_b, 1, 50)
        for org in more_orgs:
            _misses(c, org, 10, 20)
    paused = await _lookup(_admin(ADMIN_B, lnk.org_b), started["user_code"])
    assert paused.status_code == 429 and paused.json()["detail"] == {"code": "paused"}
    assert 590 <= int(paused.headers["retry-after"]) <= 601, paused.headers["retry-after"]


async def test_the_retry_after_reads_only_the_misses_inside_each_share(lnk, more_orgs) -> None:
    """Org B has 20 misses over its share, 50 minutes old. They change no
    count when they leave the window, so they never decide the end of the
    pause. The capped count is 203, and the third oldest counted miss is 55
    minutes old: 5 minutes are left. An uncapped count reads 10 minutes."""
    started = await _start()
    with lnk.admin_engine.begin() as c:
        _misses(c, more_orgs[19], 3, 55)
        _misses(c, lnk.org_b, 20, 50)
        _misses(c, lnk.org_b, 10, 10)
        for org in more_orgs[:19]:
            _misses(c, org, 10, 20)
    paused = await _lookup(_admin(ADMIN_B, lnk.org_b), started["user_code"])
    assert paused.status_code == 429 and paused.json()["detail"] == {"code": "paused"}
    assert 290 <= int(paused.headers["retry-after"]) <= 301, paused.headers["retry-after"]


# ── The goal of row a, through the real route (review round 1) ──────────────


def _pass_15_minutes(p: Any) -> None:
    """Move every miss 15 minutes and 1 second back, as if that time passed.
    The lock of 5 in 15 minutes then lets each org try again."""
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE connector_pairing SET created_at = created_at "
                       "- interval '15 minutes 1 second' WHERE kind = 'miss'"))


async def _feed(p: Any, orgs: list[str], rounds: int, right: str) -> list[int]:
    """Each org sends wrong codes through the lookup route until its lock
    refuses, in *rounds* windows of 15 minutes. The route runs lock_org, gate
    and record_miss. The status codes of the last try of each org and round."""
    last: list[int] = []
    for n in range(rounds):
        if n:
            _pass_15_minutes(p)
        for org in orgs:
            admin = _admin(f"feeder@{org[:8]}.test", org)
            for _ in range(5):
                res = await _lookup(admin, _wrong(right))
                assert res.status_code in (422, 429), res.text
            res = await _lookup(admin, _wrong(right))
            last.append(res.status_code)
    return last


async def test_eleven_orgs_at_their_lock_do_not_pause_the_others(lnk, more_orgs) -> None:
    """The case of row a: 11 orgs each send 5 wrong codes, wait 15 minutes,
    4 times in one hour. That is 220 wrong codes, and each org counts 10, so
    the count is 110. The pause of every org stays off."""
    started = await _start()
    feeders = [lnk.org_b, *more_orgs[:10]]
    with structlog.testing.capture_logs() as logs:
        last = await _feed(lnk, feeders, 4, started["user_code"])
    assert set(last) == {429}, last  # the lock of each org holds
    counted = _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'miss' "
                      "AND created_at > now() - interval '1 hour'")[0]["n"]
    assert counted == 220, counted
    res = await _lookup(_admin(ADMIN_A, lnk.org_a), started["user_code"])
    assert res.status_code == 200, res.text
    assert not [e for e in logs if e.get("event") == "connector_pair.paused"]


async def test_twenty_one_orgs_at_their_share_pause_every_org(lnk, more_orgs) -> None:
    """ceil(201 / 10) = 21 orgs that each send 10 wrong codes in the hour
    pass the 200, and the pause of every org goes on with one ERROR line."""
    started = await _start()
    feeders = [lnk.org_b, *more_orgs]
    with structlog.testing.capture_logs() as logs:
        await _feed(lnk, feeders, 2, started["user_code"])
    res = await _lookup(_admin(ADMIN_B, lnk.org_b), started["user_code"])
    assert res.status_code == 429 and res.json()["detail"] == {"code": "paused"}, res.text
    clean = await _lookup(_admin(ADMIN_A, lnk.org_a), started["user_code"])
    assert clean.status_code == 200, clean.text  # org A has no miss (LCJ-10)
    assert len([e for e in logs if e.get("event") == "connector_pair.paused"]) == 1


async def test_the_sweep_deletes_rows_older_than_two_hours(lnk) -> None:
    from acb_auth import connector_pairing as cp

    with lnk.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO connector_pairing (kind, organization_id, created_at) VALUES "
            "('miss', CAST(:o AS uuid), now() - interval '3 hours'), "
            "('miss', CAST(:o AS uuid), now() - interval '1 hour')"), {"o": lnk.org_a})
        c.execute(text(
            "INSERT INTO connector_pairing (kind, device_code_hash, user_code_hash, "
            "connector_kind, machine, program_version, typed_domain, source_addr, source_key, "
            "created_at, expires_at) VALUES ('pairing', :h, :h, 'tally', 'PC', '1', "
            "'x.example', '', '', now() - interval '5 hours', now() - interval '290 minutes')"),
            {"h": "2" * 64})
    assert await cp.sweep() == 2
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing")[0]["n"] == 1
    # Each start sweeps too.
    with lnk.admin_engine.begin() as c:
        c.execute(text("INSERT INTO connector_pairing (kind, organization_id, created_at) "
                       "VALUES ('miss', CAST(:o AS uuid), now() - interval '3 hours')"),
                  {"o": lnk.org_a})
    await _start()
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE created_at < "
                   "now() - interval '2 hours'")[0]["n"] == 0


# ── The approve ─────────────────────────────────────────────────────────────


def _registry(p: Any, org: str) -> dict[str, Any]:
    rows = _q(p, "SELECT id, provider, status, provider_meta, credentials_encrypted, "
                 "connected_by FROM integration_connections WHERE organization_id = "
                 "CAST(:o AS uuid) AND provider LIKE 'mcp:%'", o=org)
    return {r["provider"].removeprefix("mcp:"): dict(r) for r in rows}


async def test_the_approve_writes_the_row_in_org_a_only(lnk) -> None:
    from acb_auth import connector_pairing as cp

    name = _name("a-only")
    started = await _start()
    res = await _approve(_admin(ADMIN_A, lnk.org_a), started["user_code"], name, label="Tally")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "needs_reconnect" and body["domain_matches"] is True
    rows_a, rows_b = _registry(lnk, lnk.org_a), _registry(lnk, lnk.org_b)
    assert name in rows_a and name not in rows_b
    row = rows_a[name]
    meta = row["provider_meta"]
    assert meta["transport"] == "link" and "url" not in meta and meta["label"] == "Tally"
    assert row["credentials_encrypted"] is None and row["connected_by"] == ADMIN_A
    connector = meta["connector"]
    assert set(connector) == {"kind", "machine", "version", "domain", "notice_version",
                              "notice_accepted_at"}
    assert connector["notice_version"] == cp.DATA_NOTICE_VERSION
    assert connector["notice_accepted_at"]
    [pairing] = _q(lnk, "SELECT organization_id, connection_id, approved_at FROM "
                        "connector_pairing WHERE kind = 'pairing'")
    assert str(pairing["organization_id"]) == lnk.org_a
    assert str(pairing["connection_id"]) == str(row["id"]) == body["connector_id"]


async def test_a_second_approve_of_a_used_code_is_a_wrong_code_and_a_miss(lnk) -> None:
    started = await _start()
    admin = _admin(ADMIN_A, lnk.org_a)
    assert (await _approve(admin, started["user_code"], _name("used"))).status_code == 200
    again = await _approve(admin, started["user_code"], _name("used2"))
    assert again.status_code == 422 and again.json()["detail"] == {"code": "wrong_code"}
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'miss'")[0]["n"] == 1


async def test_an_approve_over_a_url_row_is_409_and_the_record_stays(lnk) -> None:
    from gateway.connections import mcp

    name = _name("url")
    await mcp.save(lnk.org_a, name=name, url="https://mcp.example.com/mcp", headers={},
                   connected_by="r8")
    started = await _start()
    admin = _admin(ADMIN_A, lnk.org_a)
    res = await _approve(admin, started["user_code"], name)
    assert res.status_code == 409 and res.json()["detail"] == {"code": "name_taken"}
    assert _registry(lnk, lnk.org_a)[name]["provider_meta"]["transport"] == "http-sse"
    [row] = _q(lnk, "SELECT approved_at, organization_id FROM connector_pairing")
    assert row["approved_at"] is None and row["organization_id"] is None
    assert (await _approve(admin, started["user_code"], _name("url2"))).status_code == 200


async def test_a_different_domain_needs_a_second_confirm(lnk) -> None:
    started = await _start(domain="other.example")
    admin = _admin(ADMIN_A, lnk.org_a)
    res = await _approve(admin, started["user_code"], _name("dom"))
    assert res.status_code == 409
    assert res.json()["detail"] == {"code": "domain_mismatch", "domain": "other.example",
                                    "org_domain": DOMAIN_A}
    assert _q(lnk, "SELECT approved_at FROM connector_pairing")[0]["approved_at"] is None
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'miss'")[0]["n"] == 0
    ok = await _approve(admin, started["user_code"], _name("dom"), confirm_other_domain=True)
    assert ok.status_code == 200 and ok.json()["domain_matches"] is False


async def test_the_notice_must_be_the_current_one(lnk) -> None:
    started = await _start()
    admin = _admin(ADMIN_A, lnk.org_a)
    missing = await _approve(admin, started["user_code"], _name("n"), notice_version=None)
    assert missing.status_code == 422
    old = await _approve(admin, started["user_code"], _name("n"), notice_version="v0")
    assert old.status_code == 409 and old.json()["detail"]["code"] == "notice_changed"
    assert _q(lnk, "SELECT approved_at FROM connector_pairing")[0]["approved_at"] is None


def _rules(p: Any, org: str) -> dict[str, Any]:
    [row] = _q(p, "SELECT settings -> 'integration_access' AS r FROM organization "
                  "WHERE id = CAST(:o AS uuid)", o=org)
    raw = row["r"]
    return json.loads(raw) if isinstance(raw, str) else (raw or {})


async def test_the_access_modes_and_their_rights(lnk) -> None:
    owner = lnk.owner_email
    rights = _admin(ADMIN_A, lnk.org_a, "admin:access:manage")
    plain = _admin(ADMIN_A, lnk.org_a)
    # chosen, with the right.
    name = _name("chosen")
    started = await _start()
    res = await _approve(rights, started["user_code"], name,
                         access={"mode": "chosen", "groups": [], "people": [owner]})
    assert res.status_code == 200, res.text
    assert _rules(lnk, lnk.org_a)[f"mcp-{name}"]["subjects"] == [owner]
    # admins, with no extra right.
    name2 = _name("admins")
    started = await _start()
    assert (await _approve(plain, started["user_code"], name2)).status_code == 200
    assert _rules(lnk, lnk.org_a)[f"mcp-{name2}"]["subjects"] == []
    # everyone with no stored rule writes nothing.
    name3 = _name("everyone")
    started = await _start()
    res = await _approve(plain, started["user_code"], name3,
                         access={"mode": "everyone", "groups": [], "people": []})
    assert res.status_code == 200 and f"mcp-{name3}" not in _rules(lnk, lnk.org_a)
    # everyone over a stored rule clears it, so it needs the right.
    started = await _start()
    res = await _approve(plain, started["user_code"], name2,
                         access={"mode": "everyone", "groups": [], "people": []})
    assert res.status_code == 403 and res.json()["detail"]["code"] == "access_manage_needed"
    assert _q(lnk, "SELECT approved_at FROM connector_pairing WHERE device_code_hash = :h",
              h=_sha(started["device_code"]))[0]["approved_at"] is None
    res = await _approve(rights, started["user_code"], name2,
                         access={"mode": "everyone", "groups": [], "people": []})
    assert res.status_code == 200 and f"mcp-{name2}" not in _rules(lnk, lnk.org_a)


async def test_a_failed_rule_write_leaves_no_row_and_keeps_the_record(lnk) -> None:
    name = _name("fail")
    started = await _start()
    res = await _approve(_admin(ADMIN_A, lnk.org_a, "admin:access:manage"),
                         started["user_code"], name,
                         access={"mode": "chosen", "groups": [], "people": ["nobody@x.test"]})
    assert res.status_code == 422, res.text
    assert name not in _registry(lnk, lnk.org_a)
    [row] = _q(lnk, "SELECT approved_at, connection_id FROM connector_pairing")
    assert row["approved_at"] is None and row["connection_id"] is None
    assert f"mcp-{name}" not in _rules(lnk, lnk.org_a)
    assert (await _approve(_admin(ADMIN_A, lnk.org_a), started["user_code"],
                           name)).status_code == 200


async def test_a_re_pair_revokes_the_old_credential_and_expires_siblings(lnk) -> None:
    from acb_auth import connector_pairing as cp

    name = _name("re")
    old, connection_id, _ = await _pair(lnk, lnk.org_a, name)
    admin = _admin(ADMIN_A, lnk.org_a)
    second = await _start(addr="198.51.100.50")
    third = await _start(addr="198.51.100.51")
    res = await _approve(admin, second["user_code"], name)
    assert res.status_code == 200 and res.json()["connector_id"] == connection_id
    assert await cp.lookup_link_credential(old) is None
    [revoked] = _q(lnk, "SELECT revoked_reason FROM connector_link_credential")
    assert revoked["revoked_reason"] == "replaced"
    assert (await _approve(admin, third["user_code"], name)).status_code == 200
    _age(lnk, second["device_code"])
    assert (await _poll(second["device_code"])).json() == {"error": "expired_token"}
    _age(lnk, third["device_code"])
    new = await _poll(third["device_code"])
    assert new.status_code == 200
    found = await cp.lookup_link_credential(new.json()["credential"])
    assert found is not None and found.connection_id == connection_id


async def test_approves_by_two_orgs_at_once_give_one_row(lnk) -> None:
    started = await _start()
    name = _name("race")
    answers = await asyncio.gather(
        _approve(_admin(ADMIN_A, lnk.org_a), started["user_code"], name),
        _approve(_admin(ADMIN_B, lnk.org_b), started["user_code"], name,
                 confirm_other_domain=True))
    assert sorted(a.status_code for a in answers) == [200, 422]
    rows = [n for org in (lnk.org_a, lnk.org_b) for n in _registry(lnk, org) if n == name]
    assert rows == [name]


async def test_the_audit_line_and_the_logs_hold_no_code(lnk) -> None:
    with structlog.testing.capture_logs() as logs:
        credential, connection_id, started = await _pair(lnk, lnk.org_a, _name("audit"))
    actions = [a for a in lnk.audit if a[0] == "integrations.connector_paired"]
    assert len(actions) == 1
    _, target, payload = actions[0]
    assert target.startswith("integration:mcp-") and payload["connection_id"] == connection_id
    secrets_ = (started["user_code"], started["device_code"], credential, _sha(credential),
                _sha(started["device_code"]))
    blob = repr(lnk.audit) + repr(logs)
    for secret in secrets_:
        assert secret not in blob


async def test_a_delete_cascades_and_disconnect_revokes(lnk) -> None:
    from acb_auth import connector_pairing as cp

    name = _name("disc")
    credential, _, _ = await _pair(lnk, lnk.org_a, name)
    admin = _admin(ADMIN_A, lnk.org_a)
    res = await _console(admin, f"/integrations/connections/mcp:{name}/disconnect", None)
    assert res.status_code == 200, res.text
    assert await cp.lookup_link_credential(credential) is None
    assert _q(lnk, "SELECT count(*) AS n FROM connector_link_credential")[0]["n"] == 0
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'pairing'"
              )[0]["n"] == 0


async def test_remove_and_save_link_take_the_old_row_first(lnk) -> None:
    """D6: ``save_link`` locks the old ``mcp_servers`` rows, then the
    registry row. ``remove`` now does the same, so a pairing approval and a
    Disconnect of one name never deadlock. Before the fix, the second
    ``save_link`` below waited for the registry row that ``remove`` held,
    while ``remove`` waited for the old row: Postgres killed one of them."""
    from acb_common.db import tenant_session
    from gateway.connections import mcp

    name = _name("dl")
    await _pair(lnk, lnk.org_a, name)
    _seed_legacy(lnk, lnk.org_a, name)
    org = lnk.org_a
    async with tenant_session(org) as db:
        await mcp.migrate_legacy(db, org)  # holds the old row, as save_link does
        removing = asyncio.create_task(mcp.remove(org, name))
        await asyncio.sleep(0.5)
        assert not removing.done(), "remove did not wait for the old row"
        await db.execute(text("SET LOCAL lock_timeout = '3s'"))
        await mcp.save_link(db, org, name=name, connected_by=ADMIN_A, connector={
            "kind": "tally", "machine": "PC", "version": "1", "domain": DOMAIN_A,
            "notice_version": "x", "notice_accepted_at": "y"})
    assert await asyncio.wait_for(removing, 10) is True
    assert name not in _registry(lnk, org)


async def test_a_re_pair_and_a_claiming_poll_of_a_sibling_do_not_deadlock(lnk) -> None:
    """A re-pair holds the registry row, then expires the other records of
    the connection. A claim of such a record inserts a credential, whose key
    needs a share of that row. The poll takes the form lock of the org
    before the record, so it waits for the re-pair and holds nothing."""
    from acb_auth import connector_pairing as cp
    from acb_common.db import tenant_session
    from gateway.connections import mcp, store

    name = _name("sib")
    await _pair(lnk, lnk.org_a, name)
    sibling = await _start(addr="198.51.100.60")
    assert (await _approve(_admin(ADMIN_A, lnk.org_a), sibling["user_code"],
                           name)).status_code == 200
    _age(lnk, sibling["device_code"])
    org = lnk.org_a
    async with tenant_session(org) as db:
        await cp.lock_org(db, org)
        await store.lock_row(db, org, mcp.provider_for(name), mcp.OWNING_APP)
        polling = asyncio.create_task(_poll(sibling["device_code"]))
        await asyncio.sleep(0.5)
        assert not polling.done(), "the poll did not wait for the form lock"
        await db.execute(text("SET LOCAL lock_timeout = '3s'"))
        await db.execute(text(
            "UPDATE connector_pairing SET expires_at = LEAST(expires_at, now()) "
            "WHERE device_code_hash = :h"), {"h": _sha(sibling["device_code"])})
    answer = await asyncio.wait_for(polling, 10)
    assert answer.status_code == 400 and answer.json() == {"error": "expired_token"}


async def test_a_delete_waits_for_a_claim_and_takes_its_credential(lnk) -> None:
    """``mcp.remove`` takes the form lock of the org first. A claim that
    holds the record and inserts the credential then never waits on a
    delete that holds the registry row and cascades into that record."""
    from acb_auth import connector_pairing as cp
    from acb_common.db import tenant_session
    from gateway.connections import mcp

    name = _name("cascade")
    started = await _start()
    res = await _approve(_admin(ADMIN_A, lnk.org_a), started["user_code"], name)
    assert res.status_code == 200
    connection_id = res.json()["connector_id"]
    org = lnk.org_a
    async with tenant_session(org) as db:
        # The claim of a poll, by hand: the form lock, the record, the key.
        await cp.lock_org(db, org)
        await db.execute(text("SELECT 1 FROM connector_pairing WHERE device_code_hash = :h "
                              "FOR UPDATE"), {"h": _sha(started["device_code"])})
        removing = asyncio.create_task(mcp.remove(org, name))
        await asyncio.sleep(0.5)
        assert not removing.done(), "the delete did not wait for the form lock"
        await db.execute(text("SET LOCAL lock_timeout = '3s'"))
        await db.execute(text(
            "INSERT INTO connector_link_credential (credential_hash, organization_id, "
            "connection_id) VALUES (:h, CAST(:o AS uuid), CAST(:c AS uuid))"),
            {"h": "3" * 64, "o": org, "c": connection_id})
    assert await asyncio.wait_for(removing, 10) is True
    assert _q(lnk, "SELECT count(*) AS n FROM connector_link_credential")[0]["n"] == 0
    assert name not in _registry(lnk, org)


async def test_an_org_with_no_domain_needs_the_second_confirm(lnk) -> None:
    """LNK-Q1: org B has no ``organization.domain``. Its lookup says so, and
    its approve needs ``confirm_other_domain`` whatever domain was typed."""
    started = await _start(domain="lnk2-b.example")
    admin_b = _admin(ADMIN_B, lnk.org_b)
    looked = await _lookup(admin_b, started["user_code"])
    assert looked.status_code == 200
    assert (looked.json()["domain_matches"], looked.json()["org_domain"]) == (False, "")
    res = await _approve(admin_b, started["user_code"], _name("nodom"))
    assert res.status_code == 409
    assert res.json()["detail"] == {"code": "domain_mismatch", "domain": "lnk2-b.example",
                                    "org_domain": ""}
    assert _q(lnk, "SELECT approved_at FROM connector_pairing")[0]["approved_at"] is None
    ok = await _approve(admin_b, started["user_code"], _name("nodom"), confirm_other_domain=True)
    assert ok.status_code == 200 and ok.json()["domain_matches"] is False


async def test_the_org_comes_only_from_the_session(lnk) -> None:
    """R11: an admin of org B sends org A in each field, header and query
    parameter that a careless route could read. The row lands in org B."""
    started = await _start(domain="lnk2-b.example")
    a = lnk.org_a
    planted = {"org": a, "org_id": a, "organization": a, "organization_id": a,
               "tenant": a, "tenant_id": a}
    headers = {"X-Organization-Id": a, "X-Org-Id": a, "X-Tenant-Id": a,
               "X-User-Email": ADMIN_A}
    admin_b = _admin(ADMIN_B, lnk.org_b)
    looked = await _console(admin_b, "/integrations/connectors/pair/lookup",
                            {"user_code": started["user_code"], **planted},
                            params=planted, headers=headers)
    assert looked.status_code == 200 and looked.json()["org_domain"] == ""
    name = _name("r11")
    res = await _console(admin_b, "/integrations/connectors/pair/approve",
                         {**_approve_body(started["user_code"], name,
                                          confirm_other_domain=True), **planted},
                         params=planted, headers=headers)
    assert res.status_code == 200, res.text
    assert name in _registry(lnk, lnk.org_b) and name not in _registry(lnk, lnk.org_a)
    [row] = _q(lnk, "SELECT organization_id FROM connector_pairing WHERE kind = 'pairing'")
    assert str(row["organization_id"]) == lnk.org_b
    assert _registry(lnk, lnk.org_b)[name]["connected_by"] == ADMIN_B


# ── The program ─────────────────────────────────────────────────────────────


async def test_the_programs_own_pair_drives_the_edge_to_paired(lnk) -> None:
    from agent_edge.app import create_app

    sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))
    from tally_bridge.transport.link import protocol as p
    from tally_bridge.transport.link.api import LinkApi
    from tally_bridge.transport.link.pairing import pair

    api = LinkApi("http://edge.test", transport=httpx.ASGITransport(
        app=create_app(), client=("198.51.100.77", 40000)))
    shown: list[str] = []
    name = _name("prog")
    approved: list[int] = []

    async def _sleep(seconds: float) -> None:
        if not approved:
            code = shown[0]
            res = await _approve(_admin(ADMIN_A, lnk.org_a), code, name)
            assert res.status_code == 200, res.text
            approved.append(res.status_code)
        with lnk.admin_engine.begin() as c:
            c.execute(text("UPDATE connector_pairing SET last_polled_at = now() - "
                           "make_interval(secs => :s)"), {"s": int(seconds) + 1})

    paired = await pair(api, "LNK2-A.example", "OFFICE-PC", "0.1.0", shown.append, _sleep)
    assert isinstance(paired, p.Paired)
    assert shown[0][4] == "-" and len(shown[0]) == 9
    assert paired.company_name == "h3rls-a"
    assert paired.connector_id == str(_registry(lnk, lnk.org_a)[name]["id"])
    assert paired.credential not in repr(paired)


# ── The Business Central kind (BC-OP-4a, §3.8.15) ───────────────────────────


async def test_the_kind_check_takes_each_known_kind_and_refuses_another(lnk) -> None:
    """The CHECK of the migration of BC-OP-4a names each value of
    ``CONNECTOR_KINDS``, and refuses an unknown kind."""
    from acb_auth import connector_pairing as cp
    from sqlalchemy.exc import IntegrityError

    assert set(cp.CONNECTOR_KINDS) == {"tally", "business-central"}
    started = await _start(kind="business-central")
    h = _sha(started["device_code"])
    [row] = _q(lnk, "SELECT connector_kind FROM connector_pairing WHERE device_code_hash = :h",
               h=h)
    assert row["connector_kind"] == "business-central"
    for kind in cp.CONNECTOR_KINDS:
        with lnk.admin_engine.begin() as c:
            c.execute(text("UPDATE connector_pairing SET connector_kind = :k "
                           "WHERE device_code_hash = :h"), {"k": kind, "h": h})
    with pytest.raises(IntegrityError, match="connector_pairing_connector_kind_known"), \
            lnk.admin_engine.begin() as c:
        c.execute(text("UPDATE connector_pairing SET connector_kind = 'sap' "
                       "WHERE device_code_hash = :h"), {"h": h})
    [check] = _q(lnk, "SELECT convalidated, pg_get_constraintdef(oid) AS d FROM pg_constraint "
                      "WHERE conname = 'connector_pairing_connector_kind_known'")
    assert check["convalidated"] is True and "business-central" in check["d"]


async def test_a_bc_pairing_of_an_org_off_the_bc_flag_is_404_with_no_miss(lnk, monkeypatch) -> None:
    """Off ``BC_CONNECTOR_ORGS``, the lookup and the approve of a BC record
    answer 404, write no miss and keep the record. A Tally record of the
    same org still passes."""
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "", raising=False)
    started = await _start(kind="business-central")
    admin = _admin(ADMIN_A, lnk.org_a)
    assert (await _lookup(admin, started["user_code"])).status_code == 404
    res = await _approve(admin, started["user_code"], _name("bc-off"))
    assert res.status_code == 404 and res.json() == {"detail": "Not Found"}
    assert _q(lnk, "SELECT count(*) AS n FROM connector_pairing WHERE kind = 'miss'")[0]["n"] == 0
    [row] = _q(lnk, "SELECT approved_at, organization_id FROM connector_pairing "
                    "WHERE device_code_hash = :h", h=_sha(started["device_code"]))
    assert row["approved_at"] is None and row["organization_id"] is None
    assert not [n for n in _registry(lnk, lnk.org_a) if n.startswith("lnk2-bc-off")]
    tally = await _start(addr="198.51.100.41")
    assert (await _lookup(admin, tally["user_code"])).status_code == 200


async def test_the_approve_writes_a_bc_row_for_an_org_on_the_bc_flag(lnk, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", lnk.org_a, raising=False)
    started = await _start(kind="business-central")
    admin = _admin(ADMIN_A, lnk.org_a)
    looked = await _lookup(admin, started["user_code"])
    assert looked.status_code == 200 and looked.json()["kind"] == "business-central"
    name = _name("bc-on")
    res = await _approve(admin, started["user_code"], name)
    assert res.status_code == 200, res.text
    row = _registry(lnk, lnk.org_a)[name]
    assert row["provider_meta"]["connector"]["kind"] == "business-central"
    assert name not in _registry(lnk, lnk.org_b)
    # The flag names org A only. Org B is off, as for any other org.
    other = await _start(kind="business-central", addr="198.51.100.42")
    assert (await _lookup(_admin(ADMIN_B, lnk.org_b), other["user_code"])).status_code == 404
