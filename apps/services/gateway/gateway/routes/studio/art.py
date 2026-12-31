"""The graphics of a Studio app (WS-STU STU-ART, task 6523).

Routes on the router of ``actions.py``, so ``main.py`` mounts no second router
and the gate ``require_feature_router("studio")`` holds (J1)::

    GET    /studio/packages/{id}/assets?view=draft|live      the map of names
    GET    /studio/packages/{id}/assets/{name}?view=...      the WebP, or 404
    POST   /studio/packages/{id}/assets/{name}               {"kind", "subject"}: generate
    PUT    /studio/packages/{id}/assets/{name}?kind=...      the bytes of an image: upload
    DELETE /studio/packages/{id}/assets/{name}               take the name out

**Who writes.** Only the owner. **Who reads which map.** The owner reads the
draft map, or the live one with ``view=live``. An installed viewer reads the
map of the LIVE version only. Every other failure is the one 404.

**One picture seam.** A generate is one generate of the logo route
(``logo.py``): the same Router call, the same daily cap and ``app_audit`` op,
and the same one-at-a-time lock of the package. Both caps of this module are
checked before the billed call. No session is open during the model call. The
member and the org come from the session (R5).
"""

from __future__ import annotations

import asyncio
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Request, Response
from gateway.db import tenant_session as _tenant_session
from gateway.routes.projects.core import capture_actor_via
from gateway.routes.studio import flags
from gateway.routes.studio import logo as logo_route
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.routes.studio.packages import (
    _draft_author,
    _not_found,
    _package_id,
    _parse_json,
    _raw_body,
    _store_errors,
    _unprocessable,
    checks_apart,
    write_session,
)
from gateway.studio import art as art_mod
from gateway.studio import assets_store, logo_store
from gateway.studio import packages_store as store
from gateway.studio.reach import live_package, reach_package

__all__ = ["router"]

_log = get_logger(__name__)

#: The most names of graphics in one app (the manifest holds the same number).
MAX_NAMES = 40
SAVED_TEXT = "Made a graphic of the app."
DELETED_TEXT = "Took a graphic out of the app."
BUSY_TEXT = "A picture is being made. Wait a few seconds, then try again."
NO_PICTURE = "The picture could not be made now. Try again in a moment."
DAILY_TEXT = "You made {cap} pictures in the last 24 hours. Try again tomorrow, or upload an image."
NAMES_FULL = f"An app holds at most {MAX_NAMES} graphics. Delete one first."
IMAGES_FULL = ("This app holds the most pictures that it can. The pictures of its published "
               "versions stay.")
NAME_TEXT = "The name starts with a to z, and has only a to z, 0 to 9 and _, up to 40 characters."
KIND_TEXT = "The kind is icon, illustration, banner or cover."
MAX_BODY = 2_000


def _gate(user: UserContext) -> str:
    # STUDIO_ART_ORGS needs STUDIO_ORGS. Off, each route answers the one 404
    # body, so no picture is bought.
    if not flags.art_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return str(user.organization_id or "")


def _name(raw: str) -> str:
    if not art_mod.NAME_RE.fullmatch(raw):
        raise _unprocessable(NAME_TEXT)
    return raw


def _map(manifest: Any) -> dict[str, dict[str, str]]:
    found = manifest.get("assets") if isinstance(manifest, dict) else None
    if not isinstance(found, dict):
        return {}
    return {n: r for n, r in found.items() if isinstance(r, dict) and isinstance(r.get("stamp"), str)}


async def _read_map(db: Any, user: UserContext, pid: str, view: str | None) -> dict[str, dict[str, str]]:
    """The map that *user* may read, or 404. The owner: the draft, or the live
    version with ``view=live``. A viewer: the live version only."""
    if view not in (None, "draft", "live"):
        raise _not_found()
    reached = await reach_package(db, user.email, user.organization_id, pid)
    if reached is None:
        raise _not_found()
    if reached.owned is None:
        if view == "draft":
            raise _not_found()
        return _map(reached.app.manifest if reached.app is not None else None)
    if view == "live":
        live = await live_package(db, reached.owned)
        return _map(None if live is None else live.manifest)
    return _map(reached.owned.manifest)


