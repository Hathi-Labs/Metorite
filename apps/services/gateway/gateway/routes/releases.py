"""``POST /releases`` — the release record of SW-72 (WS-MCP, task 4251).

Spec: ``project-docs/specs/agent_coordination.md`` row SW-72.

The deploy workflow job ``release-record`` posts one signed record after a
release is live (``scripts/post_release_record.sh``). The record names the
release commit, the commit that ``/version`` serves, the merged pull requests
of the release (``pr_refs``) and the version line. This route only STORES it,
in ``pm_release_events`` (migration 538). It writes no task status, no stage
and no comment. ``work_stage.release_records`` derives the stages ``release``
and ``live`` when a task is read.

⚠️ **A public route.** It is in ``main.PUBLIC_ROUTES``, because the workflow
sends no session. It authenticates itself with an HMAC over the raw body.

**The order of checks.** Each one is a test in
``tests/unit/test_release_events_r8.py``:

1. **The size cap.** The body is read as a stream and stops at
   :data:`RELEASE_MAX_BYTES` (64 KiB). A larger body is 413.
2. **The box config.** No ``RELEASE_RECORD_SECRET`` or no valid
   ``RELEASE_RECORD_ORG`` is 404, and nothing else is checked.
3. **The signature.** ``X-Metorite-Signature: sha256=<hex>`` over the RAW
   bytes, through ``github.webhook.signature_ok`` (``hmac.compare_digest``).
   This module adds no second verifier. A missing, malformed or wrong
   signature is 401.
4. **The org.** A body ``organization_id`` that is not the box org is 401.
   The org of the row comes only from the box setting (R5, contract R11).
5. **The schema.** :class:`ReleaseRecord`. A bad shape is 422.
6. **The write.** One ``INSERT ... ON CONFLICT DO UPDATE`` in
   ``tenant_session(RELEASE_RECORD_ORG)``. A new served commit is 201. A
   second post of one served commit MERGES: ``pr_refs`` becomes the union
   (the stored refs first, at most 500, no duplicate), and ``released_at``
   and ``live_at`` keep the earliest value. Every other column keeps the
   first post. A merge that adds something is 200 ``{"merged": true}``. A
   pure replay changes nothing and is 200 ``{"duplicate": true}``. So a post
   with too few refs can never block a later, correct post.

**The base of the next record.** ``POST /releases/last`` answers the
``served_sha`` of the newest STORED record of the repository, or null. The
script takes it as the start of the pull request window. The base is the
last release that GOT a record, so a release that stored no record (a red
job, a time-out, three 5xx answers, no key yet) still has its pull requests
in the next record. The read runs steps 1 to 5 above with
:class:`LastRecordProbe`, then refuses a probe whose ``at`` is more than
:data:`PROBE_MAX_SKEW` from now (401). It reads in
``tenant_session(RELEASE_RECORD_ORG)``. With ``served_sha`` in the probe, it
skips that commit, so a re-run for one served commit gets the record before
it.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from acb_common import get_logger, get_settings
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from gateway.db import tenant_session
from gateway.github_writeback import on_release as writeback_on_release
from gateway.github_writeback import writeback_allowed
from gateway.routes.github.webhook import signature_ok
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
)
from sqlalchemy import text

_log = get_logger("gateway.releases")

ROUTE = "/releases"
#: The signed read of the newest stored record (the base of the next record).
LAST_ROUTE = "/releases/last"
SIGNATURE_HEADER = "x-metorite-signature"

#: Step 1. A record with 500 refs and a version line is far smaller.
RELEASE_MAX_BYTES = 64 * 1024
#: The most refs in one record (the CHECK of migration 538).
MAX_PR_REFS = 500
#: The largest version line, in bytes of its JSON text (the CHECK of 538).
MAX_VERSION_LINE_BYTES = 8192
#: How far the ``at`` of a probe may be from the clock of the gateway. A
#: captured probe stops working after this time.
PROBE_MAX_SKEW = timedelta(minutes=5)

_SHA = r"^[0-9a-f]{40}$"
_REPO = r"^[a-z0-9._-]{1,100}/[a-z0-9._-]{1,100}$"
#: The key of ``pm_task_refs.ref`` for a pull request: ``owner/repo#N`` in
#: lower case (``refs_classify._github``).
_PR_REF = r"^[a-z0-9._-]{1,100}/[a-z0-9._-]{1,100}#[1-9][0-9]{0,9}$"
_RUN_URL = r"^https://github\.com/"

Sha = Annotated[str, StringConstraints(pattern=_SHA)]
PrRef = Annotated[str, StringConstraints(pattern=_PR_REF)]

router = APIRouter(tags=["releases"])


class ReleaseRecord(BaseModel):
    """The body of ``POST /releases``. Every shape matches a CHECK of
    migration 538, so a row of another shape never reaches the database."""

    model_config = ConfigDict(extra="forbid")

    organization_id: uuid.UUID
    repository: Annotated[str, StringConstraints(pattern=_REPO)]
    release_sha: Sha
    served_sha: Sha
    applied_sha: Sha | None = None
    base_sha: Sha | None = None
    pr_refs: list[PrRef] = Field(default_factory=list, max_length=MAX_PR_REFS)
    version_line: dict[str, Any]
    run_url: Annotated[str, StringConstraints(pattern=_RUN_URL, max_length=300)] | None = None
    released_at: AwareDatetime
    live_at: AwareDatetime | None = None

    @field_validator("version_line")
    @classmethod
    def _version_line_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > MAX_VERSION_LINE_BYTES:
            raise ValueError("version_line is too large")
        return value


class LastRecordProbe(BaseModel):
    """The body of ``POST /releases/last``. ``at`` is the time of the probe,
    inside the signed bytes. ``served_sha`` is the commit that the box serves
    now: the read skips the record of that commit."""

    model_config = ConfigDict(extra="forbid")

    organization_id: uuid.UUID
    repository: Annotated[str, StringConstraints(pattern=_REPO)]
    served_sha: Sha | None = None
    at: AwareDatetime


class _TooLarge(Exception):
    pass


async def _read_capped(request: Request) -> bytes:
    """The raw body, refused past :data:`RELEASE_MAX_BYTES` (step 1)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > RELEASE_MAX_BYTES:
        raise _TooLarge
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > RELEASE_MAX_BYTES:
            raise _TooLarge
        chunks.append(chunk)
    return b"".join(chunks)


