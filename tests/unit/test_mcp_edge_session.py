"""WS-55 SW-7 — one key for each MCP session (spec §12.5).

Database-free, through the real edge app, with the fake token store and the
fake gateway of ``test_mcp_edge_writes.py``. The gateway half (branch 0 reads
the key only from the signed header) is in ``test_mcp_edge_signing.py``, and
the gate and the R8 half are in ``test_agent_run_exclusive.py``.

Run::

    uv run pytest tests/unit/test_mcp_edge_session.py -v -rs

**The mutations (R7).** ``S`` is ``packages/acb_auth/acb_auth/agent_signing.py``
and ``M`` is ``apps/services/agent_edge/agent_edge/mcp.py``.

* V1. ``S`` ``_session_mac``: leave the connection out of the message.
  ``test_v1_a_session_id_binds_its_connection``.
* V2. ``S`` ``read_mcp_session``: return the key part with no HMAC check.
  ``test_v2_a_changed_or_made_up_id_does_not_verify``.
* V3. ``M`` ``_session_of``: answer a bad id with no session instead of 404.
  ``test_v3_an_id_that_does_not_verify_is_404_with_no_gateway_call``.
* V4. ``M`` ``_dispatch``: build the tool ``Context`` with no session.
  ``test_v4_a_call_in_a_session_signs_its_key_into_the_gateway_call``.
* V5. ``M`` ``_dispatch``: no ``Mcp-Session-Id`` on ``initialize``.
  ``test_v5_initialize_starts_a_new_session_each_time``.
* F1. ``M`` ``_dispatch``: mint the id with no check of the flag.
  ``test_f1_with_the_flag_off_initialize_mints_no_id``.
* F2. ``M`` ``_session_of``: read the id with no check of the flag.
  ``test_f2_with_the_flag_off_an_id_is_no_session_and_never_a_404``.

**Dark (spec §12.5).** The sessions ship behind ``agent_mcp_sessions_enabled``,
default off. :class:`TestTheTransport` turns it on. :class:`TestTheFlagIsOff`
proves that, off, the edge behaves exactly as before SW-7.

**EA-3c-5 (spec §12.5a): the session of a 2026-07-28 request.**
:class:`TestThe2026Carriers` turns on ``agent_mcp_2026_enabled`` and
``agent_mcp_sessions_enabled``. The mutations, each red here:

* E1. ``M`` ``_carried_session``: drop the header (``header = None``).
  ``test_e1_a_header_key_reaches_the_signed_session``.
* E2. ``M`` ``_carried_session``: return the header and never read the handle.
  ``test_e2_an_open_session_handle_reaches_the_signed_session``.
* E3. ``M`` ``_carried_session``: drop the compare of the two keys.
  ``test_e3_two_carriers_with_two_keys_are_400_minus_32602``.
* E4. ``M`` ``_carried_session``: no shape check of the header.
  ``test_e4_two_headers_or_a_bad_shape_are_400_minus_32600``.
* E5. ``M`` ``_carried_session``: a handle that does not verify reads as no
  session. ``test_e5_a_handle_of_another_connection_is_a_tool_error``.
* E6. ``M`` ``_session_for``: read ``Mcp-Session-Id`` on a 2026-07-28 request.
  ``test_e6_a_valid_mcp_session_id_is_ignored_on_2026``.
* E7. ``M`` ``_handles_on``: read the 2026 flag only.
  ``test_e7_with_the_sessions_flag_off_every_carrier_is_ignored``.
* E8. ``M`` ``_serve_body``: remove the session input on every revision.
  ``test_e8_a_2025_request_does_not_change``.
* E9. ``M`` ``_handle_of``: verify the input of ``open_session`` too.
  ``test_e9_open_session_ignores_an_old_handle``.
* E13 (review P1). ``T`` ``_open_session``: ignore ``ctx.session`` and mint a
  new key. ``test_e13_a_header_and_open_session_agree_on_one_key``.
* E14. ``M`` ``_tool_of``: know ``open_session`` with the sessions flag off.
  ``test_e7_with_the_sessions_flag_off_every_carrier_is_ignored``.
* E15. ``T`` ``call``: drop the ``Context.handles`` guard.
  ``test_e15_the_call_guard_refuses_open_session_with_no_handles``.
* E16. ``S`` ``mint_mcp_session``: mint in another shape than
  ``mint_mcp_session_for``. ``test_e16_the_two_mints_give_one_shape``.
"""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import agent_oauth, agent_signing
from acb_common import get_settings
from agent_edge import app as edge_app_module
from agent_edge import mcp, tools

