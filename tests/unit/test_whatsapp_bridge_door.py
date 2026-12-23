"""The doors of the WhatsApp bridge stay shut with no secret (task 4119).

The push routes of the bridge carry no member session, and the gateway lists
five of them as public. ``X-Bridge-Secret`` is their only check. So each one
must refuse when ``WHATSAPP_BRIDGE_SECRET`` is unset, and a new push route must
not skip the check. The audio socket signs its token with the same secret.
"""

from __future__ import annotations

import hashlib
import hmac

import gateway.routes.whatsapp.transport.bridge as bridge
import gateway.routes.whatsapp.transport.calls_audio as audio
import pytest
import structlog
from acb_auth import get_current_user
from fastapi import FastAPI
from fastapi.dependencies.utils import get_dependant
from fastapi.testclient import TestClient
from gateway.routes.whatsapp import router
from gateway.routes.whatsapp.core import ws_router
from starlette.websockets import WebSocketDisconnect
from structlog.testing import capture_logs

_ENV = "WHATSAPP_BRIDGE_SECRET"
_PUSH = {"ingest", "reclassify", "labels", "avatars", "paired", "call-event"}


def _push_paths() -> set[str]:
    """Each route under ``/whatsapp/bridge/`` that asks for no member."""
    return {
        r.path
        for r in router.routes
        if r.path.startswith("/whatsapp/bridge/")
        and get_current_user
        not in [d.call for d in get_dependant(path=r.path, call=r.endpoint).dependencies]
    }


@pytest.fixture
def client(monkeypatch) -> TestClient:
    async def no_db():
        raise AssertionError("a refused call opened the database")

    monkeypatch.setattr(bridge, "_get_db", no_db)
    monkeypatch.setattr(bridge, "_unset_logged", False)
    app = FastAPI()
    app.include_router(router)
    app.include_router(ws_router)
    return TestClient(app)


def test_the_push_routes_are_the_six_that_we_know() -> None:
    assert _push_paths() == {f"/whatsapp/bridge/{name}" for name in _PUSH}


@pytest.mark.parametrize("env", ["dev", "production"])
@pytest.mark.parametrize("value", [None, "", "  "])
def test_with_no_secret_each_push_route_refuses(client, monkeypatch, value, env) -> None:
    monkeypatch.setenv("ACB_ENV", env)
    monkeypatch.delenv(_ENV, raising=False)
    if value is not None:
        monkeypatch.setenv(_ENV, value)
    for path in sorted(_push_paths()):
        for headers in ({}, {"X-Bridge-Secret": ""}, {"X-Bridge-Secret": "anything"}):
            # The body is no JSON, so a route that reads it first gives 400.
            got = client.post(path, content=b"{", headers=headers)
            assert (got.status_code, got.text) == (503, f"{_ENV} is not configured"), path


def test_a_wrong_secret_is_refused_and_the_right_one_gets_in(client, monkeypatch) -> None:
    monkeypatch.setenv(_ENV, "s3cr3t")
    for path in sorted(_push_paths()):
        for headers in ({}, {"X-Bridge-Secret": "no"}, {"X-Bridge-Secret": "clé".encode()}):
            got = client.post(path, content=b"{", headers=headers)
            assert (got.status_code, got.text) == (403, "bad secret"), path
        got = client.post(path, content=b"{", headers={"X-Bridge-Secret": "s3cr3t"})
        assert got.status_code == 400, path


def test_the_log_names_the_setting_once_and_no_header(client, monkeypatch) -> None:
    monkeypatch.delenv(_ENV, raising=False)
    monkeypatch.setattr(bridge, "_log", structlog.get_logger())
    with capture_logs() as lines:
        for _ in range(3):
            client.post("/whatsapp/bridge/ingest", headers={"X-Bridge-Secret": "sent-value"})
    assert [(line["event"], line["setting"]) for line in lines] == [
        ("whatsapp.bridge.secret_not_configured", _ENV)
    ]
    assert "sent-value" not in str(lines)


@pytest.mark.parametrize("key", [b"dev-insecure", b""])
def test_with_no_secret_the_audio_socket_takes_no_token(client, monkeypatch, key) -> None:
    """The key was once a constant in the code, so anyone could sign a token."""
    monkeypatch.setenv(_ENV, "s3cr3t")
    raw = audio.mint_audio_token("acct", "CALL").split(".", 1)[0]
    monkeypatch.delenv(_ENV)
    sig = hmac.new(key, raw.encode(), hashlib.sha256).digest()
    token = f"{raw}.{audio.base64.urlsafe_b64encode(sig).decode()}"
    assert audio.verify_audio_token(token) is None
    with pytest.raises(WebSocketDisconnect) as closed, client.websocket_connect(
        "/whatsapp/calls/audio", params={"token": token}
    ):
        pass
    assert closed.value.code == 1008
    with pytest.raises(RuntimeError, match=_ENV):
        audio.mint_audio_token("acct", "CALL")
