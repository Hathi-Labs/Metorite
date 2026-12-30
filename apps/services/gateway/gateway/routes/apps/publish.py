"""Custom Apps · publish — immutable versions, rollback, bundle serving.

Publish snapshots the workspace's entry file into an ``app_versions`` row
(bundle + sha256 + scope-set hash) and repoints ``apps.live_version``;
rollback just repoints (Apps Script's deployment model, RFC §4.8). The bundle
endpoint serves draft (editors) or published (viewers) HTML with sandbox CSP
headers as defense-in-depth — the frontend still renders via srcDoc.

Publish-time admin review gate (§4.8, Phase 2a): an org-visible publish that
declares a WRITE tool scope (any ``tool:*`` scope naming a non-read-only
:class:`~gateway.routes.apps.tools.ToolSpec`) queues an
``app.publish_review`` Action Broker proposal instead of going live
immediately — one row in the existing Approvals inbox. Re-review is keyed to
the scope SET (``scope_set_hash``), not the version: a later publish with a
previously-approved scope set skips review (Apps Script's rule — this is what
keeps iteration friction near zero while keeping consent honest).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any

from acb_auth import UserContext
from acb_skills import safe_open
from action_broker import AuthorityTier, propose, submit
from fastapi import Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from gateway.file_headers import FILE_SANDBOX
from gateway.routes.apps import tools as _tools
from gateway.routes.apps._common import (
    _log,
    _tenant_session,
    _uid,
    app_workspace,
    can_edit,
    check_bundle_size,
    clean_app_rel,
    get_app_or_404,
    iso,
    manifest_scopes,
    parse_db_manifest,
    publish_app_activity,
    read_workspace_manifest,
    record_app_audit_bound,
    require_app_author,
    require_app_user,
    router,
    scope_set_hash,
)
from gateway.routes.apps._conformance import scan_bundle
from gateway.routes.apps.durability import (
    ensure_workspace,
    sync_workspace_best_effort,
)
from pydantic import BaseModel
from sqlalchemy import text

VISIBILITIES = ("private", "people", "org")

#: The only review states that a rollback lets go live (task 3967). ``auto``
#: means the publish needed no review, and ``approved`` means an admin
#: approved it. Every other state, known or not, is refused (fail closed).
_MAY_GO_LIVE = ("auto", "approved")


def _may_go_live(review_status: Any) -> bool:
    """True only for a review state in :data:`_MAY_GO_LIVE`."""
    return review_status in _MAY_GO_LIVE

# Sent on every bundle response: even a direct visit renders sandboxed, and
# nothing sniffs the payload into another content type.
_BUNDLE_HEADERS = {
    "Content-Security-Policy": FILE_SANDBOX,
    "X-Content-Type-Options": "nosniff",
}


class PublishRequest(BaseModel):
    notes: str = ""
    visibility: str | None = None


class RollbackRequest(BaseModel):
    version: int


class VersionEntry(BaseModel):
    version: int
    release_notes: str = ""
    published_by: str = ""
    published_at: str = ""


def _write_scopes(manifest: dict[str, Any]) -> list[str]:
    """Manifest scopes naming a non-read-only app tool — the ones that force
    org-publish admin review (§4.8). Reads ``_tools`` (the module, not a
    snapshotted import) so a monkeypatched ``_tools._TOOL_REGISTRY`` in tests
    is honoured."""
    out: list[str] = []
    for raw in manifest_scopes(manifest):
        parsed = _tools.parse_tool_scope(raw)
        if parsed is None:
            continue
        spec = _tools._TOOL_REGISTRY.get(parsed[0])
        if spec is not None and not spec.read_only:
            out.append(raw)
    return out


#: An approved version of the app with this scope set (§4.8). Re-review is
#: keyed to the scope SET, so one approval covers every version that asks for
#: the same scopes. The one copy of this query (task 3975).
_APPROVED_SCOPE_SET_SQL = (
    "SELECT 1 FROM app_versions WHERE app_id = :app_id "
    "AND scope_set_hash = :hash AND review_status = 'approved' "
    "LIMIT 1"
)


async def _scope_set_approved(db: Any, app_id: str, scope_hash: str) -> bool:
    """True when an admin approved a version of the app with *scope_hash*."""
    found = (await db.execute(
        text(_APPROVED_SCOPE_SET_SQL), {"app_id": app_id, "hash": scope_hash},
    )).fetchone()
    return found is not None


#: The row lock of one app (task 3975 review). The review check reads the
#: visibility and the live version, and the UPDATE after it writes them. Two
#: requests that hold this lock in turn cannot interleave the check of one
#: with the write of the other. RLS of the bound session scopes it.
#: ``FOR NO KEY UPDATE`` and not ``FOR UPDATE``: every writer of the two
#: values is an UPDATE of the apps row, so this lock serializes them. It does
#: not conflict with the ``FOR KEY SHARE`` of a foreign key, so an insert of
#: an ``app_audit`` or ``app_grants`` row of the app does not wait for it.
_LOCK_APP_SQL = (
    "SELECT visibility, live_version FROM apps WHERE id = :id "
    "FOR NO KEY UPDATE"
)


async def lock_app_row(db: Any, app_id: str) -> Any:
    """Lock the app row until the transaction ends, and answer its
    ``visibility`` and ``live_version`` as they are under the lock. A caller
    reads these two values from here, never from the earlier unlocked
    ``load_app`` copy. 404 when the row went away."""
    locked = (await db.execute(text(_LOCK_APP_SQL), {"id": app_id})).fetchone()
    if locked is None:
        raise HTTPException(status_code=404, detail="App not found")
    return locked


async def require_org_review(
    db: Any, app_id: str, version: int | None, visibility: str | None,
) -> None:
    """Refuse (409) when *version* would serve the whole org unreviewed.

    Task 3975. The review gate of :func:`publish_app` runs at publish time
    only. A rollback, or a visibility change, can put a version in front of
    the org with no publish. So each such path calls this check first. An
    org app whose live version asks for a write tool needs an ``approved``
    version with the same scope set. A private app, a ``people`` app, a
    version with no write scope, or no live version passes. The check writes
    nothing, so a refused call changes nothing."""
    if visibility != "org" or version is None:
        return
    vrow = (await db.execute(
        text(
            "SELECT manifest FROM app_versions "
            "WHERE app_id = :app_id AND version = :version"
        ),
        {"app_id": app_id, "version": version},
    )).fetchone()
    if vrow is None:
        return
    manifest = parse_db_manifest(vrow.manifest)
    if not _write_scopes(manifest):
        return
    scope_hash = scope_set_hash(manifest_scopes(manifest))
    if await _scope_set_approved(db, app_id, scope_hash):
        return
    raise HTTPException(
        status_code=409,
        detail=(
            f"Version {version} cannot serve the whole organization: it uses "
            "write tools that no admin approved. Publish the app to the "
            "organization to ask for the admin review."
        ),
    )


def _read_entry_bundle(row: Any) -> tuple[bytes, dict[str, Any]]:
    """The workspace's current entry file bytes + the effective manifest."""
    workspace = app_workspace(row)
    manifest = (
        read_workspace_manifest(workspace)
        or parse_db_manifest(row.manifest)
    )
    entry = str(manifest.get("entry") or "index.html")
    rel = clean_app_rel(entry)
    try:
        # The safe opener refuses a link at any depth (WS-43h review P0).
        data = safe_open.read_bytes(workspace, rel)
    except (OSError, ValueError):
        data = None
    if data is None:
        raise HTTPException(
            status_code=422, detail=f"Entry file missing: {entry}",
        )
    return check_bundle_size(data), manifest


