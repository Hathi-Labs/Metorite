"""The door of the WhatsApp link service (TC-WA-1, task 4485, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.10 and §7.12.2. The wire is
``gateway.team_channels.wa_wire``.

* ``POST /internal/team-chats/ingest``: the messages and the holes of a linked
  device.
* ``POST /internal/team-chats/wa-event``: a change of a device.

Each request passes these steps in this order. A step that fails ends it.

1. **A loopback peer**, with no header of a proxy. Caddy routes no
   ``/internal/*`` path, and the gateway behind Caddy sees the peer that
   Caddy forwards. Else a plain 404.
2. **A secret.** With ``WA_GROUP_TRIAL_SECRET`` empty, a plain 404.
3. **The raw body**, read by hand, :data:`MAX_BODY` at most. Else a 413.
4. **The time, the org and the signature** of the headers, on the raw bytes.
   A time more than 300 seconds away or a bad signature gets a 401.
5. **The envelope opens.** Else a 401. A 401 has no answer header.
6. **The body fits its schema.** Else a 422 with no answer header.
7. **The flag.** ``team_chats_connect_allowed`` of the org of the header.
   Else a signed 404 ``{}``, and nothing changes.
8. **The tenant** is the org of the signed header, bound by
   ``tenant_session(org)``. The body never names an org (R5). The ``device``
   of the body must be the JID of the device row of that org. Else a signed
   200 with an empty ``stored``, and nothing is stored.
9. **The flood cap** of an ingest: :data:`FLOOD_CAP` messages of the groups
   that the org linked, in a minute. A busy group that no admin linked counts
   nothing, so it holds back no linked group. Past the cap, a signed 503
   ``{}``. The counter is in Redis through the tenant wrapper. When Redis does
   not answer, the door takes the message.

Each answer after step 6 is sealed and signed over
``answer.<status>.<signature of the request>`` (rule 8). A group that the org
did not link, a device JID that is not the JID of the row, and a fault of one
row get a signed 200 with an empty ``stored``. A fault of the database gets a
signed 503, so the service holds the line and nothing is lost (rule 11).

**No log line holds a body, a text, a name, a phone, a group JID, a device
JID or a QR code.** Each line holds a fixed code and counts.

Fences: ``tests/unit/test_wa_trial_ingest_r8.py``,
``tests/unit/test_wa_connect_r8.py``.
"""

from __future__ import annotations

import ipaddress
import json
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, get_settings
from fastapi import APIRouter, HTTPException, Request, Response
from gateway.db import tenant_session
from gateway.routes.team_chats.upload import read_capped
from gateway.team_channels import ingest, wa_link, wa_wire
from gateway.team_channels.flags import team_chats_connect_allowed
from gateway.team_channels.ingest import IngestError, SourceMessage
from gateway.team_channels.store import TeamChannelError, TeamStoreError

_log = get_logger("gateway.routes.team_chats.wa_door")

INGEST_PATH = "/internal/team-chats/ingest"
EVENT_PATH = "/internal/team-chats/wa-event"

#: The most bytes of a request body (§7.12.2 rule 3).
MAX_BODY = 1024 * 1024
#: The most messages of one org in one minute (§7.12.1).
FLOOD_CAP = 1200
FLOOD_NAMESPACE = "wa_door"
_FLOOD_WINDOW_S = 60

#: The headers that a proxy adds. The service sends none of them.
_PROXY_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip", "x-forwarded-host")

door_router = APIRouter(prefix="/internal/team-chats", tags=["team-chats"])


class _Flood(Exception):
    """The org is past :data:`FLOOD_CAP` in this minute. The transaction rolls
    back, and the door answers a signed 503."""


class _RowFault(Exception):
    """A fault of the data of one row. The transaction rolls back, and the door
    answers a signed 200 with an empty ``stored``."""


def _now() -> float:
    return time.time()


def _plain(status: int) -> Response:
    """An answer with no answer header: the service acts on none of them."""
    return Response(b"{}", status_code=status, media_type="application/json",
                    headers={"Cache-Control": "no-store"})


