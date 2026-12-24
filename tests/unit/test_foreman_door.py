"""FORGE-4b (task 5957): the edge door of the Foreman, with no database.

Spec: ``project-docs/specs/metorite_forge.md`` §14.2 FORGE-4, criteria C2 to
C11. The R8 half is ``test_foreman_door_r8.py``.

The real edge app answers. The token store is a fake, and the gateway is a
mock transport under the real ``gateway_client``, so each signed call is real.

**The mutations (R7).** ``D`` is ``agent_edge/foreman_door.py``.

* M1. ``D`` ``_person_revoked`` returns True when the read raises.
  ``test_an_error_of_the_read_never_says_revoked``.
* M2. ``D`` ``_mapped`` answers ``revoked`` for a 401 of the gateway.
  ``test_each_answer_of_the_gateway``.
* M3. ``D`` ``_caller`` drops the test of the reason ``not_live``.
  ``test_only_a_token_that_is_not_live_is_read_again``.
* M4. ``D`` ``_person_revoked`` drops a flag or the audience.
  ``test_an_organization_that_the_edge_does_not_serve_gets_no_revoked``.

Run::

    uv run pytest tests/unit/test_foreman_door.py -v
"""
from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog
from acb_auth import agent_oauth, agent_signing, agent_tokens
from acb_auth import connector_link as link
from acb_common import get_settings
from agent_edge import bearer, connector_link, foreman_door, gateway_client
from agent_edge.app import create_app

REPO = Path(__file__).resolve().parents[2]
# Fixed, because a test id may hold one (CIV-4e-2).
ORG, OTHER_ORG, CONN = (str(uuid.UUID(int=n)) for n in (5957, 5958, 5959))
TOKEN = "mbt_" + "A" * 43
DEAD = "mbt_" + "B" * 43
KEY = "foreman-door-signing-key-" + "k" * 24
RESOURCE = "https://mcp.metorite.com/mcp"
PATH = "/foreman/sync"
MACHINE = "c" * 32
LABEL = "secret-folder-label"
BODY = {"instance": "1" * 16, "machine": MACHINE, "foreman_version": "0.4.0",
        "folders": [{"label": LABEL, "project_id": str(uuid.uuid4())}]}
GOOD = {"start": [{"start_id": "s"}], "stop": [{"start_id": "t"}], "wait_s": 60}
PLAIN = {"error": "invalid_token"}
REVOKED = {"error": "revoked"}
BUSY = {"error": "temporarily_unavailable"}
JSON_TYPE = ("content-type", "application/json")


def _lookup(**over: Any) -> agent_tokens.TokenLookup:
    return agent_tokens.TokenLookup(**{
        "connection_id": CONN, "organization_id": ORG, "kind": "access", "client_id": None,
        "resource": RESOURCE, "scope": agent_oauth.BOX_RUNNER,
        "expires_at": datetime.now(UTC) + timedelta(days=1),
        "scopes": (agent_oauth.BOX_RUNNER,), "client_origin": "https://mcp.metorite.com",
        "connection_client_id": agent_oauth.BOX_CLIENT_ID, "credential": "box",
        "client_name": "vj-pc", **over})


def _raises(exc: Exception) -> Any:
    async def boom(*_: Any, **__: Any) -> None:
        raise exc
    return boom