@router.post("/{slug}/publish")
async def publish_app(
    slug: str,
    body: PublishRequest,
    user: UserContext = Depends(require_app_author),
) -> dict[str, Any]:
    """Snapshot the draft as the next immutable version and go live."""
    if body.visibility is not None and body.visibility not in VISIBILITIES:
        raise HTTPException(status_code=422, detail="Invalid visibility")
    async with _tenant_session() as db:
        row, _grants = await get_app_or_404(db, slug, user, edit=True)
        await ensure_workspace(db, row)
        # Task 3975: the review gate below reads the visibility under the row
        # lock, so a parallel PATCH or rollback cannot change it in between.
        locked = await lock_app_row(db, str(row.id))
        data, manifest = await asyncio.get_event_loop().run_in_executor(
            None, _read_entry_bundle, row,
        )
        # Platform-contract conformance (RFC §4.0 layer 3): deviations the
        # sandbox would break at runtime block the publish with a message
        # naming the platform-native alternative.
        errors, warnings = scan_bundle(data.decode("utf-8", errors="replace"))
        if errors:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "conformance_failed",
                    "errors": errors,
                    "warnings": warnings,
                },
            )
        version = (await db.execute(
            text(
                "SELECT COALESCE(MAX(version), 0) + 1 AS v "
                "FROM app_versions WHERE app_id = :app_id"
            ),
            {"app_id": str(row.id)},
        )).scalar_one()

        # Publish-time admin review gate (§4.8): an org-visible publish that
        # declares a WRITE tool scope needs review UNLESS this exact scope
        # SET was already approved on a previous version of this app.
        scope_hash = scope_set_hash(manifest_scopes(manifest))
        write_scopes = _write_scopes(manifest)
        effective_visibility = body.visibility or locked.visibility
        needs_review = bool(write_scopes) and effective_visibility == "org"
        if needs_review and await _scope_set_approved(db, str(row.id), scope_hash):
            needs_review = False

        await db.execute(
            text(
                """INSERT INTO app_versions
                   (app_id, version, manifest, bundle_html, bundle_sha256,
                    release_notes, scope_set_hash, published_by, review_status)
                   VALUES (:app_id, :version, :manifest ::jsonb, :bundle,
                           :sha256, :notes, :scope_hash, :published_by,
                           :review_status)"""
            ),
            {
                "app_id": str(row.id),
                "version": version,
                "manifest": json.dumps(manifest),
                "bundle": data.decode("utf-8", errors="replace"),
                "sha256": hashlib.sha256(data).hexdigest(),
                "notes": body.notes.strip(),
                "scope_hash": scope_hash,
                "published_by": _uid(user),
                "review_status": "pending" if needs_review else "auto",
            },
        )
        if not needs_review:
            # The app keeps serving whatever was live before (or stays fully
            # unpublished on a first-ever publish) until the review lands.
            sets = "live_version = :version, status = 'live', updated_at = now()"
            params: dict[str, Any] = {"version": version, "id": str(row.id)}
            if body.visibility is not None:
                sets += ", visibility = :visibility"
                params["visibility"] = body.visibility
            await db.execute(text(f"UPDATE apps SET {sets} WHERE id = :id"), params)
    # ^ block exit commits — the version row is durable BEFORE the review
    # proposal below is submitted, preserving the pre-H2 ordering.

    if needs_review:
        # SUGGEST always → NEEDS_APPROVAL, so this unconditionally queues —
        # a standing consent rule, not gated by ACTION_BROKER_ENFORCE.
        proposal = propose(
            actor=f"app:{slug}", action="app.publish_review",
            target=f"app:{slug}:v{version}",
            payload={
                "app_id": str(row.id), "version": version,
                "scopes": write_scopes, "notes": body.notes,
                "visibility": effective_visibility,
                # The approval refuses when the owner changed it since.
                "visibility_before": locked.visibility,
            },
            authority=AuthorityTier.SUGGEST, destructive=True,
        )
        await submit(proposal)

    # Durability: the published draft is the one most worth mirroring
    # (best-effort — the version row above is already committed).
    await sync_workspace_best_effort(row)
    review = "pending" if needs_review else "auto"
    await record_app_audit_bound(
        app_id=str(row.id), user_email=_uid(user), kind="publish",
        app_version=version,
        detail={"notes": body.notes.strip()[:500],
                "visibility": body.visibility, "review": review},
    )
    publish_app_activity(
        slug, user=_uid(user), action="publish", version=version, review=review,
    )
    _log.info(
        "apps.published", slug=slug, version=version, by=_uid(user), review=review,
    )
    return {"version": version, "warnings": warnings, "review": review}


