"""SBX-2d: API-connection reads through the sandbox door (task 3993).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.2, the slice SBX-2d, done
when T2 to T5 and T7, and decisions 3, 4, 5 and 7.

The door here is the real one: the real default deny, the real
``get_current_user`` under the branch-0 tripwire, the real
``TenantScopeMiddleware`` and the real ``SandboxDoorLimits``
(``_sandbox_door_kit``). The route is the REAL router of
``gateway/routes/api_connections.py``. The row store, the wire and Redis are
the hermetic fakes of the API-3 suites (``_api_call_fakes``). The tokens are
sentinels. The R8 half (T6) is ``test_sandbox_door_api_r8.py``.

* T2. A POST to ``/connections/api/{name}/write``, ``/crm/leads`` and
  ``/crm/mapping/preview`` still gets 403 ``sandbox_read_only``.
* T3. A body over 64 KiB gets 422 ``sandbox_body_too_large`` before the
  app runs. A spy shows that no ``request.body()`` runs, no row is read and
  no upstream call goes.
* T4. A capability without ``connections:read`` gets 403 ``sandbox_scope``.
* T5. With ``SANDBOX_DOOR_API_ORGS`` off for the org, the door gives 404,
  with no row read and no upstream call.
* T7. The answer and the ``sandbox.door.call`` line hold no form of the
  access token, the refresh token or the client secret.
* Decision 4: ``total`` and ``summary`` get 403 ``sandbox_walk_refused``.
* Decision 5: ``GET /connections/api/{name}/ops`` stays off the door.
* Decision 7: a door call spends the same member limiter and daily budget
  counters as a member call of the chat or the session.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | step 5 admits each non-GET | ``test_t2_each_other_post_is_still_read_only`` |
| M2 | step 5 skips the flag check of the pair | ``test_t5_the_api_flag_off_is_404_with_no_row_read`` |
| M3 | the middleware drops the body cap | ``test_t3_a_body_over_the_cap_is_422_before_the_app`` |
| M4 | the route drops the walk refusal | ``test_decision_4_a_door_call_gets_no_walk`` |
| M5 | step 6 skips the scope for the pair | ``test_t4_a_capability_without_the_scope_is_403`` |
"""
from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

import pytest
import structlog
from acb_auth import deps, sandbox_capabilities
from fastapi.testclient import TestClient

from tests.unit import _api_call_fakes as f
from tests.unit import _branch_zero_tripwire as tripwire
from tests.unit import _sandbox_door_kit as kit

READ = "/connections/api/zoho_books/read"
WRITE = "/connections/api/zoho_books/write"
OPS = "/connections/api/zoho_books/ops"
S_SECRET = "SENTINEL-SBX2D-CLIENT-SECRET-4e1d"
SECRETS = (*f.SENTINELS, S_SECRET)
#: The member grant of the read: the named use grant and the manage grant
#: that ``grant = admin`` asks for.
GRANTS = ["feature:crm", "feature:projects", "integrations:use:api-zoho_books",
          "integrations:manage"]


