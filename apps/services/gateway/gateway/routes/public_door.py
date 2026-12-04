"""The routes of the one public door (STU-O1, task 1506, CRM-FORMS slice S1).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
table "Public routes, on the forms host".

* ``GET /f/{token}`` — a page read of the surface of the token.
* ``POST /f/{token}/submit`` — a post to the surface of the token.

⚠️ **Public routes.** Both templates are in ``main.PUBLIC_ROUTES``, because a
guest has no session. Each request authenticates itself with the door token:
``gateway.public_door.serve`` looks up the token, binds the org of the row
and hands the request to the handler of its kind. The routes are generic.
Each kind (``crm_form`` in S3) registers a handler with
``gateway.public_door.register_surface``. With no handler for a kind, the
answer is the flat 404.

Dark: while ``PUBLIC_DOOR_ORGS`` does not hold the org of the token, every
request gets the flat 404.

Fences: ``tests/unit/test_public_door.py``, ``tests/unit/test_public_door_r8.py``
and ``tests/unit/test_default_deny_auth.py``.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from gateway import public_door
from starlette.responses import Response

#: The two templates. ``main.PUBLIC_ROUTES`` holds both.
VIEW_ROUTE = "/f/{token}"
SUBMIT_ROUTE = "/f/{token}/submit"
PUBLIC_ROUTES: frozenset[str] = frozenset({VIEW_ROUTE, SUBMIT_ROUTE})

router = APIRouter(tags=["public-door"])


@router.get(VIEW_ROUTE, include_in_schema=False)
async def door_view(token: str, request: Request) -> Response:
    """A page read of the surface of *token*."""
    return await public_door.serve(request, token, public_door.VIEW)


@router.post(SUBMIT_ROUTE, include_in_schema=False)
async def door_submit(token: str, request: Request) -> Response:
    """A post to the surface of *token*."""
    return await public_door.serve(request, token, public_door.SUBMIT)
