"""CE-10i-1 (task 5910): the account key of a calendar connection, the EXPAND half (R8).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1a point 5 and the
§10 row CE-10i-1. Decision: D267. Migration 681 adds the generated column
``integration_connections.account_key`` and the unique index
``integration_connections_account_live_idx`` on the old five parts plus the key.
The old index ``integration_connections_one_live_idx`` stays until CE-10i-2
(task 5924) drops it in a later release.

What this proves on a REAL Postgres, as the non-privileged app role (no
superuser, no BYPASSRLS), with two organizations:

* The column is ``provider_meta.account_id`` for a calendar row and '' for
  every other app, and it follows a change of ``provider_meta``.
* R6: the upsert of the code BEFORE 681 (the 5-part ON CONFLICT) still runs on
  the new schema, for a calendar row and for another app.
* The upserts of this release (the 6-part ON CONFLICT) refresh the one row of
  another app, and a second row of another app is still refused.
* While the old index exists, a second calendar row of one member and provider
  is still refused. The feature waits for CE-10i-2.
* The REAL callback writes a consent for ANOTHER account into the row that
  exists, by id. Without that, the 6-part upsert inserts and hits the old index.
* Org A never reads the key of an org B row (RLS).

Run (a private ladder database)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_calendar_account_key_r8.py -q -rs

A skip is not a pass.

**Mutations (R7).** Each turns the named test red.

* M1. ``calendar_connections.finish_consent`` calls ``save_credential`` and not
  ``save_credential_by_id`` for a row that exists ->
  ``test_r8_the_callback_writes_another_account_into_the_row_by_id`` (23505).
* M2. One ON CONFLICT of ``store.py`` names the 5 parts again ->
  ``test_the_store_upserts_name_the_six_part_key``.
* M3. 681 drops the old index ->
  ``test_r8_the_upsert_of_the_old_code_still_runs_on_the_new_schema``.
* M4. The CASE of 681 gives the key to every app ->
  ``test_r8_the_key_is_the_account_for_calendar_and_empty_for_other_apps``.
"""

# ruff: noqa: F811  (the pytest fixtures are imported, as in the sibling suites)
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit.test_calendar_sync_read import (  # noqa: F401
    _DB_GATE,
    ANA,
    ZED,
    _connect,
    _meta,
    _scope,
    _user,
    answer,
    app_engine,
    fixture,
    promoted,
    world,
)

_STORE = (Path(__file__).resolve().parents[2] / "apps" / "services" / "gateway"
          / "gateway" / "connections" / "store.py")
_OLD_TARGET = ("ON CONFLICT (organization_id, provider, owning_app, scope_kind, "
               "(COALESCE(member_email, '')))")


def _old_upsert() -> str:
    """The upsert of the code before 681: today's statement with the 5-part target."""
    from gateway.connections import store

    new = store._UPSERT_SQL
    old = new.replace("(COALESCE(member_email, '')), account_key)",
                      "(COALESCE(member_email, '')))")
    assert old != new and _OLD_TARGET in old
    return old


def _app(w: Any, org: str, sql: str, params: dict[str, Any]) -> Any:
    """Run *sql* as the non-privileged app role, bound to *org*, and commit."""
    with w.eng.begin() as c:
        role = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).one()
        assert not role[0] and not role[1], "the app role must not bypass RLS"
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        return c.execute(text(sql), params).fetchall()


def _params(org: str, *, provider: str, app: str, member: str | None,
            meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "org": org, "provider": provider, "owning_app": app,
        "scope_kind": "member" if member else "org", "member_email": member,
        "provider_meta": json.dumps(meta), "blob": "sealed-test-blob",
        "scopes": ["s"], "connected_by": "r8@test",
    }


def _keys(w: Any, org: str, provider: str, app: str) -> list[tuple[str, str]]:
    with w.p.admin_engine.connect() as c:
        return [(r.id, r.account_key) for r in c.execute(text(
            "SELECT id::text AS id, account_key FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p "
            "AND owning_app = :a ORDER BY created_at"), {"o": org, "p": provider, "a": app})]


@pytest.fixture
def clean(world, app_engine):
    """The app-role engine on *world*. Drop the rows of the test providers of
    other apps, before and after."""
    world.eng = app_engine
    def drop() -> None:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM integration_connections WHERE provider LIKE 'r8-ce10i-%'"))
    drop()
    yield world
    drop()


# ══ Hermetic ════════════════════════════════════════════════════════════════


def test_the_store_upserts_name_the_six_part_key() -> None:
    """M2. Every ON CONFLICT on this table in store.py names ``account_key``.
    CE-10i-2 drops the 5-part index while this release still runs, so a 5-part
    target left here would then fail for every app."""
    src = _STORE.read_text(encoding="utf-8")
    targets = re.findall(r'ON CONFLICT \(organization_id, provider, owning_app, scope_kind, "\s*'
                         r'"\(COALESCE\(member_email, \'\'\)\)([^"]*)', src)
    assert len(targets) == 3, targets
    assert all(t.startswith(", account_key)") for t in targets), targets


def test_the_migration_keeps_the_old_index() -> None:
    """M3. 681 adds the new index and never drops the old one (R6)."""
    mig = Path(__file__).resolve().parents[2] / "infra" / "postgres"
    found = [p for p in mig.glob("*.sql") if "integration_connections_account_live_idx"
             in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    body = found[0].read_text(encoding="utf-8")
    sql = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("--"))
    assert "DROP INDEX" not in sql.upper()
    assert "GENERATED ALWAYS" in sql and "owning_app = 'calendar'" in sql


