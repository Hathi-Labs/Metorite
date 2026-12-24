"""WS-WB WB-1d-1 — the media fetch of the org numbers.

Spec: ``project-docs/specs/whatsapp_bots.md`` §12 and §14.3 (WB-1d-1). Task 4636.

A sweep every :data:`FETCH_EVERY_S` seconds. Each pass binds each org of
``WHATSAPP_BOTS_ORGS`` in turn (``org_events.bot_organization_ids`` and
``org_events.bots_enabled``, the one reader of the flag). It reads at most
:data:`PASS_LIMIT` ``wa_media`` rows of the org numbers of that org, with
``storage_path`` NULL and no end state, oldest first. With the flag empty it
reads nothing and calls no driver.

For each row, in this order. The first check that matches ends the row:

1. A kind with no cap and no mime list ends ``bad_mime``.
2. A media id that is not ASCII digits ends ``bad_media_id``. No driver call.
3. A row older than :data:`MEDIA_ID_LIFE` ends ``failed`` with
   ``media_id_expired``. No driver call.
4. With the object store off, the row ends ``store_off``. No driver call, so
   no bytes go anywhere.
5. One call resolves the media id (``resolve_media``). The URL that it gives
   lives a short time. No row and no log line holds it.
6. A mime type outside the list of its kind ends ``bad_mime``. A size over
   the cap of its kind ends ``too_large``. A URL that is not https on a host
   of ``cloud_api.MEDIA_HOSTS`` ends ``bad_media_host``. None of the three
   sends the GET, so the bearer token goes to no other host.
7. A URL older than :data:`URL_DEADLINE_S` is not used. Its age counts from
   the return of the resolve, and the sweep reads it again just before the
   GET. The GET gets only the time that is left, so a slow GET stops at the
   deadline too. Each case is a ``url_expired`` fault, and the next pass
   resolves the id again.
8. One GET (``fetch_media_url``), streamed, with the cap of the kind. Past
   the cap it ends ``too_large`` and stores nothing.
9. When the webhook gave a sha256, a mismatch ends ``hash_mismatch`` and
   stores nothing.
10. The store adapter puts the bytes in the object store, under a key of the
    bound org with the app slug ``whatsapp``. The key goes to
    ``storage_path``, and the row ends ``stored``.

The rules that keep it safe:

* **No connection across a Meta call.** The read of the rows, the read of
  the driver and each write are their own short ``tenant_session``. None is
  open while Meta or the store answers (the WB-1c rule).
* **A fault** (a network fault, a Meta error, an old URL, a store fault, an
  error of the code) adds 1 to ``fetch_tries`` in a new short session. The
  third try ends the row ``failed`` (the WB-5b poison-row rule). So a poison
  row never blocks the newer rows.
* **Each write is conditional** on ``storage_path`` NULL and no end state.
  So a row that another pass ended stays as it is.
* **No credit and no transcript.** This module imports no ``acb_stt``, no
  ``boto3`` and no S3 client. ``transcription_status`` stays as ingest wrote it.
* **A log line** holds the org, the account, the media row id, a state and a
  code. Never the token, the URL, the media id or a ``wamid``.

Fences: ``tests/unit/test_wa_media_fetch.py`` and
``tests/unit/test_wa_media_fetch_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import hashlib
import hmac
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from acb_common import get_logger
from gateway.db import bind_tenant, release_tenant, tenant_session
from gateway.routes.whatsapp import org_events, reauth
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.org_media")

# ── The constants ───────────────────────────────────────────────────────────

#: The time between two passes, in seconds.
FETCH_EVERY_S = 30.0
#: The longest wait of the gateway shutdown for the sweep to stop, in
#: seconds. ``test_gateway_drain.py`` counts it in the restart gap. A cancel
#: leaves the row as it was, and the next pass fetches it again.
FETCH_STOP_S = 0.2
#: The most media rows of one org in one pass.
PASS_LIMIT = 10
#: The faults of a row. The third ends it ``failed``.
FETCH_MAX_TRIES = 3
#: The longest time of one GET, in seconds. Past it, the GET is a fault.
FETCH_TOTAL_S = 120.0
#: The oldest URL that the GET may use, in seconds after the resolve. Meta
#: says a URL lives 5 minutes. [GAP] §17: no one read that again, so the
#: deadline keeps a margin of one minute.
URL_DEADLINE_S = 240.0
#: How long Meta keeps a media id after receipt. [GAP] §17: no one read it.
#: This is one fixed constant. A row older than it ends ``failed``.
MEDIA_ID_LIFE = timedelta(days=30)
#: The app slug of each object key of this sweep.
APP_SLUG = "whatsapp"

_KB = 1024
_MB = 1024 * 1024
#: The cap of each kind, in bytes. Fixed constants, not the plan (WB-1d-2
#: owns the plan cap). The values are the media limits of Meta [R], from the
#: WhatsApp Cloud API media page. No one read them again in this build.
SIZE_CAPS: dict[str, int] = {
    "image": 5 * _MB,
    "sticker": 500 * _KB,
    "audio": 16 * _MB,
    "voice": 16 * _MB,
    "video": 16 * _MB,
    "document": 100 * _MB,
}
_AUDIO = frozenset({"audio/aac", "audio/amr", "audio/mpeg", "audio/mp4", "audio/ogg"})
#: The mime types of each kind, without parameters such as ``codecs``. The
#: lists are the media types of Meta [R], as :data:`SIZE_CAPS`.
MIME_TYPES: dict[str, frozenset[str]] = {
    "image": frozenset({"image/jpeg", "image/png"}),
    "sticker": frozenset({"image/webp"}),
    "audio": _AUDIO,
    "voice": _AUDIO,
    "video": frozenset({"video/mp4", "video/3gpp"}),
    "document": frozenset({
        "application/pdf",
        "text/plain",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }),
}

#: The end states. The CHECK ``wa_media_fetch_state`` holds the same set.
STORED = "stored"
BAD_MEDIA_ID = "bad_media_id"
BAD_MEDIA_HOST = "bad_media_host"
TOO_LARGE = "too_large"
BAD_MIME = "bad_mime"
HASH_MISMATCH = "hash_mismatch"
STORE_OFF = "store_off"
FAILED = "failed"
END_STATES = frozenset({STORED, BAD_MEDIA_ID, BAD_MEDIA_HOST, TOO_LARGE, BAD_MIME,
                        HASH_MISMATCH, STORE_OFF, FAILED})

#: The outcome of a row whose number waits for a new token (WS-20 WA-C4a). It
#: is no end state, and no column holds it.
HELD = "held"

#: The fault codes of the driver that end a row at once. Each other code of
#: ``MediaFetchError`` is a fault, and it adds a try.
_DRIVER_ENDS: dict[str, tuple[str, str | None]] = {
    BAD_MEDIA_ID: (BAD_MEDIA_ID, None),
    BAD_MEDIA_HOST: (BAD_MEDIA_HOST, None),
    TOO_LARGE: (TOO_LARGE, None),
    "driver_unsupported": (FAILED, "driver_unsupported"),
}
#: The fault codes that a row may hold in ``fetch_error``. A code of the
#: driver that is not here is written as ``fetch_fault``.
_FAULT_CODES = frozenset({
    "http_error", "bad_reply", "transport_error", "redirect", "url_expired",
    "timeout", "driver_unavailable", "store_error", "error",
})


# ── The store adapter ───────────────────────────────────────────────────────


class MediaStore(Protocol):
    """Where the bytes go. Two implementations only: :class:`ObjectStoreMedia`
    (production) and the in-memory fake of ``test_wa_media_fetch.py``. No
    bytes go to a Postgres column or to the disk of the box (D108)."""

    def enabled(self) -> bool:
        """True when the store takes bytes."""
        ...

    async def put(self, data: bytes, *, content_type: str, organization_id: str,
                  max_bytes: int) -> str:
        """Store *data* and return its object key."""
        ...


class StoreOff(Exception):
    """The store is off. The row ends ``store_off``."""


class ObjectStoreMedia:
    """The production store: ``acb_common.object_store.put_bytes`` with the
    app slug ``whatsapp``. The key comes from ``object_store.new_key`` for
    the bound org."""

    def enabled(self) -> bool:
        from acb_common import object_store

        return object_store.enabled()

    async def put(self, data: bytes, *, content_type: str, organization_id: str,
                  max_bytes: int) -> str:
        from acb_common import object_store

        try:
            stored = await object_store.put_bytes(
                APP_SLUG, data, content_type=content_type,
                organization_id=organization_id, max_bytes=max_bytes)
        except object_store.ObjectStoreDisabled:
            raise StoreOff() from None
        return stored.key


# ── The pure rules ──────────────────────────────────────────────────────────


def base_mime(value: Any) -> str:
    """The mime type without parameters, in lower case. Pure."""
    if not isinstance(value, str):
        return ""
    return value.split(";", 1)[0].strip().lower()


def mime_allowed(kind: Any, mime: Any) -> bool:
    """True when *mime* is on the list of *kind*. Pure."""
    return base_mime(mime) in MIME_TYPES.get(str(kind or ""), frozenset())


def hash_matches(expected: str, data: bytes) -> bool:
    """True when *expected* is the sha256 of *data*, in hex or in base64.
    [GAP]: no one read which form Meta sends, so both pass. Pure."""
    digest = hashlib.sha256(data).digest()
    value = expected.strip()
    if hmac.compare_digest(value.lower().encode(), digest.hex().encode()):
        return True
    padded = value + "=" * (-len(value) % 4)
    for decode in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            if hmac.compare_digest(decode(padded.encode("ascii")), digest):
                return True
        except (binascii.Error, ValueError, UnicodeEncodeError):
            continue
    return False


def is_old(created_at: datetime | None, now: datetime) -> bool:
    """True when a row is older than :data:`MEDIA_ID_LIFE`. Pure."""
    return created_at is not None and now - created_at > MEDIA_ID_LIFE


def fault_code(reason: str) -> str:
    """The code that a fault writes. Only a code of a fixed list. Pure."""
    return reason if reason in _FAULT_CODES else "fetch_fault"


# ── The SQL (each in its own short session of the bound org) ────────────────

# The org numbers only (`owner_kind = 'org'`), inbound only. A member row of
# the same org stays for the member path.
_OPEN_SQL = """SELECT md.id, md.wa_media_id, md.sha256, md.size_bytes, md.created_at,
       md.fetch_tries, m.kind, m.account_id
  FROM wa_media md
  JOIN wa_messages m ON m.id = md.message_id
  JOIN wa_accounts a ON a.id = m.account_id
 WHERE md.storage_path IS NULL AND md.fetch_state IS NULL
   AND a.owner_kind = 'org' AND m.direction = 'in'
   AND NOT (CAST(:hold AS boolean) AND COALESCE(a.sync_status, '') = :held)
 ORDER BY md.created_at, md.id
 LIMIT :n"""

_OPEN_ROW = "WHERE id = CAST(:id AS uuid) AND storage_path IS NULL AND fetch_state IS NULL"

_END_SQL = f"""UPDATE wa_media SET fetch_state = :state, fetch_error = :code, fetched_at = now()
 {_OPEN_ROW}
 RETURNING id"""

_STORED_SQL = f"""UPDATE wa_media SET storage_path = :key, fetch_state = 'stored',
       fetch_error = NULL, fetched_at = now(), size_bytes = COALESCE(size_bytes, :n)
 {_OPEN_ROW}
 RETURNING id"""

# `fetch_tries` on the right side is the value before the UPDATE.
_TRY_SQL = f"""UPDATE wa_media SET fetch_tries = fetch_tries + 1, fetch_error = :code,
       fetch_state = CASE WHEN fetch_tries + 1 >= :max THEN 'failed' END,
       fetched_at = CASE WHEN fetch_tries + 1 >= :max THEN now() END
 {_OPEN_ROW}
 RETURNING fetch_state"""


async def open_rows(org: str, limit: int = PASS_LIMIT) -> list[Any]:
    """The oldest open media rows of the org numbers of the bound org. With
    ``WHATSAPP_REAUTH_ORGS`` on, the rows of a marked number wait (WA-C4a)."""
    async with tenant_session(org) as db:
        return list((await db.execute(text(_OPEN_SQL), {
            "n": int(limit), "hold": reauth.reauth_enabled(org),
            "held": reauth.REAUTH_NEEDED})).fetchall())


async def end_row(org: str, media_id: str, state: str, code: str | None) -> bool:
    """End one open row with *state*. False when it was not open."""
    if state not in END_STATES or state == STORED:
        raise ValueError(f"not an end state of a fault or a refusal: {state!r}")
    async with tenant_session(org) as db:
        row = (await db.execute(text(_END_SQL), {
            "id": media_id, "state": state, "code": code})).fetchone()
    return row is not None


async def store_row(org: str, media_id: str, key: str, size: int) -> bool:
    """Write the object key of one open row. False when it was not open."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_STORED_SQL), {
            "id": media_id, "key": key, "n": int(size)})).fetchone()
    return row is not None


