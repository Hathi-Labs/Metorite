"""The one writer of installs and their claims (WS-PKG PKG-5b part 1).

Spec: ``project-docs/specs/package_host.md`` §4 (the claim rules), §5.1 (the
two tables and their five decisions) and the PKG-5b row of §10. Migration:
the file that creates ``package_install`` (324 at merge).
``tests/unit/test_package_host_store_r8.py`` runs this SQL on a real Postgres,
and ``tests/unit/test_package_host_store.py`` holds the checks with no
database.

**The one writer.** :func:`install` holds the only ``INSERT INTO
package_install`` and the only ``INSERT INTO package_contribution`` of
``apps/`` and ``packages/``. Every UPDATE and DELETE of the two tables is in
this module too. The disposal of §5.3 (PKG-9) holds the moves of ``state``
and the delete of an install: :func:`remove_install`, :func:`pause_install`
and :func:`resume_install`. :func:`set_version` (PKG-8a) holds the UPDATE of
``version`` and the DELETE of the claims of one install. The lifetime of
§6.2 (PKG-10a) holds the other UPDATE statements of the lifetime:
:func:`keep_install`, :func:`restore_install` and :func:`expire_due`. The
promotion of §6.2 (PKG-11a) holds the UPDATE of the scope:
:func:`promote_to_group`. :func:`set_run_as` (WS-STU B6a) holds the UPDATE of the three ``run_as``
columns, and :func:`set_run_as_consent` (B6c-2) the UPDATE of the consent
alone. :func:`set_role_map` (SHARE-1a) holds the UPDATE of ``role_map``. The hermetic suite scans ``apps/`` and
``packages/`` for a write outside this module. The member purge deletes rows,
and that stays legal.

**The promotion.** :func:`promote_to_group` takes the org lock, then reads
the install with the row lock (:func:`locked_install`). It moves only a
private install that is active, not a draft, and kept (``ends_at`` null).
The owner and each person who holds a share must be active members of the
group (PKG-Q9). A grantee who is not active does not count. The claims of
§4 are checked again for the group scope. One UPDATE changes the scope and
keeps the id, the version, ``installed_by``, ``created_at`` and the claim
rows. ``promotion.share_with_people`` takes the same locks, so a share cannot
race the group check.

**The promotion deletes the share rows.** In the same transaction, the
promotion deletes each row of ``app_grants`` that ``sharing.SHARE_ROW``
counts for the install (:data:`_UNSHARE_SQL`). Without it, a new private
install of the app by the owner shows to each old grantee, because the share
key is the app and the person. The DELETE never touches a consent row or a
row of another sharer, because test 3 of ``SHARE_ROW`` refuses both. The
DELETE is in this module, and not in ``promotion.py``, on purpose. A thin
wrapper in ``promotion.py`` would leave this function able to promote with
no DELETE. Here one function holds the org lock, the checks and both writes.
``promotion.py`` keeps the only INSERT of ``app_grants`` for a Studio
package. ``routes/apps/grants.py`` also inserts, for App Workshop apps
(fence: ``tests/unit/test_package_promotion.py``).

**A removal deletes the share rows too.** :func:`remove_install` runs the
same DELETE (:data:`_UNSHARE_SQL`) for a private install, under the same org
lock and in the same transaction, before the DELETE of the install. So no
exit of a private install leaves a share row behind. One SQL constant serves
both functions.

**The member of a run with no viewer (WS-STU B6a, ``ai_studio.md`` B6a).**
:func:`set_run_as` writes ``run_as``, ``run_as_set_by`` and
``run_as_set_at`` of one install under the org lock, and answers the old
``run_as``. :func:`read_run_as` reads them with no lock. NULL means no run
with no viewer. :func:`run_as_member` is the one shape check of the address:
a lower-case address, with no ``system:`` or ``group:`` prefix, as the CHECK
``package_install_run_as_member`` holds. The store does not check that the
member may run the app. The route ``PUT /studio/packages/{id}/install/run-as``
and ``routes/studio/invoke.run_as_read`` own that check.

**A purge clears the leaver (WS-STU B6b).** :func:`clear_run_as_of` finds
each install of the bound org whose ``run_as`` or ``role_map`` names one
address, and clears both in one UPDATE. The member purge of
``routes/admin/members.py`` calls it in its own transaction. A clear may
stamp a ``system:`` actor, because the operator door purges with no member.

**The consent of the member (WS-STU B6c-2, D248.3).** :func:`set_run_as`
stamps ``run_as_consented_at`` with now() when the setter names self, and
sets NULL for each other write. :func:`set_run_as_consent` writes only that
column, for the named member, under the org lock. ``read_run_as`` answers
it, and the run fails closed with no consent. :func:`runs_named`
(STU-B6c-3b) lists the active installs that name one member, with the
setter and the consent, for the consent screen and the Studio needs row.

**The roles of an install (WS-STU SHARE-1a, task 6550).** :func:`set_role_map`
writes ``role_map`` of one install under the org lock, and answers the counts
of the old map. :func:`read_role_map` reads it with no lock. Each one answers
the ``map_hash`` that a save sends back as *based_on* (SHARE-1g-1).
:func:`checked_role_map` gives the map that a save would store, or its refusal, with
no lock and no write (SHARE-1c-3a). NULL gives no
role. A key is a role that the INSTALLED version declares, or the reserved
role ``+editor``. A subject passes ``normalize_grant_subject`` (D12), and a
group must exist in the bound org (``org_groups``, the group list of the grant
routes). An address must be a member of the bound org who is not removed
(SHARE-1d). A suspended member stays valid.

**A subject that goes loses its roles (WS-STU SHARE-1d).**
:func:`_take_out` takes one subject out of each ``role_map`` of the bound org.
:func:`clear_role_subject` does so for a group or for one install,
:func:`end_removed_member` for a removal, and :func:`clear_run_as_of` for a
purge.

⚠️ **One update of a row in one transaction (SHARE-1d).** Postgres checks the
foreign key to ``apps`` again when a transaction updates a row that it wrote
before. That check takes ``FOR KEY SHARE`` on the ``apps`` row AFTER the org
lock. A publish holds that row and waits for the lock, so the two deadlock. So
a writer that does not hold the ``apps`` row writes each row at most once. Fence:
the trigger of ``tests/unit/test_studio_run_as_access_r8.py``.

**The consent ends with the access (WS-STU SHARE-4).** A member who loses the
access and comes back must consent again. :func:`consented_runs` lists the
installs with a consent, and :func:`end_run_as_consents` clears the stamp. The
name in ``run_as`` stays. ``routes/admin/_run_as.end_lost_run_as`` decides who
lost the access, and each admin writer of access calls it in its transaction.

**The disposal.** Each of the three takes the org lock of :func:`install`
and its two guards, and finds the install in the bound org only. An id of
another org is :class:`InstallNotFound`, as a missing id is. A pause keeps
the claims and their keys. A move from ``archived`` is
:class:`StateRefused`. The routes of PKG-8, PKG-12 and J3 decide who may
call each one. The first caller of :func:`remove_install` is the uninstall
route of PKG-8e. It finds the install with :func:`install_at_scope`, which
takes the org lock first.

**The lifetime (§6.2, PKG-10a).** The four lifetime functions take the same
org lock and the same guards. :func:`keep_install` clears ``ends_at``.
:func:`restore_install` makes an archived install active again, until 30
days after ``archived_at``. :func:`expire_due` archives each due install,
then deletes each install that was archived 30 days before. A paused
install never expires (PKG-Q8). :func:`notice_times` gives the times of the
two bell notes and sends nothing. The Keep and Restore routes of PKG-10d
(``routes/studio/packages.py``) call the first two on the private install
of the owner, which :func:`private_install_id` finds. The loop of PKG-10b
calls :func:`expire_due`.

**Tenancy (R5).** :func:`install` takes a session that the caller opened with
``tenant_session(org)``. It opens no session and commits nothing. No function
takes an org. An INSERT writes no ``organization_id``, because the column
DEFAULT reads the bound tenant. Each read names the bound org beside RLS.

**The member.** ``installed_by`` is the address of the session member. The
caller takes it from the authenticated ``UserContext``, never from request
input (contract R11). The store folds it to lower case.

**What the store checks, and what it does not.** The store checks only that
the app is a row of ``apps`` in the bound org (RLS), that it is a Studio
package (``format = 'manifest'``), and that it is not archived. It reads that
row and never writes ``apps``, because ``studio/packages_store.py`` owns it.
⚠️ The store does not check that the member may use the app, or may install
at the scope. The install routes own that check: PKG-8 for Studio apps and
PKG-12 for apps made in chat.

**The scope (D12).** ``scope_subject`` goes through
:func:`acb_auth.permissions.normalize_grant_subject`. The store takes the
kind from the NORMALISED value: ``org``, a ``group:`` prefix, or else an
address. A ``scope_kind`` that does not agree raises :class:`ScopeRefused`.
So ``GROUP:x@y.test``, asked for as private, never reaches the CHECK
``package_install_scope_subject``, where it would be a 500. A private
install belongs to ``installed_by``, and only a private install runs the
working draft (``version`` None).

**The claims (§4).** A claim on ``triggers`` or ``slot`` never conflicts.
Two claims of installs of the SAME app never conflict either, at any scope.
The resolve of part 2 shows one of them (§5.2). Each other claim conflicts
with a key that a system package holds
(:func:`acb_common.app_manifests.shell_manifest.load_contributes`), and with
an existing claim of the same point and key whose scope overlaps:

* a new ``org`` claim overlaps the org claims and the group claims;
* a new ``group:g`` claim overlaps the org claims and the claims of group g;
* a new private claim of u overlaps the org claims, the private claims of u,
  and the claims of each group of u.

⚠️ **The org wins (PKG-Q6, owner, 2026-11-07, task 1246).** A private claim
never blocks an org or a group install. The org or group install goes in,
and the resolve shows its claim in place of the private claim of each
viewer (§5.2: org, then group, then private). The member still reaches the
private app from the Studio library. A private claim stays refused when an
org claim or a claim of a group of its member holds the key. So the
relation is one-sided on purpose. Each existing claim counts, also one of a
paused or archived install, until the disposal of PKG-9 deletes it. A
conflict raises :class:`ClaimTaken` with the point, the key and the holder.
⚠️ A route sends only :meth:`InstallError.detail_for` of the session member,
because the holder can be the private install of another member.

**The groups.** A member of a group is an ACTIVE member. That is the rule of
the one group query, ``routes/projects/core._MY_GROUPS_SQL``. The store
reuses that query, and adds the bound org. With
``MEMBER_RETURN_MIRROR_ENABLED`` off, the remove route keeps the rows of
``org_group_member`` of a removed member (``remove_member_rows`` of
``routes/admin/members.py``). So the store counts that member in no group,
as each other reader does.

**One lock for each org.** The first statement after the read of the bound
org takes ``pg_advisory_xact_lock`` on ``package_install:<org>``. Each read
that decides the write runs after it, so two installs of one org run one at
a time. Two claims of one key then give one winner and one
:class:`ClaimTaken`. The lock ends with the caller's transaction.

⚠️ **The lock order (PKG-8a).** The first caller is the Studio publish. It
holds the row of the app in ``apps`` ``FOR UPDATE``, then the org lock of
``objects_store``, and only then calls :func:`set_version` or
:func:`install`. The INSERT of an install checks its FK, and that check
waits for a ``FOR UPDATE`` on the ``apps`` row. So a second caller that does
not hold the row must lock it (``FOR KEY SHARE``) before it calls here.
Else it can hold this lock and wait for the row while a publish holds the
row and waits for this lock. The second caller is the install route of
PKG-8b: it calls ``studio/packages_store.lock_for_install`` first. Fence:
``tests/unit/test_studio_package_install_r8.py`` (the install waits for the
row and does not hold this lock).

**Who may install (PKG-8b).** The store does not decide it. The route reads
``studio:publish`` for an org and for a group install (D180.3), and asks
:func:`group_exists` for a group install (§6.1).

**A new version (PKG-8a).** :func:`set_version` moves an install to a new
version and replaces its claims. It takes the org lock through
:func:`_lock_org`, as each writer does. It writes the new claims with the
INSERT of :func:`install`. ⚠️ It does not run ``_APP_SQL``, because a caller
holds the ``apps`` row of a live package: the publish ``FOR UPDATE``, and
the install route of PKG-8b ``FOR KEY SHARE``.

⚠️ **A kept key stays its own (PKG-8b fix round 1).** :func:`set_version`
checks the overlap of §4 only for a claim whose point and key the install
did not hold before the move. Under PKG-Q6 an org or a group install can
take the key of a private install. That private install must still move,
or its owner could not publish again. Its kept claim stays, and the resolve
shows the wider claim in its place (§5.2). A NEW key meets the full overlap.
Fence: the kept-key cases of ``tests/unit/test_package_host_store_r8.py``.

**READ COMMITTED.** The conflict reads rely on READ COMMITTED, so the
snapshot of each read comes after the lock. Under REPEATABLE READ a second
install would miss the first one's commit. So the store reads the level with
the bound org, and it refuses another level with :class:`RuntimeError`
before it takes the lock.

**Before the database.** Each check of the arguments runs before the first
statement: the address, the scope, the version, the end date, and each
claim. So no value reaches a statement that a CHECK or a column refuses. A
payload is at most :data:`MAX_PAYLOAD_BYTES` bytes of jsonb text, as the
CHECK ``package_contribution_payload_size`` counts them. The value check of
a payload is :func:`gateway.studio.packages_store.first_bad_value`, the one
copy. The store adds only the depth cap, because no manifest check runs.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cache
from typing import Any

from acb_auth.permissions import normalize_grant_subject
from acb_common.app_manifests.shell_manifest import SystemContribution, load_contributes
from acb_common.db import TenantUnbound
from acb_common.studio_access import EDITOR
from acb_common.studio_fields import NAME_PATTERN
from acb_common.studio_manifest import CONTRIBUTION_POINTS
from sqlalchemy import text

from gateway.package_host.sharing import SHARE_ROW
from gateway.routes.projects.core import _MY_GROUPS_SQL, _ORG_GROUPS_SQL, org_groups
from gateway.studio.packages_store import first_bad_value

#: The points where many claims of one key are allowed (§4). PKG-14 adds the
#: limit that a host declares for a slot.
MANY_CLAIMS: frozenset[str] = frozenset({"triggers", "slot"})
#: The bound of the CHECK ``package_contribution_payload_size``, in bytes.
MAX_PAYLOAD_BYTES = 65536
#: The deepest payload. Postgres and ``json.dumps`` both stop at some depth.
MAX_PAYLOAD_DEPTH = 64
#: The longest key and scope text, in UTF-8 bytes. Each sits in a btree key,
#: and a btree refuses a key over about 2700 bytes.
MAX_KEY_BYTES = 1024
MAX_SUBJECT_BYTES = 320
#: The isolation level that the conflict reads need (see the docstring).
ISOLATION = "read committed"
#: The range of an ``int`` column.
_INT4_MAX = 2**31 - 1

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The bound org, as the canonical text of its uuid, and the isolation level
#: of the transaction. The org is NULL when no tenant is bound.
_ORG_SQL = f"SELECT CAST({_BOUND_ORG} AS text), current_setting('transaction_isolation')"

#: One install at a time for each org, until the transaction ends. The idiom
#: of ``connections/github.py`` and ``routes/crm/convert_mapping.py``.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"

#: The app is a Studio package of the bound org, and it is not archived.
_APP_SQL = (
    "SELECT 1 FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:app AS uuid) "
    "AND format = 'manifest' AND status <> 'archived'"
)

#: One app has one install at each scope (``package_install_scope_key``).
_SCOPE_TAKEN_SQL = (
    "SELECT 1 FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:app AS uuid) "
    "AND scope_kind = :kind AND scope_subject = :subject"
)

if _MY_GROUPS_SQL.count(":email") != 1:  # pragma: no cover — a guard
    raise RuntimeError(
        "routes/projects/core._MY_GROUPS_SQL changed shape. It must bind the "
        "member's email once as :email."
    )


def _groups_of(member: str) -> str:
    """The ``group:<slug>`` subjects of the ACTIVE member *member*.

    *member* is an SQL expression of a lower-case address. The body is the
    one group query, ``routes/projects/core._MY_GROUPS_SQL``, so the store
    keeps no copy of its rule (``au.status = 'active'``). The store adds the
    bound org beside RLS. ``_clean_slug`` of ``routes/admin/groups.py``, the
    one writer of a slug, writes it in lower case. So a subject of the query
    matches a normalised scope.
    """
    body = _MY_GROUPS_SQL.replace(":email", member).strip()
    return f"{body} AND g.organization_id = {_BOUND_ORG}"


#: The groups of the member of the new install (``:subject``).
_GROUPS_OF_MEMBER = _groups_of(":subject")

#: The existing installs whose scope overlaps a new install of each kind (§4).
#: ⚠️ PKG-Q6 (the org wins): the org and the group rows never name a private
#: install, so a private claim never blocks them. The private row still names
#: the org and the group claims, so a private claim cannot take their key.
OVERLAP: dict[str, str] = {
    "org": "i.scope_kind <> 'private'",
    "group": (
        "(i.scope_kind = 'org'"
        " OR (i.scope_kind = 'group' AND i.scope_subject = :subject))"
    ),
    "private": (
        "(i.scope_kind = 'org'"
        " OR (i.scope_kind = 'private' AND i.scope_subject = :subject)"
        f" OR (i.scope_kind = 'group' AND i.scope_subject IN ({_GROUPS_OF_MEMBER})))"
    ),
}

#: A claim of an install of the same app is never a conflict, at any scope.
SAME_APP_EXEMPT = "i.app_id <> CAST(:app AS uuid)"

#: The first existing claim, in the order of the request, that a new claim of
#: the scope conflicts with. ``{overlap}`` is one value of :data:`OVERLAP`.
_HELD_SQL = (
    "SELECT c.point, c.key, CAST(i.id AS text), CAST(i.app_id AS text),"
    " i.scope_kind, i.scope_subject"
    " FROM unnest(CAST(:points AS text[]), CAST(:keys AS text[]))"
    " WITH ORDINALITY AS w (point, key, ord)"
    " JOIN package_contribution AS c ON c.point = w.point AND c.key = w.key"
    " JOIN package_install AS i"
    " ON i.organization_id = c.organization_id AND i.id = c.install_id"
    f" WHERE c.organization_id = {_BOUND_ORG} AND {SAME_APP_EXEMPT} AND {{overlap}}"
    " ORDER BY w.ord, i.created_at, i.id LIMIT 1"
)

_INSERT_INSTALL_SQL = (
    "INSERT INTO package_install (app_id, version, scope_kind, scope_subject, "
    "installed_by, ends_at) VALUES (CAST(:app AS uuid), :version, :kind, :subject, "
    ":by, :ends_at) RETURNING CAST(id AS text)"
)

_INSERT_CONTRIBUTION_SQL = (
    "INSERT INTO package_contribution (install_id, point, key, payload, position) "
    "VALUES (CAST(:install AS uuid), :point, :key, CAST(:payload AS jsonb), :position)"
)

#: The removal of one install of the bound org (§5.3, PKG-9). The FK of
#: ``package_contribution`` is ``ON DELETE CASCADE``, so its claims go too.
_DELETE_INSTALL_SQL = (
    "DELETE FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) RETURNING 1"
)

#: The state of one install of the bound org, with the row lock.
_STATE_SQL = (
    "SELECT state FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) FOR UPDATE"
)

#: One state move of one install of the bound org. ``:was`` is the state
#: that the read under the lock found.
_SET_STATE_SQL = (
    "UPDATE package_install SET state = :to, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) AND state = :was"
)

#: One install of the bound org, with the row lock (PKG-11a). The promotion,
#: ``promotion.share_with_people`` and the removal read it after the org lock.
_INSTALL_FOR_UPDATE_SQL = (
    "SELECT CAST(app_id AS text), version, scope_kind, scope_subject, installed_by, "
    "ends_at, state FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) FOR UPDATE"
)

#: The claims of one install of the bound org, in a fixed order.
_CLAIMS_OF_SQL = (
    "SELECT point, key, payload, position FROM package_contribution "
    f"WHERE organization_id = {_BOUND_ORG} AND install_id = CAST(:install AS uuid) "
    "ORDER BY point, key"
)

#: A row when the active member ``:by`` is in the group ``:subject``.
_MEMBER_IN_GROUP_SQL = f"SELECT 1 WHERE :subject IN ({_groups_of(':by')})"

#: The first share of the private install ``:install`` (the three tests of
#: ``sharing.SHARE_ROW``) whose grantee is an ACTIVE member of the org and
#: not a member of the group ``:subject``. The rule of PKG-Q9: nobody loses
#: the app in silence. A grantee who is suspended or removed does not block,
#: because the promotion deletes the share row (:data:`_UNSHARE_SQL`) and 11a
#: has no route to remove a share.
#: The grantees go through a CTE, because the group query names its own
#: ``g`` (``org_group``), which would hide the ``g`` of ``SHARE_ROW``.
_GRANTEE_OUTSIDE_SQL = (
    "WITH shared AS (SELECT lower(g.subject) AS who"
    " FROM package_install JOIN app_grants AS g"
    f" ON g.organization_id = {_BOUND_ORG} AND {SHARE_ROW}"
    " JOIN app_user AS u"
    f" ON u.organization_id = {_BOUND_ORG} AND lower(u.email) = lower(g.subject)"
    " AND u.status = 'active'"
    f" WHERE package_install.organization_id = {_BOUND_ORG}"
    " AND package_install.id = CAST(:install AS uuid))"
    f" SELECT 1 FROM shared WHERE :subject NOT IN ({_groups_of('shared.who')}) LIMIT 1"
)

#: The promotion of one private install of the bound org to a group. It
#: keeps the id, the version, ``installed_by``, ``created_at`` and the
#: claims. The guards repeat what the read under the locks found. SHARE-1d: the
#: role map goes, because ``org`` in it meant the few people of the share.
_PROMOTE_SQL = (
    "UPDATE package_install SET scope_kind = 'group', scope_subject = :subject, "
    "role_map = NULL, "
    "updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) "
    "AND scope_kind = 'private' AND state = 'active' AND version IS NOT NULL "
    "AND ends_at IS NULL"
)

#: The share rows of one install of the bound org: exactly the rows that the
#: three tests of ``sharing.SHARE_ROW`` count. A consent row and a row of
#: another sharer fail test 3, so they stay. The promotion and the removal of
#: a private install run it.
_UNSHARE_SQL = (
    "DELETE FROM app_grants AS g USING package_install "
    f"WHERE g.organization_id = {_BOUND_ORG} "
    f"AND package_install.organization_id = {_BOUND_ORG} "
    f"AND package_install.id = CAST(:install AS uuid) AND {SHARE_ROW}"
)

# ── The lifetime SQL (§6.2, PKG-10a) ────────────────────────────────────────

#: The end date of an app made in chat, after its first publish (§6.2 step 1,
#: PKG-Q2). The publish route of PKG-12 adds it to now.
CHAT_ENDS = timedelta(days=30)
#: The time that the owner has to restore an archived install (§6.2).
RESTORE_DAYS = timedelta(days=30)
#: The end date of a restored install, after the restore (PKG-Q7 default).
RESTORED_ENDS = timedelta(days=30)
#: The first bell note comes this long before ``ends_at`` (PKG-10c).
NOTICE_BEFORE_END = timedelta(days=3)
#: The second bell note comes this long after ``archived_at`` (PKG-10c).
NOTICE_AFTER_ARCHIVE = RESTORE_DAYS - NOTICE_BEFORE_END
#: The most rows that one step of :func:`expire_due` moves in one call.
EXPIRE_LIMIT = 500

#: The lifetime of one install of the bound org, with the row lock.
_LIFE_SQL = (
    "SELECT state, ends_at, archived_at, CAST(app_id AS text) FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) FOR UPDATE"
)

#: A keep of one install that is not archived. The read under the lock
#: found ``ends_at`` set.
_KEEP_SQL = (
    "UPDATE package_install SET ends_at = NULL, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) "
    "AND state IN ('active', 'paused')"
)

#: A restore of one archived install. One statement sets ``state`` and
#: clears ``archived_at``, because the CHECK ``package_install_archived_at``
#: reads both.
_RESTORE_SQL = (
    "UPDATE package_install SET state = 'active', archived_at = NULL, "
    "ends_at = :ends, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) "
    "AND state = 'archived'"
)

#: The active installs of the bound org whose end date is at or before
#: ``:now``, oldest first. A paused install is not due (PKG-Q8).
_DUE_SQL = (
    "SELECT CAST(id AS text) FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND state = 'active' "
    "AND ends_at IS NOT NULL AND ends_at <= :now "
    "ORDER BY ends_at, id LIMIT :limit FOR UPDATE"
)

#: The archive of one due install. The guard repeats the rule of
#: :data:`_DUE_SQL`, so the statement never archives a row that changed.
_ARCHIVE_SQL = (
    "UPDATE package_install SET state = 'archived', archived_at = :now, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) "
    "AND state = 'active' AND ends_at <= :now RETURNING 1"
)

#: The archived installs of the bound org whose restore time has ended,
#: oldest first.
_SPENT_SQL = (
    "SELECT CAST(id AS text) FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND state = 'archived' "
    "AND archived_at <= :cutoff "
    "ORDER BY archived_at, id LIMIT :limit FOR UPDATE"
)


# ── The types ───────────────────────────────────────────────────────────────


class InstallError(ValueError):
    """An install that the store refuses. Nothing is written.

    ``code`` names the refusal. ``status`` is the HTTP status that a route
    answers for it. No message names an address of another member.

    ⚠️ A route answers with :meth:`detail_for` of the session member, and with
    nothing else. It never sends an attribute of the error, such as
    ``ClaimTaken.holder``. That attribute can name the address and the app of
    the private install of another member.
    """

    status = 422

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

    def detail_for(self, viewer: str) -> dict[str, Any]:
        """The body of the refusal that the member *viewer* may see."""
        return {"code": self.code, "message": str(self)}


class ScopeRefused(InstallError):
    """The scope does not agree with the request or the member (422)."""


class ContributionRefused(InstallError):
    """A claim that a column or a CHECK of ``package_contribution`` refuses (422)."""


class AppNotInstallable(InstallError):
    """No Studio package of the bound org has the id, or it is archived (404)."""

    status = 404


class AlreadyInstalled(InstallError):
    """The app has an install at this scope already (409)."""

    status = 409


class InstallNotFound(InstallError):
    """No install of the bound org has the id (404, PKG-9).

    An install of another org gives the same answer, so a route never shows
    that the id exists.
    """

    status = 404


class StateRefused(InstallError):
    """A state move that §5.3 does not allow (409, PKG-9).

    A pause and a resume move between ``active`` and ``paused`` only. An
    ``archived`` install stays archived.
    """

    status = 409


class PromotionRefused(InstallError):
    """A promotion or a share that §6.2 does not allow (409, PKG-11a).

    The codes: ``not_private``, ``not_active``, ``draft``, ``not_kept``,
    ``owner_not_in_group`` and ``grantee_outside_group``. No message names
    the address of a grantee.
    """

    status = 409


class NotTheOwner(InstallError):
    """The actor is not the owner of the install (403). Nothing is written.

    The promotion and ``promotion.share_with_people`` raise it with the code
    ``not_owner``.
    """

    status = 403


@dataclass(frozen=True)
class Holder:
    """The holder of a key that a new claim wants.

    ``source`` is ``system``, ``org``, ``group`` or ``private``. ``package`` is
    the id of the system package, or the app id of the install.
    ``install_id`` and ``scope_subject`` are None for a system package.
    ⚠️ A route never sends this value. It sends :meth:`ClaimTaken.detail_for`.
    """

    source: str
    package: str
    install_id: str | None = None
    scope_subject: str | None = None


class ClaimTaken(InstallError):
    """A claim conflicts with a key that another holder has (409, §4).

    ``holder`` is the whole holder, for the store and its tests. A route
    sends :meth:`detail_for`, which hides the private install of another
    member. The message never names the app of a private install.
    """

    status = 409

    def __init__(self, point: str, key: str, holder: Holder) -> None:
        taker = ("a private install" if holder.source == "private"
                 else f"the {holder.source} package {holder.package}")
        super().__init__("claim_taken", f"The {point} key {key!r} is taken by {taker}.")
        self.point = point
        self.key = key
        self.holder = holder

    def holder_for(self, viewer: str) -> dict[str, str | None]:
        """The holder as the member *viewer* may see it.

        The private install of another member shows as ``{"source":
        "private"}`` only, with no address, no app id and no install id.
        ``get_app_or_404`` hides a private app behind a 404 for the same
        reason. The private install of *viewer*, and each other holder, shows
        whole.
        """
        h = self.holder
        me = viewer.strip().lower() if isinstance(viewer, str) else ""
        if h.source == "private" and (not me or h.scope_subject != me):
            return {"source": "private"}
        return {"source": h.source, "package": h.package, "install_id": h.install_id,
                "scope_subject": h.scope_subject}

    def detail_for(self, viewer: str) -> dict[str, Any]:
        """The body of the 409 for *viewer*: the point, the key and the holder."""
        return {**super().detail_for(viewer), "point": self.point, "key": self.key,
                "holder": self.holder_for(viewer)}


@dataclass(frozen=True)
class Contribution:
    """One claim of an install at one point (§4).

    ``key`` is the key that the conflict rule of the point names: an href, a
    job id, a card key. ``payload`` is the rest of the entry.
    """

    point: str
    key: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    position: int = 0


@dataclass(frozen=True)
class Install:
    """One install that :func:`install` wrote."""

    id: str
    app_id: str
    version: int | None
    scope_kind: str
    scope_subject: str
    installed_by: str
    ends_at: datetime | None
    contributions: tuple[Contribution, ...]


# ── The checks with no database ─────────────────────────────────────────────


def _plain(value: object, *, limit: int) -> bool:
    """True for text that a ``text`` column and a btree key take."""
    if not isinstance(value, str) or not value or "\x00" in value:
        return False
    try:
        return len(value.encode("utf-8")) <= limit
    except UnicodeEncodeError:
        return False


def _member(installed_by: object) -> str:
    """The session member as the store writes ``installed_by``."""
    refused = ScopeRefused("bad_member", "installed_by must be the address of the session member.")
    if not _plain(installed_by, limit=MAX_SUBJECT_BYTES):
        raise refused
    try:
        member = normalize_grant_subject(str(installed_by))
    except ValueError as exc:
        raise refused from exc
    if member == "org" or member.startswith("group:"):
        raise refused
    return member


def _kind_of(subject: str) -> str:
    """The kind of a NORMALISED D12 subject."""
    if subject == "org":
        return "org"
    if subject.startswith("group:"):
        return "group"
    return "private"


def _scope(scope_subject: object, scope_kind: object, member: str,
           version: int | None) -> tuple[str, str]:
    """The kind and the subject of the install, or :class:`ScopeRefused`."""
    if not _plain(scope_subject, limit=MAX_SUBJECT_BYTES):
        raise ScopeRefused("bad_scope", "The scope must be org, group:<slug> or an address.")
    try:
        subject = normalize_grant_subject(str(scope_subject))
    except ValueError as exc:
        raise ScopeRefused(
            "bad_scope", "The scope must be org, group:<slug> or an address.") from exc
    kind = _kind_of(subject)
    if scope_kind != kind:
        raise ScopeRefused(
            "scope_kind_mismatch",
            f"The scope {subject!r} is a {kind} scope. Ask for the {kind} kind.")
    if kind == "private" and subject != member:
        raise ScopeRefused(
            "private_not_owner", "A private install belongs to the member who installs it.")
    if version is None and kind != "private":
        raise ScopeRefused("draft_not_private", "Only a private install may run the draft.")
    return kind, subject


def _version(version: object) -> int | None:
    if version is None:
        return None
    if isinstance(version, bool) or not isinstance(version, int) or not 1 <= version <= _INT4_MAX:
        raise InstallError("bad_version", "The version must be a whole number from 1, or None.")
    return version


def _app_id(app_id: object) -> str:
    try:
        return str(uuid.UUID(str(app_id)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InstallError("bad_app_id", "The app id must be a UUID.") from exc


def _install_id(install_id: object) -> str:
    try:
        return str(uuid.UUID(str(install_id)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InstallError("bad_install_id", "The install id must be a UUID.") from exc


def _ends_at(ends_at: object) -> datetime | None:
    if ends_at is None:
        return None
    if not isinstance(ends_at, datetime) or ends_at.tzinfo is None:
        raise InstallError("bad_ends_at", "The end date must be a datetime with a time zone.")
    return ends_at


def _now(now: object) -> datetime:
    """The time of a lifetime call. A time with no zone is refused, because
    Postgres would read it in the zone of the session."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise InstallError("bad_now", "The time must be a datetime with a time zone.")
    return now


