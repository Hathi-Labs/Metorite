"""The limit of ``data_query``: 60 queries a minute for each member (task 5508).

Spec: ``project-docs/specs/datasets.md`` §11.2 and §12.

``gateway/datasets/query.py`` ``run_query`` spends one count of the one
limiter (``mcp_tools._spend``) before it opens a database session. The
counters live in ``tenant_redis``, in the namespace
``bounds.QUERY_NAMESPACE``. A limiter fault refuses the query (fail closed).

These tests drive the real ``mcp_tools._spend`` against the fake Redis of
``_api_call_fakes``. ``store.query_set`` is a fake, so no database is needed.
``tests/unit/test_data_query_r8.py`` test 8 proves the same limit on a real
database.

| # | Mutation | The test that goes red |
|---|---|---|
| L1 | no ``_spend`` in ``run_query`` | ``test_the_61st_query_of_a_member_is_refused_and_reads_nothing`` |
| L2 | the spend after ``query_set`` | ``test_the_61st_query_of_a_member_is_refused_and_reads_nothing`` |
| L3 | a limiter fault lets the query go | ``test_a_limiter_fault_refuses_the_query_and_reads_nothing`` |
| L4 | the namespace of the fetch or of an API call | ``test_the_query_counts_in_its_own_namespace`` |
| L5 | one counter for the org, none for the member | ``test_another_member_still_queries`` |
| L6 | a refused query (flag off, bad handle, bad query) spends a count | ``test_a_cheap_refusal_spends_no_count`` |
| L7 | the number is not the one of ``bounds.py`` | ``test_the_numbers_live_in_bounds`` |
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings

from gateway.datasets import bounds, store
from gateway.datasets import query as dq
from tests.unit import _api_call_fakes as fakes

_ORG = "11111111-2222-3333-4444-555555555555"
_HANDLE = "dset_" + "ab" * 16


def _caller(email: str = "alice@dq.test") -> Any:
    return SimpleNamespace(organization_id=_ORG, email=email, has_permission=lambda _p: True)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The flag on, the fake Redis behind the limiter, and a store that
    counts each read and answers "not found"."""
    monkeypatch.setattr(get_settings(), "datasets_orgs", _ORG, raising=False)
    raw = fakes.FakeRedis()
    fakes.use_redis(monkeypatch, raw)
    reads: list[str] = []

    async def _query_set(caller: Any, handle: Any, _build: Any, **_k: Any) -> Any:
        reads.append(str(caller.email))
        return None

    monkeypatch.setattr(store, "query_set", _query_set)
    if not store.is_handle(_HANDLE):  # the fixture handle must pass the cheap check
        pytest.fail("the test handle is not a handle")
    return SimpleNamespace(raw=raw, reads=reads)


async def test_the_61st_query_of_a_member_is_refused_and_reads_nothing(world: Any) -> None:
    for _ in range(bounds.QUERY_MEMBER_PER_MINUTE):
        got = await dq.run_query(_caller(), _HANDLE, {})
        assert got.code == "not_found", got
    assert len(world.reads) == bounds.QUERY_MEMBER_PER_MINUTE

    over = await dq.run_query(_caller(), _HANDLE, {})
    assert over.code == "rate_limit" and over.body is None
    assert over.refusal is not None and over.refusal.startswith("Too many dataset queries")
    assert "seconds" in over.refusal
    assert len(world.reads) == bounds.QUERY_MEMBER_PER_MINUTE, "a refused query read the store"


async def test_another_member_still_queries(world: Any) -> None:
    for _ in range(bounds.QUERY_MEMBER_PER_MINUTE):
        await dq.run_query(_caller(), _HANDLE, {})
    assert (await dq.run_query(_caller(), _HANDLE, {})).code == "rate_limit"
    assert (await dq.run_query(_caller("bob@dq.test"), _HANDLE, {})).code == "not_found"
    assert world.reads[-1] == "bob@dq.test"


async def test_the_query_counts_in_its_own_namespace(world: Any) -> None:
    from gateway.connections import mcp_tools
    from gateway.routes import api_connections as routes

    await dq.run_query(_caller(), _HANDLE, {})
    keys = list(world.raw.data)
    mine = [k for k in keys if f":{bounds.QUERY_NAMESPACE}:rate:" in k]
    assert mine, keys
    assert bounds.QUERY_NAMESPACE == "data_query"
    for other in (routes.API_NAMESPACE, routes.FETCH_NAMESPACE, mcp_tools.LIVE_NAMESPACE):
        assert other != bounds.QUERY_NAMESPACE
        assert not [k for k in keys if f":{other}:rate:" in k], other
    # The key holds a hash of the member, never the address (R5).
    assert not [k for k in keys if "alice" in k]
    # The key goes through the tenant prefix of the org.
    assert all(_ORG in k for k in mine), mine


async def test_a_limiter_fault_refuses_the_query_and_reads_nothing(
        world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    fakes.use_redis(monkeypatch, fakes.FakeRedis(down=True))
    got = await dq.run_query(_caller(), _HANDLE, {})
    assert got.code == "limiter_unavailable" and got.body is None
    assert got.refusal == dq.LIMITER_DOWN_TEXT
    assert world.reads == []


async def test_a_cheap_refusal_spends_no_count(
        world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    assert (await dq.run_query(_caller(), "not-a-handle", {})).code == "not_found"
    assert (await dq.run_query(_caller(), _HANDLE, ["not", "a", "query"])).code != "ok"
    assert (await dq.run_query(_caller(""), _HANDLE, {})).code == "not_found"
    monkeypatch.setattr(get_settings(), "datasets_orgs", "", raising=False)
    assert (await dq.run_query(_caller(), _HANDLE, {})).code == "off"
    assert not [k for k in world.raw.data if f":{bounds.QUERY_NAMESPACE}:" in k]
    assert world.reads == []


def test_the_numbers_live_in_bounds() -> None:
    assert bounds.QUERY_MEMBER_PER_MINUTE == 60
    assert bounds.QUERY_ORG_PER_MINUTE >= bounds.QUERY_MEMBER_PER_MINUTE
    assert dq.QUERY_MEMBER_PER_MINUTE is bounds.QUERY_MEMBER_PER_MINUTE
    assert dq.QUERY_NAMESPACE is bounds.QUERY_NAMESPACE