from tests.unit.test_mcp_edge_writes import (  # noqa: F401 — fixtures
    CONN,
    GOOD,
    ISSUER,
    KEY,
    ORG,
    S_DOING,
    TASK,
    V1,
    VIA,
    _call,
    _rpc,
    edge,
)

OTHER_CONN = "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff"
OTHER_KEY = "another-signing-key-" + "o" * 24


async def _send(message: dict[str, Any], *, session: str | list[str] | None = None,
                token: str = GOOD) -> httpx.Response:
    headers = [("authorization", f"Bearer {token}"), ("content-type", "application/json"),
               ("mcp-protocol-version", "2025-11-25")]
    for value in ([session] if isinstance(session, str) else session or []):
        headers.append((mcp.SESSION_HEADER, value))
    async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=edge_app_module.create_app()),
            base_url=ISSUER) as client:
        return await client.post("/mcp", content=json.dumps(message), headers=headers)


async def _initialize() -> str:
    r = await _send(_rpc("initialize", {"protocolVersion": "2025-11-25"}))
    assert r.status_code == 200, r.text
    return r.headers[mcp.SESSION_HEADER]


class TestTheSessionId:

    def test_v1_a_session_id_binds_its_connection(self) -> None:
        sid = agent_signing.mint_mcp_session(KEY, CONN)
        key = agent_signing.read_mcp_session(sid, CONN, [KEY])
        assert key is not None and agent_signing.session_key_is_well_formed(key)
        assert sid.split(".")[1] == key
        assert agent_signing.read_mcp_session(sid, OTHER_CONN, [KEY]) is None

    def test_v2_a_changed_or_made_up_id_does_not_verify(self) -> None:
        sid = agent_signing.mint_mcp_session(KEY, CONN)
        version, key, mac = sid.split(".")
        other_key = ("B" if key[0] != "B" else "C") + key[1:]
        for bad in (f"{version}.{other_key}.{mac}", f"{version}.{key}.{'0' * 64}",
                    f"s2.{key}.{mac}", f"{version}.{key}", "", "s1..", sid + ".x"):
            assert agent_signing.read_mcp_session(bad, CONN, [KEY]) is None, bad
        assert agent_signing.read_mcp_session(sid, CONN, [OTHER_KEY]) is None

    def test_a_rotation_keeps_the_ids_of_the_previous_key(self) -> None:
        sid = agent_signing.mint_mcp_session(OTHER_KEY, CONN)
        assert agent_signing.read_mcp_session(sid, CONN, [KEY, OTHER_KEY]) is not None

    def test_two_ids_never_share_a_key(self) -> None:
        keys = {agent_signing.mint_mcp_session(KEY, CONN).split(".")[1] for _ in range(50)}
        assert len(keys) == 50


@pytest.fixture
def sessions_on(edge, monkeypatch):  # noqa: F811 — a fixture
    monkeypatch.setattr(get_settings(), "agent_mcp_sessions_enabled", True)
    return edge


class TestTheFlagIsOff:
    """The default. The edge mints no id, reads no id and signs no session,
    so every client sees the transport of before SW-7."""

    def test_the_flag_defaults_off(self) -> None:
        from acb_common.settings import Settings

        assert Settings.model_fields["agent_mcp_sessions_enabled"].default is False
        assert agent_oauth.mcp_sessions_enabled() is False

    async def test_f1_with_the_flag_off_initialize_mints_no_id(self, edge):  # noqa: F811
        r = await _send(_rpc("initialize", {"protocolVersion": "2025-11-25"}))
        assert r.status_code == 200, r.text
        assert mcp.SESSION_HEADER.lower() not in {k.lower() for k in r.headers}

    async def test_f2_with_the_flag_off_an_id_is_no_session_and_never_a_404(
            self, edge):  # noqa: F811
        """A client may hold an id from a time the flag was on. It gets the
        answer of before SW-7, never a 404, and no session is signed."""
        good = agent_signing.mint_mcp_session(KEY, CONN)
        for sent in (good, agent_signing.mint_mcp_session(OTHER_KEY, CONN),
                     "s1.x.y", [good, good]):
            r = await _send(_call("get_task", {"task_id": TASK}), session=sent)
            assert r.status_code == 200, (sent, r.text)
        assert edge.gateway.requests
        assert all("x-agent-session" not in q.headers for q in edge.gateway.requests)