def _signed(k: wa_wire.Keys, status: int, request_signature: str, body: dict[str, Any]
            ) -> Response:
    plain = json.dumps(body, separators=(",", ":")).encode("utf-8")
    return Response(
        wa_wire.seal_answer(k, status, request_signature, plain), status_code=status,
        media_type="application/json",
        headers={wa_wire.ANSWER_HEADER: wa_wire.sign_answer(k, status, request_signature),
                 "Cache-Control": "no-store"})


def _loopback(request: Request) -> bool:
    if any(request.headers.get(h) for h in _PROXY_HEADERS):
        return False
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _note(path: str, status: int, code: str, org: str | None = None, **counts: int) -> None:
    """One line for each request. It holds a fixed code, the org id and
    counts, and never a value of the body."""
    _log.info("team_chats.wa_door", path=path, status=status, code=code,
              organization_id=org, **counts)


# ── The flood cap ───────────────────────────────────────────────────────────

async def _over_cap(org: str, n: int) -> bool:
    """Count *n* messages of the org in this minute. True past
    :data:`FLOOD_CAP`. A store that does not answer counts nothing, and the
    door takes the message (§7.12.1)."""
    from acb_common import tenant_redis

    try:
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(org):
            minute = str(int(_now()) // _FLOOD_WINDOW_S)
            counter = tenant_redis.key(FLOOD_NAMESPACE, "flood", minute)
            count = int(await client.incr(counter, n))
            if count == n:
                await client.expire(counter, 2 * _FLOOD_WINDOW_S)
    except Exception as exc:
        _log.warning("team_chats.wa_door_cap_unavailable", error=type(exc).__name__)
        return False
    return count > FLOOD_CAP


# ── The work in the tenant ──────────────────────────────────────────────────

def _at(raw: str) -> datetime:
    return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _source(m: dict[str, Any]) -> SourceMessage:
    return SourceMessage(
        source_key=m["id"], sent_at=_at(m["sent_at"]), kind=m["kind"],
        sender_label=m["sender_name"] or None,
        # Only the phone field: a LID is never a phone (§7.10 item 10).
        sender_address=m["sender_phone"] or None,
        sender_id=m["sender_id"], body=m["body"], media_name=m["media_name"] or None,
        reply_to_key=m["reply_to_id"] or None)


async def _ingest(db: Any, body: dict[str, Any], org: str
                  ) -> tuple[dict[str, Any], str, dict[str, int]]:
    """The messages or the hole of one body, in the bound org."""
    if not await wa_link.device_is(db, body["device"]):
        return {"stored": []}, "device_mismatch", {}
    if "gap" in body:
        return await _gap(db, body, org)
    cid = await wa_link.linked_channel(db, body["group_id"])
    messages = body["messages"]
    if cid is None:
        return {"stored": []}, "not_linked", {"messages": len(messages)}
    if await _over_cap(org, len(messages)):
        raise _Flood
    stored: set[str] = set()
    news: list[SourceMessage] = []

    async def flush() -> None:
        if news:
            await ingest.ingest_messages(db, cid, "trial", list(news))
            stored.update(await ingest.held_keys(db, cid, "trial", [m.source_key for m in news]))
            news.clear()

    for m in messages:
        if m["op"] == "new":
            news.append(_source(m))
            continue
        await flush()
        if await ingest.apply_change(
                db, cid, "trial", op=m["op"], target_key=m["target_id"],
                sender_id=m["sender_id"], sender_address=m["sender_phone"] or None,
                by_admin=m["by_admin"], body=m["body"], media_name=m["media_name"] or None):
            stored.add(m["id"])
    await flush()
    if stored:
        await ingest.close_gaps(db, cid, stored)
        await wa_link.touch(db, body["device"])
    ids = [m["id"] for m in messages if m["id"] in stored]
    return ({"stored": list(dict.fromkeys(ids))}, "stored",
            {"messages": len(messages), "stored": len(stored)})


async def _gap(db: Any, body: dict[str, Any], _org: str
               ) -> tuple[dict[str, Any], str, dict[str, int]]:
    gap = body["gap"]
    if gap["reason"] == "offline":
        cids = await wa_link.linked_channels(db)
    else:
        cid = await wa_link.linked_channel(db, body["group_id"])
        if cid is None:
            return {"stored": []}, "not_linked", {}
        cids = [cid]
    n = await ingest.record_gaps(
        db, cids, reason=gap["reason"], from_at=_at(gap["from"]), to_at=_at(gap["to"]),
        message_key=gap["message_id"])
    return {"stored": []}, "gap", {"channels": len(cids), "gaps": n}


async def _event(db: Any, body: dict[str, Any], _org: str
                 ) -> tuple[dict[str, Any], str, dict[str, int]]:
    changed = await wa_link.apply_event(db, body["device"], body["event"], body.get("name"))
    return {"stored": []}, f"event_{body['event']}", {"changed": int(changed)}


Work = Callable[[Any, dict[str, Any], str],
               Awaitable[tuple[dict[str, Any], str, dict[str, int]]]]


async def _in_tenant(org: str, work: Work, body: dict[str, Any]
                     ) -> tuple[int, dict[str, Any], str, dict[str, int]]:
    """Run *work* in a session bound to the org of the header. A fault of one
    row rolls back and answers 200. A fault of the database answers 503."""
    try:
        try:
            async with tenant_session(org) as db:
                try:
                    answer, code, counts = await work(db, body, org)
                except IngestError as exc:
                    if ingest.row_fault(exc.failure):
                        raise _RowFault from None
                    raise
                except TeamStoreError as exc:
                    # The database refused a statement of a device or a link.
                    # A fault of the data of the row holds no line.
                    if ingest.row_fault(exc.failure):
                        raise _RowFault from None
                    raise
                except TeamChannelError:
                    raise _RowFault from None
        except _RowFault:
            return 200, {"stored": []}, "row_fault", {}
        except _Flood:
            return 503, {}, "flood", {"messages": len(body.get("messages", ()))}
    except Exception as exc:  # the type only, never the text
        _log.warning("team_chats.wa_door_db_fault", error=type(exc).__name__)
        return 503, {}, "db_fault", {}
    return 200, answer, code, counts


# ── The door ────────────────────────────────────────────────────────────────

async def _door(request: Request, path: str, schema: str, work: Work) -> Response:
    if not _loopback(request):
        _note(path, 404, "not_loopback")
        return _plain(404)
    secret = str(getattr(get_settings(), "wa_group_trial_secret", "") or "")
    if not secret:
        _note(path, 404, "no_secret")
        return _plain(404)
    try:
        raw = bytes(await read_capped(request, MAX_BODY, HTTPException(413)))
    except HTTPException:
        _note(path, 413, "too_large")
        return _plain(413)
    t = request.headers.get(wa_wire.TIME_HEADER, "")
    org = request.headers.get(wa_wire.ORG_HEADER, "")
    signature = request.headers.get(wa_wire.SIGNATURE_HEADER, "")
    k = wa_wire.keys(secret)
    if not (wa_wire.good_org(org) and wa_wire.fresh(t, _now())
            and wa_wire.verify_request(k, t, path, org, raw, signature)):
        _note(path, 401, "bad_signature")
        return _plain(401)
    try:
        plain = wa_wire.open_envelope(k, raw, wa_wire.request_aad(t, path, org))
        body = json.loads(plain)
    except (wa_wire.WireError, ValueError, RecursionError):
        _note(path, 401, "bad_envelope", org)
        return _plain(401)
    if not wa_wire.fits(schema, body):
        _note(path, 422, "bad_body", org)
        return _plain(422)
    if not team_chats_connect_allowed(org):
        _note(path, 404, "closed", org)
        return _signed(k, 404, signature, {})
    status, answer, code, counts = await _in_tenant(org, work, body)
    _note(path, status, code, org, **counts)
    return _signed(k, status, signature, answer)


@door_router.post("/ingest", include_in_schema=False)
async def wa_ingest(request: Request) -> Response:
    """The messages and the holes of a linked device (§7.12.2)."""
    return await _door(request, INGEST_PATH, "ingest", _ingest)


@door_router.post("/wa-event", include_in_schema=False)
async def wa_event(request: Request) -> Response:
    """A change of a linked device (§7.12.2 rule 10)."""
    return await _door(request, EVENT_PATH, "event", _event)


def check_schemas() -> bool:
    """Log ONE fixed line at the start of the gateway when a schema of
    ``contract/v2`` does not load. The door then answers no message."""
    present = wa_wire.schemas_present()
    if not present:
        _log.warning("wa_door_schemas_missing")
    return present
