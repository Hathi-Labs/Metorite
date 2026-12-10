"""The routes of the one public door (STU-O1, task 1506, CRM-FORMS slice S1).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
table "Public routes, on the forms host".

* ``GET /f/{token}`` — a page read of the surface of the token.
* ``POST /f/{token}/submit`` — a post to the surface of the token.
* ``GET`` and ``HEAD /f/embed.js`` — the embed script of a web form
  (CRM-FORMS S6, task 4939). It is declared BEFORE ``/f/{token}``, or the
  token route takes the path. See :func:`embed_script`.

⚠️ **Public routes.** Both templates are in ``main.PUBLIC_ROUTES``, because a
guest has no session. Each request authenticates itself with the door token:
``gateway.public_door.serve`` looks up the token, binds the org of the row
and hands the request to the handler of its kind. The routes are generic.
Each kind (``crm_form`` in S3) registers a handler with
``gateway.public_door.register_surface``. With no handler for a kind, the
answer is the flat 404.

Dark: while ``PUBLIC_DOOR_ORGS`` does not hold the org of the token, every
request gets the flat 404. The one exception is the kind ``mail_optout``
(``gateway/mail_optout.py``, CRM-FORMS S13a, B7). This module imports it, so
its kind is registered in every process that serves the door.

Fences: ``tests/unit/test_public_door.py``, ``tests/unit/test_public_door_r8.py``
and ``tests/unit/test_default_deny_auth.py``.
"""

from __future__ import annotations

from pathlib import Path

from acb_common import get_logger
from fastapi import APIRouter, Request
from gateway import mail_optout, public_door  # noqa: F401 — mail_optout registers its kind
from starlette.responses import Response

_log = get_logger("gateway.routes.public_door")

#: The three templates. ``main.PUBLIC_ROUTES`` holds each.
VIEW_ROUTE = "/f/{token}"
SUBMIT_ROUTE = "/f/{token}/submit"
EMBED_ROUTE = "/f/embed.js"
PUBLIC_ROUTES: frozenset[str] = frozenset({VIEW_ROUTE, SUBMIT_ROUTE, EMBED_ROUTE})

#: The one source of the embed script, relative to the checkout. The gateway
#: and the workbench run from one checkout (``/opt/acb/app`` on each box), so
#: the gateway reads the file of the workbench. No second copy exists.
EMBED_SOURCE = Path("workbench") / "control_plane" / "public" / "embed" / "form.js"

#: The headers of the script. It is static and public, so a cache may keep it
#: for five minutes. It sets no cookie.
EMBED_HEADERS: dict[str, str] = {
    "Cache-Control": "public, max-age=300",
    "X-Content-Type-Options": "nosniff",
}

_embed_bytes: bytes | None = None

router = APIRouter(tags=["public-door"])


def embed_source_path() -> Path | None:
    """The path of :data:`EMBED_SOURCE` in the nearest checkout above this
    file, or None."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / EMBED_SOURCE
        if candidate.is_file():
            return candidate
    return None


def embed_bytes() -> bytes | None:
    """The bytes of the embed script, read once and kept. A missing file gives
    None and a log line, and the next call tries again. A deploy restarts the
    process, so the kept bytes are those of the deployed commit."""
    global _embed_bytes
    if _embed_bytes is None:
        path = embed_source_path()
        try:
            _embed_bytes = path.read_bytes() if path is not None else None
        except OSError:
            _embed_bytes = None
        if _embed_bytes is None:
            _log.warning("public_door.embed_script_missing")
    return _embed_bytes


@router.api_route(EMBED_ROUTE, methods=["GET", "HEAD"], include_in_schema=False)
async def embed_script() -> Response:
    """The embed script of a web form (CRM-FORMS S6). Static: no database, no
    flag, no cookie and no tenant. A missing file is a plain 404."""
    body = embed_bytes()
    if body is None:
        return Response(status_code=404, headers={"Cache-Control": "no-store",
                                                  "X-Content-Type-Options": "nosniff"})
    return Response(body, media_type="application/javascript", headers=dict(EMBED_HEADERS))


@router.get(VIEW_ROUTE, include_in_schema=False)
async def door_view(token: str, request: Request) -> Response:
    """A page read of the surface of *token*."""
    return await public_door.serve(request, token, public_door.VIEW)


@router.post(SUBMIT_ROUTE, include_in_schema=False)
async def door_submit(token: str, request: Request) -> Response:
    """A post to the surface of *token*."""
    return await public_door.serve(request, token, public_door.SUBMIT)
