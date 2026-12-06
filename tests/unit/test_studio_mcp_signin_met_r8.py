"""WS-STU I1d — an MCP server with no sign-in is not met until a sign-in or a
passing Test proves it, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/I1d.md``. Code:
``gateway/connections/mcp.py`` (``save`` writes ``keyless``) and
``gateway/connections/store.py`` (``_MCP_PROVEN_SQL`` in ``_MET_SQL`` and
``_ORG_ACCOUNT_SQL``). The hermetic fence is in
``tests/unit/test_package_host_resolve.py``.

The real store runs on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds each statement. Cases a to h and j
use the two-org world of ``test_mcp_oauth_refresh_r8.py`` with its fake auth
server, so case c runs the real OAuth callback. Case i uses the approval world
of ``test_studio_connections_whose_r8.py``, because ``approve_account`` needs a
real version in review.

**The mutations (2026-12-06).** Each ran by hand, and the build report names
the red tests.

* M1. Remove ``_MCP_PROVEN_SQL`` from ``_MET_SQL`` and ``_ORG_ACCOUNT_SQL``
  (D2 gone). Each case a to j goes red: each one first shows a keyless row
  unmet.
* M2. Drop the ``keyless`` term of the predicate. Case f goes red: a row with
  no ``keyless`` key reads unmet.
* M3. ``mcp.save`` writes ``keyless`` for a map with a header too. Case e goes
  red.
* M4. Drop the ``last_test`` term. Case d goes red.
* M5. Drop the ``auth`` term. Case c goes red.
* M6. Append the predicate to ``_MET_SQL`` only. Case i goes red.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_mcp_signin_met_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from sqlalchemy import text

from tests.unit import _mcp_oauth_fakes as f

# ``promoted``, ``app_engine``, ``graph_on_promoted``, ``registry_on_promoted``,
# ``ns`` and the two approval worlds are fixtures, used by name. The imports
# are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import (  # noqa: F401
    _assert_non_priv,
    _registry,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)
from tests.unit.test_studio_connections_whose_r8 import (
    TALLY,
    _approve_account,
    _installed,
    _run,
)
from tests.unit.test_studio_connections_whose_r8 import world as _whose_world  # noqa: F401
from tests.unit.test_studio_package_approval_routes_r8 import OWEN
from tests.unit.test_studio_package_approval_routes_r8 import (  # noqa: F401
    world as _base_world,
)

# ⚠️ Without this gate the suite ERRORS where no ladder URL is set.
pytestmark = _DB_GATE

ADMIN_A = "admin-a@i1d-r8.test"
ADMIN_B = "admin-b@i1d-r8.test"
TOKEN_A = "SENTINEL-i1d-r8-token-org-a"
KEY = {"X-Api-Key": "i1d-r8-key"}


def _name(tag: str) -> str:
    return f"i1d-{tag}-{uuid.uuid4().hex[:6]}"


@pytest.fixture
def fakes(ns, monkeypatch) -> f.World:  # noqa: F811 - a fixture
    """The fake auth server, with ``MCP_OAUTH_ENABLED`` on."""
    f.configure(monkeypatch, keep_key=True)
    return f.install(monkeypatch, f.World())


async def _save(org: str, name: str, headers: dict[str, str] | None = None) -> None:
    """The real add of the console: ``mcp.save``. No *headers* is a URL row."""
    from gateway.connections import mcp

    await mcp.save(org, name=name, url=f.MCP_URL, headers=headers or {},
                   connected_by="r8-seed", label=f"Label {name}", agent_scope=("*",))


async def _org_met(org: str) -> dict[str, Any]:
    """The org map of ``store.met_providers`` for *org*, as the app role."""
    from acb_common.db import tenant_session
    from gateway.connections import store

    async with tenant_session(org) as db:
        org_met, _member_met = await store.met_providers(db, org, "")
    return org_met


async def _met(org: str, name: str) -> bool:
    return f"mcp:{name}" in await _org_met(org)


async def _test(org: str, name: str, *, ok: bool, code: str | None = None) -> None:
    """Record a console Test of *name* through the real writer."""
    from gateway.connections import mcp

    tested = await mcp.get_one(org, name)
    assert tested is not None
    assert await mcp.record_test(org, tested, ok=ok, code=code) is True


async def _consent(world: f.World, org: str, admin: str, name: str) -> None:
    """The real callback: the consent, then ``mcp_oauth_callback``, which
    calls ``store.attach_oauth_credential``."""
    world.access_token = TOKEN_A
    world.refresh_token = f"refresh-{TOKEN_A}"
    world.expires_in = 3600
    _, code, state = await f.start_and_consent(f.user(admin, org), world, name)
    res = await f.finish(f.user(admin, org), code, state, iss=f.ISSUER)
    assert res.status_code == 302, res.text


def _row(ns: Any, org: str, name: str) -> dict[str, Any]:  # noqa: F811
    return _registry(ns, org)[name]


def _consent_id(ns: Any, org: str, name: str) -> str:  # noqa: F811
    with ns.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT CAST(consent_id AS text) FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": org, "p": f"mcp:{name}"}).scalar_one())


# ── a. The add of a URL row is unmet ───────────────────────────────────────


async def test_a_url_row_is_unmet_after_the_add(ns, fakes, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    name = _name("a")
    await _save(ns.org_a, name)
    row = _row(ns, ns.org_a, name)
    assert row["status"] == "connected"
    assert row["provider_meta"].get("keyless") is True
    assert not await _met(ns.org_a, name)


# ── b. A failed Test keeps it unmet ────────────────────────────────────────


async def test_a_failed_test_keeps_the_row_unmet(ns, fakes) -> None:  # noqa: F811
    name = _name("b")
    await _save(ns.org_a, name)
    await _test(ns.org_a, name, ok=False, code="unauthorized")
    meta = _row(ns, ns.org_a, name)["provider_meta"]
    assert meta["last_test"]["ok"] is False
    assert not await _met(ns.org_a, name)


# ── c. The real callback makes it met ──────────────────────────────────────


async def test_the_real_callback_makes_the_row_met(ns, fakes) -> None:  # noqa: F811
    from gateway.connections import store

    name = _name("c")
    await _save(ns.org_a, name)
    before = _consent_id(ns, ns.org_a, name)
    assert not await _met(ns.org_a, name)
    await _consent(fakes, ns.org_a, ADMIN_A, name)
    meta = _row(ns, ns.org_a, name)["provider_meta"]
    assert meta.get("auth") == store.AUTH_OAUTH
    after = _consent_id(ns, ns.org_a, name)
    assert after != before
    accounts = (await _org_met(ns.org_a))[f"mcp:{name}"]
    assert [a.consent_id for a in accounts] == [after]


# ── d. A passing Test makes it met ─────────────────────────────────────────


async def test_a_passing_test_makes_the_row_met(ns, fakes) -> None:  # noqa: F811
    name = _name("d")
    await _save(ns.org_a, name)
    assert not await _met(ns.org_a, name)
    await _test(ns.org_a, name, ok=True)
    assert _row(ns, ns.org_a, name)["provider_meta"]["last_test"]["ok"] is True
    assert await _met(ns.org_a, name)


# ── e. A save with a header is met at once ─────────────────────────────────


async def test_a_save_with_a_header_is_met_at_once(ns, fakes) -> None:  # noqa: F811
    keyed, later = _name("e1"), _name("e2")
    await _save(ns.org_a, keyed, KEY)
    assert "keyless" not in _row(ns, ns.org_a, keyed)["provider_meta"]
    assert await _met(ns.org_a, keyed)
    # A URL row that gets a header later drops the key, and is met at once.
    await _save(ns.org_a, later)
    assert not await _met(ns.org_a, later)
    await _save(ns.org_a, later, KEY)
    assert "keyless" not in _row(ns, ns.org_a, later)["provider_meta"]
    assert await _met(ns.org_a, later)


# ── f. A row with no keyless key reads as before ───────────────────────────


async def test_a_row_with_no_keyless_key_reads_as_before(ns, fakes) -> None:  # noqa: F811
    from acb_common.db import tenant_session
    from gateway.connections import mcp, store

    legacy, added = _name("f1"), _name("f2")
    async with tenant_session(ns.org_a) as db:
        await store.save_headers(
            db, ns.org_a, mcp.provider_for(legacy), mcp.OWNING_APP, {},
            provider_meta={"name": legacy, "url": f.MCP_URL, "transport": "http-sse"},
            connected_by="r8-seed", break_hook=False)
    await _save(ns.org_a, added)
    assert "keyless" not in _row(ns, ns.org_a, legacy)["provider_meta"]
    met = await _org_met(ns.org_a)
    assert f"mcp:{legacy}" in met
    assert f"mcp:{added}" not in met


# ── g. Org A and org B stay apart ──────────────────────────────────────────


async def test_the_rows_of_two_orgs_stay_apart(ns, fakes) -> None:  # noqa: F811
    one, two = _name("g1"), _name("g2")
    for org in (ns.org_a, ns.org_b):
        await _save(org, one)
        await _save(org, two)
    for org in (ns.org_a, ns.org_b):
        assert not await _met(org, one) and not await _met(org, two)
    # The Test of org A proves the row of org A only.
    await _test(ns.org_a, one, ok=True)
    assert await _met(ns.org_a, one)
    assert not await _met(ns.org_b, one)
    # And the reverse.
    await _test(ns.org_b, two, ok=True)
    assert await _met(ns.org_b, two)
    assert not await _met(ns.org_a, two)


# ── h. The rule of a need: org_approval, then met after the consent ────────


async def test_an_org_need_waits_until_the_consent(ns, fakes) -> None:  # noqa: F811
    from acb_common.db import tenant_session
    from gateway.package_host import resolve

    name = _name("h")
    provider = f"mcp:{name}"
    manifest = {"connections": [provider]}
    await _save(ns.org_a, name)
    row_id = _row_id(ns, ns.org_a, name)

    async def need(pin_consent: str) -> Any:
        pins = {provider: resolve.AccountPin(connection_id=row_id, consent_id=pin_consent)}
        async with tenant_session(ns.org_a) as db:
            met = await resolve.met_connections(db, viewer=ADMIN_A)
        return resolve.first_unmet_need(manifest, met, pins)

    assert await need(_consent_id(ns, ns.org_a, name)) == (
        provider, "org", resolve.REASON_ORG_APPROVAL)
    await _consent(fakes, ns.org_a, ADMIN_A, name)
    assert await need(_consent_id(ns, ns.org_a, name)) is None


def _row_id(ns: Any, org: str, name: str) -> str:  # noqa: F811
    with ns.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT CAST(id AS text) FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": org, "p": f"mcp:{name}"}).scalar_one())


# ── i. The approval of an unproven account refuses ─────────────────────────


def test_the_approval_of_an_unproven_account_refuses(_whose_world, monkeypatch) -> None:  # noqa: F811
    """``approve_account`` reads ``_ORG_ACCOUNT_SQL``, so it raises
    ``AccountNotConnected`` (422) for a keyless row. After a passing Test it
    approves."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings
    from gateway.connections import mcp

    world = _whose_world
    monkeypatch.setattr(get_settings(), "acb_master_key", "i1d-r8-master-key", raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    name = TALLY.removeprefix(mcp.PREFIX)

    async def go() -> tuple[Any, Any]:
        await _save(world.a, name)
        pid = await _installed(world.a, OWEN, [TALLY])
        refused = await _approve_account(world, world.a, pid, 1)
        await _test(world.a, name, ok=True)
        approved = await _approve_account(world, world.a, pid, 1)
        return refused, approved

    refused, approved = _run(world, go)
    assert refused[0] == 422, refused
    assert approved[0] == 200, approved


# ── j. mark_needs_signin works as before ───────────────────────────────────


async def test_mark_needs_signin_still_marks_the_row(ns, fakes) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("j")
    await _save(ns.org_a, name)
    assert not await _met(ns.org_a, name)
    await _test(ns.org_a, name, ok=True)
    assert await _met(ns.org_a, name)
    # The flag is on (``f.configure``), so a challenge on a run still marks it.
    assert await mcp.mark_needs_signin(ns.org_a, name, f.MCP_URL) == mcp.MARK_NEEDS_RECONNECT
    assert _row(ns, ns.org_a, name)["status"] == "needs_reconnect"
    assert not await _met(ns.org_a, name)