def _box_config() -> tuple[str, str] | None:
    """``(secret, org)`` of this box, or ``None`` when either is missing. The
    org must be a UUID, so a typo on the box reads as not configured."""
    settings = get_settings()
    secret = str(getattr(settings, "release_record_secret", "") or "")
    raw_org = str(getattr(settings, "release_record_org", "") or "").strip()
    if not secret or not raw_org:
        return None
    try:
        org = str(uuid.UUID(raw_org))
    except ValueError:
        _log.warning("releases.bad_org_setting")
        return None
    return secret, org


def _same_org(value: Any, org: str) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return str(uuid.UUID(value)) == org
    except ValueError:
        return False


#: Step 6. A conflict on the replay key MERGES. ``pr_refs`` becomes the
#: stored refs, then each new ref in the order of the post, cut at 500 (the
#: CHECK of 538). ``released_at`` and ``live_at`` keep the earliest value
#: (``LEAST`` skips a NULL). The ``WHERE`` updates only when something
#: changes, so a pure replay returns no row. ``xmax = 0`` is true only for a
#: row that this statement inserted.
_INSERT_SQL = """
INSERT INTO pm_release_events AS e (
    repository, release_sha, served_sha, applied_sha, base_sha, pr_refs,
    version_line, run_url, released_at, live_at)
VALUES (
    :repository, :release_sha, :served_sha, :applied_sha, :base_sha,
    CAST(:pr_refs AS text[]), CAST(:version_line AS jsonb), :run_url,
    :released_at, :live_at)
ON CONFLICT (organization_id, repository, served_sha) DO UPDATE SET
    pr_refs = (e.pr_refs || ARRAY(
        SELECT u.ref
          FROM unnest(EXCLUDED.pr_refs) WITH ORDINALITY AS u(ref, n)
         WHERE NOT (u.ref = ANY (e.pr_refs))
         ORDER BY u.n))[1:500],
    released_at = LEAST(e.released_at, EXCLUDED.released_at),
    live_at = LEAST(e.live_at, EXCLUDED.live_at)
WHERE (cardinality(e.pr_refs) < 500 AND NOT (e.pr_refs @> EXCLUDED.pr_refs))
   OR EXCLUDED.released_at < e.released_at
   OR (EXCLUDED.live_at IS NOT NULL
       AND (e.live_at IS NULL OR EXCLUDED.live_at < e.live_at))
RETURNING id, (xmax = 0) AS inserted, pr_refs, live_at
"""

#: SF-8b: the stored record of the same key, before the write.
_BEFORE_SQL = """
SELECT pr_refs, live_at
  FROM pm_release_events
 WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)
   AND repository = :repository
   AND served_sha = :served_sha
"""


#: The read before the write failed: post nothing, so no ref posts twice.
_UNREAD = object()


def _newly_live(before: Any, row: Any) -> list[str]:
    """The refs that this write made live (SF-8b). A new record: all of its
    refs. A merge: the added refs, or every ref when ``live_at`` was null
    before. With no ``live_at``, none."""
    if before is _UNREAD or getattr(row, "live_at", None) is None:
        return []
    refs = [str(r) for r in (getattr(row, "pr_refs", None) or [])]
    if before is None or before.live_at is None:
        return refs
    old = {str(r) for r in (before.pr_refs or [])}
    return [r for r in refs if r not in old]

#: The newest stored record of one repository in the box org. The org arm
#: repeats what FORCE RLS holds.
_LAST_SQL = """
SELECT served_sha
  FROM pm_release_events
 WHERE organization_id = CAST(:org AS uuid)
   AND repository = :repository
   AND served_sha <> COALESCE(CAST(:skip AS text), '')
 ORDER BY released_at DESC, created_at DESC
 LIMIT 1
"""