class TestTheTransport:

    async def test_v5_initialize_starts_a_new_session_each_time(self, edge, sessions_on):  # noqa: F811
        first, second = await _initialize(), await _initialize()
        assert first != second
        for sid in (first, second):
            assert agent_signing.read_mcp_session(sid, CONN, [KEY]) is not None
        # An id sent on `initialize` is not read: the answer starts a new one.
        r = await _send(_rpc("initialize", {"protocolVersion": "2025-11-25"}),
                        session="not-an-id")
        assert r.status_code == 200 and r.headers[mcp.SESSION_HEADER] not in (first, second)

    async def test_v4_a_call_in_a_session_signs_its_key_into_the_gateway_call(
            self, edge, sessions_on):  # noqa: F811
        sid = await _initialize()
        key = agent_signing.read_mcp_session(sid, CONN, [KEY])
        r = await _send(_call("get_task", {"task_id": TASK}), session=sid)
        assert r.status_code == 200, r.text
        sent = [q for q in edge.gateway.requests if q.path == f"/projects/tasks/{TASK}"]
        assert sent, edge.gateway.requests
        headers = sent[0].headers
        assert headers["x-agent-session"] == key
        canonical = agent_signing.canonical_string(
            timestamp=headers["x-agent-timestamp"], organization_id=ORG,
            connection_id=CONN, actor_via=VIA, method="GET", path=sent[0].path,
            query=sent[0].query, session=key)
        assert agent_signing.verify(headers["x-agent-signature"], canonical,
                                    {agent_signing.key_id(KEY): KEY})

    async def test_a_call_with_no_id_sends_no_session(self, edge, sessions_on):  # noqa: F811
        r = await _send(_call("get_task", {"task_id": TASK}))
        assert r.status_code == 200, r.text
        assert all("x-agent-session" not in q.headers for q in edge.gateway.requests)

    async def test_v3_an_id_that_does_not_verify_is_404_with_no_gateway_call(
            self, edge, sessions_on):  # noqa: F811
        for bad in (agent_signing.mint_mcp_session(KEY, OTHER_CONN),
                    agent_signing.mint_mcp_session(OTHER_KEY, CONN), "s1.x.y"):
            r = await _send(_call("get_task", {"task_id": TASK}), session=bad)
            assert r.status_code == 404, (bad, r.text)
            assert r.json()["error"]["code"] == -32600
        assert edge.gateway.requests == []

    async def test_two_ids_are_400(self, edge, sessions_on):  # noqa: F811
        sid = await _initialize()
        r = await _send(_call("get_task", {"task_id": TASK}), session=[sid, sid])
        assert r.status_code == 400
        assert edge.gateway.requests == []


# ═══════════════════════════════════════════════════════════════════════════
# EA-3c-5 (task 4159): the session key with no Mcp-Session-Id (spec §12.5a)
# ═══════════════════════════════════════════════════════════════════════════

V2026 = "2026-07-28"
#: A key of the client side: 22 base64url characters.
HEADER_KEY = "HeaderKey_of-22chars__"
OTHER_HEADER_KEY = "OtherKey_of-22-chars__"


@pytest.fixture
def both_on(edge, monkeypatch):  # noqa: F811 — a fixture
    """The edge with ``agent_mcp_2026_enabled`` and ``agent_mcp_sessions_enabled``."""
    monkeypatch.setattr(get_settings(), "agent_mcp_2026_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_mcp_sessions_enabled", True)
    return edge


