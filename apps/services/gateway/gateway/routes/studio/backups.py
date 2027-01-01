"""The backup routes of a Studio app (STU-MCP S3a-1, task 6507).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "S3: the data". The store is
``gateway/studio/data_backups.py``. Fence, R8:
``tests/unit/test_studio_data_backup_r8.py``.

* ``POST /studio/packages/{id}/backups`` starts a backup of the data.
* ``GET .../backups/{backup_id}`` reads its state and its counts.
* ``GET .../backups/{backup_id}/records`` reads one page of one table.
* ``GET .../backups/{backup_id}/files`` lists one page of its files (S3a-2).
* ``GET .../backups/{backup_id}/files/{file_id}`` gives the bytes of one file.
* ``POST .../backups/{backup_id}/import`` stages records for a migration (S3b-1),
  behind ``STUDIO_DATA_MIGRATE_ORGS`` too. It changes no live record.
* ``POST .../backups/{backup_id}/restore`` puts the app back to a backup (S3c),
  behind the same flag. The job is ``gateway/studio/data_restore.py``.
* ``GET /studio/packages/{id}/backups`` and ``DELETE .../backups/{backup_id}``
  are for the page. No agent reaches them.

**Who.** Only the owner of the app. Each other caller gets the refusal of the
draft routes (``packages._no_draft``). ``STUDIO_DATA_HANDOVER_ORGS`` gates each
route, for a person too, and its answer is 404 while it leaves the org out. A
signed agent also needs ``studio:release`` at branch 0.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
import uuid
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.db import mark_background, release_background
from acb_common.studio_consent import consent as consent_of
from acb_common.studio_consent import consent_hash, widens
from acb_common.studio_sensitivity import (
    as_installed,
    closed_objects,
    raw_chat_opened,
    raw_more_roles,
    raw_opened,
    with_levels,
)
from acb_skills import studio_child
from fastapi import Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from gateway.db import tenant_session as _tenant_session
from gateway.package_host import store as host_store
from gateway.package_host import studio_app
from gateway.routes.studio import flags
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.routes.studio.files import file_response
from gateway.routes.studio.packages import (
    AGENT_NAMES_TREE,
    APPROVAL_REQUIRED,
    CONSENT_CHANGED,
    MOVE_WAIT_SECONDS,
    NEEDS_PERSON,
    ORIGIN_IDE,
    PREPARED_CHANGED,
    SHARE_RIGHT,
    Press,
    _acting_agent,
    _agent_via,
    _based_on,
    _catalog,
    _draft_author,
    _files_sha_sent,
    _forbidden,
    _installed_consent,
    _InstallMove,
    _job_failed,
    _keep_install,
    _manifests_of,
    _migrate,
    _move_installs,
    _move_refused,
    _no_draft,
    _not_found,
    _open_installs,
    _package_id,
    _parse_json,
    _raw_body,
    _reach_out,
    _still_allowed,
    _store_errors,
    _stored_levels,
    _studio_held,
    _unprocessable,
    _version_out,
    checks_apart,
)
from gateway.studio import (
    app_exports,
    data_backups,
    data_migrate,
    data_publish,
    data_restore,
    objects_store,
    record_vectors,
    views_store,
)
from gateway.studio import packages_store as store

#: How long the POST waits for a small copy. The edge stops a call after 10 s.
START_WAIT_SECONDS = 5.0

NO_BACKUP = "This app has no such backup, or the backup has expired. Make a new one."
NO_OBJECT = "This backup has no table of that name."
NO_FILE = "This backup has no such file."
FILE_LOST = "The bytes of this file are gone from the store. A new backup does not help."
FILE_WITHHELD = ("The app made this PDF from its records, and the app holds a sensitive field. "
                 "The file stays in the backup.")
#: S3b-1. The most bytes of one import. The edge takes 1 MB for a whole call.
MAX_IMPORT_BYTES = 2 * 1024 * 1024
IMPORT_OVER_CAP = "One import holds at most 2 MB. Send fewer records in each call."
#: The pattern of ``idempotency_key`` on the edge.
_IMPORT_KEY = re.compile(r"[A-Za-z0-9._:-]{8,128}")
BAD_IMPORT = ("The body is {\"tree_sha\", \"object\", \"records\", \"key\"}, with 1 to "
              f"{data_migrate.IMPORT_RECORDS} records and a key of 8 to 128 "
              "letters, digits and . _ : -. "
              "start_over is true or false.")
NO_TABLE = "The draft has no table of that name. Push the draft first."
USED = "A migration used this backup, or the backup has expired. Make a new one."
DO_NOT_FIT = "The records do not fit the draft. Nothing of this call was staged."
STAGED_FULL = "The staged records pass the limit of the organization. Nothing of this call was staged."
NOT_READY = "This backup is not ready. Read its state first."


def handover_user(user: UserContext = Depends(get_current_user)) -> UserContext:
    """The caller, or 404 while the flag leaves the org out. It is a
    dependency, so a dark route answers 404 before it reads a parameter."""
    if not flags.data_handover_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return user


def migrate_user(user: UserContext = Depends(handover_user)) -> UserContext:
    """The caller, or 404 while ``STUDIO_DATA_MIGRATE_ORGS`` leaves the org out."""
    if not flags.data_migrate_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return user


def _via(user: UserContext) -> str | None:
    """The connection of the agent, or None for a person."""
    return user.agent.actor_via if user.agent is not None else None


def _backup_id(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise _no_backup() from None


def _no_backup() -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "no_backup", "message": NO_BACKUP})


def _out(b: data_backups.Backup) -> dict[str, Any]:
    ready = b.state == data_backups.READY
    return {"backup_id": b.id, "state": b.state, "failure": b.failure,
            "app_version": b.app_version, "created_at": b.created_at,
            "expires_at": b.expires_at, "reason": b.reason, "bytes": b.bytes,
            "counts": b.summary.get("counts", {}) if ready else {},
            "objects": b.summary.get("objects", []) if ready else [],
            "prepared_version": None if b.prepared is None else b.prepared["version"],
            "needed_bytes": b.summary.get("needed"), "limit_bytes": b.summary.get("limit")}


async def _owned(db: Any, user: UserContext, pid: str) -> None:
    if await store.get_package(db, user.email, pid) is None:
        raise await _no_draft(db, user, pid)


@router.post("/packages/{package_id}/backups", status_code=201)
async def start_backup(package_id: str,
                       user: UserContext = Depends(handover_user)) -> dict[str, Any]:
    """Start a backup of the data of an app of the caller. A copy that runs
    already is the answer, with ``created`` false. A small copy is ready in
    this answer. For a large one, read the state again."""
    pid = _package_id(package_id)
    via = _via(user)
    async with _tenant_session() as db:
        await _owned(db, user, pid)
        with _store_errors():
            backup, created = await data_backups.start(db, user.email, pid, via=via)
    if created:
        job = data_backups.launch(str(user.organization_id), pid, backup.id)
        await asyncio.wait({job}, timeout=START_WAIT_SECONDS)
        async with _tenant_session() as db:
            backup = await data_backups.read(db, pid, backup.id) or backup
    return {**_out(backup), "created": created}


@router.get("/packages/{package_id}/backups/{backup_id}")
async def get_backup(package_id: str, backup_id: str,
                     user: UserContext = Depends(handover_user)) -> dict[str, Any]:
    """The state of one backup, with the count of the records of each table."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    async with _tenant_session() as db:
        await _owned(db, user, pid)
        backup = await data_backups.read(db, pid, bid)
        if backup is None:
            raise _no_backup()
        # Only the page asks the owner first, so an agent that polls its copy costs no more reads.
        opens = (await _restore_opens(db, user, pid, backup)
                 if user.agent is None and backup.state == data_backups.READY
                 and flags.data_migrate_allowed(user.organization_id) else None)
        live = await store.live_version(db, pid) or 0
    return {**_waits(backup, live), **({"restore": opens} if opens is not None else {})}