@pytest.fixture
def door(monkeypatch):
    """The edge on. ``TOKEN`` is live, and ``DEAD`` is a token that a person
    revoked. The gateway answers ``state.answer``, or raises it."""
    for name, value in (
            ("agent_access_enabled", True), ("agent_access_writes_enabled", True),
            ("agent_access_orgs", "*"), ("agent_box_tokens_enabled", True),
            ("agent_box_health_orgs", ORG), ("agent_resource", RESOURCE),
            ("agent_edge_signing_key", KEY), ("agent_edge_signing_key_previous", ""),
            ("agent_edge_gateway_url", "http://gateway.test")):
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    state = SimpleNamespace(
        live={TOKEN: _lookup()},
        dead={DEAD: agent_tokens.RevokedBox(CONN, ORG, RESOURCE)},
        answer=httpx.Response(200, json=GOOD), sent=[], read_again=[], touched=[])

    async def lookup(raw: str, *, kind: str = "access") -> Any:
        return state.live.get(raw)

    async def read_again(raw: str) -> Any:
        state.read_again.append(raw)
        return state.dead.get(raw)

    async def touch(connection: str, org: str, addr: str | None) -> bool:
        state.touched.append((connection, org, addr))
        return True

    def gateway(request: httpx.Request) -> httpx.Response:
        state.sent.append(request)
        if isinstance(state.answer, Exception):
            raise state.answer
        return state.answer

    monkeypatch.setattr(agent_tokens, "lookup_token", lookup)
    monkeypatch.setattr(agent_tokens, "box_revoked_by_person", read_again)
    monkeypatch.setattr(agent_tokens, "touch_box_use", touch)
    with gateway_client.use_transport(httpx.MockTransport(gateway)):
        yield state