def _limit(limit: object) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= _INT4_MAX:
        raise InstallError("bad_limit", "The limit must be a whole number from 1.")
    return limit


def _too_deep(payload: object) -> bool:
    """True when *payload* nests deeper than :data:`MAX_PAYLOAD_DEPTH`.

    Iterative, so a deep payload never meets the recursion limit. The value
    check (:func:`first_bad_value`) has no depth cap of its own.
    """
    stack: list[tuple[object, int]] = [(payload, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_PAYLOAD_DEPTH:
            return True
        if isinstance(node, Mapping):
            stack.extend((v, depth + 1) for v in node.values())
        elif isinstance(node, list | tuple):
            stack.extend((v, depth + 1) for v in node)
    return False


def _payload_text(payload: object) -> str:
    """The JSON text of a payload, with the length of its jsonb text.

    The separators are those of the jsonb text form. With the checks of
    :func:`first_bad_value`, the byte count is the count of the CHECK.
    """
    if not isinstance(payload, Mapping):
        raise ContributionRefused("bad_payload", "The payload must be a JSON object.")
    if _too_deep(payload):
        raise ContributionRefused(
            "bad_payload", f"The payload is deeper than {MAX_PAYLOAD_DEPTH} levels.")
    doc = dict(payload)
    bad = first_bad_value(doc)
    if bad is not None:
        raise ContributionRefused("bad_payload", bad.message)
    try:
        encoded = json.dumps(doc, ensure_ascii=False, allow_nan=False)
        size = len(encoded.encode("utf-8"))
    except (TypeError, ValueError, RecursionError) as exc:
        # UnicodeEncodeError (a lone surrogate) is a ValueError.
        raise ContributionRefused("bad_payload", "The payload must be plain JSON.") from exc
    if size > MAX_PAYLOAD_BYTES:
        raise ContributionRefused(
            "payload_too_large", f"The payload is larger than {MAX_PAYLOAD_BYTES} bytes.")
    return encoded


def _claims(contributions: object) -> list[tuple[Contribution, str]]:
    """Each claim with its payload text, or :class:`ContributionRefused`."""
    if not isinstance(contributions, list | tuple):
        raise ContributionRefused("bad_contributions", "The contributions must be a list.")
    out: list[tuple[Contribution, str]] = []
    seen: set[tuple[str, str]] = set()
    for c in contributions:
        if not isinstance(c, Contribution):
            raise ContributionRefused("bad_contributions", "Each claim must be a Contribution.")
        if c.point not in CONTRIBUTION_POINTS:
            raise ContributionRefused("bad_point", "The point is not a point of the spec.")
        if not _plain(c.key, limit=MAX_KEY_BYTES):
            raise ContributionRefused(
                "bad_key", f"A key must be text of 1 to {MAX_KEY_BYTES} bytes, with no NUL.")
        pos = c.position
        if isinstance(pos, bool) or not isinstance(pos, int) or abs(pos) > _INT4_MAX:
            raise ContributionRefused("bad_position", "The position must be a whole number.")
        if (c.point, c.key) in seen:
            raise ContributionRefused("duplicate_claim", "The request claims one key twice.")
        seen.add((c.point, c.key))
        out.append((c, _payload_text(c.payload)))
    return out


@cache
def _system_keys() -> dict[tuple[str, str], SystemContribution]:
    """Each ``(point, key)`` that a system package holds. The files are fixed."""
    return {(c.point, c.key): c for entries in load_contributes().values() for c in entries}


def _check_system(claims: Sequence[Contribution]) -> None:
    """Any claim conflicts with a key that a system package holds (§4)."""
    held = _system_keys()
    for c in claims:
        if c.point in MANY_CLAIMS:
            continue
        system = held.get((c.point, c.key))
        if system is not None:
            raise ClaimTaken(c.point, c.key, Holder(source="system", package=system.package))


async def _check_held(db: Any, kind: str, subject: str, app: str,
                      claims: Sequence[Contribution]) -> None:
    """A claim conflicts with an existing claim of another app whose scope
    overlaps (§4)."""
    wanted = [c for c in claims if c.point not in MANY_CLAIMS]
    if not wanted:
        return
    row = (await db.execute(text(_HELD_SQL.format(overlap=OVERLAP[kind])), {
        "points": [c.point for c in wanted], "keys": [c.key for c in wanted],
        "subject": subject, "app": app,
    })).first()
    if row is not None:
        raise ClaimTaken(str(row[0]), str(row[1]), Holder(
            source=str(row[4]), package=str(row[3]), install_id=str(row[2]),
            scope_subject=str(row[5])))


# ── The group of an install (PKG-8b) ────────────────────────────────────────


async def group_exists(db: Any, *, group: str) -> bool:
    """True when *group* names a group of the bound org.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    *group* is a ``group:<slug>`` subject. The read is
    ``routes/projects/core.org_groups``, the group list of the grant routes,
    with the bound org. ``org_group`` has row security since migration 776. A role that bypasses
    RLS reads every company, so the org filter of that list is the wall: a group of another org answers False. A value
    that is not a group subject answers False and reads nothing. The store
    takes no lock and writes nothing here. The install route of PKG-8b calls
    it before it locks the ``apps`` row. It does not ask whether the caller
    is a member of the group: D180.3 gates a group install on
    ``studio:publish``, and a holder of it may install for any group.
    """
    if not _plain(group, limit=MAX_SUBJECT_BYTES):
        return False
    try:
        subject = normalize_grant_subject(group)
    except ValueError:
        return False
    if _kind_of(subject) != "group":
        return False
    bound = (await db.execute(text(_ORG_SQL))).first()
    org = bound[0] if bound is not None else None
    if not org:
        raise TenantUnbound("a group read needs a session bound to a tenant")
    slug = subject.removeprefix("group:")
    return any(str(g["slug"]).lower() == slug for g in await org_groups(db, org))


# ── The writer ──────────────────────────────────────────────────────────────


async def _lock_org(db: Any, act: str) -> None:
    """Read the bound org and the isolation level, then take the org lock.

    Each writer calls this first, so each write of one org runs after the
    lock. *act* names the write in the refusal.
    """
    bound = (await db.execute(text(_ORG_SQL))).first()
    org, level = (bound[0], bound[1]) if bound is not None else (None, None)
    if not org:
        raise TenantUnbound(f"{act} needs a session bound to a tenant")
    if level != ISOLATION:
        raise RuntimeError(
            f"{act} needs a {ISOLATION} transaction, and this one is {level}")
    await db.execute(text(_LOCK_SQL), {"key": f"package_install:{org}"})


async def install(
    db: Any,
    *,
    app_id: str,
    version: int | None,
    scope_subject: str,
    scope_kind: str,
    installed_by: str,
    ends_at: datetime | None,
    contributions: Sequence[Contribution],
) -> Install:
    """Install *version* of the app *app_id* at one scope, with its claims.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    *installed_by* is the address of the session member. *version* None is
    the owner's working draft. Each refusal raises an :class:`InstallError`
    and writes nothing. The caller's transaction commits the rows.
    """
    member = _member(installed_by)
    ver = _version(version)
    kind, subject = _scope(scope_subject, scope_kind, member, ver)
    app = _app_id(app_id)
    ends = _ends_at(ends_at)
    claims = _claims(contributions)
    # The lock comes first. Each read below decides the write.
    await _lock_org(db, "an install")
    if (await db.execute(text(_APP_SQL), {"app": app})).first() is None:
        raise AppNotInstallable(
            "app_not_installable", "No Studio package that is not archived has this id.")
    if (await db.execute(text(_SCOPE_TAKEN_SQL), {
            "app": app, "kind": kind, "subject": subject})).first() is not None:
        raise AlreadyInstalled("already_installed", "The app has an install at this scope.")
    wanted = [c for c, _ in claims]
    _check_system(wanted)
    await _check_held(db, kind, subject, app, wanted)
    install_id = str((await db.execute(text(_INSERT_INSTALL_SQL), {
        "app": app, "version": ver, "kind": kind, "subject": subject, "by": member,
        "ends_at": ends,
    })).scalar_one())
    if claims:
        await db.execute(text(_INSERT_CONTRIBUTION_SQL), [
            {"install": install_id, "point": c.point, "key": c.key, "payload": payload,
             "position": c.position}
            for c, payload in claims])
    return Install(
        id=install_id, app_id=app, version=ver, scope_kind=kind, scope_subject=subject,
        installed_by=member, ends_at=ends, contributions=tuple(wanted))


# ── The disposal (§5.3, PKG-9) ──────────────────────────────────────────────


async def remove_install(db: Any, *, install_id: str) -> bool:
    """Delete the install *install_id* of the bound org, with its claims.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    The FK cascade of ``package_contribution`` deletes each claim, so each
    key of the install is free when the caller's transaction commits. The
    FK cascade of ``package_field_value`` deletes each extension value of
    the install too (PKG-13). An install in any state can go. An id that no
    install of the bound org has raises :class:`InstallNotFound` and writes
    nothing. The store does not check that the member may remove the install.
    The routes own that check.
    Answers True.

    **The share rows go too (PKG-11a).** The removal takes the org lock and
    reads the install with the row lock (:func:`locked_install`). For a
    private install, it then deletes the share rows of the install
    (:data:`_UNSHARE_SQL`), before the DELETE of the install, because the
    DELETE of the share rows joins the install row. Without it, a new private
    install of the app by the owner shows to each old grantee, and the old
    rows block the share of another owner. A consent row and a row of another
    sharer stay. An org or a group install has no share rows, so the removal
    deletes no row of ``app_grants`` for it. The PKG-10 expiry job calls this
    function, so an expired install loses its share rows in the same way.

    The member purge (``routes/admin/members.py``) does not call this
    function. It deletes the rows of ``app_grants`` whose subject is the
    member, and a private install of the member only when
    ``sharing.OTHERS_SEE_THE_INSTALL`` is false. So this DELETE does not
    change a count of the purge.

    ⚠️ The store keeps no copy of what goes. A caller that must keep the
    claims or the extension values (a snapshot, MKT-7) reads them in the
    same transaction BEFORE this call. This function does not call
    ``field_values.delete_values``. That function deletes the values of one
    host record, and the cascade deletes the values of one install.
    """
    install = _install_id(install_id)
    row = await locked_install(db, install, "a removal")
    if row[2] == "private":
        await db.execute(text(_UNSHARE_SQL), {"install": install})
    if (await db.execute(text(_DELETE_INSTALL_SQL), {"install": install})).first() is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    return True


#: The install of one app at one scope in the bound org (PKG-8e). The caller
#: holds the org lock, so the row stays until the removal that follows.
_INSTALL_ROW_AT_SCOPE_SQL = (
    "SELECT CAST(id AS text), version, installed_by, ends_at FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:app AS uuid) "
    "AND scope_kind = :kind AND scope_subject = :subject"
)


#: STU-MCP S1. The org and the group installs of one app of the bound org that
#: are not at ``:v``. A publish moves the private install of the owner only.
_INSTALLS_BEHIND_SQL = (
    "SELECT scope_subject, version FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:app AS uuid) "
    "AND scope_kind IN ('org', 'group') AND state <> 'archived' "
    "AND version IS DISTINCT FROM :v ORDER BY scope_kind DESC, scope_subject"
)

#: STU-MCP S1. How many people the owner shared the private install with.
_SHARED_COUNT_SQL = (
    "SELECT count(DISTINCT lower(g.subject)) FROM package_install JOIN app_grants AS g"
    f" ON g.organization_id = {_BOUND_ORG} AND {SHARE_ROW}"
    f" WHERE package_install.organization_id = {_BOUND_ORG}"
    " AND package_install.app_id = CAST(:app AS uuid)"
    " AND package_install.scope_kind = 'private' AND package_install.state <> 'archived'"
)


async def reach_of_publish(db: Any, *, app_id: str, version: int
                           ) -> tuple[list[tuple[str, int | None]], int]:
    """Who sees version *version* of *app_id* after a publish (STU-MCP S1,
    ``ai_studio.md`` §6.9): the org and the group installs that kept another
    version, each ``(subject, version)``, and the number of people who share
    the private install and so got the new version. A read: no lock. The
    caller owns the app."""
    app = _app_id(app_id)
    rows = (await db.execute(text(_INSTALLS_BEHIND_SQL), {"app": app, "v": version})).all()
    shared = (await db.execute(text(_SHARED_COUNT_SQL), {"app": app})).scalar()
    return [(str(r[0]), None if r[1] is None else int(r[1])) for r in rows], int(shared or 0)


# ── The audience of an app (WS-STU SHARE-3a-1, task 6699) ──────────────────


@dataclass(frozen=True)
class AudienceInstall:
    """One install that is not archived, as :func:`read_audience` reads it.

    ``live`` is the answer of ``resolve.INSTALL_LIVE_FROM_SQL``, the one text
    that decides which install shows. ``ended`` is the database clock against
    ``ends_at``. ``team`` is the name of the group of a group install, and
    None when the group is gone."""

    id: str
    scope_kind: str
    scope_subject: str
    version: int | None
    state: str
    ends_at: datetime | None
    created_at: datetime
    ended: bool
    live: bool
    team: str | None = None


@dataclass(frozen=True)
class AudiencePerson:
    """One person that one private install reaches: its holder (``shared``
    False), or a grantee of ``sharing.SHARE_ROW``. A holder who is not the
    owner has a repair pin, which nobody shared. A person whose status is
    ``removed`` never comes back.

    ``teams`` holds the ids of the live group installs that reach the person.
    ⚠️ For a person with ``on_page`` False it holds one of them only. That is
    enough for the KIND of the install that wins, and not for its version."""

    install_id: str
    user_id: str
    email: str
    name: str | None
    status: str
    shared: bool
    on_page: bool = False
    teams: tuple[str, ...] = ()


@dataclass(frozen=True)
class AudienceRows:
    """What one statement read of the audience of one app."""

    live_version: int | None
    paused: bool
    installs: tuple[AudienceInstall, ...] = ()
    people: tuple[AudiencePerson, ...] = ()

    def page_emails(self) -> frozenset[str]:
        """The addresses of the people of this page, at most
        :data:`AUDIENCE_PAGE`."""
        return frozenset(p.email for p in self.people if p.on_page)


class AudienceCursorUnknown(ValueError):
    """The ``after`` of :func:`read_audience` names no member of the bound org."""


#: The most people of one page of the audience.
AUDIENCE_PAGE = 50


def _group_members_sql(ids: str = "") -> str:
    """Each ACTIVE member of each group of the bound org, as ``subject`` and
    ``user_id``. It is ``core._MY_GROUPS_SQL`` with the member in the answer
    and not in the filter, so the store keeps no copy of its rule.

    *ids* is an SQL query of member ids of the bound org, for the groups of these
    members alone. An array of them takes the index on the member of a team, also
    with ``enable_nestloop`` off, so 500,000 memberships cost no scan."""
    one, subject = "lower(au.email) = :email AND ", "AS subject"
    if _MY_GROUPS_SQL.count(one) != 1 or _MY_GROUPS_SQL.count(subject) != 1:
        raise RuntimeError("routes/projects/core._MY_GROUPS_SQL changed shape. It must hold "
                           f"{one!r} and {subject!r} once.")
    body = _MY_GROUPS_SQL.replace(one, "").replace(subject, f"{subject}, au.id AS user_id")
    mine = f" AND m.user_id = ANY(ARRAY({ids}))" if ids else ""
    return f"{body.strip()} AND g.organization_id = {_BOUND_ORG}{mine}"


#: The plan of :func:`_audience_sql`, for this transaction only. A new org has
#: no table statistics. The planner then guesses one member for each team, and
#: it scans each membership of the org again for each team. One hash pass has
#: the same cost with and without statistics.
#:
#: ⚠️ Never set ``jit`` here. asyncpg turns it off for the SESSION when it meets
#: a new type, and it restores only a value that was on. After a local ``off``
#: the pooled connection keeps ``off`` for each later request.
_AUDIENCE_PLAN_SQL = "SELECT set_config('enable_nestloop', 'off', true)"

#: The end of :data:`_AUDIENCE_PLAN_SQL`, for a caller that runs more statements
#: in the transaction. A later statement that needs a nested loop has the price
#: 1e10 without it, and Postgres then compiles it for 0.1 s (SHARE-3a-3a).
AUDIENCE_PLAN_END_SQL = "SET LOCAL enable_nestloop TO DEFAULT"


def _groups_of_org_sql() -> str:
    """The ``slug`` and the ``display_name`` of each group of the bound org. It
    is ``core._ORG_GROUPS_SQL``, the statement of :func:`group_exists`."""
    org = "CAST(:org AS uuid)"
    if _ORG_GROUPS_SQL.count(org) != 1:
        raise RuntimeError("routes/projects/core._ORG_GROUPS_SQL changed shape. It must bind "
                           f"the org once as {org!r}.")
    return _ORG_GROUPS_SQL.replace(org, _BOUND_ORG)


@cache
def _audience_sql(named: bool = False) -> str:
    """The ONE statement of :func:`read_audience`.

    With *named*, each part reads the addresses ``:only`` alone, and each active
    one of them is on the page (SHARE-3a-3a). The card of a share runs it under
    the org lock, so it never sorts out each person of the app. Without *named*, the text holds no part of this.

    It gives five sorts of rows, by ``part``: the ``app``, each ``install``,
    each ``reach`` (one private install and one address), each ``person`` of
    such an address, and for each ``member`` of a team the live team installs.
    One snapshot holds them, so a publish or a promotion between two reads
    never mixes. Each table names the bound org beside RLS.

    ⚠️ The parts are rows and not joins, and ``(x IN (SELECT ..)) IS TRUE``
    keeps each test a hash. Row security takes the index on ``lower(email)``
    away, and the planner guesses one row for a CTE. So a join compares each
    person with each member of the org. Only the people of the page get each
    team. The others get one team, so 100 teams make no long answer.
    A lookup for each person took 87 s for 5,000 people in 100 teams with no
    table statistics, so the members are one set.

    ⚠️ The live rule runs over each install of the org, with no ``:app``. With
    it, both join keys are constants, so the join cannot hash. Its price is then
    1e10, and Postgres compiles the whole statement for 1.5 s. Each column has a
    type that asyncpg knows, so ``teams`` is ``text[]`` and never ``integer[]``.
    See :data:`_AUDIENCE_PLAN_SQL`.

    With no ``app`` row, no other part runs. The function is lazy, because
    ``resolve`` imports this module."""
    from gateway.package_host.resolve import INSTALL_LIVE_FROM_SQL

    mine = (f"package_install.organization_id = {_BOUND_ORG}"
            " AND package_install.app_id = CAST(:app AS uuid)"
            " AND package_install.state <> 'archived'")
    private = f"{mine} AND package_install.scope_kind = 'private'"
    owned = "EXISTS (SELECT 1 FROM app)"
    asked = "= ANY(CAST(:only AS text[]))"
    pins = f" AND package_install.scope_subject {asked}" if named else ""
    shares = f" AND lower(g.subject) {asked}" if named else ""
    # A row for each named person, with a share or with none.
    more = (" UNION SELECT CAST(NULL AS uuid), named.email, false"
            " FROM unnest(CAST(:only AS text[])) AS named(email)" if named else "")
    who = f"lower(u.email) {asked}" if named else (
        "(lower(u.email) IN (SELECT r.email FROM reached AS r)) IS TRUE")
    on_page = "true" if named else "p.shared"
    teams = _group_members_sql("SELECT person.id FROM person" if named else "")
    cursor = ("(SELECT lower(c.email) FROM app_user AS c"
              f" WHERE c.organization_id = {_BOUND_ORG} AND c.id = CAST(:after AS uuid))")
    return (
        "WITH app AS (SELECT a.live_version, a.paused_at IS NOT NULL AS paused FROM apps AS a"
        f" WHERE a.organization_id = {_BOUND_ORG} AND a.id = CAST(:app AS uuid)"
        " AND a.owner_email = :owner AND a.format = 'manifest' AND a.status <> 'archived'),"
        " inst AS MATERIALIZED (SELECT CAST(row_number() OVER () AS integer) AS n,"
        " package_install.id, package_install.scope_kind,"
        " package_install.scope_subject, package_install.version, package_install.state,"
        " package_install.ends_at, package_install.created_at,"
        " package_install.ends_at IS NOT NULL AND package_install.ends_at <= now() AS ended,"
        f" package_install.id IN (SELECT package_install.id{INSTALL_LIVE_FROM_SQL}) AS live"
        f" FROM package_install WHERE {mine}),"
        " reached AS MATERIALIZED (SELECT package_install.id AS install_id,"
        " package_install.scope_subject AS email, false AS shared"
        f" FROM package_install WHERE {private}{pins}"
        " UNION SELECT package_install.id, lower(g.subject), true"
        f" FROM package_install JOIN app_grants AS g ON g.organization_id = {_BOUND_ORG}"
        f" AND {SHARE_ROW} WHERE {private}{shares}{more}),"
        " person AS MATERIALIZED (SELECT u.id, lower(u.email) AS email, u.display_name, u.status,"
        " (lower(u.email) IN (SELECT r.email FROM reached AS r WHERE r.shared)) IS TRUE AS shared"
        f" FROM app_user AS u WHERE u.organization_id = {_BOUND_ORG}"
        " AND u.status <> 'removed'"
        f" AND {who}),"
        " page AS MATERIALIZED (SELECT p.id FROM person AS p"
        f" WHERE {on_page} AND p.status = 'active' AND p.email <> :owner"
        f" AND p.email COLLATE \"C\" > COALESCE({cursor}, '')"
        " ORDER BY p.email COLLATE \"C\" LIMIT :page)"
        # The columns: part, id, kind, subject, version, state, ends_at,
        # created_at, ended, live, name, email, flag, n, teams.
        " SELECT 'app' AS part, NULL AS id, NULL AS kind, NULL AS subject,"
        " app.live_version AS version, NULL AS state, CAST(NULL AS timestamptz) AS ends_at,"
        " CAST(NULL AS timestamptz) AS created_at, CAST(NULL AS boolean) AS ended,"
        f" CAST(NULL AS boolean) AS live, NULL AS name, {cursor} AS email,"
        " app.paused AS flag, CAST(NULL AS integer) AS n, CAST(NULL AS text[]) AS teams"
        " FROM app"
        " UNION ALL SELECT 'install', CAST(inst.id AS text), inst.scope_kind,"
        " inst.scope_subject, inst.version, inst.state, inst.ends_at, inst.created_at,"
        " inst.ended, inst.live, team.display_name, NULL, NULL, inst.n, NULL"
        f" FROM inst LEFT JOIN ({_groups_of_org_sql()}) AS team"
        " ON 'group:' || lower(team.slug) = inst.scope_subject"
        f" WHERE {owned}"
        " UNION ALL SELECT 'reach', CAST(reached.install_id AS text), NULL, NULL, NULL, NULL,"
        " NULL, NULL, NULL, NULL, NULL, reached.email, reached.shared, NULL, NULL"
        f" FROM reached WHERE {owned}"
        " UNION ALL SELECT 'person', CAST(person.id AS text), NULL, NULL, NULL, person.status,"
        " NULL, NULL, NULL, NULL, person.display_name, person.email,"
        " (person.id IN (SELECT page.id FROM page)) IS TRUE, NULL, NULL"
        f" FROM person WHERE {owned}"
        " UNION ALL SELECT 'member', CAST(gm.user_id AS text), NULL, NULL, NULL, NULL, NULL,"
        " NULL, NULL, NULL, NULL, NULL, NULL, min(inst.n), array_agg(CAST(inst.n AS text))"
        " FILTER (WHERE (gm.user_id IN (SELECT page.id FROM page)) IS TRUE)"
        f" FROM inst JOIN ({teams}) AS gm"
        " ON lower(gm.subject) = inst.scope_subject"
        " WHERE inst.live AND inst.scope_kind = 'group'"
        " AND (gm.user_id IN (SELECT person.id FROM person)) IS TRUE"
        f" AND {owned} GROUP BY gm.user_id"
    )


#: The address of one member of the bound org, in any status.
_MEMBER_ADDRESS_SQL = (
    "SELECT lower(email) AS email FROM app_user "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid)"
)


async def member_address(db: Any, user_id: str) -> str | None:
    """The folded address of the member *user_id* of the bound org, or None.

    The status does not matter, because an unshare takes a right from a
    suspended person too (SHARE-3a-3b). *db* is a tenant session."""
    return (await db.execute(text(_MEMBER_ADDRESS_SQL), {"id": user_id})).scalar()


async def read_audience(db: Any, *, app_id: str, owner: str, after: str | None = None,
                        only: Sequence[str] | None = None) -> AudienceRows | None:
    """Who the installs of *app_id* reach, for its owner (WS-STU SHARE-3a-1).

    *db* is a session that the caller opened with ``tenant_session(org)``, and
    *owner* is the session member, never request input. None when *owner* owns
    no such app in the bound org, so the route answers 404. A plain read in
    ONE statement: no lock and no write. ``package_host/audience.py`` turns the
    rows into the answer and the words. The first statement sets the plan, for
    the transaction of *db*, and it reads no row.

    *after* is the ``user_id`` of the last person of the page before, as a
    UUID. A page holds :data:`AUDIENCE_PAGE` people by address. The person may
    have lost the share since, but an id with no member in the bound org raises
    :class:`AudienceCursorUnknown`.

    *only* holds folded addresses. The page then holds these people alone, and
    each of them comes back, with a share or with none. ``install_id`` is then
    empty in one row of the person. An archived install drops its shares here, so
    without that row a person of the org install would be lost. The card of a
    share sends it (SHARE-3a-3a), and the reach of a role map (SHARE-1g-1)."""
    app = _app_id(app_id)
    await db.execute(text(_AUDIENCE_PLAN_SQL))
    bind: dict[str, Any] = {"app": app, "owner": (owner or "").strip().lower(), "after": after,
            "page": AUDIENCE_PAGE}
    if only is not None:
        # Only a person on the page has each team, and a role map names 200 people.
        bind |= {"only": list(only), "page": max(AUDIENCE_PAGE, len(only))}
    rows = (await db.execute(text(_audience_sql(only is not None)), bind)).all()
    mine = next((r for r in rows if r.part == "app"), None)
    if mine is None:
        return None
    if after is not None and mine.email is None:
        raise AudienceCursorUnknown(after)
    by_n = {r.n: str(r.id) for r in rows if r.part == "install"}
    teams = {str(r.id): tuple(by_n[int(n)] for n in (r.teams or [r.n]))
             for r in rows if r.part == "member"}
    members = {str(r.email): r for r in rows if r.part == "person"}
    return AudienceRows(
        live_version=None if mine.version is None else int(mine.version),
        paused=bool(mine.flag),
        installs=tuple(AudienceInstall(
            id=str(r.id), scope_kind=str(r.kind), scope_subject=str(r.subject),
            version=None if r.version is None else int(r.version), state=str(r.state),
            ends_at=r.ends_at, created_at=r.created_at, ended=bool(r.ended), live=bool(r.live),
            team=None if r.name is None else str(r.name))
            for r in rows if r.part == "install"),
        people=tuple(AudiencePerson(
            install_id="" if r.id is None else str(r.id), user_id=str(who.id), email=str(who.email),
            name=None if who.name is None else str(who.name), status=str(who.state),
            shared=bool(r.flag), on_page=bool(who.flag), teams=teams.get(str(who.id), ()))
            for r in rows if r.part == "reach"
            and (who := members.get(str(r.email))) is not None))


async def group_names(db: Any) -> dict[str, str | None]:
    """The display name of each group of the bound org, by its folded
    ``group:<slug>`` subject (SHARE-1g-1). One plain read of the one group list."""
    rows = (await db.execute(text(_groups_of_org_sql()))).all()
    return {f"group:{str(r.slug).lower()}": r.display_name for r in rows}


@dataclass(frozen=True)
class RolePerson:
    """One active person, for the count of a role map (SHARE-1g-1). ``mine`` says if
    the install of the map reaches the person, and ``front`` if an install in front of
    it does. ``asked`` holds the places of the teams of the person in the ``teams`` of
    the read, in order. So people in the same teams have one text."""

    email: str
    asked: str
    mine: bool
    front: bool


def _role_people_sql() -> str:
    """The ONE statement of :func:`read_role_people`. The people of a team come from
    :func:`_group_members_sql`, and the ones of a share from ``SHARE_ROW``. Each part
    is one pass over a table, and only an install id or a slug tells the parts apart."""
    mine = f"package_install.organization_id = {_BOUND_ORG} AND package_install.scope_kind = 'private'"
    ids = "CAST(package_install.id AS text) = ANY(CAST(:privates AS text[]))"
    return (
        # The facts of a team stand in ``asked``, so a membership folds its slug once.
        "WITH asked AS MATERIALIZED (SELECT a.subject, a.subject = :mine AS mine,"
        " a.subject = ANY(CAST(:front AS text[])) AS front,"
        " CASE WHEN a.subject = ANY(CAST(:teams AS text[])) THEN a.n END AS n"
        " FROM unnest(CAST(:read AS text[])) WITH ORDINALITY AS a(subject, n)),"
        " team AS (SELECT gm.user_id, string_agg(CAST(asked.n AS text), ' ' ORDER BY asked.n)"
        " AS asked, bool_or(asked.mine) AS mine, bool_or(asked.front) AS front"
        f" FROM ({_group_members_sql()}) AS gm"
        " JOIN asked ON asked.subject = lower(gm.subject) GROUP BY gm.user_id),"
        " private AS (SELECT p.email, bool_or(p.id = :mine) AS mine, bool_or(p.id <> :mine) AS front"
        " FROM (SELECT CAST(package_install.id AS text) AS id, package_install.scope_subject AS email"
        f" FROM package_install WHERE {mine} AND {ids}"
        " UNION ALL SELECT CAST(package_install.id AS text), lower(g.subject)"
        f" FROM package_install JOIN app_grants AS g ON g.organization_id = {_BOUND_ORG}"
        f" AND {SHARE_ROW} WHERE {mine} AND {ids} AND package_install.version IS NOT NULL) AS p"
        " GROUP BY p.email)"
        " SELECT lower(u.email) AS email, team.asked,"
        " COALESCE(team.mine, false) OR COALESCE(private.mine, false) AS mine,"
        " COALESCE(team.front, false) OR COALESCE(private.front, false) AS front"
        " FROM app_user AS u LEFT JOIN team ON team.user_id = u.id"
        " LEFT JOIN private ON private.email = lower(u.email)"
        f" WHERE u.organization_id = {_BOUND_ORG} AND u.status = 'active'"
        " AND lower(u.email) <> :owner AND (CAST(:everyone AS boolean) OR team.asked IS NOT NULL)"
    )


async def read_role_people(db: Any, *, install: AudienceInstall | None,
                           front: Sequence[AudienceInstall], teams: Sequence[str],
                           everyone: bool, owner: str) -> list[RolePerson]:
    """The active people of *teams*, or of the bound org with *everyone*, and never the
    owner (SHARE-1g-1). One plain read.

    *install* is the open install of the map, or None when it shows to nobody. *front*
    holds the open installs that win against it, by ``resolve.order_key``
    (``audience.in_front``), so this statement holds no order. Run it after
    :data:`_AUDIENCE_PLAN_SQL`, so before :data:`AUDIENCE_PLAN_END_SQL`."""
    kinds = {i.scope_kind for i in front}
    ahead = [i.scope_subject for i in front if i.scope_kind == "group"]
    mine = "" if install is None else (
        install.scope_subject if install.scope_kind == "group" else install.id)
    rows = (await db.execute(text(_role_people_sql()), {
        "teams": list(teams), "mine": mine, "front": ahead, "read": list(dict.fromkeys([*teams, *ahead, mine])),
        "privates": [i.id for i in (*front, *([install] if install else []))
                     if i.scope_kind == "private"],
        "everyone": everyone, "owner": owner})).all()
    whole = install is not None and install.scope_kind == "org"
    return [RolePerson(email=str(r.email), asked=r.asked or "", mine=whole or bool(r.mine),
                       front="org" in kinds or bool(r.front)) for r in rows]


async def read_groups_of(db: Any, emails: Sequence[str]) -> dict[str, frozenset[str]]:
    """The ``group:<slug>`` subjects of each active member of *emails* in the
    bound org, folded as ``crm/access.my_groups`` folds them (SHARE-3a-3a). One
    plain read. *emails* are folded. A person with no group is not in it.

    Run it after :data:`_AUDIENCE_PLAN_SQL`, so before
    :data:`AUDIENCE_PLAN_END_SQL`. With nested loops and no table statistics it
    reads the members once for each membership."""
    ids = (f"SELECT n.id FROM app_user AS n WHERE n.organization_id = {_BOUND_ORG}"
           " AND lower(n.email) = ANY(CAST(:emails AS text[]))")
    rows = (await db.execute(text(
        "SELECT lower(u.email) AS email, gm.subject FROM app_user AS u"
        f" JOIN ({_group_members_sql(ids)}) AS gm ON gm.user_id = u.id"
        f" WHERE u.organization_id = {_BOUND_ORG}"
        " AND lower(u.email) = ANY(CAST(:emails AS text[]))"), {"emails": list(emails)})).all()
    out: dict[str, set[str]] = {}
    for r in rows:
        out.setdefault(str(r.email), set()).add(str(r.subject).lower())
    return {email: frozenset(found) for email, found in out.items()}


async def install_at_scope(
    db: Any, *, app_id: str, scope_kind: str, scope_subject: str, lock: bool = True,
) -> Install | None:
    """The install of *app_id* at one scope of the bound org, or None.

    With *lock* False it takes no lock, for a read that writes nothing
    (SHARE-1g-1). The rest of this text is for a writer.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    The read takes the org lock of :func:`install` first. So the install
    that it finds stays until the caller's transaction ends, and a
    :func:`remove_install` in the same transaction deletes that row. The
    lock is reentrant in one transaction. The answer holds no claims. The
    uninstall route of PKG-8e calls this, and the route decides who may
    call it. A bad scope raises :class:`ScopeRefused` before the first
    statement.
    """
    app = _app_id(app_id)
    if not _plain(scope_subject, limit=MAX_SUBJECT_BYTES):
        raise ScopeRefused("bad_scope", "The scope must be org, group:<slug> or an address.")
    try:
        subject = normalize_grant_subject(str(scope_subject))
    except ValueError as exc:
        raise ScopeRefused(
            "bad_scope", "The scope must be org, group:<slug> or an address.") from exc
    kind = _kind_of(subject)
    if scope_kind != kind:
        raise ScopeRefused(
            "scope_kind_mismatch",
            f"The scope {subject!r} is a {kind} scope. Ask for the {kind} kind.")
    if lock:
        await _lock_org(db, "a removal")
    row = (await db.execute(text(_INSTALL_ROW_AT_SCOPE_SQL), {
        "app": app, "kind": kind, "subject": subject})).first()
    if row is None:
        return None
    return Install(
        id=str(row[0]), app_id=app, version=None if row[1] is None else int(row[1]),
        scope_kind=kind, scope_subject=subject, installed_by=str(row[2]), ends_at=row[3],
        contributions=())


async def _move_state(db: Any, install: str, was: str, to: str, act: str) -> bool:
    """Move one install from *was* to *to*, under the org lock and the row
    lock. Answers False when the install is in *to* already."""
    await _lock_org(db, act)
    row = (await db.execute(text(_STATE_SQL), {"install": install})).first()
    if row is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    state = str(row[0])
    if state == to:
        return False
    if state != was:
        raise StateRefused(
            "state_refused", f"An install that is {state} cannot move to {to}.")
    await db.execute(text(_SET_STATE_SQL), {"install": install, "to": to, "was": was})
    return True


async def pause_install(db: Any, *, install_id: str) -> bool:
    """Move the install *install_id* of the bound org from active to paused.

    The install keeps its claims, and each claim keeps its key (§4). The
    resolve shows only an active install, so the claims go from the next
    read. A pause of a paused install changes nothing and answers False. An
    archived install raises :class:`StateRefused` (409) and writes nothing.
    Answers True when the state changed.
    """
    return await _move_state(db, _install_id(install_id), "active", "paused", "a pause")


async def resume_install(db: Any, *, install_id: str) -> bool:
    """Move the install *install_id* of the bound org from paused to active.

    The claims of a paused install still hold their keys, so a resume makes
    no check of the claims. A resume of an active install changes nothing
    and answers False. An archived install raises :class:`StateRefused` (409)
    and writes nothing. Answers True when the state changed.
    """
    return await _move_state(db, _install_id(install_id), "paused", "active", "a resume")


# ── The promotion (§6.2, PKG-11a) ───────────────────────────────────────────


def _group(group: object) -> str:
    """The NORMALISED ``group:<slug>`` subject, or :class:`ScopeRefused`."""
    refused = ScopeRefused("not_a_group", "A promotion needs a group:<slug> scope.")
    if not _plain(group, limit=MAX_SUBJECT_BYTES):
        raise refused
    try:
        subject = normalize_grant_subject(str(group))
    except ValueError as exc:
        raise refused from exc
    if _kind_of(subject) != "group":
        raise refused
    return subject


async def locked_install(db: Any, install: str, act: str) -> tuple[Any, ...]:
    """Take the org lock, then read the install *install* with the row lock.

    The promotion, ``promotion.share_with_people`` and :func:`remove_install`
    call it, so a share, a promotion and a removal of one org run one at a
    time. An id that no
    install of the bound org has raises :class:`InstallNotFound`. Answers
    the row of :data:`_INSTALL_FOR_UPDATE_SQL`.
    """
    await _lock_org(db, act)
    row = (await db.execute(text(_INSTALL_FOR_UPDATE_SQL), {"install": install})).first()
    if row is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    return tuple(row)


async def read_install_row(db: Any, install: str) -> tuple[Any, ...]:
    """The row of :func:`locked_install`, with no lock and no write. The check
    of a share reads it (SHARE-3a-3a)."""
    row = (await db.execute(
        text(_INSTALL_FOR_UPDATE_SQL.removesuffix(" FOR UPDATE")), {"install": install})).first()
    if row is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    return tuple(row)


def refuse_unless_kept_private(row: Sequence[Any], *, allow_draft: bool) -> None:
    """Refuse an install that is not private, not active or not kept.

    *row* is a row of :data:`_INSTALL_FOR_UPDATE_SQL`. A draft is refused
    too, unless *allow_draft*. Each refusal is a :class:`PromotionRefused`
    with its own code (PKG-Q12: keep comes first).
    """
    _app, version, kind, _subject, _by, ends_at, state = row
    if kind != "private":
        raise PromotionRefused("not_private", "Only a private install can move or be shared.")
    if state != "active":
        raise PromotionRefused("not_active", f"An install that is {state} cannot move or be shared.")
    if version is None and not allow_draft:
        raise PromotionRefused("draft", "A draft runs for its owner only, so it cannot move.")
    if ends_at is not None:
        raise PromotionRefused("not_kept", "Keep the install first. It still has an end date.")


async def promote_to_group(db: Any, *, install_id: str, group: str, actor: str) -> Install:
    """Move the private install *install_id* of the bound org to *group*.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    *actor* is the address of the session member, from the authenticated
    ``UserContext`` (contract R11). The install keeps its id, its version,
    ``installed_by``, ``created_at`` and each claim row. The scope and
    ``updated_at`` change (§6.2), and the role map goes, with its audit row
    (SHARE-1d). In the same transaction, the promotion
    deletes the share rows of the install (:data:`_UNSHARE_SQL`). Each
    refusal writes nothing:

    * an id of no install of the bound org: :class:`InstallNotFound`;
    * an actor who is not the owner of the install: :class:`NotTheOwner`;
    * an install that is not private, not active, a draft, or not kept:
      :class:`PromotionRefused`;
    * an owner who is not an active member of the group, or a share with an
      active member of the org who is not one: :class:`PromotionRefused`
      (PKG-Q9);
    * an install of the app at the group already: :class:`AlreadyInstalled`;
    * a claim that overlaps a claim of another app at the group scope (§4):
      :class:`ClaimTaken`.

    The store does not check rights. The route of PKG-11b or J2 checks
    ``studio:publish``. The store never writes ``apps``.
    """
    install = _install_id(install_id)
    subject = _group(group)
    who = _member(actor)
    row = await locked_install(db, install, "a promotion")
    if str(row[4]) != who:
        raise NotTheOwner("not_owner", "Only the owner of the install can promote it.")
    refuse_unless_kept_private(row, allow_draft=False)
    app, version, by, ends_at = str(row[0]), row[1], str(row[4]), row[5]
    if (await db.execute(text(_MEMBER_IN_GROUP_SQL), {
            "subject": subject, "by": by})).first() is None:
        raise PromotionRefused(
            "owner_not_in_group", "The owner must be an active member of the group.")
    if (await db.execute(text(_GRANTEE_OUTSIDE_SQL), {
            "subject": subject, "install": install})).first() is not None:
        raise PromotionRefused(
            "grantee_outside_group",
            "A person who holds a share is not a member of the group.")
    if (await db.execute(text(_SCOPE_TAKEN_SQL), {
            "app": app, "kind": "group", "subject": subject})).first() is not None:
        raise AlreadyInstalled("already_installed", "The app has an install at this scope.")
    claims = tuple(
        Contribution(point=str(r[0]), key=str(r[1]), payload=dict(r[2] or {}),
                     position=int(r[3]))
        for r in (await db.execute(text(_CLAIMS_OF_SQL), {"install": install})).all())
    _check_system(claims)
    await _check_held(db, "group", subject, app, claims)
    mapped = (await db.execute(text(_ROLE_MAP_SQL), {"install": install})).first()
    held = _stored_map(mapped[0]) if mapped is not None else {}
    await db.execute(text(_PROMOTE_SQL), {"install": install, "subject": subject})
    if held:
        from gateway.routes.admin._run_as import PROMOTED, record_roles_cleared

        await record_roles_cleared(db, RolesCleared(
            install_id=install, app_id=app, scope_kind="group", scope_subject=subject,
            version=version, was=None, roles_were=_counts(held), roles={}), who, PROMOTED)
    await db.execute(text(_UNSHARE_SQL), {"install": install})
    return Install(
        id=install, app_id=app, version=version, scope_kind="group", scope_subject=subject,
        installed_by=by, ends_at=ends_at, contributions=claims)


# ── The lifetime (§6.2, PKG-10a) ────────────────────────────────────────────
#
# ``resolve.py`` already hides an install at its ``ends_at`` (§5.2 step 2),
# so a member stops seeing it at that time with no write. The daily job of
# PKG-10b calls :func:`expire_due` only to archive the install and, 30 days
# later, to delete it. No function here sends a bell note (PKG-10c).


async def _life(db: Any, install: str, act: str) -> tuple[str, datetime | None,
                                                          datetime | None, str]:
    """The state, ``ends_at``, ``archived_at`` and app id of one install,
    under the org lock and the row lock, or :class:`InstallNotFound`."""
    await _lock_org(db, act)
    row = (await db.execute(text(_LIFE_SQL), {"install": install})).first()
    if row is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    return str(row[0]), row[1], row[2], str(row[3])


async def keep_install(db: Any, *, install_id: str) -> bool:
    """Clear the end date of the install *install_id* of the bound org.

    This is the Keep of §6.2 step 2. An active or a paused install can be
    kept. An archived install raises :class:`StateRefused` (409) and writes
    nothing: a restore comes first. A keep of an install with no end date
    changes nothing and answers False. Answers True when ``ends_at`` changed.
    """
    install = _install_id(install_id)
    state, ends_at, _, _ = await _life(db, install, "a keep")
    if state == "archived":
        raise StateRefused(
            "state_refused", "An archived install cannot be kept. Restore it first.")
    if ends_at is None:
        return False
    await db.execute(text(_KEEP_SQL), {"install": install})
    return True


async def restore_install(db: Any, *, install_id: str, now: datetime) -> datetime:
    """Make the archived install *install_id* of the bound org active again.

    *now* is the time of the restore, with a time zone. The restore must come
    before ``archived_at`` plus :data:`RESTORE_DAYS`. Else, and for an install
    that is not archived, it raises :class:`StateRefused` (409) and writes
    nothing. An app that is archived, or that is no longer a Studio package,
    raises :class:`AppNotInstallable` (404), as :func:`install` does.

    The install keeps its id, version, scope and claim rows. An archived
    install kept each claim and its key (§4), so the restore checks no claim.
    The new ``ends_at`` is *now* plus :data:`RESTORED_ENDS` (PKG-Q7). Answers
    the new ``ends_at``.
    """
    install = _install_id(install_id)
    at = _now(now)
    state, _, archived_at, app = await _life(db, install, "a restore")
    if state != "archived" or archived_at is None:
        raise StateRefused(
            "state_refused", f"An install that is {state} cannot be restored.")
    if at >= archived_at + RESTORE_DAYS:
        raise StateRefused(
            "restore_closed", "The time to restore this install has ended.")
    if (await db.execute(text(_APP_SQL), {"app": app})).first() is None:
        raise AppNotInstallable(
            "app_not_installable", "No Studio package that is not archived has this id.")
    ends = at + RESTORED_ENDS
    await db.execute(text(_RESTORE_SQL), {"install": install, "ends": ends})
    return ends


async def expire_due(db: Any, *, now: datetime, limit: int = EXPIRE_LIMIT) -> dict[str, int]:
    """Archive the due installs of the bound org, then delete the spent ones.

    *now* is the time of the run, with a time zone. Step 1 archives each
    ``active`` install whose ``ends_at`` is at or before *now*, with
    ``archived_at`` = *now*. It keeps each claim. A paused install does not
    change (PKG-Q8). Step 2 deletes, through :func:`remove_install`, each
    archived install whose ``archived_at`` is at or before *now* minus
    :data:`RESTORE_DAYS`. Step 1 runs first, and an install that it archived
    has ``archived_at`` = *now*, so step 2 never deletes it in the same call.

    Each step moves at most *limit* rows. The org lock makes two runs of one
    org go one at a time, so the second run finds no due install. The lock is
    an advisory transaction lock, and Postgres lets one session take it again.
    So :func:`remove_install` takes it again with no wait. Answers the count
    of each step as ``{"archived": n, "deleted": n}``.
    """
    at = _now(now)
    most = _limit(limit)
    await _lock_org(db, "an expiry")
    archived = 0
    due = (await db.execute(text(_DUE_SQL), {"now": at, "limit": most})).all()
    for (install,) in due:
        hit = (await db.execute(text(_ARCHIVE_SQL), {"install": install, "now": at})).first()
        archived += hit is not None
    deleted = 0
    spent = (await db.execute(text(_SPENT_SQL), {
        "cutoff": at - RESTORE_DAYS, "limit": most})).all()
    for (install,) in spent:
        try:
            await remove_install(db, install_id=install)
        except InstallNotFound:
            # The row lock holds it, so this is not expected. The removal
            # raised before its statement, so the transaction is still good.
            continue
        deleted += 1
    return {"archived": archived, "deleted": deleted}


#: The private install of one member for one app in the bound org (PKG-10d).
#: It takes no lock: :func:`keep_install` and :func:`restore_install` lock the
#: row by its id and read it again.
_PRIVATE_INSTALL_SQL = (
    "SELECT CAST(id AS text) FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:app AS uuid) "
    "AND scope_kind = 'private' AND scope_subject = :subject"
)


async def private_install_id(db: Any, *, app_id: str, member: str) -> str | None:
    """The id of the private install of *member* for the app *app_id* in the
    bound org, or None (PKG-10d).

    *member* is the session member. The store folds it as :func:`install`
    does, so the read finds the row that a publish wrote. A private install
    belongs to its subject, so the answer is always an install of *member*.
    The Keep and Restore routes call this, then :func:`keep_install` or
    :func:`restore_install` with the id. It writes nothing.
    """
    owner = _member(member)
    app = _app_id(app_id)
    row = (await db.execute(text(_PRIVATE_INSTALL_SQL), {
        "app": app, "subject": owner})).first()
    return None if row is None else str(row[0])


#: The lifetime of one install of the bound org, for a read (PKG-10e-1). It
#: takes no row lock and no org lock, because it writes nothing.
_LIFETIME_READ_SQL = (
    "SELECT state, ends_at, archived_at FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid)"
)


@dataclass(frozen=True)
class Lifetime:
    """The state, the end date and the archive time of one install."""

    state: str
    ends_at: datetime | None
    archived_at: datetime | None


async def read_lifetime(db: Any, *, install_id: str) -> Lifetime | None:
    """The lifetime of the install *install_id* of the bound org, or None
    when the bound org has no install with this id (PKG-10e-1).

    The lifetime route calls this with the id that :func:`private_install_id`
    gave, in the same session. It is a plain read: no lock and no write.
    """
    install = _install_id(install_id)
    row = (await db.execute(text(_LIFETIME_READ_SQL), {"install": install})).first()
    if row is None:
        return None
    return Lifetime(state=str(row[0]), ends_at=row[1], archived_at=row[2])


# ── The member of a run with no viewer (WS-STU B6a) ─────────────────────────

#: The old ``run_as`` of one install of the bound org, with the row lock.
_RUN_AS_LOCK_SQL = (
    "SELECT run_as FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) FOR UPDATE"
)

#: The new ``run_as`` of one install of the bound org, with its stamp. A clear
#: (``:run_as`` NULL) stamps too, so the row names who cleared it.
#: WS-STU B6c-2 (D248.3): the consent is now() only when ``:consented`` (the
#: setter names self), and NULL for each other change, a clear included.
_SET_RUN_AS_SQL = (
    "UPDATE package_install SET run_as = :run_as, run_as_set_by = :by, "
    "run_as_set_at = now(), run_as_consented_at = "
    "CASE WHEN CAST(:consented AS boolean) THEN now() ELSE NULL END, "
    "run_as_declined_at = NULL, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid)"
)

#: The member of a run with no viewer of one install of the bound org, the
#: setter and the consent. A plain read: no lock and no write.
_READ_RUN_AS_SQL = (
    "SELECT CAST(app_id AS text), run_as, state, run_as_set_by, run_as_consented_at "
    f"FROM package_install WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:install AS uuid)"
)


@dataclass(frozen=True)
class RunAs:
    """The member that a run of one install runs as, or None (B6a).

    ``state`` is the state of the install. The run does not trust it: it
    reads the install again through the resolve, which shows an active
    install only. ``set_by`` and ``consented_at`` (WS-STU B6c-2) are the
    setter and the consent of the member. With no ``consented_at``, the run
    fails closed (:attr:`consented`)."""

    install_id: str
    app_id: str
    run_as: str | None
    state: str
    set_by: str | None = None
    consented_at: datetime | None = None

    @property
    def consented(self) -> bool:
        """True when the member in ``run_as`` consented (D248.3). A member who
        named self has the stamp of :func:`set_run_as`. A row with no stamp
        fails closed, also a row set before migration 611 (at build)."""
        return self.run_as is not None and self.consented_at is not None


def run_as_member(value: object) -> str:
    """The address *value* as ``run_as`` holds it, or :class:`ScopeRefused`.

    The one shape check of the column (B6a). It folds the address to lower
    case, and it refuses ``org``, a ``group:`` subject, a ``system:`` actor
    and each value that is not an address. So no value reaches the CHECK
    ``package_install_run_as_member``. It does not check that the address
    names a member: the route and the run own that check."""
    refused = ScopeRefused(
        "bad_run_as", "run_as must be the address of a member, or null to clear it.")
    if not _plain(value, limit=MAX_SUBJECT_BYTES):
        raise refused
    try:
        member = normalize_grant_subject(str(value))
    except ValueError as exc:
        raise refused from exc
    if "@" not in member or member.startswith(("group:", "system:")):
        raise refused
    return member


#: WS-STU B6b. A system actor as a clear of ``run_as`` stamps it: the
#: ``system:`` prefix, then lower-case words. The CHECK
#: ``package_install_run_as_stamp`` asks only for lower case.
_SYSTEM_ACTOR = re.compile(r"system:[a-z0-9][a-z0-9:._-]*")


def _run_as_setter(set_by: object, *, clear: bool) -> str:
    """The stamp ``run_as_set_by`` of a change, or :class:`ScopeRefused`.

    A member (:func:`_member`) stamps each change. A clear may also stamp a
    system actor (B6b), because the operator door purges a member, and the
    operator is no member. A system actor never names a member."""
    if (clear and isinstance(set_by, str) and _plain(set_by, limit=MAX_SUBJECT_BYTES)
            and _SYSTEM_ACTOR.fullmatch(set_by)):
        return set_by
    return _member(set_by)


async def set_run_as(db: Any, *, install_id: str, run_as: str | None, set_by: str) -> str | None:
    """Set the member of a run with no viewer of the install *install_id*.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    *run_as* None clears the value. *set_by* is the session member. The
    function checks both addresses before the first statement, then takes the
    org lock and the row lock, then writes the value and its stamp. An id
    that no install of the bound org has raises :class:`InstallNotFound` and
    writes nothing. Answers the old ``run_as``.

    The store does not check that the member may run the app, or that the
    caller may name the member. The route owns both checks. A clear may name
    a ``system:`` actor as *set_by* (B6b, :func:`_run_as_setter`).

    **The consent (WS-STU B6c-2, D248.3).** The write stamps
    ``run_as_consented_at`` with now() when *set_by* is the member that it
    names, because a person who names self needs no consent. Each other
    write sets it NULL: a set by another person, a change of member and a
    clear. A purge clears through this function, so it drops the consent
    too. The named member then consents through :func:`set_run_as_consent`.
    STU-B6c-3b: each change also sets ``run_as_declined_at`` NULL, so a new
    name asks the member again."""
    install = _install_id(install_id)
    member = None if run_as is None else run_as_member(run_as)
    by = _run_as_setter(set_by, clear=member is None)
    await _lock_org(db, "a run_as change")
    row = (await db.execute(text(_RUN_AS_LOCK_SQL), {"install": install})).first()
    if row is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    await db.execute(text(_SET_RUN_AS_SQL), {
        "install": install, "run_as": member, "by": by,
        "consented": member is not None and member == by})
    return None if row[0] is None else str(row[0])


#: WS-STU B6c-2. The consent, or its withdraw, of the member of one install
#: of the bound org. Only a row whose ``run_as`` is ``:member`` changes, so a
#: consent never lands on another member. STU-B6c-3b: a consent clears the
#: refusal, and a withdraw or a decline stamps it. It writes no other column.
_SET_RUN_AS_CONSENT_SQL = (
    "UPDATE package_install SET run_as_consented_at = "
    "CASE WHEN CAST(:consent AS boolean) THEN now() ELSE NULL END, "
    "run_as_declined_at = CASE WHEN CAST(:consent AS boolean) THEN NULL ELSE now() END "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid) "
    "AND run_as = :member RETURNING 1"
)