@router.post("/{slug}/rollback")
async def rollback_app(
    slug: str,
    body: RollbackRequest,
    user: UserContext = Depends(require_app_author),
) -> dict[str, Any]:
    """Repoint the live version at an existing snapshot.

    Task 3967: only an ``approved`` version, or an ``auto`` one (no review
    needed), can go live by this route. Any other review state (§4.8), such
    as ``pending`` or ``rejected``, is 409, because it would skip the review.
    Task 3975: on an org app, :func:`require_org_review` also refuses an
    ``auto`` version with write tools that no admin approved."""
    async with _tenant_session() as db:
        row, _grants = await get_app_or_404(db, slug, user, edit=True)
        target = (await db.execute(
            text(
                "SELECT review_status FROM app_versions "
                "WHERE app_id = :app_id AND version = :version"
            ),
            {"app_id": str(row.id), "version": body.version},
        )).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Version not found")
        if not _may_go_live(target.review_status):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Version {body.version} cannot go live: its admin review "
                    f"is {target.review_status}. Only an approved version, or "
                    "one that needed no review, can go live."
                ),
            )
        # Task 3975: an auto version (published while the app was private)
        # can ask for write tools. The org may not see it unreviewed. The
        # visibility comes from under the row lock.
        locked = await lock_app_row(db, str(row.id))
        await require_org_review(db, str(row.id), body.version, locked.visibility)
        await db.execute(
            text(
                "UPDATE apps SET live_version = :version, updated_at = now() "
                "WHERE id = :id"
            ),
            {"version": body.version, "id": str(row.id)},
        )
    await record_app_audit_bound(
        app_id=str(row.id), user_email=_uid(user), kind="rollback",
        app_version=body.version, detail={"to_version": body.version},
    )
    publish_app_activity(
        slug, user=_uid(user), action="rollback", version=body.version,
    )
    return {"version": body.version}


