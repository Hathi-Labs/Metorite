"""The logo of a Studio app (WS-STU STU-LOGO, task 5588).

Three routes on the router of ``actions.py``, so ``main.py`` mounts no second
router and the gate ``require_feature_router("studio")`` holds (J1)::

    GET  /studio/packages/{id}/logo?size=256|64   the PNG, or 404
    POST /studio/packages/{id}/logo               {"hint": "..."}: generate one
    PUT  /studio/packages/{id}/logo               the bytes of an image: upload one

**Who writes.** Only the owner of the package. Each other caller gets the one
404 body, as the other package routes answer. **Who reads.** The owner, and an
installed viewer, through ``reach.reach_package``. Every other failure is 404.

**The order of a generate.** The flag (404). The owner read, which gives the
name and the purpose and holds no session after it. The cooldown of one package
(429). ONE call of ``acb_llm.routed.image_on_router``, which the Console bills
(``tier-image``, one picture). Then one session: the picture goes through
``studio/logo.make_logo``, the store writes the two sizes, and the draft
manifest gets the 12-digit stamp as ``logo``. No session is open during the
model call. The member and the org come from the session (R5).

**The hash.** ``studio_manifest.manifest_hash`` leaves the key ``logo`` out, so a
logo voids no approved plan card and no ``based_on`` of an open save. A save that
names no ``logo`` keeps the stored stamp (``packages_store.update_manifest``).
**The answer** holds ``logo`` (the stamp) and ``manifest_hash`` (the hash of the
draft, which the logo did not move).

A generate that the Router refuses or does not answer is 502 or the Router's
own status, and nothing is stored. The tool and the IDE menu show the sentence.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.studio_manifest import manifest_hash
from fastapi import Depends, HTTPException, Request, Response
from gateway.db import tenant_session as _tenant_session
from gateway.routes.projects.core import capture_actor_via
from gateway.routes.studio import flags
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.routes.studio.packages import (
    _draft_author,
    _not_found,
    _package_id,
    _parse_json,
    _raw_body,
    _store_errors,
    _unprocessable,
)
from gateway.studio import logo as logo_mod
from gateway.studio import logo_store
from gateway.studio import packages_store as store
from gateway.studio.reach import reach_package

__all__ = ["router"]

SIZES = {"256": "png_256", "64": "png_64"}
#: One generate for each package in this window. A picture is billed, and a
#: member who taps Regenerate twice would pay twice.
COOLDOWN_SECONDS = 15.0
COOLDOWN_TEXT = "A logo is being made. Wait a few seconds, then try again."
SAVED_TEXT = "Made the app logo."
NO_PICTURE = "The logo could not be made now. Try again in a moment."
MAX_HINT_BODY = 2_000

_last: dict[tuple[str, str], float] = {}


def _cooldown(org: str, pid: str) -> None:
    now = time.monotonic()
    if len(_last) > 2_000:
        for key in [k for k, t in _last.items() if now - t > COOLDOWN_SECONDS]:
            _last.pop(key, None)
    key = (org, pid)
    if now - _last.get(key, -1e9) < COOLDOWN_SECONDS:
        raise HTTPException(status_code=429, detail={
            "code": "logo_busy", "message": COOLDOWN_TEXT}, headers={"Retry-After": "15"})
    _last[key] = now


def _gate(user: UserContext) -> str:
    # STU-LAND (task 5554): STUDIO_LOGO_ORGS, which needs STUDIO_ORGS too. Off, each route
    # answers the one 404 body, so no picture is bought.
    if not flags.logo_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return str(user.organization_id or "")


@router.get("/packages/{package_id}/logo")
async def get_logo(
    package_id: str,
    request: Request,
    size: str = "256",
    user: UserContext = Depends(get_current_user),
) -> Response:
    """The PNG of the logo, 256 or 64 px. 404 for each other case, with one body."""
    _gate(user)
    column = SIZES.get(size)
    if column is None:
        raise _not_found()
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        reached = await reach_package(db, user.email, user.organization_id, pid)
        if reached is None:
            raise _not_found()
        found = await logo_store.read_logo(db, package_id=pid)
    if found is None:
        raise _not_found()
    etag = f'"{found.stamp}-{size}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache",
               "X-Content-Type-Options": "nosniff"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    body = found.png_256 if column == "png_256" else found.png_64
    return Response(content=body, media_type="image/png", headers=headers)


async def _owned_brief(user: UserContext, pid: str) -> store.Package:
    """The package of the owner. 404 for each other caller."""
    async with _tenant_session() as db:
        package = await store.get_package(db, user.email, pid)
    if package is None:
        raise _not_found()
    return package


async def _keep(user: UserContext, pid: str, raw: bytes, source: str) -> dict[str, Any]:
    """Cut the two sizes, store them, and put the stamp in the draft manifest."""
    try:
        made = await asyncio.to_thread(logo_mod.make_logo, raw)
    except logo_mod.LogoRefused as exc:
        raise _unprocessable(str(exc)) from None
    async with _tenant_session() as db:
        with _store_errors():
            current = await store.get_package(db, user.email, pid, for_update=True)
            if current is None:
                raise _not_found()
            manifest = {**current.manifest, "logo": made.stamp}
            package = await store.update_manifest(
                db, user.email, pid, manifest, author=_draft_author(user), message=SAVED_TEXT)
            if package is None:
                raise _not_found()
            await logo_store.put_logo(
                db, user.email, package_id=pid, stamp=made.stamp, png_256=made.png_256,
                png_64=made.png_64, source=source)
    return {"logo": made.stamp, "source": source,
            "manifest_hash": manifest_hash(package.manifest)}


@router.post("/packages/{package_id}/logo", dependencies=[Depends(capture_actor_via)])
async def generate_logo(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Make the logo of the package with the Console's picture tier, and keep it."""
    org = _gate(user)
    pid = _package_id(package_id)
    raw = await _raw_body(request, MAX_HINT_BODY)
    body = _parse_json(raw, empty_ok=True)
    hint = body.get("hint", "")
    if not isinstance(hint, str):
        raise _unprocessable("The hint is text.")
    package = await _owned_brief(user, pid)
    _cooldown(org, pid)

    # The gateway adds no importer of the Console client: ``is_router_outage`` of
    # ``acb_llm.routed`` names the outage (``test_console_dependency_boundary.py``).
    from acb_llm.routed import RoutedRefusal, image_on_router, is_router_outage

    prompt = logo_mod.logo_prompt(package.name, package.description, hint)
    try:
        picture = await image_on_router(prompt, source="studio")
    except RoutedRefusal as exc:
        _last.pop((org, pid), None)
        status = exc.status if exc.status in (400, 402, 403) else 502
        raise HTTPException(status_code=status, detail={
            "code": "logo_refused", "message": exc.detail or NO_PICTURE}) from None
    except Exception as exc:
        _last.pop((org, pid), None)
        if not is_router_outage(exc):
            raise
        raise HTTPException(status_code=502, detail={
            "code": "logo_unavailable", "message": NO_PICTURE}) from None
    return await _keep(user, pid, picture, "generated")


@router.put("/packages/{package_id}/logo", dependencies=[Depends(capture_actor_via)])
async def upload_logo(
    package_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Keep an image of the member as the logo. The body is the image bytes."""
    _gate(user)
    pid = _package_id(package_id)
    raw = await _raw_body(request, logo_mod.MAX_UPLOAD_BYTES, "The image is too large. Use one under 4 MB.")
    await _owned_brief(user, pid)
    return await _keep(user, pid, raw, "uploaded")