async def set_run_as_consent(db: Any, *, install_id: str, member: str, consent: bool) -> bool:
    """Record or withdraw the consent of *member* to be the member of a run
    with no viewer of the install *install_id* (WS-STU B6c-2, D248.3).

    *db* is a session that the caller opened with ``tenant_session(org)``.
    *member* is the session member. *consent* True stamps now(), and False
    sets NULL. STU-B6c-3b: *consent* True also clears
    ``run_as_declined_at``, and False stamps it with now(). So a withdraw and
    a decline both clear the needs row of the member. The function checks the address before the first statement,
    then takes the org lock, then writes the one column. True when the
    install of the bound org names *member* in ``run_as``. False for each
    other install, and for an id that no install of the bound org has: it
    then writes nothing. It never writes ``run_as`` or ``run_as_set_by``.

    The store does not check that the member may run the app. The routes of
    ``routes/studio/packages.py`` own that check. The compare of *member*
    with ``run_as`` is in the UPDATE, under the org lock, so a change of
    member that committed first makes this write nothing."""
    install = _install_id(install_id)
    who = run_as_member(member)
    if not isinstance(consent, bool):
        raise TypeError("consent must be a bool")
    await _lock_org(db, "a run_as consent")
    done = (await db.execute(text(_SET_RUN_AS_CONSENT_SQL), {
        "install": install, "member": who, "consent": consent})).first()
    return done is not None