async def call(token: str | None = TOKEN, body: Any = None, *, content: Any = None,
               headers: list[tuple[str, str]] | None = None, query: str = "",
               json_type: bool = True) -> httpx.Response:
    sent = [JSON_TYPE] if json_type else []
    if token is not None:
        sent.append(("authorization", f"Bearer {token}"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        r = await client.post(
            PATH + query, headers=[*sent, *(headers or [])],
            content=json.dumps(BODY if body is None else body) if content is None else content)
    assert r.headers["cache-control"] == "no-store", "C11"
    return r


# ── C1, C7: the good call ───────────────────────────────────────────────────


async def test_a_good_call_is_one_signed_post_and_three_keys(door) -> None:
    door.answer = httpx.Response(200, json={**GOOD, "secret": "x"})
    r = await call()
    assert r.status_code == 200 and r.json() == GOOD
    request, = door.sent
    assert (request.method, request.url.path) == ("POST", PATH)
    assert json.loads(request.content) == BODY
    assert "authorization" not in request.headers and "mcp-session-id" not in request.headers
    signed = {name.lower() for name in agent_signing.signed_headers(
        KEY, organization_id=ORG, connection_id=CONN, actor_via="x", method="POST",
        path=PATH, query=[], body=b"")}
    assert signed <= set(request.headers)
    assert door.touched == [(CONN, ORG, "127.0.0.1")]


async def test_no_signing_key_is_503_and_no_call(door, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_edge_signing_key", "")
    r = await call()
    assert r.status_code == 503 and r.json() == BUSY and r.headers["retry-after"] == "2"
    assert door.sent == []


@pytest.mark.parametrize("error", [
    httpx.ConnectError("down"), httpx.ReadTimeout("slow"), RuntimeError("broken")])
async def test_an_unreachable_gateway_is_503_and_one_try(door, error) -> None:
    door.answer = error
    r = await call()
    assert r.status_code == 503 and r.json() == BUSY and r.headers["retry-after"] == "2"
    assert len(door.sent) == 1


# ── C2: the token ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("sent", [
    [], [f"Bearer {TOKEN}", f"Bearer {TOKEN}"], ["Basic abc"], ["Bearer "],
    ["Bearer mbt_unknown"], ["Bearer " + "x" * 600]])
async def test_a_bad_token_is_a_plain_401_before_the_body(door, sent) -> None:
    """The body is over the cap, so a 413 would show that the door read it."""
    r = await call(None, content=b"x" * (foreman_door.BODY_BYTES + 1),
                   headers=[("authorization", value) for value in sent])
    assert r.status_code == 401 and r.json() == PLAIN
    assert door.sent == []


@pytest.mark.parametrize("over", [
    {"credential": "oauth"},
    {"scope": "projects:read", "scopes": ("projects:read",)},
    {"credential": "oauth", "scope": "projects:write", "scopes": ("projects:write",)}])
async def test_a_token_that_is_no_runner_gets_403_and_no_call(door, over) -> None:
    door.live[TOKEN] = _lookup(**over)
    r = await call()
    assert r.status_code == 403 and r.json() == {"error": "box_only"}
    assert door.sent == []


# ── C3 and C4: `revoked` ────────────────────────────────────────────────────


async def test_a_token_that_a_person_revoked_says_revoked(door) -> None:
    r = await call(DEAD)
    assert r.status_code == 401 and r.json() == REVOKED
    assert door.read_again == [DEAD] and door.sent == []


async def test_a_token_that_the_store_does_not_know_is_plain(door) -> None:
    r = await call("mbt_" + "Z" * 43)
    assert r.status_code == 401 and r.json() == PLAIN
    assert len(door.read_again) == 1


async def test_only_a_box_token_is_read_again(door) -> None:
    raw = "oauth-" + "B" * 43
    door.dead[raw] = door.dead[DEAD]
    r = await call(raw)
    assert r.status_code == 401 and r.json() == PLAIN and door.read_again == []


@pytest.mark.parametrize("reason", [
    "no_token", "token_too_long", "lookup_failed", "org_not_allowed", "box_tokens_off",
    "audience", "a_new_reason"])
async def test_only_a_token_that_is_not_live_is_read_again(door, monkeypatch, reason) -> None:
    monkeypatch.setattr(bearer, "authenticate", _raises(
        bearer.BearerRefused(401, sent=True, reason=reason)))
    r = await call(DEAD)
    assert r.status_code == 401 and r.json() == PLAIN and door.read_again == []


async def test_the_edge_names_the_refusal_of_a_dead_token_not_live(door) -> None:
    """``bearer.py`` owns the word, and the door reads it."""
    with pytest.raises(bearer.BearerRefused) as caught:
        await bearer.authenticate(f"Bearer {DEAD}")
    assert (caught.value.status, caught.value.reason) == (401, foreman_door.NOT_LIVE)


@pytest.mark.parametrize(("name", "value"), [
    ("agent_access_orgs", OTHER_ORG),
    ("agent_box_health_orgs", OTHER_ORG), ("agent_box_health_orgs", ""),
    ("agent_resource", "https://other.example/mcp")])
async def test_an_organization_that_the_edge_does_not_serve_gets_no_revoked(
        door, monkeypatch, name, value) -> None:
    monkeypatch.setattr(get_settings(), name, value)
    r = await call(DEAD)
    assert r.status_code == 401 and r.json() == PLAIN


async def test_the_box_flag_off_hides_no_revoke(door, monkeypatch) -> None:
    """A leak: the admin turns the flag off, then revokes all box tokens."""
    monkeypatch.setattr(get_settings(), "agent_box_tokens_enabled", False)
    r = await call(DEAD)
    assert r.status_code == 401 and r.json() == REVOKED
    r = await call()
    assert r.status_code == 401 and r.json() == PLAIN
    assert door.read_again == [DEAD] and door.sent == []


@pytest.mark.parametrize(("error", "status", "body"), [
    (ConnectionRefusedError("database down"), 503, BUSY),
    (RuntimeError("broken"), 401, PLAIN),
    (ValueError("broken"), 401, PLAIN)])
@pytest.mark.parametrize("name", ["box_revoked_by_person", "lookup_token"])
async def test_an_error_of_the_read_never_says_revoked(
        door, monkeypatch, name, error, status, body) -> None:
    monkeypatch.setattr(agent_tokens, name, _raises(error))
    r = await call(DEAD)
    assert r.status_code == status and r.json() == body
    assert (r.headers.get("retry-after") == "2") is (status == 503)


def test_the_reasons_that_stop_jobs_are_a_closed_set() -> None:
    assert {"member", "admin", "flag_off"} == agent_tokens.PERSON_REVOKE_REASONS
    assert agent_tokens.PERSON_REVOKE_REASONS < agent_tokens.REVOKE_REASONS


_STOP_NAMES = {"REVOKE_MEMBER", "REVOKE_ADMIN", "REVOKE_FLAG_OFF"}
#: The one route of a person that writes each reason.
_PERSON_WRITERS = {
    ("routes/agent_access.py", "revoke_my_connection", "REVOKE_MEMBER"),
    ("routes/agent_access.py", "revoke_all_box_tokens", "REVOKE_FLAG_OFF"),
    ("routes/integrations_agents.py", "revoke_org_agent_connection", "REVOKE_ADMIN"),
}
_STORE = REPO / "packages/acb_auth/acb_auth/agent_tokens.py"
_PERSON_ROUTES = {function for _, function, _ in _PERSON_WRITERS}
_STORE_WRITERS = {"_revoke_in", "revoke_connection", "revoke_connection_scoped",
                  "revoke_box_connections"}


def _sources() -> list[Path]:
    found: list[Path] = []
    for base in ("apps", "packages", "scripts"):
        for folder, names, files in os.walk(REPO / base):
            names[:] = [n for n in names if n not in {"node_modules", ".venv", "__pycache__"}]
            found += [Path(folder) / f for f in files if f.endswith(".py")]
    return found


def _called(node: ast.Call) -> str:
    return getattr(node.func, "attr", None) or getattr(node.func, "id", None) or ""


def test_only_a_person_writes_a_reason_that_stops_jobs() -> None:
    """Each reason of C3 has one writer: the route of a person. A job, a
    release or a script that writes one would stop the work of a machine.

    It sees Python of ``apps``, ``packages`` and ``scripts``, and the SQL of
    ``infra/postgres``. It does NOT see an HTTP call to one of the routes, a
    reason that arrives in a variable, SQL that two files build, a module
    name that is copied to another name, a ``getattr``, or a hand edit of
    the database.
    """
    for path in [*_sources(), *(REPO / "infra" / "postgres").rglob("*.sql")]:
        source = path.read_text(encoding="utf-8-sig")
        assert path == _STORE or "revoked_reason" not in source or not re.search(
            r"UPDATE\s+(ONLY\s+)?(public\.)?agent_connection\b", source, re.IGNORECASE), path
    writers: set[tuple[str, str, str]] = set()
    for path in _sources():
        source = path.read_text(encoding="utf-8-sig")
        if not any(word in source for word in (
                *_STOP_NAMES, *_PERSON_ROUTES, "revoke_connection",
                "revoke_box_connections")):
            continue
        tree = ast.parse(source)
        rel = path.relative_to(REPO).as_posix()
        store = path == _STORE
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            for node in ast.walk(function):
                if (isinstance(node, ast.Attribute) and node.attr in _STOP_NAMES
                        and "agent_tokens" in (getattr(node.value, "id", ""),
                                               getattr(node.value, "attr", ""))):
                    writers.add((rel.split("gateway/gateway/")[-1], function.name, node.attr))
                assert not (store and isinstance(node, ast.Name)
                            and node.id in _STOP_NAMES), f"{rel}:{node.lineno}"
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("agent_tokens"):
                assert not {a.name for a in node.names} & {*_STOP_NAMES, "*"}, rel
            if isinstance(node, ast.Import | ast.ImportFrom):
                assert not [a for a in node.names if a.name.endswith("agent_tokens")
                            and a.asname not in (None, "agent_tokens")], f"{rel} alias"
            if not isinstance(node, ast.Call):
                continue
            assert _called(node) not in _PERSON_ROUTES, f"{rel}:{node.lineno} calls the route"
            if _called(node) in _STORE_WRITERS:
                literal = [k.value.value for k in node.keywords
                           if k.arg == "reason" and isinstance(k.value, ast.Constant)]
                assert not set(literal) & agent_tokens.PERSON_REVOKE_REASONS, (
                    f"{rel}:{node.lineno}")
    assert writers == _PERSON_WRITERS


# ── C6: the body ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("content", [
    b"", b"not json", b"[]", b'"x"', b"\xff\xfe", b'{"a": "\\ud800"}', b'{"\\udfff": 1}',
    b'{"a": NaN}', b'{"a": Infinity}', b'{"a":' * 20_000 + b"1" + b"}" * 20_000])
