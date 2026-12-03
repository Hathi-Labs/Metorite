"""``ProviderKeyStore.provider_key`` on real SQL (task 4382, H-43b, R8).

Spec: ``project-docs/work_plan.md`` §3 D58.2, and
``project-docs/specs/customer_console.md`` §6B.6.

``provider_key`` picks the key of ONE direct model call. With BYOK on, the
stored key of the organization wins, else the platform env key. With BYOK
off, it is always the platform key, and no row is read. Task 625 shipped it
with only a hermetic fake under it, and a fake agrees with whatever SQL it
gets (R8). This file runs the module's own SQL on the schema that the
migration ladder makes. Only ``_execute``'s connection changes: it uses the
test's own transaction, which rolls back after each test.

What it holds:

* BYOK on: org A gets KEY-A, org B gets KEY-B, and an org with no row gets
  the platform key.
* BYOK off: every org gets the platform key, and no statement runs.
* The miss cache (task 4382): a second miss runs no statement, a miss of one
  org never answers for another, and a ``put`` after a miss is seen at once.
* No bound tenant with three orgs: the platform key, and the fail-closed
  "no sole org" answer is kept, so the next call runs no statement.

Run::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5434/<clone>
    uv run pytest tests/unit/test_provider_key_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import apply_ladder

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT
    if _SNAPSHOT is not None
    else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass. ⚠️ Do NOT export it as DATABASE_URL — "
        "see tests/conftest.py."
    ),
)

_PROVIDER = "deepseek"
_ENV = "DEEPSEEK_API_KEY"
_KEY_A = "sk-test-r8-org-a-0001"
_KEY_B = "sk-test-r8-org-b-0002"
_PLATFORM = "sk-test-r8-platform-0003"


@pytest.fixture(scope="module")
def replayed():
    engine = create_engine(_URL, future=True)
    with engine.begin() as connection:
        apply_ladder(connection)
    yield engine
    engine.dispose()


@pytest.fixture
def conn(replayed):
    """One rolled-back transaction per test. No write outlives a test."""
    with replayed.connect() as connection:
        trans = connection.begin()
        try:
            yield connection
        finally:
            trans.rollback()


def _set_byok(monkeypatch: pytest.MonkeyPatch, on: bool) -> None:
    from acb_common.settings import get_settings

    monkeypatch.setenv("BYOK_ENABLED", "true" if on else "false")
    get_settings.cache_clear()


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch):
    """The master key, and the operator's platform key for the provider."""
    from acb_common.settings import get_settings

    monkeypatch.setenv("ACB_MASTER_KEY", "test-master-key-for-h43b")
    monkeypatch.setenv(_ENV, _PLATFORM)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class _CountingStore:
    """A real ``ProviderKeyStore`` whose ``_execute`` uses the test connection.

    The SQL is the module's own, byte for byte. ``statements`` counts each one
    that reaches Postgres, so a test can prove that a cached answer ran none.
    """

    def __new__(cls, connection: Any):
        from acb_llm.key_store import ProviderKeyStore

        store = ProviderKeyStore()
        store.statements = 0  # type: ignore[attr-defined]

        async def _execute(sql: str, **params: Any) -> list[dict[str, Any]]:
            store.statements += 1  # type: ignore[attr-defined]
            result = connection.execute(text(sql), params)
            if not result.returns_rows:
                return []
            return [dict(row) for row in result.mappings()]

        store._execute = _execute  # type: ignore[method-assign]
        return store


def _provision(connection: Any, slug: str, name: str) -> str:
    return str(
        connection.execute(
            text("SELECT provision_organization(:slug, :name, NULL)"),
            {"slug": slug, "name": name},
        ).scalar_one()
    )


def _three_orgs(conn: Any) -> tuple[str, str, str]:
    """Orgs A and B, and C with no row. The ladder's ``default`` org exists too."""
    return (
        _provision(conn, "h43b-alpha", "Alpha"),
        _provision(conn, "h43b-beta", "Beta"),
        _provision(conn, "h43b-gamma", "Gamma"),
    )


def _write_keys(conn: Any, org_a: str, org_b: str) -> None:
    """Rows for A and B, through the store's own write path, on a fresh store."""
    writer = _CountingStore(conn)

    async def _put() -> None:
        await writer.put(_PROVIDER, _KEY_A, organization_id=org_a)
        await writer.put(_PROVIDER, _KEY_B, organization_id=org_b)

    asyncio.run(_put())