@dataclass(frozen=True)
class RunAsCleared:
    """One install whose ``run_as`` or consent ended (B6b, SHARE-4): what its
    audit row names. ``was`` is the old ``run_as``, or None when it is as it was."""

    install_id: str
    app_id: str
    scope_kind: str
    scope_subject: str
    version: int | None
    was: str | None


#: WS-STU SHARE-4. The installs of the bound org that hold a consent, for one
#: member or for each member. An install in any state counts, because a paused
#: install can start again.
_CONSENTED_RUNS_SQL = (
    "SELECT CAST(id AS text), CAST(app_id AS text), scope_kind, scope_subject, version, run_as "
    f"FROM package_install WHERE organization_id = {_BOUND_ORG} AND run_as IS NOT NULL "
    "AND run_as_consented_at IS NOT NULL "
    "AND (CAST(:member AS text) IS NULL OR run_as = CAST(:member AS text)) ORDER BY id"
)

#: WS-STU SHARE-4. The end of a consent. It writes no refusal, so the needs row
#: asks the member again when they come back.
_END_CONSENTS_SQL = (
    "UPDATE package_install SET run_as_consented_at = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND id = ANY(CAST(:ids AS uuid[])) "
    "AND run_as_consented_at IS NOT NULL"
)


async def consented_runs(db: Any, *, member: str | None = None) -> list[RunAsCleared]:
    """The installs of the bound org that hold a consent (WS-STU SHARE-4), of
    *member*, or of each member when *member* is None. ``was`` is the member.

    The function takes the org lock BEFORE its read. So a consent that holds
    the lock commits first, and this read sees it. A *member* that is not an
    address gives [] and takes no lock."""
    who = None if member is None else member.strip().lower()
    if who is not None and "@" not in who:
        return []
    await _lock_org(db, "a run_as consent end")
    rows = (await db.execute(text(_CONSENTED_RUNS_SQL), {"member": who})).all()
    return [RunAsCleared(
        install_id=str(r[0]), app_id=str(r[1]), scope_kind=str(r[2]), scope_subject=str(r[3]),
        version=None if r[4] is None else int(r[4]), was=str(r[5])) for r in rows]