def _waits(backup: data_backups.Backup, live: int) -> dict[str, Any]:
    """:func:`_out`, with no ``prepared_version`` when a later publish took its place, because no
    press can publish it then."""
    out = _out(backup)
    return {**out, "prepared_version": None} if (out["prepared_version"] or live) < live else out


async def _installed(db: Any, user: UserContext, pid: str, live: int | None) -> list[Any]:
    """BRAIN-9f. The manifest of each other version that the org or a group has installed. A
    restore moves those installs, so their members can get an export that the live version has."""
    behind, _ = await host_store.reach_of_publish(db, app_id=pid, version=live or 0)
    return await _manifests_of(db, user, pid, behind)


def _opens(live: Mapping[str, Any] | None, was: Iterable[Any], after: Mapping[str, Any],
           now: Iterable[Any], installed: Sequence[Any], history: store.CopyTerms) -> dict[str, Any]:
    """S3f. What a restore opens and closes, in the shape of the prepared version: from the manifest
    *live* over the rows *was* to the manifest *after* over the rows *now*. The sync cannot say it,
    because the old ``access`` is on the rows before the sync runs. ``exported`` and ``copied`` are what
    other apps can read and keep a copy of again (BRAIN-9f). ``sent`` is the text that goes to the vendor
    of the embeddings again (BRAIN-10g). ``exported``, ``copied``, ``revealed`` and ``more_roles``
    compare with the versions *installed* too (:func:`_installed`): a member of an older install reads
    less than one of the live version (``as_installed``, task 6901). The other lists need only the live
    version. A level is on the row, and a table that the door refuses to an older install closes no
    record and no chat. Pure. ⚠️ Run it in a thread."""
    held, new = _stored_levels(was), with_levels(after, _stored_levels(now))
    old = with_levels(live, held)
    olds = [old]
    for m in installed:
        if (reads := as_installed(old, m)) not in olds:
            olds.append(reads)
    revealed = sorted({row for o in olds for row in raw_opened(o, new)[0]})
    lowered = raw_opened(old, new)[1]
    # The label of the live version wins, because the owner knows it (:func:`read_prepared`).
    labels = {o["name"]: o.get("label") or o["name"]
              for m in (after, live) for o in (m or {}).get("objects") or []}
    return {"sync": {"revealed": [list(r) for r in revealed], "lowered": [list(r) for r in lowered],
                     "chat_readers": [list(r) for r in raw_chat_opened(old, new)],
                     **app_exports.newly_open(old, installed, new, history),
                     **record_vectors.newly_sent(old, new)},
            "more_roles": [list(row) for row in sorted({r for o in olds for r in raw_more_roles(o, new)})],
            "closed_objects": closed_objects(old, new), "labels": labels}


