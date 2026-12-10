"""LCJ-1 (task 5677): the flag of the guided connect dialogs.

``CONNECT_GUIDE_ORGS`` holds the org, and the connections read sends
``connect_guide: true``. The Add menu of Connections then shows "Connect
Tally" and "Connect Business Central (on-premises)". Off, the read sends
``false`` and the Add menu does not change. The org comes from the session.

Run::

    uv run pytest tests/unit/test_connect_guide_flag.py -v
"""
from __future__ import annotations

from typing import Any

import pytest
from acb_common import get_settings

ORG = "00000000-0000-0000-0000-000000000001"


def _routes() -> Any:
    from gateway.routes import integrations_connections

    return integrations_connections


@pytest.mark.parametrize(("value", "want"), [
    ("", False),
    ("*", True),
    (f" {ORG.upper()} , other", True),
    ("00000000-0000-0000-0000-000000000999", False),
])
def test_the_one_reader_reads_the_org_of_the_session(monkeypatch: pytest.MonkeyPatch,
                                                     value: str, want: bool) -> None:
    monkeypatch.setattr(get_settings(), "connect_guide_orgs", value, raising=False)
    assert _routes().connect_guide_allowed(ORG) is want
    assert _routes().connect_guide_allowed(None) is False
    assert _routes().connect_guide_allowed("") is False


def test_the_flag_is_off_by_default_and_only_the_operator_writes_it() -> None:
    from acb_common import env_guard
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["connect_guide_orgs"].default == ""
    assert env_guard.is_platform_env("CONNECT_GUIDE_ORGS")


def _client(monkeypatch: pytest.MonkeyPatch, org: str = ORG) -> Any:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    m = _routes()

    async def _rows(_org: str, _user: Any) -> tuple[list[Any], list[str]]:
        return [], []

    monkeypatch.setattr(m, "build_rows", _rows)
    app = FastAPI()
    app.include_router(m.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="admin@example.test", role=UserRole.EMPLOYEE,
        access=build_access(["admin:members:read", "feature:integrations"]),
        organization_id=org,
    )
    return TestClient(app, raise_server_exceptions=False)


def test_the_connections_read_sends_the_signal_only_for_a_listed_org(
        monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    monkeypatch.setattr(get_settings(), "connect_guide_orgs", "", raising=False)
    body = client.get("/integrations/connections").json()
    assert body["connect_guide"] is False
    monkeypatch.setattr(get_settings(), "connect_guide_orgs", ORG, raising=False)
    assert client.get("/integrations/connections").json()["connect_guide"] is True
    monkeypatch.setattr(get_settings(), "connect_guide_orgs", "*", raising=False)
    assert client.get("/integrations/connections").json()["connect_guide"] is True


def test_another_org_on_the_list_does_not_open_this_org(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    monkeypatch.setattr(get_settings(), "connect_guide_orgs",
                        "00000000-0000-0000-0000-000000000999", raising=False)
    assert client.get("/integrations/connections").json()["connect_guide"] is False


def test_a_query_never_turns_the_signal_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """R5: the read takes no org and no flag from the request."""
    client = _client(monkeypatch)
    monkeypatch.setattr(get_settings(), "connect_guide_orgs", "", raising=False)
    url = f"/integrations/connections?connect_guide=true&organization_id={ORG}"
    assert client.get(url).json()["connect_guide"] is False
