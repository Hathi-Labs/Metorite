"""The shared kit of the R8 suites of the WhatsApp door (TC-WA-1, task 4485).

``test_wa_trial_ingest_r8.py`` and ``test_wa_connect_r8.py`` use it. It builds
a sealed and signed request with its OWN crypto, from the rules of
``team_chats.md`` §7.12.2, and never with ``gateway.team_channels.wa_wire``.
So a fault of the module under test cannot hide in the kit. The vectors of
``contract/v2`` prove that this crypto is the crypto of the wire
(``test_wa_contract_vectors.py``).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import Any

import httpx
import structlog
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope

SECRET = "kit-secret-kit-secret-kit-secret-0001"
INGEST = "/internal/team-chats/ingest"
EVENT = "/internal/team-chats/wa-event"
DEVICE_A = "15550000001:11@s.whatsapp.net"
DEVICE_B = "15550000002:12@s.whatsapp.net"
GROUP = "120363000000000001@g.us"
GROUP_2 = "120363000000000002@g.us"

#: Words that no log line may hold (§7.10 item 13, §7.12.4 item 7).
SECRET_TEXT = "the price of the Pune order is 4711"
SECRET_NAME = "Arun Example"
SECRET_PHONE = "15557654321"
SECRET_LID = "98765432109876@lid"
SECRET_NUMBER_NAME = "Quartz Example Co"
SECRET_QR = "2@NOT-A-REAL-QR-CODE-KIT"


def _key(info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(
        SECRET.encode("utf-8"))


SEAL = _key(b"metorite-wa-seal-v2")
SIGN = _key(b"metorite-wa-sign-v2")


def mac(data: bytes) -> str:
    return "sha256=" + hmac.new(SIGN, data, hashlib.sha256).hexdigest()


def seal(plain: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(12)
    return json.dumps({"v": 2, "n": base64.b64encode(nonce).decode(),
                       "c": base64.b64encode(AESGCM(SEAL).encrypt(nonce, plain, aad)).decode()},
                      separators=(",", ":")).encode()


def unseal(envelope: bytes, aad: bytes) -> bytes:
    env = json.loads(envelope)
    return AESGCM(SEAL).decrypt(base64.b64decode(env["n"]), base64.b64decode(env["c"]), aad)


@dataclass
class Answer:
    """What the door gave: the status, whether the answer header is good, and
    the plain body when the answer opens."""

    status: int
    signed: bool
    body: dict[str, Any] | None
    has_header: bool


def message(mid: str, *, op: str = "new", target: str = "", by_admin: bool = False,
            kind: str = "text", sender_id: str = "15551110000@s.whatsapp.net",
            phone: str = "15551110000", name: str = "Asha", body: str = "hello",
            sent_at: str | None = None, media_name: str = "") -> dict[str, Any]:
    if op == "delete":
        kind, body = "system", ""
    return {"id": mid, "op": op, "target_id": target, "by_admin": by_admin,
            "sent_at": sent_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "kind": kind, "sender_id": sender_id, "sender_phone": phone, "sender_name": name,
            "body": body, "media_name": media_name, "reply_to_id": ""}


def batch(device: str, group: str, *messages: dict[str, Any]) -> dict[str, Any]:
    return {"device": device, "group_id": group, "messages": list(messages)}


def gap(device: str, reason: str = "offline", group: str | None = None,
        message_id: str = "") -> dict[str, Any]:
    body: dict[str, Any] = {"device": device, "gap": {
        "reason": reason, "from": "2026-12-11T05:00:00Z", "to": "2026-12-11T05:30:00Z",
        "message_id": message_id}}
    if group is not None:
        body["group_id"] = group
    return body


def event(device: str, name: str, label: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"device": device, "event": name}
    if label is not None:
        body["name"] = label
    return body


async def send(dsn: str, path: str, org: str, body: Any, *, at: int | None = None,
               signature: str | None = None, envelope: bytes | None = None,
               peer: str = "127.0.0.1", headers: dict[str, str] | None = None,
               sign_org: str | None = None) -> Answer:
    """One request to the REAL gateway app, sealed and signed as the service
    does. *sign_org* signs and seals for another org than the header."""
    from gateway.main import app

    t = str(int(time.time()) if at is None else at)
    plain = body if isinstance(body, bytes) else json.dumps(body).encode()
    aad = f"{t}.{path}.{sign_org or org}".encode()
    env = envelope if envelope is not None else seal(plain, aad)
    sig = signature or mac(aad + b"." + env)
    sent = {"Content-Type": "application/json", "X-Metorite-Time": t,
            "X-Metorite-Org": org, "X-Metorite-Signature": sig, **(headers or {})}

    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=app, client=(peer, 40123))
        async with httpx.AsyncClient(transport=transport, base_url="http://gateway.test") as c:
            return await c.post(path, content=env, headers=sent)

    async with tenant_engine_scope(dsn):
        got = await asyncio.create_task(go())
    header = got.headers.get("X-Metorite-Answer")
    answer_text = f"answer.{got.status_code}.{sig}".encode()
    signed = header is not None and hmac.compare_digest(header, mac(answer_text))
    opened = None
    if signed:
        opened = json.loads(unseal(got.content, answer_text))
    return Answer(got.status_code, signed, opened, header is not None)


@asynccontextmanager
async def bound(dsn: str, org: str) -> AsyncIterator[Any]:
    """One transaction of *org*, as the app role."""
    from acb_common.db import tenant_session

    async with tenant_engine_scope(dsn), tenant_session(org) as db:
        yield db


def admin(p: Any, org: str, sql: str, **params: Any) -> Any:
    """A seed write or read as the owner, bound to *org* first."""
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        result = c.execute(text(sql), {"o": org, **params})
        return result.all() if result.returns_rows else None


def count(p: Any, org: str, table: str, where: str = "true", **params: Any) -> int:
    return int(admin(p, org, f"SELECT count(*) FROM {table} "
                             f"WHERE organization_id = CAST(:o AS uuid) AND {where}",
                     **params)[0][0])


def person(p: Any, org: str, email: str) -> str:
    return str(admin(p, org,
                     "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                     "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id::text",
                     e=email)[0][0])


class FakeRedis:
    """The two calls of the flood cap, in memory. ``down`` makes each call
    fail, as a store that does not answer."""

    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.down = False

    async def incr(self, key: Any, n: int = 1) -> int:
        if self.down:
            raise ConnectionError("redis down")
        self.values[str(key)] = self.values.get(str(key), 0) + n
        return self.values[str(key)]

    async def expire(self, key: Any, seconds: int) -> bool:
        if self.down:
            raise ConnectionError("redis down")
        return True


def open_door(monkeypatch: Any, *orgs: str, connect: tuple[str, ...] | None = None) -> FakeRedis:
    """Both flags hold *orgs*, the secret is the kit's, and the flood counter
    is a :class:`FakeRedis`."""
    from acb_common import get_settings, tenant_redis

    s = get_settings()
    monkeypatch.setattr(s, "team_chats_orgs", ",".join(orgs), raising=False)
    monkeypatch.setattr(s, "team_chats_connect_orgs",
                        ",".join(orgs if connect is None else connect), raising=False)
    monkeypatch.setattr(s, "wa_group_trial_secret", SECRET, raising=False)
    fake = FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_kw: fake)
    return fake


@contextmanager
def captured(monkeypatch: Any, caplog: Any) -> Iterator[Any]:
    """Each log line of the door, the writers and the control client while the
    block runs. Each module gets a new logger, so a cached one hides none."""
    from gateway.routes.team_chats import wa_door
    from gateway.team_channels import ingest, wa_control, wa_link

    caplog.set_level(logging.DEBUG)
    for module in (wa_door, ingest, wa_link, wa_control):
        monkeypatch.setattr(module, "_log", structlog.get_logger(f"kit-{uuid.uuid4().hex[:6]}"))
    with structlog.testing.capture_logs() as events:
        yield lambda: "\n".join([*(json.dumps(e, default=str) for e in events),
                                 *(r.getMessage() for r in caplog.records)])


def leaks(shown: str, *extra: str) -> list[str]:
    words = (SECRET_TEXT, SECRET_NAME, SECRET_PHONE, SECRET_LID, SECRET_NUMBER_NAME,
             SECRET_QR, GROUP, GROUP_2, DEVICE_A, DEVICE_B, *extra)
    return [w for w in words if w in shown]
