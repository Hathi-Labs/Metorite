"""The meta keeps only the mask of an MCP server URL (INT-SEC-1 release 2, task 5356).

Hermetic. The R8 twin ``test_mcp_url_mask_only_r8.py`` proves the rows on a
real Postgres. This file proves the pure rules:

* the one reader of ``MCP_URL_MASK_ONLY_ORGS``, and the AND with
  ``MCP_URL_SEALED_ORGS``;
* a mask-only row with no sealed URL gives no URL to a sender;
* the Studio identity reads ``url_ref`` and never the meta URL of a
  mask-only row;
* the pending OAuth flow of a listed org holds no URL in clear, and opens
  back to the full URL;
* the refresh sends the sealed resource, and never a mask;
* the staging export blanks the MCP server URLs;
* the backfill script prints counts only, and asks for one org.

Each key is made up.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import pathlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from tests.unit import _mcp_oauth_fakes as f

_ROOT = pathlib.Path(__file__).resolve().parents[2]
ORG_A = "11111111-1111-1111-1111-111111111111"
ORG_B = "22222222-2222-2222-2222-222222222222"
QKEY = "SENTINELu5356maskonlyABCDEF012345"
KEYED = f"{f.MCP_URL}?api_key={QKEY}"
KEYED_MASKED = f"{f.MCP_URL}?api_key=***"


def _flags(monkeypatch: Any, *, sealed: str = "", mask: str = "") -> None:
    from acb_common import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "mcp_url_sealed_orgs", sealed, raising=False)
    monkeypatch.setattr(settings, "mcp_url_mask_only_orgs", mask, raising=False)


def _conn(meta: dict[str, Any]) -> Any:
    from gateway.connections import store

    now = datetime(2026, 12, 6, tzinfo=UTC)
    return store.Connection(
        id="c1", organization_id=ORG_A, provider="mcp:zz", owning_app="integrations",
        scope_kind="org", member_email=None, status=store.STATUS_CONNECTED,
        provider_meta=meta, scopes=(), connected_by="admin@a.test", last_sync_at=None,
        last_error=None, created_at=now, updated_at=now)


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_mask_flag_has_one_reader_and_needs_the_sealed_flag(monkeypatch) -> None:
    from gateway.connections import mcp

    _flags(monkeypatch, mask=f" {ORG_A.upper()} ")
    assert mcp.mcp_url_mask_only_listed(ORG_A)
    assert not mcp.mcp_url_mask_only_listed(ORG_B)
    assert not mcp.mcp_url_mask_only(ORG_A), "the mask flag alone must do nothing"
    _flags(monkeypatch, sealed=ORG_A, mask=ORG_A)
    assert mcp.mcp_url_mask_only(ORG_A)
    assert not mcp.mcp_url_mask_only(ORG_B)
    _flags(monkeypatch, sealed="*", mask="")
    assert not mcp.mcp_url_mask_only(ORG_A)
    _flags(monkeypatch, sealed="*", mask="*")
    assert mcp.mcp_url_mask_only(ORG_B)
    assert not mcp.mcp_url_mask_only("")


def test_the_flag_is_registered_beside_the_sealed_flag() -> None:
    from acb_common.env_guard import PLATFORM_ENV_NAMES
    from acb_common.settings import Settings

    assert Settings.model_fields["mcp_url_mask_only_orgs"].default == ""
    assert "MCP_URL_MASK_ONLY_ORGS" in PLATFORM_ENV_NAMES
    doc = (_ROOT / "docs" / "flag_reload.md").read_text(encoding="utf-8")
    assert "`MCP_URL_MASK_ONLY_ORGS`" in doc


# ── A sender never gets the mask ────────────────────────────────────────────


def test_a_mask_only_row_with_no_sealed_url_gives_no_url() -> None:
    from gateway.connections import mcp

    masked = _conn({"url": KEYED_MASKED, "url_sealed": True, "url_ref": "r1"})
    assert mcp._stored_url(masked, "") == ""
    assert mcp._stored_url(masked, KEYED) == KEYED
    # A meta URL that holds the mask is never a URL to send to, flag or not.
    assert mcp._stored_url(_conn({"url": KEYED_MASKED}), "") == ""
    assert mcp._stored_url(_conn({"url": KEYED}), "") == KEYED


def test_the_metadata_read_keeps_the_mask_and_the_run_read_the_url() -> None:
    from gateway.connections import mcp

    conn = _conn({"url": KEYED_MASKED, "url_sealed": True, "url_ref": "r1",
                  "transport": "http-sse"})
    meta = mcp._server(conn, {}, with_headers=False)
    assert meta.url == KEYED_MASKED, "the lookahead needs a URL to attach the row"
    run = mcp._server(conn, {}, with_headers=False, sealed_url=KEYED)
    assert run.url == KEYED
    assert meta.url_ref == run.url_ref == "r1"
    assert QKEY not in repr(meta)


def test_a_mask_round_trip_on_a_row_with_no_sealed_url_is_refused() -> None:
    from gateway.connections import mcp

    masked = _conn({"url": KEYED_MASKED, "url_sealed": True, "url_ref": "r1"})
    with pytest.raises(mcp.MaskedUrlRefused):
        mcp._unmasked_url("zz", KEYED_MASKED, masked, "")
    assert mcp._unmasked_url("zz", KEYED_MASKED, masked, KEYED) == KEYED


# ── F1: the Studio identity ─────────────────────────────────────────────────


def test_f1_the_identity_reads_the_url_ref_on_both_sides() -> None:
    from gateway.connections import mcp, mcp_tools

    conn = _conn({"url": KEYED_MASKED, "url_sealed": True, "url_ref": "r1"})
    by_meta = mcp_tools._identity(mcp._server(conn, {}, with_headers=False))
    by_run = mcp_tools._identity(mcp._server(conn, {}, with_headers=False, sealed_url=KEYED))
    assert by_meta == by_run
    other = _conn({"url": KEYED_MASKED, "url_sealed": True, "url_ref": "r2"})
    assert mcp_tools._identity(mcp._server(other, {}, with_headers=False)) != by_meta


def test_f1_an_old_row_hashes_its_meta_url_as_before() -> None:
    from gateway.connections import mcp, mcp_tools

    conn = _conn({"url": KEYED})
    server = mcp._server(conn, {}, with_headers=False)
    assert server.url_ref == KEYED
    old = mcp_tools._identity(SimpleNamespace(
        url=KEYED, connected_by=conn.connected_by, created_at=conn.created_at))
    assert mcp_tools._identity(server) == old


def test_f1_a_new_ref_is_random_and_a_same_url_keeps_it() -> None:
    from gateway.connections import mcp

    meta = {"url": KEYED, "name": "zz"}
    first = mcp._mask_only_meta(meta, KEYED, old=None, stored_url="")
    assert first["url"] == KEYED_MASKED and first["url_sealed"] is True
    assert QKEY not in json.dumps(first)
    kept = mcp._mask_only_meta(meta, KEYED, old=first, stored_url=KEYED)
    assert kept["url_ref"] == first["url_ref"]
    changed = mcp._mask_only_meta(meta, f"{KEYED}x", old=first, stored_url=KEYED)
    assert changed["url_ref"] != first["url_ref"]
    other = mcp._mask_only_meta(meta, KEYED, old=None, stored_url="")
    assert other["url_ref"] != first["url_ref"], "a ref must not be a hash of the URL"


# ── The pending OAuth flow ──────────────────────────────────────────────────


def _plan() -> Any:
    from gateway.connections import mcp_oauth

    return mcp_oauth.Plan(
        server_url=KEYED, resource=KEYED, issuer=f.ISSUER,
        authorization_endpoint=f"{f.ISSUER}/authorize",
        token_endpoint=f"{f.ISSUER}/token", registration_endpoint=None,
        revocation_endpoint=None, iss_required=True, scope="read",
        cimd_supported=False, token_auth_methods=("none",))


def test_a_sealed_pending_flow_holds_no_url_and_opens_back(monkeypatch) -> None:
    from gateway.connections import mcp_oauth
    from gateway.routes import integrations_mcp_oauth as routes

    f.configure(monkeypatch)
    client = mcp_oauth.Client(client_id="c1", kind="dcr", token_auth="none")
    raw = routes._pending_record(_plan(), client, name="zz", member="a@a.test",
                                 verifier="v" * 64, seal=True)
    assert QKEY not in raw
    pending = routes._pending_from(raw)
    assert pending is not None
    assert pending.server_url == KEYED and pending.resource == KEYED
    plain = routes._pending_record(_plan(), client, name="zz", member="a@a.test",
                                   verifier="v" * 64, seal=False)
    assert json.loads(plain)["server_url"] == KEYED, "flag off: the shape of main"
    # A sealed value that does not open gives no flow.
    broken = json.loads(raw)
    broken["server_url_sealed"] = "not-a-token"
    assert routes._pending_from(json.dumps(broken)) is None


def test_the_sealed_credential_keeps_only_the_mask_of_the_resource(monkeypatch) -> None:
    from gateway.connections import mcp_oauth
    from gateway.crm_sources.base import SourceCredential

    f.configure(monkeypatch)
    pending = mcp_oauth.Pending(
        name="zz", member="a@a.test", server_url=KEYED, resource=KEYED, issuer=f.ISSUER,
        iss_required=True, token_endpoint=f"{f.ISSUER}/token", revocation_endpoint=None,
        client_id="c1", registration="dcr", token_auth="none", scope=None, verifier="v")
    cred = SourceCredential(access_token="a", refresh_token="r",
                            expires_at=datetime.now(UTC) + timedelta(hours=1),
                            provider_meta=mcp_oauth.public_meta(pending))
    sealed = mcp_oauth.seal_flow(cred, pending)
    assert sealed.provider_meta["resource"] == KEYED_MASKED
    assert sealed.resource_url == KEYED and sealed.server_url == KEYED
    assert QKEY not in repr(sealed)
    assert mcp_oauth.stored_client(sealed) is None  # not a customer client
    custom = mcp_oauth.seal_flow(
        SourceCredential(access_token="a", refresh_token="r",
                         expires_at=datetime.now(UTC),
                         provider_meta={**mcp_oauth.public_meta(pending),
                                        "registration": mcp_oauth.REG_CUSTOMER}),
        pending)
    stored = mcp_oauth.stored_client(custom)
    assert stored is not None and stored.resource == KEYED


def _credential(**over: Any) -> Any:
    from gateway.crm_sources.base import SourceCredential

    base: dict[str, Any] = dict(
        access_token=f.SENTINEL_ACCESS, refresh_token=f.SENTINEL_REFRESH,
        expires_at=datetime.now(UTC) + timedelta(seconds=30), scopes=("read",),
        provider_meta={"issuer": f.ISSUER, "token_endpoint": f"{f.ISSUER}/token",
                       "client_id": "dcr-client-1", "registration": "dcr",
                       "token_auth": "client_secret_post", "resource": KEYED_MASKED},
        client_secret=f.SENTINEL_SECRET,
    )
    base.update(over)
    return SourceCredential(**base)


@pytest.fixture
def world(monkeypatch) -> f.World:
    f.configure(monkeypatch)
    w = f.World()
    w.live_refresh.add(f.SENTINEL_REFRESH)
    return f.install(monkeypatch, w)


async def test_the_refresh_sends_the_sealed_resource(world: f.World) -> None:
    from gateway.connections import mcp_oauth

    fresh = await mcp_oauth.refresh(_credential(resource_url=KEYED, server_url=KEYED))
    assert world.refreshes[-1]["resource"] == KEYED
    assert fresh.resource_url == KEYED and fresh.server_url == KEYED
    assert fresh.provider_meta["resource"] == KEYED_MASKED


async def test_the_refresh_never_sends_a_masked_resource(world: f.World) -> None:
    from gateway.connections import mcp, mcp_oauth

    with pytest.raises(mcp_oauth.OAuthFailed) as err:
        await mcp_oauth.refresh(_credential())
    assert err.value.code == mcp_oauth.NO_RESOURCE
    assert world.refreshes == [], "a refresh went out with the mask"
    # Only a new consent repairs it, so the run marks the row.
    from gateway.crm_sources.base import NeedsReconnect

    assert isinstance(mcp._source_error(mcp_oauth.NO_RESOURCE), NeedsReconnect)


# ── The staging export ──────────────────────────────────────────────────────


def test_the_staging_export_blanks_the_mcp_server_urls() -> None:
    import re

    sql = (_ROOT / "infra" / "staging" / "minimise.sql").read_text(encoding="utf-8")
    assert re.search(r"UPDATE public\.integration_connections\s+SET provider_meta = "
                     r"provider_meta - 'url' - 'resource'\s+WHERE left\(provider, 4\) = 'mcp:'",
                     sql)
    assert re.search(r"UPDATE public\.mcp_servers\s+SET url = ''", sql)


# ── The backfill script ─────────────────────────────────────────────────────


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "mcp_seal_urls", _ROOT / "scripts" / "mcp_seal_urls.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_script_needs_one_org_and_runs_dry_by_default(monkeypatch, capsys) -> None:
    from gateway.connections import mcp

    script = _script()
    with pytest.raises(SystemExit):
        script.main([])
    seen: list[tuple[str, bool]] = []

    async def _fill(org: str, *, apply: bool) -> dict[str, int]:
        seen.append((org, apply))
        return {"rows": 2, "would_seal": 1, "sealed": 0, "already": 1,
                "unreadable": 0, "no_url": 0}

    monkeypatch.setattr(mcp, "backfill_sealed_urls", _fill)
    _flags(monkeypatch, sealed=ORG_A)
    assert script.main(["--org", ORG_A]) == 0
    assert seen == [(ORG_A, False)]
    out = capsys.readouterr().out
    assert "would_seal=1" in out and "dry run" in out
    assert script.main(["--org", ORG_A, "--apply"]) == 0
    assert seen[-1] == (ORG_A, True)


def test_the_script_refuses_an_org_off_the_sealed_flag(monkeypatch, capsys) -> None:
    from gateway.connections import mcp

    async def _fill(org: str, *, apply: bool) -> dict[str, int]:
        raise AssertionError("the backfill ran for an org off the flag")

    monkeypatch.setattr(mcp, "backfill_sealed_urls", _fill)
    _flags(monkeypatch, sealed="")
    assert _script().main(["--org", ORG_A, "--apply"]) == 2
    assert "MCP_URL_SEALED_ORGS" in capsys.readouterr().err


def test_the_script_refuses_a_malformed_org(monkeypatch) -> None:
    _flags(monkeypatch, sealed="*")
    assert _script().main(["--org", "not-a-uuid"]) == 2


def test_the_backfill_logic_lives_in_the_gateway_not_the_script() -> None:
    """The script names no table and opens no session of its own (R5)."""
    src = (_ROOT / "scripts" / "mcp_seal_urls.py").read_text(encoding="utf-8")
    for word in ("integration_connections", "create_engine", "get_session(",
                 "tenant_session", "psycopg", "asyncpg"):
        assert word not in src, word
    assert asyncio.iscoroutinefunction(_script().run)


# ── The strip (repair round of task 5356) ───────────────────────────────────


def test_the_script_strips_only_with_both_flags_and_runs_dry_by_default(
        monkeypatch, capsys) -> None:
    from gateway.connections import mcp

    seen: list[tuple[str, bool]] = []

    async def _strip(org: str, *, apply: bool) -> dict[str, int]:
        seen.append((org, apply))
        return dict.fromkeys(mcp.STRIP_COUNTS, 0) | {"would_strip": 3}

    async def _fill(org: str, *, apply: bool) -> dict[str, int]:
        raise AssertionError("--strip ran the seal")

    monkeypatch.setattr(mcp, "strip_meta_urls", _strip)
    monkeypatch.setattr(mcp, "backfill_sealed_urls", _fill)
    script = _script()
    for sealed, mask in (("*", ""), ("", "*")):
        _flags(monkeypatch, sealed=sealed, mask=mask)
        assert script.main(["--org", ORG_A, "--strip", "--apply"]) == 2
        assert "MCP_URL_MASK_ONLY_ORGS" in capsys.readouterr().err
    assert seen == []
    _flags(monkeypatch, sealed=ORG_A, mask=ORG_A)
    assert script.main(["--org", ORG_A, "--strip"]) == 0
    assert seen == [(ORG_A, False)]
    out = capsys.readouterr().out
    assert "would_strip=3" in out and "dry run" in out and "strip" in out
    assert script.main(["--org", ORG_A, "--strip", "--apply"]) == 0
    assert seen[-1] == (ORG_A, True)


async def test_a_header_blob_that_does_not_open_warns_on_the_one_row_read() -> None:
    import structlog
    from gateway.connections import store

    class _Db:
        async def execute(self, *a: Any, **kw: Any) -> Any:
            row = SimpleNamespace(credentials_encrypted="not-a-fernet-token")
            return SimpleNamespace(first=lambda: row)

    with structlog.testing.capture_logs() as logs:
        got = await store.load_sealed_url(_Db(), ORG_A, "mcp:zz", "integrations")
    assert got == ""
    warned = [e for e in logs if e["log_level"] == "warning"]
    assert len(warned) == 1, logs
    assert "not-a-fernet-token" not in json.dumps(logs, default=str)