@router.get("/{slug}/versions", response_model=list[VersionEntry])
async def list_app_versions(
    slug: str,
    user: UserContext = Depends(require_app_user),
) -> list[VersionEntry]:
    """Version history, newest first (view-gated — feeds the info popover)."""
    async with _tenant_session() as db:
        row, _grants = await get_app_or_404(db, slug, user)
        rows = (await db.execute(
            text(
                """SELECT version, release_notes, published_by, published_at
                   FROM app_versions WHERE app_id = :app_id
                   ORDER BY version DESC"""
            ),
            {"app_id": str(row.id)},
        )).fetchall()
    return [
        VersionEntry(
            version=r.version,
            release_notes=r.release_notes or "",
            published_by=r.published_by,
            published_at=iso(r.published_at) or "",
        )
        for r in rows
    ]


@router.get("/{slug}/bundle")
async def get_app_bundle(
    slug: str,
    version: str = Query("live", description="draft | live | <int>"),
    track: int = Query(0, description="1 = record an 'open' audit row"),
    user: UserContext = Depends(require_app_user),
) -> HTMLResponse:
    """The HTML the app frame renders. ``draft`` (editors only) serves the
    current workspace entry file; ``live``/N (viewers) serve the immutable
    snapshot. ``track=1`` marks a real open (the run page) so preview
    refreshes don't flood the audit trail."""
    async with _tenant_session() as db:
        row, grants = await get_app_or_404(db, slug, user)
        if version == "draft":
            if not can_edit(row, user, grants):
                raise HTTPException(
                    status_code=403, detail="Edit access required for drafts",
                )
            await ensure_workspace(db, row)
            data, _manifest = await asyncio.get_event_loop().run_in_executor(
                None, _read_entry_bundle, row,
            )
            return HTMLResponse(
                data.decode("utf-8", errors="replace"),
                headers=_BUNDLE_HEADERS,
            )
        if version == "live":
            if row.live_version is None:
                raise HTTPException(
                    status_code=404, detail="App has no live version",
                )
            wanted = int(row.live_version)
        else:
            try:
                wanted = int(version)
            except ValueError as exc:
                raise HTTPException(
                    status_code=422, detail="version must be draft|live|<int>",
                ) from exc
        vrow = (await db.execute(
            text(
                "SELECT version, bundle_html FROM app_versions "
                "WHERE app_id = :app_id AND version = :version"
            ),
            {"app_id": str(row.id), "version": wanted},
        )).fetchone()
        if vrow is None:
            raise HTTPException(status_code=404, detail="Version not found")
    if track:
        await record_app_audit_bound(
            app_id=str(row.id), user_email=_uid(user), kind="open",
            app_version=vrow.version, detail={"requested": version},
        )
    return HTMLResponse(vrow.bundle_html, headers=_BUNDLE_HEADERS)