@router.get("/packages/{package_id}/assets")
async def list_assets(
    package_id: str,
    view: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The names, stamps and kinds of the graphics of the package."""
    _gate(user)
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        return {"assets": await _read_map(db, user, pid, view)}


@router.get("/packages/{package_id}/assets/{name}")
async def get_asset(
    package_id: str,
    name: str,
    request: Request,
    view: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> Response:
    """The WebP of one graphic. 404 for each other case, with one body."""
    _gate(user)
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        ref = (await _read_map(db, user, pid, view)).get(name)
        found = None if ref is None else await assets_store.read_asset(
            db, package_id=pid, stamp=ref["stamp"])
    if ref is None or found is None:
        raise _not_found()
    etag = f'"{ref["stamp"]}"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache",
               "X-Content-Type-Options": "nosniff"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=found.data, media_type=found.mime, headers=headers)


async def _owned(user: UserContext, pid: str) -> store.Package:
    async with _tenant_session() as db:
        package = await store.get_package(db, user.email, pid)
    if package is None:
        raise _not_found()
    return package


def _kind_of(raw: Any, held: dict[str, str] | None) -> str:
    """The asked kind, or the kind of the graphic that the name holds now."""
    kind = raw or (held or {}).get("kind")
    if kind not in art_mod.KINDS:
        raise _unprocessable(KIND_TEXT)
    return str(kind)


async def _check_room(user: UserContext, pid: str, name: str) -> None:
    """Both caps of the app, before a billed call or an upload. The row lock keeps a
    revert from bringing back a name while the prune deletes its picture."""
    async with _tenant_session() as db:
        with _store_errors():
            current = await store.get_package(db, user.email, pid, for_update=True)
        if current is None:
            raise _not_found()
        names = _map(current.manifest)
        if name not in names and len(names) >= MAX_NAMES:
            raise _unprocessable(NAMES_FULL)
        await _check_images(db, pid)


async def _check_images(db: Any, pid: str) -> None:
    """Refuse a picture past the cap of the app, after one prune."""
    if await assets_store.count_assets(db, package_id=pid) < assets_store.MAX_IMAGES_PER_PACKAGE:
        return
    await assets_store.prune(db, package_id=pid)
    if await assets_store.count_assets(db, package_id=pid) >= assets_store.MAX_IMAGES_PER_PACKAGE:
        raise _unprocessable(IMAGES_FULL)


async def _keep(user: UserContext, pid: str, name: str, kind: str, raw: bytes,
                source: str) -> dict[str, Any]:
    """Cut the picture, store it, and put the name in the draft manifest."""
    try:
        made = await asyncio.to_thread(art_mod.make_asset, raw, kind)
    except art_mod.AssetRefused as exc:
        raise _unprocessable(str(exc)) from None
    await _keep_made(user, pid, name, kind, made, source)
    return {"name": name, "stamp": made.stamp, "kind": kind, "source": source}


@checks_apart
async def _keep_made(user: UserContext, pid: str, name: str, kind: str, made: Any,
                     source: str) -> None:
    """The session of :func:`_keep`."""
    async with write_session() as db:
        with _store_errors():
            current = await store.get_package(db, user.email, pid, for_update=True)
            if current is None:
                raise _not_found()
            names = _map(current.manifest)
            if name not in names and len(names) >= MAX_NAMES:
                raise _unprocessable(NAMES_FULL)
            if source == "uploaded":
                # Under the row lock. A generate is paid, so an upload yields to it.
                if (user.organization_id, pid) in logo_route._busy:
                    raise HTTPException(status_code=429, detail={
                        "code": "logo_busy", "message": BUSY_TEXT},
                        headers={"Retry-After": "15"})
                await _check_images(db, pid)
            await assets_store.put_asset(
                db, user.email, package_id=pid, stamp=made.stamp, kind=kind, data=made.data,
                width=made.width, height=made.height, source=source)
            manifest = {**current.manifest,
                        "assets": {**names, name: {"stamp": made.stamp, "kind": kind}}}
            if await store.update_manifest(db, user.email, pid, manifest,
                                           author=_draft_author(user),
                                           message=SAVED_TEXT, set_pictures=True) is None:
                raise _not_found()


@router.post("/packages/{package_id}/assets/{name}", dependencies=[Depends(capture_actor_via)])
async def generate_asset(
    package_id: str,
    name: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Make one graphic with the Console's picture tier, and keep it."""
    org = _gate(user)
    pid = _package_id(package_id)
    name = _name(name)
    raw = await _raw_body(request, MAX_BODY)
    body = _parse_json(raw, empty_ok=True)
    subject = body.get("subject", "")
    if not isinstance(subject, str):
        raise _unprocessable("The subject is text.")
    package = await _owned(user, pid)
    kind = _kind_of(body.get("kind"), _map(package.manifest).get(name))
    # A prefix, so a graphic with the name `logo` has its own cooldown.
    slot = logo_route._cooldown(org, pid, f"asset:{name}", BUSY_TEXT)

    # The gateway adds no importer of the Console client (test_console_dependency_boundary.py).
    from acb_llm.routed import RoutedRefusal, image_on_router, is_router_outage

    billed = True
    try:
        try:
            await _check_room(user, pid, name)
        except HTTPException:
            billed = False
            raise
        await logo_route._count_and_record(user, pid, extra={"asset": name}, refusal=DAILY_TEXT)
        async with _tenant_session() as db:
            logo = await logo_store.read_logo(db, package_id=pid)
        colours = [] if logo is None else await asyncio.to_thread(art_mod.palette, logo.png_256)
        prompt = art_mod.art_prompt(package.name, package.description, kind, name, subject, colours)
        try:
            picture = await image_on_router(prompt, source="studio")
        except RoutedRefusal as exc:
            billed = False
            _log.warning("studio.art_refused", router_status=exc.status,
                         router_detail=str(exc.detail)[:300])
            status = exc.status if exc.status in (400, 402, 403) else 502
            message = logo_route.CREDITS_TEXT if status == 402 else NO_PICTURE
            raise HTTPException(status_code=status, detail={
                "code": "art_refused", "message": message}) from None
        except Exception as exc:
            if not is_router_outage(exc):
                raise
            _log.warning("studio.art_unavailable", error_type=type(exc).__name__)
            raise HTTPException(status_code=502, detail={
                "code": "art_unavailable", "message": NO_PICTURE}) from None
    except HTTPException as exc:
        if exc.status_code == 429:  # the daily cap: no call ran
            billed = False
        raise
    else:
        # The slot stays held, so no upload takes the last name between the paid
        # call and the store of the picture.
        return await _keep(user, pid, name, kind, picture, "generated")
    finally:
        logo_route._release(slot, billed=billed)


@router.put("/packages/{package_id}/assets/{name}", dependencies=[Depends(capture_actor_via)])
async def upload_asset(
    package_id: str,
    name: str,
    request: Request,
    kind: str = "",
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Keep an image of the member as a graphic. The body is the image bytes."""
    _gate(user)
    pid = _package_id(package_id)
    name = _name(name)
    raw = await _raw_body(request, art_mod.MAX_UPLOAD_BYTES,
                          "The image is too large. Use one under 4 MB.")
    package = await _owned(user, pid)
    kind = _kind_of(kind, _map(package.manifest).get(name))
    await _check_room(user, pid, name)
    return await _keep(user, pid, name, kind, raw, "uploaded")


@router.delete("/packages/{package_id}/assets/{name}", dependencies=[Depends(capture_actor_via)])
async def delete_asset(
    package_id: str,
    name: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Take the name out of the draft. The picture stays for the versions that name it."""
    _gate(user)
    name = _name(name)
    await _taken_out(user, _package_id(package_id), name)
    return {"name": name, "deleted": True}


@checks_apart
async def _taken_out(user: UserContext, pid: str, name: str) -> None:
    """The session of :func:`delete_asset`."""
    async with write_session() as db:
        with _store_errors():
            current = await store.get_package(db, user.email, pid, for_update=True)
            if current is None:
                raise _not_found()
            names = _map(current.manifest)
            if name not in names:
                raise _not_found()
            manifest = {**current.manifest,
                        "assets": {k: v for k, v in names.items() if k != name}}
            if await store.update_manifest(db, user.email, pid, manifest,
                                           author=_draft_author(user),
                                           message=DELETED_TEXT, set_pictures=True) is None:
                raise _not_found()
