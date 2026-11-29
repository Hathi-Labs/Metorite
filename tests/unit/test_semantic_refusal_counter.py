"""One line and one daily count for each refused query (WS-SEM SEM-4, task 3734).

Spec: ``project-docs/specs/semantic_model.md`` §6.5 and §10.2 row SEM-4.
Database-free. The real tenant Redis wrapper runs over a fake raw client, so
each key carries its tenant prefix.

1. One refusal writes the ``semantic.refusal`` line with the org, the source,
   the code and the entity key, and no value of the query.
2. It adds one to the field ``<source>:<code>`` of the hash of the UTC day,
   with a life of 8 days.
3. Two orgs count in two keys.
4. An entity that is no entity key, and a code that is no code, read as
   ``unknown`` and ``invalid``.
5. A Redis fault or a stall never changes the refusal, and a stall costs at
   most a second. With no org, nothing is written.
6. The aggregate route counts a 422 and a 404, and no other status.

Non-vacuity (each mutation was run once, and the named test went red):

* log the raw entity: ``test_a_caller_text_never_reaches_the_line`` fails;
* drop ``expire``: ``test_one_refusal_counts_once_for_eight_days`` fails;
* let a Redis fault raise: ``test_a_redis_fault_keeps_the_refusal`` fails;
* await the count with no limit: ``test_a_stalled_redis_costs_a_second`` fails.
"""

from __future__ import annotations

import ast
import asyncio
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import tool_refusals
from acb_common.tool_refusals import (
    SEMANTIC_REFUSAL_TTL_S,
    SEMANTIC_REFUSALS,
    record_semantic_refusal,
)
from fastapi import HTTPException

ORG_A = "11111111-1111-1111-1111-111111111111"
ORG_B = "22222222-2222-2222-2222-222222222222"
_AGGREGATE = (Path(__file__).resolve().parents[2]
              / "apps/services/gateway/gateway/routes/crm/aggregate.py")


class _Raw:
    """``hincrby`` and ``expire`` on raw names, as Redis does them."""

    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, int]] = {}
        self.ttls: dict[str, int] = {}
        self.fail: BaseException | None = None
        self.stall = False

    async def hincrby(self, name: str, field: str, amount: int = 1) -> int:
        if self.stall:
            await asyncio.sleep(30)
        if self.fail is not None:
            raise self.fail
        fields = self.hashes.setdefault(name, {})
        fields[field] = fields.get(field, 0) + amount
        return fields[field]

    async def expire(self, name: str, seconds: int) -> bool:
        self.ttls[name] = int(seconds)
        return True


class _Lines:
    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    def info(self, event: str, **fields: Any) -> None:
        self.lines.append((event, fields))

    warning = info


@pytest.fixture()
def seam(monkeypatch: pytest.MonkeyPatch) -> tuple[_Raw, _Lines]:
    from acb_common import tenant_redis

    raw, lines = _Raw(), _Lines()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis",
                        lambda **_kw: tenant_redis.TenantRedis(raw))
    monkeypatch.setattr(tool_refusals, "_log", lines)
    return raw, lines


def _day_keys(raw: _Raw, org: str) -> list[str]:
    day = datetime.now(UTC).strftime("%Y%m%d")
    return [k for k in raw.hashes if org in k and SEMANTIC_REFUSALS in k and k.endswith(day)]


async def test_one_refusal_counts_once_for_eight_days(seam: tuple) -> None:
    raw, lines = seam
    await record_semantic_refusal(ORG_A, "crm", "unknown_field", "module:Invoices")
    await record_semantic_refusal(ORG_A, "crm", "unknown_field", "module:Invoices")
    await record_semantic_refusal(ORG_A, "crm", "unfit_field", "deals")
    (name,) = _day_keys(raw, ORG_A)
    assert raw.hashes[name] == {"crm:unknown_field": 2, "crm:unfit_field": 1}
    assert raw.ttls[name] == SEMANTIC_REFUSAL_TTL_S == 8 * 24 * 3600
    assert lines.lines[0] == ("semantic.refusal", {
        "organization_id": ORG_A, "source": "crm", "code": "unknown_field",
        "entity": "module:Invoices"})


async def test_each_org_counts_in_its_own_key(seam: tuple) -> None:
    raw, _lines = seam
    await record_semantic_refusal(ORG_A, "crm", "unknown_field", "deals")
    await record_semantic_refusal(ORG_B, "crm", "unknown_field", "deals")
    (a,), (b,) = _day_keys(raw, ORG_A), _day_keys(raw, ORG_B)
    assert a != b and raw.hashes[a] == raw.hashes[b] == {"crm:unknown_field": 1}