def _rpc26(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    sent: dict[str, Any] = dict(params or {})
    sent["_meta"] = {mcp.META_VERSION_KEY: V2026,
                     "io.modelcontextprotocol/clientCapabilities": {}}
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": sent}


def _call26(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return _rpc26("tools/call", {"name": name, "arguments": arguments})


async def _send26(message: dict[str, Any], *, header: str | list[str] | None = None,
                  extra: list[tuple[str, str]] | None = None) -> httpx.Response:
    """A 2026-07-28 request, with its EA-3c-2 headers and the given
    ``Metorite-Session`` headers."""
    params = message.get("params") or {}
    headers = [("authorization", f"Bearer {GOOD}"), ("content-type", "application/json"),
               ("mcp-protocol-version", V2026), ("mcp-method", message["method"])]
    if message["method"] == "tools/call":
        headers.append(("mcp-name", params["name"]))
    for value in ([header] if isinstance(header, str) else header or []):
        headers.append((mcp.CLIENT_SESSION_HEADER, value))
    headers.extend(extra or [])
    async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=edge_app_module.create_app()),
            base_url=ISSUER) as client:
        return await client.post("/mcp", content=json.dumps(message), headers=headers)


def _task_reads(edge_ns: Any) -> list[Any]:
    return [q for q in edge_ns.gateway.requests if q.path == f"/projects/tasks/{TASK}"]


def _signed_session(edge_ns: Any) -> str | None:
    reads = _task_reads(edge_ns)
    assert reads, edge_ns.gateway.requests
    return reads[-1].headers.get("x-agent-session")


def _ran(r: httpx.Response) -> None:
    """The tool ran: an answer of 200 that no session check or schema check
    refused. The fake gateway answers only the task read, so ``get_task``
    may end in a tool error of its own."""
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    text = (result.get("content") or [{}])[0].get("text", "")
    assert text not in (tools.TEXT_SESSION_HANDLE, "The input 'session' is not known."), text


async def _open_session() -> str:
    r = await _send26(_call26("open_session", {}))
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] is False, result
    return str(result["structuredContent"]["session"])


