"""The restore of the data of a Studio app from a backup (STU-MCP S3c, task 6509).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "The restore (S3c)". Fence, R8:
``tests/unit/test_studio_data_restore_r8.py``.

**The job is a backup.** A restore first copies the data of now, so a member can
undo it. The row of that new backup, with the reason ``before_restore``, is also the
row of the job (migration 850): :func:`claim` writes it, and :func:`finish` puts the
answer on it. One app runs one copy or one restore at a time.

**One transaction.** The route holds the ``apps`` row and the org lock. It copies the
data of now, rolls the app back to the version of the backup, puts each row back,
and runs the sync. A refusal of any step leaves the app as it was.

``objects_store`` and ``files_store`` hold each statement that writes a live table.
No message and no answer holds a value of a record.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from acb_common.studio_access import Viewer
from sqlalchemy import text

from gateway.studio import data_backups, data_publish, files_store, objects_store
from gateway.studio.data_publish import Refused

_BOUND_ORG = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

#: The longest restore, in milliseconds. Each Studio write of the org waits for it.
RESTORE_TIMEOUT_MS = data_publish.MIGRATE_TIMEOUT_MS

#: It names no conflict target, because two indexes can refuse the row: one job of
#: the app, and one use of the key.
_CLAIM_SQL = (
    "INSERT INTO studio_data_backups "
    "(package_id, reason, created_by, via, expires_at, restores, restore_key) "
    "VALUES (CAST(:pid AS uuid), 'before_restore', lower(:me), :via, "
    "now() + make_interval(days => :days), CAST(:bid AS uuid), :key) "
    "ON CONFLICT DO NOTHING RETURNING id::text"
)
_JOB_SQL = (
    "SELECT id::text, restores::text, state, migrate_result FROM studio_data_backups "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND restore_key = :key"
)
_LOCK_SQL = (
    f"SELECT id FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:bid AS uuid) AND state = 'ready' AND expires_at > now() FOR UPDATE"
)
_DONE_SQL = (
    "UPDATE studio_data_backups SET migrate_result = CAST(:result AS jsonb) "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:job AS uuid) RETURNING restore_key"
)
#: The owner may delete the backup of a restore, and its job goes with it. The key stays used.
_RAN_SQL = (
    f"SELECT EXISTS (SELECT 1 FROM app_audit WHERE organization_id = {_BOUND_ORG} "
    "AND app_id = CAST(:pid AS uuid) AND kind = 'action' AND detail ->> 'op' = 'package.data_restore' "
    "AND detail ->> 'key' = CAST(:key AS text))"
)
#: S3d. The scopes whose install agreed to a consent before, by the audit rows of the installs.
#: A removal ends each agreement of its scope.
_AGREED_SQL = (
    "SELECT DISTINCT a.detail ->> 'scope' FROM app_audit a "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.app_id = CAST(:pid AS uuid) "
    "AND a.kind = 'action' AND a.detail ->> 'op' = 'package.install' "
    "AND a.detail ->> 'consent_hash' = ANY(CAST(:terms AS text[])) "
    "AND NOT EXISTS (SELECT 1 FROM app_audit u "
    f"WHERE u.organization_id = {_BOUND_ORG} AND u.app_id = a.app_id AND u.kind = 'action' "
    "AND u.detail ->> 'op' = 'package.uninstall' "
    "AND u.detail ->> 'scope' = a.detail ->> 'scope' AND u.id > a.id)"
)
_FAIL_SQL = (
    "UPDATE studio_data_backups SET state = 'failed', failure = 'refused', "
    "migrate_result = CAST(:result AS jsonb), expires_at = now() + make_interval(days => :days) "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:job AS uuid) AND state = 'running'"
)
#: The most names of new readers that one audit row holds.
MAX_AUDIT_NAMES = 50
_AUDIT_SQL = (
    "INSERT INTO app_audit (app_id, app_version, user_email, kind, detail) "
    "VALUES (CAST(:pid AS uuid), :version, lower(:me), 'action', CAST(:detail AS jsonb))"
)

NO_VERSION = "This backup has no published version of the app, so no restore can use it."
LEDGER = ("The append-only tables {names} changed after this backup. They keep their rows and "
          "their shape of now, and the old version does not fit them, so nothing changed. The "
          "backup stays until you delete it.")
RUNS = "A backup or a restore of this app runs now. Try again in a minute."
KEY_USED = "This key named another restore, and that one ran. Send a new key."


@dataclass(frozen=True)
class Job:
    id: str
    #: The id of the backup that comes back.
    restores: str
    #: ``running``, ``ready`` or ``failed`` of the row of the new backup.
    state: str
    #: The answer, or the refusal: ``status`` and ``detail``.
    result: Any


async def claim(db: Any, member: str, backup: data_backups.Backup, key: str, *,
                via: str | None) -> tuple[Job, bool]:
    """The job of *key*, and True when this call must run it. The caller commits
    before it starts the job. Raises :class:`Refused` while another job of the app
    runs, and for a key of another backup."""
    # The running job holds its row, so an INSERT of the same key would wait for all of it.
    old = await job(db, backup.package_id, key)
    if old is not None:
        return _same(old, backup.id), False
    if (await db.execute(text(_RAN_SQL), {"pid": backup.package_id, "key": key})).scalar_one():
        raise Refused("key_used", KEY_USED)
    # The same wait, for a job with another key.
    if await data_backups.runs(db, backup.package_id):
        raise Refused("backup_runs", RUNS)
    made = (await db.execute(text(_CLAIM_SQL), {
        "pid": backup.package_id, "me": member, "via": via, "bid": backup.id, "key": key,
        "days": data_backups.BACKUP_DAYS})).scalar_one_or_none()
    if made is not None:
        return Job(made, backup.id, data_backups.RUNNING, None), True
    old = await job(db, backup.package_id, key)
    if old is None:
        raise Refused("backup_runs", RUNS)
    return _same(old, backup.id), False


async def agreed_before(db: Any, package_id: str, scopes: Collection[str],
                        terms: Collection[str]) -> bool:
    """True when the present install of each scope of *scopes* agreed to one of *terms* before
    (S3d). An agreement of an install that was removed does not count. So a restore gives
    an install nothing that a member did not agree to for it."""
    rows = (await db.execute(text(_AGREED_SQL), {"pid": package_id, "terms": sorted(terms)})).all()
    return set(scopes) <= {str(r[0]) for r in rows}


def _same(old: Job, backup_id: str) -> Job:
    if old.restores != backup_id:
        raise Refused("key_used", KEY_USED)
    return old


async def job(db: Any, package_id: str, key: str) -> Job | None:
    """The job of *key* now. None after its backup went."""
    await data_backups.close_stopped(db, package_id)
    row = (await db.execute(text(_JOB_SQL), {"pid": package_id, "key": key})).first()
    return None if row is None else Job(row[0], row[1], row[2], row[3])


async def begin(db: Any, backup: data_backups.Backup, job_id: str) -> None:
    """Take the org lock and the source, and copy the data of now into the new
    backup. The caller holds the ``apps`` row FOR UPDATE."""
    await objects_store.lock_org(db)
    if (await db.execute(text(_LOCK_SQL), {"bid": backup.id})).first() is None:
        raise Refused("no_backup", "The backup has expired, so nothing changed.")
    await data_publish.check_no_batch(db, backup.package_id, "nothing changed")
    await data_backups.copy_now(db, backup.package_id, job_id)


async def put_back(db: Any, backup: data_backups.Backup) -> objects_store.PutBack:
    """Put each row of *backup* back. :func:`put_files_back` is next."""
    try:
        return await objects_store.put_copy_back(
            db, package_id=backup.package_id, backup_id=backup.id)
    except objects_store.AppendOnly as exc:
        raise Refused("append_only", str(exc)) from None
    except objects_store.CapReached as exc:
        raise Refused("org_full", str(exc), holds=exc.holds, limit=exc.limit) from None


async def put_files_back(db: Any, backup: data_backups.Backup, done: objects_store.PutBack) -> None:
    """Put each file of *backup* back. :func:`renew_renders` comes after the sync."""
    await files_store.put_copy_back(
        db, package_id=backup.package_id, backup_id=backup.id, stay=done.stay)


async def renew_renders(db: Any, backup: data_backups.Backup, done: objects_store.PutBack,
                        version: int) -> None:
    """Make each render that was current at the backup current at *version*, which is live
    now. A table that is more closed than then stops it, and the owner makes the PDFs again."""
    if await objects_store.same_reach(db, package_id=backup.package_id, backup_id=backup.id):
        await files_store.renew_renders(
            db, package_id=backup.package_id, backup_id=backup.id, stay=done.stay,
            was=int(backup.app_version or 0), version=version)


async def follow_ledgers(db: Any, member: str, backup: data_backups.Backup, done: objects_store.PutBack,
                         deadline: float) -> None:
    """Bring each total over a kept ledger to the rows of now, after the sync."""
    try:
        await objects_store.follow_ledgers(
            db, member, package_id=backup.package_id, backup_id=backup.id, ledgers=done.stay,
            viewer=Viewer(member), deadline=deadline,
            tick=lambda: data_publish.limit_time(db, deadline))
    except objects_store.AppendOnly as exc:
        raise Refused("append_only", LEDGER.format(names=str(exc))) from None


def ledger_refused(tables: Sequence[objects_store.StudioObject], names: Collection[str]) -> Refused:
    """The refusal for the append-only tables *names*, with the words of the page."""
    return Refused("append_only", LEDGER.format(
        names=", ".join(sorted(o.label or o.name for o in tables if o.name in names))))


async def finish(db: Any, member: str, backup: data_backups.Backup, job_id: str,
                 answer: Mapping[str, Any], *, version: int, via: str | None) -> None:
    """Write the answer on the row of the job, and one audit row."""
    key = (await db.execute(text(_DONE_SQL), {
        "job": job_id, "result": json.dumps(answer)})).scalar_one()
    detail = {"op": "package.data_restore", "backup": backup.id, "before": job_id, "key": key,
              "counts": backup.summary.get("counts", {}), "newer": answer["removed_records"],
              # S3f: who reads a sensitive field now, as the audit row of a publish has it.
              **({"revealed": [".".join(r) for r in opened][:MAX_AUDIT_NAMES]}
                 if (opened := answer["sync"]["revealed"]) else {}),
              **({"chat_readers": [".".join(r) for r in chat][:MAX_AUDIT_NAMES]}
                 if (chat := answer["sync"].get("chat_readers")) else {}),
              # Task 6900: what other apps can read and copy now. BRAIN-10g: what goes to the vendor now.
              **{key: [".".join(r) for r in rows][:MAX_AUDIT_NAMES]
                 for key in ("exported", "copied", "sent") if (rows := answer["sync"].get(key))},
              **({"more_roles": [".".join(r) for r in more][:MAX_AUDIT_NAMES]}
                 if (more := answer["more_roles"]) else {}),
              **({"via": via} if via else {})}
    await db.execute(text(_AUDIT_SQL), {
        "pid": backup.package_id, "version": version, "me": member,
        "detail": json.dumps(detail)})


async def fail(db: Any, backup: data_backups.Backup, job_id: str,
               result: Mapping[str, Any], *, keep: bool) -> None:
    """Write the refusal. With *keep*, the rules of today refuse the old version, so
    the backup stays until the owner deletes it."""
    await db.execute(text(_FAIL_SQL), {
        "job": job_id, "result": json.dumps(result), "days": data_backups.FAILED_DAYS})
    if keep:
        await data_backups.keep(db, backup.id)