async def end_run_as_consents(db: Any, install_ids: Sequence[str]) -> None:
    """Clear the consent of each install of *install_ids* in the bound org
    (WS-STU SHARE-4). The caller holds the org lock from
    :func:`consented_runs`, in the same transaction. No id runs no statement."""
    ids = [_install_id(i) for i in install_ids]
    if ids:
        await db.execute(text(_END_CONSENTS_SQL), {"ids": ids})


async def read_run_as(db: Any, *, install_id: str) -> RunAs | None:
    """The member of a run with no viewer of the install *install_id* of the
    bound org, or None when the bound org has no install with this id (B6a).

    A plain read: no lock and no write. An install of another org gives
    None, as a missing id does. A bad id raises :class:`InstallError`."""
    install = _install_id(install_id)
    row = (await db.execute(text(_READ_RUN_AS_SQL), {"install": install})).first()
    if row is None:
        return None
    return RunAs(install_id=install, app_id=str(row[0]),
                 run_as=None if row[1] is None else str(row[1]), state=str(row[2]),
                 set_by=None if row[3] is None else str(row[3]), consented_at=row[4])


#: STU-B6c-3b. The most installs that one read of :func:`runs_named` gives.
RUN_AS_NAMED_LIMIT = 50

#: STU-B6c-3b. The active org and group installs of the bound org whose
#: ``run_as`` is ``:member``, newest first. A plain read: no lock and no write.
_RUN_AS_NAMED_SQL = (
    "SELECT CAST(app_id AS text), scope_subject, run_as, run_as_set_by, run_as_set_at, "
    "run_as_consented_at IS NOT NULL, run_as_declined_at IS NOT NULL FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND run_as = :member AND state = 'active' "
    "AND scope_kind IN ('org', 'group') AND id = ANY(CAST(:seen AS uuid[])) "
    "AND (NOT CAST(:pending AS boolean) "
    "OR (run_as_consented_at IS NULL AND run_as_declined_at IS NULL)) "
    "AND (CAST(:app AS text) IS NULL OR CAST(app_id AS text) = :app) "
    "ORDER BY run_as_set_at DESC NULLS LAST, id LIMIT :limit"
)