def _more_roles(old: Any, new: Any) -> list[list[str]]:
    """Each table and sensitive field that only a member with two roles or more reads in *new*, and
    did not read in *old*. No line of ``revealed`` names it, because no role reads it alone."""
    return [list(pair) for pair in sorted(raw_more_roles(old, new))]


async def _restore_opens(db: Any, user: UserContext, pid: str,
                         backup: data_backups.Backup) -> dict[str, Any] | None:
    """What the owner reads before the press on Restore. It writes nothing. The restore says it again
    from the rows that it wrote. None when the backup has no version to go back to."""
    with _store_errors():
        number = await store.live_version(db, pid)
        live = await store.get_version(db, user.email, pid, number) if number else None
        old = (await store.get_version(db, user.email, pid, backup.app_version)
               if backup.app_version else None)
        if old is None or old.manifest is None:
            return None
        now = await objects_store.list_objects(db, pid)
        rows, stay = await objects_store.rows_after(db, now, backup.id)
        ends = await data_backups.list_backups(db, pid)
        moves = await _installed(db, user, pid, number) if number != backup.app_version else []
        history = await store.copy_history(db, pid)
    fitted = objects_store.fit_to_rows(old.manifest, _objects_of(live), rows, now, stay)
    # S5 (task 6734): the installs that move, and the draft that goes, for the card of the chat. With
    # the version of the backup still live, no version is made, so no install and no draft moves.
    made = number != backup.app_version
    waits = {b.prepared["version"] for b in ends if b.prepared is not None and b.used_at is None}
    behind, shared = (await host_store.reach_of_publish(db, app_id=pid, version=0) if made else ([], 0))
    return {"live_version": number, "makes_version": made, "installs": [scope for scope, _ in behind],
            # The new live version is above each version that waits now, so no press can publish one.
            # With no new version, the restore can even give the data mark of that version back.
            "ends_prepared": sorted(n for n in waits if n > (number or 0)) if made else [],
            "shared_people": shared, "tree_sha": await store.read_tree_sha(db, user.email, pid),
            **await asyncio.to_thread(
                _opens, live and live.manifest, now, fitted.manifest, rows, moves, history)}


def _objects_of(version: store.PackageVersion | None) -> Sequence[Any]:
    return (version.manifest or {}).get("objects") or [] if version is not None else []


async def _ready(db: Any, user: UserContext, pid: str, bid: str) -> data_backups.Backup:
    """The backup *bid* of an app of the caller, when it is ready, or raise."""
    await _owned(db, user, pid)
    backup = await data_backups.read(db, pid, bid)
    if backup is None:
        raise _no_backup()
    if backup.state != data_backups.READY:
        raise HTTPException(status_code=409, detail={
            "code": "backup_not_ready", "message": NOT_READY})
    return backup


def _object_id(backup: data_backups.Backup, name: str) -> str:
    found = next((o for o in backup.summary["objects"] if o["name"] == name), None)
    if found is None:
        raise HTTPException(status_code=404, detail={"code": "no_object", "message": NO_OBJECT})
    return str(found["id"])


async def _audit(db: Any, user: UserContext, backup: data_backups.Backup) -> None:
    await data_backups.audit_read(
        db, user.email, backup, via=_via(user),
        connection=user.agent.connection_id if user.agent is not None else None)


@router.get("/packages/{package_id}/backups/{backup_id}/records")
async def list_backup_records(
    package_id: str, backup_id: str,
    object: str = Query(min_length=1, max_length=48),
    cursor: str | None = Query(default=None, max_length=36),
    limit: int = Query(default=data_backups.PAGE_RECORDS, ge=1, le=data_backups.PAGE_RECORDS),
    user: UserContext = Depends(handover_user),
) -> dict[str, Any]:
    """One page of the records of one table of the backup, in id order: at most
    500 records and 1 MB. ``cursor`` is the ``next_cursor`` of the last page.
    ``withheld`` names each sensitive field, whose values are in no record."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    async with _tenant_session() as db:
        backup = await _ready(db, user, pid, bid)
        oid = _object_id(backup, object)
        withheld = (await data_backups.sensitive_keys(db, backup)).get(oid, [])
        records, after = await data_backups.list_records(
            db, backup, oid, withheld=withheld, after=cursor or "", limit=limit)
        await _audit(db, user, backup)
    return {"backup_id": backup.id, "object": object, "records": records, "withheld": withheld,
            "next_cursor": after}


@router.get("/packages/{package_id}/backups/{backup_id}/files")
async def list_backup_files(
    package_id: str, backup_id: str,
    object: str = Query(min_length=1, max_length=48),
    cursor: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=data_backups.PAGE_FILES, ge=1, le=data_backups.PAGE_FILES),
    user: UserContext = Depends(handover_user),
) -> dict[str, Any]:
    """One page of the files of one table of the backup, in id order. It gives
    no byte and no key of the store. A PDF that the app made is ``withheld`` when
    a table of the app holds a sensitive field, because it prints the values."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    async with _tenant_session() as db:
        backup = await _ready(db, user, pid, bid)
        files, after = await data_backups.list_files(
            db, backup, _object_id(backup, object),
            renders=not await data_backups.sensitive_keys(db, backup),
            after=str(cursor) if cursor is not None else None, limit=limit)
        await _audit(db, user, backup)
    return {"backup_id": backup.id, "object": object, "files": files, "next_cursor": after}