async def test_a_bad_body_is_400_and_no_call(door, content) -> None:
    r = await call(content=content)
    assert r.status_code == 400 and r.json() == {"error": "invalid_request"}
    assert door.sent == []


@pytest.mark.parametrize("extra", [
    {"query": "?a=1"}, {"json_type": False},
    {"json_type": False, "headers": [("content-type", "text/plain")]}])
async def test_a_query_or_another_type_is_400(door, extra) -> None:
    r = await call(**extra)
    assert r.status_code == 400 and r.json() == {"error": "invalid_request"}
    assert door.sent == []


async def test_the_cap_of_a_body_is_128_kib(door) -> None:
    assert foreman_door.BODY_BYTES == 131_072
    frame = len(b'{"a":""}')
    content = b'{"a":"' + b"x" * (foreman_door.BODY_BYTES - frame) + b'"}'
    assert (await call(content=content)).status_code == 200
    r = await call(content=content + b" ")
    assert r.status_code == 413 and r.json() == {"error": "too_large"}

    async def chunks():  # no declared length, so the read itself counts
        yield content
        yield b" "

    r = await call(content=chunks())
    assert r.status_code == 413 and len(door.sent) == 1


async def test_a_slow_body_is_408(door, monkeypatch) -> None:
    assert link.BODY_READ_TIMEOUT_S == 20
    monkeypatch.setattr(connector_link.link, "BODY_READ_TIMEOUT_S", 0.1)

    async def slow():
        yield b"{"
        await asyncio.sleep(1.5)
        yield b"}"

    r = await call(content=slow())
    assert r.status_code == 408 and r.json() == {"error": "too_slow"}
    assert door.sent == []


