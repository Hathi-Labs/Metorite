"""CRM · the pictures of a web form (CRM-FORMS WF-4, slice LP-3, task 5900).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-4 build notes".
Table: ``crm_form_pictures`` (migration 702). Epic 4933.

    POST   /crm/forms/pictures    201 {id, width, height, bytes, name}
    GET    /crm/forms/pictures    {items: [{id, name}]}, ?ids=<id>,<id>

This module is the one writer and the one reader of the table. A part of a
landing page (``form_landing``, the kind ``picture``) names a row by its id. So
does the look ``picture`` of a form (``form_design``, WF-3e).

**What is stored is what the confined child wrote, never what came in.** The
body is ``{"data": "<base64>", "name": "<file name>"}``, of at most
:data:`UPLOAD_MAX` bytes. The type
comes from the bytes, and only a PNG and a JPEG pass. The child of
``gateway/signature_image.py`` reads the size of the image from its header and
refuses more than 40 million pixels, so no bomb is decoded. Then it decodes the
image, turns it upright, and writes a new one of at most :data:`SIDE_MAX` pixels
and :data:`PICTURE_MAX` bytes. No EXIF and no GPS block survives. No database
session is open while it runs. Pictures take all children but one
(:data:`AT_ONCE`), so a signature or a profile photo always finds one. The orgs
take turns (:class:`_Turns`), so the many uploads of one org stop no other org.

**The name** of the file is for a member only: a card of the chat and the editor
say which picture a page has. It is outside data, so :func:`clean_name` cuts it
to one short line, and each reader fences or escapes it. No public page has it.

**The shelf.** An org holds at most :data:`SHELF_MAX` pictures, and the same
bytes once. An upload into a full shelf first removes each picture that no form
names and that nobody uploaded for :data:`SPARE_HOURS`. An editor holds an id
before its first save, and an Undo brings a removed part back, so a young row
stays. With no row to remove, the upload is 409 ``pictures_full``.

**On the page.** A picture has no address. The page holds its bytes as a
``data:`` value, as the logo does, because the public host serves three paths
only (the Caddy allowlist). :func:`read` runs for each anonymous view. It reads
the hash of each id under RLS, so a deleted row and a row of another org draw
nothing. The bytes of a hash come from a cache of this process, of at most
:data:`CACHE_MAX` bytes. It never raises, because a page with no picture is
better than no page. The type of a ``data:`` value comes from the bytes.

**Tenancy (R5).** The org is the bound session of the request or of the door.
No body key names it. Each statement names the org too, and the cache key holds
it.

Fences: ``tests/unit/test_crm_form_pictures.py`` and
``tests/unit/test_crm_form_pictures_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import re
import threading
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Query, Request
from gateway import signature_image
from gateway.avatar import AvatarError, sniff
from gateway.routes.crm import flags, form_design, form_landing
from gateway.routes.crm.core import _tenant_session, current_tenant, router
from sqlalchemy import text

_log = get_logger("gateway.crm.form_pictures")

#: The most bytes of one upload.
UPLOAD_MAX = 5 * 1024 * 1024
#: The most bytes of the JSON around them: base64 makes 4 of each 3.
BODY_MAX = UPLOAD_MAX * 4 // 3 + 4096
#: The most bytes of one stored picture, and its longest side in pixels. The
#: CHECKs of migration 702 hold the same two numbers.
PICTURE_MAX = 180 * 1024
SIDE_MAX = 1280
#: The most pictures of one org.
SHELF_MAX = 100
#: A picture that no form names stays this long after its last upload. It is
#: longer than a day of work, because an editor can hold a picture unsaved.
SPARE_HOURS = 12
#: The most letters of the name of a file. The CHECK of migration 702 holds it.
NAME_MAX = 120
#: The most bytes of the cache of drawn pictures in this process.
CACHE_MAX = 24 * 1024 * 1024
#: The most pictures at one time in this process: one child stays free for the
#: other images of the gateway (``signature_image.MAX_CHILDREN``).
AT_ONCE = max(1, signature_image.MAX_CHILDREN - 1)
#: How long an upload waits for its turn. It is longer than one child can run,
#: so an org never loses its turn to one slow picture of another org.
WAIT_S = signature_image.TIMEOUT_S + 2.0
#: The most ids of one read of names.
READ_MAX = 16

_MAGIC = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}

#: The words of each refusal. A member reads them in the editor and the chat.
_TOO_LARGE = ("This picture is larger than 5 MB. Make it smaller, then add it again.", 413)
_NOT_ONE = ("This file is not a picture that a page can show. Use a PNG or a JPEG.", 422)
_BROKEN = ("This picture could not be read. It may be damaged. Use another one.", 422)
_PIXELS = ("This picture has too many pixels. Make it smaller, then add it again.", 422)
_HEAVY = ("This picture has too much detail for a page. Use a simpler one, or save it as a JPEG.",
          422)
_BUSY = ("Other pictures are being read now. Try again in a moment.", 503)
_FULL = (f"Your company holds {SHELF_MAX} pictures, the most that it can. Take a picture out of a "
         "form that you no longer use, and save that form. A picture that no form uses makes room "
         f"{SPARE_HOURS} hours after it was added.", 409)
_CODES: dict[str, tuple[str, tuple[str, int]]] = {
    "size": ("picture_too_large", _TOO_LARGE),
    "broken": ("picture_invalid", _BROKEN),
    "failed": ("picture_invalid", _BROKEN),
    "pixels": ("picture_invalid", _PIXELS),
    "too_big": ("picture_invalid", _HEAVY),
}


def _refuse(code: str, words: tuple[str, int]) -> HTTPException:
    return HTTPException(status_code=words[1], detail={"code": code, "message": words[0]})


# ── The upload ──────────────────────────────────────────────────────────────


async def _body(request: Request) -> bytes:
    """The body, read with a cap. A large one stops here, and not in memory."""
    out = bytearray()
    async for chunk in request.stream():
        out += chunk
        if len(out) > BODY_MAX:
            raise _refuse("picture_too_large", _TOO_LARGE)
    return bytes(out)


async def read_upload(request: Request) -> tuple[bytes, str | None]:
    """The bytes of the picture in the body of *request*, and the name of its file."""
    return await asyncio.to_thread(_decode, await _body(request))


def _decode(raw: bytes) -> tuple[bytes, str | None]:
    """The bytes of the picture in a body and the name of its file, or a
    refusal."""
    try:
        body = json.loads(raw or b"null")
    except (ValueError, RecursionError):
        body = None
    data = body.get("data") if isinstance(body, dict) and set(body) <= {"data", "name"} else None
    if not isinstance(data, str):
        raise _refuse("picture_invalid", _NOT_ONE)
    try:
        return base64.b64decode(data, validate=True), clean_name(body.get("name"))
    except (binascii.Error, ValueError):
        raise _refuse("picture_invalid", _NOT_ONE) from None


def clean_name(value: Any) -> str | None:
    """The name of a file as one short line, or None. It holds no path, no
    control character and no character that a person cannot see, such as a mark
    that turns the letters around. A long one keeps its ending."""
    if not isinstance(value, str):
        return None
    last = re.split(r"[\\/]", value[:4096])[-1]
    name = " ".join(form_landing.seen_text(last).split())
    if len(name) > NAME_MAX:
        tail = re.search(r"\.[A-Za-z0-9]{1,5}\Z", name)
        end = "…" + (tail.group() if tail else "")
        name = name[: NAME_MAX - len(end)].rstrip() + end
    return name or None


@dataclass(frozen=True, slots=True)
class Made:
    """A picture as the child wrote it."""

    data: bytes
    width: int
    height: int


class _Turns:
    """Whose picture runs now, and whose is next. An org has one at a time, and
    the process :data:`AT_ONCE`. When its picture is DONE, an org goes to the
    end of the line, behind each org that came while it ran. So an org that
    sends many pictures waits for itself, and the next org waits for one picture
    of each org before it."""

    def __init__(self) -> None:
        self.running: set[str] = set()
        #: Each org that waits, in order, with the count of its uploads.
        self.line: OrderedDict[str, int] = OrderedDict()
        self.lock = threading.Lock()

    def join(self, org: str) -> None:
        with self.lock:
            self.line[org] = self.line.get(org, 0) + 1

    def leave(self, org: str) -> None:
        with self.lock:
            self.line[org] -= 1
            if self.line[org] <= 0:
                del self.line[org]

    def take(self, org: str) -> bool:
        with self.lock:
            if len(self.running) >= AT_ONCE:
                return False
            if next((o for o in self.line if o not in self.running), None) != org:
                return False
            self.running.add(org)
            return True

    def give(self, org: str) -> None:
        with self.lock:
            self.running.discard(org)
            if org in self.line:
                self.line.move_to_end(org)


_TURNS = _Turns()


async def make(data: bytes, org: str, *, side: int = SIDE_MAX,
               most: int = PICTURE_MAX) -> Made:
    """*data* of *org* as a stored picture, at most *side* pixels long and *most*
    bytes. Raises a refusal with its words."""
    if len(data) > UPLOAD_MAX:
        raise _refuse("picture_too_large", _TOO_LARGE)
    try:
        sniff(data, what="a picture", accepted=("PNG", "JPEG"))
    except AvatarError:
        raise _refuse("picture_invalid", _NOT_ONE) from None
    loop = asyncio.get_running_loop()
    end = loop.time() + WAIT_S
    _TURNS.join(org)
    try:
        while not _TURNS.take(org):
            if loop.time() >= end:
                raise _refuse("picture_busy", _BUSY)
            await asyncio.sleep(0.05)
    finally:
        _TURNS.leave(org)
    try:
        answer, timed_out = await signature_image.run_worker(
            signature_image.CAPTURE, data, max_bytes=UPLOAD_MAX, capture_side=side,
            max_output_bytes=most)
    except signature_image.SignatureImageError as exc:
        # busy, no_start or unavailable: this server, and not the picture.
        _log.warning("crm.form_pictures.no_child", reason=exc.code or "failed")
        raise _refuse("picture_busy", _BUSY) from None
    finally:
        _TURNS.give(org)
    if timed_out:
        raise _refuse("picture_invalid", _PIXELS)
    name, value = signature_image.read_answer(answer, kind=signature_image.CAPTURE)
    return _made(name, value, side=side, most=most)


def _made(name: str, value: Any, *, side: int = SIDE_MAX, most: int = PICTURE_MAX) -> Made:
    """The picture of the child's answer. The parent trusts no field of a
    child that read hostile bytes."""
    if name != "ok":
        if value == "unavailable":  # no confinement, so no picture
            raise _refuse("picture_busy", _BUSY)
        raise _refuse(*_CODES.get(str(value), _CODES["failed"]))
    try:
        data = base64.b64decode(value.get("data") or "", validate=True)
    except (binascii.Error, ValueError, TypeError):
        data = b""
    width, height = value.get("width"), value.get("height")
    sides_ok = all(type(n) is int and 1 <= n <= side for n in (width, height))
    if not sides_ok or not 1 <= len(data) <= most or mime_of(data) is None:
        raise _refuse("picture_invalid", _BROKEN)
    return Made(data, width, height)


def mime_of(data: bytes) -> str | None:
    """The type that the bytes of a stored picture say, or None."""
    return next((mime for mime, magic in _MAGIC.items() if data.startswith(magic)), None)


# ── The shelf ───────────────────────────────────────────────────────────────

#: One upload of an org at a time, so two uploads never count the same room.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended('crm_form_pictures:' || CAST(:org AS text), 0))"
#: The same bytes again: the row that the org holds. It is young now, and it has
#: the name of the newest file.
_AGAIN_SQL = (
    "UPDATE crm_form_pictures SET uploaded_at = now(), name = COALESCE(CAST(:name AS text), name) "
    "WHERE organization_id = CAST(:org AS uuid) AND sha256 = :sha "
    "RETURNING id, width, height, name"
)
_COUNT_SQL = "SELECT count(*) FROM crm_form_pictures WHERE organization_id = CAST(:org AS uuid)"
#: The sweep. A form that nobody deleted keeps each picture that its page names,
#: in any state of the form. The id is 36 letters, so a text match is exact.
_SWEEP_SQL = (
    "DELETE FROM crm_form_pictures p WHERE p.organization_id = CAST(:org AS uuid) "
    "AND p.uploaded_at < now() - make_interval(hours => :hours) "
    "AND NOT EXISTS (SELECT 1 FROM crm_forms f WHERE f.organization_id = p.organization_id "
    "  AND f.deleted_at IS NULL AND f.landing IS NOT NULL "
    "  AND strpos(f.landing::text, p.id::text) > 0)"
    # WF-3e: so does the picture of the look of a form.
    " AND NOT EXISTS (SELECT 1 FROM crm_forms f WHERE f.organization_id = p.organization_id "
    "  AND f.deleted_at IS NULL AND strpos(f.design::text, p.id::text) > 0)"
    # WF-3c: so does a picture that the draft of a live form names. The flag does not
    # count here, because a flip off and on again must find the draft whole.
    " AND NOT EXISTS (SELECT 1 FROM crm_forms f WHERE f.organization_id = p.organization_id "
    "  AND f.deleted_at IS NULL AND f.pending IS NOT NULL "
    "  AND strpos(f.pending::text, p.id::text) > 0)"
)
_KEEP_SQL = (
    "INSERT INTO crm_form_pictures (sha256, data, width, height, name) "
    "VALUES (:sha, :data, :width, :height, :name) RETURNING id, width, height, name"
)


async def keep(db: Any, org: str, made: Made, name: str | None = None) -> Any:
    """The row of a picture: the one that the org holds, or a new one. *name*
    is a result of :func:`clean_name`."""
    sha = hashlib.sha256(made.data).hexdigest()
    await db.execute(text(_LOCK_SQL), {"org": org})
    row = (await db.execute(text(_AGAIN_SQL), {"org": org, "sha": sha, "name": name})).first()
    if row is not None:
        return row
    if await _count(db, org) >= SHELF_MAX:
        await db.execute(text(_SWEEP_SQL), {"org": org, "hours": SPARE_HOURS})
        if await _count(db, org) >= SHELF_MAX:
            raise _refuse("pictures_full", _FULL)
    return (await db.execute(text(_KEEP_SQL), {
        "sha": sha, "data": made.data, "width": made.width, "height": made.height,
        "name": name})).first()


async def _count(db: Any, org: str) -> int:
    return int((await db.execute(text(_COUNT_SQL), {"org": org})).scalar_one())


_GATE = [Depends(flags.require_crm_forms), Depends(flags.require_form_pictures)]


@router.post("/forms/pictures", status_code=201, dependencies=_GATE)
async def add_picture(request: Request,
                      user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Keep one picture for a landing page. A member with CRM access adds one.
    Nobody sees it until a saved page names its id."""
    from gateway.routes.crm.forms import _member, _refuse_mirror  # forms imports this module

    _member(user)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
    # No session is open while the child runs.
    org = str(current_tenant())
    data, name = await read_upload(request)
    made = await make(data, org)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await keep(db, org, made, name)
    _log.info("crm.form_pictures.kept", picture_id=str(row.id), bytes=len(made.data))
    return {"id": str(row.id), "width": int(row.width), "height": int(row.height),
            "bytes": len(made.data), "name": row.name}