@router.get("/packages/{package_id}/backups/{backup_id}/files/{file_id}")
async def get_backup_file(package_id: str, backup_id: str, file_id: uuid.UUID,
                          user: UserContext = Depends(handover_user)) -> Response:
    """The bytes of one file of the backup. It never reads the live file, so a
    file that the app lost since then still opens."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    async with _tenant_session() as db:
        backup = await _ready(db, user, pid, bid)
        found = await data_backups.read_file(db, backup, str(file_id))
        if found is None:
            raise HTTPException(status_code=404, detail={"code": "no_file", "message": NO_FILE})
        # A link from before the level still names the PDF, so ask again here.
        if found.object_key is None and await data_backups.sensitive_keys(db, backup):
            raise HTTPException(status_code=422, detail={
                "code": "file_withheld", "message": FILE_WITHHELD})
        await _audit(db, user, backup)
    # The session is closed. No byte of an upload is read while it is open.
    try:
        return await file_response(found, str(user.organization_id))
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        # The backup names the file, and the object store has no bytes for it.
        raise HTTPException(status_code=410, detail={
            "code": "file_lost", "message": FILE_LOST}) from None


@router.post("/packages/{package_id}/backups/{backup_id}/import")
async def import_records(package_id: str, backup_id: str, request: Request,
                         user: UserContext = Depends(migrate_user)) -> dict[str, Any]:
    """Stage records for the migration of an app of the caller (S3b-1). The body
    is ``{"tree_sha", "object", "records", "key", "start_over"}``. Each record is
    ``{"id", "data"}``: its new values, or null to remove it. No id means a new
    record, and the answer gives its id. ``tree_sha`` names the draft that the
    records fit, and another one is 409 ``draft_changed``.

    It changes no live record. A record that does not fit is 422
    ``records_do_not_fit``, and then nothing of the call is staged."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    body = _parse_json(await _raw_body(request, MAX_IMPORT_BYTES, IMPORT_OVER_CAP))
    tree = _based_on(body.get("tree_sha"), "$.tree_sha")
    name, records, key = body.get("object"), body.get("records"), body.get("key")
    start_over = body.get("start_over", False)
    if (tree is None or not isinstance(name, str) or not isinstance(records, list)
            or not 1 <= len(records) <= data_migrate.IMPORT_RECORDS
            or not isinstance(key, str) or not _IMPORT_KEY.fullmatch(key)
            or not isinstance(start_over, bool)):
        raise _unprocessable(BAD_IMPORT)
    async with _tenant_session() as db:
        with _store_errors():
            # The row lock of the draft comes first, then the lock of the backup.
            if await store.name_draft_tree(db, user.email, pid, tree) is None:
                raise await _no_draft(db, user, pid)
            package = await store.get_package(db, user.email, pid)
            backup = await _ready(db, user, pid, bid)
            try:
                done = await data_migrate.stage(
                    db, user.email, backup, package.manifest.get("objects"), name, records,
                    key=key, via=_via(user), start_over=start_over)
            except data_migrate.NoDraftTable:
                raise HTTPException(status_code=404, detail={
                    "code": "no_table", "message": NO_TABLE}) from None
            except data_migrate.BackupUsed:
                raise HTTPException(status_code=409, detail={
                    "code": "backup_used", "message": USED}) from None
            except data_migrate.TooMuch:
                raise HTTPException(status_code=409, detail={
                    "code": "staged_full", "message": STAGED_FULL}) from None
            except data_migrate.DoesNotFit as exc:
                raise HTTPException(status_code=422, detail={
                    "code": "records_do_not_fit", "message": DO_NOT_FIT,
                    "problems": exc.problems, "problem_count": exc.count}) from None
    return {"backup_id": bid, "object": name, "staged": len(done.ids), "ids": done.ids,
            "total": done.total}


# ── the restore (S3c) ────────────────────────────────────────────────────────

BAD_RESTORE = ("The body is {\"tree_sha\", \"key\", \"live_version\"}. The key has 8 to 128 letters, "
               "digits and . _ : -. The live version is a whole number, or it is not there.")
APP_CHANGED = ("A new version of this app went live after you read what this restore opens, so nothing "
               "changed. Read it again, then press Restore.")
RESTORE_SLOW = ("The restore took longer than {seconds} seconds, so nothing changed. The app holds "
                "too many records for one restore, or it is busy.")
RESTORE_STOPPED = "The restore stopped, and nothing changed. Try again."
OLD_VERSION = ("The rules of today do not take this version back, so nothing changed. The backup stays "
               "until you delete it.")
RESTORE_APPROVAL = ("The organization or a group installed this app, and the old version needs a new approval "
                    "for it. Remove that install in Studio, restore, then install the app again.")