class TestThe2026Carriers:

    async def test_e1_a_header_key_reaches_the_signed_session(self, both_on):
        """The header wins over a missing handle: with no ``session`` input,
        and with a null one, the key of the header is signed."""
        for arguments in ({"task_id": TASK}, {"task_id": TASK, "session": None}):
            r = await _send26(_call26("get_task", arguments), header=HEADER_KEY)
            assert r.status_code == 200, r.text
            _ran(r)
            assert _signed_session(both_on) == HEADER_KEY
        assert mcp.SESSION_HEADER.lower() not in {k.lower() for k in r.headers}

    async def test_open_session_mints_a_handle_of_this_connection(self, both_on):
        handle = await _open_session()
        key = agent_signing.read_mcp_session(handle, CONN, [KEY])
        assert key is not None and handle == f"s1.{key}.{handle.split('.')[2]}"
        assert agent_signing.read_mcp_session(handle, OTHER_CONN, [KEY]) is None
        assert both_on.gateway.requests == [], "open_session makes no gateway call"
        assert await _open_session() != handle

    async def test_e2_an_open_session_handle_reaches_the_signed_session(self, both_on):
        handle = await _open_session()
        key = agent_signing.read_mcp_session(handle, CONN, [KEY])
        r = await _send26(_call26("get_task", {"task_id": TASK, "session": handle}))
        assert r.status_code == 200, r.text
        _ran(r)
        assert _signed_session(both_on) == key

    async def test_e3_both_carriers_with_one_key_run(self, both_on):
        handle = await _open_session()
        key = str(agent_signing.read_mcp_session(handle, CONN, [KEY]))
        r = await _send26(_call26("get_task", {"task_id": TASK, "session": handle}),
                          header=key)
        assert r.status_code == 200, r.text
        assert _signed_session(both_on) == key

    async def test_e3_two_carriers_with_two_keys_are_400_minus_32602(self, both_on):
        handle = await _open_session()
        r = await _send26(_call26("get_task", {"task_id": TASK, "session": handle}),
                          header=HEADER_KEY)
        assert r.status_code == 400, r.text
        assert r.json()["error"]["code"] == -32602
        assert r.json()["id"] is None
        assert both_on.gateway.requests == []

    @pytest.mark.parametrize("sent", [
        [HEADER_KEY, HEADER_KEY], [HEADER_KEY, OTHER_HEADER_KEY],
        "short", HEADER_KEY + "x", "HeaderKey_of-22chars_!", "s1.x.y",
    ], ids=["two-same", "two-different", "short", "long", "bad-char", "an-id"])
    async def test_e4_two_headers_or_a_bad_shape_are_400_minus_32600(self, both_on, sent):
        r = await _send26(_call26("get_task", {"task_id": TASK}), header=sent)
        assert r.status_code == 400, r.text
        assert r.json()["error"]["code"] == -32600
        assert both_on.gateway.requests == []

    async def test_e5_a_handle_of_another_connection_is_a_tool_error(self, both_on):
        """Connection B's handle, a forged one, one of an unknown key and one
        that is not a string: a tool error, no 404, and no gateway call."""
        for bad in (agent_signing.mint_mcp_session(KEY, OTHER_CONN),
                    agent_signing.mint_mcp_session(OTHER_KEY, CONN),
                    "s1.x.y", 7, {"a": 1}):
            for header in (None, HEADER_KEY):
                r = await _send26(_call26("get_task", {"task_id": TASK, "session": bad}),
                                  header=header)
                assert r.status_code == 200, (bad, r.text)
                result = r.json()["result"]
                assert result["isError"] is True, (bad, result)
                assert result["content"][0]["text"] == tools.TEXT_SESSION_HANDLE
                assert result["resultType"] == "complete"
        assert both_on.gateway.requests == []

    async def test_no_carrier_runs_with_no_session(self, both_on):
        r = await _send26(_call26("get_task", {"task_id": TASK}))
        _ran(r)
        assert _signed_session(both_on) is None

    async def test_e6_a_valid_mcp_session_id_is_ignored_on_2026(self, both_on):
        sid = agent_signing.mint_mcp_session(KEY, CONN)
        for sent in (sid, agent_signing.mint_mcp_session(KEY, OTHER_CONN)):
            r = await _send26(_call26("get_task", {"task_id": TASK}),
                              extra=[(mcp.SESSION_HEADER, sent)])
            assert r.status_code == 200, r.text
            assert _signed_session(both_on) is None
            assert mcp.SESSION_HEADER.lower() not in {k.lower() for k in r.headers}

    async def test_e7_with_the_sessions_flag_off_every_carrier_is_ignored(
            self, both_on, monkeypatch):
        """The 2026 flag on and the sessions flag off: the header and the
        input do nothing, the input never fails the schema, and
        ``open_session`` is a tool error and is not listed."""
        monkeypatch.setattr(get_settings(), "agent_mcp_sessions_enabled", False)
        handle = agent_signing.mint_mcp_session(KEY, CONN)
        for arguments in ({"task_id": TASK, "session": handle},
                          {"task_id": TASK, "session": "s1.x.y"}):
            r = await _send26(_call26("get_task", arguments), header=OTHER_HEADER_KEY)
            assert r.status_code == 200, r.text
            _ran(r)
            assert _signed_session(both_on) is None
        # A bad header shape is not read either.
        r = await _send26(_call26("get_task", {"task_id": TASK}), header=["x", "y"])
        assert r.status_code == 200, r.text
        # Review: with the sessions flag off, open_session is an unknown tool,
        # as on an older revision.
        opened = await _send26(_call26("open_session", {}))
        assert opened.status_code == 200, opened.text
        assert opened.json()["error"] == {"code": -32602, "message": "Unknown tool"}
        listed = (await _send26(_rpc26("tools/list"))).json()["result"]["tools"]
        assert "open_session" not in {t["name"] for t in listed}
        assert all("session" not in t["inputSchema"].get("properties", {}) for t in listed)

    async def test_e8_a_2025_request_does_not_change(self, both_on):
        """Both flags on. A ``2025-11-25`` request with ``Metorite-Session``
        and a ``session`` argument gets the answers of before: the header is
        not read, the input fails the schema, and ``open_session`` is an
        unknown tool."""
        handle = agent_signing.mint_mcp_session(KEY, CONN)
        r = await _send(_call("get_task", {"task_id": TASK, "session": handle}))
        assert r.status_code == 200, r.text
        result = r.json()["result"]
        assert result["isError"] is True
        assert result["content"][0]["text"] == "The input 'session' is not known."
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=edge_app_module.create_app()),
                base_url=ISSUER) as client:
            plain = await client.post(
                "/mcp", content=json.dumps(_call("get_task", {"task_id": TASK})),
                headers={"authorization": f"Bearer {GOOD}",
                         "content-type": "application/json",
                         "mcp-protocol-version": "2025-11-25",
                         mcp.CLIENT_SESSION_HEADER: HEADER_KEY})
        assert plain.status_code == 200, plain.text
        assert _signed_session(both_on) is None
        unknown = await _send(_call("open_session", {}))
        assert unknown.status_code == 200, unknown.text
        assert unknown.json()["error"] == {"code": -32602, "message": "Unknown tool"}
        listed = (await _send(_rpc("tools/list"))).json()["result"]["tools"]
        assert "open_session" not in {t["name"] for t in listed}

    async def test_e9_open_session_ignores_an_old_handle(self, both_on):
        """A model that sends an old, bad handle to ``open_session`` still
        gets a new one, so a bad handle cannot lock the session out."""
        r = await _send26(_call26("open_session", {"session": "s1.x.y"}))
        assert r.status_code == 200, r.text
        result = r.json()["result"]
        assert result["isError"] is False, result
        assert agent_signing.read_mcp_session(
            result["structuredContent"]["session"], CONN, [KEY]) is not None

    async def test_e13_a_header_and_open_session_agree_on_one_key(self, both_on):
        """Review P1. The client sends the header K1, and the model, which
        cannot see headers, calls ``open_session``. The handle binds K1, so a
        later call with both carriers runs and signs K1, never a 400."""
        opened = await _send26(_call26("open_session", {}), header=HEADER_KEY)
        assert opened.status_code == 200, opened.text
        handle = opened.json()["result"]["structuredContent"]["session"]
        assert handle == agent_signing.mint_mcp_session_for(KEY, CONN, HEADER_KEY)
        assert agent_signing.read_mcp_session(handle, CONN, [KEY]) == HEADER_KEY
        assert both_on.gateway.requests == []
        r = await _send26(_call26("get_task", {"task_id": TASK, "session": handle}),
                          header=HEADER_KEY)
        _ran(r)
        assert _signed_session(both_on) == HEADER_KEY
        # The handle alone, with no header, names the same session.
        r = await _send26(_call26("get_task", {"task_id": TASK, "session": handle}))
        _ran(r)
        assert _signed_session(both_on) == HEADER_KEY

    async def test_e15_the_call_guard_refuses_open_session_with_no_handles(self, both_on):
        """The second layer: ``tools.call`` refuses ``open_session`` unless
        ``Context.handles`` is True, whatever ``mcp.py`` lets through."""
        from agent_edge import bearer

        caller = bearer.Caller(lookup=both_on.tokens[GOOD], scopes=frozenset())
        result = await tools.call(tools.OPEN_SESSION,
                                  tools.Context(caller=caller, key=KEY), {})
        assert result["isError"] is True
        assert result["content"][0]["text"] == tools.TEXT_SESSIONS_OFF
        made = await tools.call(tools.OPEN_SESSION,
                                tools.Context(caller=caller, key=KEY, handles=True), {})
        assert made["isError"] is False


