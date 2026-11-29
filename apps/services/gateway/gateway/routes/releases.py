"""``POST /releases`` — the release record of SW-72 (WS-MCP, task 4251).

Spec: ``project-docs/specs/agent_coordination.md`` row SW-72.

The deploy workflow job ``release-record`` posts one signed record after a
release is live (``scripts/post_release_record.sh``). The record names the
release commit, the commit that ``/version`` serves, the merged pull requests
of the release (``pr_refs``) and the version line. This route only STORES it,
in ``pm_release_events`` (migration 532). It writes no task status, no stage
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
6. **The write.** One ``INSERT ... ON CONFLICT DO NOTHING`` in
   ``tenant_session(RELEASE_RECORD_ORG)``. A replay of one served commit is
   200 ``{"duplicate": true}``.
"""

from __future__ import annotations

import json
import uuid
from typing import Annotated, Any

from acb_common import get_logger, get_settings
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from gateway.db import tenant_session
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
SIGNATURE_HEADER = "x-metorite-signature"

#: Step 1. A record with 500 refs and a version line is far smaller.
RELEASE_MAX_BYTES = 64 * 1024
#: The most refs in one record (the CHECK of migration 532).
MAX_PR_REFS = 500
#: The largest version line, in bytes of its JSON text (the CHECK of 532).
MAX_VERSION_LINE_BYTES = 8192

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
    migration 532, so a row of another shape never reaches the database."""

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


_INSERT_SQL = """
INSERT INTO pm_release_events (
    repository, release_sha, served_sha, applied_sha, base_sha, pr_refs,
    version_line, run_url, released_at, live_at)
VALUES (
    :repository, :release_sha, :served_sha, :applied_sha, :base_sha,
    CAST(:pr_refs AS text[]), CAST(:version_line AS jsonb), :run_url,
    :released_at, :live_at)
ON CONFLICT (organization_id, repository, served_sha) DO NOTHING
RETURNING id
"""


@router.post(ROUTE)
async def receive_release_record(request: Request) -> JSONResponse:
    """See the module doc for the order of the checks."""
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
    # 5. The schema.
    try:
        record = ReleaseRecord.model_validate(payload)
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"][:1]) for e in exc.errors()})
        return JSONResponse({"detail": "bad_record", "fields": fields}, status_code=422)
    # 6. The write, bound to the box org. The DEFAULT stamps the org.
    async with tenant_session(org) as db:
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
    if row is None:
        _log.info("releases.duplicate", served_sha=record.served_sha[:12])
        return JSONResponse({"duplicate": True}, status_code=200)
    _log.info("releases.stored", served_sha=record.served_sha[:12],
              pr_refs=len(record.pr_refs))
    return JSONResponse({"ok": True, "id": str(row.id)}, status_code=201)


__all__ = [
    "RELEASE_MAX_BYTES",
    "ROUTE",
    "ReleaseRecord",
    "receive_release_record",
    "router",
]