INSTALLS_CHANGED = "The installs of this app changed during the restore. Nothing changed. Restore again."
NOT_PREPARED = "No version waits for you here. It went live, or its backup has expired."
PERSON_PRESSES = "Only the owner of the app publishes a prepared version, in Studio."
BAD_PRESS = "The body is {\"version\", \"files_sha256\", \"consent_hash\", \"installs\"}, as the read gives them."
IN_USE = "A job uses this backup now. Try again in a minute."
#: The refusals that say that the rules of today do not take the old version. A
#: later rule can take it again, so the backup then loses its expiry.
_OLD_VERSION_REFUSED = frozenset({"objects_out_of_sync", "sandbox_tool_publish_refused"})
#: A ledger only grows, so that refusal does not go away either.
_KEEP_BACKUP = _OLD_VERSION_REFUSED | {"append_only"}

_RESTORES: set[asyncio.Task[None]] = set()


@router.post("/packages/{package_id}/backups/{backup_id}/restore")
async def restore_backup(package_id: str, backup_id: str, request: Request,
                         user: UserContext = Depends(migrate_user)) -> dict[str, Any]:
    """Put an app of the caller back to one backup (S3c): its version, tables,
    records, history and files. The body is ``{"tree_sha", "key"}``. ``tree_sha``
    names the draft that the restore replaces, and an agent must send it.

    First the job copies the data of now into a new backup, so a restore of that one
    undoes this call. ``key`` names the job, so a repeat reads it. The answer is
    ``state`` ``running``, or the result with ``state`` ``done``."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    body = _parse_json(await _raw_body(request))
    tree, key = _based_on(body.get("tree_sha"), "$.tree_sha"), body.get("key")
    if not isinstance(key, str) or not _IMPORT_KEY.fullmatch(key):
        raise _unprocessable(BAD_RESTORE)
    seen = body.get("live_version")
    if seen is not None and type(seen) is not int:
        raise _unprocessable(BAD_RESTORE)
    if tree is None and user.agent is not None:
        raise _unprocessable(AGENT_NAMES_TREE, [
            {"path": "$.tree_sha", "message": AGENT_NAMES_TREE}])
    async with _tenant_session() as db:
        await _owned(db, user, pid)
        # A repeat reads its answer, also after the backup went.
        old = await data_restore.job(db, pid, key)
        try:
            if old is not None and old.restores == bid:
                job, made = old, False
            else:
                backup = await _ready(db, user, pid, bid)
                if backup.app_version is None:
                    raise data_publish.Refused("no_version", data_restore.NO_VERSION)
                job, made = await data_restore.claim(db, user.email, backup, key, via=_via(user))
        except data_publish.Refused as exc:
            raise _move_refused(exc) from None
    if made:
        task = asyncio.get_running_loop().create_task(
            _restore_job(user, backup, job.id, tree, seen), name="studio-data-restore")
        _RESTORES.add(task)
        task.add_done_callback(_RESTORES.discard)
        await asyncio.wait({task}, timeout=MOVE_WAIT_SECONDS)
        async with _tenant_session() as db:
            job = await data_restore.job(db, pid, key) or job
    if job.state == data_backups.RUNNING:
        return {"state": data_backups.RUNNING, "backup_id": bid, "before_backup_id": job.id}
    if job.state == data_backups.READY and isinstance(job.result, dict):
        return {**job.result, "state": data_publish.DONE}
    if isinstance(job.result, dict):
        raise HTTPException(status_code=int(job.result["status"]), detail=job.result["detail"])
    raise _move_refused(data_publish.Refused(
        "restore_stopped", RESTORE_STOPPED))


async def _restore_job(user: UserContext, backup: data_backups.Backup, job_id: str,
                       tree: str | None, seen: int | None) -> None:
    """The job. It never raises, but for a cancel. A refusal goes on its row."""
    org, seconds = str(user.organization_id), data_restore.RESTORE_TIMEOUT_MS / 1000
    token = mark_background()
    try:
        async with data_backups.queued(
                data_publish.gate(), lambda: data_backups.beat(org, job_id), job_id):
            await data_backups.beat(org, job_id)
            async with asyncio.timeout(seconds):
                await _still_allowed(user)
                await _restore(user, backup, job_id, tree, seen, time.monotonic() + seconds)
        return
    except data_backups.Lost:
        return  # a later call closed the row
    except Exception as exc:
        failed = _job_failed(exc, "restore", RESTORE_SLOW, "nothing changed", job_id)
    finally:
        release_background(token)
    if failed.status_code >= 500:
        # The job is over, so a repeat of the key must not read "try again" for ever.
        failed = _move_refused(data_publish.Refused("restore_stopped", RESTORE_STOPPED))
    detail = jsonable_encoder(failed.detail)
    code = detail.get("code") if isinstance(detail, dict) else None
    if code in _OLD_VERSION_REFUSED:
        detail["message"] = OLD_VERSION
    async with _tenant_session() as db:
        await data_restore.fail(
            db, backup, job_id, {"status": failed.status_code, "detail": detail},
            keep=failed.status_code == 422 or code in _KEEP_BACKUP)


def _field_label(objects: Sequence[Mapping[str, Any]], table: str, key: str) -> str:
    """The words of the page for one field, such as "Title of Quote"."""
    entry = next((o for o in objects if o.get("name") == table), {})
    found = next((f for f in entry.get("fields") or [] if f.get("key") == key), {})
    return f"{found.get('label') or key} of {entry.get('label') or table}"


@checks_apart
async def _restore(user: UserContext, backup: data_backups.Backup, job_id: str,
                   tree: str | None, seen: int | None, deadline: float) -> None:
    """The whole restore, in one transaction. The lock order is the ``apps`` row, then
    the org, then the backup. *seen* is the live version that the owner read the opened fields
    of (:func:`_restore_opens`). An install that changes between the read and the press can add a line to the answer."""
    pid, via = backup.package_id, _agent_via(user) or None
    # STU-ISO-1. The checks after the copy of the data must not start the copy again.
    studio_child.keep_thread()
    known, held = await _catalog(user), await _studio_held(user)
    async with _tenant_session() as db:
        with _store_errors():
            await data_publish.limit_time(db, deadline)
            package = await store.get_package(db, user.email, pid, for_update=True)
            if package is None:
                raise await _no_draft(db, user, pid)
            if seen is not None and seen != package.live_version:
                raise data_publish.Refused("app_changed", APP_CHANGED)
            if tree is not None:
                await store.name_draft_tree(db, user.email, pid, tree)
            if package.live_version != backup.app_version:
                await _check_ahead(db, user, backup, package, known)
            await data_restore.begin(db, backup, job_id)
            live = (await store.get_version(db, user.email, pid, package.live_version)
                    if package.live_version is not None else None)
            before = await objects_store.list_objects(db, pid)
            was, made = int(backup.app_version or 0), package.live_version != backup.app_version
            old = await store.get_version(db, user.email, pid, was)
            if old is None or old.manifest is None:
                raise data_publish.Refused("no_version", data_restore.NO_VERSION)
            # Before the rows come back, because the box read the levels then too (BRAIN-9e).
            history = await store.copy_history(db, pid)
            done = await data_restore.put_back(db, backup)
            fitted = objects_store.fit_to_rows(
                old.manifest, _objects_of(live), await objects_store.list_objects(db, pid),
                before, done.stay)
            installed = await _installed(db, user, pid, package.live_version) if made else []
            try:
                version = (await store.rollback(db, user.email, pid, was, catalog=known,
                                                author=_draft_author(user), fitted=fitted.manifest,
                                                studio_held=held) if made else old)
                if version is None:
                    raise data_publish.Refused("no_version", data_restore.NO_VERSION)
                # The same version stays live, so each install keeps its version too.
                moves = await _restore_installs(
                    db, user, pid, version, old, live and live.version,
                    consent_hash(fitted.agreed)) if made else []
                await data_restore.put_files_back(db, backup, done)
                # No `reads`, on purpose (SHARE-2c-2): a view of then may read a field that is
                # restricted now. The door refuses that read, so it must not stop an undo.
                await objects_store.sync_objects(
                    db, user.email, package_id=pid, objects=fitted.objects,
                    exports=fitted.manifest.get("exports"))
                await data_restore.renew_renders(db, backup, done, version.version)
                await data_restore.follow_ledgers(db, user.email, backup, done, deadline)
            except (store.PackageStoreError, objects_store.ObjectsOutOfSync):
                if not fitted.ledgers:
                    raise
                raise data_restore.ledger_refused(before, fitted.ledgers) from None
            if made:
                await _keep_install(db, user, pid, version, ORIGIN_IDE)
                await _move_installs(db, user, pid, version, moves)
            keys = {str(o["name"]): {str(f["key"]) for f in o.get("fields") or []}
                    for o in fitted.objects}
            kept = {o["name"] for o in backup.summary["objects"] if o["id"] in done.stay}
            answer = jsonable_encoder({
                "backup_id": backup.id, "before_backup_id": job_id,
                "version": _version_out(version), "created": made,
                "counts": backup.summary.get("counts", {}), "removed_records": done.newer,
                "removed_objects": list(done.gone),
                "kept_objects": sorted(kept),
                "kept_labels": sorted(str(o.get("label") or o["name"]) for o in fitted.objects
                                      if o["name"] in kept),
                "unindexed": [{"object": o, "field": k, "label": _field_label(fitted.objects, o, k)}
                              for o, k in fitted.cold],
                "stale_views": await views_store.stale_views(
                    db, user.email, package_id=pid, tables=keys),
                **await asyncio.to_thread(_opens, live and live.manifest, before, fitted.manifest,
                                          await objects_store.list_objects(db, pid), installed, history),
                **await _reach_out(db, user, pid, version.version)})
            await data_restore.finish(
                db, user.email, backup, job_id, answer, version=version.version, via=via)


async def _check_ahead(db: Any, user: UserContext, backup: data_backups.Backup,
                       package: store.Package, known: Mapping[str, str]) -> None:
    """The large checks of the restore, before :func:`data_restore.begin` (STU-ISO-1). A
    large check takes the transaction back and starts the restore again. So a check after
    ``begin`` would copy each record and each file of the app again.

    It writes nothing and takes no lock. The caller reads the same rows again after
    ``begin``, and the outcome of a check counts only for the same bytes."""
    pid, was = backup.package_id, int(backup.app_version or 0)
    old = await store.get_version(db, user.email, pid, was)
    if old is None or old.manifest is None:
        return  # the restore refuses it after begin
    live = (await store.get_version(db, user.email, pid, package.live_version)
            if package.live_version is not None else None)
    now = await objects_store.list_objects(db, pid)
    rows, stay = await objects_store.rows_after(db, now, backup.id)
    fitted = objects_store.fit_to_rows(old.manifest, _objects_of(live), rows, now, stay)
    # A refusal comes again from the rollback, which knows the ledgers that stay.
    with contextlib.suppress(store.PackageStoreError):
        await store.check_rollback(db, user.email, pid, was, catalog=known,
                                   fitted=fitted.manifest)


async def _restore_installs(db: Any, user: UserContext, pid: str, version: store.PackageVersion,
                            old: store.PackageVersion, levels_of: int | None,
                            agreed: str) -> list[_InstallMove]:
    """The installs of the org and of the groups that move with a restore (S3d). Only
    a person moves them. The owner may approve the copy for the org only when *old*
    had an approval, because then a member read it before. The consent holds in the same
    way: an install that agreed to these terms before agrees to them again. *agreed* is the
    hash of the terms with no level that the old version left out (S3f). A level that the copy
    names closes a field and opens none, so it asks no member again."""
    behind, _ = await host_store.reach_of_publish(db, app_id=pid, version=version.version)
    scopes = [scope for scope, _ in behind]
    if not scopes:
        return []
    if _acting_agent(user):
        raise data_publish.Refused(
            "installs_behind", NEEDS_PERSON.format(scopes=", ".join(scopes[:20])))
    if "org" in scopes and old.review_status != "approved":
        raise data_publish.Refused("approval_needed", RESTORE_APPROVAL)
    files = await store.version_files_sha256(db, user.email, pid, version.version)
    asks = consent_hash(version.manifest or {})
    consent = asks if await data_restore.agreed_before(db, pid, scopes, {asks, agreed}) else None
    try:
        return await _open_installs(
            db, user, pid, version, scopes, Press(version.version, files, consent, dict(behind)),
            levels_of)
    except data_publish.Refused as exc:
        if exc.code == "prepared_changed":  # An install went during the restore.
            raise data_publish.Refused("installs_changed", INSTALLS_CHANGED) from None
        raise data_publish.Refused("approval_needed", RESTORE_APPROVAL) from None
    except HTTPException as exc:
        # The old version asks for more than the installed one, so its installer agrees again.
        # Or it holds code, and its copy for a group has no approval. The refusal of the gate
        # names that copy, which this transaction takes back.
        code = exc.detail.get("code") if isinstance(exc.detail, dict) else None
        if code not in (CONSENT_CHANGED, APPROVAL_REQUIRED):
            raise
        raise data_publish.Refused("approval_needed", RESTORE_APPROVAL) from None


# ── the prepared version (S3d) ───────────────────────────────────────────────


@router.get("/packages/{package_id}/backups/{backup_id}/prepared")
async def read_prepared(package_id: str, backup_id: str,
                        user: UserContext = Depends(migrate_user)) -> dict[str, Any]:
    """What the owner reads before the press on a prepared version: the counts of its
    migration, and each install that moves, with the consent that it asks. A line of the
    consent names another app by its UUID, so ``apps`` gives the name and the owner of each
    one that the owner can open, as the install card has it (BRAIN-9a). It writes nothing."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    async with _tenant_session() as db:
        await _owned(db, user, pid)
        backup = await data_backups.read(db, pid, bid)
        waits = None if backup is None or backup.used_at is not None else backup.prepared
        if backup is None or waits is None:
            raise _move_refused(data_publish.Refused("not_prepared", NOT_PREPARED), 404)
        with _store_errors():
            version = await store.get_version(db, user.email, pid, waits["version"])
            if version is None or version.manifest is None:
                raise _not_found()
            behind, shared = await host_store.reach_of_publish(
                db, app_id=pid, version=version.version)
            live = await store.live_version(db, pid)
            installs = []
            for scope, was in behind:
                kind, subject = studio_app.install_scope(scope)
                _, lines = await _installed_consent(
                    db, user, pid, kind, subject, version.manifest, live, lock=False)
                # An install with no stored version agrees to the whole consent.
                installs.append({"scope": scope, "version": was, "widens":
                                 widens({}, version.manifest) if lines is None else lines})
            files = await store.version_files_sha256(db, user.email, pid, version.version)
            # The label of the live version wins, because the owner knows it. A new label could
            # hide the table. The stored label is the one of the creation, so nothing reads it.
            now = await store.get_version(db, user.email, pid, live) if live else None
            labels = {o["name"]: o.get("label") for m in (version.manifest, now and now.manifest)
                      for o in (m or {}).get("objects") or []}
            stored = _stored_levels(await objects_store.list_objects(db, pid))
            sides = with_levels(now and now.manifest, stored), with_levels(version.manifest, stored)
            changed = await objects_store.data_mark(db, pid, live) != backup.data_mark
            scopes = {i["scope"] for i in installs}
            reads = consent_of(version.manifest).get("app_reads", [])
            apps = await app_exports.app_names(
                db, member=user.email, org=user.organization_id,
                ids=frozenset(str(r["app"]) for r in reads))
            needs = await store.approval_waits(
                db, user.email, pid, version.version, org="org" in scopes,
                group=bool(scopes - {"org"}),
                self_install=flags.self_install_allowed(user.organization_id),
                code_approval=flags.code_approval_allowed(user.organization_id),
                code_screens=flags.code_screens_allowed(user.organization_id))
    return {"backup_id": bid, "version": _version_out(version), "live_version": live,
            "files_sha256": files, "consent_hash": consent_hash(version.manifest),
            "installs": installs, "app_reads": reads, "apps": apps, "shared_people": shared,
            "removed_objects": waits["remove_objects"],
            "migrated": waits["migrated"], "labels": {n: t or n for n, t in labels.items()},
            # SHARE-2c-2: what the press opens, as the answer of a publish names it (`exported`: BRAIN-9d).
            "sync": {**{k: v for k, v in waits["answer"]["sync"].items()
                        if k in ("revealed", "lowered", "exported", "copied", "copy_blocked", "sent")},
                     # Task 6886: computed now, because an older gateway stored no such list.
                     "chat_readers": [list(r) for r in raw_chat_opened(*sides)]},
            # SHARE-2c-2c: an open table that takes roles. A person with no role loses its records.
            "closed_objects": closed_objects(*sides), "more_roles": _more_roles(*sides),
            "stale_views": waits["stale_views"],
            "stale_workflows": waits["stale_workflows"], "data_changed": changed,
            "review_status": version.review_status, "needs_approval": needs,
            "can_install": not installs or user.has_permission(SHARE_RIGHT)}