class TestTheMintOfAGivenKey:

    def test_e16_the_two_mints_give_one_shape(self, monkeypatch):
        """``mint_mcp_session`` is ``new_nonce`` plus ``mint_mcp_session_for``,
        byte for byte, so each id of SW-7 stays the same."""
        monkeypatch.setattr(agent_signing, "new_nonce", lambda: HEADER_KEY)
        sid = agent_signing.mint_mcp_session(KEY, CONN)
        assert sid == agent_signing.mint_mcp_session_for(KEY, CONN, HEADER_KEY)
        message = f"mcp-session\ns1\n{CONN}\n{HEADER_KEY}"
        import hashlib
        import hmac

        mac = hmac.new(KEY.encode(), message.encode(), hashlib.sha256).hexdigest()
        assert sid == f"s1.{HEADER_KEY}.{mac}"
        assert agent_signing.read_mcp_session(sid, CONN, [KEY]) == HEADER_KEY

    @pytest.mark.parametrize("bad", ["", "short", HEADER_KEY + "x", "a.b", "s1.x.y"])
    def test_a_given_key_of_another_shape_cannot_mint(self, bad):
        with pytest.raises(ValueError):
            agent_signing.mint_mcp_session_for(KEY, CONN, bad)


# ═══════════════════════════════════════════════════════════════════════════
# Task 2474 (spec §12.5b): the tool-list hint after a release
# ═══════════════════════════════════════════════════════════════════════════
#
# The mutations (R7), each red here. ``T`` is ``agent_edge/tools.py``.
#
# * H1. ``M`` ``_initialize``: leave the fingerprint out of the id.
#   ``test_h1_initialize_carries_the_fingerprint_and_a_match_gets_no_hint``.
# * H2. ``M`` ``_tools_changed``: return True for any id.
#   ``test_h1_...`` and ``test_h3_an_id_with_no_fingerprint_gets_no_hint``.
# * H3. ``T`` ``call``: add the hint to every tool.
#   ``test_h2_an_older_fingerprint_gets_the_hint_in_my_work_and_whoami_only``.
# * H4. ``M`` ``_tools_changed``: read no flag.
#   ``test_h4_with_the_flag_off_no_hint_and_the_id_still_verifies``.
# * H5. ``T`` ``tools_fingerprint``: hash the names only.
#   ``test_h5_the_fingerprint_is_stable_and_follows_the_list``.
# * H6. ``T`` ``offered_fingerprint``: hash all of ``TOOLS``, not the
#   offered list. ``test_h6_a_dark_tool_gives_no_hint_and_its_flag_gives_it``.