async def _signed_payload(request: Request) -> tuple[str, dict[str, Any]] | JSONResponse:
    """Steps 1 to 4 of the module doc, the same for both routes. The box org
    and the parsed body, or the answer that refuses the request."""
    # 1. The size cap.
    try:
        raw = await _read_capped(request)
    except _TooLarge:
        _log.warning("releases.too_large")
        return JSONResponse({"detail": "too_large"}, status_code=413)
    # 2. The box config. With none, the route does not exist.
    config = _box_config()
    if config is None:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    secret, org = config
    # 3. The signature, over the raw bytes, before any parse.
    if not signature_ok(secret, raw, request.headers.get(SIGNATURE_HEADER)):
        _log.warning("releases.bad_signature")
        return JSONResponse({"detail": "bad_signature"}, status_code=401)
    # 4. The org of the body must be the org of the box.
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        return JSONResponse({"detail": "bad_json"}, status_code=422)
    if not isinstance(payload, dict):
        return JSONResponse({"detail": "bad_json"}, status_code=422)
    if not _same_org(payload.get("organization_id"), org):
        _log.warning("releases.wrong_org")
        return JSONResponse({"detail": "wrong_org"}, status_code=401)
    return org, payload


def _bad_shape(exc: ValidationError, detail: str) -> JSONResponse:
    fields = sorted({".".join(str(p) for p in e["loc"][:1]) for e in exc.errors()})
    return JSONResponse({"detail": detail, "fields": fields}, status_code=422)


@router.post(ROUTE)
async def receive_release_record(request: Request) -> JSONResponse:
    """See the module doc for the order of the checks."""
    checked = await _signed_payload(request)
    if isinstance(checked, JSONResponse):
        return checked
    org, payload = checked
    # 5. The schema.
    try:
        record = ReleaseRecord.model_validate(payload)
    except ValidationError as exc:
        return _bad_shape(exc, "bad_record")
    # 6. The write, bound to the box org. The DEFAULT stamps the org.
    async with tenant_session(org) as db:
        # SF-8b: the record before the write, to find the newly live refs.
        # Only when the write-back is on for the org, so off reads nothing.
        before = None
        if writeback_allowed(org):
            try:
                async with db.begin_nested():
                    before = (await db.execute(text(_BEFORE_SQL), {
                        "repository": record.repository,
                        "served_sha": record.served_sha,
                    })).first()
            except Exception as exc:
                _log.warning("releases.writeback_read_failed", error=type(exc).__name__)
                before = _UNREAD
        row = (await db.execute(text(_INSERT_SQL), {
            "repository": record.repository,
            "release_sha": record.release_sha,
            "served_sha": record.served_sha,
            "applied_sha": record.applied_sha,
            "base_sha": record.base_sha,
            "pr_refs": list(dict.fromkeys(record.pr_refs)),
            "version_line": json.dumps(record.version_line),
            "run_url": record.run_url,
            "released_at": record.released_at,
            "live_at": record.live_at,
        })).first()
        if row is not None:
            await writeback_on_release(db, org, _newly_live(before, row),
                                       getattr(row, "live_at", None))
    if row is None:
        _log.info("releases.duplicate", served_sha=record.served_sha[:12])
        return JSONResponse({"duplicate": True}, status_code=200)
    if not row.inserted:
        _log.info("releases.merged", served_sha=record.served_sha[:12],
                  pr_refs=len(record.pr_refs))
        return JSONResponse({"ok": True, "id": str(row.id), "merged": True}, status_code=200)
    _log.info("releases.stored", served_sha=record.served_sha[:12],
              pr_refs=len(record.pr_refs))
    return JSONResponse({"ok": True, "id": str(row.id)}, status_code=201)


@router.post(LAST_ROUTE)
async def last_release_record(request: Request) -> JSONResponse:
    """The ``served_sha`` of the newest stored record, or null. The same
    steps 1 to 4 as ``POST /releases``, then the probe schema (422), then the
    age of the probe (401). The read never writes."""
    checked = await _signed_payload(request)
    if isinstance(checked, JSONResponse):
        return checked
    org, payload = checked
    try:
        probe = LastRecordProbe.model_validate(payload)
    except ValidationError as exc:
        return _bad_shape(exc, "bad_probe")
    if abs(datetime.now(UTC) - probe.at) > PROBE_MAX_SKEW:
        _log.warning("releases.stale_probe")
        return JSONResponse({"detail": "stale_probe"}, status_code=401)
    async with tenant_session(org) as db:
        served = (await db.execute(text(_LAST_SQL), {
            "org": org,
            "repository": probe.repository,
            "skip": probe.served_sha,
        })).scalar_one_or_none()
    return JSONResponse({"served_sha": served}, status_code=200)


__all__ = [
    "LAST_ROUTE",
    "PROBE_MAX_SKEW",
    "RELEASE_MAX_BYTES",
    "ROUTE",
    "LastRecordProbe",
    "ReleaseRecord",
    "last_release_record",
    "receive_release_record",
    "router",
]
