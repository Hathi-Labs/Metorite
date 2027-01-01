"""Task 6833: a run that a signed webhook starts has an organization, or it does not start.

The HMAC proves the secret of the deployment, never a tenant. So the org comes from the owner
of the deployment ``agents.json`` (``AGENT_REGISTRY_ORGS``), and never from the event.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import pytest
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes import agent as agent_routes

ORG = "0b6f1f0a-6c1e-4d0e-9a3b-2f1d5c7e8a01"
OTHER = "0b6f1f0a-6c1e-4d0e-9a3b-2f1d5c7e8a02"
SECRET = "a-test-secret"


@pytest.fixture
def send(monkeypatch, tmp_path):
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

    def _send(orgs: str, payload: dict[str, Any], event_type: str = "deal.won"):
        monkeypatch.setattr(get_settings(), "agent_registry_orgs", orgs)
        body = json.dumps({"source": "zoho", "event_type": event_type, "payload": payload}).encode()
        sign = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        with TestClient(app) as client:
            got = client.post("/agent/webhook/zoho", content=body, headers={
                "X-CC-Signature": f"sha256={sign}", "Content-Type": "application/json"})
        assert got.status_code == 202, got.text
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