#: A fingerprint that no release has: the list of an older release.
OLD_FINGERPRINT = "0" * 12


@pytest.fixture
def hint_on(edge, monkeypatch):  # noqa: F811 — a fixture
    """The sessions flag and the hint flag on, and the answers of
    ``/auth/me`` and of the task list."""
    monkeypatch.setattr(get_settings(), "agent_mcp_sessions_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_mcp_tools_hint_enabled", True)
    edge.gateway.answers[("GET", tools.ME_ROUTE)] = (200, {"email": "m@x.test"})
    # `my_work` reads the member's task list. Each other read of it fails
    # soft on the 404 of the fake gateway.
    edge.gateway.answers[("GET", tools.LIST_TASKS_ROUTE)] = (200, {"rows": []})
    return edge


def _hinted(result: dict[str, Any]) -> bool:
    texts = [part.get("text") for part in result.get("content", [])]
    marked = (result.get("_meta") or {}).get(tools.TOOLS_CHANGED_META_KEY) is True
    assert (tools.TEXT_TOOLS_CHANGED in texts) == marked, result
    return marked


async def _result_of(name: str, arguments: dict[str, Any], sid: str | None) -> dict[str, Any]:
    r = await _send(_call(name, arguments), session=sid)
    assert r.status_code == 200, r.text
    return r.json()["result"]