@router.post("/packages/{package_id}/backups/{backup_id}/publish")
async def publish_prepared(package_id: str, backup_id: str, request: Request,
                           user: UserContext = Depends(migrate_user)) -> dict[str, Any]:
    """The press of the owner on a prepared version (S3d). It makes the version live,
    migrates the records and moves each install, in one transaction. The body is
    ``{"version", "files_sha256", "consent_hash", "installs"}``, the values of the read.
    ``installs`` gives the version of each scope, so no other install moves.

    Only a person presses. An agent, a run and a sandbox call are 403. A repeat reads
    the job, as the publish with a backup does."""
    if _acting_agent(user):
        raise _forbidden(PERSON_PRESSES)
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    body = _parse_json(await _raw_body(request))
    number, sent = body.get("version"), body.get("consent_hash")
    installs = body.get("installs")
    if (type(number) is not int or number < 1 or not isinstance(sent, str)
            or len(sent) > 128 or not isinstance(installs, dict)
            or not all(v is None or type(v) is int for v in installs.values())):
        raise _unprocessable(BAD_PRESS)
    files = _files_sha_sent(body.get("files_sha256"))
    async with _tenant_session() as db:
        await _owned(db, user, pid)
        backup = await data_backups.read(db, pid, bid)
        if backup is None:
            raise _move_refused(data_publish.Refused("not_prepared", NOT_PREPARED), 404)
        _, _, result, used = await data_publish.state(db, bid)
    if used and isinstance(result, dict) and result["version"]["version"] == number:
        return {**result, "state": data_publish.DONE}
    waits = backup.prepared
    if waits is None or waits["version"] != number:
        raise _move_refused(data_publish.Refused("prepared_changed", PREPARED_CHANGED))
    return await _migrate(
        user, pid, waits["tree"], "", ORIGIN_IDE, bid, tuple(waits["remove_objects"]),
        Press(number, files, sent, installs))