# ── C8: the answer of the gateway ───────────────────────────────────────────


@pytest.mark.parametrize(("answer", "status", "body", "wait"), [
    ((401, {"detail": "revoked"}, {}), 401, PLAIN, None),
    ((401, {"error": "revoked"}, {}), 401, PLAIN, None),
    ((403, {"detail": "box_only"}, {}), 403, {"error": "box_only"}, None),
    ((403, {"detail": "box_runner_only"}, {}), 403, {"error": "not_allowed"}, None),
    ((403, {"detail": {"why": "x"}}, {}), 403, {"error": "not_allowed"}, None),
    ((403, ["x"], {}), 403, {"error": "not_allowed"}, None),
    ((404, {"detail": "secret text"}, {}), 404, {"detail": "Not Found"}, None),
    ((422, {"detail": [{"loc": ["body", "secret"]}]}, {}), 422,
     {"error": "invalid_request"}, None),
    ((429, {"detail": "secret text"}, {"Retry-After": "77"}), 429,
     {"error": "rate_limited"}, "77"),
    ((429, {"detail": "secret text"}, {}), 429, {"error": "rate_limited"}, None),
    ((500, {"detail": "secret text"}, {}), 503, BUSY, "2"),
    ((503, {"detail": "secret text"}, {"Retry-After": "9"}), 503, BUSY, "9"),
    ((400, {"detail": "secret text"}, {}), 400, {"error": "invalid_request"}, None),
    ((418, {"detail": "secret text"}, {}), 503, BUSY, "2"),
    ((302, {}, {"Location": "http://x.test"}), 503, BUSY, "2"),
    ((201, GOOD, {}), 503, BUSY, "2"),
    ((200, {"start": [], "stop": []}, {}), 503, BUSY, "2"),
    ((200, {**GOOD, "start": {}}, {}), 503, BUSY, "2"),
    ((200, {**GOOD, "stop": ["x"]}, {}), 503, BUSY, "2"),
    ((200, {**GOOD, "wait_s": "60"}, {}), 503, BUSY, "2"),
    ((200, {**GOOD, "wait_s": True}, {}), 503, BUSY, "2"),
    ((200, {**GOOD, "wait_s": -1}, {}), 503, BUSY, "2"),
    ((200, [], {}), 503, BUSY, "2"),
])
async def test_each_answer_of_the_gateway(door, answer, status, body, wait) -> None:
    code, sent, headers = answer
    door.answer = httpx.Response(code, json=sent, headers=headers)
    r = await call()
    assert (r.status_code, r.json()) == (status, body)
    assert r.headers.get("retry-after") == wait and len(door.sent) == 1


_UPDATE = {"order_id": "0a1b2c3d-0000-4000-8000-0123456789ab", "agent": "claude"}