@dataclass(frozen=True)
class RunAsNamed:
    """One install that names a member in ``run_as`` (STU-B6c-3b). ``scope``
    is ``org`` or ``group:<slug>``. ``consented`` is True when
    ``run_as_consented_at`` holds a time, and ``declined`` when
    ``run_as_declined_at`` does."""

    app_id: str
    scope: str
    run_as: str
    set_by: str | None
    set_at: datetime | None
    consented: bool
    declined: bool = False


async def runs_named(db: Any, *, member: str, seen: Sequence[str],
                     limit: int = RUN_AS_NAMED_LIMIT,
                     pending_only: bool = False,
                     app_id: str | None = None) -> list[RunAsNamed]:
    """The active org and group installs of the bound org whose ``run_as``
    is *member*, newest first, at most *limit* (STU-B6c-3b).

    *db* is a session that the caller opened with ``tenant_session(org)``.
    *member* is the session member, never a body value (R5). The function
    checks the address before the first statement. A plain read: no lock and
    no write. An install of another org never shows, because the statement
    names the bound org beside RLS. A paused or archived install does not
    show, and neither does a private install. *limit* may be one more than
    :data:`RUN_AS_NAMED_LIMIT`, so the caller can tell that more rows exist.

    *seen* holds the ids of the installs that the member sees now. The caller
    reads them with ``resolve.reaching_installs``, the one rule of who sees
    an install (review R2). This module does not import ``resolve``, because
    ``resolve`` imports it. An install outside *seen* never shows, so a
    member who left the group of an install gets no row. *pending_only*
    keeps only the rows with no consent and no refusal, before the cap
    (review item a). *app_id* keeps the installs of one app, before the cap
    (STU-B6c-3c), so the page of an app finds its install past the newest
    :data:`RUN_AS_NAMED_LIMIT`."""
    who = run_as_member(member)
    ids = sorted({str(i) for i in seen})
    if not ids:
        return []
    size = max(1, min(int(limit), RUN_AS_NAMED_LIMIT + 1))
    rows = (await db.execute(text(_RUN_AS_NAMED_SQL), {
        "member": who, "limit": size, "seen": ids, "pending": bool(pending_only),
        "app": None if app_id is None else str(app_id)})).all()
    return [RunAsNamed(app_id=str(r[0]), scope=str(r[1]), run_as=str(r[2]),
                       set_by=None if r[3] is None else str(r[3]), set_at=r[4],
                       consented=bool(r[5]), declined=bool(r[6]))
            for r in rows]