async def note_fault(org: str, media_id: str, code: str,
                     max_tries: int = FETCH_MAX_TRIES) -> str | None:
    """Add 1 to the tries of one open row. The try *max_tries* ends it
    ``failed``. Returns the state after the UPDATE (None while it stays
    open), or ``"gone"`` when the row was not open."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_TRY_SQL), {
            "id": media_id, "code": fault_code(code), "max": int(max_tries)})).fetchone()
    if row is None:
        return "gone"
    return None if row.fetch_state is None else str(row.fetch_state)


async def driver_for(org: str, account_id: str) -> Any:
    """The driver of one org number, read in ONE short session. The session
    closes before the caller reaches Meta."""
    from gateway.routes.whatsapp import core

    async with tenant_session(org) as db:
        provider, _store, _row = await core._provider_for_account(db, account_id)
    return provider


# ── One row ─────────────────────────────────────────────────────────────────


class _Fault(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Held(Exception):
    """Meta refuses the token of the number (WS-20 WA-C4a). The row stays
    open, with no try more, and it waits for a new token."""


def _ids(org: str, row: Any, **more: Any) -> dict[str, Any]:
    return {"organization_id": org, "account_id": str(row.account_id),
            "media_row": str(row.id), **more}


def precheck(row: Any, store: MediaStore, now: datetime) -> tuple[str, str | None] | None:
    """Checks 1 to 4 and the size of the webhook, before any driver call.
    Returns ``(state, code)`` of the end, or None to go on. Pure."""
    from whatsapp_ingestion.providers.cloud_api import is_media_id

    cap = SIZE_CAPS.get(str(row.kind or ""))
    if cap is None:
        return BAD_MIME, "kind_not_listed"
    if not is_media_id(row.wa_media_id):
        return BAD_MEDIA_ID, None
    if is_old(row.created_at, now):
        return FAILED, "media_id_expired"
    if not store.enabled():
        return STORE_OFF, None
    if row.size_bytes is not None and int(row.size_bytes) > cap:
        return TOO_LARGE, None
    return None


def ref_refusal(kind: str, ref: Any) -> str | None:
    """Check 6, on what the resolve gave, before the GET: the end state, or
    None to go on. Pure."""
    from whatsapp_ingestion.providers.cloud_api import is_media_url

    if base_mime(ref.mime_type) not in MIME_TYPES[kind]:
        return BAD_MIME
    if ref.file_size is not None and ref.file_size > SIZE_CAPS[kind]:
        return TOO_LARGE
    if not is_media_url(ref.url):
        return BAD_MEDIA_HOST
    return None


def _driver_end(exc: Any) -> tuple[str, str | None]:
    """The end of a driver code that ends a row, else raise a fault."""
    if exc.reason in _DRIVER_ENDS:
        return _DRIVER_ENDS[exc.reason]
    raise _Fault(exc.reason)


async def _fetch_bytes(
    org: str, row: Any, store: MediaStore, clock: Callable[[], float],
    driver_for_: Callable[[str, str], Awaitable[Any]],
) -> tuple[str, str | None, bytes | None, str]:
    """The checks and the two Meta calls of one row. Returns
    ``(state, code, data, mime)``. ``state`` is ``stored`` when *data*
    must go to the store. Raises :class:`_Fault` for a fault, and
    :class:`_Held` when Meta refuses the token of the number."""
    from whatsapp_ingestion.providers.base import MediaFetchError

    ended = precheck(row, store, datetime.now(UTC))
    if ended is not None:
        return ended[0], ended[1], None, ""
    kind = str(row.kind)
    cap = SIZE_CAPS[kind]
    try:
        driver = await driver_for_(org, str(row.account_id))
    except asyncio.CancelledError:
        raise
    except reauth.NumberNeedsReauth:
        raise _Held() from None
    except Exception:
        raise _Fault("driver_unavailable") from None

    try:
        ref = await driver.resolve_media(row.wa_media_id)
    except MediaFetchError as exc:
        if await reauth.note_refusal(exc, driver) != reauth.NOT_REFUSED:
            raise _Held() from None
        state, code = _driver_end(exc)
        return state, code, None, ""
    # The URL is born when the resolve returns. Its age counts from here.
    born = clock()
    refusal = ref_refusal(kind, ref)
    if refusal is not None:
        return refusal, None, None, ""
    # Read the age again just before the GET. The GET gets only the time
    # that is left in the life of the URL, so it cannot run past the deadline.
    left = URL_DEADLINE_S - (clock() - born)
    if left <= 0:
        raise _Fault("url_expired")
    bound = min(FETCH_TOTAL_S, left)

    try:
        data = await asyncio.wait_for(
            driver.fetch_media_url(ref.url, max_bytes=cap), bound)
    except MediaFetchError as exc:
        state, code = _driver_end(exc)
        return state, code, None, ""
    except TimeoutError:
        raise _Fault("url_expired" if bound < FETCH_TOTAL_S else "timeout") from None
    if len(data) > cap:
        return TOO_LARGE, None, None, ""
    if row.sha256 and not hash_matches(str(row.sha256), data):
        return HASH_MISMATCH, None, None, ""
    return STORED, None, data, base_mime(ref.mime_type)


async def fetch_row(
    org: str, row: Any, *, store: MediaStore, clock: Callable[[], float],
    driver_for_: Callable[[str, str], Awaitable[Any]],
) -> str:
    """Fetch one media row of the bound org. Returns ``stored``, an end
    state, ``fault`` (one try more), ``gone`` (another pass ended it) or
    :data:`HELD` (Meta refuses the token, and the row waits).

    It raises only a cancel. A cancel leaves the row as it was."""
    try:
        state, code, data, mime = await _fetch_bytes(org, row, store, clock, driver_for_)
        if state == STORED and data is not None:
            try:
                key = await store.put(data, content_type=mime, organization_id=org,
                                      max_bytes=SIZE_CAPS[str(row.kind)])
            except StoreOff:
                state, code = STORE_OFF, None
            except asyncio.CancelledError:
                raise
            except Exception:
                raise _Fault("store_error") from None
            else:
                if await store_row(org, str(row.id), key, len(data)):
                    _log.info("whatsapp.org_media.row", state=STORED, **_ids(org, row))
                    return STORED
                # Another pass ended the row first. The object stays in the
                # store with no row (§12, the orphan bytes, WB-12).
                _log.warning("whatsapp.org_media.orphan", **_ids(org, row))
                return "gone"
        if await end_row(org, str(row.id), state, code):
            _log.info("whatsapp.org_media.row", state=state, code=code, **_ids(org, row))
            return state
        return "gone"
    except asyncio.CancelledError:
        raise
    except _Held:
        _log.info("whatsapp.org_media.held", **_ids(org, row))
        return HELD
    except _Fault as fault:
        return await _fault(org, row, fault.code)
    except Exception as exc:  # an error of the code: a try, never a crash
        _log.warning("whatsapp.org_media.error", error_class=type(exc).__name__,
                     **_ids(org, row))
        return await _fault(org, row, "error")


async def _fault(org: str, row: Any, code: str) -> str:
    """The poison-row rule: one try more, in a NEW short session."""
    try:
        after = await note_fault(org, str(row.id), code)
    except asyncio.CancelledError:
        raise
    except Exception as again:
        _log.warning("whatsapp.org_media.try_not_counted",
                     error_class=type(again).__name__, **_ids(org, row))
        return "fault"
    _log.warning("whatsapp.org_media.fault", code=fault_code(code), state=after,
                 **_ids(org, row))
    if after == "gone":
        return "gone"
    return FAILED if after == FAILED else "fault"


# ── The pass and the loop ───────────────────────────────────────────────────


async def fetch_org(
    org: str, *, store: MediaStore | None = None,
    clock: Callable[[], float] | None = None,
    driver_for_: Callable[[str, str], Awaitable[Any]] | None = None,
) -> dict[str, int]:
    """One pass over ONE org, bound for the whole pass. Returns the count of
    each outcome. With the flag off for the org it reads nothing."""
    counts: dict[str, int] = {"rows": 0}
    if not org_events.bots_enabled(org):
        return counts
    store = store or ObjectStoreMedia()
    clock = clock or time.monotonic
    driver_for_ = driver_for_ or driver_for
    token = bind_tenant(org)
    try:
        rows = await open_rows(org)
        waiting: set[str] = set()
        for row in rows:
            if not org_events.bots_enabled(org):
                break  # the flag went off during the pass
            counts["rows"] += 1
            if str(row.account_id) in waiting:
                # Meta refused the token of this number in this pass.
                counts[HELD] += 1
                continue
            outcome = await fetch_row(org, row, store=store, clock=clock,
                                      driver_for_=driver_for_)
            counts[outcome] = counts.get(outcome, 0) + 1
            if outcome == HELD:
                waiting.add(str(row.account_id))
    finally:
        release_tenant(token)
    return counts


async def fetch_once(**kwargs: Any) -> int:
    """One pass over each org of the flag. With the flag empty it reads
    nothing. An exception of one org never stops the others. Returns the
    count of rows read."""
    total = 0
    for org in await org_events.bot_organization_ids():
        try:
            total += (await fetch_org(org, **kwargs))["rows"]
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.warning("whatsapp.org_media.org_failed", organization_id=org,
                         error_class=type(exc).__name__)
    return total


_fetch_task: asyncio.Task[None] | None = None


async def _fetch_loop() -> None:
    from acb_common.db import mark_background

    # Background work: the pass holds at most the background share of the pool.
    mark_background()
    while True:
        try:
            await fetch_once()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one bad pass never ends the loop
            _log.warning("whatsapp.org_media.pass_failed", error_class=type(exc).__name__)
        await asyncio.sleep(FETCH_EVERY_S)


async def start_fetch() -> None:
    """Start the one fetch loop (the gateway lifespan). The flag gate is in
    each pass, so ``main.py`` starts it with no condition."""
    global _fetch_task
    if _fetch_task and not _fetch_task.done():
        return
    _fetch_task = asyncio.create_task(_fetch_loop())
    _log.info("whatsapp.org_media.fetch_started")


async def stop_fetch(timeout: float = FETCH_STOP_S) -> bool:
    """Cancel the fetch loop and wait *timeout* seconds at most for it to
    end (gateway shutdown). True when it ended. A loop that does not end in
    time stays behind as a task, and the final cancel of the event loop
    cancels it again."""
    global _fetch_task
    task, _fetch_task = _fetch_task, None
    if task is None or task.done():
        return True
    task.cancel()
    with contextlib.suppress(Exception):
        await asyncio.wait({task}, timeout=max(0.0, timeout))
    if not task.done():
        _log.warning("whatsapp.org_media.fetch_stop_timeout")
        return False
    return True