@pytest.fixture(autouse=True)
def _fresh_loggers(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fresh logger proxy for each module of the door, as
    ``test_sandbox_door_log_lines.py`` does, so ``capture_logs`` sees each
    line in a full batch."""
    monkeypatch.setattr(deps, "_log", structlog.get_logger("acb_auth.deps"))
    monkeypatch.setattr(
        sandbox_capabilities, "_log", structlog.get_logger("acb_auth.sandbox"),
    )
    from gateway.routes import api_connections as routes

    monkeypatch.setattr(routes, "_log", structlog.get_logger("gateway.api_connections"))


@pytest.fixture
def armed_tripwire():
    yield tripwire
    tripwire.assert_clean()


def _world(monkeypatch: Any, armed: Any, *, scopes: tuple[str, ...] = ("connections:read",),
           api_flag: str = "*", grants: list[str] | None = None) -> Any:
    """The real door with the real API router, the door flag on, the API door
    flag *api_flag*, and one ``api:zoho_books`` row of org A."""
    from acb_auth.permissions import build_access
    from acb_common import get_settings
    from fastapi import Depends
    from gateway.routes import api_connections as routes

    door = kit.make_app(monkeypatch, tripwire=armed)
    door.app.include_router(routes.router)

    async def preview(user: Any = Depends(deps.get_current_user)) -> Any:
        door.ran.append("POST /crm/mapping/preview")
        return {}

    door.app.add_api_route("/crm/mapping/preview", preview, methods=["POST"])
    state = kit.arm_door(monkeypatch, cap=kit.capability(read_scopes=scopes))

    async def access(email: str, legacy_role: Any = None, record_request: bool = False) -> Any:
        state.resolves.append(email)
        return build_access(grants if grants is not None else GRANTS, [], is_active=True)

    monkeypatch.setattr(deps, "resolve_access", access)
    monkeypatch.setattr(get_settings(), "sandbox_door_api_orgs", api_flag)
    rows, wire, raw = f.hermetic(monkeypatch)
    rows.rows.clear()
    rows.put(kit.ORG_A, dataclasses.replace(f.credential(), client_secret=S_SECRET))
    rows.put(kit.ORG_B, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    door.state, door.rows, door.wire, door.raw = state, rows, wire, raw
    return door


def _post(door: Any, path: str, *, body: Any = None, content: bytes | None = None,
          headers: dict[str, str] | None = None) -> Any:
    with TestClient(door.app) as client:
        return client.post(path, json=body, content=content,
                           headers=headers if headers is not None else kit.headers())


def _no_secret(*texts: str) -> None:
    for blob in texts:
        for secret in SECRETS:
            assert secret not in blob, secret[:16]
            assert quote(secret, safe="") not in blob, secret[:16]


def _door_lines(logs: list[dict]) -> list[dict]:
    return [line for line in logs if line.get("event") == "sandbox.door.call"]


# ── The admitted read ───────────────────────────────────────────────────────


def test_a_capability_reads_the_row_of_its_own_org(monkeypatch, armed_tripwire):
    door = _world(monkeypatch, armed_tripwire)
    answer = _post(door, READ, body=f.read())
    assert answer.status_code == 200, answer.text
    out = answer.json()
    assert (out["connection"], out["op"], out["status"]) == ("zoho_books", "list_invoices", 200)
    assert door.rows.reads == [(kit.ORG_A, "api:zoho_books")]
    assert len(door.wire.sent) == 1 and door.wire.sent[0].method == "GET"
    assert f"organization_id={f.BOOKS_ORG}" in door.wire.sent[0].url
    assert door.state.resolves == [kit.MEMBER]


# ── T2: every other POST stays read-only ────────────────────────────────────


@pytest.mark.parametrize("path", [WRITE, "/crm/leads", "/crm/mapping/preview"])
def test_t2_each_other_post_is_still_read_only(monkeypatch, armed_tripwire, path):
    door = _world(monkeypatch, armed_tripwire)
    answer = _post(door, path, body=f.read())
    assert (answer.status_code, answer.json()) == (403, {"detail": "sandbox_read_only"})
    assert door.ran == [] and door.rows.reads == [] and door.wire.sent == []
    assert door.state.resolves == []


def test_decision_5_the_ops_reads_stay_off_the_door(monkeypatch, armed_tripwire):
    door = _world(monkeypatch, armed_tripwire)
    with TestClient(door.app) as client:
        found = client.get(OPS, headers=kit.headers())
        described = client.get(f"{OPS}/list_invoices", headers=kit.headers())
    for answer in (found, described):
        assert (answer.status_code, answer.json()) == (404, {"detail": "sandbox_route_unknown"})
    assert door.rows.reads == [] and door.wire.sent == []


# ── T3: the body cap ────────────────────────────────────────────────────────


def _spy_body(monkeypatch: Any) -> list[str]:
    from starlette.requests import Request

    calls: list[str] = []
    real = Request.body

    async def body(self: Any) -> bytes:
        calls.append(self.url.path)
        return await real(self)

    monkeypatch.setattr(Request, "body", body)
    return calls


def _big_body(size: int) -> bytes:
    head = b'{"op": "list_invoices", "args": {"search_text": "'
    tail = b'"}}'
    return head + b"a" * (size - len(head) - len(tail)) + tail


def test_t3_a_body_over_the_cap_is_422_before_the_app(monkeypatch, armed_tripwire):
    from gateway.sandbox_door import BODY_CAP_BYTES

    assert BODY_CAP_BYTES == 64 * 1024
    door = _world(monkeypatch, armed_tripwire)
    calls = _spy_body(monkeypatch)
    with structlog.testing.capture_logs() as logs:
        answer = _post(door, READ, content=_big_body(BODY_CAP_BYTES + 1),
                       headers={**kit.headers(), "content-type": "application/json"})
    assert (answer.status_code, answer.json()) == (422, {"detail": "sandbox_body_too_large"})
    assert calls == [], "no request.body() ran"
    assert door.state.lookups == [] and door.state.resolves == []
    assert door.rows.reads == [] and door.wire.sent == []
    (line,) = _door_lines(logs)
    assert (line["status"], line["code"], line["template"]) == (
        422, "sandbox_body_too_large", "/connections/api/{name}/read")


def test_t3_a_body_at_the_cap_reaches_the_route_once(monkeypatch, armed_tripwire):
    from gateway.sandbox_door import BODY_CAP_BYTES

    door = _world(monkeypatch, armed_tripwire)
    calls = _spy_body(monkeypatch)
    answer = _post(door, READ, content=_big_body(BODY_CAP_BYTES),
                   headers={**kit.headers(), "content-type": "application/json"})
    # The route parsed the replayed body: the long search text is a bad arg,
    # not a cut body.
    assert answer.status_code != 422 or answer.json()["detail"] != "sandbox_body_too_large"
    assert calls == [READ]
    assert door.rows.reads == [(kit.ORG_A, "api:zoho_books")]


def test_t3_the_cap_is_for_the_door_only(monkeypatch, armed_tripwire):
    """A member call with no sandbox header keeps the route as it was."""
    from gateway.sandbox_door import BODY_CAP_BYTES

    door = _world(monkeypatch, armed_tripwire)
    with TestClient(door.app) as client:
        answer = client.post(READ, content=_big_body(BODY_CAP_BYTES + 1),
                             headers={"content-type": "application/json"})
    assert answer.status_code == 401
    assert answer.json() != {"detail": "sandbox_body_too_large"}


def test_t3_with_the_api_flag_empty_a_big_body_is_the_404(monkeypatch, armed_tripwire):
    """A dark pair keeps its 404 for any body: the cap does not run."""
    from gateway.sandbox_door import BODY_CAP_BYTES

    door = _world(monkeypatch, armed_tripwire, api_flag="")
    answer = _post(door, READ, content=_big_body(BODY_CAP_BYTES + 1),
                   headers={**kit.headers(), "content-type": "application/json"})
    assert (answer.status_code, answer.json()) == (404, {"detail": "sandbox_route_unknown"})
    assert door.rows.reads == [] and door.wire.sent == []


# ── T4: the scope ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("scopes", [("crm:read", "projects:read"), ("crm:read",)])
def test_t4_a_capability_without_the_scope_is_403(monkeypatch, armed_tripwire, scopes):
    door = _world(monkeypatch, armed_tripwire, scopes=scopes)
    answer = _post(door, READ, body=f.read())
    assert (answer.status_code, answer.json()) == (403, {"detail": "sandbox_scope"})
    assert door.rows.reads == [] and door.wire.sent == []
    assert door.state.resolves == []


# ── T5: the flag ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("flag", ["", " ", kit.ORG_B])
def test_t5_the_api_flag_off_is_404_with_no_row_read(monkeypatch, armed_tripwire, flag):
    door = _world(monkeypatch, armed_tripwire, api_flag=flag)
    answer = _post(door, READ, body=f.read())
    assert (answer.status_code, answer.json()) == (404, {"detail": "sandbox_route_unknown"})
    assert door.rows.reads == [] and door.wire.sent == []
    assert door.state.resolves == [] and door.ran == []


def test_t5_the_api_flag_on_does_not_open_the_door_alone(monkeypatch, armed_tripwire):
    """``SANDBOX_DOOR_ORGS`` off keeps the 401 of step 1, with no read."""
    from acb_common import get_settings

    door = _world(monkeypatch, armed_tripwire)
    monkeypatch.setattr(get_settings(), "sandbox_door_orgs", "")
    answer = _post(door, READ, body=f.read())
    assert answer.status_code == 401
    assert door.state.lookups == [] and door.rows.reads == [] and door.wire.sent == []


@pytest.mark.parametrize(("raw", "org", "expected"), [
    ("", kit.ORG_A, False), (" , ", kit.ORG_A, False), ("*", kit.ORG_A, True),
    (kit.ORG_A.upper(), kit.ORG_A, True), (kit.ORG_B, kit.ORG_A, False),
    ("*", "", False), ("*", None, False),
])
def test_the_api_flag_reader(monkeypatch, raw, org, expected):
    from acb_common import get_settings
    from acb_common.api_connections_flag import sandbox_door_api_allowed, sandbox_door_api_on

    monkeypatch.setattr(get_settings(), "sandbox_door_api_orgs", raw)
    assert sandbox_door_api_allowed(org) is expected
    assert sandbox_door_api_on() is bool(raw.strip(" ,"))


def test_the_api_flag_reloads_with_sighup():
    from gateway.flag_reload import reloadable

    assert reloadable("SANDBOX_DOOR_API_ORGS")


# ── Decision 4: no walk ─────────────────────────────────────────────────────


@pytest.mark.parametrize("body", [
    f.read(total=True),
    f.read(summary={"field": "total", "by": "customer"}),
])
def test_decision_4_a_door_call_gets_no_walk(monkeypatch, armed_tripwire, body):
    door = _world(monkeypatch, armed_tripwire)
    answer = _post(door, READ, body=body)
    assert (answer.status_code, answer.json()) == (
        403, {"detail": {"code": "sandbox_walk_refused"}})
    assert door.wire.sent == []
    assert not door.raw.data, "a refused walk spends no limiter and no budget"


async def test_decision_4_a_member_call_keeps_its_walk_code(monkeypatch):
    """The refusal is for a door call only. A member call of the session
    never gets ``sandbox_walk_refused``."""
    f.hermetic(monkeypatch)
    answer = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    assert "sandbox_walk_refused" not in answer.text


# ── Decision 7: the same limiter and budget as chat ─────────────────────────


def test_decision_7_a_door_call_spends_the_member_counters_of_chat(monkeypatch, armed_tripwire):
    """The door read spends the API limiter of the member and the org, the
    daily budget of the connection and the member share. A chat read of the
    same member then counts on the SAME keys."""
    import asyncio
    from datetime import UTC, datetime

    from gateway.connections import mcp_tools
    from gateway.routes import api_connections as routes

    door = _world(monkeypatch, armed_tripwire)
    # One window and one day for both calls, so a clock edge cannot split them.
    window = mcp_tools._window()
    monkeypatch.setattr(mcp_tools, "_window", lambda: window)
    monkeypatch.setattr(routes, "_utcnow", lambda: datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    answer = _post(door, READ, body=f.read())
    assert answer.status_code == 200, answer.text
    after_door = {k: int(v) for k, v in door.raw.data.items()}
    assert after_door, "the door call spent nothing"
    member = mcp_tools._member_part(kit.MEMBER)
    spent = {k.split(":", 2)[2] for k in after_door}
    assert any(k.startswith(f"{routes.API_NAMESPACE}:rate:m:{member}:") for k in spent)
    assert any(k.startswith(f"{routes.API_NAMESPACE}:rate:org:") for k in spent)
    assert any(k.startswith(f"{routes.BUDGET_NAMESPACE}:") for k in spent)
    assert any(k.startswith("api-budget-member:") and member in k for k in spent)

    chat = routes.ChatCaller(organization_id=kit.ORG_A, email=kit.MEMBER,
                             has_permission=lambda p: p in GRANTS)

    async def chat_read() -> Any:
        return await routes.read_for(chat, "zoho_books",
                                     routes.chat_body("list_invoices", {}, False))

    asyncio.run(chat_read())
    after_chat = {k: int(v) for k, v in door.raw.data.items()}
    assert set(after_chat) == set(after_door), "chat and the door count on the same keys"
    for key, value in after_door.items():
        assert after_chat[key] == value + 1, key


# ── T7: no form of a secret ─────────────────────────────────────────────────


def _echo_answer() -> bytes:
    row = {"invoice_id": "1", "customer_name": f"token {f.S_ACCESS}",
           "salesperson_name": f"https://x.test/?authtoken={quote(f.S_ACCESS, safe='')}",
           "invoice_number": f"Zoho-oauthtoken {f.S_ACCESS}", "branch_name": f.S_REFRESH,
           "note": S_SECRET, "total": 1}
    return json.dumps({"code": 0, "invoice": row, "invoices": [row]}).encode()


@pytest.mark.parametrize("read", [f.read(), f.read("get_invoice", invoice_id="7")])
def test_t7_no_secret_in_the_answer_or_the_door_line(monkeypatch, armed_tripwire, read):
    from gateway import outbound_guard

    door = _world(monkeypatch, armed_tripwire)
    door.wire.answer = outbound_guard.Answer(status_code=200, body=_echo_answer())
    with structlog.testing.capture_logs() as logs:
        answer = _post(door, READ, body=read)
    assert answer.status_code == 200, answer.text
    # The wire got the token: the read is real, and the guard is what cleans.
    assert any(f.S_ACCESS in v for v in door.wire.sent[0].headers.values())
    lines = _door_lines(logs)
    assert [(line["status"], line["code"]) for line in lines] == [(200, "allowed")]
    _no_secret(answer.text, json.dumps(logs, default=str))
    for line in lines:
        assert kit.RAW not in repr(line)


def test_t7_a_refusal_line_holds_no_secret(monkeypatch, armed_tripwire):
    door = _world(monkeypatch, armed_tripwire, scopes=("crm:read",))
    with structlog.testing.capture_logs() as logs:
        answer = _post(door, READ, body=f.read())
    assert answer.status_code == 403
    (line,) = _door_lines(logs)
    assert (line["status"], line["code"], line["method"]) == (403, "sandbox_scope", "POST")
    _no_secret(answer.text, json.dumps(logs, default=str))
    assert kit.RAW not in json.dumps(logs, default=str)


# ── T3, review finding F6: chunks and a lying Content-Length ────────────────


def _raw_post(door: Any, chunks: list[bytes], content_length: int | None = None) -> Any:
    """One POST of *chunks* through the real ``SandboxDoorLimits`` as raw ASGI,
    one ``http.request`` message for each chunk. With *content_length* None
    the request has no Content-Length header."""
    import asyncio

    headers = [(b"host", b"gateway.test"), (b"content-type", b"application/json"),
               (b"x-sandbox-capability", kit.RAW.encode())]
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
             "method": "POST", "scheme": "http", "path": READ, "raw_path": READ.encode(),
             "root_path": "", "query_string": b"", "headers": headers,
             "server": ("gateway.test", 80), "client": ("127.0.0.1", 1)}
    messages = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1}
                for i, c in enumerate(chunks)]
    sent: list[Any] = []

    async def receive() -> Any:
        if messages:
            return messages.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: Any) -> None:
        sent.append(message)

    asyncio.run(door.app(scope, receive, send))
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return SimpleNamespace(status=start["status"], body=body)


def _spy_body_bytes(monkeypatch: Any) -> list[bytes]:
    from starlette.requests import Request

    seen: list[bytes] = []
    real = Request.body

    async def body(self: Any) -> bytes:
        out = await real(self)
        seen.append(out)
        return out

    monkeypatch.setattr(Request, "body", body)
    return seen


def _split(body: bytes, parts: int) -> list[bytes]:
    size = -(-len(body) // parts)
    return [body[i:i + size] for i in range(0, len(body), size)]


def test_f6_three_chunks_of_30_kib_with_no_length_is_422(monkeypatch, armed_tripwire):
    door = _world(monkeypatch, armed_tripwire)
    seen = _spy_body_bytes(monkeypatch)
    answer = _raw_post(door, _split(_big_body(3 * 30 * 1024), 3))
    assert (answer.status, json.loads(answer.body)) == (
        422, {"detail": "sandbox_body_too_large"})
    assert seen == [] and door.rows.reads == [] and door.wire.sent == []


def test_f6_three_chunks_of_20_kib_reach_the_route_with_the_same_bytes(
        monkeypatch, armed_tripwire):
    door = _world(monkeypatch, armed_tripwire)
    seen = _spy_body_bytes(monkeypatch)
    body = _big_body(3 * 20 * 1024)
    answer = _raw_post(door, _split(body, 3))
    assert answer.body != json.dumps({"detail": "sandbox_body_too_large"}).encode()
    assert seen == [body], "the route read the same bytes, once"
    assert door.rows.reads == [(kit.ORG_A, "api:zoho_books")]


def test_f6_a_short_content_length_does_not_hide_a_big_body(monkeypatch, armed_tripwire):
    door = _world(monkeypatch, armed_tripwire)
    seen = _spy_body_bytes(monkeypatch)
    answer = _raw_post(door, _split(_big_body(70 * 1024), 5), content_length=10)
    assert (answer.status, json.loads(answer.body)) == (
        422, {"detail": "sandbox_body_too_large"})
    assert seen == [] and door.rows.reads == [] and door.wire.sent == []


def test_f6_a_long_content_length_does_not_refuse_a_small_body(monkeypatch, armed_tripwire):
    door = _world(monkeypatch, armed_tripwire)
    seen = _spy_body_bytes(monkeypatch)
    body = json.dumps(f.read()).encode()
    body += b" " * (100 - len(body))
    assert len(body) == 100
    answer = _raw_post(door, [body], content_length=1_000_000)
    assert answer.status == 200, answer.body
    assert seen == [body]
    assert len(door.wire.sent) == 1