def notice_times(ends_at: datetime | None,
                 archived_at: datetime | None) -> tuple[datetime | None, datetime | None]:
    """The times of the two bell notes of §6.2, and nothing more.

    The first note is :data:`NOTICE_BEFORE_END` before *ends_at*. The second
    is :data:`NOTICE_AFTER_ARCHIVE` after *archived_at*, which is 3 days
    before the deletion. A None input gives None for its note. This function
    sends nothing. PKG-10c owns the send.
    """
    first = None if ends_at is None else ends_at - NOTICE_BEFORE_END
    second = None if archived_at is None else archived_at + NOTICE_AFTER_ARCHIVE
    return first, second


# ── The version of an install (PKG-8a) ──────────────────────────────────────

#: The install of one app at one scope in the bound org, with the row lock.
_INSTALL_AT_SCOPE_SQL = (
    "SELECT CAST(id AS text), installed_by, ends_at FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:app AS uuid) "
    "AND scope_kind = :kind AND scope_subject = :subject FOR UPDATE"
)

#: The new version of one install. The state and the end date stay.
_SET_VERSION_SQL = (
    "UPDATE package_install SET version = :version, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid)"
)

#: The claims of one install, before :func:`set_version` writes the new ones.
_CLEAR_CLAIMS_SQL = (
    "DELETE FROM package_contribution "
    f"WHERE organization_id = {_BOUND_ORG} AND install_id = CAST(:install AS uuid)"
)

#: The point and the key of each claim that one install holds now. A kept key
#: skips the overlap check of :func:`set_version` (PKG-8b fix round 1).
_KEPT_KEYS_SQL = (
    "SELECT point, key FROM package_contribution "
    f"WHERE organization_id = {_BOUND_ORG} AND install_id = CAST(:install AS uuid)"
)


async def set_version(
    db: Any,
    *,
    app_id: str,
    version: int | None,
    scope_subject: str,
    scope_kind: str,
    contributions: Sequence[Contribution],
) -> Install | None:
    """Move the install of *app_id* at one scope to *version*, with new claims.

    *db* is a session that the caller opened with ``tenant_session(org)``.
    A publish calls this first, and calls :func:`install` only when it
    answers None: the app has no install at the scope, and nothing is
    written. So a second publish never gets :class:`AlreadyInstalled`.

    The function takes the org lock of :func:`install`, then the row lock of
    the install. It checks each claim against the system keys. It checks the
    overlap of §4 only for a claim whose point and key the install did not
    hold before: a kept key stays its own, also when a wider install took it
    later (PKG-Q6). A new key meets the full overlap, as in :func:`install`.
    The old claims of the install are of the same app, so they never
    conflict. Then it writes the version and replaces each claim. The state,
    the end date and ``installed_by`` stay, so a paused install stays paused.
    Each refusal raises an :class:`InstallError` and writes nothing. The
    store does not check that the member may change the install. The routes
    own that check.

    ⚠️ The lock order of a publish is the ``apps`` row ``FOR UPDATE``, then
    the org lock of ``objects_store``, then this org lock. A second caller
    that does not hold the ``apps`` row must lock it before it calls here or
    :func:`install`. Else the FK check of an INSERT waits for the row, while
    a publish waits for the org lock, and Postgres ends one with a deadlock.
    """
    ver = _version(version)
    # A private install belongs to its subject, so the subject is the member
    # of the check. A bad subject gives "", and _scope refuses it.
    try:
        owner = (normalize_grant_subject(str(scope_subject))
                 if _plain(scope_subject, limit=MAX_SUBJECT_BYTES) else "")
    except ValueError:
        owner = ""
    kind, subject = _scope(scope_subject, scope_kind, owner, ver)
    app = _app_id(app_id)
    claims = _claims(contributions)
    # The lock comes first, as in install. Each read below decides the write.
    await _lock_org(db, "a new version")
    # ⚠️ No _APP_SQL here. The publish holds the ``apps`` row FOR UPDATE and
    # has just made it live. The install route of PKG-8b reads the row FOR KEY
    # SHARE with the same filters first. A later caller (a rollback) must
    # check the app first, as install does.
    row = (await db.execute(text(_INSTALL_AT_SCOPE_SQL), {
        "app": app, "kind": kind, "subject": subject})).first()
    if row is None:
        return None
    install_id = str(row[0])
    wanted = [c for c, _ in claims]
    _check_system(wanted)
    # A kept key stays its own (PKG-Q6). Only a new key meets the overlap.
    kept = {(str(r[0]), str(r[1])) for r in (await db.execute(
        text(_KEPT_KEYS_SQL), {"install": install_id})).all()}
    await _check_held(db, kind, subject, app, [c for c in wanted if (c.point, c.key) not in kept])
    await db.execute(text(_SET_VERSION_SQL), {"install": install_id, "version": ver})
    await db.execute(text(_CLEAR_CLAIMS_SQL), {"install": install_id})
    if claims:
        await db.execute(text(_INSERT_CONTRIBUTION_SQL), [
            {"install": install_id, "point": c.point, "key": c.key, "payload": payload,
             "position": c.position}
            for c, payload in claims])
    return Install(
        id=install_id, app_id=app, version=ver, scope_kind=kind, scope_subject=subject,
        installed_by=str(row[1]), ends_at=row[2], contributions=tuple(wanted))


# ── The roles of an install (WS-STU SHARE-1a) ───────────────────────────────

#: The most roles and the most subjects, over all roles, of one role map.
MAX_MAP_ROLES = 20
MAX_MAP_SUBJECTS = 200

#: The map of one install of the bound org and the roles of its installed
#: version. ``ORDER BY`` is not needed: the id is the primary key.
_ROLE_MAP_SQL = (
    "SELECT package_install.role_map, package_install.version, v.manifest->'roles', "
    "package_install.scope_kind, package_install.scope_subject "
    "FROM package_install LEFT JOIN app_versions AS v "
    "ON v.organization_id = package_install.organization_id "
    "AND v.app_id = package_install.app_id AND v.version = package_install.version "
    f"WHERE package_install.organization_id = {_BOUND_ORG} "
    "AND package_install.id = CAST(:install AS uuid)"
)
_ROLE_MAP_LOCK_SQL = _ROLE_MAP_SQL + " FOR UPDATE OF package_install"

#: The new map of one install of the bound org. NULL clears it.
_SET_ROLE_MAP_SQL = (
    "UPDATE package_install SET role_map = CAST(:map AS jsonb), updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid)"
)


class RoleMapRefused(InstallError):
    """A role map that the store does not take (422). The codes: ``bad_role_map``,
    ``unknown_role``, ``unknown_group``, ``not_a_member`` and ``no_version``. No
    message names an address.

    SHARE-1f. A refusal of one subject holds ``place``: the ``role``, and the
    ``position`` in the list that the caller sent, from 1. A screen marks that
    entry. A role that does not read as a role name is left out."""

    def __init__(self, code: str, message: str, *, role: str | None = None,
                 position: int | None = None) -> None:
        super().__init__(code, message)
        self.place: dict[str, Any] | None = None if position is None else {
            "role": role if role is not None and _reads_as_role(role) else None,
            "position": position}

    def detail_for(self, viewer: str) -> dict[str, Any]:
        out = super().detail_for(viewer)
        return out if self.place is None else {**out, "place": self.place}


def _reads_as_role(role: str) -> bool:
    """True for ``+editor`` and for a name of the role grammar. So no address
    that the caller sent as a role comes back."""
    return role == EDITOR or re.fullmatch(NAME_PATTERN, role, re.ASCII) is not None


class RolesChanged(InstallError):
    """SHARE-1g-1. The roles or the version of the install are not the ones that
    the caller read (409). Nothing is written."""

    status = 409


@dataclass(frozen=True)
class RoleMap:
    """The roles of one install (SHARE-1a). ``roles`` are the names that a map
    of the installed version may hold, ``+editor`` last. ``role_map`` is the
    stored map, and ``{}`` when the install gives no role. ``map_hash`` is
    :func:`_map_hash` of the row (SHARE-1g-1)."""

    install_id: str
    version: int | None
    roles: tuple[str, ...]
    role_map: dict[str, tuple[str, ...]]
    map_hash: str

    @property
    def gone(self) -> tuple[str, ...]:
        """The stored roles that the installed version does not have."""
        return tuple(r for r in self.role_map if r not in self.roles)


def _map_hash(kind: str, subject: str, version: int | None,
              role_map: Mapping[str, Sequence[str]]) -> str:
    """The hash of a scope, its installed version and its STORED map (SHARE-1g-1).
    The order of the roles and of the subjects is no part of it."""
    raw = json.dumps([kind, subject, version,
                      {r: sorted(role_map[r]) for r in sorted(role_map)}], ensure_ascii=True)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def _role_map(install: str, row: Sequence[Any],
              role_map: dict[str, tuple[str, ...]]) -> RoleMap:
    """*role_map* on the install of *row*, a row of :data:`_ROLE_MAP_SQL`."""
    version = None if row[1] is None else int(row[1])
    return RoleMap(install, version, _map_roles(row[2]), role_map,
                   _map_hash(str(row[3]), str(row[4]), version, role_map))


def _stored_map(raw: Any) -> dict[str, tuple[str, ...]]:
    """The stored map, sorted. A value of another shape gives no entry."""
    if isinstance(raw, str | bytes):
        raw = json.loads(raw)
    if not isinstance(raw, Mapping):
        return {}
    return {str(role): tuple(str(s) for s in raw[role]) for role in sorted(raw)
            if isinstance(raw[role], list)}


def _map_roles(raw: Any) -> tuple[str, ...]:
    """The roles that an install of these declared roles gives, ``+editor`` last."""
    if isinstance(raw, str | bytes):
        raw = json.loads(raw)
    declared = [r for r in raw if isinstance(r, str)] if isinstance(raw, list) else []
    return (*(r for r in declared if r != EDITOR), EDITOR)


