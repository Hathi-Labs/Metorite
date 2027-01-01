"""``/agent-kit`` — the download of the agent kit (KIT-4a, ``orchestration_playbook.md`` §6a).

Two read-only routes for a signed-in member:

* ``GET /agent-kit`` — ``{kit_version, clients}``, for the Integrations control (KIT-4b).
* ``GET /agent-kit/{client}.zip`` — the kit of one client, built from
  ``packages/acb_playbook`` by :func:`acb_playbook.build_kit_zip`.

Both are dark behind ``PLAYBOOK_ORGS``: 404 (not 403) while the BOUND tenant is
not listed, with a fixed body that echoes no input. An unknown client is the
same 404. The tenant comes from the session (R5), never from the request. The
zip holds no token and no organization data. The routes write nothing, so they
write no audit row. The Claude Code kit reads one slug (task 5120).

ONE-6 (task 5278, ``ai_studio.md`` §6.5) adds a sibling router in this file:

* ``GET /agent-kit/studio/app.zip`` — the outside kit of a Studio app, built by
  :func:`acb_playbook.build_studio_kit_zip`. The "Build outside Studio" button of
  the Studio IDE downloads it.

It has the gate of Studio, not of the playbook: ``feature:studio`` (403), then
``STUDIO_ORGS`` for the bound tenant (404). It holds no token, no MCP address
and no organization data. PR 4172 review P1-2: ``kit.json`` holds the facts of
the bound tenant, so the kit follows the contract of its org: ``code_first_on``,
and ``maps_on`` and ``route_on`` (STU-MAPS MAPS-4). With maps on, the kit also
holds the map rule, the map engine in ``package.json`` and the map example.
STU-CAP-2 slice B1: ``AGENTS.md`` names the zip push only to an organization of
``agent_oauth.studio_large_push_allowed``.
Each other byte is the same for each organization.

Fence: ``tests/unit/test_kit_download_route.py``, ``tests/unit/test_kit_zip.py``
and ``tests/unit/test_studio_outside_kit.py``.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, agent_oauth, get_current_user, require_feature_router
from acb_common.brand import current_brand
from acb_common.db import current_tenant, tenant_session
from acb_common.maps_flag import maps_on, place_on, route_on
from acb_common.studio_flags import api_reads_on, code_first_on, connection_reads_on
from acb_playbook import CLIENTS, build_kit_zip, build_studio_kit_zip, kit_version
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import text

NOT_FOUND = "The agent kit is not available."

_ORG_SLUG_SQL = "SELECT slug FROM organization WHERE id = CAST(:id AS uuid)"


async def _own_org_slug() -> str:
    """The slug of the BOUND tenant's organization record, or "" when it cannot be read.

    Task 5120. The tenant comes from the session (R5). The request sends none. A read
    that fails gives "" and the README then names the server with the brand alone.
    """
    org = current_tenant()
    if not org:
        return ""
    try:
        async with tenant_session(org) as db:
            row = (await db.execute(text(_ORG_SLUG_SQL), {"id": org})).mappings().first()
    except Exception:  # a name is not worth a failed download
        return ""
    return str(row["slug"] or "") if row else ""


async def require_kit(user: UserContext = Depends(get_current_user)) -> None:
    """401 with no session. 404 while ``playbook_orgs`` does not hold the bound tenant."""
    if not getattr(user, "email", None):
        raise HTTPException(status_code=401, detail="Sign in to download the agent kit.")
    org = current_tenant() or getattr(user, "organization_id", None)
    if not agent_oauth.playbook_allowed(org):
        raise HTTPException(status_code=404, detail=NOT_FOUND)


router = APIRouter(prefix="/agent-kit", tags=["agent-kit"], dependencies=[Depends(require_kit)])


@router.get("")
async def kit_index() -> dict[str, Any]:
    """The kit version and the clients that have a zip."""
    return {"kit_version": kit_version(), "clients": list(CLIENTS)}


@router.get("/{client}.zip")
async def kit_download(client: str) -> Response:
    """The zip of one client. 404 for an unknown client."""
    if client not in CLIENTS:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    org = await _own_org_slug() if client == "claude" else None
    body = build_kit_zip(client, agent_oauth.resource(), org)
    return Response(
        content=body,
        media_type="application/zip",
        headers={
            # AROH-3e: the name starts with the brand key, "metorite" by default.
            "Content-Disposition": f'attachment; filename="{current_brand().key}-agent-kit-{client}-v{kit_version()}.zip"',
            "Cache-Control": "no-store",
        },
    )


# ── ONE-6: the outside kit of a Studio app ─────────────────────────────────

STUDIO_NOT_FOUND = "The Studio app kit is not available."


async def require_studio_kit(user: UserContext = Depends(get_current_user)) -> None:
    """404 while ``STUDIO_ORGS`` does not hold the bound tenant. The router checks the feature first.

    The import is here, so a fault of the Studio package never stops the agent kit.
    """
    from gateway.routes.studio import flags as studio_flags

    org = current_tenant() or getattr(user, "organization_id", None)
    if not studio_flags.studio_allowed(org):
        raise HTTPException(status_code=404, detail=STUDIO_NOT_FOUND)


studio_router = APIRouter(
    prefix="/agent-kit/studio",
    tags=["agent-kit"],
    dependencies=[require_feature_router("studio"), Depends(require_studio_kit)],
)


@studio_router.get("/app.zip")
async def studio_kit_download(user: UserContext = Depends(get_current_user)) -> Response:
    """The zip of the Studio app kit. ``kit.json`` holds ``code_first_on``,
    ``maps_on``, ``route_on`` and ``place_on`` of the bound tenant (R5: never a value of the
    request). The map parts of the kit follow ``maps_on``. CONN-1: the part
    on a connected server follows ``connection_reads_on``. CONN-3: the part on an API
    connection follows ``api_reads_on``."""
    org = current_tenant() or getattr(user, "organization_id", None)
    return Response(
        content=build_studio_kit_zip(code_first=code_first_on(org), maps=maps_on(org), maps_route=route_on(org),
                                     maps_place=place_on(org), connections=connection_reads_on(org),
                                     apis=api_reads_on(org),
                                     large_push=agent_oauth.studio_large_push_allowed(org)),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{current_brand().key}-studio-app-kit.zip"',
            "Cache-Control": "no-store",
        },
    )