@_DB_GATE
class TestProviderKeyOnRealSql:
    def test_byok_on_each_org_gets_its_own_key_else_the_platform_key(
        self, conn, env, monkeypatch,
    ) -> None:
        _set_byok(monkeypatch, True)
        org_a, org_b, org_c = _three_orgs(conn)
        _write_keys(conn, org_a, org_b)
        store = _CountingStore(conn)  # a cold cache: each answer reads SQL

        async def _drive() -> list[str]:
            return [
                await store.provider_key(_PROVIDER, organization_id=org)
                for org in (org_a, org_b, org_c, org_a)
            ]

        assert asyncio.run(_drive()) == [_KEY_A, _KEY_B, _PLATFORM, _KEY_A]

    def test_byok_off_every_org_gets_the_platform_key_and_reads_no_row(
        self, conn, env, monkeypatch,
    ) -> None:
        _set_byok(monkeypatch, False)
        org_a, org_b, org_c = _three_orgs(conn)
        _write_keys(conn, org_a, org_b)
        store = _CountingStore(conn)

        async def _drive() -> list[str]:
            return [
                await store.provider_key(_PROVIDER, organization_id=org)
                for org in (org_a, org_b, org_c, None)
            ]

        assert asyncio.run(_drive()) == [_PLATFORM] * 4
        assert store.statements == 0, "BYOK off read the store"

    def test_a_second_miss_runs_no_statement(self, conn, env, monkeypatch) -> None:
        _set_byok(monkeypatch, True)
        _, _, org_c = _three_orgs(conn)
        store = _CountingStore(conn)

        async def _drive() -> tuple[str, int, str, int]:
            first = await store.provider_key(_PROVIDER, organization_id=org_c)
            after_first = store.statements
            second = await store.provider_key(_PROVIDER, organization_id=org_c)
            return first, after_first, second, store.statements

        first, after_first, second, after_second = asyncio.run(_drive())
        assert (first, second) == (_PLATFORM, _PLATFORM)
        assert after_first == 1
        assert after_second == 1, "the second miss read the store again"

    def test_a_miss_of_one_org_never_answers_for_another(
        self, conn, env, monkeypatch,
    ) -> None:
        _set_byok(monkeypatch, True)
        org_a, org_b, _ = _three_orgs(conn)
        _write_keys(conn, org_a, org_b)
        conn.execute(
            text("DELETE FROM provider_keys WHERE organization_id = :o AND provider = :p"),
            {"o": org_a, "p": _PROVIDER},
        )
        store = _CountingStore(conn)

        async def _drive() -> list[str]:
            return [
                await store.provider_key(_PROVIDER, organization_id=org_a),
                await store.provider_key(_PROVIDER, organization_id=org_b),
            ]

        assert asyncio.run(_drive()) == [_PLATFORM, _KEY_B]

    def test_a_put_after_a_miss_is_seen_at_once(self, conn, env, monkeypatch) -> None:
        _set_byok(monkeypatch, True)
        _, _, org_c = _three_orgs(conn)
        store = _CountingStore(conn)

        async def _drive() -> list[str]:
            before = await store.provider_key(_PROVIDER, organization_id=org_c)
            await store.put(_PROVIDER, "sk-test-r8-org-c-0004", organization_id=org_c)
            after = await store.provider_key(_PROVIDER, organization_id=org_c)
            return [before, after]

        assert asyncio.run(_drive()) == [_PLATFORM, "sk-test-r8-org-c-0004"]
        row = conn.execute(
            text("SELECT count(*) FROM provider_keys WHERE organization_id = :o AND provider = :p"),
            {"o": org_c, "p": _PROVIDER},
        ).scalar_one()
        assert row == 1, "the put did not reach the table"

    def test_no_tenant_with_three_orgs_sends_the_platform_key(
        self, conn, env, monkeypatch,
    ) -> None:
        _set_byok(monkeypatch, True)
        org_a, org_b, _ = _three_orgs(conn)
        _write_keys(conn, org_a, org_b)
        store = _CountingStore(conn)

        async def _drive() -> tuple[str, int, str, int]:
            first = await store.provider_key(_PROVIDER, organization_id=None)
            after_first = store.statements
            second = await store.provider_key(_PROVIDER, organization_id=None)
            return first, after_first, second, store.statements

        first, after_first, second, after_second = asyncio.run(_drive())
        assert (first, second) == (_PLATFORM, _PLATFORM)
        assert after_first == 1, "the sole-org question ran more than once"
        assert after_second == 1, "the fail-closed answer was not kept"


def test_this_suite_is_named_in_the_r8_guard() -> None:
    """A suite that CI never arms would skip in every run, unseen."""
    assert "tests/unit/test_provider_key_r8.py" in r8_lists.must_run()
    assert "TENANT_LADDER_DATABASE_URL unset" in r8_lists.disarmed()