def clean_role_map(raw: Any) -> dict[str, tuple[str, ...]]:
    """The role map *raw* of a request in its stored form, or
    :class:`RoleMapRefused`. Pure.

    *raw* is ``{role: [subject, ...]}``, and None or ``{}`` for no map. Each
    subject passes the one grammar (D12) and is stored folded, once for each
    role, in order. A role with no subject leaves the map. The caps count what
    the caller sent, before the fold."""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise RoleMapRefused("bad_role_map", "A role map is an object of roles and lists.")
    if len(raw) > MAX_MAP_ROLES:
        raise RoleMapRefused("bad_role_map", f"A role map holds at most {MAX_MAP_ROLES} roles.")
    out: dict[str, tuple[str, ...]] = {}
    total = 0
    for i, (role, subjects) in enumerate(sorted(raw.items(), key=lambda kv: str(kv[0])), start=1):
        if not isinstance(role, str) or not isinstance(subjects, list | tuple):
            raise RoleMapRefused("bad_role_map", f"Role {i} of the map takes a list of subjects.")
        total += len(subjects)
        if total > MAX_MAP_SUBJECTS:
            raise RoleMapRefused(
                "bad_role_map", f"A role map holds at most {MAX_MAP_SUBJECTS} subjects.")
        clean: set[str] = set()
        for place, subject in enumerate(subjects, start=1):
            try:
                if not _plain(subject, limit=MAX_SUBJECT_BYTES):
                    raise ValueError
                clean.add(normalize_grant_subject(str(subject)))
            except ValueError:
                raise RoleMapRefused(
                    "bad_role_map", f"Entry {place}{_of_role(role, i)} is not a person, a group "
                    "or everyone, so pick it again.", role=role, position=place) from None
        if clean:
            out[role] = tuple(sorted(clean))
    return out


def _of_role(role: str, i: int) -> str:
    """The place words of the role *role*, or of the role at place *i*."""
    return f" of the role `{role}`" if _reads_as_role(role) else f" of role {i}"


def _first_of(raw: Mapping[str, Any], gone: set[str]) -> tuple[str, int, str]:
    """SHARE-1f. The role, the place from 1 and the folded subject of the first
    entry of *raw* that *gone* holds. *raw* is the map as the caller sent it, and
    :func:`clean_role_map` passed it. *gone* holds a subject of it."""
    return next((role, place, clean) for role, subjects in sorted(raw.items())
                for place, subject in enumerate(subjects, start=1)
                if (clean := normalize_grant_subject(str(subject))) in gone)


async def _check_map_groups(db: Any, raw: Any, role_map: Mapping[str, tuple[str, ...]]) -> None:
    """Refuse a group that the bound org does not have, through the one group
    list (:func:`group_exists` reads the same list). A group of another org is
    unknown too. A map with no group reads nothing. The refusal names the place
    in *raw*, the map as the caller sent it."""
    named = {s for subjects in role_map.values() for s in subjects if _kind_of(s) == "group"}
    if not named:
        return
    bound = (await db.execute(text(_ORG_SQL))).first()
    org = bound[0] if bound is not None else None
    if not org:
        raise TenantUnbound("a group read needs a session bound to a tenant")
    known = {f"group:{str(g['slug']).lower()}" for g in await org_groups(db, org)}
    missing = named - known
    if missing:
        role, place, group = _first_of(raw, missing)
        raise RoleMapRefused(
            "unknown_group", f"Entry {place} of the role `{role}` names the group "
            f"{group.removeprefix('group:')!r}, and your organization has no such group. "
            "Remove it, then save again.", role=role, position=place)


#: The members of the bound org among ``:emails`` who are not removed. The twin
#: of ``promotion._ACTIVE_MEMBERS_SQL``, which asks for an active member.
_MEMBERS_SQL = (
    "SELECT lower(email) FROM app_user "
    f"WHERE organization_id = {_BOUND_ORG} AND status <> 'removed' "
    "AND lower(email) = ANY(CAST(:emails AS text[]))"
)


async def _check_map_people(db: Any, raw: Any, role_map: Mapping[str, tuple[str, ...]]) -> None:
    """Refuse an address with no member row in the bound org, or with the status
    ``removed`` (SHARE-1d). A suspended member stays valid.

    The caller holds the org lock. So a removal that committed first is in this
    read, and a removal that comes later waits, then clears the map. The refusal
    names the place in *raw*, the map as the caller sent it, and no address."""
    named = {s for subjects in role_map.values() for s in subjects if _kind_of(s) == "private"}
    if not named:
        return
    found = {str(r[0]) for r in (await db.execute(
        text(_MEMBERS_SQL), {"emails": sorted(named)})).all()}
    gone = named - found
    if gone:
        role, place, _address = _first_of(raw, gone)
        raise RoleMapRefused(
            "not_a_member", f"Entry {place} of the role `{role}` is a person who is not in your "
            "organization. Remove that person, then save again.", role=role, position=place)


def refuse_unknown_roles(version: int | None, roles: Sequence[str], named: Iterable[str]) -> None:
    """Refuse a role map that names *named* on an install at *version* with *roles*:
    ``no_version`` for a draft install, and ``unknown_role``. Pure. No role passes."""
    asked = sorted(named)
    if asked and version is None:
        raise RoleMapRefused("no_version", "This install runs no published version, so it "
                             "takes no roles.")
    for place, role in enumerate(asked, start=1):
        if role not in roles:
            raise RoleMapRefused(
                "unknown_role", f"Role {place} of the map is no role of the installed version. "
                f"Use one of: {', '.join(roles)}.")


async def _passed_map(db: Any, row: Sequence[Any], before: RoleMap, role_map: Any,
                      based_on: str | None) -> dict[str, tuple[str, ...]]:
    """*role_map* in its stored form, after each refusal of a save (SHARE-1c-3a). The
    save calls it under its locks, and :func:`checked_role_map` with no lock. *row* is
    the row of :data:`_ROLE_MAP_SQL`, and *before* is its map. It writes nothing. The
    docstring of :func:`set_role_map` holds the refusals and their order."""
    if based_on is not None and based_on != before.map_hash:
        raise RolesChanged(
            "roles_changed", "The roles of this app changed after you read them, so nothing was "
            "saved. Read them again, then save.")
    clean = clean_role_map(role_map)
    refuse_unknown_roles(before.version, before.roles, clean)
    if clean and row[3] == "group" and not await group_exists(db, group=str(row[4])):
        raise RoleMapRefused(
            "unknown_group", "The group of this install is gone, so it takes no roles. "
            "Install the app for a group that your organization has.")
    await _check_map_groups(db, role_map, clean)
    await _check_map_people(db, role_map, clean)
    return clean


async def checked_role_map(db: Any, *, install_id: str, role_map: Any,
                           based_on: str) -> RoleMap:
    """The map that :func:`set_role_map` would store, or its refusal (SHARE-1c-3a).

    A plain read: no lock and no write, so the save runs each refusal again. *based_on*
    is the ``map_hash`` that the caller read in this session. The answer holds the hash
    of the NEW map, so a save never sends it."""
    install = _install_id(install_id)
    row = (await db.execute(text(_ROLE_MAP_SQL), {"install": install})).first()
    if row is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    before = _role_map(install, row, _stored_map(row[0]))
    return _role_map(install, row, await _passed_map(db, row, before, role_map, based_on))


async def set_role_map(db: Any, *, install_id: str, role_map: Any,
                       based_on: str | None = None) -> tuple[RoleMap, dict[str, int]]:
    """Set the role map of the install *install_id*, and answer the new map and
    the count of the subjects of each old role (SHARE-1a).

    *db* is a session that the caller opened with ``tenant_session(org)``.
    None or ``{}`` clears the map. The function takes the org lock and the row
    lock. SHARE-1g-1: it then compares *based_on*, the ``map_hash`` that the
    caller read, before each other check. A difference raises
    :class:`RolesChanged`. None compares nothing. Then it checks the shape, and
    each role against the version that the install runs. A draft install has no
    version, so it takes no map. Under the same lock it refuses an unknown group
    and an address that is no member (SHARE-1d). SHARE-1f: an install at a group
    that is gone takes no map, because a new group with that slug would get its
    roles. A clear passes. An id that no install of the bound org has
    raises :class:`InstallNotFound`. Each refusal writes nothing.

    The store does not check who calls. The route owns that check."""
    install = _install_id(install_id)
    await _lock_org(db, "a role map change")
    row = (await db.execute(text(_ROLE_MAP_LOCK_SQL), {"install": install})).first()
    if row is None:
        raise InstallNotFound("install_not_found", "No install has this id.")
    before = _role_map(install, row, _stored_map(row[0]))
    clean = await _passed_map(db, row, before, role_map, based_on)
    await db.execute(text(_SET_ROLE_MAP_SQL), {
        "install": install,
        "map": json.dumps({r: list(s) for r, s in clean.items()}) if clean else None})
    return _role_map(install, row, clean), _counts(before.role_map)


#: WS-STU SHARE-1d. The installs of the bound org, or the one install
#: ``:install``, that hold ``:subject``: a role of the map, the scope of a group
#: install, or ``run_as`` when ``:leaver``. ``@>`` finds a text in an array.
_HOLDS_SUBJECT_SQL = (
    "SELECT CAST(id AS text), CAST(app_id AS text), scope_kind, scope_subject, version, "
    "role_map, run_as, run_as_consented_at IS NOT NULL "
    f"FROM package_install WHERE organization_id = {_BOUND_ORG} "
    "AND (CAST(:install AS uuid) IS NULL OR id = CAST(:install AS uuid)) "
    "AND ((role_map IS NOT NULL AND ((scope_kind = 'group' AND scope_subject = :subject) "
    "OR EXISTS (SELECT 1 FROM jsonb_each(role_map) AS r "
    "WHERE r.value @> to_jsonb(CAST(:subject AS text))))) "
    "OR (CAST(:leaver AS boolean) AND run_as = :subject)) ORDER BY id"
)

#: The ONE update of a row that loses a subject. ``:ends`` clears the consent,
#: and ``:clears`` the name too, with the stamp of :data:`_SET_RUN_AS_SQL`.
_TAKE_OUT_SQL = (
    "UPDATE package_install SET role_map = CAST(:map AS jsonb), "
    "run_as_consented_at = CASE WHEN CAST(:ends AS boolean) THEN NULL "
    "ELSE run_as_consented_at END, "
    "run_as = CASE WHEN CAST(:clears AS boolean) THEN NULL ELSE run_as END, "
    "run_as_set_by = CASE WHEN CAST(:clears AS boolean) THEN :by ELSE run_as_set_by END, "
    "run_as_set_at = CASE WHEN CAST(:clears AS boolean) THEN now() ELSE run_as_set_at END, "
    "run_as_declined_at = CASE WHEN CAST(:clears AS boolean) THEN NULL "
    "ELSE run_as_declined_at END, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:install AS uuid)"
)


@dataclass(frozen=True)
class RolesCleared(RunAsCleared):
    """One install that lost a subject (SHARE-1d): what its audit rows name.
    ``roles_were`` and ``roles`` hold the count of the subjects of each role, and
    no address. Both are None when the map is as it was."""

    roles_were: dict[str, int] | None
    roles: dict[str, int] | None


def _counts(role_map: Mapping[str, tuple[str, ...]]) -> dict[str, int]:
    return {role: len(subjects) for role, subjects in role_map.items()}


async def _take_out(db: Any, subject: str, act: str, *, install_id: str | None = None,
                    leaver: bool = False, purged_by: str | None = None) -> list[RolesCleared]:
    """Take *subject* out of each install of the bound org, or out of the one
    install *install_id*, with ONE update of each row. Answers the rows that
    changed.

    *subject* matches in the folded form that :func:`clean_role_map` stores. A
    role with no subject left leaves the map, and an empty map is NULL. A group
    also clears the whole map of each install at its scope: ``org`` there meant
    the members of that group. *leaver* ends the consent of the member too, and
    *purged_by* clears the name in ``run_as`` with that stamp.

    ⚠️ The function takes the org lock BEFORE its first read, also when no
    install names the subject. A ``PUT`` of a map or of ``run_as`` that holds the
    lock commits first, and this read then sees it.

    A value that is no address and no group clears nothing and takes no lock."""
    try:
        who = normalize_grant_subject(subject or "")
    except ValueError:
        return []
    if _kind_of(who) == "org":
        return []
    await _lock_org(db, act)
    rows = (await db.execute(text(_HOLDS_SUBJECT_SQL), {
        "subject": who, "install": install_id, "leaver": leaver})).all()
    gone: list[RolesCleared] = []
    for r in rows:
        old = _stored_map(r[5])
        whole = r[2] == "group" and r[3] == who
        new = {} if whole else {role: left for role, subjects in old.items()
                                if (left := tuple(s for s in subjects if s != who))}
        named = leaver and r[6] == who
        clears = named and purged_by is not None
        ends = clears or (named and bool(r[7]))
        if new == old and not ends:
            continue
        await db.execute(text(_TAKE_OUT_SQL), {
            "install": str(r[0]), "ends": ends, "clears": clears, "by": purged_by,
            "map": json.dumps({role: list(s) for role, s in new.items()}) if new else None})
        gone.append(RolesCleared(
            install_id=str(r[0]), app_id=str(r[1]), scope_kind=str(r[2]),
            scope_subject=str(r[3]), version=None if r[4] is None else int(r[4]),
            was=str(r[6]) if ends else None,
            roles_were=None if new == old else _counts(old),
            roles=None if new == old else _counts(new)))
    return gone


async def clear_role_subject(db: Any, subject: str, *,
                             install_id: str | None = None) -> list[RolesCleared]:
    """Take *subject*, a group or a person, out of each role map of the bound org
    (SHARE-1d), or out of the map of the one install *install_id*."""
    install = None if install_id is None else _install_id(install_id)
    return await _take_out(db, subject, "a role subject clear", install_id=install)


async def end_removed_member(db: Any, *, member: str) -> list[RolesCleared]:
    """End each consent and each role of *member* in the bound org (SHARE-1d). A
    removal calls it BEFORE it writes the member row, for the lock order. The
    name in ``run_as`` stays, as for :func:`end_run_as_consents`."""
    return await _take_out(db, member, "a member removal", leaver=True)


async def clear_run_as_of(db: Any, *, member: str, set_by: str) -> list[RolesCleared]:
    """Clear ``run_as`` and each role of *member* in the bound org (WS-STU B6b,
    SHARE-1d). The member purge calls it. *set_by* is the purging actor: a
    member, or a ``system:`` actor.

    ⚠️ The set of the lock and of the read is :func:`_take_out`. The PUT checks
    the member again under the lock (``routes/studio/packages.py``), so the two
    halves close the race together (STU-B6c-1)."""
    by = _run_as_setter(set_by, clear=True)
    return await _take_out(db, member, "a run_as clear", leaver=True, purged_by=by)


async def read_role_map(db: Any, *, install_id: str) -> RoleMap | None:
    """The role map of the install *install_id* of the bound org, or None when
    the bound org has no install with this id. A plain read: no write. The map
    holds addresses, so only the owner of the package may read it. The route
    owns that check."""
    install = _install_id(install_id)
    row = (await db.execute(text(_ROLE_MAP_SQL), {"install": install})).first()
    if row is None:
        return None
    return _role_map(install, row, _stored_map(row[0]))
