"""WS-STU I10a-1 — the ``broken`` row of a connection, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/I10a.md`` and ``ai_studio.md`` §8.1
rule 8. Code: the break hook ``connections/store._on_break`` in the seven
registry writers, ``attention.on_break`` and ``attention.clear_on_connect``
over ``integration_attention``, ``resolve.named_in_org``, and the partial
unique index of ``kind = 'broken'`` (the migration found by content). The
hermetic twin is ``tests/unit/test_studio_connection_break.py``.

The real store runs on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds each statement. The world of
``test_studio_connection_ask_r8.py`` is reused: Owen and Ben in org A, Zed
in org B, its names and its teardown. A live org install is an
``app_versions`` row and an ``org`` row of ``package_install``, written as
the superuser, as ``test_shell_needs_r8.py`` does.

Run (a PRIVATE ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_connection_break_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (I10a-1).**

a. A revoke makes one ``broken`` row. Two breaks at once also make one row.
b. A reconnect clears the row.
c. A break of org A makes no row of org B.
d. With the gate off, the hook sends no SQL on the table.
e. A break of a provider that no live org install names writes no row. A
   provider that is still met (another org row connected) writes no row.
f. Each of the seven writers writes the row. A member row writes none.
g. ``named_in_org`` counts an org install of a published version only.

**Acceptance (I10a-2a, task 5180).**

h. A row that was never connected cannot break. A first pair of a new
   ``mcp:x``, a re-pair of a row that is not connected, a new ``mcp:x``
   saved with ``enabled=False`` and a second save of that disabled row write
   no row. A re-pair of a ``connected`` link row writes one row. A
   ``connected`` row that ``set_status`` moves to ``needs_reconnect`` writes
   one row, and so does a save that disables a ``connected`` row.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.connections import attention, mcp
from gateway.connections import store as conn_store
from gateway.package_host import resolve
from sqlalchemy import text

from tests.unit import test_studio_connection_ask_r8 as cask
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_connection_ask_r8 import statements, world  # noqa: F401

pytestmark = _DB_GATE

TAG = cask.TAG
TABLE = cask.TABLE
APP = cask.APP
#: A second owning app, so one org holds two org rows of one provider.
OTHER_APP = "knowledge"
_COUNTER = iter(range(10_000))


def _name() -> str:
    """A provider of this run that no other suite writes."""
    return f"mcp:brk{next(_COUNTER)}-{TAG}"


def _install(w: Any, org: str, owner: str, names: list[str], *, scope: str = "org",
             version: int | None = 1) -> str:
    """A package of *owner* in *org* with an install of *scope*. With a
    *version*, a published version that names *names*. The id of the package."""
    pid = cask._run(w, lambda: cask._new(org, owner, names))
    subject = {"org": "org", "private": owner.lower(), "group": "group:brk"}[scope]
    with w.p.admin_engine.begin() as c:
        if version is not None:
            c.execute(text(
                "INSERT INTO app_versions (app_id, version, manifest, bundle_html, "
                "bundle_sha256, published_by, organization_id) VALUES (CAST(:id AS uuid), "
                ":v, CAST(:m AS jsonb), '', '', :o, CAST(:org AS uuid))"),
                {"id": pid, "v": version, "o": owner.lower(), "org": org,
                 "m": json.dumps(cask._manifest(names))})
        c.execute(text(
            "INSERT INTO package_install (app_id, version, scope_kind, scope_subject, "
            "installed_by, organization_id) VALUES (CAST(:id AS uuid), :v, :k, :s, :o, "
            "CAST(:org AS uuid))"),
            {"id": pid, "v": version, "k": scope, "s": subject, "o": owner.lower(),
             "org": org})
    return pid


def _broken(w: Any) -> list[tuple[str, str]]:
    """Each ``broken`` row of this run, as the superuser: (org, provider)."""
    with w.p.admin_engine.connect() as c:
        return sorted((str(r[0]), str(r[1])) for r in c.execute(text(
            f"SELECT organization_id, provider FROM {TABLE} "
            "WHERE kind = 'broken' AND provider LIKE :p"), {"p": f"%{TAG}%"}).all())


def _row(w: Any, provider: str, org: str, *, app: str = APP, member: str | None = None,
         status: str = "connected") -> str:
    """One registry row, as the superuser. No blob."""
    with w.p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status) VALUES (CAST(:o AS uuid), :p, :a, "
            ":k, :m, :s) RETURNING id"),
            {"o": org, "p": provider, "a": app, "k": "member" if member else "org",
             "m": member.lower() if member else None, "s": status}).scalar_one())


async def _revoke(org: str, row_id: str) -> None:
    async with tenant_session(org) as db:
        await conn_store.set_status(db, org, row_id, conn_store.STATUS_DISCONNECTED, "revoked")


# ── a. One row for a revoke, and one for two breaks at once ────────────────


def test_r8_a_a_revoke_makes_one_broken_row(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    rid = _row(world, name, world.a)
    cask._run(world, lambda: _revoke(world.a, rid))
    assert _broken(world) == [(world.a, name)]
    # A second break of the same row keeps one row.
    async def again() -> None:
        async with tenant_session(world.a) as db:
            await conn_store.mark_needs_reconnect(db, world.a, rid, "expired")
    cask._run(world, again)
    assert _broken(world) == [(world.a, name)]


def test_r8_a_two_breaks_at_once_make_one_row(world) -> None:  # noqa: F811
    """Two org rows of one provider break on two sessions at once. The lock
    and the conflict target leave one row."""
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    one = _row(world, name, world.a)
    two = _row(world, name, world.a, app=OTHER_APP)

    async def both() -> None:
        await asyncio.gather(_revoke(world.a, one), _revoke(world.a, two))
    cask._run(world, both)
    assert _broken(world) == [(world.a, name)]


def test_r8_a_two_writes_of_the_hook_at_once_make_one_row(world) -> None:  # noqa: F811
    """``attention.on_break`` twice on two sessions: one True, one False."""
    name = _name()
    _install(world, world.a, cask.OWEN, [name])

    async def write() -> bool:
        async with tenant_session(world.a) as db:
            return await attention.on_break(db, world.a, name)

    async def both() -> list[bool]:
        return list(await asyncio.gather(write(), write()))
    assert sorted(cask._run(world, both)) == [False, True]
    assert _broken(world) == [(world.a, name)]


# ── b. A reconnect clears the row ──────────────────────────────────────────


def test_r8_b_a_reconnect_clears_the_row(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    rid = _row(world, name, world.a)
    cask._run(world, lambda: _revoke(world.a, rid))
    assert _broken(world) == [(world.a, name)]

    async def reconnect() -> None:
        async with tenant_session(world.a) as db:
            conn = await conn_store.set_status(db, world.a, rid, "connected", None)
            assert conn is not None and conn.status == "connected"
    cask._run(world, reconnect)
    assert _broken(world) == []


def test_r8_b_a_connect_of_another_org_row_clears_the_row(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    rid = _row(world, name, world.a)
    cask._run(world, lambda: _revoke(world.a, rid))

    async def connect() -> None:
        async with tenant_session(world.a) as db:
            await conn_store.save_headers(db, world.a, name, OTHER_APP, {}, provider_meta={},
                                          connected_by=cask.BEN)
    cask._run(world, connect)
    assert _broken(world) == []


# ── c. Org A never writes a row of org B ───────────────────────────────────


def test_r8_c_a_break_of_org_a_makes_no_row_of_org_b(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    _install(world, world.b, cask.ZED, [name])
    rid = _row(world, name, world.a)
    _row(world, name, world.b)
    cask._run(world, lambda: _revoke(world.a, rid))
    assert _broken(world) == [(world.a, name)]

    async def as_b() -> dict[str, Any]:
        async with tenant_session(world.b) as db:
            seen = (await db.execute(text(f"SELECT count(*) FROM {TABLE} "
                                          "WHERE kind = 'broken'"))).scalar_one()
            named = await resolve.named_in_org(db, name)
            cleared = await attention.clear_on_connect(db, world.a, name)
        return {"seen": seen, "named": named, "cleared": cleared}
    # Org B sees no row of org A, and its clear deletes none.
    assert cask._run(world, as_b) == {"seen": 0, "named": True, "cleared": 0}
    assert _broken(world) == [(world.a, name)]


def test_r8_c_a_session_of_org_b_cannot_write_a_row_of_org_a(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    _install(world, world.b, cask.ZED, [name])

    async def as_b() -> None:
        async with tenant_session(world.b) as db:
            await attention.on_break(db, world.a, name)
    with pytest.raises(Exception):  # noqa: B017 - RLS WITH CHECK refuses the row
        cask._run(world, as_b)
    assert _broken(world) == []


# ── d. The gate off ────────────────────────────────────────────────────────


def test_r8_d_with_the_gate_off_the_hook_sends_no_sql(world, monkeypatch, statements) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    rid = _row(world, name, world.a)
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", world.b)
    statements.clear()
    cask._run(world, lambda: _revoke(world.a, rid))
    on_table = [s for s in statements if TABLE in s or "pg_advisory" in s
                or "package_install" in s]
    assert on_table == []
    assert _broken(world) == []


# ── e. Not named, or still met ─────────────────────────────────────────────


def test_r8_e_a_provider_that_no_live_org_install_names_writes_no_row(world) -> None:  # noqa: F811
    names = [_name() for _ in range(4)]
    # 0: no install at all. 1: a private install of a draft. 2: a group
    # install of a version. 3: a private install of a version.
    _install(world, world.a, cask.OWEN, [names[1]], scope="private", version=None)
    _install(world, world.a, cask.OWEN, [names[2]], scope="group")
    _install(world, world.a, cask.OWEN, [names[3]], scope="private")
    rows = [_row(world, n, world.a) for n in names]
    for rid in rows:
        cask._run(world, lambda r=rid: _revoke(world.a, r))
    assert _broken(world) == []


def test_r8_e_a_provider_that_is_still_met_writes_no_row(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    rid = _row(world, name, world.a)
    _row(world, name, world.a, app=OTHER_APP)  # still connected
    cask._run(world, lambda: _revoke(world.a, rid))
    assert _broken(world) == []


def test_r8_e_an_ended_or_paused_install_writes_no_row(world) -> None:  # noqa: F811
    ended, paused = _name(), _name()
    one = _install(world, world.a, cask.OWEN, [ended])
    two = _install(world, world.a, cask.OWEN, [paused])
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE package_install SET ends_at = now() - interval '1 day' "
                       "WHERE app_id = CAST(:id AS uuid)"), {"id": one})
        c.execute(text("UPDATE apps SET paused_at = now() WHERE id = CAST(:id AS uuid)"),
                  {"id": two})
    for name in (ended, paused):
        rid = _row(world, name, world.a)
        cask._run(world, lambda r=rid: _revoke(world.a, r))
    assert _broken(world) == []


# ── f. The seven writers ───────────────────────────────────────────────────


def test_r8_f_each_of_the_seven_writers_writes_the_row(world) -> None:  # noqa: F811
    names = [_name() for _ in range(7)]
    _install(world, world.a, cask.OWEN, names)
    ids = [_row(world, n, world.a) for n in names]
    # An OAuth row for the public update. Its blob stays NULL.
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET provider_meta = "
                       "'{\"auth\": \"oauth\"}'::jsonb WHERE id = CAST(:id AS uuid)"),
                  {"id": ids[6]})

    async def write() -> None:
        org = world.a
        async with tenant_session(org) as db:
            await conn_store.set_status(db, org, ids[0], "needs_reconnect", "expired")
        async with tenant_session(org) as db:
            await conn_store.mark_needs_reconnect(db, org, ids[1], "expired")
        async with tenant_session(org) as db:
            await conn_store.mark_needs_reset(db, org, ids[2])
        async with tenant_session(org) as db:
            await conn_store.disconnect(db, org, ids[3])
        async with tenant_session(org) as db:
            assert await conn_store.delete(db, org, names[4], APP) is True
        async with tenant_session(org) as db:
            got = await conn_store.save_headers(db, org, names[5], APP, {}, provider_meta={},
                                                connected_by=cask.BEN, enabled=False)
            assert got is not None and got.status == "disconnected"
        async with tenant_session(org) as db:
            locked = await conn_store.lock_row(db, org, names[6], APP)
            assert locked is not None
            conn = await conn_store.update_oauth_public(db, locked[0], {}, enabled=False)
            assert conn.status == "disconnected"

    cask._run(world, write)
    assert _broken(world) == sorted((world.a, n) for n in names)


def test_r8_f_a_member_row_writes_no_row(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    rid = _row(world, name, world.a, member=cask.BEN)
    cask._run(world, lambda: _revoke(world.a, rid))
    assert _broken(world) == []


# ── g. The reader of the installs ──────────────────────────────────────────


def test_r8_g_named_in_org_counts_an_org_install_of_a_version_only(world) -> None:  # noqa: F811
    live, draft, other = _name(), _name(), _name()
    _install(world, world.a, cask.OWEN, [live])
    _install(world, world.a, cask.OWEN, [draft], scope="private", version=None)

    async def read() -> tuple[bool, bool, bool]:
        async with tenant_session(world.a) as db:
            return (await resolve.named_in_org(db, live),
                    await resolve.named_in_org(db, draft),
                    await resolve.named_in_org(db, other))
    assert cask._run(world, read) == (True, False, False)


# ── h. A row that was never connected cannot break (I10a-2a) ───────────────


def _server() -> str:
    """The MCP server name of a new provider: ``mcp:<server>``."""
    return _name()[len(mcp.PREFIX):]


async def _pair(org: str, server: str) -> str:
    async with tenant_session(org) as db:
        conn = await mcp.save_link(db, org, name=server, connected_by=cask.BEN,
                                   connector={"kind": "tally", "machine": "PC"})
        return conn.status


def test_r8_h_a_pair_of_a_new_server_writes_no_row(world) -> None:  # noqa: F811
    server = _server()
    _install(world, world.a, cask.OWEN, [mcp.provider_for(server)])
    assert cask._run(world, lambda: _pair(world.a, server)) == conn_store.STATUS_NEEDS_RECONNECT
    assert _broken(world) == []


def test_r8_h_a_re_pair_of_a_row_that_is_not_connected_writes_no_row(world) -> None:  # noqa: F811
    server = _server()
    _install(world, world.a, cask.OWEN, [mcp.provider_for(server)])
    cask._run(world, lambda: _pair(world.a, server))
    assert cask._run(world, lambda: _pair(world.a, server)) == conn_store.STATUS_NEEDS_RECONNECT
    assert _broken(world) == []


def test_r8_h_a_re_pair_of_a_connected_link_row_writes_one_row(world) -> None:  # noqa: F811
    server = _server()
    provider = mcp.provider_for(server)
    _install(world, world.a, cask.OWEN, [provider])
    cask._run(world, lambda: _pair(world.a, server))
    # The first poll connects the row. The superuser writes it, so no hook runs.
    with world.p.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET status = 'connected' "
                       "WHERE provider = :p AND organization_id = CAST(:o AS uuid)"),
                  {"p": provider, "o": world.a})
    assert _broken(world) == []
    assert cask._run(world, lambda: _pair(world.a, server)) == conn_store.STATUS_NEEDS_RECONNECT
    assert _broken(world) == [(world.a, provider)]


def test_r8_h_a_new_server_saved_disabled_writes_no_row(world) -> None:  # noqa: F811
    server = _server()
    _install(world, world.a, cask.OWEN, [mcp.provider_for(server)])

    async def save() -> bool:
        got = await mcp.save(world.a, name=server, url="https://mcp.example.com/mcp",
                             headers={}, connected_by=cask.BEN, enabled=False)
        return got.enabled
    assert cask._run(world, save) is False
    assert _broken(world) == []


def test_r8_h_a_second_save_of_a_disabled_row_writes_no_row(world) -> None:  # noqa: F811
    server = _server()
    _install(world, world.a, cask.OWEN, [mcp.provider_for(server)])

    async def save(label: str) -> bool:
        got = await mcp.save(world.a, name=server, url="https://mcp.example.com/mcp",
                             headers={}, connected_by=cask.BEN, enabled=False, label=label)
        return got.enabled
    assert cask._run(world, lambda: save("One")) is False
    assert cask._run(world, lambda: save("Two")) is False
    assert _broken(world) == []


def test_r8_h_a_save_that_disables_a_connected_server_writes_one_row(world) -> None:  # noqa: F811
    server = _server()
    provider = mcp.provider_for(server)
    _install(world, world.a, cask.OWEN, [provider])
    _row(world, provider, world.a, app=mcp.OWNING_APP)

    async def save() -> None:
        await mcp.save(world.a, name=server, url="https://mcp.example.com/mcp",
                       headers={}, connected_by=cask.BEN, enabled=False)
    cask._run(world, save)
    assert _broken(world) == [(world.a, provider)]


def test_r8_h_set_status_of_a_connected_row_still_writes_one_row(world) -> None:  # noqa: F811
    name = _name()
    _install(world, world.a, cask.OWEN, [name])
    rid = _row(world, name, world.a)

    async def expire() -> str:
        async with tenant_session(world.a) as db:
            conn = await conn_store.set_status(db, world.a, rid, "needs_reconnect", "expired")
            assert conn is not None
            return conn.status
    assert cask._run(world, expire) == "needs_reconnect"
    assert _broken(world) == [(world.a, name)]
