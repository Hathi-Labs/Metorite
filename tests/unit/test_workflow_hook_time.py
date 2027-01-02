"""The time of a signed workflow webhook (task 7556, `workflows_app.md` §3.3b).

A signature over the body alone is good for ever. With ``X-CC-Timestamp`` the
signature covers the time, and it works once. The older format stays, because
senders use it today. The reads of the workflow are fakes here. The door with a
real database is in ``test_workflows_triggers_r8.py``.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import tenant_redis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.workflows import hooks

from tests.unit.test_webhook_run_org import ORG, SECRET, Store

BODY = b'{"lead": 1}'


def _sign(signed: bytes) -> str:
    return hmac.new(SECRET.encode(), signed, hashlib.sha256).hexdigest()


@pytest.fixture
def door(monkeypatch):
    """Send one request to a hook, and give back the answer. ``door.runs`` holds the runs."""
    store, runs = Store(), []
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda: store)
    config: dict[str, Any] = {"secret": SECRET}

    async def orgs() -> list[str]:
        return [ORG]

    async def read(_org: str, token: str) -> Any:
        row = SimpleNamespace(id=f"flow-{token}", name="Flow", status="published",
                              latest_version=1, variables={}, organization_id=ORG)
        return row, SimpleNamespace(config=config), {"nodes": []}, None

    async def paused(*_: Any) -> None:
        if door.paused:
            raise hooks.HTTPException(status_code=409, detail="paused")

    async def start(**kw: Any) -> str:
        runs.append(kw)
        return f"run-{len(runs)}"

    monkeypatch.setattr(hooks, "_organization_ids", orgs)
    monkeypatch.setattr(hooks.unattended, "org_allowed", lambda _org: True)
    monkeypatch.setattr(hooks, "_read_hook", read)
    monkeypatch.setattr(hooks, "_member_blind_write_nodes", lambda _g: [])
    monkeypatch.setattr(hooks, "_refuse_paused", paused)
    monkeypatch.setattr(hooks, "start_run", start)
    hooks._RATE.clear()
    app = FastAPI()
    app.include_router(hooks.router)
    app.dependency_overrides = {d.dependency: lambda: None for d in hooks.router.dependencies}

    def send(code: int, *, body: bytes = BODY, sent: int | str | None = None,
             signature: str | None = None, token: str = "a", **headers: str) -> Any:
        """*sent* is the time, and None is the older format."""
        if signature is None:
            signature = _sign(body if sent is None else f"{sent}.".encode() + body)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        headers["X-CC-Signature"] = f"sha256={signature}"
        if sent is not None:
            headers["X-CC-Timestamp"] = str(sent)
        with TestClient(app) as client:
            got = client.post(f"/workflows/hooks/{token}", content=body, headers=headers)
        assert got.status_code == code, got.text
        return got.json()

    door = SimpleNamespace(send=send, runs=runs, store=store, config=config, paused=False)
    return door


def test_a_request_with_a_time_starts_one_run(door) -> None:
    """Mutation: no claim. A new delivery id, which the signature does not cover, helps nobody."""
    now = int(time.time())
    assert door.send(202, sent=now)["status"] == "queued"
    door.send(409, sent=now)
    door.send(409, sent=now, Idempotency_Key="another")
    assert [r["trigger_payload"] for r in door.runs] == [{"lead": 1}]
    door.send(202, sent=now + 1)
    assert len(door.runs) == 2


def test_a_sender_with_the_older_format_works_as_before(door) -> None:
    """Mutations: a time is a must; the older format needs Redis."""
    door.store.down = True
    door.send(202)
    door.send(202)
    door.send(401, signature=_sign(b"another body"))
    assert len(door.runs) == 2


@pytest.mark.parametrize("digits", ["{}", "0{}", "00{}"])
def test_a_captured_request_does_not_pass_in_the_older_format(door, digits: str) -> None:
    """The body becomes ``<time>.<body>``, and the time header goes. Mutation: no check of it."""
    sent = digits.format(int(time.time()))
    door.send(202, sent=sent)
    door.send(401, body=f"{sent}.".encode() + BODY, signature=_sign(f"{sent}.".encode() + BODY))
    assert len(door.runs) == 1


@pytest.mark.parametrize("sent", ["1700000000000", "000{}"])
def test_a_wrong_time_does_not_pass_in_the_older_format(door, sent: str) -> None:
    """Milliseconds, and a number that is too long. Mutation: the check knows 10 digits only."""
    sent = sent.format(int(time.time()))
    door.send(401, sent=sent)
    door.send(401, body=f"{sent}.".encode() + BODY)
    assert door.runs == []


@pytest.mark.parametrize("body", [b"1. first line", b"1700000000", b"12.5", b"2027-01-02.csv"])
def test_a_body_that_only_looks_like_a_number_still_starts(door, body: bytes) -> None:
    """Mutation: the check refuses each body that starts with a digit."""
    door.send(202, body=body)


@pytest.mark.parametrize("sent", [0, "now", "-5"])
def test_a_time_that_is_not_now_starts_nothing(door, sent: int | str) -> None:
    door.send(401, sent=sent)
    door.send(401, sent=int(time.time()) - 400)
    assert (door.runs, door.store.keys) == ([], {})


def test_the_setting_makes_the_time_a_must(door) -> None:
    """Mutation: nobody reads ``needs_time``."""
    door.config["needs_time"] = True
    assert "X-CC-Timestamp" in door.send(401)["detail"]
    door.send(202, sent=int(time.time()))
    assert len(door.runs) == 1


def test_one_event_goes_to_two_workflows(door) -> None:
    """The two share a secret. Mutation: the workflow is no part of the key."""
    now = int(time.time())
    door.send(202, sent=now, token="a")
    door.send(202, sent=now, token="b")
    assert len(door.runs) == 2


def test_a_refused_request_keeps_its_signature(door) -> None:
    """Mutation: the claim stands before the checks."""
    now = int(time.time())
    door.paused = True
    door.send(409, sent=now)
    door.paused = False
    door.send(202, sent=now)


def test_with_no_redis_a_request_with_a_time_starts_nothing(door) -> None:
    door.store.down = True
    door.send(503, sent=int(time.time()))
    assert door.runs == []


def test_with_no_secret_the_token_alone_is_the_key(door) -> None:
    door.config.clear()
    door.send(202, signature="", sent=0)
    assert door.store.keys == {}
