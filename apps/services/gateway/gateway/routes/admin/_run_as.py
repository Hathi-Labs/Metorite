"""The run-as consent ends when the access of the member ends (WS-STU SHARE-4).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-4.md`` (task 6555, the decision
of task 5036).

An install can name a member in ``run_as``. A run with no viewer then reads as
that member, after the member consents. A member who loses the access must
consent again when they come back. So each admin writer that can end the access
calls :func:`end_lost_run_as` in its own transaction, BEFORE its first write
and AFTER its last one.

- **After** ends the consent that the write itself ended.
- **Before** has two jobs. It takes the org lock of ``package_install`` ahead of
  the member row, the order of a purge, so the two never deadlock. And it ends a
  consent that is already stale, such as one from before this slice, while the
  rows still say that the access is gone. So a way back never revives it.

The function does not trust the writer to know what ended. It reads the rows
of the transaction as they are now, and decides with three questions, the ones
that the consent route asks:

1. Is the member active in the org?
2. Do the roles and the overrides give ``feature:studio``?
3. Does the scope of the install still hold the member (``org``, or a group of
   the member)? The state of the install does not count, so a pause ends no
   consent.

The one that answers no ends the consent. The name in ``run_as`` stays, so the
needs row asks the member again. The function has no flag: it only takes a
right away, and an org with no consent gets no write.

**The roles in an app (WS-STU SHARE-1d).** A suspend, a role edit and a group
change keep the role map, so :func:`end_lost_run_as` never writes it. A removal
calls :func:`end_removed_member` in place of the call before its first write. A
group delete and an unshare call :func:`drop_app_roles`.

Fences: ``tests/unit/test_studio_run_as_access.py`` (the list of the writers)
and ``tests/unit/test_studio_run_as_access_r8.py`` (a real database, two orgs).
"""

from __future__ import annotations

from typing import Any

from acb_auth.permissions import build_access, feature_permission
from sqlalchemy import text

#: The ``reason`` of the audit row of a consent that ended.
ACCESS_ENDED = "access_ended"

#: The ``reason`` of the audit row of a map that lost a subject (SHARE-1d).
SUBJECT_REMOVED = "subject_removed"
#: The ``reason`` of the audit row of a map that a promotion cleared (SHARE-1d).
PROMOTED = "promoted"

_MEMBER_SQL = (
    "SELECT CAST(id AS text), status FROM app_user WHERE lower(email) = :email "
    "AND organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
)


async def holds_studio(db: Any, email: str) -> bool:
    """True when *email* is an active member of the bound org whose roles and
    overrides give ``feature:studio``, as the rows of the transaction *db*
    say now. No cache answers it. It fails closed for a missing row."""
    from gateway.routes.admin._common import _load_overrides, _role_permission_map

    row = (await db.execute(text(_MEMBER_SQL), {"email": email.strip().lower()})).first()
    if row is None or str(row[1]) != "active":
        return False
    roles = await _role_permission_map(db, str(row[0]))
    overrides = await _load_overrides(db, str(row[0]))
    access = build_access(
        [p for perms in roles.values() for p in perms],
        [(o["permission"], o["effect"]) for o in overrides],
        roles=sorted(roles), is_active=True)
    return access.has(feature_permission("studio"))


async def end_lost_run_as(db: Any, *, member: str | None, actor_email: str | None) -> int:
    """End the consent of each install of the bound org whose ``run_as``
    member no longer has the access. Answers the number of consents that ended.

    *db* is the session of an admin writer, before its first write or after
    its last one. *member* names the one member that the write touched, or None for a
    write that touches each holder of a role. *actor_email* is the admin, or the
    ``operator``. Each end writes one ``app_audit`` row in the transaction."""
    from gateway.package_host import store as host_store
    from gateway.routes.admin.members import run_as_purger
    from gateway.routes.crm.access import my_groups

    held = await host_store.consented_runs(db, member=member)
    if not held:
        return 0
    studio: dict[str, bool] = {}
    groups: dict[str, set[str]] = {}
    lost = []
    for one in held:
        who = str(one.was)
        if who not in studio:
            studio[who] = await holds_studio(db, who)
            groups[who] = await my_groups(db, who) if studio[who] else set()
        seen = one.scope_kind == "org" or one.scope_subject in groups[who]
        if not (studio[who] and seen):
            lost.append(one)
    await host_store.end_run_as_consents(db, [one.install_id for one in lost])
    by = run_as_purger(actor_email)
    for one in lost:
        await _record_consent_end(db, one, by)
    return len(lost)


async def _record_consent_end(db: Any, one: Any, by: str) -> None:
    """The ``app_audit`` row of one consent that ended with the access."""
    from gateway.routes.apps._common import record_app_audit_in

    await record_app_audit_in(
        db, app_id=one.app_id, user_email=by, kind="action", app_version=one.version,
        detail={"op": "package.run_as_consent", "scope_kind": one.scope_kind,
                "scope": one.scope_subject, "install_id": one.install_id,
                "run_as": one.was, "consent": False, "reason": ACCESS_ENDED})


async def record_roles_cleared(db: Any, one: Any, by: str, reason: str = SUBJECT_REMOVED) -> None:
    """The ``app_audit`` row of one map that lost a subject (SHARE-1d), with the
    shape of the roles route. It holds counts, and never the subject or the
    address of a private scope. A map that did not change writes no row."""
    from gateway.routes.apps._common import record_app_audit_in

    if one.roles is None:
        return
    scope = "private" if one.scope_kind == "private" else one.scope_subject
    await record_app_audit_in(
        db, app_id=one.app_id, user_email=by, kind="action", app_version=one.version,
        detail={"op": "package.roles", "scope_kind": one.scope_kind, "scope": scope,
                "install_id": one.install_id, "was": one.roles_were, "roles": one.roles,
                "reason": reason})


async def end_removed_member(db: Any, *, member: str, actor_email: str | None) -> int:
    """End each run-as consent and each app role of a member that the caller
    removes (SHARE-1d). Answers the number of installs that changed.

    ⚠️ Call it BEFORE the first write of the member row, in place of the first
    :func:`end_lost_run_as`. It takes the org lock, and it changes the consent and
    the map in ONE update of each row. A second update of a row asks for the
    ``apps`` row and can deadlock with a publish (``package_host/store.py``)."""
    from gateway.package_host import store as host_store
    from gateway.routes.admin.members import run_as_purger

    gone = await host_store.end_removed_member(db, member=member)
    by = run_as_purger(actor_email)
    for one in gone:
        if one.was is not None:
            await _record_consent_end(db, one, by)
        await record_roles_cleared(db, one, by)
    return len(gone)


async def drop_app_roles(db: Any, *, subject: str, actor_email: str | None,
                         install_id: str | None = None) -> int:
    """Take *subject* out of each app role map of the bound org (SHARE-1d), or out
    of the map of *install_id*. Answers the number of installs that changed.

    A group delete and an unshare call it in their transaction. It never touches
    a consent, so a member removal calls :func:`end_removed_member`."""
    from gateway.package_host import store as host_store
    from gateway.routes.admin.members import run_as_purger

    gone = await host_store.clear_role_subject(db, subject, install_id=install_id)
    for one in gone:
        await record_roles_cleared(db, one, run_as_purger(actor_email))
    return len(gone)
