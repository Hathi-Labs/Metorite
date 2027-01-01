"""The door of the WhatsApp link service (TC-WA-1, task 4485, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.10 and §7.12.2. The wire is
``gateway.team_channels.wa_wire``.

* ``POST /internal/team-chats/ingest``: the messages and the holes of a linked
  device.
* ``POST /internal/team-chats/wa-event``: a change of a device.
* ``POST /internal/team-chats/voice``: the audio of one voice note that the
  answer of an ingest asked for (TC-8b, §7.11). ``voice.py`` does
  the work.
* ``POST /internal/team-chats/direct``: one direct message of a linked member, or
  a link message (WN-10, §7.12.8). ``whatsapp_channel/company.py`` does the work.
* ``POST /internal/team-chats/file``: one photo or file that the answer of an
  ingest asked for (FILES-1a, §7.15). ``group_files.py`` does the work.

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

The voice path and the file path differ in four points. Two requests run at one
time over both, and one more gets a plain 503 before its body is read. The body
holds :data:`MAX_VOICE` bytes at most. Step 7 asks ``team_chats_voice_allowed``
or ``team_chats_files_allowed``. Steps 8 and 9 are in ``voice.take`` and in
``group_files.take``, which open and close their own sessions. Their flood caps
are :data:`voice.NOTES_A_DAY` and :data:`group_files.FILES_A_DAY`. The answer is a signed 200 ``{}``, also for a repeat.

Each answer after step 6 is sealed and signed over
``answer.<status>.<signature of the request>`` (rule 8). A group that the org
did not link, a device JID that is not the JID of the row, and a fault of one
row get a signed 200 with an empty ``stored``. A fault of the database gets a
signed 503, so the service holds the line and nothing is lost (rule 11).

**No log line holds a body, a text, a name, a phone, a group JID, a device
JID or a QR code.** Each line holds a fixed code and counts.

Fences: ``tests/unit/test_wa_trial_ingest_r8.py``,
``tests/unit/test_wa_connect_r8.py``, ``tests/unit/test_team_chats_voice_r8.py``,
``tests/unit/test_team_chats_files_r8.py``.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger, get_settings
from fastapi import APIRouter, HTTPException, Request, Response
from gateway.db import tenant_session
from gateway.reach import team_number
from gateway.routes.team_chats import group_files, tag_run, voice
from gateway.routes.team_chats.upload import read_capped
from gateway.team_channels import answers, ingest, tags, wa_link, wa_wire
from gateway.team_channels.flags import (
    team_chats_connect_allowed,
    team_chats_files_allowed,
    team_chats_reply_allowed,
    team_chats_voice_allowed,
    team_number_allowed,
)
from gateway.team_channels.ingest import IngestError, SourceMessage
from gateway.team_channels.store import TeamChannelError, TeamStoreError

_log = get_logger("gateway.routes.team_chats.wa_door")

INGEST_PATH = "/internal/team-chats/ingest"
EVENT_PATH = "/internal/team-chats/wa-event"
VOICE_PATH = "/internal/team-chats/voice"
FILE_PATH = "/internal/team-chats/file"
DIRECT_PATH = "/internal/team-chats/direct"

#: The most bytes of a request body (§7.12.2 rule 3).
MAX_BODY = 1024 * 1024
#: The same for the voice path and the file path: 16 MB, in base64 twice.
MAX_VOICE = 30 * 1024 * 1024
#: The voice and the file requests that run at one time, over both paths. One
#: holds about 100 MB for a moment.
VOICE_SLOTS = 2
#: The most messages of one org in one minute (§7.12.1).
FLOOD_CAP = 1200
FLOOD_NAMESPACE = "wa_door"
#: The most direct messages of one org in one minute (WN-10).
DIRECT_CAP = 300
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

async def _over_cap(org: str, n: int, *, what: str = "flood", cap: int = FLOOD_CAP) -> bool:
    """Count *n* messages of the org in this minute. True past *cap*. A store that does not answer counts nothing, and the
    door takes the message (§7.12.1)."""
    from acb_common import tenant_redis

    try:
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(org):
            minute = str(int(_now()) // _FLOOD_WINDOW_S)
            counter = tenant_redis.key(FLOOD_NAMESPACE, what, minute)
            count = int(await client.incr(counter, n))
            if count == n:
                await client.expire(counter, 2 * _FLOOD_WINDOW_S)
    except Exception as exc:
        _log.warning("team_chats.wa_door_cap_unavailable", error=type(exc).__name__)
        return False
    return count > cap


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
    news: list[tags.Heard] = []
    tagged = 0

    async def flush() -> None:
        nonlocal tagged
        if news:
            new = [h.message for h in news]
            await ingest.ingest_messages(db, cid, "trial", new)
            stored.update(await ingest.held_keys(db, cid, "trial", [m.source_key for m in new]))
            # FO-71b: who tagged Mira. Off the flag no tag is stored, so a
            # later flip answers no old message.
            if team_chats_reply_allowed(org):
                tagged += await tags.record(db, cid, "trial", news)
            news.clear()

    # FO-71b: a person can send a message with the id of an answer of Mira. The
    # store then holds the words of that person as hers.
    fresh = [m["id"] for m in messages if m["op"] == "new"]
    taken = await answers.mine(db, cid, fresh) if fresh else set()
    for m in messages:
        if m["op"] == "new" and m["id"] in taken:
            continue
        if m["op"] == "new":
            news.append(tags.Heard(_source(m), bool(m.get("mentions_me"))))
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
    ids = list(dict.fromkeys(m["id"] for m in messages if m["id"] in stored))
    asks = await _asks(db, org, cid, [m for m in messages if m["id"] in stored])
    counts = {"messages": len(messages), "stored": len(stored), "tags": tagged,
              "voice": len(asks.get("voice", ())), "files": len(asks.get("files", ()))}
    return {"stored": ids, **asks}, "stored", counts


async def _asks(db: Any, org: str, cid: str, stored: list[dict[str, Any]]) -> dict[str, Any]:
    """The voice notes and the files whose bytes the gateway wants. No empty list."""
    def sent(kind: str) -> list[tuple[str, str, str | None]]:
        return [(m["id"], m["sender_id"], m["sender_phone"] or None) for m in stored
                if m["op"] == "new" and m["kind"] == kind]

    asks = {"voice": await voice.asked(db, org, cid, sent("voice")),
            "files": await group_files.asked(db, org, cid, sent("media"))}
    return {name: ask for name, ask in asks.items() if ask}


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

async def _aside(raw: bytes, work: Callable[..., Any], *args: Any) -> Any:
    """Run *work* in a thread when the body is large, so 30 MB of crypto holds
    no other request of the gateway."""
    if len(raw) <= MAX_BODY:
        return work(*args)
    return await asyncio.to_thread(work, *args)


Run = Callable[[str, dict[str, Any]], Awaitable[tuple[int, dict[str, Any], str, dict[str, int]]]]


def _opened(k: wa_wire.Keys, raw: bytes, aad: bytes, schema: str) -> tuple[Any, str | None]:
    """The plain body, or the code of the fault."""
    try:
        body = json.loads(wa_wire.open_envelope(k, raw, aad))
    except (wa_wire.WireError, ValueError, RecursionError):
        return None, "bad_envelope"
    return (body, None) if wa_wire.fits(schema, body) else (None, "bad_body")


async def _door(request: Request, path: str, schema: str, run: Run,
                allowed: Callable[[str], bool], cap: int = MAX_BODY) -> Response:
    if not _loopback(request):
        _note(path, 404, "not_loopback")
        return _plain(404)
    secret = str(getattr(get_settings(), "wa_group_trial_secret", "") or "")
    if not secret:
        _note(path, 404, "no_secret")
        return _plain(404)
    try:
        raw = bytes(await read_capped(request, cap, HTTPException(413)))
    except HTTPException:
        _note(path, 413, "too_large")
        return _plain(413)
    t = request.headers.get(wa_wire.TIME_HEADER, "")
    org = request.headers.get(wa_wire.ORG_HEADER, "")
    signature = request.headers.get(wa_wire.SIGNATURE_HEADER, "")
    k = wa_wire.keys(secret)
    if not (wa_wire.good_org(org) and wa_wire.fresh(t, _now())
            and await _aside(raw, wa_wire.verify_request, k, t, path, org, raw, signature)):
        _note(path, 401, "bad_signature")
        return _plain(401)
    body, fault = await _aside(raw, _opened, k, raw, wa_wire.request_aad(t, path, org), schema)
    del raw
    if fault is not None:
        status = 401 if fault == "bad_envelope" else 422
        _note(path, status, fault, org)
        return _plain(status)
    if not allowed(org):
        _note(path, 404, "closed", org)
        return _signed(k, 404, signature, {})
    status, answer, code, counts = await run(org, body)
    _note(path, status, code, org, **counts)
    return _signed(k, status, signature, answer)


@door_router.post("/ingest", include_in_schema=False)
async def wa_ingest(request: Request) -> Response:
    """The messages and the holes of a linked device (§7.12.2)."""
    async def run(org: str, body: dict[str, Any]) -> tuple[int, dict[str, Any], str, dict[str, int]]:
        done = await _in_tenant(org, _ingest, body)
        if done[3].get("tags"):
            tag_run.wake()  # after the commit. No model runs inside this request.
        return done

    return await _door(request, INGEST_PATH, "ingest", run, team_chats_connect_allowed)


@door_router.post("/wa-event", include_in_schema=False)
async def wa_event(request: Request) -> Response:
    """A change of a linked device (§7.12.2 rule 10)."""
    async def run(org: str, body: dict[str, Any]
                  ) -> tuple[int, dict[str, Any], str, dict[str, int]]:
        done = await _in_tenant(org, _event, body)
        if done[0] == 200 and body["event"] == "connected":
            team_number.push_mode_soon(org)  # WN-10: a stopped device missed it
        return done

    return await _door(request, EVENT_PATH, "event", run, team_chats_connect_allowed)


async def _direct(org: str, body: dict[str, Any]
                  ) -> tuple[int, dict[str, Any], str, dict[str, int]]:
    """One direct message (WN-10). A signed 404 when the switch of the admin is
    off, so the service drops the message."""
    from gateway.routes.whatsapp_channel import company

    try:
        async with tenant_session(org) as db:
            if not await team_number.is_device(db, body["device"]):
                return 404, {}, "direct_off", {}
        if await _over_cap(org, 1, what="direct", cap=DIRECT_CAP):
            return 503, {}, "flood", {}
        person, code = await company.take(org, body, _at(body["sent_at"]))
    except Exception as exc:  # the type only, never the text
        _log.warning("team_chats.wa_door_db_fault", error=type(exc).__name__)
        return 503, {}, "db_fault", {}
    return 200, {"person": person}, code, {}


@door_router.post("/direct", include_in_schema=False)
async def wa_direct(request: Request) -> Response:
    """A direct message of a linked member, or a link message (§7.12.8)."""
    return await _door(request, DIRECT_PATH, "direct", _direct, team_number_allowed)


#: The voice and the file requests that run now. One event loop counts them.
_voice_busy = 0

Take = Callable[[str, dict[str, Any]], Awaitable[tuple[str, dict[str, int]]]]


async def _taken(take: Take, org: str, body: dict[str, Any]
                 ) -> tuple[int, dict[str, Any], str, dict[str, int]]:
    try:
        code, counts = await take(org, body)
    except Exception as exc:  # the type only, never the text
        _log.warning("team_chats.wa_door_db_fault", error=type(exc).__name__)
        return 503, {}, "db_fault", {}
    if code == "voice_done":
        tag_run.wake()  # a voice note that tags Mira waits for its words
    return 200, {}, code, counts


async def _large(request: Request, path: str, schema: str, take: Take,
                 allowed: Callable[[str], bool]) -> Response:
    """One request with a large body, in one of the :data:`VOICE_SLOTS`."""
    global _voice_busy
    if not _loopback(request):
        _note(path, 404, "not_loopback")
        return _plain(404)
    if _voice_busy >= VOICE_SLOTS:
        _note(path, 503, "busy")
        return _plain(503)
    _voice_busy += 1
    try:
        return await _door(request, path, schema, lambda org, body: _taken(take, org, body),
                           allowed, MAX_VOICE)
    finally:
        _voice_busy -= 1


@door_router.post("/voice", include_in_schema=False)
async def wa_voice(request: Request) -> Response:
    """The audio of one voice note (§7.11 item 3)."""
    return await _large(request, VOICE_PATH, "voice", voice.take, team_chats_voice_allowed)


@door_router.post("/file", include_in_schema=False)
async def wa_file(request: Request) -> Response:
    """One photo or file of a group (§7.15.3)."""
    return await _large(request, FILE_PATH, "file", group_files.take, team_chats_files_allowed)


def check_schemas() -> bool:
    """Log ONE fixed line at the start of the gateway when a schema of
    ``contract/v2`` does not load. The door then answers no message."""
    present = wa_wire.schemas_present()
    if not present:
        _log.warning("wa_door_schemas_missing")
    return present