# ══ R8: a real database ═════════════════════════════════════════════════════


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_key_is_the_account_for_calendar_and_empty_for_other_apps(clean) -> None:
    w = clean
    cid = await _connect(w, ANA)
    assert _keys(w, w.org, "google_calendar", "calendar") == [(cid, ANA)]
    # Another app with an account_id in its meta still gets ''.
    _app(w, w.org, _old_upsert(), _params(w.org, provider="r8-ce10i-crm", app="crm",
                                           member=None, meta={"account_id": "x-1"}))
    assert [k for _, k in _keys(w, w.org, "r8-ce10i-crm", "crm")] == [""]
    # The key follows provider_meta: it is generated, so it cannot drift.
    with w.eng.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": w.org})
        c.execute(text("UPDATE integration_connections SET provider_meta = provider_meta "
                       "|| '{\"account_id\": \"other-id\"}'::jsonb WHERE id = CAST(:i AS uuid)"),
                  {"i": cid})
    assert _keys(w, w.org, "google_calendar", "calendar") == [(cid, "other-id")]


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_upsert_of_the_old_code_still_runs_on_the_new_schema(clean) -> None:
    """R6, M3. The statement of the code before 681 finds its arbiter, for a
    calendar row (a reconnect) and for another app (insert, then update)."""
    w = clean
    cid = await _connect(w, ANA)
    old = _old_upsert()
    rows = _app(w, w.org, old, _params(w.org, provider="google_calendar", app="calendar",
                                       member=ANA, meta={"account_id": "switched"}))
    assert [r.id for r in rows] == [cid] or [str(r.id) for r in rows] == [cid]
    assert _keys(w, w.org, "google_calendar", "calendar") == [(cid, "switched")]
    for n in (1, 2):
        _app(w, w.org, old, _params(w.org, provider="r8-ce10i-mcp", app="console",
                                    member=None, meta={"n": n}))
    assert len(_keys(w, w.org, "r8-ce10i-mcp", "console")) == 1


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_new_upsert_keeps_one_row_for_another_app(clean) -> None:
    from gateway.connections import store

    w = clean
    for n in (1, 2):
        _app(w, w.org, store._UPSERT_SQL, _params(w.org, provider="r8-ce10i-crm", app="crm",
                                                  member=None, meta={"account_id": f"a{n}"}))
    assert len(_keys(w, w.org, "r8-ce10i-crm", "crm")) == 1
    # A plain second INSERT of the same app is refused.
    with pytest.raises(IntegrityError):
        _app(w, w.org, store._UPSERT_SQL.split(" ON CONFLICT")[0],
             _params(w.org, provider="r8-ce10i-crm", app="crm", member=None, meta={}))


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_a_second_calendar_row_waits_for_the_contract(clean) -> None:
    """While the old index exists, one member has one row for each provider.
    CE-10i-2 drops that index, and this test then changes."""
    from gateway.connections import store

    w = clean
    await _connect(w, ANA)
    with pytest.raises(IntegrityError) as err:
        _app(w, w.org, store._UPSERT_SQL, _params(
            w.org, provider="google_calendar", app="calendar", member=ANA,
            meta={"account_id": "second@example.test"}))
    assert "integration_connections_one_live_idx" in str(err.value)
    assert len(_keys(w, w.org, "google_calendar", "calendar")) == 1


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_the_callback_writes_another_account_into_the_row_by_id(clean) -> None:
    """M1. The row holds the account ``ana@cal-sync.test``. The consent comes
    back for ``ana@example.test`` (the recorded token). The callback keeps ONE
    row, with the same id, and the key of the new account."""
    from urllib.parse import parse_qs, urlsplit

    from gateway.routes.tasks import calendar_connections as cal

    from tests.unit.test_calendar_push_tasks import _call

    w = clean
    cid = await _connect(w, ANA)
    async with _scope(w) as _:
        url = (await _call(w, "POST", "/tasks/calendar/connections/google/connect", ANA)).json()["url"]
        state = parse_qs(urlsplit(url).query)["state"][0]
        w.http.on("POST", "/token", answer(fixture("google_token.json")))
        done = await cal.finish_consent(_user(w, ANA), "google", "c", state, None,
                                        base="https://app.test")
    assert done.status_code == 302, done.headers
    assert "calendar_connected=google" in done.headers["location"]
    meta = _meta(w, cid)
    assert meta.status == "connected"
    assert meta.provider_meta["account_email"] == "ana@example.test"
    keys = _keys(w, w.org, "google_calendar", "calendar")
    assert [k[0] for k in keys] == [cid]
    assert keys[0][1] == meta.provider_meta["account_id"] != ANA


@pytest.mark.asyncio
@_DB_GATE
async def test_r8_org_a_reads_no_key_of_org_b(clean) -> None:
    w = clean
    await _connect(w, ANA)  # org B
    await _connect(w, ZED, w.other)  # org A
    seen = _app(w, w.other, "SELECT member_email, account_key FROM integration_connections "
                            "WHERE owning_app = 'calendar' AND member_email = ANY(:m)",
                {"m": [ANA, ZED]})
    assert [(r.member_email, r.account_key) for r in seen] == [(ZED, ZED)]
