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

**The roles in an app (WS-STU SHARE-1d).** :func:`drop_app_roles` is a second
helper, and not a part of the first one. Only a writer that removes a member or
a group calls it. A suspend, a role edit and a group change keep the map.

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
    from gateway.routes.apps._common import record_app_audit_in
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
        await record_app_audit_in(
            db, app_id=one.app_id, user_email=by, kind="action", app_version=one.version,
            detail={"op": "package.run_as_consent", "scope_kind": one.scope_kind,
                    "scope": one.scope_subject, "install_id": one.install_id,
                    "run_as": one.was, "consent": False, "reason": ACCESS_ENDED})
    return len(lost)


async def drop_app_roles(db: Any, *, subject: str, actor_email: str | None) -> int:
    """Take *subject* out of each app role map of the bound org (SHARE-1d).
    Answers the number of installs that changed.

    *db* is the session of a writer that removes a member (*subject* is the
    address) or a group (``group:<slug>``). ⚠️ A writer of a member row calls
    :func:`end_lost_run_as` or the purge clear before that write, so the org
    lock comes ahead of the member row. Each changed install gets one
    ``app_audit`` row in the transaction, with the shape of the roles route. It
    holds counts, and never the subject or the address of a private scope."""
    from gateway.package_host import store as host_store
    from gateway.routes.admin.members import run_as_purger
    from gateway.routes.apps._common import record_app_audit_in

    cleared = await host_store.clear_role_subject(db, subject)
    by = run_as_purger(actor_email)
    for one in cleared:
        scope = "private" if one.scope_kind == "private" else one.scope_subject
        await record_app_audit_in(
            db, app_id=one.app_id, user_email=by, kind="action", app_version=one.version,
            detail={"op": "package.roles", "scope_kind": one.scope_kind, "scope": scope,
                    "install_id": one.install_id, "was": one.was, "roles": one.roles,
                    "reason": SUBJECT_REMOVED})
    return len(cleared)