# ── the page (S3c) ───────────────────────────────────────────────────────────


@router.get("/packages/{package_id}/backups")
async def list_backups(package_id: str,
                       user: UserContext = Depends(handover_user)) -> dict[str, Any]:
    """The backups of an app of the caller, the newest first. ``can_restore`` says
    whether the restore is open for the org. A prepared version older than the live one
    has no ``prepared_version``: a later publish took its place, so no press can publish it.
    S2b: ``used`` says that a migration used the backup, and ``staged`` counts the records that
    an agent sent for it, so the Publish box of the page takes the backup that holds them.
    S5b: ``ends_next`` says that one more export ends the backup, so Mira asks first."""
    pid = _package_id(package_id)
    async with _tenant_session() as db:
        await _owned(db, user, pid)
        rows = await data_backups.list_backups(db, pid)
        ends = await data_backups.next_ends(db, pid)
        live = await store.live_version(db, pid) or 0
        staged = await data_migrate.staged_counts(db, [b.id for b in rows if b.used_at is None])
    return {"live_version": live, "backups": [
                {**_waits(b, live), "used": b.used_at is not None, "staged": staged.get(b.id, (0, 0))[0],
                 "staged_removed": staged.get(b.id, (0, 0))[1], "ends_next": b.id in ends}
                for b in rows],
            "can_restore": flags.data_migrate_allowed(user.organization_id)}


@router.delete("/packages/{package_id}/backups/{backup_id}", status_code=204)
async def delete_backup(package_id: str, backup_id: str,
                        user: UserContext = Depends(handover_user)) -> Response:
    """End one backup of an app of the caller. Its records and files go with it."""
    pid, bid = _package_id(package_id), _backup_id(backup_id)
    async with _tenant_session() as db:
        await _owned(db, user, pid)
        if await data_backups.read(db, pid, bid) is None:
            raise _no_backup()
        if not await data_backups.end(db, pid, bid):
            raise _move_refused(data_publish.Refused("backup_in_use", IN_USE))
    data_backups.launch_purge(str(user.organization_id))
    return Response(status_code=204)
