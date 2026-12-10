"""FORGE-W6 — ``attach_task_file`` and the upload link, with no database.

Spec: ``project-docs/specs/metorite_forge.md`` §11.7 and
``project-docs/specs/external_agent_access.md`` §9.5 rule 4. The R8 half is
``test_mcp_edge_file_upload_r8.py``.

The edge app runs in process. The token store and the connection store are
fakes, Redis is a fake under the REAL tenant wrapper, and :class:`_Gateway`
is a fake gateway that reads the form of the upload. So each test runs the
whole door: the link, the checks, the read of the body and the one write.

What this file pins:

* the link: one file, one task, one connection, one use and 10 minutes. The
  store holds a hash of it and never the link itself;
* each refusal: one plain sentence, no request to the gateway and no file. A
  second use, a late use and an unknown link answer alike, byte for byte;
* the race: two uploads of one link send one file;
* the body: the size of the promise and no more, a read limit, the slots of
  one organization, and no read for a body with no length;
* the key: the same ``idempotency_key`` gives the first file again;
* the logs: no line, no error and no gateway request holds the link.

Run::

    uv run pytest tests/unit/test_mcp_edge_file_upload.py -q

**The mutations (R7).** ``E`` is ``apps/services/agent_edge/agent_edge`` and
``L`` is ``packages/acb_auth/acb_auth/agent_upload_link.py``.

* F1. ``L`` ``take``: ``get`` in place of ``getdel``.
  ``test_f1_a_second_use_is_refused`` and
  ``test_f1_two_uploads_of_one_link_send_one_file``.
* F2. ``L`` ``organization_of``: no check of the tag.
  ``test_f2_a_link_with_another_tag_never_reaches_the_store``.
* F3. ``E/file_upload.py`` ``_serve``: no compare of the declared size.
  ``test_f3_a_wrong_declared_size_reads_no_byte``.
* F4. ``E/file_upload.py`` ``_read``: no stop at the cap.
  ``test_f4_the_read_stops_at_the_promised_size``.
* F5. ``E/file_upload.py`` ``_serve``: no ``read_live_connection``.
  ``test_f5_a_revoked_connection_is_refused``.
* F6. ``E/tools.py`` ``attach_sent_file``: no claim of the slot.
  ``test_f6_two_links_of_one_key_send_one_file``.
* F7. ``L`` ``keep``: no count. ``test_f7_a_connection_holds_thirty_links``.
* F8. ``E/file_upload.py``: log the link. ``test_f8_no_log_line_holds_the_link``.
* F9. ``gateway/routes/projects/attachments.py`` ``_agent_type``: return the
  declared type. ``test_f9_the_gateway_decides_the_type_of_an_agent_file``.

The fix round of the review adds ``test_p2_*`` (the slot of a connection and
the first bytes), ``test_p3_*`` (the bytes of a day), ``test_p4_*`` (the end in
the link) and ``test_p5_*`` (three rules of the write).
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import dataclasses
import hashlib
import io
import json
import logging
import pathlib
import re
import uuid
import zipfile
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("sqlalchemy")

from acb_auth import agent_oauth, agent_signing, agent_tokens
from acb_auth import agent_upload_link as links
from acb_common import file_probe, get_settings
from agent_edge import app as edge_app_module
from agent_edge import file_upload, gateway_client, idempotency, mcp, prompts, tools

from tests.unit import test_mcp_edge_task_writes as tw
from tests.unit import test_mcp_edge_writes as w
from tests.unit.test_mcp_edge_attachment import TINY_PNG
from tests.unit.test_mcp_edge_writes import (
    CONN,
    GOOD,
    ISSUER,
    KEY,
    ORG,
    TASK,
    _rpc,
    _text,
    _tool,
    _uuid,
)
from tests.unit.test_mcp_upload_image_limits import parts

REPO = pathlib.Path(__file__).resolve().parents[2]
UPLOAD_PATH = f"/projects/tasks/{TASK}/attachments"
TASK_PATH = f"/projects/tasks/{TASK}"
ORG_B = "99999999-2222-4333-8444-555555555555"
CONN_2 = "bbbbbbbb-bbbb-4ccc-8ddd-eeeeeeeeeeee"
CONN_B = "cccccccc-bbbb-4ccc-8ddd-eeeeeeeeeeee"
PDF = b"%PDF-1.7\n" + b"x" * 300
LINK_RE = re.compile(r"mul_[A-Za-z0-9_-]{112}")


def _zip(name: str = "word/document.xml") -> bytes:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as z:
        z.writestr(name, "x")
    return held.getvalue()


OLE = bytes.fromhex("d0cf11e0a1b11ae1") + b"\x00" * 64


class _Redis(tw._FakeRedis):
    """The fake of the write tests, with ``GETDEL``. The loop may run another
    caller before the take, as on a real server."""

    async def getdel(self, name: str) -> str | None:
        self._check("getdel", name)
        await asyncio.sleep(0)
        found = self._live(name)
        self.store.pop(name, None)
        return found[0] if found else None

    async def decrby(self, name: str, amount: int = 1) -> int:
        self._check("decrby", name)
        found = self._live(name)
        value = (int(found[0]) if found else 0) - amount
        self.store[name] = (str(value), found[1] if found else None)
        return value


class _Gateway:
    """The fake gateway: the task, its file list and the upload."""

    def __init__(self) -> None:
        self.requests: list[SimpleNamespace] = []
        self.answer: tuple[int, Any] | None = None
        self.task: tuple[int, Any] = (200, {"id": TASK, "title": "x"})
        self.rows: list[dict[str, Any]] = []
        self.hold: asyncio.Event | None = None

    async def __call__(self, scope, receive, send) -> None:
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        self.requests.append(SimpleNamespace(
            method=scope["method"], path=scope["path"], headers=headers, body=body,
            query=scope["query_string"].decode("ascii")))
        pair = (scope["method"], scope["path"])
        status, payload = 404, {"detail": "Not Found"}
        if pair == ("GET", TASK_PATH):
            status, payload = self.task
        elif pair == ("GET", UPLOAD_PATH):
            status, payload = 200, {"rows": self.rows, "total": len(self.rows)}
        elif pair == ("POST", UPLOAD_PATH):
            if self.hold is not None:
                await self.hold.wait()
            if self.answer is not None:
                status, payload = self.answer
            else:
                (part,) = parts(body, headers["content-type"])
                row = {"attachment_id": _uuid(9900 + len(self.rows)), "name": part["filename"],
                       "mime": part["type"], "size": len(part["data"]),
                       "added_by": "m@x.test", "kind": "file", "url": "/api/x"}
                self.rows.append({**row, "created_at": "2026-12-10T00:00:00+00:00"})
                status, payload = 201, row
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": json.dumps(payload).encode()})

    def uploads(self) -> list[SimpleNamespace]:
        return [r for r in self.requests if r.method == "POST"]


def _lookup(connection: str = CONN, org: str = ORG) -> agent_tokens.TokenLookup:
    return dataclasses.replace(w._lookup(), connection_id=connection, organization_id=org,
                               connection_client_id="https://client.example/meta.json")


def _live_of(connection: str, org: str) -> agent_tokens.LiveConnection:
    return agent_tokens.LiveConnection(
        connection_id=connection, organization_id=org, member_email="m@x.test",
        client_origin=w.ORIGIN, scopes=w.WRITE_SCOPES, pinned_projects=(),
        include_personal=False, client_id="https://client.example/meta.json")


@pytest.fixture
def world(monkeypatch) -> SimpleNamespace:
    """The edge with the flag on, two connections of ORG and one of ORG_B."""
    from acb_common import tenant_redis
    from acb_common.tenant_redis import TenantRedis

    redis = _Redis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(redis))
    tokens = {GOOD: _lookup(), "second": _lookup(CONN_2), "other-org": _lookup(CONN_B, ORG_B)}
    live: dict[tuple[str, str], agent_tokens.LiveConnection | None] = {
        (ORG, CONN): _live_of(CONN, ORG), (ORG, CONN_2): _live_of(CONN_2, ORG),
        (ORG_B, CONN_B): _live_of(CONN_B, ORG_B)}
    asked: list[tuple[str, str]] = []

    async def lookup(raw: str, *, kind: str = "access"):
        return tokens.get(raw)

    async def read_live(organization_id: str, connection_id: str):
        asked.append((organization_id, connection_id))
        return live.get((organization_id, connection_id))

    monkeypatch.setattr(agent_tokens, "lookup_token", lookup)
    monkeypatch.setattr(agent_tokens, "read_live_connection", read_live)
    settings = get_settings()
    for name, value in (
            ("agent_access_enabled", True), ("agent_access_writes_enabled", True),
            ("agent_access_orgs", "*"), ("agent_edge_signing_key", KEY),
            ("agent_edge_signing_key_previous", ""), ("agent_issuer", ISSUER),
            ("agent_resource", w.RESOURCE), ("agent_edge_gateway_url", "http://gw.test"),
            ("mcp_file_upload_orgs", "*"), ("mcp_image_upload_orgs", ""),
            ("agent_runs_enabled", False)):
        monkeypatch.setattr(settings, name, value)
    gateway = _Gateway()
    with gateway_client.use_transport(httpx.ASGITransport(app=gateway)):
        yield SimpleNamespace(gateway=gateway, redis=redis, live=live, asked=asked,
                              settings=settings, tokens=tokens)
    assert file_upload.slots_free(), "an upload kept its slot"


_N = [0]


def _args(data: bytes = PDF, *, name: str = "report.pdf", key: str | None = None,
          **kw: Any) -> dict[str, Any]:
    _N[0] += 1
    return {"task_id": TASK, "filename": name, "size_bytes": len(data),
            "idempotency_key": key or f"file-key-{_N[0]:06d}", **kw}


async def _ask(args: dict[str, Any] | None = None, token: str = GOOD) -> dict[str, Any]:
    """One call of the tool: the structured result."""
    result = await _tool("attach_task_file", args or _args(), token)
    assert result["isError"] is False, result
    return result["structuredContent"]


def _link_of(made: dict[str, Any]) -> str:
    found = LINK_RE.search(made["upload"]["curl"])
    assert found, made
    return found.group(0)


async def _link(args: dict[str, Any] | None = None, token: str = GOOD) -> str:
    return _link_of(await _ask(args, token))


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=edge_app_module.create_app()), base_url=ISSUER)


async def _send(link: str | None, data: Any = PDF, *, headers: dict[str, str] | None = None,
                query: str = "", method: str = "POST") -> httpx.Response:
    sent = {} if link is None else {"authorization": f"Bearer {link}"}
    sent.update(headers or {})
    async with _client() as client:
        return await client.request(method, file_upload.PATH + query, content=data,
                                    headers=sent)


def _error(r: httpx.Response) -> str:
    body = r.json()
    assert set(body) == {"error"}, body
    return body["error"]


async def _refused(r: httpx.Response, gateway: _Gateway, status: int, text: str) -> None:
    assert (r.status_code, _error(r)) == (status, text), r.text
    assert gateway.uploads() == [], "a refused upload reached the gateway"


async def _raw(link: str, length: int, chunks: list[bytes | None], *,
               more: bool = False, stall: bool = False,
               pause: float = 0.0) -> tuple[int, bytes, int]:
    """One POST at the ASGI level: ``(status, body, reads)``. ``None`` in
    *chunks* is a client that went away. With *more*, the last chunk says that
    more comes. With *stall*, nothing comes after the last chunk. *pause* is
    the wait before each chunk but the first."""
    reads = 0
    out: dict[str, Any] = {"status": 0, "body": b""}

    async def receive() -> dict[str, Any]:
        nonlocal reads
        if reads >= len(chunks):
            if stall:
                await asyncio.sleep(3600)
            return {"type": "http.disconnect"}
        chunk = chunks[reads]
        if reads:
            await asyncio.sleep(pause)
        reads += 1
        if chunk is None:
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": chunk,
                "more_body": more or stall or reads < len(chunks)}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            out["status"] = message["status"]
        elif message["type"] == "http.response.body":
            out["body"] += message.get("body", b"")

    await edge_app_module.create_app()({
        "type": "http", "method": "POST", "path": file_upload.PATH, "raw_path": b"",
        "query_string": b"", "scheme": "https", "http_version": "1.1", "root_path": "",
        "headers": [(b"host", b"mcp.metorite.com"),
                    (b"authorization", f"Bearer {link}".encode()),
                    (b"content-length", str(length).encode())],
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8091)}, receive, send)
    return out["status"], out["body"], reads


# ── The link ────────────────────────────────────────────────────────────────


class TestTheLink:

    async def test_a_call_gives_one_link_and_two_commands_and_sends_no_file(self, world):
        made = await _ask(_args(name="Q4 report.pdf"))
        assert set(made) == {"attachment", "created", "upload"}
        assert made["attachment"] is None and made["created"] is True
        up = made["upload"]
        assert set(up) == {"url", "expires_at", "expires_in_seconds", "curl", "powershell"}
        assert up["url"] == f"{ISSUER}{file_upload.PATH}"
        assert up["expires_in_seconds"] == 600 == links.LINK_TTL_S
        link = _link_of(made)
        assert up["curl"] == (
            "curl -sS -X POST --data-binary '@./Q4 report.pdf'"
            f" -H 'Authorization: Bearer {link}'"
            f" -H 'Content-Type: application/octet-stream' '{up['url']}'")
        assert up["powershell"] == (
            "curl.exe -sS -X POST --data-binary '@.\\Q4 report.pdf'"
            f" -H 'Authorization: Bearer {link}'"
            f" -H 'Content-Type: application/octet-stream' '{up['url']}'")
        assert link not in up["url"] and "?" not in up["url"]
        assert [(r.method, r.path) for r in world.gateway.requests] == [("GET", TASK_PATH)]

    async def test_two_links_never_equal_each_other(self, world):
        assert len({await _link() for _ in range(5)}) == 5

    async def test_the_store_holds_a_hash_and_never_the_link(self, world):
        link = await _link()
        dump = json.dumps({k: v[0] for k, v in world.redis.store.items()})
        assert link not in dump and link[4:] not in dump
        assert hashlib.sha256(link.encode()).hexdigest() in dump
        assert all(k.startswith(f"cc:{ORG}:") for k in world.redis.store)

    async def test_the_file_goes_to_the_one_route_of_the_gateway(self, world):
        link = await _link()
        r = await _send(link)
        assert r.status_code == 200, r.text
        assert r.json() == {"attached": True, "attachment_id": _uuid(9900), "size": len(PDF)}
        (sent,) = world.gateway.uploads()
        assert sent.path == UPLOAD_PATH and sent.query == ""
        (part,) = parts(sent.body, sent.headers["content-type"])
        assert part == {"name": "file", "filename": "report.pdf", "type": "application/pdf",
                        "data": PDF}
        assert sent.headers["x-agent-connection"] == f"{ORG}.{CONN}"
        assert sent.headers["x-actor-via"] == "mcp:client.example:meta"
        # The signature covers the bytes, as branch 0 checks it.
        canonical = agent_signing.canonical_string(
            timestamp=sent.headers["x-agent-timestamp"], organization_id=ORG,
            connection_id=CONN, actor_via=sent.headers["x-actor-via"], method="POST",
            path=UPLOAD_PATH, body=sent.body, nonce=sent.headers["x-agent-nonce"])
        assert agent_signing.verify(sent.headers["x-agent-signature"], canonical,
                                    agent_signing.usable_keys())
        assert "authorization" not in sent.headers

    async def test_the_session_of_the_call_signs_the_upload_too(self, world):
        """The write fence of SW-16b reads the session, so the link keeps it."""
        session = agent_signing.new_nonce()
        ctx = tools.Context(
            caller=SimpleNamespace(lookup=_lookup(), scopes=frozenset(w.WRITE_SCOPES)),
            key=KEY, session=session)
        made = await tools._attach_task_file(ctx, _args())
        assert (await _send(_link_of(made))).status_code == 200
        (sent,) = world.gateway.uploads()
        assert sent.headers["x-agent-session"] == session

    async def test_a_link_of_the_last_signing_key_still_works_after_a_rotation(
            self, world, monkeypatch):
        link = await _link()
        monkeypatch.setattr(world.settings, "agent_edge_signing_key_previous", KEY)
        monkeypatch.setattr(world.settings, "agent_edge_signing_key", "n" * 40)
        assert (await _send(link)).status_code == 200


# ── Each refusal ────────────────────────────────────────────────────────────


class TestALinkThatDoesNotWork:
    """One answer for a used, a late, an unknown and a forged link."""

    async def test_f1_a_second_use_is_refused(self, world):
        link = await _link()
        assert (await _send(link)).status_code == 200
        r = await _send(link)
        assert (r.status_code, _error(r)) == (404, file_upload.TEXT_LINK_BAD)
        assert len(world.gateway.uploads()) == 1

    async def test_f1_two_uploads_of_one_link_send_one_file(self, world, monkeypatch):
        """Two slots, so the spend alone decides."""
        monkeypatch.setattr(file_upload, "UPLOADS_PER_CONNECTION", 2)
        link = await _link()
        a, b = await asyncio.gather(_send(link), _send(link))
        assert sorted((a.status_code, b.status_code)) == [200, 404]
        assert len(world.gateway.uploads()) == 1

    async def test_a_late_use_is_refused(self, world):
        link = await _link()
        world.redis.now += links.LINK_TTL_S
        await _refused(await _send(link), world.gateway, 404, file_upload.TEXT_LINK_BAD)

    async def test_p4_a_late_link_costs_no_slot_and_no_redis_call(self, world, monkeypatch):
        """The end sits in the link, so the door needs no store to refuse it.
        The store still holds the record here."""
        link = await _link()
        now = links.time.time()
        monkeypatch.setattr(links, "time", SimpleNamespace(
            time=lambda: now + links.LINK_TTL_S + 1))
        monkeypatch.setattr(file_upload, "UPLOADS_AT_ONCE", 0)
        before = len(world.redis.calls)
        await _refused(await _send(link), world.gateway, 404, file_upload.TEXT_LINK_BAD)
        assert len(world.redis.calls) == before

    async def test_each_bad_link_gives_the_same_answer(self, world):
        used = await _link()
        assert (await _send(used)).status_code == 200
        late = await _link()
        world.redis.now += links.LINK_TTL_S + 1
        unknown = links.new_link(KEY, ORG, CONN)
        forged = links.new_link("z" * 40, ORG, CONN)
        answers = [await _send(x) for x in (
            used, late, unknown, forged, "mul_short", "x" * 5000, GOOD, None)]
        assert {(r.status_code, r.content) for r in answers} == {
            (404, answers[0].content)}, [r.text for r in answers]
        assert {tuple(sorted(r.headers.items())) for r in answers} == {
            tuple(sorted(answers[0].headers.items()))}

    async def test_f2_a_link_with_another_tag_never_reaches_the_store(self, world):
        link = await _link()
        assert links.read_link(link, [KEY]) == links.Link(ORG, CONN)
        raw = bytearray(base64.urlsafe_b64decode(link[4:]))
        raw[-1] ^= 1
        swapped = "mul_" + base64.urlsafe_b64encode(bytes(raw)).decode()
        before = len(world.redis.calls)
        for bad in (swapped, links.new_link("z" * 40, ORG, CONN)):
            await _refused(await _send(bad), world.gateway, 404, file_upload.TEXT_LINK_BAD)
        assert len(world.redis.calls) == before

    @pytest.mark.parametrize("at,value", [
        (0, uuid.UUID(ORG_B).bytes), (16, uuid.UUID(CONN_2).bytes),
        (32, (2**32 - 1).to_bytes(4, "big")),
    ], ids=["organization", "connection", "end"])
    async def test_nobody_can_change_the_head_of_a_link(self, world, at, value):
        """The organization, the connection and the end sit under the tag."""
        link = await _link()
        raw = bytearray(base64.urlsafe_b64decode(link[4:]))
        raw[at:at + len(value)] = value
        moved = "mul_" + base64.urlsafe_b64encode(bytes(raw)).decode()
        await _refused(await _send(moved), world.gateway, 404, file_upload.TEXT_LINK_BAD)
        assert (await _send(link)).status_code == 200

    async def test_two_authorization_headers_are_refused(self, world):
        link = await _link()
        async with _client() as client:
            r = await client.post(file_upload.PATH, content=PDF, headers=[
                ("authorization", f"Bearer {link}"), ("authorization", f"Bearer {link}")])
        await _refused(r, world.gateway, 404, file_upload.TEXT_LINK_BAD)

    async def test_a_link_in_the_query_is_refused(self, world):
        link = await _link()
        r = await _send(None, query=f"?link={link}")
        await _refused(r, world.gateway, 400, file_upload.TEXT_NO_QUERY)
        assert link not in r.text

    async def test_a_link_is_no_token_of_the_mcp_door(self, world):
        link = await _link()
        async with _client() as client:
            r = await client.post("/mcp", content=json.dumps(_rpc("tools/list")), headers={
                "authorization": f"Bearer {link}", "content-type": "application/json"})
        assert r.status_code == 401

    @pytest.mark.parametrize("method", ["GET", "PUT", "PATCH", "DELETE", "OPTIONS"])
    async def test_another_method_is_refused(self, world, method):
        link = await _link()
        r = await _send(link, method=method)
        assert r.status_code == 405 and world.gateway.uploads() == []


class TestTheSize:

    @pytest.mark.parametrize("off", [-1, 1], ids=["shorter", "longer"])
    async def test_f3_a_wrong_declared_size_is_refused(self, world, off):
        link = await _link()
        await _refused(await _send(link, PDF[:-1] if off < 0 else PDF + b"x"),
                       world.gateway, 400, file_upload.TEXT_FILE_SIZE)
        # The link is spent: one use is one use.
        await _refused(await _send(link), world.gateway, 404, file_upload.TEXT_LINK_BAD)

    @pytest.mark.parametrize("off", [-1, 1], ids=["shorter", "longer"])
    async def test_f3_a_wrong_declared_size_reads_no_byte(self, world, off):
        link = await _link()
        status, _, reads = await _raw(link, len(PDF) + off, [PDF])
        assert (status, reads) == (400, 0)
        assert world.asked == [], "the size comes before the connection"

    async def test_a_body_with_no_length_is_refused_and_the_link_survives(self, world):
        link = await _link()

        async def chunks():
            yield PDF
        r = await _send(link, chunks())
        await _refused(r, world.gateway, 411, file_upload.TEXT_NO_LENGTH)
        assert (await _send(link)).status_code == 200

    @pytest.mark.parametrize("value", ["-1", "abc", "1.5", "0", "+309", "1_0", "٣"])
    async def test_a_bad_length_is_refused(self, value):
        with pytest.raises(file_upload._Refused):
            file_upload._declared(SimpleNamespace(headers=_Headers([value])))

    async def test_two_lengths_are_refused(self):
        with pytest.raises(file_upload._Refused):
            file_upload._declared(SimpleNamespace(headers=_Headers(["10", "20"])))

    async def test_a_length_over_the_cap_is_413_and_reads_nothing(self, world):
        link = await _link()
        status, body, reads = await _raw(link, agent_oauth.AGENT_FILE_MAX_BYTES + 1, [PDF])
        assert status == 413 and json.loads(body) == {"error": tools.TEXT_FILE_TOO_LARGE}
        assert reads == 0

    async def test_f4_the_read_stops_at_the_promised_size(self, world):
        """A body that lies about its length: 300 chunks for a promise of one."""
        link = await _link(_args(b"x" * 1000, name="a.txt"))
        status, body, reads = await _raw(link, 1000, [b"x" * 700] * 300, more=True)
        assert status == 400 and json.loads(body) == {"error": file_upload.TEXT_FILE_SIZE}
        assert reads == 2
        assert world.gateway.uploads() == []

    async def test_a_body_that_ends_early_is_refused(self, world):
        link = await _link()
        status, body, _ = await _raw(link, len(PDF), [PDF[:10]])
        assert status == 400 and json.loads(body) == {"error": file_upload.TEXT_FILE_SIZE}
        assert world.gateway.uploads() == []

    async def test_a_client_that_goes_away_sends_no_file(self, world):
        link = await _link()
        await _raw(link, len(PDF), [PDF[:10], None])
        assert world.gateway.uploads() == []

    @pytest.mark.parametrize("size", [0, -1, 10 * 1024 * 1024 + 1])
    async def test_a_promise_outside_the_cap_gives_no_link(self, world, size):
        result = await _tool("attach_task_file", {**_args(), "size_bytes": size})
        assert "size_bytes" in _text(result)
        assert world.gateway.requests == []

    async def test_a_promise_of_exactly_the_cap_goes_through(self, world):
        data = b"%PDF-" + b"x" * (agent_oauth.AGENT_FILE_MAX_BYTES - 5)
        r = await _send(await _link(_args(data)), data)
        assert r.status_code == 200, r.text
        (sent,) = world.gateway.uploads()
        assert parts(sent.body, sent.headers["content-type"])[0]["data"] == data

    def test_the_cap_is_what_a_member_may_upload(self):
        from gateway.routes.projects import attachments as projects
        from gateway.routes.tasks import attachments as tasks

        assert agent_oauth.AGENT_FILE_MAX_BYTES == min(
            tasks._MAX_BYTES, projects._TASK_ATTACHMENT_BUDGET) == 10 * 1024 * 1024

    async def test_a_wrong_sha256_is_refused(self, world):
        link = await _link(_args(sha256=hashlib.sha256(b"other").hexdigest()))
        await _refused(await _send(link), world.gateway, 400, tools.TEXT_FILE_SHA256)

    async def test_the_right_sha256_in_upper_case_passes(self, world):
        link = await _link(_args(sha256=hashlib.sha256(PDF).hexdigest().upper()))
        assert (await _send(link)).status_code == 200


class _Headers:
    def __init__(self, lengths: list[str]) -> None:
        self._lengths = lengths

    def getlist(self, name: str) -> list[str]:
        return self._lengths if name == "content-length" else []


class TestTheSlots:
    """A slow or endless body holds no worker."""

    async def test_a_slow_body_is_408_and_gives_its_slot_back(self, world, monkeypatch):
        monkeypatch.setattr(file_upload, "BODY_TIMEOUT_S", 0.05)
        link = await _link()
        status, body, _ = await asyncio.wait_for(
            _raw(link, len(PDF), [PDF[:10]], stall=True), 5)
        assert status == 408 and json.loads(body) == {"error": file_upload.TEXT_FILE_SLOW}
        assert file_upload.slots_free()
        assert world.gateway.uploads() == []

    async def test_one_organization_never_holds_every_slot(self, world, monkeypatch):
        monkeypatch.setattr(file_upload, "BODY_TIMEOUT_S", 0.5)
        assert file_upload.UPLOADS_PER_ORG < file_upload.UPLOADS_AT_ONCE
        assert file_upload.UPLOADS_PER_ORG == 2
        slow = [asyncio.create_task(_raw(await _link(token=who), len(PDF), [PDF[:10]],
                                         stall=True)) for who in (GOOD, "second")]
        await asyncio.sleep(0.05)
        link, other = await _link(), await _link(token="other-org")
        r = await _send(link)
        assert (r.status_code, _error(r)) == (503, file_upload.TEXT_FILES_BUSY)
        assert r.headers["retry-after"] == str(file_upload.BUSY_RETRY_AFTER_S)
        assert (await _send(other)).status_code == 200
        assert [s for s, _, _ in await asyncio.gather(*slow)] == [408] * len(slow)
        # A busy answer spends no link.
        assert (await _send(link)).status_code == 200

    async def test_the_edge_holds_four_uploads_at_most(self, world, monkeypatch):
        monkeypatch.setattr(file_upload, "BODY_TIMEOUT_S", 0.5)
        monkeypatch.setattr(file_upload, "UPLOADS_PER_ORG", 99)
        monkeypatch.setattr(file_upload, "UPLOADS_PER_CONNECTION", 99)
        slow = [asyncio.create_task(_raw(await _link(), len(PDF), [PDF[:10]], stall=True))
                for _ in range(file_upload.UPLOADS_AT_ONCE)]
        await asyncio.sleep(0.05)
        r = await _send(await _link(token="other-org"))
        assert r.status_code == 503
        await asyncio.gather(*slow)

    async def test_a_bad_link_never_waits_for_a_slot(self, world, monkeypatch):
        monkeypatch.setattr(file_upload, "UPLOADS_AT_ONCE", 0)
        r = await _send(links.new_link("z" * 40, ORG, CONN))
        assert r.status_code == 404

    async def test_p2_one_connection_sends_one_file_at_a_time(self, world, monkeypatch):
        monkeypatch.setattr(file_upload, "BODY_TIMEOUT_S", 0.5)
        assert file_upload.UPLOADS_PER_CONNECTION == 1
        slow = asyncio.create_task(_raw(await _link(), len(PDF), [PDF[:10]], stall=True))
        await asyncio.sleep(0.05)
        mine, other = await _link(), await _link(token="second")
        r = await _send(mine)
        assert (r.status_code, _error(r)) == (503, file_upload.TEXT_FILES_BUSY)
        assert (await _send(other)).status_code == 200
        assert (await slow)[0] == 408
        assert (await _send(mine)).status_code == 200

    async def test_p2_a_body_that_never_starts_is_408(self, world, monkeypatch):
        assert file_upload.FIRST_BYTES_TIMEOUT_S == 10
        monkeypatch.setattr(file_upload, "FIRST_BYTES_TIMEOUT_S", 0.05)
        status, body, _ = await asyncio.wait_for(
            _raw(await _link(), len(PDF), [], stall=True), 5)
        assert status == 408 and json.loads(body) == {"error": file_upload.TEXT_FILE_SLOW}

    async def test_p2_the_first_limit_ends_with_the_first_byte(self, world, monkeypatch):
        monkeypatch.setattr(file_upload, "FIRST_BYTES_TIMEOUT_S", 0.05)
        status, body, _ = await _raw(await _link(), len(PDF), [PDF[:10], PDF[10:]], pause=0.2)
        assert status == 200, body


class TestTheName:

    @pytest.mark.parametrize("name", [
        "../x.pdf", "a/b.pdf", "a\\b.pdf", "x\r\nX: y.pdf", "x\n.pdf", "x.pdf\n", "x'.pdf",
        'x".pdf', "x`id`.pdf", "$(id).pdf", "x;y.pdf", ".pdf", "..pdf", "x" * 121 + ".pdf",
        "", "é.pdf", "x\x00.pdf", "@x.pdf", "{a,b}.pdf", "[1-9].pdf",
    ])
    async def test_a_name_of_another_shape_gives_no_link(self, world, name):
        result = await _tool("attach_task_file", _args(name=name))
        assert "filename" in _text(result)
        assert world.gateway.requests == [] and world.redis.store == {}

    @pytest.mark.parametrize("name", [
        "x.exe", "x.svg", "x.svgz", "x.html", "x.htm", "x.sh", "x.js", "x.pdf.exe", "pdf",
        "x.docm", "x.pdf ", "x.pdf.", "x.xml", "x.tar", "x.gz", "x.webm",
    ])
    async def test_a_type_outside_the_list_gives_no_link(self, world, name):
        result = await _tool("attach_task_file", _args(name=name))
        assert _text(result) == tools.TEXT_FILE_TYPE
        assert world.gateway.requests == [] and world.redis.store == {}

    async def test_the_upload_takes_no_name(self, world):
        """The name is in the link, so the body and the headers change nothing."""
        link = await _link()
        r = await _send(link, headers={
            "content-disposition": 'attachment; filename="evil.html"',
            "content-type": "text/html", "x-filename": "evil.html"})
        assert r.status_code == 200
        (sent,) = world.gateway.uploads()
        (part,) = parts(sent.body, sent.headers["content-type"])
        assert (part["filename"], part["type"]) == ("report.pdf", "application/pdf")


class TestTheType:
    """The first bytes decide, where a type has them."""

    @pytest.mark.parametrize("name,data", [
        ("x.pdf", b"<html>%PDF-1.7"), ("x.pdf", TINY_PNG), ("x.pptx", PDF), ("x.docx", OLE),
        ("x.xls", _zip()), ("x.zip", b"MZ" + b"\x00" * 60), ("x.png", PDF),
        ("x.txt", b"MZ\x90\x00\x03\x00"), ("x.csv", b"PK\x03\x04\x00\x00"), ("x.md", TINY_PNG),
    ], ids=lambda v: v if isinstance(v, str) else "")
    async def test_bytes_of_another_type_are_refused(self, world, name, data):
        link = await _link(_args(data, name=name))
        await _refused(await _send(link, data), world.gateway, 415, tools.TEXT_FILE_BYTES)

    @pytest.mark.parametrize("name,data,mime", [
        ("x.pdf", PDF, "application/pdf"), ("X.PDF", PDF, "application/pdf"),
        ("x.pptx", _zip(), file_probe.AGENT_FILE_TYPES["pptx"]),
        ("x.docx", _zip(), file_probe.AGENT_FILE_TYPES["docx"]),
        ("x.xlsx", _zip(), file_probe.AGENT_FILE_TYPES["xlsx"]),
        ("x.ppt", OLE, "application/vnd.ms-powerpoint"), ("x.doc", OLE, "application/msword"),
        ("x.xls", OLE, "application/vnd.ms-excel"), ("x.zip", _zip(), "application/zip"),
        ("x.odt", _zip(), file_probe.AGENT_FILE_TYPES["odt"]),
        ("x.ods", _zip(), file_probe.AGENT_FILE_TYPES["ods"]),
        ("x.odp", _zip(), file_probe.AGENT_FILE_TYPES["odp"]),
        ("x.csv", b"a,b\n1,2\n", "text/csv"), ("x.tsv", b"a\tb\n", "text/tab-separated-values"),
        ("x.md", "# Überschrift\n".encode(), "text/markdown"), ("x.txt", b"hello", "text/plain"),
        ("x.txt", "hi".encode("utf-16"), "text/plain"),
        ("x.json", b"{}", "application/json"), ("x.png", TINY_PNG, "image/png"),
        ("x.jpg", TINY_PNG, "image/png"),
    ], ids=lambda v: v if isinstance(v, str) else "")
    async def test_each_type_of_the_list_goes_through(self, world, name, data, mime):
        r = await _send(await _link(_args(data, name=name)), data)
        assert r.status_code == 200, r.text
        (sent,) = world.gateway.uploads()
        assert parts(sent.body, sent.headers["content-type"])[0]["type"] == mime

    def test_the_list_is_closed(self):
        assert set(file_probe.AGENT_FILE_TYPES) == {
            "pdf", "pptx", "ppt", "docx", "doc", "xlsx", "xls", "csv", "tsv", "md", "txt",
            "json", "zip", "odt", "ods", "odp", "png", "jpg", "jpeg", "gif", "webp"}
        words = re.findall(r"[a-z]+", tools.UPLOAD_FILE_WORDS)
        assert set(words) | {"jpeg"} >= set(file_probe.AGENT_FILE_TYPES)
        assert not any("html" in m or "svg" in m or "script" in m
                       for m in file_probe.AGENT_FILE_TYPES.values())

    def test_no_type_of_the_list_is_blocked_for_a_member(self):
        from gateway.routes.tasks.attachments import _BLOCKED_EXT

        assert not {f".{e}" for e in file_probe.AGENT_FILE_TYPES} & _BLOCKED_EXT

    def test_the_server_opens_no_new_type_in_the_browser(self):
        """Only a raster image and a PDF are safelisted to show in place. Each
        other type of the list downloads."""
        from gateway.routes.projects.attachments import _INLINE_MIMES

        inline = {e for e, m in file_probe.AGENT_FILE_TYPES.items() if m in _INLINE_MIMES}
        assert inline == {"pdf", "png", "jpg", "jpeg", "gif", "webp"}


class TestTheChecksAtTheUpload:
    """The link carries no right. The server asks again when the file comes."""

    async def test_f5_a_revoked_connection_is_refused(self, world):
        link = await _link()
        world.live[(ORG, CONN)] = None
        await _refused(await _send(link), world.gateway, 403, file_upload.TEXT_CONNECTION_OFF)
        assert world.asked == [(ORG, CONN)]

    async def test_a_revoked_connection_is_refused_before_the_read(self, world):
        link = await _link()
        world.live[(ORG, CONN)] = None
        status, _, reads = await _raw(link, len(PDF), [PDF])
        assert (status, reads) == (403, 0)

    async def test_a_connection_of_another_organization_is_refused(self, world):
        link = await _link()
        world.live[(ORG, CONN)] = _live_of(CONN, ORG_B)
        await _refused(await _send(link), world.gateway, 403, file_upload.TEXT_CONNECTION_OFF)

    async def test_the_write_is_signed_for_the_connection_as_it_is_now(self, world):
        link = await _link()
        world.live[(ORG, CONN)] = dataclasses.replace(
            _live_of(CONN, ORG), client_origin="https://new.example")
        await _send(link)
        (sent,) = world.gateway.uploads()
        assert sent.headers["x-actor-via"].startswith("mcp:new.example")

    @pytest.mark.parametrize("answer,status,text", [
        ((401, {"detail": "Authentication required"}), 403, "TEXT_CONNECTION_OFF"),
        ((404, {"detail": "Task not found"}), 400, "TEXT_TASK_NOT_FOUND"),
        ((409, {"detail": tools.TEXT_PROJECT_ARCHIVED}), 400, "TEXT_PROJECT_ARCHIVED"),
        ((403, {"detail": {"error": tools.WRITE_FENCE_CODE}}), 400, "TEXT_WRITE_FENCE"),
        ((403, {"detail": agent_oauth.WRITES_DISABLED_CODE}), 400, "TEXT_WRITES_OFF"),
        ((404, {"detail": agent_oauth.IMAGE_UPLOAD_OFF}), 400, "TEXT_FILES_OFF"),
        ((413, {"detail": agent_oauth.AGENT_FILE_TOO_LARGE}), 400, "TEXT_FILE_TOO_LARGE"),
        ((413, {"detail": agent_oauth.AGENT_IMAGE_TOO_LARGE}), 400, "TEXT_FILE_TOO_LARGE"),
        ((413, {"detail": "This task's attachments would reach ..."}), 400, "TEXT_FILE_BUDGET"),
        ((415, {"detail": "no"}), 415, "TEXT_FILE_BYTES"),
        ((400, {"detail": "File type not allowed"}), 400, "TEXT_FILE_NAME"),
        ((409, {"detail": "try again"}), 400, "TEXT_UPLOAD_RACE"),
        ((503, {"detail": "busy"}), 503, "TEXT_BUSY"),
    ])
    async def test_each_refusal_of_the_gateway_is_one_fixed_text(
            self, world, answer, status, text):
        link = await _link()
        world.gateway.answer = answer
        r = await _send(link)
        expected = {**vars(file_upload), **vars(tools)}[text]
        assert (r.status_code, _error(r)) == (status, expected), r.text

    async def test_a_hidden_task_gives_no_link(self, world):
        world.gateway.task = (404, {"detail": "Task not found"})
        result = await _tool("attach_task_file", _args())
        assert _text(result) == tools.TEXT_TASK_NOT_FOUND
        assert world.redis.store == {}

    async def test_an_id_that_is_no_id_gives_no_link(self, world):
        result = await _tool("attach_task_file", {**_args(), "task_id": "../../etc"})
        assert result["isError"] is True
        assert world.gateway.requests == [] and world.redis.store == {}


class TestTheFlag:

    async def _names(self, token: str = GOOD) -> list[str]:
        r = await w._post(_rpc("tools/list"), token)
        return [t["name"] for t in r.json()["result"]["tools"]]

    async def test_the_tool_shows_only_for_an_organization_of_the_flag(self, world, monkeypatch):
        assert "attach_task_file" in await self._names()
        monkeypatch.setattr(world.settings, "mcp_file_upload_orgs", ORG_B)
        assert "attach_task_file" not in await self._names()
        assert "attach_task_file" in await self._names("other-org")

    async def test_empty_is_off_for_everyone(self, world, monkeypatch):
        link = await _link()
        monkeypatch.setattr(world.settings, "mcp_file_upload_orgs", "")
        assert "attach_task_file" not in await self._names()
        result = await _tool("attach_task_file", _args())
        assert _text(result) == tools.TEXT_FILES_OFF
        r = await _send(link)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"})
        assert world.gateway.uploads() == []

    def test_the_default_is_empty(self):
        from acb_common.settings import Settings

        assert Settings.model_fields["mcp_file_upload_orgs"].default == ""

    async def test_the_flag_that_goes_off_after_the_link_stops_the_upload(
            self, world, monkeypatch):
        link = await _link()
        monkeypatch.setattr(world.settings, "mcp_file_upload_orgs", ORG_B)
        await _refused(await _send(link), world.gateway, 403, tools.TEXT_FILES_OFF)

    async def test_the_writes_switch_that_goes_off_stops_the_upload(self, world, monkeypatch):
        link = await _link()
        monkeypatch.setattr(world.settings, "agent_access_writes_enabled", False)
        await _refused(await _send(link), world.gateway, 403, tools.TEXT_WRITES_OFF)

    async def test_the_edge_that_is_off_answers_404(self, world, monkeypatch):
        link = await _link()
        monkeypatch.setattr(world.settings, "agent_access_enabled", False)
        r = await _send(link)
        assert (r.status_code, r.json()) == (404, {"detail": "Not Found"})

    async def test_a_read_token_gets_no_link(self, world):
        world.tokens[GOOD] = w._lookup(scope="projects:read", scopes=("projects:read",))
        r = await w._post(w._call("attach_task_file", _args()))
        assert r.status_code == 403
        assert 'scope="projects:write"' in r.headers["www-authenticate"]

    def test_the_flip_tool_writes_both_env_files(self):
        source = (REPO / "scripts" / "flag_flip.py").read_text(encoding="utf-8")
        assert '"MCP_FILE_UPLOAD_ORGS"' in source

    @pytest.mark.parametrize("value,org,on", [
        ("", ORG, False), ("*", ORG, True), (ORG, ORG, True), (ORG.upper(), ORG, True),
        (f" {ORG_B} , {ORG}", ORG, True), (ORG_B, ORG, False), ("*", None, False),
        ("*", "not-an-id", False),
    ])
    def test_the_one_reader(self, monkeypatch, value, org, on):
        monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", value)
        assert agent_oauth.file_upload_allowed(org) is on

    @pytest.mark.parametrize("value,on", [("", False), (" , ", False), ("*", True), (ORG, True)])
    def test_any(self, monkeypatch, value, on):
        monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", value)
        assert agent_oauth.file_upload_any() is on


class TestTheKey:
    """``idempotency_key``: at most one file for each key."""

    async def test_the_same_key_after_the_upload_gives_the_first_file(self, world):
        args = _args(key="same-key-0001")
        assert (await _send(await _link(args))).status_code == 200
        again = await _ask(args)
        assert again["created"] is False and again["upload"] is None
        assert again["attachment"]["attachment_id"] == _uuid(9900)
        assert again["attachment"]["name"] == {"untrusted_text": "report.pdf"}
        assert len(world.gateway.uploads()) == 1

    async def test_the_same_key_before_the_upload_gives_a_new_link(self, world):
        args = _args(key="same-key-0002")
        assert await _link(args) != await _link(args)

    async def test_f6_two_links_of_one_key_send_one_file(self, world):
        args = _args(key="same-key-0003")
        first, second = await _link(args), await _link(args)
        assert (await _send(first)).status_code == 200
        r = await _send(second)
        assert (r.status_code, _error(r)) == (400, tools.TEXT_FILE_ALREADY)
        assert len(world.gateway.uploads()) == 1

    async def test_two_links_of_one_key_at_once_send_one_file(self, world, monkeypatch):
        monkeypatch.setattr(file_upload, "UPLOADS_PER_CONNECTION", 2)
        args = _args(key="same-key-0004")
        first, second = await _link(args), await _link(args)
        world.gateway.hold = asyncio.Event()
        one = asyncio.create_task(_send(first))
        for _ in range(500):
            await asyncio.sleep(0)
            if world.gateway.uploads():
                break
        r = await _send(second)
        assert (r.status_code, _error(r)) == (400, tools.TEXT_KEY_RUNNING)
        world.gateway.hold.set()
        assert (await one).status_code == 200
        assert len(world.gateway.uploads()) == 1

    async def test_the_same_key_for_another_file_is_refused(self, world):
        assert (await _send(await _link(_args(key="same-key-0005")))).status_code == 200
        result = await _tool("attach_task_file", _args(key="same-key-0005", name="other.pdf"))
        assert _text(result) == tools.TEXT_FILE_KEY_REUSED

    async def test_a_removed_file_says_so(self, world):
        args = _args(key="same-key-0006")
        assert (await _send(await _link(args))).status_code == 200
        world.gateway.rows.clear()
        assert _text(await _tool("attach_task_file", args)) == tools.TEXT_FILE_GONE

    async def test_a_refused_upload_frees_the_key(self, world):
        args = _args(key="same-key-0007")
        world.gateway.answer = (413, {"detail": "budget"})
        assert (await _send(await _link(args))).status_code == 400
        world.gateway.answer = None
        assert (await _send(await _link(args))).status_code == 200

    async def test_an_upload_with_no_answer_marks_the_key_unknown(self, world):
        args = _args(key="same-key-0008")
        world.gateway.answer = (500, {"detail": "boom"})
        r = await _send(await _link(args))
        assert (r.status_code, _error(r)) == (503, tools.TEXT_BUSY)
        assert _text(await _tool("attach_task_file", args)) == tools.TEXT_FILE_KEY_UNKNOWN

    async def test_the_slot_carries_the_name_of_the_tool(self, world):
        assert (await _send(await _link(_args(key="same-key-0009")))).status_code == 200
        assert {k.split(":")[4] for k in world.redis.slots()} == {"attach_task_file"}

    async def test_the_raw_key_goes_into_no_name_of_the_store(self, world):
        await _send(await _link(_args(key="same-key-0010")))
        assert not [k for k in world.redis.store if "same-key-0010" in k]

    async def test_the_key_of_one_connection_is_not_the_key_of_another(self, world):
        args = _args(key="same-key-0011")
        assert (await _send(await _link(args))).status_code == 200
        assert (await _send(await _link(args, "second"))).status_code == 200
        assert len(world.gateway.uploads()) == 2


class TestTheWrite:
    """P2-5: three rules of the write that had no red test."""

    @pytest.mark.parametrize("args,data", [
        ({"sha256": "0" * 64}, PDF), ({}, b"MZ" + b"x" * (len(PDF) - 2))],
        ids=["sha256", "first_bytes"])
    async def test_p5_a_refused_file_never_takes_its_key(self, world, args, data):
        assert (await _send(await _link(_args(**args)), data)).status_code in (400, 415)
        assert world.redis.slots() == {}

    async def test_p5_the_write_of_a_file_has_a_limit_of_its_own(self, world, monkeypatch):
        """A plain request of the edge ends in 10 s. A file gets 30 s."""
        link, late = await _link(), await _link()
        monkeypatch.setattr(gateway_client, "REQUEST_TIMEOUT_S", 0.05)
        world.gateway.hold = asyncio.Event()
        asyncio.get_running_loop().call_later(0.3, world.gateway.hold.set)
        assert (await asyncio.wait_for(_send(link), 5)).status_code == 200
        world.gateway.hold.clear()
        monkeypatch.setattr(tools, "FILE_WRITE_TIMEOUT_S", 0.05)
        # The gateway never answers, so a wrong limit fails here and never hangs.
        assert (await asyncio.wait_for(_send(late), 5)).status_code == 503

    async def test_p5_no_log_line_holds_the_name_of_the_file(self, world):
        with structlog.testing.capture_logs() as lines:
            r = await _send(await _link(_args(name="Payroll of Asha.pdf")))
        assert r.status_code == 200
        assert "agent_edge.file_attached" in {x["event"] for x in lines}
        assert "Payroll" not in json.dumps(lines, default=str)


class TestADayOfFiles:
    """The bytes that the agents of one organization send in one day."""

    @pytest.fixture
    def day(self, world, monkeypatch):
        monkeypatch.setattr(links, "AGENT_BYTES_PER_DAY", 1000)
        return world.redis

    def test_the_cap_is_one_gigabyte(self):
        assert links.AGENT_BYTES_PER_DAY == 1024**3

    async def test_p3_the_cap_holds_to_the_byte(self, day):
        assert await links.spend_bytes(ORG, 600) is True
        assert await links.spend_bytes(ORG, 401) is False
        # A refused file costs nothing, so a smaller one still fits.
        assert await links.spend_bytes(ORG, 400) is True
        assert await links.spend_bytes(ORG, 1) is False

    async def test_p3_each_organization_has_its_own_day(self, day):
        assert await links.spend_bytes(ORG, 1000) is True
        assert await links.spend_bytes(ORG_B, 1000) is True

    async def test_p3_a_new_day_starts_at_zero(self, day, monkeypatch):
        assert await links.spend_bytes(ORG, 1000) is True
        monkeypatch.setattr(links, "_today", lambda: "2099-01-01")
        assert await links.spend_bytes(ORG, 1000) is True

    async def test_p3_the_count_ends_and_names_no_one(self, day):
        await links.spend_bytes(ORG, 10)
        ((name, (_, ends)),) = day.store.items()
        assert re.fullmatch(rf"cc:{ORG}:agent_upload:d:\d{{4}}-\d\d-\d\d", name)
        assert ends is not None

    async def test_p3_a_store_outage_is_closed(self, day):
        day.fail = ConnectionError("down")
        with pytest.raises(links.StoreUnavailable):
            await links.spend_bytes(ORG, 1)

    async def test_p3_a_full_day_is_one_sentence_and_frees_the_key(self, world):
        args = _args(key="day-key-0001")
        world.gateway.answer = (429, {"detail": agent_oauth.AGENT_UPLOAD_DAY_FULL})
        r = await _send(await _link(args))
        assert (r.status_code, _error(r)) == (429, tools.TEXT_FILE_DAY)
        world.gateway.answer = None
        assert (await _send(await _link(args))).status_code == 200

    async def test_p3_the_image_tool_reads_the_same_sentence(self, world, monkeypatch):
        monkeypatch.setattr(world.settings, "mcp_image_upload_orgs", "*")
        world.gateway.answer = (429, {"detail": agent_oauth.AGENT_UPLOAD_DAY_FULL})
        result = await _tool("upload_task_image", {
            "task_id": TASK, "filename": "x.png", "idempotency_key": "day-key-0002",
            "content_base64": base64.b64encode(TINY_PNG).decode()})
        assert _text(result) == tools.TEXT_FILE_DAY


class TestAThousandLinks:

    async def test_f7_a_connection_holds_thirty_links(self, world):
        for _ in range(links.LINKS_PER_CONNECTION):
            await _ask()
        kept = len(world.redis.store)
        for _ in range(3):
            result = await _tool("attach_task_file", _args())
            assert _text(result) == tools.TEXT_FILE_LINKS
        assert len(world.redis.store) == kept, "a refused call left state behind"
        assert await _link(token="second")
        world.redis.now += links.LINK_TTL_S + 1
        assert await _link()

    async def test_the_count_always_has_an_end(self, world):
        """A count with no life would refuse a connection for ever."""
        await _ask()
        for name, (_, ends) in world.redis.store.items():
            assert ends is not None, name
        (count,) = [k for k in world.redis.store if ":n:" in k]
        world.redis.store[count] = (str(links.LINKS_PER_CONNECTION), None)
        await _tool("attach_task_file", _args())
        assert world.redis.store[count][1] is not None


class TestAnOutage:

    async def test_a_store_outage_gives_no_link(self, world):
        world.redis.fail = ConnectionError("down")
        assert _text(await _tool("attach_task_file", _args())) == tools.TEXT_BUSY

    async def test_a_store_outage_at_the_upload_is_503(self, world):
        link = await _link()
        world.redis.fail = ConnectionError("down")
        await _refused(await _send(link), world.gateway, 503, tools.TEXT_BUSY)
        world.redis.fail = None
        assert (await _send(link)).status_code == 200

    async def test_a_database_outage_at_the_upload_is_503(self, world, monkeypatch):
        link = await _link()

        async def down(*_a: Any):
            raise ConnectionRefusedError("secret dsn")
        monkeypatch.setattr(agent_tokens, "read_live_connection", down)
        r = await _send(link)
        await _refused(r, world.gateway, 503, tools.TEXT_BUSY)

    async def test_no_signing_key_is_503(self, world, monkeypatch):
        link = await _link()
        monkeypatch.setattr(world.settings, "agent_edge_signing_key_previous", KEY)
        monkeypatch.setattr(world.settings, "agent_edge_signing_key", "")
        await _refused(await _send(link), world.gateway, 503, tools.TEXT_BUSY)


# ── The logs ────────────────────────────────────────────────────────────────


class TestTheLinkNeverShows:

    @contextlib.contextmanager
    def _everything(self, caplog, capsys):
        """Each log line, each print and each record of the block."""
        caplog.set_level(logging.DEBUG)
        held: list[str] = []
        with structlog.testing.capture_logs() as lines:
            yield held
        out, err = capsys.readouterr()
        held += [json.dumps(lines, default=str), out, err,
                 *(r.getMessage() for r in caplog.records),
                 *(str(r.exc_info) for r in caplog.records)]

    async def test_f8_no_log_line_holds_the_link(self, world, caplog, capsys):
        seen: list[str] = []
        answers: list[httpx.Response] = []
        with self._everything(caplog, capsys) as held:
            for answer in (None, (401, {}), (404, {}), (413, {}), (500, {})):
                link = await _link()
                seen.append(link)
                world.gateway.answer = answer
                answers.append(await _send(link))
                answers.append(await _send(link))          # a second use
            world.gateway.answer = None
            for data, name in ((b"MZ\x00", "x.pdf"), (PDF + b"x", "report.pdf")):
                link = await _link(_args(PDF, name=name))
                seen.append(link)
                answers.append(await _send(link, data))
            link = await _link()
            seen.append(link)
            world.redis.fail = ConnectionError(f"down {link}")
            answers.append(await _send(link))
            world.redis.fail = None
        assert len(seen) == 8 and "agent_edge.file_attached" in held[0]
        for link in seen:
            for text in held:
                assert link not in text and link[4:] not in text, text[:300]
            for r in answers:
                assert link not in r.text and link not in str(r.headers)
            for request in world.gateway.requests:
                assert link not in str(request.headers) and link.encode() not in request.body

    async def test_an_error_that_the_door_did_not_expect_logs_its_class_only(
            self, world, monkeypatch, caplog, capsys):
        link = await _link()

        async def boom(*_a: Any, **_k: Any):
            raise ValueError(f"bad {link}")
        monkeypatch.setattr(tools, "attach_sent_file", boom)
        with self._everything(caplog, capsys) as held:
            r = await _send(link)
        assert (r.status_code, _error(r)) == (503, tools.TEXT_BUSY)
        assert "ValueError" in held[0] and not any(link in t for t in held)

    async def test_an_answer_is_never_cached(self, world):
        r = await _send(await _link())
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["content-type"] == "application/json"

    def test_no_site_of_caddy_logs_a_credential(self):
        """Caddy writes ``Authorization`` as REDACTED, unless ``log_credentials``
        is on. So the link goes in that header and in no other."""
        for name in ("deploy/hostinger/caddy/Caddyfile", "deploy/gcp/caddy/Caddyfile.template"):
            assert "log_credentials" not in (REPO / name).read_text(encoding="utf-8")


# ── The texts ───────────────────────────────────────────────────────────────

_TEXTS = [(file_upload, n) for n in sorted(vars(file_upload)) if n.startswith("TEXT_")] + [
    (tools, n) for n in sorted(vars(tools)) if n.startswith("TEXT_FILE")]


class TestTheTexts:

    @pytest.mark.parametrize("where,name", _TEXTS, ids=[n for _, n in _TEXTS])
    def test_each_refusal_is_one_plain_sentence(self, where, name):
        text = getattr(where, name)
        assert text.endswith(".") and not re.search(r"[.;!?]\s", text), text
        assert len(text.split()) <= 25, text

    RULE = ("Attach each file that you made for a person, link each pull request, and"
            " finish with a summary in plain words. Do not attach a file that holds a"
            " password, a key or a token.")

    async def test_the_tool_text_tells_an_agent_to_attach_its_files(self, world):
        r = await w._post(_rpc("tools/list"))
        (tool,) = [t for t in r.json()["result"]["tools"] if t["name"] == "attach_task_file"]
        assert self.RULE in tool["description"]
        assert tool["inputSchema"]["required"] == [
            "task_id", "filename", "size_bytes", "idempotency_key"]
        assert tool["annotations"]["destructiveHint"] is False

    async def _instructions(self, token: str = GOOD) -> str:
        r = await w._post(_rpc("initialize", {"protocolVersion": "2025-11-25"}), token)
        return r.json()["result"]["instructions"]

    async def test_the_instructions_tell_it_for_an_organization_of_the_flag(
            self, world, monkeypatch):
        assert (await self._instructions()).count(self.RULE) == 1
        monkeypatch.setattr(world.settings, "mcp_file_upload_orgs", ORG_B)
        assert self.RULE not in await self._instructions()
        assert self.RULE in await self._instructions("other-org")

    @pytest.mark.parametrize("answer", [False, True])
    @pytest.mark.parametrize("sessions", [False, True])
    async def test_the_sentence_moves_no_safety_rule_and_no_lane_rule(
            self, world, monkeypatch, sessions, answer):
        """The cut of Claude Code: 4,096 characters. The sentence follows each
        rule that must end before the cut."""
        monkeypatch.setattr(world.settings, "agent_runs_enabled", True)
        monkeypatch.setattr(world.settings, "agent_mcp_sessions_enabled", sessions)
        monkeypatch.setattr(world.settings, "agent_answer_change_enabled", answer)
        on = await self._instructions()
        monkeypatch.setattr(world.settings, "mcp_file_upload_orgs", "")
        off = await self._instructions()
        at = on.index(prompts.FILE_RULE)
        assert on == off[:at] + prompts.FILE_RULE + off[at:]
        for rule in (prompts.LANE_RULE, prompts.HOST_RULE):
            assert on.index(rule) + len(rule) <= at
        assert on.endswith(prompts.IMAGE_RULE)

    async def test_a_read_connection_reads_no_such_sentence(self, world):
        world.tokens[GOOD] = w._lookup(scope="projects:read", scopes=("projects:read",))
        assert self.RULE not in await self._instructions()


# ── The gateway half ────────────────────────────────────────────────────────


def _agent_user(org: str = ORG) -> Any:
    return SimpleNamespace(agent=object(), organization_id=org)


class TestTheGatewayHalf:

    @pytest.fixture(autouse=True)
    def flags(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", ORG)
        monkeypatch.setattr(get_settings(), "mcp_image_upload_orgs", "")

    @staticmethod
    def _type(name: str, declared: str, data: bytes, user: Any = None) -> str:
        from gateway.routes.projects import attachments

        return attachments._agent_type(user or _agent_user(), name, declared, data)

    def test_f9_the_gateway_decides_the_type_of_an_agent_file(self):
        assert self._type("x.pdf", "text/html", PDF) == "application/pdf"
        assert self._type("x.txt", "text/html", b"<html>") == "text/plain"

    @pytest.mark.parametrize("name,data", [
        ("x.html", b"<html>"), ("x.exe", b"MZ"), ("x.pdf", b"<html>"), ("x", b"x"),
        ("x.zip", PDF),
    ])
    def test_a_file_outside_the_list_is_415(self, name, data):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as e:
            self._type(name, "application/octet-stream", data)
        assert e.value.status_code == 415

    def test_a_file_over_the_cap_is_413(self):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as e:
            self._type("x.pdf", "application/pdf",
                       b"%PDF-" + b"x" * agent_oauth.AGENT_FILE_MAX_BYTES)
        assert (e.value.status_code, e.value.detail) == (413, agent_oauth.AGENT_FILE_TOO_LARGE)

    def test_the_flag_of_one_organization_opens_no_other(self):
        from fastapi import HTTPException
        from gateway.routes.projects import attachments

        attachments._agent_upload_refusal(_agent_user(ORG))
        with pytest.raises(HTTPException) as e:
            attachments._agent_upload_refusal(_agent_user(ORG_B))
        assert (e.value.status_code, e.value.detail) == (404, agent_oauth.IMAGE_UPLOAD_OFF)

    def test_the_image_flag_alone_still_takes_images_only(self, monkeypatch):
        from fastapi import HTTPException

        monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", "")
        monkeypatch.setattr(get_settings(), "mcp_image_upload_orgs", ORG)
        assert self._type("capture", "image/png", TINY_PNG) == "image/png"
        with pytest.raises(HTTPException) as e:
            self._type("x.pdf", "application/pdf", PDF)
        assert e.value.status_code == 415

    def test_the_two_flags_together_still_take_an_image_with_no_ending(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "mcp_image_upload_orgs", ORG)
        assert self._type("capture", "image/png", TINY_PNG) == "image/png"

    def test_a_person_meets_none_of_it(self):
        from gateway.routes.projects import attachments

        person = SimpleNamespace(agent=None, organization_id=ORG_B)
        attachments._agent_upload_refusal(person)
        assert attachments._agent_type(person, "x.html", "text/html", b"<html>") == "text/html"

    async def test_p3_the_image_flag_alone_meets_no_daily_limit(self, monkeypatch):
        """With the file flag off, an image of an agent lands as before
        FORGE-W6: no count, and no 503 when the count has no store."""
        from fastapi import HTTPException
        from gateway.routes.projects import attachments

        async def down(*_a: Any) -> bool:
            raise links.StoreUnavailable()
        monkeypatch.setattr(links, "spend_bytes", down)
        monkeypatch.setattr(get_settings(), "mcp_image_upload_orgs", "*")
        await attachments._agent_day_refusal(_agent_user(ORG_B), 10)
        # The flag names ORG, so the same outage refuses its file.
        with pytest.raises(HTTPException) as e:
            await attachments._agent_day_refusal(_agent_user(ORG), 10)
        assert e.value.status_code == 503

    @pytest.mark.parametrize("flag,limit", [
        ("", agent_oauth.AGENT_IMAGE_MAX_BYTES), (ORG, 10 * 1024 * 1024)])
    async def test_the_signed_body_may_hold_the_file(self, monkeypatch, flag, limit):
        from gateway.routes.projects.agent_upload_body import AgentUploadBody

        monkeypatch.setattr(get_settings(), "mcp_file_upload_orgs", flag)
        seen: list[int] = []

        async def inner(scope, receive, send) -> None:
            n = 0
            while True:
                m = await receive()
                n += len(m.get("body", b""))
                if not m.get("more_body"):
                    break
            seen.append(n)
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=AgentUploadBody(inner)),
                base_url="http://gw.test") as client:
            for size, status in ((limit + 1024, 204), (limit + 65 * 1024, 413)):
                r = await client.post(UPLOAD_PATH, content=b"x" * size, headers={
                    agent_signing.HEADER_SIGNATURE: "v1:x"})
                assert r.status_code == status, size
        assert seen == [limit + 1024]


class TestTheClientSeam:

    async def test_the_edge_sends_no_other_type(self, world):
        for mime in ("text/html", "image/svg+xml", "application/octet-stream", "x\r\ny: z"):
            with pytest.raises(gateway_client.RouteRefused):
                await gateway_client.write_file(
                    KEY, _lookup(), path_params={"task_id": TASK}, filename="x.pdf",
                    content=PDF, content_type=mime)
        assert world.gateway.requests == []

    def test_a_slot_outlives_the_write_of_a_file(self):
        assert tools.FILE_WRITE_TIMEOUT_S + 10 < idempotency.PENDING_TTL_S

    def test_the_mcp_door_keeps_its_body_cap(self):
        assert mcp.MAX_BODY_BYTES == 1024 * 1024
        assert mcp.UPLOAD_TOOL == "upload_task_image"