async def test_a_good_update_order_goes_down(door) -> None:
    """CLI-3b (``metorite_forge.md`` §20.6)."""
    door.answer = httpx.Response(200, json={**GOOD, "update": [_UPDATE]})
    r = await call()
    assert (r.status_code, r.json()) == (200, {**GOOD, "update": [_UPDATE]})


@pytest.mark.parametrize("bad", [
    {}, "claude", 7, [None], ["claude"], [[]], [_UPDATE, _UPDATE], _UPDATE,
    [{"order_id": _UPDATE["order_id"]}], [{**_UPDATE, "version": "2.1.0"}],
    [{**_UPDATE, "command": "rm"}], [{**_UPDATE, "agent": "codex"}],
    [{**_UPDATE, "agent": ["claude"]}], [{**_UPDATE, "agent": None}],
    [{**_UPDATE, "order_id": "../x"}], [{**_UPDATE, "order_id": 5}],
    [{**_UPDATE, "order_id": _UPDATE["order_id"] + "\n"}],
])
async def test_a_bad_update_order_drops_and_the_start_orders_go(door, bad) -> None:
    """CLI-3b. Never a 503: the gateway already took the start orders. The
    log names the fault and holds no value."""
    door.answer = httpx.Response(200, json={**GOOD, "update": bad})
    with structlog.testing.capture_logs() as logs:
        r = await call()
    assert (r.status_code, r.json()) == (200, GOOD)
    lines = [x for x in logs if x["event"] == "agent_edge.foreman_update_shape"]
    assert lines == [{"event": "agent_edge.foreman_update_shape", "log_level": "warning"}]


@pytest.mark.parametrize("none", [None, []])
async def test_no_update_order_gives_no_key_and_no_log_line(door, none) -> None:
    door.answer = httpx.Response(200, json={**GOOD, "update": none})
    with structlog.testing.capture_logs() as logs:
        r = await call()
    assert r.json() == GOOD
    assert "agent_edge.foreman_update_shape" not in [x["event"] for x in logs]


# ── C9: dark ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("orgs", ["", OTHER_ORG])
@pytest.mark.parametrize("over", [{}, {"credential": "oauth"}])
async def test_an_organization_off_the_health_flag_gets_404(
        door, monkeypatch, orgs, over) -> None:
    door.live[TOKEN] = _lookup(**over)
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", orgs)
    r = await call()
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"} and door.sent == []


# ── C10: the log ────────────────────────────────────────────────────────────


async def test_no_log_line_holds_a_secret_or_a_part_of_the_body(
        door, monkeypatch, caplog) -> None:
    leak = f"{TOKEN} {DEAD} {MACHINE} {LABEL}"
    texts: list[str] = []
    with structlog.testing.capture_logs() as logs:
        texts += [(await call()).text, (await call(DEAD)).text,
                  (await call("mbt_" + "Z" * 43)).text,
                  (await call(content=b'{"machine": "\\ud800"}')).text]
        for answer in (httpx.Response(200, json={"start": leak}),
                       httpx.Response(422, json={"detail": leak}),
                       httpx.Response(500, json={"detail": leak}),
                       httpx.ReadTimeout(leak)):
            door.answer = answer
            texts.append((await call()).text)
        for error in (RuntimeError(leak), ConnectionRefusedError(leak)):
            monkeypatch.setattr(agent_tokens, "box_revoked_by_person", _raises(error))
            texts.append((await call(DEAD)).text)
        monkeypatch.setattr(foreman_door, "gateway_write", _raises(RuntimeError(leak)))
        last = await call()
        assert last.status_code == 503
        texts.append(last.text)
    assert {"agent_edge.foreman_revoked", "agent_edge.foreman_answer_shape",
            "agent_edge.foreman_revoked_check_failed",
            "agent_edge.foreman_sync_failed"} <= {line["event"] for line in logs}
    dumped = json.dumps(logs, default=str) + caplog.text + "".join(texts)
    for secret in (TOKEN, DEAD, agent_tokens.hash_token(TOKEN),
                   agent_tokens.hash_token(DEAD), MACHINE, LABEL, *BODY):
        assert secret not in dumped, secret