@router.get("/forms/pictures", dependencies=_GATE)
async def read_pictures(ids: str = Query("", max_length=1000),
                        user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The file name of each picture of *ids* that the org holds. A picture of
    another org, and one that is gone, are absent alike."""
    from gateway.routes.crm.forms import _member

    _member(user)
    wanted = form_landing.ids_of(ids.split(","))[:READ_MAX]
    if not wanted:
        return {"items": []}
    async with _tenant_session() as db:
        rows = (await db.execute(text(_HELD_SQL),
                                 {"org": str(current_tenant()), "ids": wanted})).fetchall()
    return {"items": [{"id": str(r.id), "name": r.name} for r in rows]}


# ── The check of a save ─────────────────────────────────────────────────────

_HELD_SQL = (
    "SELECT id, name FROM crm_form_pictures WHERE organization_id = CAST(:org AS uuid) "
    "AND id = ANY(CAST(:ids AS uuid[]))"
)


async def missing(db: Any, ids: list[str]) -> list[str]:
    """Each id of *ids* that no picture of the org has, in order."""
    if not ids:
        return []
    rows = (await db.execute(text(_HELD_SQL), {"org": str(current_tenant()), "ids": ids})).fetchall()
    held = {str(r.id) for r in rows}
    return [i for i in ids if i not in held]


async def check(db: Any, landing: Any, stored: Any) -> None:
    """422 ``unknown_picture`` when a save names a picture that the org does not
    hold. A picture that the stored page names already passes, so a row that is
    gone never stops another change of the form."""
    await _check(db, set(form_landing.picture_ids(landing)) - set(form_landing.picture_ids(stored)))


async def check_look(db: Any, picture: Any, stored: Any) -> None:
    """:func:`check` for *picture*, the id in the look of a save (WF-3e), and
    *stored*, the one of the form of before."""
    await _check(db, {picture} - {None, stored})


async def _check(db: Any, ids: set[str]) -> None:
    new = sorted(ids)
    if not new:
        return
    if await missing(db, new):
        raise _refuse("unknown_picture", ("A picture of this form is gone. Add it again.", 422))


# ── The draw ────────────────────────────────────────────────────────────────

_HASH_SQL = (
    "SELECT id, sha256, width, height FROM crm_form_pictures "
    "WHERE organization_id = CAST(:org AS uuid) AND id = ANY(CAST(:ids AS uuid[]))"
)
_DATA_SQL = (
    "SELECT sha256, data FROM crm_form_pictures "
    "WHERE organization_id = CAST(:org AS uuid) AND sha256 = ANY(CAST(:hashes AS text[]))"
)


@dataclass(frozen=True, slots=True)
class Picture:
    """A picture that a page draws. *src* is its ``data:`` value."""

    src: str
    width: int
    height: int


class _Cache:
    """The ``data:`` value of each picture that a page drew lately, by org and
    hash. The oldest leaves first."""

    def __init__(self) -> None:
        self.held: OrderedDict[tuple[str, str], str] = OrderedDict()
        self.size = 0

    def get(self, key: tuple[str, str]) -> str | None:
        src = self.held.get(key)
        if src is not None:
            self.held.move_to_end(key)
        return src

    def put(self, key: tuple[str, str], src: str) -> None:
        if key in self.held:
            return
        self.held[key] = src
        self.size += len(src)
        while self.size > CACHE_MAX:
            self.size -= len(self.held.popitem(last=False)[1])


CACHE = _Cache()


async def read(db: Any, org: str | None, landing: Any) -> dict[str, Picture]:
    """The pictures of *landing* by id (:func:`_read`)."""
    return await _read(db, org, form_landing.picture_ids(landing))


async def of_look(db: Any, org: str | None, design: Mapping[str, Any]) -> Picture | None:
    """The picture of the look of *design* (WF-3e), or None."""
    picture = form_design.picture_id(design)
    return (await _read(db, org, [picture])).get(picture) if picture else None


async def _read(db: Any, org: str | None, ids: list[str]) -> dict[str, Picture]:
    """The pictures of *ids* by id. *db* is the session that binds *org*.
    It reads in a savepoint and never raises. A picture that is gone is left
    out."""
    if not ids or not org:
        return {}
    try:
        async with db.begin_nested():
            rows = (await db.execute(text(_HASH_SQL), {"org": org, "ids": ids})).fetchall()
            found: Mapping[str, str | None] = {r.sha256: CACHE.get((org, r.sha256)) for r in rows}
            missing = [sha for sha, src in found.items() if src is None]
            fresh = {}
            if missing:
                for item in (await db.execute(text(_DATA_SQL),
                                              {"org": org, "hashes": missing})).fetchall():
                    src = _src(bytes(item.data))
                    if src is not None:
                        fresh[item.sha256] = src
                        CACHE.put((org, item.sha256), src)
        out = {}
        for r in rows:
            src = found[r.sha256] or fresh.get(r.sha256)
            if src is not None:
                out[str(r.id)] = Picture(src, int(r.width), int(r.height))
        return out
    except Exception as exc:  # the page matters more than its pictures
        _log.warning("crm.form_pictures.read_failed", error_class=type(exc).__name__)
        return {}


def _src(data: bytes) -> str | None:
    """The ``data:`` value of the bytes of a row, or None for other bytes."""
    mime = mime_of(data)
    return None if mime is None else f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


__all__ = [
    "PICTURE_MAX",
    "SHELF_MAX",
    "SIDE_MAX",
    "UPLOAD_MAX",
    "Picture",
    "add_picture",
    "check",
    "check_look",
    "keep",
    "make",
    "of_look",
    "read",
]
