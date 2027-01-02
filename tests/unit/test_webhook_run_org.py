"""Tasks 6833 and 7476: a signed webhook starts one run of one organization, or none.

The HMAC proves the secret of the deployment, never a tenant. So the org comes from the owner
of the deployment ``agents.json`` (``AGENT_REGISTRY_ORGS``), and never from the event. One
signature works once, near its own time, and for the source that its body names.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from typing import Any

import pytest
from acb_common import get_settings, tenant_redis
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import signed_webhook
from gateway.routes import agent as agent_routes

ORG = "0b6f1f0a-6c1e-4d0e-9a3b-2f1d5c7e8a01"
OTHER = "0b6f1f0a-6c1e-4d0e-9a3b-2f1d5c7e8a02"
SECRET = "a-test-secret"


class Store:
    """The one Redis command of the door. ``down`` makes it fail."""

    def __init__(self) -> None:
        self.keys: dict[str, int] = {}
        self.down = self.silent = False

    async def set(self, key: Any, _value: str, *, nx: bool, ex: int) -> bool | None:
        if self.silent:
            await asyncio.sleep(30)
        if self.down:
            raise ConnectionError("no Redis")
        assert nx
        if str(key) in self.keys:
            return None
        self.keys[str(key)] = ex
        return True


@pytest.fixture
def store(monkeypatch) -> Store:
    made = Store()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda: made)
    return made


@pytest.fixture
def send(monkeypatch, tmp_path, store):
    """Send one signed event, and give back the answer and the started runs."""
    agents = tmp_path / "agents.json"
    agents.write_text(json.dumps([{
        "name": "deal-watcher",
        "webhook_routes": [{"source": "zoho", "event_type": "deal.won"}],
    }]), encoding="utf-8")
    monkeypatch.setattr(agent_routes, "_get_agents_file", lambda: agents)
    monkeypatch.setenv("AGENT_WEBHOOK_SECRET", SECRET)
    runs: list[dict[str, Any]] = []

    async def run_agent(name: str, payload: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        runs.append({"name": name, "payload": payload, **kwargs})
        return {}

    async def dispatch_event(source: str, event_type: str, _: Any) -> list[dict[str, str]]:
        return [{"run_id": f"{source}/{event_type}"}] if event_type == "deal.won" else []

    monkeypatch.setattr("orchestrator.executor.run_agent", run_agent)
    monkeypatch.setattr("gateway.routes.workflows.triggers.dispatch_event", dispatch_event)
    app = FastAPI()
    app.include_router(agent_routes.router)

    def _send(orgs: str, payload: dict[str, Any], event_type: str = "deal.won", *,
              source: str = "zoho", sent: Any = None, header: Any = None, prefix: str = "sha256=",
              code: int = 202):
        """*sent* is the time that the signature covers, and *header* the time that goes out."""
        monkeypatch.setattr(get_settings(), "agent_registry_orgs", orgs)
        body = json.dumps({"source": source, "event_type": event_type, "payload": payload}).encode()
        sent = str(int(time.time()) if sent is None else sent)
        sign = hmac.new(SECRET.encode(), sent.encode() + b"." + body, hashlib.sha256).hexdigest()
        with TestClient(app) as client:
            got = client.post("/agent/webhook/zoho", content=body, headers={
                "X-CC-Signature": f"{prefix}{sign}", "Content-Type": "application/json",
                "X-CC-Timestamp": str(sent if header is None else header).encode("latin-1")})
        assert got.status_code == code, got.text
        return got.json(), runs

    return _send


def test_the_run_has_the_org_that_owns_the_agents_file(send) -> None:
    said, runs = send(ORG, {"deal": 7})
    assert said["status"] == "queued"
    assert [(r["name"], r["organization_id"], r["run_id"]) for r in runs] == [
        ("deal-watcher", ORG, said["run_id"])]


def test_the_event_never_names_the_org(send) -> None:
    """Mutation: the org comes from the payload."""
    _, runs = send(ORG, {"organization_id": OTHER, "org": OTHER})
    assert [r["organization_id"] for r in runs] == [ORG]


@pytest.mark.parametrize("orgs", ["", "*", f"{ORG},{OTHER}", f"{ORG},*"])
def test_with_no_one_owner_no_agent_starts(send, orgs: str) -> None:
    """Mutations: the run starts with no org, or with the first org of the list; the
    workflows of the event wait for the org too."""
    said, runs = send(orgs, {"organization_id": ORG})
    assert (said["status"], runs) == ("no_organization", [])
    assert "deal-watcher" not in json.dumps(said)
    assert said["workflow_runs"] == [{"run_id": "zoho/deal.won"}]


def test_an_event_with_no_route_says_so_as_before(send) -> None:
    said, runs = send("", {}, event_type="deal.lost")
    assert (said["status"], runs) == ("no_route", [])


@pytest.mark.parametrize(("orgs", "owner"), [
    (ORG, ORG), (ORG.upper(), ORG), ("", None), ("*", None), (f"{ORG},{OTHER}", None)])
def test_the_owner_of_the_file(monkeypatch, orgs: str, owner: str | None) -> None:
    monkeypatch.setattr(get_settings(), "agent_registry_orgs", orgs)
    assert agent_routes._agents_file_org() == owner
    assert agent_routes._agents_file_owner(ORG.upper()) is (owner == ORG)
    assert agent_routes._agents_file_owner(OTHER) is False
    assert agent_routes._agents_file_owner(None) is False


# ── One event, one run (task 7476) ──────────────────────────────────────────


@pytest.mark.parametrize("prefix", ["sha256=", ""])
def test_a_captured_request_starts_no_second_run(send, prefix: str) -> None:
    """Mutations: no claim; a claim of the words of the header and not of the signature."""
    now = int(time.time())
    send(ORG, {"deal": 7}, sent=now)
    said, runs = send(ORG, {"deal": 7}, sent=now, prefix=prefix, code=409)
    assert len(runs) == 1, said
    # The same event with a new time is another delivery.
    assert len(send(ORG, {"deal": 7}, sent=now + 1)[1]) == 2


def test_a_used_signature_outlives_its_window(send, store) -> None:
    """A time five minutes ahead stays good for ten. Mutation: a claim of five minutes."""
    send(ORG, {}, sent=int(time.time()) + 290)
    assert [ex > 2 * signed_webhook.WINDOW_S for ex in store.keys.values()] == [True]
    assert next(iter(store.keys)).startswith(f"cc:{ORG}:")


@pytest.mark.parametrize("away", [-400, 400])
def test_an_old_or_a_future_time_starts_nothing(send, store, away: int) -> None:
    """Mutation: no window, or a window of one side."""
    _, runs = send(ORG, {}, sent=int(time.time()) + away, code=401)
    assert (runs, store.keys) == ([], {})


@pytest.mark.parametrize("header", ["", "now", "-5", "1e9", "\u00b2"])
def test_a_time_that_is_no_number_is_refused(send, header: str) -> None:
    """Signed or not, it is 401 and never a 500."""
    assert send(ORG, {}, sent=header, code=401)[1] == []
    assert send(ORG, {}, header=header, code=401)[1] == []


def test_the_signature_covers_the_time(send) -> None:
    """Mutation: the signature covers the body only, so a new time renews a captured request."""
    now = int(time.time())
    assert send(ORG, {}, sent=now - 200, header=now, code=401)[1] == []


def test_an_event_type_that_is_no_text_is_refused(send, store) -> None:
    """Half of a pair of code units (task 7556). Mutation: no check, and the answer is a 500."""
    _, runs = send(ORG, {}, event_type="deal\ud800", code=422)
    assert (runs, store.keys) == ([], {})


def test_an_event_of_another_source_is_refused(send, store) -> None:
    """One secret serves both here. Mutation: no check of the source."""
    _, runs = send(ORG, {}, source="email", code=400)
    assert (runs, store.keys) == ([], {})


def test_with_no_redis_nothing_starts(send, store) -> None:
    """Mutation: an outage of Redis lets the event in."""
    store.down = True
    assert send(ORG, {}, code=503)[1] == []


def test_a_redis_that_does_not_answer_is_a_503(send, store, monkeypatch) -> None:
    """Mutation: the claim has no time limit."""
    monkeypatch.setattr(signed_webhook, "CLAIM_S", 0.05)
    store.silent = True
    assert send(ORG, {}, code=503)[1] == []


def test_a_bound_tenant_claims_when_no_org_owns_the_file(send, store, monkeypatch) -> None:
    """The workflows of a bound tenant can start then. Mutations: only the owner of the file
    claims; the tenant goes before the owner."""
    monkeypatch.setattr(agent_routes, "current_tenant", lambda: OTHER)
    monkeypatch.setattr(agent_routes, "_load_dynamic_agents", lambda: [])
    now = int(time.time())
    said, _ = send("*", {}, sent=now)
    assert said["workflow_runs"]
    send("*", {}, sent=now, code=409)
    send(ORG, {}, sent=now + 1)
    assert [k.split(":")[1] for k in store.keys] == [OTHER, ORG]