@pytest.mark.parametrize("entity", [
    "module:Acme Corp", "Ravi Kumar", "module:x@y.test", "module:" + "a" * 200, "", "1deals",
])
async def test_a_caller_text_never_reaches_the_line(seam: tuple, entity: str) -> None:
    raw, lines = seam
    await record_semantic_refusal(ORG_A, "crm", "Secret Value 42", entity)
    (name,) = _day_keys(raw, ORG_A)
    assert raw.hashes[name] == {"crm:invalid": 1}
    assert lines.lines[0][1]["entity"] == "unknown"
    assert "Secret" not in str(lines.lines) and (not entity or entity not in str(lines.lines))


async def test_a_redis_fault_keeps_the_refusal(seam: tuple) -> None:
    raw, lines = seam
    raw.fail = RuntimeError("redis down")
    await record_semantic_refusal(ORG_A, "crm", "unknown_field", "deals")
    assert [event for event, _f in lines.lines] == [
        "semantic.refusal", "semantic.refusal_count_failed"]


async def test_a_stalled_redis_costs_a_second(seam: tuple) -> None:
    raw, lines = seam
    raw.stall = True
    started = time.monotonic()
    await asyncio.wait_for(
        record_semantic_refusal(ORG_A, "crm", "unknown_field", "deals"), 10)
    assert time.monotonic() - started < 5
    assert lines.lines[-1][0] == "semantic.refusal_count_failed"


async def test_no_org_writes_nothing(seam: tuple) -> None:
    raw, lines = seam
    await record_semantic_refusal(None, "crm", "unknown_field", "deals")
    assert raw.hashes == {} and lines.lines == []


# ── The route ───────────────────────────────────────────────────────────────


@pytest.fixture()
def counted(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    from gateway.routes.crm import aggregate

    seen: list[tuple] = []

    async def record(*args: Any) -> None:
        seen.append(args)

    monkeypatch.setattr(aggregate, "record_semantic_refusal", record)
    monkeypatch.setattr(aggregate, "current_tenant", lambda: ORG_A)
    return seen


@pytest.mark.parametrize(("exc", "expected"), [
    (HTTPException(422, {"code": "unknown_field", "message": "m"}),
     (ORG_A, "crm", "unknown_field", "module:Invoices")),
    (HTTPException(422, "plain words"), (ORG_A, "crm", "invalid", "module:Invoices")),
    (HTTPException(404, "Module not found"),
     (ORG_A, "crm", "not_found", "module:Invoices")),
])
async def test_the_route_counts_a_refusal(
    counted: list, exc: HTTPException, expected: tuple,
) -> None:
    from gateway.routes.crm.aggregate import _count_refusal

    await _count_refusal("module:Invoices", exc)
    assert counted == [expected]


async def test_an_entity_that_names_nothing_reads_as_unknown(counted: list) -> None:
    from gateway.routes.crm.aggregate import _count_refusal

    await _count_refusal("", HTTPException(404, "Module not found"))
    assert counted == [(ORG_A, "crm", "not_found", "unknown")]


@pytest.mark.parametrize("status", [401, 403, 409, 500, 503])
async def test_another_status_is_not_a_refused_query(counted: list, status: int) -> None:
    from gateway.routes.crm.aggregate import _count_refusal

    await _count_refusal("deals", HTTPException(status, "m"))
    assert counted == []


def test_the_tool_reads_as_many_characters_as_the_hint_assumes() -> None:
    from acb_skills import crm_tools
    from gateway.routes.crm import field_sql

    assert field_sql.DETAIL_READ_MAX == crm_tools.CRM_DETAIL_MAX


def test_the_route_calls_the_count() -> None:
    """The route body catches each refusal, counts it and raises it again."""
    tree = ast.parse(_AGGREGATE.read_text(encoding="utf-8"))
    route = next(n for n in ast.walk(tree)
                 if isinstance(n, ast.AsyncFunctionDef) and n.name == "aggregate")
    handlers = [h for n in ast.walk(route) if isinstance(n, ast.Try) for h in n.handlers]
    assert len(handlers) == 1
    calls = {n.func.id for n in ast.walk(handlers[0])
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "_count_refusal" in calls
    assert any(isinstance(n, ast.Raise) and n.exc is None for n in ast.walk(handlers[0]))
