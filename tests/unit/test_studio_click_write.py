"""STU-L1e (task 6191) — the key and the cap of a click write, with no database.

Spec: ``project-docs/specs/ai_studio_rows/L1.md``, section L1e, decision D5.
Code: ``apps/services/gateway/gateway/routes/studio/click_write.py``.

The R8 twin, on a real database, is the L1e part of
``tests/unit/test_studio_code_screen_r8.py``: the door writes one row for a
click, refuses a repeated key, and keeps the 404 and ``read_only``.

Mutations run on 2026-12-12, each one turned a named case red:

* ``EXECUTORS`` holds the delete -> ``test_a_click_opens_only_a_direct_create_or_update``.
* ``admit`` claims the slot with no ``nx`` -> ``test_a_repeated_key_is_refused_and_a_new_key_passes``.
* ``admit`` drops the refusal of the cap -> ``test_the_cap_of_the_member_refuses_with_a_wait``.
* ``admit`` answers None on an outage of the slot -> ``test_an_outage_fails_closed``.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from acb_common import door_limiter, get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from fastapi import HTTPException
from gateway.routes.studio import click_write
from redis.exceptions import ConnectionError as RedisConnectionError

from tests.unit._door_clock import hold_door_clock

ORG_A = "org-a"
ORG_B = "org-b"
ANA = "ana@alpha.example"
BEN = "ben@alpha.example"


class _Raw:
    """An in-memory Redis with the calls that the cap and the slot make. It
    keeps each raw key, so a test reads the prefix of the wrapper."""

    def __init__(self, fail: bool = False) -> None:
        self.data: dict[str, Any] = {}
        self.fail = fail

    def pipeline(self, transaction: bool = False) -> Any:
        owner = self

        class _P:
            def __init__(self) -> None:
                self.ops: list[tuple[str, str]] = []

            def incr(self, k: str, amount: int = 1) -> Any:
                self.ops.append(("incr", k))
                return self

            def expireat(self, k: str, when: int) -> Any:
                self.ops.append(("end", k))
                return self

            async def execute(self) -> list[Any]:
                if owner.fail:
                    raise RedisConnectionError("down")
                out: list[Any] = []
                for op, k in self.ops:
                    if op == "incr":
                        owner.data[k] = int(owner.data.get(k, 0)) + 1
                        out.append(owner.data[k])
                    else:
                        out.append(True)
                return out

        return _P()

    async def set(self, k: str, v: Any, nx: bool = False, ex: int | None = None) -> Any:
        if self.fail:
            raise RedisConnectionError("down")
        if nx and k in self.data:
            return None
        self.data[k] = v
        return True

    async def delete(self, *keys: str) -> int:
        if self.fail:
            raise RedisConnectionError("down")
        return sum(1 for k in keys if self.data.pop(k, None) is not None)


@pytest.fixture
def raw(monkeypatch: pytest.MonkeyPatch) -> _Raw:
    store = _Raw()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(store))
    return store


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


class _Q:
    def __init__(self, **query: str) -> None:
        self.query_params = query


def test_the_key_is_one_canonical_uuid_from_the_query() -> None:
    key = str(uuid.uuid4())
    assert click_write.key_of(_Q()) is None
    assert click_write.key_of(_Q(click=key)) == key
    for bad in ("", "1", key.upper(), " " + key, key + "x", "{" + key + "}", "click"):
        with pytest.raises(HTTPException) as caught:
            click_write.key_of(_Q(click=bad))
        assert caught.value.status_code == 422
        assert caught.value.detail["code"] == click_write.BAD_CLICK


def test_a_click_opens_only_a_direct_create_or_update(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "studio_screen_click_writes_orgs", ORG_A, raising=False)
    open_ = dict(direct=True, preview=False, organization_id=ORG_A)
    assert click_write.refusal("object", "create", **open_) is False
    assert click_write.refusal("object", "update", **open_) is False
    for source, op in (("object", "delete"), ("object", "render"), ("object", "list"),
                       ("logic", "post"), ("manifest", None), ("mcp", "tool"), ("tasks", "create")):
        assert click_write.refusal(source, op, **open_) is True, (source, op)
    assert click_write.refusal("object", "create", direct=False, preview=False, organization_id=ORG_A)
    assert click_write.refusal("object", "create", direct=True, preview=True, organization_id=ORG_A)
    assert click_write.refusal("object", "create", direct=True, preview=False, organization_id=ORG_B)
    assert click_write.refusal("object", "create", direct=True, preview=False, organization_id=None)
    monkeypatch.setattr(get_settings(), "studio_orgs", "", raising=False)
    assert click_write.refusal("object", "create", **open_), "the flag also needs STUDIO_ORGS"


def test_a_repeated_key_is_refused_and_a_new_key_passes(raw: _Raw) -> None:
    key, other = str(uuid.uuid4()), str(uuid.uuid4())
    assert _run(click_write.admit(ORG_A, ANA, key)) == click_write.Admit(None)
    assert _run(click_write.admit(ORG_A, ANA, key)) == click_write.Admit(click_write.REPEATED)
    assert _run(click_write.admit(ORG_A, ANA, other)) == click_write.Admit(None)
    # The slot is the member's and the org's: the same key of another member or org passes.
    assert _run(click_write.admit(ORG_A, BEN, key)) == click_write.Admit(None)
    assert _run(click_write.admit(ORG_B, ANA, key)) == click_write.Admit(None)


def test_each_key_is_prefixed_and_holds_no_address(raw: _Raw) -> None:
    key = str(uuid.uuid4())
    _run(click_write.admit(ORG_A, ANA, key))
    _run(click_write.admit(ORG_B, ANA, key))
    assert raw.data, "the cap and the slot wrote keys"
    for k in raw.data:
        assert k.startswith((f"cc:{ORG_A}:", f"cc:{ORG_B}:")), k
        assert ANA not in k and key not in k, k
    slots = [k for k in raw.data if k.startswith(f"cc:{ORG_A}:{click_write.NAMESPACE}:")]
    caps = [k for k in raw.data if k.startswith(f"cc:{ORG_A}:{door_limiter.NAMESPACE}:{click_write.DOOR_ID}:")]
    assert len(slots) == 1 and len(caps) == len(click_write.WINDOWS)


def test_release_gives_the_key_back(raw: _Raw) -> None:
    key = str(uuid.uuid4())
    assert _run(click_write.admit(ORG_A, ANA, key)).code is None
    _run(click_write.release(ORG_A, ANA, key))
    assert _run(click_write.admit(ORG_A, ANA, key)).code is None


def test_the_cap_of_the_member_refuses_with_a_wait(raw: _Raw, monkeypatch: pytest.MonkeyPatch) -> None:
    hold_door_clock(monkeypatch)
    monkeypatch.setattr(click_write, "WINDOWS", (door_limiter.Window("minute", 60, 2),))
    codes = [_run(click_write.admit(ORG_A, ANA, str(uuid.uuid4()))) for _ in range(3)]
    assert [c.code for c in codes] == [None, None, click_write.CAPPED]
    assert 1 <= codes[2].retry_after <= 60
    # The cap is the member's: another member of the org still writes.
    assert _run(click_write.admit(ORG_A, BEN, str(uuid.uuid4()))).code is None


def test_the_default_cap_is_named() -> None:
    assert [(w.name, w.seconds, w.limit) for w in click_write.WINDOWS] == [
        ("minute", 60, 30), ("day", 86_400, 2_000)]
    assert click_write.KEY_TTL_S == 24 * 60 * 60


def test_an_outage_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    down = _Raw(fail=True)
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(down))
    assert _run(click_write.admit(ORG_A, ANA, str(uuid.uuid4()))) == click_write.Admit("busy")
    # A release in an outage logs and never raises.
    _run(click_write.release(ORG_A, ANA, str(uuid.uuid4())))

    class _SlotDown(_Raw):
        async def set(self, k: str, v: Any, nx: bool = False, ex: int | None = None) -> Any:
            raise RedisConnectionError("down")

    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(_SlotDown()))
    assert _run(click_write.admit(ORG_A, ANA, str(uuid.uuid4()))) == click_write.Admit("busy")


def test_the_second_check_refuses_a_click_that_now_names_a_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review P2 of 2026-12-12. The first check named ``object:visit.create``. The owner
    published a version that names ``object:visit.delete`` before the second check. The
    click call must get ``approval_required`` and run no write."""
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from gateway.routes.studio import invoke

    ran: list[str] = []

    @asynccontextmanager
    async def _session() -> Any:
        yield object()

    async def _check(*_a: Any, **_k: Any) -> Any:
        return object(), SimpleNamespace(source="object", op="delete")

    async def _read(_request: Any) -> bytes:
        return b"{}"

    async def _write(*_a: Any, **_k: Any) -> None:
        ran.append("write")

    monkeypatch.setattr(invoke, "_tenant_session", _session)
    monkeypatch.setattr(invoke, "_check", _check)
    monkeypatch.setattr(invoke, "_read_body", _read)
    monkeypatch.setattr(invoke, "_run_object_write", _write)
    out = invoke._Outcome(action="add")
    out.click = True
    user = SimpleNamespace(email=ANA, organization_id=ORG_A, has_permission=lambda *_: True)
    _run(invoke._run_executor(object(), user, "app", "add", out, True, False, "direct", None, False))
    assert out.refusal == invoke.APPROVAL_REQUIRED
    assert ran == []
