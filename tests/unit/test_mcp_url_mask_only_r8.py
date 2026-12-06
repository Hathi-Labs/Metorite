"""R8 — the meta keeps only the mask of an MCP server URL (INT-SEC-1 release 2, task 5356).

Design A-prime, release 2. Release 1 (task 4722) seals the full URL in the
blob for an org on ``MCP_URL_SEALED_ORGS``, and still writes it to
``provider_meta.url``. Release 2 adds ``MCP_URL_MASK_ONLY_ORGS``. For an org
on BOTH flags, each writer keeps only the mask in ``provider_meta.url``, with
``url_sealed: true`` and a random ``url_ref``. The full URL then lives in the
blob only.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (the fixtures of ``test_mcp_registry_r8.py``):

a. Both flags on: the meta holds the mask, ``url_sealed`` and ``url_ref``,
   and the blob holds the full URL. The run, the console Test and a run-time
   OAuth refresh still send to the full URL. The list shows the mask.
b. One flag off: the row has the shape of release 1 or of main.
c. A save of the mask keeps the URL and its ``url_ref``. A new URL gets a
   new ``url_ref``.
d. A mask-only row with no sealed URL fails closed: the run leaves it out,
   the Test says ``no_url``, the OAuth start says ``no_server``, and a save
   of the mask gets 409. Nothing goes to the mask.
e. F1: the Studio identity of the metadata read equals the identity of the
   run read, also for a mask-only row. It changes when the URL changes. The
   meta holds no plain hash of the URL.
f. F2: the run read opens each blob ONCE, in ONE statement, for its headers
   and its URL together.
g. The backfill seals the URL of each row of one org, once, and changes
   nothing else. Another org stays as it is. It prints counts only.
h. ``MCP_URL_SEALED_ORGS`` on: the pending OAuth flow in Redis and the plain
   ``resource`` hold no URL in clear. The token exchange and the refresh still
   send the full resource. Flag off: the shape of main.
i. The strip (``strip_meta_urls``) acts only for an org on both flags. It
   masks the meta of each row whose blob seals the URL, and skips the others.
   It seals and masks the plain OAuth ``resource``, and it clears the URL of
   the old ``mcp_servers`` row. A second run changes nothing. After it, the
   run, the Test and the refresh still send the full URL.
j. F2: the run read takes ``url_ref`` from the blob statement. A read logs
   one line for the rows with no sealed URL.
k. Task 5434 (P3-a): the strip locks the old rows that it clears in the
   order of the move (``created_at, name``) before its first UPDATE. So a
   strip and a move that runs at the same time do not deadlock.
l. Task 5434 (P3-c): a header row that a save writes with no header is
   mask-only AND keyless, and its blob seals the full URL.

Each key is made up. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_url_mask_only_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib.util
import io
import json
import pathlib
import uuid
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from sqlalchemy import text

from tests.unit import _mcp_oauth_fakes as f
from tests.unit._maf_mcp_fakes import install_offline, set_flag

# ``promoted``, ``app_engine``, ``graph_on_promoted``, ``registry_on_promoted``
# and ``ns`` are fixtures, used by name. The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import (  # noqa: F401
    _call,
    _inject,
    _seed_legacy,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)
from tests.unit.test_mcp_url_sealed_r8 import (
    ADMIN_A,
    ADMIN_B,
    HEADER,
    KEY_A,
    MAIN_META_KEYS,
    ZOHO_A,
    ZOHO_A_MASKED,
    ZOHO_B,
    _as_org,
    _consent,
    _get_one,
    _make_due,
    _meta_url,
    _opened,
    _register,
    _row,
    _seal_on,
    _sealed_url,
    _speaks_mcp,
    _user,
)

# ⚠️ Without this gate the suite ERRORS where no ladder URL is set.
pytestmark = _DB_GATE

#: A made-up key in a query value. The mask hides it (``api_key`` is a
#: secret name), and the fake OAuth world serves the path ``/mcp``.
QKEY = "SENTINELq5356maskonlyABCDEF012345"
KEYED = f"{f.MCP_URL}?api_key={QKEY}"
KEYED_MASKED = f"{f.MCP_URL}?api_key=***"
_SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "mcp_seal_urls.py"


def _name(tag: str) -> str:
    return f"sec2-{tag}-{uuid.uuid4().hex[:6]}"


def _mask_on(monkeypatch: Any, value: str = "*") -> None:
    """Set ``MCP_URL_MASK_ONLY_ORGS`` on the cached settings object."""
    from acb_common import get_settings

    settings = get_settings()
    if "mcp_url_mask_only_orgs" not in type(settings).model_fields:
        pytest.fail("Settings has no field mcp_url_mask_only_orgs (INT-SEC-1 release 2)")
    monkeypatch.setattr(settings, "mcp_url_mask_only_orgs", value)


def _both_on(monkeypatch: Any) -> None:
    _seal_on(monkeypatch)
    _mask_on(monkeypatch)


def _meta(p: Any, org: str, name: str) -> dict[str, Any]:
    return dict(_row(p, org, name)["provider_meta"])


def _assert_mask_only(p: Any, org: str, name: str, url: str, masked: str) -> str:
    """The row is mask-only: the meta holds *masked*, ``url_sealed`` and a
    ``url_ref``, and the blob holds *url*. Returns the ``url_ref``."""
    meta = _meta(p, org, name)
    assert meta["url"] == masked
    assert meta["url_sealed"] is True
    ref = meta["url_ref"]
    assert isinstance(ref, str) and len(ref) >= 16
    assert _sealed_url(p, org, name) == url
    return ref


def _set_blob(p: Any, org: str, name: str, body: dict[str, Any] | str) -> None:
    """Write the blob of a row by hand. A ``str`` is written as it is."""
    from acb_llm.key_store import get_key_store

    blob = body if isinstance(body, str) else get_key_store().encrypt(
        json.dumps(body, separators=(",", ":")))
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET credentials_encrypted = :b "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"b": blob, "o": org, "p": f"mcp:{name}"})


def _set_meta(p: Any, org: str, name: str, extra: dict[str, Any]) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET "
            "provider_meta = provider_meta || CAST(:m AS jsonb) "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"m": json.dumps(extra), "o": org, "p": f"mcp:{name}"})


@pytest.fixture
def oauth(ns, monkeypatch) -> tuple[f.World, f.FakeRawRedis]:  # noqa: F811 - a fixture
    """The fake OAuth providers of IN-8a, and the fake Redis of the pending
    flow, so a test can read what the start stored."""
    from gateway.connections import mcp

    raw = f.configure(monkeypatch, keep_key=True)
    monkeypatch.setattr(mcp, "_BACKOFF", {}, raising=False)
    world = f.install(monkeypatch, f.World())
    # The protected resource is the URL with its key, so the flow carries it.
    world.prm = {**(world.prm or {}), "resource": KEYED}
    return world, raw


# ── a. both flags on ────────────────────────────────────────────────────────


async def test_both_flags_the_meta_holds_the_mask_and_the_blob_the_url(ns, monkeypatch) -> None:  # noqa: F811
    _both_on(monkeypatch)
    name = _name("both")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    _assert_mask_only(ns, ns.org_a, name, ZOHO_A, ZOHO_A_MASKED)
    assert _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])["headers"] == HEADER
    whole = _row(ns, ns.org_a, name)["whole"]
    assert KEY_A not in whole, "a plain column holds the key"
    # No plain hash of the URL either: a key is in its path.
    assert hashlib.sha256(ZOHO_A.encode()).hexdigest()[:16] not in whole


async def test_both_flags_the_run_sends_to_the_full_url(ns, monkeypatch) -> None:  # noqa: F811
    _both_on(monkeypatch)
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    name = _name("run")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    agent = await _inject(ns.org_a)
    assert {t.name: t.url for t in agent.mcp_tools}[name] == ZOHO_A
    assert ZOHO_A in [c.url for c in offline["clients"]]
    assert ZOHO_A_MASKED not in [c.url for c in offline["clients"]]


async def test_both_flags_the_test_sends_to_the_full_url(ns, monkeypatch) -> None:  # noqa: F811
    from gateway import outbound_guard

    _both_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("send")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    seen: list[str] = []
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(_speaks_mcp(seen)))
    res = await _call(user, "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200 and res.json()["ok"] is True, res.text
    assert seen and set(seen) == {ZOHO_A}
    # The Test result lands on a mask-only row.
    assert _meta(ns, ns.org_a, name)["last_test"]["ok"] is True
    listed = await _call(user, "GET", "/integrations/mcp")
    assert next(r for r in listed.json() if r["name"] == name)["url"] == ZOHO_A_MASKED
    assert KEY_A not in listed.text and KEY_A not in res.text


async def test_both_flags_the_move_of_an_old_row_keeps_only_the_mask(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _both_on(monkeypatch)
    name = _name("legacy")
    _seed_legacy(ns, ns.org_a, name, url=ZOHO_A)
    await _as_org(ns.org_a, mcp.list_servers, ns.org_a)
    _assert_mask_only(ns, ns.org_a, name, ZOHO_A, ZOHO_A_MASKED)


# ── b. one flag off ─────────────────────────────────────────────────────────


async def test_mask_only_without_the_sealed_flag_is_the_shape_of_main(ns, monkeypatch) -> None:  # noqa: F811
    _mask_on(monkeypatch)
    name = _name("mask-alone")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    meta = _meta(ns, ns.org_a, name)
    assert set(meta) == MAIN_META_KEYS and meta["url"] == ZOHO_A
    assert _opened(_row(ns, ns.org_a, name)["credentials_encrypted"]) == {"headers": HEADER}


async def test_the_sealed_flag_alone_is_the_shape_of_release_1(ns, monkeypatch) -> None:  # noqa: F811
    _seal_on(monkeypatch)
    _mask_on(monkeypatch, "")
    name = _name("seal-alone")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    meta = _meta(ns, ns.org_a, name)
    assert set(meta) == MAIN_META_KEYS and meta["url"] == ZOHO_A
    assert _sealed_url(ns, ns.org_a, name) == ZOHO_A


async def test_a_save_with_the_mask_flag_off_writes_the_full_url_again(ns, monkeypatch) -> None:  # noqa: F811
    """A mask-only row, saved with the mask flag off, goes back to the
    shape of release 1. The save of the mask still keeps the URL."""
    from acb_common import get_settings

    _both_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("back")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    monkeypatch.setattr(get_settings(), "mcp_url_mask_only_orgs", "")
    assert (await _register(user, name, ZOHO_A_MASKED)).status_code == 201
    meta = _meta(ns, ns.org_a, name)
    assert set(meta) == MAIN_META_KEYS and meta["url"] == ZOHO_A
    assert _sealed_url(ns, ns.org_a, name) == ZOHO_A


# ── c. the mask round trip ──────────────────────────────────────────────────


async def test_a_save_of_the_mask_keeps_the_url_and_its_ref(ns, monkeypatch) -> None:  # noqa: F811
    _both_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("round")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    ref = _assert_mask_only(ns, ns.org_a, name, ZOHO_A, ZOHO_A_MASKED)
    listed = await _call(user, "GET", "/integrations/mcp")
    shown = next(r for r in listed.json() if r["name"] == name)["url"]
    assert shown == ZOHO_A_MASKED
    assert (await _register(user, name, shown)).status_code == 201
    assert _assert_mask_only(ns, ns.org_a, name, ZOHO_A, ZOHO_A_MASKED) == ref
    assert (await _register(user, name, ZOHO_B)).status_code == 201
    new_ref = _meta(ns, ns.org_a, name)["url_ref"]
    assert _sealed_url(ns, ns.org_a, name) == ZOHO_B and new_ref != ref


# ── d. a mask-only row with no sealed URL fails closed ──────────────────────


async def test_a_mask_only_row_with_no_sealed_url_sends_nothing(ns, monkeypatch) -> None:  # noqa: F811
    from gateway import outbound_guard

    _both_on(monkeypatch)
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("closed")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    _set_blob(ns, ns.org_a, name, {"headers": HEADER})  # the URL is gone
    agent = await _inject(ns.org_a)
    assert name not in {t.name for t in agent.mcp_tools}
    sent = [c.url for c in offline["clients"]]
    assert ZOHO_A_MASKED not in sent and "" not in sent, "a client got the mask"
    server = await _as_org(ns.org_a, _get_one, ns.org_a, name)
    assert server.url == "", "the run read gave the mask as a URL"
    seen: list[str] = []
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(_speaks_mcp(seen)))
    res = await _call(user, "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is False and res.json()["error"] == "no_url"
    assert seen == []
    # The form sends the mask back. There is no URL to keep, so it is refused.
    assert (await _register(user, name, ZOHO_A_MASKED)).status_code == 409
    assert _meta(ns, ns.org_a, name)["url"] == ZOHO_A_MASKED


async def test_a_mask_only_row_with_no_sealed_url_gets_no_oauth_start(
        ns, oauth, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    world, _raw = oauth
    _both_on(monkeypatch)
    name = _name("nostart")
    await mcp.save(ns.org_a, name=name, url=KEYED, headers={}, connected_by="r8-seed")
    _set_blob(ns, ns.org_a, name, {"headers": {}})
    res = await f.call(f.user(ADMIN_A, ns.org_a), "POST",
                       f"/integrations/mcp/{name}/oauth/start")
    assert res.status_code == 404 and res.json()["detail"] == "no_server"
    assert world.requests == []


# ── e. F1: the Studio identity ──────────────────────────────────────────────


async def _identities(org: str, name: str) -> tuple[str, str, Any, Any]:
    from gateway.connections import mcp, mcp_tools

    metas = {s.name: s for s in await _as_org(org, mcp.enabled_meta, org)}
    stored = {s.name: s for s in await _as_org(org, mcp.servers_for_org, org)}
    return (mcp_tools._identity(metas[name]), mcp_tools._identity(stored[name]),
            metas[name], stored[name])


async def test_f1_the_two_reads_agree_on_a_mask_only_row(ns, monkeypatch) -> None:  # noqa: F811
    _both_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("ident")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    by_meta, by_run, meta, stored = await _identities(ns.org_a, name)
    assert meta.url == ZOHO_A_MASKED and stored.url == ZOHO_A
    assert by_meta == by_run, "the Studio checks fail on a mask-only row"
    # The mask round trip keeps it. A new URL changes it.
    assert (await _register(user, name, ZOHO_A_MASKED)).status_code == 201
    assert (await _identities(ns.org_a, name))[0] == by_meta
    assert (await _register(user, name, ZOHO_B)).status_code == 201
    again_meta, again_run, _, _ = await _identities(ns.org_a, name)
    assert again_meta == again_run and again_meta != by_meta


async def test_f1_a_hand_made_mask_only_row_agrees_too(ns, monkeypatch) -> None:  # noqa: F811
    """A row that a writer of release 2 left: the meta holds the mask and a
    ``url_ref``, the blob holds the URL. Both reads give one identity."""
    name = _name("hand")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    _set_blob(ns, ns.org_a, name, {"headers": HEADER, "url": ZOHO_A})
    _set_meta(ns, ns.org_a, name, {"url": ZOHO_A_MASKED, "url_sealed": True,
                                   "url_ref": uuid.uuid4().hex})
    by_meta, by_run, _, stored = await _identities(ns.org_a, name)
    assert stored.url == ZOHO_A and by_meta == by_run


async def test_f1_an_old_row_keeps_its_identity(ns) -> None:  # noqa: F811
    """A row with no ``url_ref`` hashes its meta URL, as before release 2. So
    the cached list of an old row does not miss at the deploy."""
    name = _name("oldid")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    by_meta, by_run, meta, _ = await _identities(ns.org_a, name)
    created = meta.created_at.isoformat()
    old = hashlib.sha256(json.dumps([ZOHO_A, meta.connected_by or "", created],
                                    ensure_ascii=True).encode("ascii")).hexdigest()[:32]
    assert by_meta == by_run == old


# ── f. F2: one blob read ────────────────────────────────────────────────────


async def test_f2_the_run_read_opens_each_blob_once_in_one_statement(ns, monkeypatch) -> None:  # noqa: F811
    from acb_llm.key_store import get_key_store
    from gateway.connections import mcp
    from sqlalchemy.ext.asyncio import AsyncSession

    _seal_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    for tag in ("one", "two"):
        assert (await _register(user, _name(f"f2{tag}"), ZOHO_A)).status_code == 201
    with ns.admin_engine.connect() as c:
        blobs = c.execute(text(
            "SELECT count(*) FROM integration_connections WHERE organization_id = "
            "CAST(:o AS uuid) AND left(provider, 4) = 'mcp:' "
            "AND credentials_encrypted IS NOT NULL"), {"o": ns.org_a}).scalar_one()
    statements: list[str] = []
    real_execute = AsyncSession.execute

    async def _execute(self: Any, statement: Any, *a: Any, **kw: Any) -> Any:
        statements.append(str(statement))
        return await real_execute(self, statement, *a, **kw)

    keys = get_key_store()
    opened: list[int] = []
    real_decrypt = keys.decrypt

    def _decrypt(blob: Any) -> Any:
        opened.append(1)
        return real_decrypt(blob)

    monkeypatch.setattr(AsyncSession, "execute", _execute)
    monkeypatch.setattr(keys, "decrypt", _decrypt)
    servers = await _as_org(ns.org_a, mcp.list_servers, ns.org_a)
    assert servers
    blob_reads = [s for s in statements if "credentials_encrypted" in s]
    assert len(blob_reads) == 1, blob_reads
    assert len(opened) == blobs, "a blob was opened more than once"


# ── g. the backfill ─────────────────────────────────────────────────────────


async def test_the_backfill_seals_each_url_once_and_changes_nothing_else(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    user_a, user_b = _user(ADMIN_A, ns.org_a), _user(ADMIN_B, ns.org_b)
    name = _name("fill")
    assert (await _register(user_a, name, ZOHO_A)).status_code == 201
    assert (await _register(user_b, name, ZOHO_B)).status_code == 201
    before = _row(ns, ns.org_a, name)
    assert "url" not in _opened(before["credentials_encrypted"])
    dry = await mcp.backfill_sealed_urls(ns.org_a, apply=False)
    assert dry["sealed"] == 0 and dry["would_seal"] >= 1
    assert _row(ns, ns.org_a, name) == before, "a dry run wrote"
    done = await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    assert done["sealed"] >= 1 and done["would_seal"] == done["sealed"]
    after = _row(ns, ns.org_a, name)
    assert _opened(after["credentials_encrypted"]) == {"headers": HEADER, "url": ZOHO_A}
    keep = json.loads(before["whole"])
    now = json.loads(after["whole"])
    for column in ("provider_meta", "status", "connected_by", "consent_id", "updated_at",
                   "last_error", "created_at"):
        assert now[column] == keep[column], column
    # Org B is another tenant: its row stays as it was.
    assert _opened(_row(ns, ns.org_b, name)["credentials_encrypted"]) == {"headers": HEADER}
    again = await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    assert again["sealed"] == 0 and again["already"] >= 1
    assert set(again) >= {"rows", "sealed", "would_seal", "already", "unreadable", "no_url"}
    assert all(isinstance(v, int) for v in again.values())


async def test_the_backfill_seals_an_oauth_row_and_keeps_its_tokens(
        ns, oauth, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    world, _raw = oauth
    name = _name("filloauth")
    await mcp.save(ns.org_a, name=name, url=KEYED, headers={}, connected_by="r8-seed")
    await _consent(world, ns.org_a, ADMIN_A, name)
    before = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert "url" not in before
    await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    after = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert after["url"] == KEYED
    assert {k: v for k, v in after.items() if k != "url"} == before, "a token changed"


async def test_the_backfill_skips_a_blob_that_does_not_open(ns) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("fillbad")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    _set_blob(ns, ns.org_a, name, "not-a-fernet-token")
    got = await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    assert got["unreadable"] >= 1
    assert _row(ns, ns.org_a, name)["credentials_encrypted"] == "not-a-fernet-token"


async def test_the_backfill_script_prints_counts_only(ns, monkeypatch) -> None:  # noqa: F811
    _seal_on(monkeypatch)
    name = _name("script")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    spec = importlib.util.spec_from_file_location("mcp_seal_urls", _SCRIPT)
    assert spec is not None and spec.loader is not None
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = await script.run(ns.org_a, apply=True)
    assert code == 0
    assert KEY_A not in out.getvalue() and "zohomcp" not in out.getvalue()
    assert "sealed=" in out.getvalue()
    assert _sealed_url(ns, ns.org_a, name) == ZOHO_A


# ── h. the OAuth resource and the pending flow ──────────────────────────────


async def test_sealed_flag_the_pending_flow_and_the_resource_hold_no_clear_url(
        ns, oauth, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    world, raw = oauth
    _seal_on(monkeypatch)
    name = _name("pending")
    admin = f.user(ADMIN_A, ns.org_a)
    await mcp.save(ns.org_a, name=name, url=KEYED, headers={}, connected_by="r8-seed")
    _url, code, state = await f.start_and_consent(admin, world, name)
    assert raw.data, "the start stored no pending flow"
    assert all(QKEY not in str(v) for v in raw.data.values()), "Redis holds the URL"
    res = await f.finish(admin, code, state, iss=f.ISSUER)
    assert res.status_code == 302 and res.headers["location"].endswith(name), res.text
    meta = _meta(ns, ns.org_a, name)
    assert meta["resource"] == KEYED_MASKED
    opened = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert opened["provider_meta"]["resource"] == KEYED_MASKED
    assert opened["url"] == KEYED
    # The run-time refresh still sends the full resource (RFC 8707).
    await _make_due(ns.org_a, name)
    servers = {s.name: s for s in await mcp.servers_for_org(ns.org_a)}
    assert servers[name].url == KEYED and servers[name].refreshed is True
    assert world.refreshes and world.refreshes[-1]["resource"] == KEYED
    assert _meta(ns, ns.org_a, name)["resource"] == KEYED_MASKED


async def test_both_flags_an_oauth_row_holds_no_clear_url_in_any_plain_column(
        ns, oauth, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    world, _raw = oauth
    _both_on(monkeypatch)
    name = _name("oauthmask")
    await mcp.save(ns.org_a, name=name, url=KEYED, headers={}, connected_by="r8-seed")
    _assert_mask_only(ns, ns.org_a, name, KEYED, KEYED_MASKED)
    await _consent(world, ns.org_a, ADMIN_A, name)
    # A register again of the OAuth row keeps the mask and the tokens.
    await mcp.save(ns.org_a, name=name, url=KEYED_MASKED, headers={},
                   connected_by="r8-seed", label="Again")
    row = _row(ns, ns.org_a, name)
    assert QKEY not in row["whole"], "a plain column holds the key"
    assert _sealed_url(ns, ns.org_a, name) == KEYED
    servers = {s.name: s for s in await mcp.servers_for_org(ns.org_a)}
    assert servers[name].url == KEYED


async def test_a_consent_with_the_flag_off_keeps_the_url_of_a_mask_only_row(
        ns, oauth, monkeypatch) -> None:  # noqa: F811
    """The flags went off between the save and the consent. The new token
    blob keeps the sealed URL, so the row does not lose its only full URL."""
    from acb_common import get_settings
    from gateway.connections import mcp

    world, _raw = oauth
    _both_on(monkeypatch)
    name = _name("keepurl")
    await mcp.save(ns.org_a, name=name, url=KEYED, headers={}, connected_by="r8-seed")
    monkeypatch.setattr(get_settings(), "mcp_url_sealed_orgs", "")
    monkeypatch.setattr(get_settings(), "mcp_url_mask_only_orgs", "")
    await _consent(world, ns.org_a, ADMIN_A, name)
    assert _sealed_url(ns, ns.org_a, name) == KEYED
    assert _meta_url(ns, ns.org_a, name) == KEYED_MASKED
    servers = {s.name: s for s in await mcp.servers_for_org(ns.org_a)}
    assert servers[name].url == KEYED


async def test_flag_off_the_pending_flow_and_the_resource_have_the_shape_of_main(
        ns, oauth) -> None:  # noqa: F811
    from gateway.connections import mcp

    world, raw = oauth
    name = _name("pendoff")
    admin = f.user(ADMIN_A, ns.org_a)
    await mcp.save(ns.org_a, name=name, url=KEYED, headers={}, connected_by="r8-seed")
    _url, code, state = await f.start_and_consent(admin, world, name)
    record = json.loads(next(iter(raw.data.values())))
    assert record["server_url"] == KEYED and record["resource"] == KEYED
    assert "server_url_sealed" not in record and "resource_sealed" not in record
    res = await f.finish(admin, code, state, iss=f.ISSUER)
    assert res.status_code == 302, res.text
    assert _meta(ns, ns.org_a, name)["resource"] == KEYED
    opened = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert "url" not in opened and "resource" not in opened


# ── i. the strip (repair round of task 5356) ────────────────────────────────


def _legacy_url(p: Any, org: str, name: str) -> str | None:
    with p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT url FROM mcp_servers WHERE organization_id = CAST(:o AS uuid) "
            "AND name = :n"), {"o": org, "n": name}).scalar_one()


def _flags_off(monkeypatch: Any) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mcp_url_sealed_orgs", "")
    monkeypatch.setattr(get_settings(), "mcp_url_mask_only_orgs", "")


async def test_the_strip_refuses_an_org_off_either_flag(ns, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings
    from gateway.connections import mcp

    name = _name("stripoff")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    before = _row(ns, ns.org_a, name)
    for sealed, mask in (("*", ""), ("", "*"), ("", "")):
        monkeypatch.setattr(get_settings(), "mcp_url_sealed_orgs", sealed)
        monkeypatch.setattr(get_settings(), "mcp_url_mask_only_orgs", mask)
        with pytest.raises(mcp.MaskOnlyOff):
            await mcp.strip_meta_urls(ns.org_a, apply=True)
    assert _row(ns, ns.org_a, name) == before


async def test_the_strip_masks_only_a_row_whose_blob_seals_the_url(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    user_a = _user(ADMIN_A, ns.org_a)
    sealed, bare = _name("strips"), _name("stripb")
    assert (await _register(user_a, sealed, ZOHO_A)).status_code == 201
    assert (await _register(user_a, bare, ZOHO_B)).status_code == 201
    assert (await _register(_user(ADMIN_B, ns.org_b), sealed, ZOHO_B)).status_code == 201
    _seal_on(monkeypatch)
    await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    await mcp.backfill_sealed_urls(ns.org_b, apply=True)
    _set_blob(ns, ns.org_a, bare, {"headers": HEADER})  # this blob seals no URL
    _mask_on(monkeypatch)
    keep_a, keep_bare, keep_b = (_row(ns, ns.org_a, sealed), _row(ns, ns.org_a, bare),
                                 _row(ns, ns.org_b, sealed))
    dry = await mcp.strip_meta_urls(ns.org_a, apply=False)
    assert dry["stripped"] == 0 and dry["would_strip"] >= 1 and dry["not_sealed"] >= 1
    assert _row(ns, ns.org_a, sealed) == keep_a, "a dry run wrote"
    done = await mcp.strip_meta_urls(ns.org_a, apply=True)
    assert done["stripped"] >= 1 and done["not_sealed"] >= 1
    assert set(done) == set(mcp.STRIP_COUNTS)
    ref = _assert_mask_only(ns, ns.org_a, sealed, ZOHO_A, ZOHO_A_MASKED)
    assert KEY_A not in _row(ns, ns.org_a, sealed)["whole"]
    # The blob stays as the backfill sealed it, and the other columns stay.
    assert _row(ns, ns.org_a, sealed)["credentials_encrypted"] == keep_a["credentials_encrypted"]
    assert _row(ns, ns.org_a, bare) == keep_bare, "a row with no sealed URL changed"
    assert _row(ns, ns.org_b, sealed) == keep_b, "a row of org B changed"
    # A second run changes nothing.
    again = await mcp.strip_meta_urls(ns.org_a, apply=True)
    assert again["stripped"] == 0 and again["would_strip"] == 0 and again["already"] >= 1
    assert _meta(ns, ns.org_a, sealed)["url_ref"] == ref


async def test_after_the_strip_the_run_sends_the_full_url(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    user = _user(ADMIN_A, ns.org_a)
    name = _name("stripsend")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    _both_on(monkeypatch)
    await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    await mcp.strip_meta_urls(ns.org_a, apply=True)
    _assert_mask_only(ns, ns.org_a, name, ZOHO_A, ZOHO_A_MASKED)
    by_meta, by_run, meta, stored = await _identities(ns.org_a, name)
    assert meta.url == ZOHO_A_MASKED and stored.url == ZOHO_A and by_meta == by_run
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    agent = await _inject(ns.org_a)
    assert {t.name: t.url for t in agent.mcp_tools}[name] == ZOHO_A
    assert ZOHO_A_MASKED not in [c.url for c in offline["clients"]]


async def test_after_the_strip_the_console_test_sends_the_full_url(ns, monkeypatch) -> None:  # noqa: F811
    from gateway import outbound_guard
    from gateway.connections import mcp

    user = _user(ADMIN_A, ns.org_a)
    name = _name("striptest")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    _both_on(monkeypatch)
    await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    await mcp.strip_meta_urls(ns.org_a, apply=True)
    seen: list[str] = []
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(_speaks_mcp(seen)))
    res = await _call(user, "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200 and res.json()["ok"] is True, res.text
    assert seen and set(seen) == {ZOHO_A}


async def test_the_strip_seals_and_masks_the_oauth_resource(ns, oauth, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    world, _raw = oauth
    name = _name("stripoauth")
    # A consent with both flags off: the plain resource holds the key.
    await mcp.save(ns.org_a, name=name, url=KEYED, headers={}, connected_by="r8-seed")
    await _consent(world, ns.org_a, ADMIN_A, name)
    assert _meta(ns, ns.org_a, name)["resource"] == KEYED
    _seal_on(monkeypatch)
    await mcp.backfill_sealed_urls(ns.org_a, apply=True)
    _mask_on(monkeypatch)
    tokens = {k: v for k, v in _opened(_row(ns, ns.org_a, name)["credentials_encrypted"]).items()
              if k not in ("provider_meta", "resource")}
    await mcp.strip_meta_urls(ns.org_a, apply=True)
    _assert_mask_only(ns, ns.org_a, name, KEYED, KEYED_MASKED)
    meta = _meta(ns, ns.org_a, name)
    assert meta["resource"] == KEYED_MASKED and meta["auth"] == "oauth"
    opened = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert opened["resource"] == KEYED
    assert opened["provider_meta"]["resource"] == KEYED_MASKED
    assert {k: v for k, v in opened.items() if k not in ("provider_meta", "resource")} == tokens
    assert QKEY not in _row(ns, ns.org_a, name)["whole"], "a plain column holds the key"
    blob = _row(ns, ns.org_a, name)["credentials_encrypted"]
    again = await mcp.strip_meta_urls(ns.org_a, apply=True)
    assert again["stripped"] == 0
    assert _row(ns, ns.org_a, name)["credentials_encrypted"] == blob
    # The refresh still sends the full resource, and merges no key back.
    await _make_due(ns.org_a, name)
    servers = {s.name: s for s in await mcp.servers_for_org(ns.org_a)}
    assert servers[name].url == KEYED and servers[name].refreshed is True
    assert world.refreshes and world.refreshes[-1]["resource"] == KEYED
    assert QKEY not in _row(ns, ns.org_a, name)["whole"]


async def test_the_strip_clears_the_url_of_the_old_row(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("striplegacy")
    _seed_legacy(ns, ns.org_a, name, url=ZOHO_A)
    _seed_legacy(ns, ns.org_b, name, url=ZOHO_B)
    _seal_on(monkeypatch)
    await _as_org(ns.org_a, mcp.list_servers, ns.org_a)  # the move seals the URL
    assert _legacy_url(ns, ns.org_a, name) == ZOHO_A
    _mask_on(monkeypatch)
    dry = await mcp.strip_meta_urls(ns.org_a, apply=False)
    assert dry["legacy_url"] >= 1 and dry["legacy_cleared"] == 0
    assert _legacy_url(ns, ns.org_a, name) == ZOHO_A
    done = await mcp.strip_meta_urls(ns.org_a, apply=True)
    assert done["legacy_cleared"] >= 1
    assert _legacy_url(ns, ns.org_a, name) == ""
    assert _legacy_url(ns, ns.org_b, name) == ZOHO_B, "an old row of org B changed"
    # The cleared old row never comes back as a server, and the run still
    # sends the full URL.
    servers = {s.name: s for s in await _as_org(ns.org_a, mcp.servers_for_org, ns.org_a)}
    assert servers[name].url == ZOHO_A
    assert (await mcp.strip_meta_urls(ns.org_a, apply=True))["legacy_cleared"] == 0


async def test_a_mask_only_move_clears_the_url_of_the_old_row(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _both_on(monkeypatch)
    name = _name("movelegacy")
    _seed_legacy(ns, ns.org_a, name, url=ZOHO_A)
    await _as_org(ns.org_a, mcp.list_servers, ns.org_a)
    _assert_mask_only(ns, ns.org_a, name, ZOHO_A, ZOHO_A_MASKED)
    assert _legacy_url(ns, ns.org_a, name) == ""


async def test_the_move_with_the_mask_flag_off_keeps_the_old_url(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _seal_on(monkeypatch)
    name = _name("movekeep")
    _seed_legacy(ns, ns.org_a, name, url=ZOHO_A)
    await _as_org(ns.org_a, mcp.list_servers, ns.org_a)
    assert _legacy_url(ns, ns.org_a, name) == ZOHO_A


# ── j. F2 pairs the ref with the URL, and one log line a read ───────────────


async def test_f2_the_run_read_takes_the_ref_from_the_blob_statement(ns, monkeypatch) -> None:  # noqa: F811
    from dataclasses import replace

    from gateway.connections import mcp, store

    _both_on(monkeypatch)
    name = _name("f2ref")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    ref = _meta(ns, ns.org_a, name)["url_ref"]
    real_list = store.list_by_prefix

    async def _stale(*a: Any, **kw: Any) -> list[Any]:
        # A save between the two statements: the list read an older meta.
        return [replace(c, provider_meta={**c.provider_meta, "url_ref": "stale-ref"})
                for c in await real_list(*a, **kw)]

    monkeypatch.setattr(store, "list_by_prefix", _stale)
    stored = {s.name: s for s in await _as_org(ns.org_a, mcp.servers_for_org, ns.org_a)}
    assert stored[name].url == ZOHO_A
    assert stored[name].url_ref == ref, "the ref and the URL come from two statements"


async def test_unsealed_rows_log_one_line_a_read(ns, monkeypatch) -> None:  # noqa: F811
    import structlog
    from gateway.connections import mcp

    _both_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    names = [_name("warn1"), _name("warn2")]
    for name in names:
        assert (await _register(user, name, ZOHO_A)).status_code == 201
        _set_blob(ns, ns.org_a, name, {"headers": HEADER})  # the URL is gone
    with structlog.testing.capture_logs() as logs:
        await _as_org(ns.org_a, mcp.servers_for_org, ns.org_a)
    lines = [e for e in logs if e["event"] == "mcp.url_unsealed"]
    assert len(lines) == 1, lines
    assert lines[0]["count"] >= 2 and set(names) <= set(lines[0]["names"])
    assert KEY_A not in json.dumps(lines, default=str)


# ── k. the strip and the move lock the old rows in one order (task 5434) ────


def _legacy_created(p: Any, org: str, name: str, at: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE mcp_servers SET created_at = CAST(:at AS timestamptz) "
            "WHERE organization_id = CAST(:o AS uuid) AND name = :n"),
            {"at": at, "o": org, "n": name})


def _registry_created(p: Any, org: str, name: str, at: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET created_at = CAST(:at AS timestamptz) "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"at": at, "o": org, "p": f"mcp:{name}"})


#: The first locks of the move (``mcp._LEGACY_SQL``) up to *name*: every old
#: row of the org that comes before *name* in the order ``created_at, name``.
_MOVE_PREFIX_SQL = (
    "SELECT name FROM mcp_servers WHERE organization_id = CAST(:o AS uuid) "
    "AND (created_at, name) < (SELECT created_at, name FROM mcp_servers "
    "WHERE organization_id = CAST(:o AS uuid) AND name = :n) "
    "ORDER BY created_at, name FOR UPDATE"
)
#: The next lock of the move: the old row *name*.
_MOVE_NEXT_SQL = (
    "SELECT name FROM mcp_servers WHERE organization_id = CAST(:o AS uuid) "
    "AND name = :n FOR UPDATE"
)


async def _wait_blocked_by(p: Any, pid: int, *, seconds: float = 15.0) -> None:
    """Wait until a backend waits on a lock that the backend *pid* holds."""

    def _count() -> int:
        with p.admin_engine.connect() as c:
            return int(c.execute(text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE CAST(:pid AS int) = ANY(pg_blocking_pids(pid))"),
                {"pid": pid}).scalar_one())

    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while loop.time() < end:
        if await asyncio.to_thread(_count):
            return
        await asyncio.sleep(0.05)
    pytest.fail("the strip never waited on the lock of the move")


async def test_the_strip_locks_the_old_rows_in_the_order_of_the_move(ns, monkeypatch) -> None:  # noqa: F811
    """The move locks the old rows by ``created_at, name``. Here the created
    order of the two old rows is the reverse of the order of their names,
    and the registry lists them by name. A second connection plays the move:
    it holds the first old row, the strip starts, and then the move asks for
    the second old row. A strip that clears the rows in the list order holds
    the second row and waits on the first, so one of the two gets a deadlock.
    Each wait is bounded: ``lock_timeout`` on the move, and a cap on the strip.
    """
    import structlog
    from gateway.connections import mcp

    first, second = _name("locka"), _name("lockz")  # first < second by name
    _seed_legacy(ns, ns.org_a, second, url=ZOHO_A)
    _seed_legacy(ns, ns.org_a, first, url=ZOHO_B)
    # The move takes *second* first: it is the older old row.
    _legacy_created(ns, ns.org_a, second, "2000-01-01T00:00:00Z")
    _legacy_created(ns, ns.org_a, first, "2000-01-02T00:00:00Z")
    _seal_on(monkeypatch)
    await _as_org(ns.org_a, mcp.list_servers, ns.org_a)  # the move seals each URL
    # The registry lists *first* first, so the strip clears it first.
    _registry_created(ns, ns.org_a, first, "2000-01-01T00:00:00Z")
    _registry_created(ns, ns.org_a, second, "2000-01-02T00:00:00Z")
    assert _legacy_url(ns, ns.org_a, first) == ZOHO_B
    assert _legacy_url(ns, ns.org_a, second) == ZOHO_A
    _mask_on(monkeypatch)
    move = ns.admin_engine.connect()
    tx = move.begin()
    move_error: BaseException | None = None
    try:
        move.execute(text("SET LOCAL lock_timeout = '10s'"))
        pid = int(move.execute(text("SELECT pg_backend_pid()")).scalar_one())
        held = move.execute(text(_MOVE_PREFIX_SQL), {"o": ns.org_a, "n": first}).scalars().all()
        assert second in held and first not in held
        with structlog.testing.capture_logs() as logs:
            strip = asyncio.create_task(mcp.strip_meta_urls(ns.org_a, apply=True))
            try:
                await _wait_blocked_by(ns, pid)
                try:
                    await asyncio.to_thread(
                        move.execute, text(_MOVE_NEXT_SQL), {"o": ns.org_a, "n": first})
                except Exception as exc:  # a deadlock, or the lock timeout
                    move_error = exc
                await asyncio.to_thread(tx.rollback)
                done = await asyncio.wait_for(strip, timeout=30)
            finally:
                if not strip.done():
                    strip.cancel()
                    await asyncio.gather(strip, return_exceptions=True)
    finally:
        if tx.is_active:
            tx.rollback()
        move.close()
    assert move_error is None, f"the move failed: {type(move_error).__name__}"
    failed = [e for e in logs if e["event"] == "mcp.legacy_clear_failed"]
    assert not failed, f"the strip failed to clear an old row: {failed}"
    assert done["legacy_cleared"] >= 2
    assert _legacy_url(ns, ns.org_a, first) == ""
    assert _legacy_url(ns, ns.org_a, second) == ""


# ── l. a keyless header row is mask-only too (task 5434) ────────────────────


async def test_both_flags_a_header_row_with_no_header_is_mask_only_and_keyless(
    ns, monkeypatch,  # noqa: F811
) -> None:
    """``save`` writes the mask-only meta, then the keyless mark, on one dict.
    A change that lets one block overwrite the other fails here."""
    from gateway.connections import mcp

    _both_on(monkeypatch)
    name = _name("keyless")
    res = await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A, headers={})
    assert res.status_code == 201, res.text
    meta = _meta(ns, ns.org_a, name)
    assert meta["url"] == ZOHO_A_MASKED, "the meta holds more than the mask"
    assert meta[mcp.URL_SEALED_KEY] is True, "the meta does not say mask-only"
    ref = meta.get(mcp.URL_REF_KEY)
    assert isinstance(ref, str) and len(ref) >= 16, "the meta has no url_ref"
    assert meta.get(mcp.KEYLESS_KEY) is True, "the keyless mark is gone"
    assert _sealed_url(ns, ns.org_a, name) == ZOHO_A, "the blob does not seal the URL"
    assert not _opened(_row(ns, ns.org_a, name)["credentials_encrypted"]).get("headers")
    assert KEY_A not in _row(ns, ns.org_a, name)["whole"], "a plain column holds the key"