class TestTheToolsHint:

    def test_the_flag_defaults_off(self) -> None:
        from acb_common.settings import Settings

        assert Settings.model_fields["agent_mcp_tools_hint_enabled"].default is False
        assert agent_oauth.mcp_tools_hint_enabled() is False

    def test_the_capability_stays_list_changed_false(self) -> None:
        """The edge cannot push ``notifications/tools/list_changed``."""
        assert mcp.CAPABILITIES["tools"] == {"listChanged": False}

    def test_h5_the_fingerprint_is_stable_and_follows_the_list(self) -> None:
        now = tools.listed(frozenset({"projects:read"}), organization_id=ORG)
        one = tools.tools_fingerprint(now)
        assert tools.tools_fingerprint(list(reversed(now))) == one
        assert tools.offered_fingerprint({"projects:read"}, ORG) == tools.offered_fingerprint(
            frozenset({"projects:read"}), ORG)
        assert len(one) == tools.TOOLS_FINGERPRINT_CHARS
        added = [*now, {"name": "a_new_tool", "inputSchema": {"type": "object"}}]
        assert tools.tools_fingerprint(added) != one
        changed = [{**e, "inputSchema": {"type": "object", "properties": {"x": {}}}}
                   if e["name"] == "whoami" else e for e in now]
        assert tools.tools_fingerprint(changed) != one
        # A description is not in the fingerprint.
        assert tools.tools_fingerprint([{**e, "description": "other"} for e in now]) == one

    async def test_h1_initialize_carries_the_fingerprint_and_a_match_gets_no_hint(
            self, hint_on):
        sid = await _initialize()
        part = sid.rsplit(".", 1)[1]
        assert len(part) == tools.TOOLS_FINGERPRINT_CHARS and part != OLD_FINGERPRINT
        assert agent_signing.read_mcp_session(sid.rsplit(".", 1)[0], CONN, [KEY])
        for name in ("whoami", "my_work"):
            result = await _result_of(name, {}, sid)
            assert result["isError"] is False, result
            assert not _hinted(result)
            assert "_meta" not in result and len(result["content"]) == 1

    async def test_h2_an_older_fingerprint_gets_the_hint_in_my_work_and_whoami_only(
            self, hint_on):
        sid = f"{agent_signing.mint_mcp_session(KEY, CONN)}.{OLD_FINGERPRINT}"
        for name in ("whoami", "my_work"):
            result = await _result_of(name, {}, sid)
            assert result["isError"] is False, result
            assert _hinted(result)
            # The JSON block and the structured result do not change.
            assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
            assert result["content"][-1] == {"type": "text", "text": tools.TEXT_TOOLS_CHANGED}
        other = await _result_of("set_task_status", {
            "task_id": TASK, "status_id": S_DOING, "expected_version": V1}, sid)
        assert other["isError"] is False, other
        assert not _hinted(other) and "_meta" not in other
        failed = await _result_of("get_task", {"task_id": TASK}, sid)
        assert not _hinted(failed) and "_meta" not in failed
        # The session key still reaches the gateway.
        key = agent_signing.read_mcp_session(sid.rsplit(".", 1)[0], CONN, [KEY])
        assert all(q.headers.get("x-agent-session") == key for q in hint_on.gateway.requests)

    async def test_h3_an_id_with_no_fingerprint_gets_no_hint(self, hint_on):
        """An id of before task 2474 still works, and reads as "unknown"."""
        sid = agent_signing.mint_mcp_session(KEY, CONN)
        for name in ("whoami", "my_work"):
            result = await _result_of(name, {}, sid)
            assert result["isError"] is False, result
            assert not _hinted(result) and "_meta" not in result
        assert hint_on.gateway.requests
        assert all("x-agent-session" in q.headers for q in hint_on.gateway.requests)

    async def test_no_session_id_gets_no_hint(self, hint_on):
        result = await _result_of("whoami", {}, None)
        assert result["isError"] is False and not _hinted(result)

    async def test_h4_with_the_flag_off_no_hint_and_the_id_still_verifies(
            self, hint_on, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_mcp_tools_hint_enabled", False)
        sid = await _initialize()
        assert sid.count(".") == 2, "off, the id is the id of before"
        old = f"{agent_signing.mint_mcp_session(KEY, CONN)}.{OLD_FINGERPRINT}"
        for name in ("whoami", "my_work"):
            result = await _result_of(name, {}, old)
            assert result["isError"] is False, result
            assert not _hinted(result) and "_meta" not in result
        assert all("x-agent-session" in q.headers for q in hint_on.gateway.requests)

    async def test_the_fingerprint_part_never_makes_a_bad_id_good(self, hint_on):
        for bad in (f"{agent_signing.mint_mcp_session(KEY, OTHER_CONN)}.{OLD_FINGERPRINT}",
                    f"{agent_signing.mint_mcp_session(KEY, CONN)}.{'A' * 12}",
                    f"{agent_signing.mint_mcp_session(KEY, CONN)}.{'0' * 11}",
                    f"s1.x.{OLD_FINGERPRINT}"):
            r = await _send(_call("whoami", {}), session=bad)
            assert r.status_code == 404, (bad, r.text)
        assert hint_on.gateway.requests == []

    async def test_h6_a_dark_tool_gives_no_hint_and_its_flag_gives_it(
            self, hint_on, monkeypatch):
        """Review P2. A release merges a tool dark: an older session gets no
        hint, because the tool is not in its list. A flip of the org list
        that shows the tool to this caller gives the hint."""
        import dataclasses

        monkeypatch.setattr(get_settings(), "sequence_marks_orgs", "")
        sid = await _initialize()
        dark = dataclasses.replace(tools.WHOAMI, name="a_dark_tool", marks=True)
        monkeypatch.setitem(tools.TOOLS, dark.name, dark)
        for name in ("whoami", "my_work"):
            result = await _result_of(name, {}, sid)
            assert result["isError"] is False and not _hinted(result), result
        monkeypatch.setattr(get_settings(), "sequence_marks_orgs", "*")
        for name in ("whoami", "my_work"):
            result = await _result_of(name, {}, sid)
            assert result["isError"] is False and _hinted(result), result
