"""The one writer of Studio packages in ``apps`` (WS-STU A3).

Spec: ``project-docs/specs/ai_studio.md`` §3.6 (the manifest) and the §14 A3
row. Migration: the file that adds ``apps.format`` (322 at build).
``tests/unit/test_studio_packages_r8.py`` runs this SQL on a real Postgres.

**A package is a row of ``apps``** with ``format = 'manifest'``. Its manifest
lives in ``apps.manifest``, so no second app table exists (§10). An App
Workshop app has ``format = 'code'``, or NULL on a row from before A3. The
App Workshop readers skip a package (``format IS DISTINCT FROM 'manifest'``),
so a package never shows in ``/apps`` and never becomes an agent tool.

**Tenancy (R5).** Every function takes a session that the caller opened with
``tenant_session(org)``, so RLS binds each statement. No function takes an
org. An INSERT writes no ``organization_id``: the column DEFAULT reads the
bound tenant, and each statement filters on ``_BOUND_ORG`` too.

**The member.** Every function takes the member as a required argument, and
every statement filters on ``owner_email``. In A3 a member reads and writes
only the packages that the member owns. ⚠️ The store does not authenticate.
It only scopes. The caller resolves the member from the session, never from
request input (R5, contract R11). The one exception is the kill switch of
J3a (below): it takes the *actor* and finds any package of the bound org.

**Validate before write.** :func:`create_package` and
:func:`update_manifest` run :func:`acb_common.studio_manifest.validate_manifest`
before any statement. Then the store checks the JSON text itself: an object,
no NUL, no lone surrogate, no key that is not text, no float that Postgres
writes longer, and at most :data:`MAX_MANIFEST_BYTES` bytes. So no manifest
reaches a statement that the CHECK ``apps_manifest_package`` refuses. Each
refusal raises one :class:`PackageStoreError` that carries every path.

**A held target (REL-R4a).** A2 refuses a dotted relation target outside the
closed list of ``ai_studio.md`` §3.1. Before REL-R4a it took each one, so a
stored app can hold one, and a publish cannot change or drop a stored field.
So the store gives A2 the targets that the stored app holds
(``studio_manifest.held_targets``): the stored draft and the live version at
a save, and the stored draft or the old version itself at a publish and a
rollback. Only a write of this store puts a draft in place, and each write
runs A2, so a stored manifest holds such a target only from before REL-R4a.

**The slug.** Since WS-STU A3b-2 only ``apps_org_slug_key`` (org and slug)
is unique, so a slug that org A holds never blocks a package of org B. The
slug of a package is ``<manifest id>-<8 hex digits of the new id>``. When the
slug is taken in the own org anyway, the INSERT writes nothing (``ON CONFLICT
DO NOTHING``), and the store tries a new id. The clause names no column. No
refusal names the slug of another org. The slug never changes after the INSERT, and so the
manifest id never changes either: :func:`update_manifest` refuses a new id.

**Private and a draft.** A new package has ``visibility = 'private'``,
``status = 'draft'`` and ``workspace_path = ''``, because it has no files. No
function here changes the visibility or the format. Only :func:`publish_version`
and :func:`rollback` change the status, and only to ``live``. The trigger
``apps_format_fixed`` refuses a change of ``format`` on the database too.

**Versions (A4).** :func:`publish_version` and :func:`rollback` write
``app_versions``. A version row holds the manifest, ``bundle_html = ''`` and
``bundle_sha256``, the SHA-256 of the manifest JSON text from
:func:`check_manifest`. The store never deletes a version row, and it never
writes the manifest, the bundle or the hash of a version again, so history is
append-only. The one exception is the review of J2 (below). Both functions
lock the package row first
(``FOR UPDATE``), so two writers get N and N+1. ``UNIQUE (app_id, version)``
is the backstop. Each writes its ``app_audit`` row in the same transaction.
⚠️ A package skips the App Workshop review: no function here calls
``record_app_audit`` or proposes ``app.publish_review``. The organization
approval is J2. The install is WS-PKG, and ``apps.live_version`` is only the
pointer of the author.

**The save history (G17).** ``studio_draft_revisions`` holds each save of
a draft: the whole manifest, its hash, a diff, a message and the author. The
migration that adds the table (596 at merge) owns its schema. Each writer of
a draft takes a required ``author`` keyword with no default, so a new caller
cannot skip the history by mistake (R7). :func:`create_package`,
:func:`update_manifest` and :func:`rollback` append a revision in the same
transaction. Only a caller that the spec exempts passes :data:`NO_HISTORY`:
:func:`persist_tool`, because a stored tool keeps no draft (D187).
:func:`revert_to_revision` appends a NEW revision, so a revert loses none.
:func:`publish_version` names a revision by default (``name_revision``): the
version row holds the number of the revision whose manifest it published in
``app_versions.draft_revision``. When no revision holds the draft, the
publish first writes a ``system`` revision under the same row lock. A NULL
there is a version from before G17, or a stored tool. The store never updates
or deletes a revision. ``tests/unit/test_studio_draft_revisions_r8.py`` runs
this SQL on a real Postgres.

**The files of a tool version (SBX-5a).** ``agent_sandbox.md`` §12.6,
decision 1. The migration that adds ``app_versions.files`` is 534 (520 at build).
A version may hold the files of a stored user tool: ``files`` is one JSON
object of path to text, and ``files_sha256`` is the SHA-256 of
:func:`files_text` (sorted keys, no whitespace). :func:`publish_version`
takes ``files`` and computes the hash itself. It never takes a hash from a
caller, so a caller cannot store a hash that does not match. With no files,
both columns stay NULL. :func:`rollback` copies both columns from the old
version in the INSERT itself, so the copy is the stored value. The CHECK
``app_versions_files`` and the trigger ``app_versions_files_fixed`` hold the
same rules on the database.

**The persist of a built tool (SBX-5b3, task 4294).** ``agent_sandbox.md``
§12.6 decisions 3 and 18. :func:`persist_tool` runs :func:`create_package`,
:func:`publish_version` with the files, and the move of the gap row from
``no_match`` to ``built`` with the new package id
(``tool_gaps.set_gap_outcome``). All three run in the caller's one tenant
session, so a fault of any one rolls back all three. A gap row that does not
move raises :class:`ToolPersistRefused`, and the caller's transaction then
writes nothing. ``acb_skills.user_tool_build`` is the one caller, after a
smoke pass, a good first run and the gates of decisions 16, 19 and 20.

**The read of a stored tool (SBX-5b4, task 4295, and SBX-6b, task 4800).**
``agent_sandbox.md`` §12.6 decisions 14 and 15, and §12.7 decisions 5 and 6.
:func:`runnable_tool_files` is the ONE read of the version that a member
runs. It reads in the caller's one tenant session, in this order:

1. The owner runs ``apps.live_version`` (:data:`_LIVE_FILES_SQL`, which
   filters on ``owner_email``).
2. A member who is not the owner, with their OWN active private install of
   the package (the repair pin), runs the version of that install. It needs
   ``published_by`` = the member, or ``review_status`` = ``approved``.
   SBX-12c (owner answer q1a, 2026-12-10): the pin runs only while another
   active install still reaches the member, and only while its version is
   above that install's version. "That install" is the widest install that
   reaches the member, and it ends the pin only when it is approved and at
   or above the version of the pin (the build notes of §12.12). Else branch
   3 decides.
3. Else the widest active install that reaches the member
   (``package_host/resolve.reaching_installs`` and ``widest_per_app``, so a
   share with people counts). Its version must be ``approved``.
4. Anything else answers None (``not_found``).

Branches 2 and 3 run only while :func:`tool_share_open` holds the bound org
(the allow list ``user_tool_share_orgs``, gate SBX-G7). With the list empty,
only the owner runs a tool. A paused or archived package, and a reaching
install that is not active, give ``paused`` or ``archived``. A version that
is not approved gives ``not_approved``. The answer names no owner: the
caller runs the tool with its own run row and its own capability, so a share
shares code, never authority. ``run_tool`` of ``acb_skills.user_tool_build``
calls it, and so does the reuse sentence of ``orchestrator/tool_gap_path.py``.
``run_tool`` refuses a paused package, an archived package and a live
version with no files, and it checks the hash of the files again before
each run.

**The approval for the org (J2, PKG-11b-2).** The owner decided on
2026-11-07 (task 2174) that ``app_versions.review_status`` records it, and
that this store writes it. ``package_host.md`` §6.2 holds the rules.
:func:`request_org_approval`, :func:`approve_version` and
:func:`reject_version` move the state of ONE version along
:data:`REVIEW_MOVES`: ``auto`` to ``pending``, then ``pending`` to
``approved`` or ``rejected``. ``_REVIEW_MOVE_SQL`` is the one UPDATE of
``app_versions``. It sets ``review_status`` only, and it names the bound
org, the package, the version and the expected state. Each move reads the
version row ``FOR UPDATE`` first, and the UPDATE must change exactly one
row, or :class:`ApprovalConflict` raises. Each move writes ONE ``app_audit``
row (op :data:`REVIEW_OP`) in the same transaction. The owner of the package
asks. The publisher of the version and the owner of the package cannot
approve it (PKG-Q10). The caller passes ``can_publish``, the check of
``studio:publish`` that the route makes, because a store does not read
rights. The routes of J2b-1 (``routes/studio/packages.py``) call the three
moves, and :func:`list_pending_versions` is the read of an approver: the
``pending`` versions of the bound org, each with its full manifest, with no
member filter. The chat twins are not built (J2b-3). The App
Workshop review (``routes/apps/publish.py``, ``routes/apps/tools.py``) is a
separate path for a ``code`` app, and this store does not reuse it.

**The delete (A5c-1).** :func:`delete_preview` counts what a delete takes
and gives :func:`confirm_token` of the counts. :func:`delete_package` is one
step in the caller's transaction: the package row ``FOR UPDATE`` first, then
the org lock of the object store (``objects_store.lock_org``), the one lock
order of a publish. The first step of a call checks the token under both
locks, and raises :class:`CountsChanged` for a stale one. Each later step
checks the object names of that preview. Then the step purges at most one
chunk of change history (``objects_store.purge_record_changes``, C4a-1),
and then at most one chunk of records (``objects_store.purge_records``). A
full chunk of history keeps the package for a next step. The purge stops at
the end of the call. A full chunk ends the step, and the caller commits, so
no lock stays between two steps. The last step of a call that leaves
records writes a partial audit row (op :data:`PARTIAL_OP`) in its own
transaction, so each record that a call removes has an audit row. A step
that finds fewer records than the chunk deletes the ``apps`` row (the one
``DELETE FROM apps`` of a package) and writes the ``app_audit`` row through
:func:`_audit` in the same transaction. The foreign keys cascade to the
versions, the objects, the fields, the hot rows, the installs, the
contributions, the grants, the files, the pins and the data. So the store
still holds no statement that updates or deletes a version row.
``app_audit`` has no foreign key, so its rows stay.

**The admin path of a delete (A5c-2).** :func:`delete_preview`,
:func:`delete_package` and :func:`record_partial` take ``as_admin``. The
route sets it, never a body: only for a holder of ``admin:members:manage``
who does not own the package. With ``as_admin`` the store reads the package
of ANY owner in the bound org (:data:`_ADMIN_GET_SQL`). Then it checks that
the owner has no active ``app_user`` row in the bound org
(:data:`_OWNER_ACTIVE_SQL`), under the row lock of each step. An active
owner raises :class:`OwnerActive` on the preview and on the first step of a
call, and nothing changes. A later step ends the call with the partial row
(``owner_active``). The owner filter of each other statement holds the owner
of the row, so the counts, the purge and the ``DELETE FROM apps`` are those
of A5c-1. Each audit row names the admin as ``user_email``, with ``by:
"admin"``, ``admin`` and ``owner`` in the detail. :func:`admin_may_delete`
is the precheck of the route: a read with no lock.

**The lock of an install (PKG-8b).** :func:`lock_for_install` holds the
package row ``FOR KEY SHARE`` and reads ``live_version`` and the pause
(``paused``, J2b-1). The install route
of WS-PKG calls it before the install store, so its lock order is the order
of a publish: the ``apps`` row, then the org lock of the install store.

**The kill switch (J3a).** :func:`pause_package` and :func:`resume_package`
hold the only writes of ``apps.paused_at`` and ``apps.paused_by`` (the file
that adds them is 412 at build). Each locks the ``apps`` row ``FOR UPDATE``,
then moves each install of the package through the install store
(``package_host/store.pause_install`` and ``resume_install``), then writes
its ``app_audit`` row through :func:`_audit`, all in the caller's
transaction. A pause is not a status: the draft, the versions and
``apps.status`` stay, and a publish keeps the pause. ⚠️ The two functions
find a package of any member of the bound org, because an admin stops a
package (``ai_studio.md`` §9 item 7). The store does not decide who may
call. No route calls them yet.

**The draft files (G8a, task 4857).** ``ai_studio_rows/G8.md`` section G8a.
The draft of a package may hold TS and TSX files in ``apps.draft_files``, with
``apps.draft_files_sha256`` (the file that adds them is 592 at build). The
CHECK ``apps_draft_files`` holds the shape of 534 on the database.
:func:`save_draft_files` is the one writer and :func:`get_draft_files` the
one reader. Only the owner reads and writes them. Each save locks the row,
checks the hash, calls the code-right gate (``code_right.code_refusal``) in
the same session before the write, then checks the paths, the limits and the
key shapes (:func:`holds_key_shape`, the key-shaped subset of the one list).
``_PACKAGE_COLUMNS`` does not name the files, so
:func:`get_package` and :func:`list_packages` never carry them, and
:func:`update_manifest` never touches them. The draft and publish of a
manifest never read the code right (J7a, acceptance 9). An empty map clears
the draft with no gate (G8b decision 4).

**The publish and rollback of the draft files (G8b, task 4858).**
``ai_studio_rows/G8.md`` section G8b. :func:`publish_version` reads the
draft files under its row lock. When they are set, it asks the gate again in
the same session, runs :func:`check_draft_files` again and writes the files
and their hash into version N+1, still ``auto``. :func:`rollback` writes the
files of its target back into the draft in SQL, after the gate for a target
with TS files. :func:`is_tool_version` is the one predicate of a tool
version: a publish refuses TS files on a stored tool, and
:func:`runnable_tool_files` hides a version that is not a tool version.
:func:`approve_version` refuses a version with TS files (decision 5). CE-4a
opens a version of modules only, with the flag and ``files_sha256``. Only :func:`get_draft_files`,
``_write_draft_files``, :func:`publish_version`, :func:`rollback` and
:func:`revert_to_revision` name the gate.

**A module (CE-3a, task 4957).** ``ai_studio_rows/CE-3.md`` section CE-3a.
The path rule takes ``modules/<name>/<file>`` (:func:`is_module_path`).
:func:`merge_module_files` is the one writer of a module: it merges the five
files into the draft under ``based_on``, as a ``mira`` revision. A member
save must keep each module file byte-equal (:class:`ModuleReadOnly`).
Publish copies a module into the version as inert source, and
:func:`runnable_tool_files` runs none.

**Approve with code (CE-4a, task 5044).** ``ai_studio_rows/CE-4.md``,
section CE-4a decisions. With *code_approval* True, :func:`request_org_approval`
and :func:`approve_version` take a version whose files are all module files
(:func:`only_module_files`). The approve then needs the ``files_sha256`` that
:func:`tool_version_for_review` gives, compared under the row lock. The route
reads the flag ``STUDIO_CODE_APPROVAL_ORGS``, and this store reads no flag.
A version with any other file keeps :data:`SCREEN_REVIEW_WAITS`.

**Approve and read a screen (L1b, task 4877).** ``ai_studio_rows/L1.md``,
section L1b, decisions D3 and D4. With *code_approval* and *code_screens*
both True, the approve also takes a version whose files are each a module
file, :data:`AGENTS_FILE` or a source file (:func:`is_source_file`, L1b-2
D9: each ``.ts`` or ``.tsx`` file outside ``modules/``), under the same CE-4a
hash rule. The route reads ``STUDIO_CODE_SCREENS_ORGS``.
:func:`approved_screen_files` is the viewer read: the screen files
(:func:`is_screen_source`) and the stored hash of ONE approved version, with
no owner filter.

**The approval at each scope (SBX-6c, ``agent_sandbox.md`` §12.7 decisions
7 and 11).** :func:`lock_for_install` also reads the review state of the
live version, and whether it holds files (:class:`InstallTarget`). A package
whose live version holds files is a code package, and
:attr:`InstallTarget.approval_required` is the one rule of its group install
and its share with people. :func:`tool_version_for_review` is the read of
the approver: the files, the scopes, the packages and the last 5 runs of one
``pending`` version, or of a version that only its owner approved
(STU-CF-1a), for a holder of ``studio:publish`` only.

**The solo org install (STU-CF-1a, owner "yes go", 2026-12-07).**
:func:`self_approve_for_org` lets the owner approve their own ``auto`` or
``pending`` version for the org, in the org install only, while the route
reads ``STUDIO_SELF_INSTALL_ORGS``. It is the ONE exemption from PKG-Q10:
:func:`approve_version` and :func:`review_for_account` still refuse the
owner and the publisher. A tool version takes no self move, and a version
with code files needs the code flags of an approve by another holder. While
a reject of another holder is not lifted by an approve of a higher version,
no self move runs (:func:`_other_rejected`). A version that only its owner approved
shows in :func:`tool_version_for_review`, and :func:`review_for_account`
needs its ``files_sha256`` (:func:`_self_reviewed`).

**Not here.** No UI. Install is WS-PKG. The routes are
``routes/studio/packages.py`` (A5, A5c-1 and A5c-2), which runs no SQL of
its own. The chat tool of a delete is ``acb_skills.studio_tools``
(``studio_delete_package``, A5c-2).
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import inspect
import json
import math
import re
import unicodedata
import uuid
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.app_manifests import crm_objects
from acb_common.bounded_diff import Budget, TooFar, unified_diff
from acb_common.brand import branded
from acb_common.secret_shapes import (
    CODE_KEY_SHAPES,
    holds_code_key_shape,
    looks_like_secret,
)
from acb_common.studio_fields import RESTRICTED
from acb_common.studio_folder import split_folder, tree_sha
from acb_common.studio_limits import LIMIT_EXCEEDED, check_source_size
from acb_common.studio_manifest import (
    SCREEN_NAME,
    ManifestError,
    OutsideReads,
    copy_allowed,
    core_read_problems,
    ever_exported,
    held_targets,
    manifest_hash,
    outside_reads,
    validate_manifest,
)

# PUB-2a. The path and size rules live in ``acb_common.studio_paths``. The
# store keeps each name as an attribute, because the routes, the build and
# the tests read them as ``packages_store.<name>``. A ``noqa`` line is a
# name that only those callers read.
from acb_common.studio_paths import (
    AGENTS_FILE,  # noqa: F401
    FILE_EXTENSIONS,  # noqa: F401
    LISTING_FILE,  # noqa: F401
    MAX_FILE_PATH_CHARS,  # noqa: F401
    MAX_FILE_PATH_DEPTH,  # noqa: F401
    MAX_FILES_BYTES,  # noqa: F401
    MAX_MANIFEST_BYTES,
    MODULE_FILES,
    MODULE_NAME,  # noqa: F401
    MODULE_PATH_TEXT,
    MODULES_DIR,
    SCREENS_DIR,  # noqa: F401
    WINDOWS_RESERVED,  # noqa: F401
    StudioPathError,
    _good_module_name,
    check_file_paths,
    check_files_text,
    code_paths,
    is_module_path,
    is_screen_source,
    is_source_file,  # noqa: F401
    only_code_files,
    only_module_files,  # noqa: F401
)
from acb_common.studio_sensitivity import field_reads, levels_over, read_problems
from acb_skills.hidden_text import hidden_problem
from sqlalchemy import text

from gateway.package_host.sharing import OTHERS_SEE_THE_INSTALL
from gateway.studio import assets_store as assets_store
from gateway.studio import code_right, data_backups, objects_store, tool_gaps

_log = get_logger("gateway.studio.packages_store")

#: The value of ``apps.format`` for a Studio package.
FORMAT = "manifest"
#: L1b D1. The ``screen`` of a ``code`` view. ``acb_common.studio_manifest``
#: owns the grammar. The client finds its file (L1b-2 D9).
SCREEN_NAME_RE = re.compile(SCREEN_NAME, re.ASCII)
#: G8a. The kind of the limits of ``acb_common.studio_limits`` for a draft file.
FILES_LIMIT_KIND = "browser"
#: A float of this size or more is refused. See :func:`first_bad_value`.
MAX_FLOAT = 1e15
#: The tries of a new id when the slug is taken.
SLUG_TRIES = 3
#: The hex digits of the new id in the slug.
SLUG_HEX = 8
#: The refusal of an ``update_manifest`` that changes the manifest id.
ID_FIXED = "The manifest id cannot change. Create a new package."

#: OPM-1b. The owner and the slug of the anchor row of a system package start
#: with this prefix (:func:`system_owner`). The prefix is the marker of a
#: system package, not the manifest kind: a member manifest may say ``kind:
#: system``. :func:`create_package` refuses a member with the prefix (guard
#: 2), and no admin read returns such a row (guard 1).
SYSTEM_OWNER_PREFIX = "system:"
#: Guard 1 in SQL: the admin path of a delete never reads a system package.
#: ``packages_admin_list._SQL`` holds the same filter on its alias.
SYSTEM_OWNER_FILTER = "owner_email NOT LIKE 'system:%'"
#: The refusal of a member with the reserved prefix (guard 2).
RESERVED_OWNER_TEXT = "An owner that starts with system: is reserved for a system package."

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_PACKAGE_COLUMNS = (
    "id::text, slug, name, description, owner_email, visibility, status, "
    "manifest, live_version, created_at, updated_at, paused_at, paused_by"
)

#: A taken slug makes no row. The store then tries a new id.
_CREATE_SQL = (
    "INSERT INTO apps (id, slug, name, description, owner_email, visibility, "
    "status, manifest, workspace_path, format) "
    "VALUES (CAST(:id AS uuid), :slug, :name, :desc, :m, 'private', 'draft', "
    "CAST(:manifest AS jsonb), '', 'manifest') "
    "ON CONFLICT DO NOTHING "
    f"RETURNING {_PACKAGE_COLUMNS}"
)

#: The lock of one create from a template (STU-K1a): the bound org, the
#: member and the manifest id, until the transaction ends. The idiom of
#: ``objects_store._ORG_LOCK_SQL``. The first column is false when no tenant
#: is bound, and then the lock key is NULL and Postgres takes no lock.
_CREATE_LOCK_SQL = (
    f"SELECT {_BOUND_ORG} IS NOT NULL, pg_advisory_xact_lock(hashtextextended("
    f"'studio_package_create:' || CAST({_BOUND_ORG} AS text) || ':' || :m || ':' || :mid, 0))"
)

#: The longest wait for the create lock, in milliseconds. It covers one
#: publish of a template. Past it the caller gets ``StoreBusy`` (503).
CREATE_LOCK_WAIT_MS = 5_000

_GET_SQL = (
    f"SELECT {_PACKAGE_COLUMNS} FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid)"
)

_LIST_SQL = (
    f"SELECT {_PACKAGE_COLUMNS} FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m ORDER BY updated_at DESC, id"
)

#: STU-RUN-2 (task 6019). The packages of the member that have a published
#: version, with the manifest of THAT version in the place of the draft.
_LIVE_LIST_SQL = (
    "SELECT a.id::text, a.slug, a.name, a.description, a.owner_email, a.visibility, a.status, "
    "v.manifest, a.live_version, a.created_at, a.updated_at, a.paused_at, a.paused_by "
    "FROM apps a JOIN app_versions v ON v.organization_id = a.organization_id "
    "AND v.app_id = a.id AND v.version = a.live_version "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m ORDER BY a.updated_at DESC, a.id"
)

#: BRAIN-10b. Each app of the bound org that opts an object in to the search by meaning, by its
#: LIVE version: the owner, the version, and only the parts of the manifest that the sweep reads.
#: An archived app gives no row. A paused one does, so its vectors stay.
_MEANING_APPS_SQL = (
    "SELECT a.id::text, a.owner_email, a.live_version, a.paused_at IS NOT NULL, "
    "jsonb_build_object('shell', jsonb_build_object('search', v.manifest #> '{shell,search}'), "
    "'objects', o.found) "
    "FROM apps a JOIN app_versions v ON v.organization_id = a.organization_id "
    "AND v.app_id = a.id AND v.version = a.live_version "
    "CROSS JOIN LATERAL (SELECT jsonb_agg(jsonb_build_object("
    "'name', x -> 'name', 'search', x -> 'search')) AS found "
    "FROM jsonb_array_elements(CASE WHEN jsonb_typeof(v.manifest -> 'objects') = 'array' "
    "THEN v.manifest -> 'objects' ELSE '[]'::jsonb END) AS x "
    "WHERE x #> '{search,semantic}' = 'true'::jsonb) AS o "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.status <> 'archived' AND o.found IS NOT NULL ORDER BY a.id"
)

#: The summary of A5: no manifest, so a list of 100 packages never loads 100
#: manifests. ``manifest_id`` is the id inside the manifest.
_SUMMARY_SQL = (
    "SELECT id::text, slug, name, description, status, live_version, created_at, "
    "updated_at, manifest->>'id', manifest->>'logo' FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m ORDER BY updated_at DESC, id"
)

#: The catalog read of B1c. One statement for all packages of the member. It
#: reads the object names and the action ids and targets with jsonb path
#: reads, so it never loads a whole manifest. ``:app`` is NULL for no filter.
_ACTIONS_SQL = (
    "SELECT id::text AS id, "
    "coalesce(jsonb_path_query_array(manifest, '$.objects[*].name'), '[]'::jsonb) AS objects, "
    "(SELECT coalesce(jsonb_agg(jsonb_build_object("
    "'id', x->'id', 'uses', x->'uses', 'title', x->'title')), '[]'::jsonb) "
    "FROM jsonb_array_elements(CASE WHEN jsonb_typeof(manifest->'actions') = 'array' "
    "THEN manifest->'actions' ELSE '[]'::jsonb END) AS x) AS actions "
    f"FROM apps WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND (CAST(:app AS uuid) IS NULL OR id = CAST(:app AS uuid)) "
    "ORDER BY updated_at DESC, id"
)

_UPDATE_SQL = (
    "UPDATE apps SET manifest = CAST(:manifest AS jsonb), name = :name, "
    "description = :desc, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid) "
    f"RETURNING {_PACKAGE_COLUMNS}"
)

#: G8a. The draft files of ONE package of the member. Only this statement and
#: the lock below read ``draft_files``: ``_PACKAGE_COLUMNS`` does not name it,
#: so a list read never carries 5 MiB more (fence:
#: ``test_the_package_reads_do_not_select_the_draft_files``).
_DRAFT_FILES_SQL = (
    "SELECT draft_files, draft_files_sha256 FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid)"
)

#: G8a. The row lock of a file save, with the stored hash. G17b: it also
#: reads the manifest and the files, because the save writes a draft
#: revision that holds the full draft.
_DRAFT_FILES_LOCK_SQL = (
    "SELECT draft_files_sha256, manifest, draft_files FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid) FOR UPDATE"
)

#: G8a. The one write of ``draft_files``. NULL for both columns clears them.
_DRAFT_FILES_UPDATE_SQL = (
    "UPDATE apps SET draft_files = CAST(:files AS jsonb), draft_files_sha256 = :sha, "
    "updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid) RETURNING draft_files_sha256"
)

_VERSION_FIELDS = (
    "version, manifest, bundle_sha256, release_notes, published_by, "
    "published_at, review_status, draft_revision")

_VERSION_INSERT_COLUMNS = (
    "INSERT INTO app_versions (app_id, version, manifest, bundle_html, "
    "bundle_sha256, release_notes, scope_set_hash, published_by, review_status, "
    "prepared, files, files_sha256, draft_revision) "
    "SELECT CAST(:id AS uuid), COALESCE(MAX(version), 0) + 1, "
    "CAST(:manifest AS jsonb), '', :sha, :notes, '', :m, 'auto', CAST(:prepared AS boolean), ")

#: One statement takes the next number, so it never reads a stale maximum.
#: The caller holds the package row lock. ``bundle_html`` is '' for a package.
#: ``:files`` and ``:files_sha`` are both NULL, or both set (SBX-5a).
#: ``:rev`` is the draft revision that the version holds (G17), or NULL.
#: ``:prepared`` is TRUE for a version that no person made live yet (STU-MCP S3d), else
#: NULL. A version row never changes, so the press writes only its ``publish`` audit row.
_VERSION_INSERT_SQL = (
    _VERSION_INSERT_COLUMNS
    + "CAST(:files AS jsonb), :files_sha, CAST(:rev AS integer) "
    "FROM app_versions WHERE app_id = CAST(:id AS uuid) "
    f"RETURNING app_id::text, {_VERSION_FIELDS}"
)

#: False for a prepared version ``v`` that nobody made live. No tab ran it and no install
#: agreed to it, so a rule about the older versions of an app leaves it out. The audit is
#: read for a prepared version only, so a save of a viewer stays cheap. A retention job on
#: ``app_audit`` must keep the ``publish`` rows.
_VERSION_WAS_LIVE = (
    "(v.prepared IS NOT TRUE OR EXISTS (SELECT 1 FROM app_audit p WHERE p.app_id = v.app_id "
    "AND p.app_version = v.version AND p.kind = 'publish'))"
)

#: The INSERT of a rollback (SBX-5a). It copies ``files`` and
#: ``files_sha256`` of version ``:from_v`` of the same package, in the
#: statement itself. RLS binds the two reads as it binds the INSERT.
#: ``:rev`` is the draft revision that the rollback wrote (G17).
_VERSION_COPY_SQL = (
    _VERSION_INSERT_COLUMNS
    + "(SELECT s.files FROM app_versions s "
    "WHERE s.app_id = CAST(:id AS uuid) AND s.version = :from_v), "
    "(SELECT s.files_sha256 FROM app_versions s "
    "WHERE s.app_id = CAST(:id AS uuid) AND s.version = :from_v), "
    "CAST(:rev AS integer) "
    "FROM app_versions WHERE app_id = CAST(:id AS uuid) "
    f"RETURNING app_id::text, {_VERSION_FIELDS}"
)

#: The paths of the files of a version as a text array, or NULL when the
#: version holds no files (G8b). The array reads the keys only, never 5 MiB
#: of text. :func:`is_tool_version` reads the answer.
_FILE_PATHS = ("CASE WHEN v.files IS NULL THEN NULL "
               "ELSE ARRAY(SELECT jsonb_object_keys(v.files)) END")

#: BRAIN-8b. The distinct ``uses`` of the actions of each version of one
#: package of the bound org.
_VERSION_USES_SQL = (
    "SELECT DISTINCT a.one ->> 'uses' FROM app_versions v "
    "CROSS JOIN LATERAL jsonb_array_elements(CASE jsonb_typeof(v.manifest -> 'actions') "
    "WHEN 'array' THEN v.manifest -> 'actions' ELSE '[]'::jsonb END) AS a(one) "
    f"WHERE v.organization_id = {_BOUND_ORG} AND v.app_id = CAST(:id AS uuid) "
    f"AND jsonb_typeof(a.one -> 'uses') = 'string' AND {_VERSION_WAS_LIVE}"
)

#: BRAIN-9c. What decides a copy, for each app of ``:ids`` of the bound org that runs now:
#: the ``exports`` of the live version, the ``exports`` of each version that was ever live (so
#: not of one that waits for a press, STU-MCP S3d), and the stored level
#: of each field that has one. A paused, an archived or a deleted app and an app of another org
#: give no row, and an app with no live version gives no live ``exports``, so the check fails
#: closed. It runs as the system, with no viewer, and :func:`copy_terms` never leaves the
#: server. The ids go as text, because a ``uuid[]`` starts a type lookup of asyncpg, and the
#: share check may start none.
_COPY_TERMS_SQL = (
    "/* copy_terms */ SELECT CAST(a.id AS text), "
    "(SELECT l.manifest -> 'exports' FROM app_versions l WHERE l.organization_id = a.organization_id "
    "AND l.app_id = a.id AND l.version = a.live_version), "
    "(SELECT jsonb_agg(DISTINCT v.manifest -> 'exports') FROM app_versions v "
    f"WHERE v.organization_id = a.organization_id AND v.app_id = a.id AND {_VERSION_WAS_LIVE}), "
    f"{objects_store.HELD_LEVELS_SQL} "
    f"FROM apps a WHERE a.organization_id = {_BOUND_ORG} "
    "AND a.id IN (SELECT CAST(i AS uuid) FROM unnest(CAST(:ids AS text[])) AS i) "
    "AND a.format = 'manifest' AND a.status <> 'archived' AND a.paused_at IS NULL"
)

#: BRAIN-9f. The two last values of :data:`_COPY_TERMS_SQL` for one app, less the version
#: ``:skip``, also while the app is paused.
_COPY_HISTORY_SQL = (
    "SELECT (SELECT jsonb_agg(DISTINCT v.manifest -> 'exports') FROM app_versions v "
    "WHERE v.organization_id = a.organization_id AND v.app_id = a.id "
    f"AND v.version <> :skip AND {_VERSION_WAS_LIVE}), {objects_store.HELD_LEVELS_SQL} "
    f"FROM apps a WHERE a.organization_id = {_BOUND_ORG} AND a.id = CAST(:id AS uuid)"
)

#: The paths of the files of version ``:v`` of a package of the member, or
#: NULL for no files (SBX-5b1, ``agent_sandbox.md`` §12.6 decision 12, G8b
#: decision 3). A publish reads the live version, and a rollback reads its
#: target. The caller holds the package row lock. No row reads as no files.
_VERSION_FILE_PATHS_SQL = (
    f"SELECT {_FILE_PATHS} "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
    "AND v.version = :v"
)

#: G17b. The files of version ``:v`` of a package of the member and their
#: hash, or NULL for no files. An authored rollback reads its target, so the
#: draft revision of the rollback holds the files that it restores. The
#: caller holds the package row lock. No row reads as no files.
_ROLLBACK_TARGET_FILES_SQL = (
    "SELECT v.files, v.files_sha256 "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
    "AND v.version = :v"
)

#: G8b. A rollback writes the files of version ``:from_v`` back into the
#: draft, in SQL, never from a caller. A version with no files clears both
#: columns. The caller holds the package row lock, and skips this statement
#: for a tool version (decision 3).
_DRAFT_FILES_ROLLBACK_SQL = (
    "UPDATE apps SET "
    "draft_files = (SELECT s.files FROM app_versions s WHERE s.app_id = CAST(:id AS uuid) "
    f"AND s.version = :from_v AND s.organization_id = {_BOUND_ORG}), "
    "draft_files_sha256 = (SELECT s.files_sha256 FROM app_versions s "
    "WHERE s.app_id = CAST(:id AS uuid) "
    f"AND s.version = :from_v AND s.organization_id = {_BOUND_ORG}), "
    "updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid)"
)

#: G8b decision 5. The paths of the files of ONE version for an approve. It
#: does not filter on the member, because an approver is not the owner. RLS
#: and the bound org scope it. The caller holds the lock of the review read.
#: CE-4a: the second column is the stored ``files_sha256``, the hash that
#: :func:`tool_version_for_review` gives the approver.
_REVIEW_FILE_PATHS_SQL = (
    f"SELECT {_FILE_PATHS}, v.files_sha256 "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.id = CAST(:id AS uuid) AND v.version = :v"
)

#: STU-CF-1a. The ``files_sha256`` of version ``:v`` of a package of the
#: member, or NULL for no files. The consent read gives it to the owner, and
#: the self approval of the org install compares it under the row lock.
_VERSION_FILES_SHA_SQL = (
    "SELECT v.files_sha256 "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
    "AND v.version = :v"
)

#: SHARE-2c-2. The objects of each version up to ``:v``, oldest first, with the parts that decide a level:
#: the fields and the rules. A manifest can leave a level out, or drop the formula that gave it, and the
#: level stays. So one manifest alone does not say it. The list starts one version before the first level,
#: and a version with the same parts as the one before it gives no row. A prepared version that nobody
#: pressed set no level (STU-MCP S3d).
_LEVEL_PARTS_SQL = (
    "WITH parts AS (SELECT v.version, (SELECT jsonb_agg(jsonb_build_object('name', o -> 'name', "
    "'rules', o -> 'rules', 'fields', o -> 'fields') ORDER BY n) "
    "FROM jsonb_path_query(v.manifest, '$.objects[*]') WITH ORDINALITY AS t(o, n)) AS objects "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
    f"AND v.version <= :v AND {_VERSION_WAS_LIVE}), "
    "steps AS (SELECT version, objects, lag(objects) OVER (ORDER BY version) AS before FROM parts), "
    "leveled AS (SELECT min(version) AS first FROM parts "
    "WHERE jsonb_path_exists(objects, '$[*].fields[*] ? (@.sensitivity != null)')) "
    "SELECT s.objects FROM steps s, leveled l "
    "WHERE s.version >= COALESCE((SELECT max(version) FROM parts WHERE version < l.first), l.first) "
    "AND s.objects IS NOT NULL AND s.objects IS DISTINCT FROM s.before ORDER BY s.version"
)

#: The live files of ONE package of the member (SBX-5b4, §12.6 decision 15).
#: Both tables name the bound org, and ``owner_email`` names the member, so a
#: package of another member or org gives no row. A package with no live
#: version gives a row with NULL files.
_LIVE_FILES_SQL = (
    "SELECT a.id::text, a.status, a.paused_at IS NOT NULL, a.live_version, "
    "v.files, v.files_sha256 "
    "FROM apps a LEFT JOIN app_versions v ON v.app_id = a.id "
    f"AND v.version = a.live_version AND v.organization_id = {_BOUND_ORG} "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid)"
)

#: One page of versions, newest first (STU-A5): at most ``:limit``, each older
#: than the cursor ``:before``.
_VERSION_LIST_SQL = (
    "SELECT v.app_id::text, v.version, NULL, v.bundle_sha256, v.release_notes, "
    "v.published_by, v.published_at, v.review_status, v.draft_revision "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
    "AND v.version < CAST(:before AS bigint) ORDER BY v.version DESC LIMIT :limit"
)

_VERSION_GET_SQL = (
    "SELECT v.app_id::text, v.version, v.manifest, v.bundle_sha256, "
    "v.release_notes, v.published_by, v.published_at, v.review_status, v.draft_revision "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid) AND v.version = :v"
)

#: A publish moves the pointer and the status. It leaves ``manifest`` as it is.
_PUBLISH_POINT_SQL = (
    "UPDATE apps SET status = 'live', live_version = :v, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid)"
)

#: A rollback overwrites the draft with the copy, and moves the pointer.
_ROLLBACK_POINT_SQL = (
    "UPDATE apps SET manifest = CAST(:manifest AS jsonb), name = :name, "
    "description = :desc, status = 'live', live_version = :v, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid)"
)

_AUDIT_SQL = (
    "INSERT INTO app_audit (app_id, app_version, user_email, kind, detail) "
    "VALUES (CAST(:id AS uuid), :v, :m, :kind, CAST(:detail AS jsonb))"
)

#: The moves of the review of one version (J2, PKG-11b-2): the name of a move
#: to its expected state and its new state. No other move exists.
REVIEW_MOVES: Mapping[str, tuple[str, str]] = {
    "request": ("auto", "pending"),
    "approve": ("pending", "approved"),
    "reject": ("pending", "rejected"),
    # STU-CF-1a: the owner approves their own version for the org, in the
    # org install only (:func:`self_approve_for_org`).
    "self_auto": ("auto", "approved"),
    "self_pending": ("pending", "approved"),
}
#: STU-CF-1a. The self move of each state that may take one.
SELF_MOVES: Mapping[str, str] = {"auto": "self_auto", "pending": "self_pending"}
#: The op of the audit row of a review move.
REVIEW_OP = "package.review"

#: The locked read of a review move: the version row ``FOR UPDATE``, with the
#: owner of its package. It does not filter on the member, because an
#: approver is not the owner. RLS and the bound org scope it.
_REVIEW_READ_SQL = (
    "SELECT v.version, v.published_by, v.review_status, a.owner_email "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.id = CAST(:id AS uuid) AND v.version = :v "
    "FOR UPDATE OF v"
)

#: The ONE UPDATE of ``app_versions``. It sets ``review_status`` and no other
#: column, of one version, only from the expected state. Fences:
#: ``test_studio_packages_store.py`` and ``test_studio_package_delete.py``.
_REVIEW_MOVE_SQL = (
    "UPDATE app_versions SET review_status = :to "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "AND version = :v AND review_status = :expected "
    f"RETURNING app_id::text, {_VERSION_FIELDS}"
)

#: The member who asked for the review of one version: the newest request row.
_REVIEW_REQUESTER_SQL = (
    "SELECT user_email FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "AND app_version = :v AND kind = 'action' AND detail->>'op' = :op "
    "AND detail->>'review' = 'pending' ORDER BY id DESC LIMIT 1"
)

#: STU-CF-1a (review P2-2). The ``source`` of the newest review row of ONE
#: version: ``self`` after a self approval of the org install, else NULL. The
#: caller holds the row lock of :data:`_REVIEW_READ_SQL`.
_REVIEW_SOURCE_SQL = (
    "SELECT detail->>'source' FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "AND app_version = :v AND kind = 'action' AND detail->>'op' = :op "
    "ORDER BY id DESC LIMIT 1"
)

#: STU-CF-1a (review P2-3, round 2). The reject guard of the self approval.
#: ``R`` is the highest version number that a member who is not the owner
#: ``:owner`` rejected. The read gives ``R`` while no member who is not the
#: owner approved a version NUMBER above ``R``. No row: no guard. An approval
#: of an org account writes ``approved`` too, so it counts under the same
#: version test. The self approval of the owner never counts. The caller
#: holds the lock of :data:`_REVIEW_APP_SHARE_SQL`.
_REJECT_GUARD_SQL = (
    "SELECT r.v FROM (SELECT max(app_version) AS v FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "AND kind = 'action' AND detail->>'op' = :op AND detail->>'review' = 'rejected' "
    "AND lower(btrim(user_email)) <> lower(btrim(:owner))) r "
    "WHERE r.v IS NOT NULL AND NOT EXISTS (SELECT 1 FROM app_audit a "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.app_id = CAST(:id AS uuid) "
    "AND a.kind = 'action' AND a.detail->>'op' = :op AND a.detail->>'review' = 'approved' "
    "AND lower(btrim(a.user_email)) <> lower(btrim(:owner)) AND a.app_version > r.v)"
)

#: STU-CF-1a (review round 2). The self approval takes the package row
#: ``FOR SHARE`` before its version row. :func:`reject_version` takes the same
#: row ``FOR NO KEY UPDATE`` first. The two modes conflict, so a reject of
#: ANOTHER version and a self approval never pass each other: the second one
#: reads what the first one wrote. An approve takes no lock on the package
#: row, so it never waits on them. It locks only its version row
#: (``FOR UPDATE OF v``). Its UPDATE does not change ``app_id``, so no FK
#: check reads ``apps``. ``app_audit`` has no FK to ``apps``
#: (``infra/postgres/114_custom_apps.sql``), so its audit INSERT reads no
#: ``apps`` row either.
_REVIEW_APP_SHARE_SQL = (
    "SELECT 1 FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND id = CAST(:id AS uuid) FOR SHARE"
)
_REVIEW_APP_LOCK_SQL = (
    "SELECT 1 FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND id = CAST(:id AS uuid) FOR NO KEY UPDATE"
)

#: The most pending versions in one read of :func:`list_pending_versions`.
#: Each row holds a manifest of at most 1 MiB, so the page stays small.
MAX_PENDING_PAGE = 20

#: The pending versions of the bound org, for a holder of ``studio:publish``
#: (J2b-1). ⚠️ The ONE read of a version that does not filter on the member,
#: because the approver is not the owner. RLS and the bound org scope it, and
#: only a ``pending`` version shows: a private ``auto`` version never shows.
#: The newest request row gives who asked and when. A read only: no lock.
_PENDING_SQL = (
    "SELECT a.id::text, a.name, a.owner_email, v.version, v.published_by, v.published_at, "
    "v.manifest, r.user_email, r.at "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    "LEFT JOIN LATERAL (SELECT user_email, at FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = v.app_id "
    "AND app_version = v.version AND kind = 'action' AND detail->>'op' = :op "
    "AND detail->>'review' = 'pending' ORDER BY id DESC LIMIT 1) r ON true "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND v.review_status = 'pending' "
    "ORDER BY v.published_at, a.id, v.version LIMIT :limit"
)

#: The longest release note, in characters.
MAX_NOTES_CHARS = 2000
#: The version column is an INT4.
MAX_VERSION = 2**31 - 1
#: The most versions in one page of :func:`list_versions`.
MAX_VERSIONS_PAGE = 100
#: The refusal of a rollback to the live version.
ROLLBACK_LIVE = "That version is already the live version."
#: The refusal of a write whose expected hash is not the hash of the stored
#: draft (STU-G1c review round 1).
DRAFT_CHANGED_TEXT = ("The draft changed after the read that this request names. Nothing was "
                      "written. Read the package again.")
#: G8b review, P2. The 409 ``draft_changed`` of a publish that names no
#: ``files_based_on`` while the draft holds files. The publish copies no file
#: that its caller did not name.
DRAFT_FILES_UNNAMED_TEXT = ("The draft holds code files, and this publish does not name "
                            "them. Nothing was published. Clear the draft files, or send "
                            "files_based_on with the hash of the draft files.")

#: The records that one step of a delete removes (A5c-1). A test makes it
#: smaller, and :func:`delete_package` reads it at each call.
DELETE_CHUNK = objects_store.PURGE_CHUNK
#: The op of the audit row of a delete.
DELETE_OP = "package.delete"
#: The op of the audit row of a call that ends with records left (202).
PARTIAL_OP = "package.delete.partial"
#: The longest wait for the ``apps`` row in a delete step, in milliseconds.
#: A publish or another delete can hold the row. Past the bound the step
#: raises ``StoreBusy``.
ROW_LOCK_WAIT_MS = 1_000
#: The longest run of one step before its decision, in seconds: the wait for
#: the ``apps`` row, the wait for the org lock and one purge. A step goes on
#: to a next step only while one more of these fits before the end of the call.
#: ⚠️ C4a-1: a step runs two purges, the change history and then the records,
#: and each stops at the end of the call. Two full purges do not fit in the
#: budget of a call of the delete route (``DELETE_BUDGET_SECONDS``). So a records
#: purge that times out after the history purge removed rows does not end the
#: call as busy. The step counts as a full chunk, and this budget check ends
#: the call with a 202 (:func:`delete_package`).
STEP_SECONDS = (ROW_LOCK_WAIT_MS + objects_store.ORG_LOCK_WAIT_MS
                + objects_store.PURGE_TIMEOUT_MS) / 1000
#: The refusal of a delete whose confirm token is not the token of now.
COUNTS_CHANGED_TEXT = ("The package changed after the preview that this request names. Nothing "
                       "was deleted. Read the new preview, then confirm it.")
#: The refusal of a later step of a call that found a new object. The earlier
#: steps of the call removed records, so the text names how many.
COUNTS_CHANGED_LATER_TEXT = ("The package changed during this delete. The delete stopped after "
                             "it removed {removed} records. Read the new preview, then confirm "
                             "it to delete the rest.")
_TOKEN_HEX = frozenset("0123456789abcdef")

#: The versions, the installs, and the installs that reach a member other
#: than the owner, of one package. An archived install reaches nobody. A
#: private install of the owner reaches another member only when the owner
#: shared it: ``sharing.OTHERS_SEE_THE_INSTALL``, the one rule, which the
#: member purge and the resolve read too. That rule names ``package_install``
#: with no alias, so the third count does too. The fourth count (PKG-8a fix
#: round 2) is the sidebar entry of the owner: a private install of the owner
#: that the resolve shows, so active and not expired. Only the delete dialog
#: reads it, so it is not in the token.
_DELETE_COUNTS_SQL = (
    "SELECT (SELECT count(*) FROM app_versions v WHERE v.app_id = a.id), "
    "(SELECT count(*) FROM package_install i "
    "WHERE i.organization_id = a.organization_id AND i.app_id = a.id), "
    "(SELECT count(*) FROM package_install "
    "WHERE package_install.organization_id = a.organization_id "
    "AND package_install.app_id = a.id AND package_install.state <> 'archived' "
    "AND NOT (package_install.scope_kind = 'private' "
    "AND package_install.scope_subject = a.owner_email "
    f"AND NOT {OTHERS_SEE_THE_INSTALL})), "
    "(SELECT count(*) FROM package_install o "
    "WHERE o.organization_id = a.organization_id AND o.app_id = a.id "
    "AND o.state = 'active' AND o.scope_kind = 'private' "
    "AND o.scope_subject = a.owner_email "
    "AND (o.ends_at IS NULL OR o.ends_at > now())) "
    f"FROM apps a WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid)"
)

#: The records that the earlier calls of a delete removed: the sum of the
#: partial rows of the package. ``app_audit`` keeps them, because it has no
#: foreign key.
_PARTIAL_TOTAL_SQL = (
    "SELECT coalesce(sum(CAST(detail->>'records_this_call' AS bigint)), 0) FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "AND kind = 'action' AND detail->>'op' = :op"
)

#: The one ``DELETE FROM apps`` of a package. The foreign keys cascade to the
#: versions, the objects, the fields, the records that are left, the hot rows,
#: the installs, the contributions, the grants, the files, the pins, the tool
#: grants and the data. ``app_audit`` has no foreign key, so its rows stay.
#: Fence: ``test_only_delete_package_deletes_a_package``.
_DELETE_SQL = (
    "DELETE FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid) RETURNING id::text"
)

#: The package *id* of ANY owner in the bound org (A5c-2). Only the admin path
#: of a delete reads it: the route passes ``as_admin`` for a holder of
#: ``admin:members:manage`` who does not own the package, and each read checks
#: the owner with :data:`_OWNER_ACTIVE_SQL` before any count or write. An App
#: Workshop app is not a package, so it answers no row. A system package
#: (OPM-1b) answers no row either: its owner is no member, so the owner check
#: would read it as "left" and let an admin delete it (guard 1).
_ADMIN_GET_SQL = (
    f"SELECT {_PACKAGE_COLUMNS} FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    f"AND {SYSTEM_OWNER_FILTER} AND id = CAST(:id AS uuid)"
)

#: True when the owner *owner* has an active ``app_user`` row in the bound
#: org (A5c-2). An invited, suspended or removed row, and no row, are not
#: active. ``app_user`` keeps one row for each person and org, matched by
#: ``lower(email)``.
_OWNER_ACTIVE_SQL = (
    "SELECT EXISTS (SELECT 1 FROM app_user "
    f"WHERE organization_id = {_BOUND_ORG} AND lower(email) = :owner "
    "AND status = 'active')"
)

#: The refusal of the admin path for the package of an active owner (A5c-2).
#: The route answers 403 ``owner_active`` with it.
OWNER_ACTIVE_TEXT = ("The owner of this app is an active member, so only the owner can "
                     "delete it. Nothing was deleted.")


class PackageStoreError(ValueError):
    """A write or a read that the store refuses before it reaches the database.

    ``errors`` holds each refusal as a JSON path and one sentence, in the
    shape of A2's :class:`~acb_common.studio_manifest.ManifestError`.
    """

    def __init__(self, message: str, errors: list[ManifestError] | None = None) -> None:
        super().__init__(message)
        self.errors: list[ManifestError] = list(errors or [])

    @property
    def paths(self) -> list[str]:
        """The JSON path of each refusal."""
        return [e.path for e in self.errors]


#: The refusal of a plain publish of a stored tool (SBX-5b1).
TOOL_PUBLISH_REFUSED_TEXT = (
    "This package is a stored tool, so a publish from the Studio cannot make its next "
    "version. A build makes it. Nothing was written.")


class ToolPublishRefused(Exception):
    """A publish with no explicit files of a package whose live version is a
    tool version (:func:`is_tool_version`). Nothing was written (SBX-5b1,
    ``agent_sandbox.md`` §12.6 decision 12, G8b decision 3).

    :func:`publish_version` raises it under the row lock, before the INSERT.
    A copy of the live files would let a manifest change go out with no smoke
    test and no package check, so the store refuses. TS draft files on a
    stored tool are refused too. A new version of a stored tool comes from a
    build only. The route answers 409 ``sandbox_tool_publish_refused``.

    CE-3a: :func:`merge_module_files` raises it too, with
    :data:`TOOL_MODULE_REFUSED_TEXT`, so a build adds no module to a stored
    tool."""


#: G8b decision 3. The one file that marks a tool version. A tool version
#: holds exactly ``PACKAGE_FILES`` of ``acb_skills.user_tool_build``. A
#: draft path ends in ``.ts`` or ``.tsx``, or is a module file under
#: ``modules/<name>/`` (:func:`check_file_paths`, CE-3a). So no version of
#: draft files holds it at the top level, and a module is never a tool.
TOOL_MARKER = "tool.json"


def is_tool_version(paths: object) -> bool:
    """True when *paths* (the files of a version as a map, or their paths as
    a list) hold :data:`TOOL_MARKER`. The ONE predicate of a tool version
    (G8b decision 3). None, text and an empty set are not a tool version."""
    if paths is None or isinstance(paths, str | bytes):
        return False
    try:
        return TOOL_MARKER in paths  # type: ignore[operator]
    except TypeError:
        return False


def holds_screen_files(paths: object) -> bool:
    """True when *paths* hold code files (:func:`code_paths`) and are not a
    tool version: the TS and TSX files of a screen (G8b). CE-3a: a module
    under ``modules/`` counts as a screen file, so approve and request fail
    closed for it. PUB-2a: ``listing.json`` (:data:`LISTING_FILE`) is not
    code, so a version of that file alone holds no screen file."""
    return len(code_paths(paths)) > 0 and not is_tool_version(paths)


class ToolPersistRefused(Exception):
    """:func:`persist_tool` found no ``no_match`` gap row of the bound org to
    move to ``built``. The caller's transaction must roll back, so no package
    and no version stay (SBX-5b3). :func:`persist_repair` raises it for each
    refusal of a repair version (SBX-12a), before any write."""


class DraftChanged(Exception):
    """The stored draft is not the draft that the caller read. Nothing was
    written. A write that names ``expected_hash`` raises it under the row lock
    (STU-G1c review round 1). The route answers 409 ``draft_changed``."""


class DraftFilesUnnamed(DraftChanged):
    """A publish of a draft that holds files named no ``files_based_on``
    (G8b review, P2). It is a :class:`DraftChanged`, so the route still
    answers 409 ``draft_changed``. Its body adds ``reason: files_unnamed``,
    so a chat tool can tell it from a race (G16a, task 4887)."""


def _expect(manifest: dict[str, Any], expected_hash: str | None) -> None:
    """Raise :class:`DraftChanged` when *expected_hash* is given and is not
    the canonical hash of *manifest* (``studio_manifest.manifest_hash``, the
    one hash of a draft). The caller holds the row lock."""
    if expected_hash is not None and manifest_hash(manifest) != expected_hash:
        raise DraftChanged(DRAFT_CHANGED_TEXT)


@dataclass(frozen=True)
class Package:
    """One Studio package: a row of ``apps`` with ``format = 'manifest'``."""

    id: str
    slug: str
    name: str
    description: str
    owner_email: str
    visibility: str
    status: str
    manifest: dict[str, Any]
    live_version: int | None
    created_at: datetime
    updated_at: datetime
    #: J3a. When the package was paused, or None when it runs. The action
    #: door refuses each action of a paused package.
    paused_at: datetime | None = None
    #: J3a. The member who paused the package, or None.
    paused_by: str | None = None


@dataclass(frozen=True)
class PackageSummary:
    """One package with no manifest (STU-A5): what a list and a limit need."""

    id: str
    slug: str
    name: str
    description: str
    status: str
    live_version: int | None
    created_at: datetime
    updated_at: datetime
    manifest_id: str
    #: STU-LOGO. The stamp of the app logo (``manifest.logo``), or "" for none.
    logo: str = ""


@dataclass(frozen=True)
class PackageActions:
    """What the catalog needs of one package (STU-B1c): the names of its
    objects, and each named action as ``(id, uses, title)``."""

    id: str
    objects: tuple[str, ...]
    actions: tuple[tuple[str, str, str | None], ...]


def _new_id() -> uuid.UUID:
    """The id of a new package. A test replaces it to force a slug clash."""
    return uuid.uuid4()


def _member(member: object) -> str:
    """The member as the store writes ``owner_email``: trimmed, lower case."""
    if not isinstance(member, str) or not member.strip():
        raise PackageStoreError("member must be a non-empty string")
    return member.strip().lower()


def _package_id(package_id: object) -> str:
    """A package id must be a UUID. A bad one fails here, not in a statement
    that would end the caller's transaction."""
    try:
        return str(uuid.UUID(str(package_id)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise PackageStoreError("package_id must be a UUID") from exc


def _refuse(path: str, message: str) -> PackageStoreError:
    return PackageStoreError(
        "The manifest is not valid.", [ManifestError(path=path, message=message)])


def _path(loc: list[Any]) -> str:
    """A JSON path in the form of A2: ``$``, ``.key`` and ``[index]``."""
    out = "$"
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out


def first_bad_value(doc: Any) -> ManifestError | None:
    """The first value, a key too, that jsonb refuses or writes longer.

    jsonb refuses the NUL character. A key that is not text is not JSON, and
    JSON would turn it into text. Postgres writes each jsonb number with all
    its digits, so a float in exponent form (1e308 becomes 309 digits) grows
    past the measured size. A lone surrogate has no UTF-8 form, and
    :func:`_manifest_text` refuses it when it encodes the text.

    Iterative. :func:`validate_manifest` runs first and bounds the depth.

    This is the ONE copy of the check. The install store of the package host
    (``package_host/store.py``) calls it for each contribution payload. That
    caller runs no :func:`validate_manifest`, so it bounds the depth first.
    """
    stack: list[tuple[Any, list[Any]]] = [(doc, [])]
    while stack:
        node, loc = stack.pop()
        if isinstance(node, str):
            if "\x00" in node:
                return ManifestError(
                    path=_path(loc), message="This text holds a NUL character. Remove it.")
        elif isinstance(node, bool) or node is None or isinstance(node, int):
            continue
        elif isinstance(node, float):
            if (not math.isfinite(node) or abs(node) >= MAX_FLOAT
                    or "e" in float.__repr__(node)):
                return ManifestError(
                    path=_path(loc),
                    message="A number must be finite and below 10^15, with no exponent.")
        elif isinstance(node, dict):
            for k, v in node.items():
                if not isinstance(k, str):
                    return ManifestError(path=_path(loc), message="Each key must be text.")
                if "\x00" in k:
                    return ManifestError(
                        path=_path(loc), message="A key holds a NUL character. Remove it.")
                stack.append((v, [*loc, k]))
        elif isinstance(node, list):
            stack.extend((v, [*loc, i]) for i, v in enumerate(node))
        else:
            return ManifestError(
                path=_path(loc), message="This value is not JSON. Use text, numbers, lists and objects.")
    return None


def _manifest_text(doc: dict[str, Any]) -> str:
    """The JSON text of a valid manifest, with the length of its jsonb text.

    The separators are those of the jsonb text form. With the value checks of
    :func:`first_bad_value`, the byte count is the count that the CHECK
    ``apps_manifest_package`` makes.
    """
    bad = first_bad_value(doc)
    if bad is not None:
        raise PackageStoreError("The manifest is not valid.", [bad])
    try:
        encoded = json.dumps(doc, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise _refuse("$", "The manifest must be plain JSON.") from exc
    try:
        size = len(encoded.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise _refuse("$", "The manifest holds a lone surrogate. Remove it.") from exc
    if size > MAX_MANIFEST_BYTES:
        raise _refuse(
            "$", f"The manifest is larger than {MAX_MANIFEST_BYTES // 1048576} MiB. Shorten it.")
    return encoded


def check_manifest(doc: object, *, held: Collection[tuple[str, str, str]] = (),
                   package_id: str | None = None) -> str:
    """Validate *doc* as a package manifest. Answers its JSON text.

    The order: an object, then :func:`validate_manifest` with no catalog
    (structure only), then the checks of the JSON text. Each refusal raises
    one :class:`PackageStoreError` with every path that A2 names. *held* is
    the held targets of the stored app (REL-R4a), as A2 reads them. *package_id*
    is the stored package of *doc*, so A2 refuses a read of its own exports (BRAIN-9a).
    """
    if not isinstance(doc, dict):
        raise _refuse("$", "A manifest is a JSON object.")
    errors = validate_manifest(doc, held=held, package_id=package_id)
    if errors:
        raise PackageStoreError("The manifest is not valid.", errors)
    return _manifest_text(doc)


def _package(row: Any) -> Package:
    manifest = row[7]
    if isinstance(manifest, str | bytes):
        manifest = json.loads(manifest)
    return Package(
        id=str(row[0]), slug=str(row[1]), name=str(row[2]), description=str(row[3] or ""),
        owner_email=str(row[4]), visibility=str(row[5]), status=str(row[6]),
        manifest=dict(manifest), live_version=None if row[8] is None else int(row[8]),
        created_at=row[9], updated_at=row[10], paused_at=row[11],
        paused_by=None if row[12] is None else str(row[12]))


def _not_a_key(path: str, key: str) -> ManifestError:
    """Main's refusal of a key that v1 does not know (``extra_forbidden`` of ``validate_manifest``)."""
    return ManifestError(path=path, message=f"`{key}` is not a v1 manifest key. Remove it.")


def dark_key_errors(manifest: Any, stored: Any, open_keys: Mapping[str, bool] | None = None) -> list[ManifestError]:
    """The keys that a save of an org off their flag may not ADD (STU-LAND, task 5554).

    *open_keys* names each gated key and whether the org may add it. A key that it does not name is open.
    ``samples`` follows ``STUDIO_CODE_FIRST_ORGS`` (STU-CF-R3).
    ``logo`` follows ``STUDIO_LOGO_ORGS`` (STU-LOGO).
    ``assets`` follows ``STUDIO_ART_ORGS`` (STU-ART).
    Off, a key that the stored draft does not hold with the same value
    gets main's refusal of an unknown key, so an org that is off sees main's check. A key that the
    stored draft already holds, with the same value, passes: a save after a flip to off keeps working,
    and it widens nothing. The callers that take input pass the flags of the bound tenant
    (``routes/studio/packages.py``)."""
    out: list[ManifestError] = []
    if not isinstance(manifest, dict):
        return out
    before = stored if isinstance(stored, dict) else {}
    keys = open_keys or {}
    if keys.get("logo", True) is False:
        out.extend(_new_logo(manifest, before))
    if keys.get("assets", True) is False:
        out.extend(_new_assets(manifest, before))
    if keys.get("samples", True) is False:
        out.extend(_new_samples(manifest, before))
    return out


def _new_samples(manifest: dict[str, Any], before: dict[str, Any]) -> list[ManifestError]:
    """Main's refusal for each object whose ``samples`` the stored draft does not hold as they are."""
    out: list[ManifestError] = []
    kept = {o.get("name"): o for o in before.get("objects") or [] if isinstance(o, dict)}
    for i, o in enumerate(manifest.get("objects") or []):
        if not (isinstance(o, dict) and "samples" in o):
            continue
        old = kept.get(o.get("name")) or {}
        if not ("samples" in old and old.get("samples") == o.get("samples")):
            out.append(_not_a_key(f"$.objects[{i}].samples", "samples"))
    return out


def _new_logo(manifest: dict[str, Any], before: dict[str, Any]) -> list[ManifestError]:
    """Main's refusal for a ``logo`` that the stored draft does not hold with the same value."""
    if "logo" in manifest and not ("logo" in before and before.get("logo") == manifest.get("logo")):
        return [_not_a_key("$.logo", "logo")]
    return []


def _new_assets(manifest: dict[str, Any], before: dict[str, Any]) -> list[ManifestError]:
    """Main's refusal for an ``assets`` map that the stored draft does not hold as it is."""
    if "assets" in manifest and not ("assets" in before and before.get("assets") == manifest.get("assets")):
        return [_not_a_key("$.assets", "assets")]
    return []


#: STU-ART (task 6523). A save may name only a picture that the package stored.
PICTURE_UNKNOWN = "The graphic `{name}` names a picture that this app does not hold. Make it or upload it first."


def _picture_refs(manifest: Any) -> dict[str, tuple[str, str]]:
    """``{name: (stamp, kind)}`` of the ``assets`` map of *manifest*. A bad shape gives no entry:
    ``check_manifest`` refuses it."""
    found = manifest.get("assets") if isinstance(manifest, Mapping) else None
    if not isinstance(found, Mapping):
        return {}
    return {str(n): (str(r.get("stamp")), str(r.get("kind")))
            for n, r in found.items() if isinstance(r, Mapping)}


async def _check_pictures(db: Any, package_id: str | None, manifest: Any, stored: Any) -> None:
    """Refuse a new stamp that the package does not hold with the same kind (STU-ART). A stamp that
    the stored draft already names passes, so a save that copies the map needs no read."""
    old = set(_picture_refs(stored).values())
    new = {n: ref for n, ref in _picture_refs(manifest).items() if ref not in old}
    if not new:
        return
    held = ({} if package_id is None else await assets_store.kinds_of(
        db, package_id=package_id, stamps=sorted({stamp for stamp, _ in new.values()})))
    errors = [ManifestError(path=f"$.assets.{name}", message=PICTURE_UNKNOWN.format(name=name))
              for name, (stamp, kind) in new.items() if held.get(stamp) != kind]
    if errors:
        raise PackageStoreError("The manifest is not valid.", errors)


def _stored_pictures(manifest: dict[str, Any], stored: Mapping[str, Any]) -> dict[str, Any]:
    """*manifest* with the ``assets`` map of the *stored* draft (STU-ART). ``manifest_hash``
    leaves the map out, so the ``based_on`` of a save cannot see a graphic that was made
    after the member read the draft. So a save of a manifest or a folder never changes it."""
    have = stored.get("assets") if isinstance(stored, Mapping) else None
    if manifest.get("assets") == have:
        return manifest
    out = {k: v for k, v in manifest.items() if k != "assets"}
    if have is not None:
        out["assets"] = have
    return out


async def _held_pictures(db: Any, pid: str, manifest: dict[str, Any]) -> dict[str, Any]:
    """*manifest* without the names whose picture the store pruned (STU-ART). A revert and
    a rollback copy the map of an old draft."""
    refs = _picture_refs(manifest)
    if not refs:
        return manifest
    held = await assets_store.kinds_of(
        db, package_id=pid, stamps=sorted({stamp for stamp, _ in refs.values()}))
    keep = {n: v for n, v in manifest["assets"].items() if n in refs and refs[n][0] in held}
    return manifest if len(keep) == len(manifest["assets"]) else {**manifest, "assets": keep}


def _same_pictures(a: Any, b: Any) -> bool:
    """True when the two manifests name the same graphics. ``manifest_hash`` leaves ``assets``
    out, so each place that asks "did anything change" asks this too (STU-ART)."""
    return _picture_refs(a) == _picture_refs(b)


def _refuse_new_dark_keys(manifest: Any, stored: Any, open_keys: Mapping[str, bool] | None) -> None:
    errors = dark_key_errors(manifest, stored, open_keys)
    if errors:
        raise PackageStoreError("The manifest is not valid.", errors)


async def create_package(db: Any, member: str, manifest: dict[str, Any], *,
                         author: Author | _NoHistory,
                         open_keys: Mapping[str, bool] | None = None) -> Package:
    """Create a package of *member* from *manifest*: private, a draft, no files.

    The name is ``manifest["name"]`` and the description is
    ``manifest["purpose"]``. The slug is ``<manifest id>-<8 hex digits>``.
    A manifest that fails :func:`check_manifest` raises
    :class:`PackageStoreError` and writes nothing.

    A member that starts with :data:`SYSTEM_OWNER_PREFIX` raises before any
    statement (OPM-1b, guard 2). Only :func:`ensure_system_package` writes a
    row of a system owner. The slug holds the manifest id, and a manifest id
    holds no ``:``, so a member slug never starts with the prefix.

    *author* is required (G17). An :class:`Author` writes revision 1 of the
    draft in the same transaction. It holds the empty map of files (G17b).
    :data:`NO_HISTORY` writes no revision, and only an exempt caller passes
    it (:func:`persist_tool`).
    """
    m = _member(member)
    if m.startswith(SYSTEM_OWNER_PREFIX):
        raise PackageStoreError(RESERVED_OWNER_TEXT)
    who = _author(author)
    encoded = await asyncio.to_thread(check_manifest, manifest)
    _refuse_new_dark_keys(manifest, None, open_keys)
    await _check_pictures(db, None, manifest, None)  # a new package holds no picture
    params = {"name": manifest["name"], "desc": manifest["purpose"], "m": m,
              "manifest": encoded}
    for _ in range(SLUG_TRIES):
        new_id = _new_id()
        slug = f"{manifest['id']}-{new_id.hex[:SLUG_HEX]}"
        row = (await db.execute(text(_CREATE_SQL), {
            **params, "id": str(new_id), "slug": slug})).first()
        if row is not None:
            package = _package(row)
            if who is not None:
                await _insert_revision(db, m, package.id, manifest, encoded, who,
                                       CREATED_TEXT, files=_NO_FILES, before=None)
            return package
    # The text names no slug, so it tells nothing of a package of another org.
    raise PackageStoreError("No free name is left for this package. Try again.")


# --- the anchor row of a system package (WS-OPS OPM-1b) ----------------------
#
# A system package is a file (``package_host.md`` §3.3). Its Studio objects
# need an ``apps`` row, because ``studio_objects.package_id`` names one
# (``323_studio_objects.sql``). So the package gets ONE row in each org: the
# owner and the slug are both ``system:<id>``, ``format = 'manifest'``, and
# the manifest is the system manifest of the objects, and then the objects
# that the org made for itself (CRX-1a). A member reads it only
# through the route of its app (the CRM product routes), and every member
# statement of this store names ``owner_email = :m``, so no member route
# reaches it. Guard 1 keeps it out of the admin paths.

#: The system manifests whose objects live in the Studio store, by package id.
SYSTEM_MANIFESTS: Mapping[str, Mapping[str, Any]] = {
    crm_objects.PACKAGE: crm_objects.MANIFEST,
}

#: The objects of each system package that join an org only on two terms
#: (CRX 10f-1). A caller of :func:`ensure_system_package` names the object in
#: *want*, which the route of a dark feature does only behind its flag. And
#: the hot budget of the org holds it. :func:`_sync_system` leaves such an
#: object out until both hold. So a dark object is never made while its flag
#: is off, and it never refuses the objects of before. An object that the org
#: holds already stays, because the sync never drops one. Fence:
#: ``tests/unit/test_crm_prices_r8.py``.
SYSTEM_WAIT_FOR_ROOM: Mapping[str, frozenset[str]] = {
    crm_objects.PACKAGE: frozenset(crm_objects.WAIT_FOR_ROOM),
}

#: The display name of the anchor row of each system package.
_SYSTEM_NAMES: Mapping[str, str] = {crm_objects.PACKAGE: "CRM"}

#: The INSERT of the anchor row. A row that the org holds makes no row: the
#: key ``apps_org_slug_key`` (org, slug) holds one row for each org. The
#: clause names no column (A3b-1).
_SYSTEM_INSERT_SQL = (
    "INSERT INTO apps (slug, name, description, owner_email, visibility, "
    "status, manifest, workspace_path, format) "
    "VALUES (:owner, :name, '', :owner, 'private', 'draft', "
    "CAST(:manifest AS jsonb), '', 'manifest') "
    "ON CONFLICT DO NOTHING"
)

#: The anchor row of one system package in the bound org.
_SYSTEM_GET_SQL = (
    "SELECT id::text, manifest FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :owner AND slug = :owner"
)

#: The id of the anchor row, for a read that needs no manifest (CRX-1a). No lock.
_SYSTEM_ID_SQL = (
    "SELECT id::text FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :owner AND slug = :owner"
)

#: A new system manifest replaces the stored one. The caller holds the row.
_SYSTEM_UPDATE_SQL = (
    "UPDATE apps SET manifest = CAST(:manifest AS jsonb), updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :owner AND slug = :owner AND id = CAST(:id AS uuid)"
)


@dataclass(frozen=True)
class SystemPackage:
    """The anchor row of a system package in the bound org."""

    id: str
    owner: str


def system_owner(package: str) -> str:
    """The owner and the slug of the anchor row of *package*: ``system:<id>``."""
    return f"{SYSTEM_OWNER_PREFIX}{package}"


#: CRX-1a (task 2734). The first letters of the name of an object that an org
#: made for itself in a system package. No object of :data:`SYSTEM_MANIFESTS`
#: starts with it, so the name alone tells the two apart. Fence:
#: ``test_crm_own_modules.py::test_no_code_object_takes_the_prefix_of_an_org``.
ORG_OBJECT_PREFIX = "m_"
#: The most objects that one org adds to one system package.
MAX_ORG_OBJECTS = 20
#: The part of :data:`MAX_MANIFEST_BYTES` that the objects of an org never take,
#: so the code objects of a later release still fit beside them.
ORG_MANIFEST_ROOM = 32 * 1024


class OrgObjectRefused(PackageStoreError):
    """The object that an org adds is not valid. ``errors`` says why."""


class OrgObjectTaken(PackageStoreError):
    """The org has an object with this label in the system package already."""


class OrgObjectsFull(PackageStoreError):
    """The org has no room for one more object in the system package."""


def is_org_object(name: object) -> bool:
    """True for the name of an object that an org made (CRX-1a)."""
    return isinstance(name, str) and name.startswith(ORG_OBJECT_PREFIX)


def org_label_key(label: object) -> str:
    """*label* in one form, so "Event  sign-up" and "event sign-up" are one. A
    character that no person sees (a joiner, a variation selector) is out of it."""
    plain = "".join(c for c in unicodedata.normalize("NFKC", str(label or ""))
                    if unicodedata.category(c) != "Cf" and not "\ufe00" <= c <= "\ufe0f")
    return " ".join(plain.split()).casefold()


def _objects_of(doc: Mapping[str, Any]) -> list[Any]:
    objects = doc.get("objects")
    return list(objects) if isinstance(objects, list | tuple) else []


def _org_objects(doc: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The objects that the org made, from the stored manifest *doc*."""
    return [dict(o) for o in _objects_of(doc)
            if isinstance(o, Mapping) and is_org_object(o.get("name"))]


def _code_hash(doc: Mapping[str, Any]) -> str:
    """The hash of *doc* with no object of the org: the part that the code owns."""
    code = [o for o in _objects_of(doc)
            if not (isinstance(o, Mapping) and is_org_object(o.get("name")))]
    return manifest_hash({**doc, "objects": code})


def _system_manifest(package: object) -> dict[str, Any]:
    manifest = SYSTEM_MANIFESTS.get(package) if isinstance(package, str) else None
    if manifest is None:
        raise PackageStoreError("No system package of that id holds Studio objects.")
    return dict(manifest)


async def read_system_package(db: Any, package: str) -> SystemPackage | None:
    """The anchor row of *package* in the bound org, or None (CRX-1a).

    A read with no lock and no write, so a path that only reads, or that
    holds the org lock already, calls it in place of
    :func:`ensure_system_package`. Raises :class:`PackageStoreError` for an
    unknown package."""
    _system_manifest(package)
    owner = system_owner(package)
    row = (await db.execute(text(_SYSTEM_ID_SQL), {"owner": owner})).first()
    return None if row is None else SystemPackage(id=str(row[0]), owner=owner)


async def ensure_system_package(db: Any, package: str, *,
                                want: Collection[str] = ()) -> SystemPackage:
    """Make sure that the bound org holds the anchor row of the system
    package *package* and its objects, as :data:`SYSTEM_MANIFESTS` says.

    *db* is a session that the caller opened with ``tenant_session()``. The
    org comes from that session, never from the caller. Each call is safe to
    repeat: two calls give one row and one set of objects.

    **The objects of the org** (CRX-1a). An org can hold objects of its own in
    the same row (:func:`add_org_object`). This function keeps each one: the
    sync gets the code objects and then the objects of the org. The flag that
    lets an org make one is not read here, so a flip to off drops nothing.

    **The fast path.** A read of the row with no lock. When the code part of
    the stored manifest has the hash of the system manifest, the objects are
    in sync: only this module writes the row, and it writes the manifest and
    the sync in one transaction. Then it answers with no lock and no write.

    **The slow path** (a new org, or a new system manifest) is
    :func:`_sync_system`. A concurrent call waits for the row at most
    :data:`ROW_LOCK_WAIT_MS`, and then ``objects_store.StoreBusy`` raises. A
    refusal of the sync raises ``objects_store.ObjectsOutOfSync``, and the
    caller's transaction rolls back, so no row stays.

    **The waiting objects** (CRX 10f-1). An object of
    :data:`SYSTEM_WAIT_FOR_ROOM` joins only when *want* names it and the org
    has room. Each other call keeps the fast path while the stored manifest
    lacks only such objects that *want* does not name.

    Raises :class:`PackageStoreError` for an unknown package."""
    manifest = _system_manifest(package)
    owner = system_owner(package)
    wanted = frozenset(want)
    row = (await db.execute(text(_SYSTEM_GET_SQL), {"owner": owner})).first()
    if row is not None and _in_step(package, _json_doc(row[1]), manifest, wanted):
        return SystemPackage(id=str(row[0]), owner=owner)
    return await _sync_system(db, package, manifest, want=wanted)


def _in_step(package: str, stored: Mapping[str, Any], manifest: Mapping[str, Any],
             wanted: frozenset[str]) -> bool:
    """True when the code part of *stored* is *manifest*, or *manifest* less
    some waiting objects that *wanted* does not name (CRX 10f-1). Reads
    nothing, so the fast path stays one statement."""
    if _code_hash(stored) == _code_hash(manifest):
        return True
    waiting = SYSTEM_WAIT_FOR_ROOM.get(package, frozenset()) - wanted
    if not waiting:
        return False
    have = {o.get("name") for o in _objects_of(stored) if isinstance(o, Mapping)}
    less = [o for o in _objects_of(manifest)
            if not (isinstance(o, Mapping) and o.get("name") in waiting and o.get("name") not in have)]
    return _code_hash(stored) == _code_hash({**manifest, "objects": less})


async def add_org_object(db: Any, actor: str, package: str,
                         entry: Mapping[str, Any]) -> tuple[SystemPackage, str]:
    """Add the object *entry* to the system package *package*, for the bound
    org only (CRX-1a, task 2734). Answers the anchor row and the name of the
    new object.

    *entry* holds ``label`` and ``fields``, and it may hold ``rules``. Its name
    is never from the caller: the server makes ``m_<12 hex digits>``. *actor*
    is the member of the session, and ``created_by`` of the object names it.

    **The lock order** is the one of a publish: the ``apps`` row ``FOR
    UPDATE``, then the org lock of the sync. The cap
    :data:`MAX_ORG_OBJECTS` and the check of the label read the row under that
    lock, so two calls at once run one after the other, and none is lost.

    Raises :class:`OrgObjectRefused` for an entry that is not valid, before
    any statement. Raises :class:`OrgObjectTaken` for a label that the org
    uses already, in any case, and :class:`OrgObjectsFull` at a cap. The
    refusals of :func:`ensure_system_package` raise too."""
    manifest = _system_manifest(package)
    made = {**entry, "name": f"{ORG_OBJECT_PREFIX}{uuid.uuid4().hex[:12]}"}
    try:
        await asyncio.to_thread(check_manifest, {**manifest, "objects": [made]})
    except PackageStoreError as exc:
        raise OrgObjectRefused(str(exc), exc.errors) from None
    # The code objects first, as the system owner makes them.
    await ensure_system_package(db, package)
    anchor = await _sync_system(db, package, manifest, add=made, actor=actor)
    return anchor, str(made["name"])


def _check_org_room(own: Sequence[Mapping[str, Any]], add: Mapping[str, Any]) -> None:
    """The label and the cap of a new object of an org. The caller holds the row."""
    key = org_label_key(add.get("label"))
    if any(org_label_key(o.get("label")) == key for o in own):
        raise OrgObjectTaken("The organization has an object with this name.")
    if len(own) >= MAX_ORG_OBJECTS:
        raise OrgObjectsFull(f"An organization makes at most {MAX_ORG_OBJECTS} of them.")


def _merged_text(doc: dict[str, Any], *, adding: bool) -> str:
    """The JSON text of the manifest *doc*: the code part and the objects of
    the org. With *adding*, a text with no room left for the code objects of a
    later release is :class:`OrgObjectsFull`.

    It checks the size and the JSON, and no rule of a manifest. The code part
    passed :func:`check_manifest` here, and each object of the org passed it
    when the org made it. A rule of a text or of a field that a later release
    makes stricter must not refuse a stored one: the org would get 503 on each
    route of the package (CRX-1a review, P3)."""
    encoded = json.dumps(doc, ensure_ascii=False)
    if adding and len(encoded.encode("utf-8")) > MAX_MANIFEST_BYTES - ORG_MANIFEST_ROOM:
        raise OrgObjectsFull("The objects of the organization have no room left.")
    return _manifest_text(doc)


async def _sync_system(db: Any, package: str, manifest: dict[str, Any], *,
                       add: Mapping[str, Any] | None = None,
                       actor: str | None = None,
                       want: frozenset[str] = frozenset()) -> SystemPackage:
    """Bring the anchor row of *package* to *manifest* plus the objects of the
    org, and the stored objects to both. The one writer of that row.

    The INSERT with ``ON CONFLICT DO NOTHING``, then the row again ``FOR
    UPDATE``, a new manifest when it differs, then
    ``objects_store.sync_objects``. That is the one lock order of a publish:
    the ``apps`` row, then the org lock. The objects of the org come from the
    row that this call holds, never from an earlier read, so no other call
    loses one. *add* is one more object of the org.

    All of it is in one SAVEPOINT. So a caller that catches a refusal and then
    commits keeps no row, no manifest and no object of a half sync."""
    owner = system_owner(package)
    encoded = await asyncio.to_thread(check_manifest, dict(manifest))
    async with db.begin_nested():
        async with objects_store.bounded_wait(db, ROW_LOCK_WAIT_MS):
            await db.execute(text(_SYSTEM_INSERT_SQL), {
                "owner": owner, "name": _SYSTEM_NAMES.get(package, package),
                "manifest": encoded})
            row = (await db.execute(
                text(_SYSTEM_GET_SQL + " FOR UPDATE"), {"owner": owner})).first()
        if row is None:
            # An App Workshop row of the org holds the slug. RLS binds the read,
            # so this is never a row of another org.
            raise PackageStoreError("The org holds another app with the slug of a system package.")
        pid = str(row[0])
        stored = _json_doc(row[1])
        own = _org_objects(stored)
        if add is not None:
            _check_org_room(own, add)
            own.append(dict(add))
        manifest = await _fitting(db, package, manifest, pid, add, want)
        doc = {**manifest, "objects": [*_objects_of(manifest), *own]}
        if manifest_hash(stored) != manifest_hash(doc):
            encoded = _merged_text(doc, adding=add is not None)
            await db.execute(text(_SYSTEM_UPDATE_SQL),
                             {"owner": owner, "id": pid, "manifest": encoded})
        # The stored objects of the org stay as they are, so the sync keeps them.
        await objects_store.sync_objects(
            db, actor or owner, package_id=pid,
            objects=[*_objects_of(manifest), *([dict(add)] if add is not None else [])],
            keep=frozenset(str(o["name"]) for o in _org_objects(stored)),
            exports=manifest.get("exports"),
            reads=field_reads(manifest.get("views"), manifest.get("actions")))
    return SystemPackage(id=pid, owner=owner)


def _hot_of(obj: Any) -> int:
    """The hot fields of one object of a manifest."""
    fields = obj.get("fields") if isinstance(obj, Mapping) else None
    return sum(1 for f in fields or [] if isinstance(f, Mapping) and f.get("hot"))


async def _fitting(db: Any, package: str, manifest: dict[str, Any], pid: str,
                   add: Mapping[str, Any] | None, want: frozenset[str]) -> dict[str, Any]:
    """*manifest* with each new object of :data:`SYSTEM_WAIT_FOR_ROOM` left
    out that *want* does not name, or that the hot budget of the org cannot
    hold (CRX 10f-1).

    The caller holds the ``apps`` row ``FOR UPDATE``, so this call takes the
    org lock next: the one lock order. Each other new object, and *add*,
    takes its room first. A waiting object that the org holds already stays,
    because the sync never drops an object. The order of the manifest decides
    between two waiting objects. A package with no waiting object reads
    nothing and answers *manifest* as it is."""
    waiting = SYSTEM_WAIT_FOR_ROOM.get(package, frozenset())
    if not waiting:
        return manifest
    await objects_store.lock_org(db)
    have = {o.name for o in await objects_store.list_objects(db, pid)}
    fresh = [o for o in _objects_of(manifest)
             if isinstance(o, Mapping) and o.get("name") not in have]
    room = await objects_store.hot_room(db) - _hot_of(add)
    room -= sum(_hot_of(o) for o in fresh if o.get("name") not in waiting)
    left_out: set[str] = set()
    for obj in fresh:
        if obj.get("name") in waiting:
            if obj.get("name") not in want or _hot_of(obj) > room:
                left_out.add(str(obj.get("name")))
            else:
                room -= _hot_of(obj)
    if not left_out:
        return manifest
    if left_out & want:
        _log.warning("studio.system.waits_for_room", package=package,
                     objects=sorted(left_out & want))
    return {**manifest, "objects": [o for o in _objects_of(manifest)
                                    if not (isinstance(o, Mapping) and o.get("name") in left_out)]}


async def set_org_object_options(db: Any, package: str, name: str, key: str,
                                 options: Sequence[str]) -> None:
    """Give the select field *key* of the object *name* that the bound org made
    a longer list of *options* (CRX-1a, the stages of a CRM module).

    The manifest and the stored field change together, in one SAVEPOINT, in the
    one lock order: the anchor row, then the org lock. A list that leaves a
    stored option out raises ``objects_store.OptionGone``, and nothing changes.
    Raises :class:`PackageStoreError` when the org made no such object."""
    _system_manifest(package)
    owner = system_owner(package)
    async with db.begin_nested():
        async with objects_store.bounded_wait(db, ROW_LOCK_WAIT_MS):
            row = (await db.execute(
                text(_SYSTEM_GET_SQL + " FOR UPDATE"), {"owner": owner})).first()
        doc = _json_doc(row[1]) if row is not None else {}
        found = next((f for o in _objects_of(doc) if is_org_object(name) and o.get("name") == name
                      for f in o.get("fields") or [] if f.get("key") == key), None)
        if row is None or found is None:
            raise PackageStoreError("The organization made no such object.")
        pid = str(row[0])
        found["options"] = list(options)
        await db.execute(text(_SYSTEM_UPDATE_SQL), {
            "owner": owner, "id": pid, "manifest": _merged_text(doc, adding=True)})
        obj = await objects_store.get_object_by_name(db, name, package_id=pid)
        if obj is None or not await objects_store.set_field_options(db, obj.id, key, options):
            raise PackageStoreError("The organization made no such field.")


def _json_doc(value: Any) -> dict[str, Any]:
    """A stored jsonb value as a dict. A driver may give the JSON text."""
    if isinstance(value, str | bytes):
        value = json.loads(value)
    return dict(value) if isinstance(value, Mapping) else {}


async def lock_create(db: Any, member: str, manifest_id: str) -> None:
    """Take the advisory lock of one create of *member* with *manifest_id* in
    the bound org, until the transaction ends (STU-K1a).

    The template route takes it first in its create session and first in its
    publish session. So two calls of one member for one template run one
    after the other, and the second one reads the package of the first. The
    wait stops at :data:`CREATE_LOCK_WAIT_MS` with ``objects_store.StoreBusy``.
    The key holds the org, so a lock of org A never blocks org B."""
    m = _member(member)
    if not isinstance(manifest_id, str) or not manifest_id:
        raise PackageStoreError("manifest_id must be a non-empty string")
    async with objects_store.bounded_wait(db, CREATE_LOCK_WAIT_MS):
        bound = (await db.execute(text(_CREATE_LOCK_SQL), {"m": m, "mid": manifest_id})).first()
    if bound is None or not bound[0]:
        raise PackageStoreError("A create needs a session bound to a tenant")


async def ever_reads(db: Any, package_id: str) -> OutsideReads:
    """BRAIN-8b. What the versions of the package *package_id* of the bound org read
    outside the package, together (``studio_manifest.outside_reads``). A prepared
    version counts from the press on (STU-MCP S3d).

    A tab can stay open on an old version after an upgrade, and the door gets
    no version from it that it can trust. So the no-save rule of a viewer asks
    each version, and not only the one that is installed now."""
    rows = (await db.execute(text(_VERSION_USES_SQL), {"id": package_id})).all()
    return outside_reads({"actions": [{"uses": str(r[0])} for r in rows]})


@dataclass(frozen=True)
class CopyTerms:
    """BRAIN-9c. What one app that runs now says of a copy of its exports."""

    #: The ``exports`` of the live version.
    live: Any
    #: The ``exports`` of each version, once each.
    every: tuple[Any, ...]
    #: The object and the key of each field that holds a level in the store now.
    levels: frozenset[tuple[str, str]]

    def allows(self, exports: Any, object_name: str) -> bool:
        """True when *exports*, the list of the live version or of the version that a member
        reads, lets another app keep the object. The marked entry holds each field that a
        version ever exported, and no such field holds a level now."""
        return self.blocks(exports, object_name) == {}

    def blocks(self, exports: Any, object_name: str) -> dict[str, str] | None:
        """BRAIN-9e. Each field that stops a copy of the object, with the cause, or None when the
        entry of *exports* has no mark. ``level``: the field holds a level now, so no version can
        allow a copy. ``older``: another version gave the field, and the marked entry leaves it
        out. The ONE rule: :meth:`allows` is "no such field"."""
        if not copy_allowed(exports, object_name, frozenset()):
            return None
        return {key: "level" if (object_name, key) in self.levels else "older"
                for key in sorted(ever_exported(self.every, object_name))
                if (object_name, key) in self.levels
                or not copy_allowed(exports, object_name, frozenset({key}))}


def _json_list(raw: Any) -> list[Any]:
    """A jsonb list of a row, as text or as a list. Each other value is an empty list."""
    found = json.loads(raw) if isinstance(raw, str | bytes) else raw
    return found if isinstance(found, list) else []


async def copy_terms(db: Any, package_ids: Collection[str]) -> dict[str, CopyTerms]:
    """The :class:`CopyTerms` of each app of *package_ids* of the bound org that runs now,
    by package id. ONE statement for all of them. An app that is not in the answer allows no
    copy (:data:`_COPY_TERMS_SQL`).

    ⚠️ It reads as the system. ``viewer.core_app`` is the one caller, and it answers a yes or a
    no. Never show a value of this answer to a viewer."""
    rows = (await db.execute(text(_COPY_TERMS_SQL), {"ids": sorted(package_ids)})).all()
    return {str(r[0]): CopyTerms(
        live=_json_list(r[1]), every=tuple(_json_list(r[2])),
        levels=frozenset((str(o), str(k)) for o, k in _json_list(r[3]))) for r in rows}


async def copy_history(db: Any, package_id: str, *, skip: int = 0) -> CopyTerms:
    """BRAIN-9f. The :class:`CopyTerms` of the app *package_id* before the version *skip*, for the
    words that its OWNER reads (``app_exports.newly_open``). It has no live version. A paused app
    has a history too, because the words are true when it runs again. The caller checked the owner."""
    row = (await db.execute(text(_COPY_HISTORY_SQL), {"id": _package_id(package_id), "skip": skip})).first()
    every, levels = (None, None) if row is None else row
    return CopyTerms(live=None, every=tuple(_json_list(every)),
                     levels=frozenset((str(o), str(k)) for o, k in _json_list(levels)))


async def get_package(db: Any, member: str, package_id: str, *,
                      for_update: bool = False) -> Package | None:
    """The package *package_id* of *member*, or None. A package of another
    member or of another org, and an App Workshop app, answer None.

    With *for_update*, the read locks the row until the transaction ends.
    """
    sql = _GET_SQL + " FOR UPDATE" if for_update else _GET_SQL
    row = (await db.execute(text(sql), {
        "m": _member(member), "id": _package_id(package_id)})).first()
    return None if row is None else _package(row)


async def list_packages(db: Any, member: str) -> list[Package]:
    """The packages that *member* owns in the bound org, newest change first."""
    rows = (await db.execute(text(_LIST_SQL), {"m": _member(member)})).all()
    return [_package(r) for r in rows]


async def list_live_packages(db: Any, member: str) -> list[Package]:
    """The packages of *member* that have a published version, newest change
    first, each with the manifest of that version (STU-RUN-2). A caller that
    reads real records for an owner takes the manifest from here, never from
    the draft of :func:`list_packages`."""
    rows = (await db.execute(text(_LIVE_LIST_SQL), {"m": _member(member)})).all()
    return [_package(r) for r in rows]


@dataclass(frozen=True)
class MeaningApp:
    """BRAIN-10b. One app of :func:`list_meaning_apps`. *manifest* holds ``shell.search`` and the
    ``name`` and the ``search`` of each object that opts in, and nothing else."""

    id: str
    owner_email: str
    version: int
    paused: bool
    manifest: Any


async def list_meaning_apps(db: Any) -> list[MeaningApp]:
    """BRAIN-10b. The apps of the bound org whose live version opts an object in to the search by
    meaning. It reads as the system, for the sweep of the vectors only."""
    return [MeaningApp(id=str(r[0]), owner_email=str(r[1]), version=int(r[2]), paused=bool(r[3]),
                       manifest=_jsonb(r[4]))
            for r in (await db.execute(text(_MEANING_APPS_SQL))).all()]


async def list_summaries(db: Any, member: str) -> list[PackageSummary]:
    """The packages that *member* owns in the bound org, newest change first,
    with no manifest. One statement. A5 counts them for the limit and finds the
    manifest id of a repeat create from them."""
    rows = (await db.execute(text(_SUMMARY_SQL), {"m": _member(member)})).all()
    return [PackageSummary(
        id=str(r[0]), slug=str(r[1]), name=str(r[2]), description=str(r[3] or ""),
        status=str(r[4]), live_version=None if r[5] is None else int(r[5]),
        created_at=r[6], updated_at=r[7], manifest_id=str(r[8] or ""),
        logo=str(r[9] or "")) for r in rows]


def _jsonb(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str | bytes) else value


async def list_package_actions(db: Any, member: str, *,
                               package_id: str | None = None) -> list[PackageActions]:
    """The objects and named actions of the packages that *member* owns in the
    bound org, in ONE statement however many packages exist. With
    *package_id*, only that package. The draft manifest is the source."""
    pid = None if package_id is None else _package_id(package_id)
    rows = (await db.execute(text(_ACTIONS_SQL), {"m": _member(member), "app": pid})).all()
    out: list[PackageActions] = []
    for row in rows:
        names = tuple(n for n in (_jsonb(row[1]) or []) if isinstance(n, str))
        named: list[tuple[str, str, str | None]] = []
        for a in _jsonb(row[2]) or []:
            if isinstance(a, dict) and isinstance(a.get("id"), str) and isinstance(a.get("uses"), str):
                title = a.get("title")
                named.append((a["id"], a["uses"], title if isinstance(title, str) else None))
        out.append(PackageActions(id=str(row[0]), objects=names, actions=tuple(named)))
    return out


# --- the app skill of a chat turn (WS-STU F10b-1) ---------------------------

#: The most app skills that one read gives: the most packages that one member
#: holds (``routes/studio/packages.MAX_PACKAGES_PER_MEMBER``).
MAX_APP_SKILLS = 100

#: The live version of each package of the member that chat may read: the rows of
#: :data:`_APP_SKILLS_SQL` and :data:`_LIVE_NAMES_SQL`.
_LIVE_OWN_SQL = (
    "FROM apps a JOIN app_versions v ON v.app_id = a.id AND v.version = a.live_version "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.owner_email = :m AND a.status <> 'archived' "
    "AND a.paused_at IS NULL AND a.live_version IS NOT NULL "
)

#: SHARE-1c-2b. The id and the live name of each of them, with a skill or with none.
_LIVE_NAMES_SQL = ("SELECT a.id::text, v.manifest->>'name' " + _LIVE_OWN_SQL
                   + "ORDER BY a.id LIMIT :lim")

#: The skill of the LIVE version of each package of the member (F10b-1). The
#: version row is the one at ``apps.live_version``, so the draft never gives a
#: skill. A paused package, an archived package and a package with no live
#: version give no row, and so does a live manifest with no ``skill`` object.
#: It reads the name of the app, the skill, and each object with its field
#: keys from that version, with jsonb reads, so no whole manifest leaves the
#: database. RLS and the org filter bind both tables (R5). F10b-2b: the last
#: column is each declared action as ``[id, uses, has_set]``. ``has_set`` is
#: true for a ``set`` that is an object with a key. No ``set`` value leaves.
_APP_SKILLS_SQL = (
    "SELECT a.id::text, v.version, v.bundle_sha256, v.manifest->>'name', v.manifest->'skill', "
    "(SELECT coalesce(jsonb_agg(jsonb_build_array(o.value->'name', ("
    "SELECT coalesce(jsonb_agg(f.value->'key' ORDER BY f.n), '[]'::jsonb) "
    "FROM jsonb_array_elements(CASE WHEN jsonb_typeof(o.value->'fields') = 'array' "
    "THEN o.value->'fields' ELSE '[]'::jsonb END) WITH ORDINALITY AS f(value, n))) "
    "ORDER BY o.n), '[]'::jsonb) "
    "FROM jsonb_array_elements(CASE WHEN jsonb_typeof(v.manifest->'objects') = 'array' "
    "THEN v.manifest->'objects' ELSE '[]'::jsonb END) WITH ORDINALITY AS o(value, n)), "
    "(SELECT coalesce(jsonb_agg(jsonb_build_array(x.value->'id', x.value->'uses', "
    "coalesce(jsonb_typeof(x.value->'set') = 'object' AND x.value->'set' <> '{}'::jsonb, false)) "
    "ORDER BY x.n), '[]'::jsonb) "
    "FROM jsonb_array_elements(CASE WHEN jsonb_typeof(v.manifest->'actions') = 'array' "
    "THEN v.manifest->'actions' ELSE '[]'::jsonb END) WITH ORDINALITY AS x(value, n)) "
    + _LIVE_OWN_SQL +
    "AND jsonb_typeof(v.manifest->'skill') = 'object' "
    "ORDER BY a.id LIMIT :lim"
)


@dataclass(frozen=True)
class AppSkill:
    """The skill of the live version of one package (F10b-1), as the chat
    turn reads it. ``objects`` is ``[[name, [key, ...]], ...]`` of the live
    manifest. ``acb_skills.skill_packs.build_app`` checks each shape."""

    package_id: str
    name: str
    version: int
    content_hash: str
    skill: Any
    objects: Any
    #: F10b-3. True for a row of ``package_host/viewer.app_skills``: the
    #: installed version of an app that the member does not own.
    viewer: bool = False
    #: F10b-2b. Each declared action of the live manifest as ``[id, uses,
    #: has_set]``. A viewer row holds none, so its skill maps no bare id.
    actions: Any = ()
    #: SHARE-1c-2b. Each declared action of a VIEWER row as ``{id, uses, set}``,
    #: with the keys of its ``set`` and no value. It says which verb runs by the
    #: id of an action only. An owner row holds none.
    declared: Any = ()


async def list_app_skills(db: Any, member: str) -> list[AppSkill]:
    """The skill of the live version of each package that *member* owns in the
    bound org, in the order of the package id (WS-STU F10b-1). At most
    :data:`MAX_APP_SKILLS`. ONE statement.

    The chat turn calls it in its own tenant session, beside
    ``skills_store.list_loadable`` (``orchestrator._tool_injection``). A
    package of another member and of another org gives no row. So does a
    paused package, an archived package, a package with no live version, and
    a live manifest with no skill. The draft never gives a skill."""
    rows = (await db.execute(text(_APP_SKILLS_SQL), {
        "m": _member(member), "lim": MAX_APP_SKILLS})).all()
    return [AppSkill(package_id=str(r[0]), name=str(r[3] or ""), version=int(r[1]),
                     content_hash=str(r[2] or ""), skill=_jsonb(r[4]), objects=_jsonb(r[5]),
                     actions=_jsonb(r[6]))
            for r in rows]


async def list_live_names(db: Any, member: str) -> list[tuple[str, str]]:
    """The id and the live name of each package that *member* owns in the bound org
    and that has a live version, not paused and not archived (SHARE-1c-2b). At most
    :data:`MAX_APP_SKILLS`. ONE statement. *member* is of the run (R5)."""
    rows = (await db.execute(text(_LIVE_NAMES_SQL), {
        "m": _member(member), "lim": MAX_APP_SKILLS})).all()
    return [(str(r[0]), str(r[1] or "")) for r in rows]


def _keep_logo(manifest: dict[str, Any], stored: Mapping[str, Any], *,
               stored_wins: bool = False) -> dict[str, Any]:
    """STU-LOGO. *manifest* with the logo stamp of the *stored* draft.

    The logo store holds ONE logo of a package (``logo_store.py``), and
    ``manifest_hash`` leaves the key ``logo`` out, so no revision and no
    version keeps an old logo. A save that names no ``logo`` keeps the stored
    stamp (:func:`update_manifest`, :func:`save_draft_tree`, PR 4187 review
    P2-1). With *stored_wins*, the stored stamp also replaces another stamp
    of *manifest*: a revert and a rollback copy an old manifest, and its old
    stamp names a logo that the store no longer holds. Answers *manifest*
    itself when nothing changes."""
    # STU-ART: a save that names no `assets` keeps the stored map. A revert and a rollback
    # copy the map of the old version, and an old version with no map keeps this one.
    if isinstance(stored, Mapping) and "assets" in stored and "assets" not in manifest:
        manifest = {**manifest, "assets": stored["assets"]}
    kept = stored.get("logo") if isinstance(stored, Mapping) else None
    if not kept:
        return manifest
    if "logo" in manifest and not stored_wins:
        return manifest
    if manifest.get("logo") == kept:
        return manifest
    return {**manifest, "logo": kept}


async def update_manifest(db: Any, member: str, package_id: str,
                          manifest: dict[str, Any], *,
                          author: Author | _NoHistory,
                          expected_hash: str | None = None,
                          message: str = "",
                          open_keys: Mapping[str, bool] | None = None,
                          set_pictures: bool = False) -> Package | None:
    """Replace the manifest of the package *package_id* of *member*.

    STU-ART: the save keeps the stored ``assets`` map and ignores the map of
    *manifest*. Only the graphics routes pass *set_pictures*.

    The name and the description follow the new manifest. The slug, the
    visibility, the status and the format do not change. Answers None when
    no package of the member has the id: then nothing changes. A manifest
    that fails :func:`check_manifest` raises before the database. One check
    waits for the row (REL-R4a): a dotted target outside the closed list
    passes only at a field where the stored draft or the live version holds
    it (:func:`_check_held`).

    The manifest ``id`` cannot change, because the slug holds it. A new id
    raises :class:`PackageStoreError` (:data:`ID_FIXED`) and writes nothing.
    The read locks the row first, so a second writer reads the kept id.

    With *expected_hash*, the stored draft must hash to it under the row lock,
    or :class:`DraftChanged` raises and nothing is written. So of two saves
    that read one draft, one writes and the other gets the refusal.

    *author* is required (G17). With an :class:`Author`, the save appends a
    draft revision in the same transaction, under the same row lock
    (:func:`_record_save`). So two saves at once get two numbers in the order
    of their commits. A save that changes nothing appends no revision.
    *message* is the text of the revision, and "" gives :data:`SAVED_TEXT`.
    :data:`NO_HISTORY` writes no revision. The revision holds the draft files
    as they are (G17b), so it holds the full draft.
    """
    m = _member(member)
    pid = _package_id(package_id)
    who = _author(author)
    note = _message(message) if who is not None else ""
    # Before the database, each check but the held targets (REL-R4a): the
    # manifest may keep each dotted target that it names, for now.
    asked = held_targets(manifest) if isinstance(manifest, dict) else frozenset()
    encoded = await asyncio.to_thread(check_manifest, manifest, held=asked, package_id=pid)
    current = await get_package(db, m, pid, for_update=True)
    if current is None:
        return None
    _expect(current.manifest, expected_hash)
    if current.manifest.get("id") != manifest["id"]:
        raise PackageStoreError(ID_FIXED, [ManifestError(path="$.id", message=ID_FIXED)])
    _refuse_new_dark_keys(manifest, current.manifest, open_keys)
    if set_pictures:
        await _check_pictures(db, pid, manifest, current.manifest)
    # STU-LOGO: a save that names no logo keeps the stamp of the stored one. The hash leaves the
    # key out, so a save that read the draft before the logo was made still passes its check.
    kept = _keep_logo(manifest, current.manifest)
    if not set_pictures:
        kept = _stored_pictures(kept, current.manifest)
    if kept is not manifest:
        manifest = kept
        encoded = await asyncio.to_thread(check_manifest, manifest, held=asked, package_id=pid)
    if asked:
        await _check_held(db, m, current, manifest, asked)
    row = (await db.execute(text(_UPDATE_SQL), {
        "m": m, "id": pid, "manifest": encoded, "name": manifest["name"],
        "desc": manifest["purpose"]})).first()
    if row is None:
        return None
    if who is not None:
        files = await _draft_files_now(db, m, pid)
        await _record_save(db, m, pid, current.manifest, manifest, encoded, who,
                           note or SAVED_TEXT, stored_files=files, files=files)
    return _package(row)


@dataclass(frozen=True)
class PackageVersion:
    """One row of ``app_versions`` for a package. ``manifest`` is None in the
    answer of :func:`list_versions`, which carries the metadata only."""

    package_id: str
    version: int
    manifest: dict[str, Any] | None
    bundle_sha256: str
    release_notes: str
    published_by: str
    published_at: datetime
    review_status: str
    #: The draft revision that the version holds (G17). None for a version
    #: from before G17, and for a stored tool, which keeps no draft (D187).
    draft_revision: int | None = None


def _version(row: Any) -> PackageVersion:
    manifest = row[2]
    if isinstance(manifest, str | bytes):
        manifest = json.loads(manifest)
    revision = row[8] if len(row) > 8 else None
    return PackageVersion(
        package_id=str(row[0]), version=int(row[1]),
        manifest=None if manifest is None else dict(manifest),
        bundle_sha256=str(row[3]), release_notes=str(row[4] or ""),
        published_by=str(row[5]), published_at=row[6], review_status=str(row[7]),
        draft_revision=None if revision is None else int(revision))


def _notes(notes: object) -> str:
    if not isinstance(notes, str):
        raise _refuse("$.notes", "The release notes are text.")
    if "\x00" in notes:
        raise _refuse("$.notes", "The release notes hold a NUL character. Remove it.")
    try:
        notes.encode("utf-8")
    except UnicodeEncodeError:
        raise _refuse("$.notes", "The release notes hold a lone surrogate. Remove it.") from None
    if looks_like_secret(notes):
        raise _refuse("$.notes", "The release notes look like a secret. Remove it.")
    if len(notes) > MAX_NOTES_CHARS:
        raise _refuse("$.notes", f"The release notes are longer than {MAX_NOTES_CHARS} characters.")
    return notes


def _version_number(version: object) -> int:
    """A version is an int from 1 to :data:`MAX_VERSION`. The refusal names no value."""
    if isinstance(version, bool) or not isinstance(version, int) or not 1 <= version <= MAX_VERSION:
        raise PackageStoreError(f"version must be an integer from 1 to {MAX_VERSION}")
    return version


def _catalog(catalog: object) -> Mapping[str, str]:
    """A missing catalog would skip the catalog checks, so it is refused."""
    if not isinstance(catalog, Mapping):
        raise PackageStoreError("catalog is required: pass a map of action id to class")
    return catalog


async def _check_held(db: Any, m: str, current: Package, manifest: dict[str, Any],
                      asked: frozenset[tuple[str, str, str]]) -> None:
    """REL-R4a. Refuse each held target of *manifest* that the stored app does
    not hold at the same field. The stored app is the stored draft and the
    live version: a draft can drop a field that the live version still holds,
    and the next save puts it back. The live version is read only when the
    draft alone does not hold each target. A refusal raises A2's errors."""
    stored = held_targets(current.manifest)
    if asked <= stored:
        return
    if current.live_version is not None:
        live = await get_version(db, m, current.id, current.live_version)
        if live is not None and live.manifest is not None:
            stored |= held_targets(live.manifest)
    if not asked <= stored:
        await asyncio.to_thread(check_manifest, manifest, held=stored)  # raises with the path of each new target
        raise PackageStoreError("The manifest is not valid.")  # pragma: no cover - A2 raised


def _view_refusals(doc: Mapping[str, Any]) -> set[tuple[str, str]]:
    """The path and the text of each refusal that a view of *doc* can get, because it reads a
    restricted field (SHARE-2c-2), or because it names a core read in a shape that the check
    took before BRAIN-8b-2. The page draws no row for such a view."""
    reads = field_reads(doc.get("views"), doc.get("actions"))
    levels: dict[str, dict[str, str]] = {}
    for r in reads:
        levels.setdefault(r.object, {})[r.field] = RESTRICTED
    return {(r.path, said) for r, said in read_problems(reads, levels)} | {
        (e.path, e.message) for e in core_read_problems(doc)}


def _check_publishable(doc: dict[str, Any], catalog: Mapping[str, str], package_id: str, *,
                       old_views: bool = False) -> str:
    """The JSON text of *doc* after :func:`check_manifest` and A2's checks WITH the catalog.

    *doc* is a stored manifest: the stored draft, or an old version for a
    rollback. So A2 takes each held target that *doc* holds (REL-R4a).

    *old_views* (STU-MCP S3c) takes a view that reads a restricted field. The field can be
    restricted since the version, and the view must not stop an undo. The door refuses that
    read, so no value opens. The next save or publish names each such view."""
    held = held_targets(doc)
    if not old_views:
        check_manifest(doc, held=held, package_id=package_id)
    errors = validate_manifest(doc, catalog=catalog, held=held, package_id=package_id)
    if errors and old_views:
        taken = _view_refusals(doc)
        errors = [e for e in errors if (e.path, e.message) not in taken]
    if errors:
        raise PackageStoreError("The manifest is not valid.", errors)
    return _manifest_text(doc)


def _sha256(encoded: str) -> str:
    """The SHA-256 of the manifest JSON text, as UTF-8 bytes."""
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _bad_files(path: str, message: str) -> PackageStoreError:
    return PackageStoreError(
        "The files are not valid.", [ManifestError(path=path, message=message)])


def files_text(files: Mapping[str, str]) -> str:
    """The canonical JSON of *files*: sorted keys, no whitespace, UTF-8 text
    as it is. ``files_sha256`` is the SHA-256 of this text. The caller
    checks *files* with :func:`check_files` first."""
    return json.dumps(dict(files), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def check_files(files: object) -> tuple[str, str]:
    """Validate the files of a tool version (SBX-5a). Answers the JSON text
    for the database and its SHA-256 (of :func:`files_text`).

    ``acb_common.studio_paths.check_files_text`` holds the rules: a map of
    path to text, no NUL character, no lone surrogate, and at most
    :data:`MAX_FILES_BYTES` bytes of jsonb text. Each refusal has the path
    ``$.files``. It names no file path and no file text.
    """
    with _path_refusal():
        encoded = check_files_text(files)
    if not isinstance(files, Mapping):  # pragma: no cover - check_files_text refused it
        raise _bad_files("$.files", "The files are a JSON object of path to text.")
    return encoded, _sha256(files_text(files))


@contextmanager
def _path_refusal() -> Iterator[None]:
    """Put a refusal of ``acb_common.studio_paths`` in a
    :class:`PackageStoreError` at ``$.files``, with the same sentence (PUB-2a)."""
    try:
        yield
    except StudioPathError as exc:
        raise _bad_files("$.files", exc.message) from exc


# --- the draft files of a package (WS-STU G8a) ------------------------------

#: G8a. The shapes of a key in code: ``CODE_KEY_SHAPES`` of the one list
#: (``acb_common.secret_shapes``). The bearer rule and the ``password=`` rule
#: of ``looks_like_secret`` are left out on purpose, because ordinary
#: TypeScript such as ``{ token: string }`` matches them. The release ingest
#: (``acb_common.app_release``) reads the same tuple. ``routes/apps/_conformance.py``
#: and ``routes/workflows/engine/graph.py`` scan code the same way.
_CODE_KEY_SHAPES = CODE_KEY_SHAPES


def holds_key_shape(text: str) -> bool:
    """True when *text* holds a key shape of :data:`_CODE_KEY_SHAPES` (G8a)."""
    return holds_code_key_shape(text)


def _paths_hold_key_shape(files: Mapping[Any, Any]) -> bool:
    """True when a path holds a key shape (G8a). The scan reads the paths as
    sent, one path to a line."""
    return holds_key_shape("\n".join(str(p) for p in files))


#: The refusal of a file body or a path with the shape of a credential. It
#: names no path and no file text.
FILE_SECRET_TEXT = ("A file or its path holds text with the shape of a key or a token. Remove "
                    "it, and keep the secret in a connection.")


#: R2 of the G16a review. The refusal of a file body with a character that no
#: person sees: a bidi control, a zero-width character or a TAG character
#: ("Trojan Source"). The ONE rule is ``acb_skills.hidden_text``. It names no
#: path and no file text.
FILE_HIDDEN_TEXT = ("A file holds a character that no person sees, such as a bidi control, a "
                    "zero-width space or a tag character. Nothing was saved. Remove it.")


class FilesLimitExceeded(Exception):
    """The draft files pass a limit of ``acb_common.studio_limits``: more
    files, or more bytes of jsonb text, than the ``browser`` kind holds.
    Nothing was written. The route answers 422 ``limit_exceeded``. :attr:`size`
    is the counted bytes, and :attr:`count` is the number of files (STU-CAP-4)."""

    code = LIMIT_EXCEEDED

    def __init__(self, code: str = LIMIT_EXCEEDED, *, size: int = 0, count: int = 0) -> None:
        super().__init__(code)
        self.size = size
        self.count = count


class CodeRefused(Exception):
    """The code-right gate (``code_right.code_refusal``) refused the member.
    Nothing was written. :attr:`code` is ``code_off`` or ``code_paused``. The
    route answers 403 with the code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


#: CE-3a. The code of :class:`ModuleReadOnly`. The route answers 409 with it.
MODULE_READ_ONLY = "module_read_only"
#: CE-3a. The refusal of a member save that changes a module.
MODULE_READ_ONLY_TEXT = ("A save must keep each file under modules/<name>/ as it is. Only a "
                         "build writes a module, after its smoke test. Nothing was saved.")


class ModuleReadOnly(Exception):
    """A member save changed, added or dropped a module file
    (:func:`is_module_path`). Nothing was written (CE-3a decision 4). So no
    module skips its smoke test (D245.8). Only :func:`merge_module_files`
    writes a module. The route answers 409 :data:`MODULE_READ_ONLY`."""

    code = MODULE_READ_ONLY


@dataclass(frozen=True)
class DraftFiles:
    """The draft files of one package (G8a). ``sha256`` is None when the
    draft has no files. ``refusal`` is the answer of the code-right gate for
    the reader: None when the reader may write the files."""

    files: dict[str, str]
    sha256: str | None
    refusal: str | None

    @property
    def writable(self) -> bool:
        return self.refusal is None


def _bad_path(message: str) -> PackageStoreError:
    return _bad_files("$.files", message)


def module_entries(files: Mapping[Any, Any]) -> dict[Any, Any]:
    """The entries of *files* whose path is a module file (CE-3a)."""
    return {k: v for k, v in files.items() if is_module_path(k)}


def _files_size(files: Mapping[Any, Any]) -> int | None:
    """The bytes of the jsonb text of *files*, or None when the text does not
    encode. Then :func:`check_files` gives the refusal."""
    try:
        return len(json.dumps(dict(files), ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError, UnicodeEncodeError):
        return None


def manifest_size(manifest: Mapping[str, Any]) -> int:
    """The bytes of the jsonb text of *manifest*, or 0 when it does not encode
    (STU-CAP-4). It is the count of :func:`_manifest_text`."""
    try:
        return _files_size(manifest) or 0
    except RecursionError:
        return 0


def _files_doc(value: Any) -> dict[str, str]:
    if value is None:
        return {}
    if isinstance(value, str | bytes):
        value = json.loads(value)
    return {str(k): str(v) for k, v in dict(value).items()}


def check_draft_files(files: object) -> tuple[str, str]:
    """The checks of the TS and TSX files of a draft, in their fixed order
    (G8a, and again at publish in G8b). The path rules
    (:func:`check_file_paths`), the limits (``check_source_size`` of the
    ``browser`` kind on the jsonb text, :class:`FilesLimitExceeded`),
    :func:`check_files`, and the key shapes (:func:`holds_key_shape`) on each
    file body and each path. Answers the JSON text and its SHA-256, as
    :func:`check_files` does. It reads no gate: the caller calls the gate
    first."""
    with _path_refusal():
        check_file_paths(files)
    if not isinstance(files, Mapping):  # pragma: no cover - check_file_paths refused it
        raise _bad_path("The files are a JSON object of path to text.")
    size = _files_size(files)
    if size is not None and check_source_size(size, len(files), FILES_LIMIT_KIND):
        raise FilesLimitExceeded(size=size, count=len(files))
    encoded, sha = check_files(files)
    if any(holds_key_shape(body) for body in files.values()) or _paths_hold_key_shape(files):
        raise _bad_files("$.files", FILE_SECRET_TEXT)
    # G16b decision F: code files take the strict mode, so a joiner next to an
    # ASCII character is refused too. The skill store keeps the plain rule.
    if any(hidden_problem(body, "$.files", strict=True) is not None for body in files.values()):
        raise _bad_files("$.files", FILE_HIDDEN_TEXT)
    return encoded, sha


async def get_draft_files(db: Any, member: str, package_id: str, *,
                          studio_held: bool | None) -> DraftFiles | None:
    """The draft files of the package *package_id* of *member*, or None (G8a).

    Only the owner reads them: a package of another member or of another
    org answers None, and the route answers its one 404 body. ``refusal`` is
    the answer of ``code_right.code_refusal`` for *member*. *studio_held* is
    the answer of ``studio/access.members_holding_studio`` that the caller
    asked BEFORE it opened *db* (J7a)."""
    m = _member(member)
    pid = _package_id(package_id)
    row = (await db.execute(text(_DRAFT_FILES_SQL), {"m": m, "id": pid})).first()
    if row is None:
        return None
    refusal = await code_right.code_refusal(db, m, studio_held=studio_held)
    return DraftFiles(files=_files_doc(row[0]), sha256=None if row[1] is None else str(row[1]),
                      refusal=refusal)


async def save_draft_files(db: Any, member: str, package_id: str, files: object, *,
                           author: Author | _NoHistory,
                           expected_hash: str | None,
                           studio_held: bool | None) -> DraftFiles | None:
    """Replace the draft files of the package *package_id* of *member* (G8a).

    The order is fixed. The row lock first (``FOR UPDATE``), with the stored
    hash, the manifest and the files. *expected_hash* must be that hash, and
    None stands for a draft with no files, or :class:`DraftChanged` raises.
    So of two saves of one hash, one writes. Then the code-right gate, in this
    session, before any write: a refusal raises :class:`CodeRefused`. Then
    the path rules (:func:`check_file_paths`), the limits
    (``check_source_size`` of the ``browser`` kind on the jsonb text,
    :class:`FilesLimitExceeded`), :func:`check_files`, and the key shapes
    (:func:`holds_key_shape`) on each file body. Then the write. An empty map
    clears both columns. Answers None, and writes nothing, when the member
    owns no such package. The store computes the hash and never takes it
    from a caller.

    G8b decision 4: an empty map writes no code, so it clears the draft with
    no call of the gate. A member who lost the right can still clear the draft
    and publish a block change. Each map that is not empty calls the gate.

    *author* is required (G17b). With an :class:`Author`, the save appends a
    draft revision that holds the manifest and the new files, under the same
    row lock (:func:`_record_save`). A clear writes one too. A save that
    changes nothing appends no revision. :data:`NO_HISTORY` writes no
    revision.

    **A module (CE-3a decision 4).** After the hash check and before the
    gate, the save compares the module files (:func:`module_entries`) of the
    stored draft and of *files*. They must be byte-equal. A change, an add or
    a drop of one raises :class:`ModuleReadOnly`, and nothing is written. So
    an empty map does not clear a draft that holds a module. Only
    :func:`merge_module_files` writes a module."""
    return await _write_draft_files(db, member, package_id, files, author=author,
                                    expected_hash=expected_hash, studio_held=studio_held,
                                    modules=False)


async def _write_draft_files(db: Any, member: str, package_id: str, files: object, *,
                             author: Author | _NoHistory,
                             expected_hash: str | None,
                             studio_held: bool | None,
                             modules: bool) -> DraftFiles | None:
    """The one write of ``draft_files`` from a caller (G8a, CE-3a). The steps
    are those of :func:`save_draft_files`. *modules* False keeps each module
    file byte-equal (:class:`ModuleReadOnly`). Only :func:`merge_module_files`
    passes True. Fence:
    ``test_studio_code_right.py::test_only_the_merge_writes_a_module``."""
    m = _member(member)
    pid = _package_id(package_id)
    who = _author(author)
    row = (await db.execute(text(_DRAFT_FILES_LOCK_SQL), {"m": m, "id": pid})).first()
    if row is None:
        return None
    stored = None if row[0] is None else str(row[0])
    if expected_hash != stored:
        raise DraftChanged(DRAFT_CHANGED_TEXT)
    if not modules and isinstance(files, Mapping):
        kept = module_entries(_draft_snap(row[2], stored).doc)
        if module_entries(files) != kept:
            raise ModuleReadOnly(MODULE_READ_ONLY_TEXT)
    # PUB-2a: listing.json is not code (code_paths). A map with no code file
    # asks no gate, as a clear asks none (G8b decision 4).
    no_code = isinstance(files, Mapping) and not code_paths(files)
    if not no_code:
        refusal = await code_right.code_refusal(db, m, studio_held=studio_held)
        if refusal is not None:
            raise CodeRefused(refusal)
    # STU-CAP-1: in a thread, because the files hold up to 5 MiB. The function is pure.
    encoded, sha = await asyncio.to_thread(check_draft_files, files)
    if not isinstance(files, Mapping):  # pragma: no cover - check_draft_files refused it
        raise _bad_path("The files are a JSON object of path to text.")
    params: dict[str, Any] = {"m": m, "id": pid, "files": encoded, "sha": sha}
    if not files:
        params["files"] = params["sha"] = None
    written = (await db.execute(text(_DRAFT_FILES_UPDATE_SQL), params)).first()
    if written is None:  # pragma: no cover - the locked row is gone
        return None
    if who is not None:
        manifest = _json_doc(row[1])
        after = _Files(dict(files), encoded, sha) if files else _NO_FILES
        await _record_save(db, m, pid, manifest, manifest,
                           json.dumps(manifest, ensure_ascii=False), who,
                           FILES_SAVED_TEXT if files else FILES_CLEARED_TEXT,
                           stored_files=_draft_snap(row[2], stored), files=after)
    return DraftFiles(files=dict(files), sha256=params["sha"], refusal=None)


#: CE-3a. The refusal of a merge into a package whose live version is a tool
#: version (:func:`is_tool_version`). It rides :class:`ToolPublishRefused`.
TOOL_MODULE_REFUSED_TEXT = (
    "This package is a stored tool, so a build cannot add a module to its draft. Nothing "
    "was written.")


def _module_name(module: object) -> str:
    """The name of a module, or :class:`PackageStoreError` (CE-3a)."""
    if not isinstance(module, str) or not _good_module_name(module):
        raise _bad_path(MODULE_PATH_TEXT)
    return module


def _module_doc(files: object) -> dict[str, str]:
    """The five files of one module as a map of file name to text, or
    :class:`PackageStoreError` (CE-3a). The map holds each name of
    :data:`MODULE_FILES` once, and no other name."""
    if (not isinstance(files, Mapping) or set(files) != set(MODULE_FILES)
            or len(files) != len(MODULE_FILES)
            or not all(isinstance(body, str) for body in files.values())):
        raise _bad_path(MODULE_PATH_TEXT)
    return {str(k): str(v) for k, v in files.items()}


async def merge_module_files(db: Any, member: str, package_id: str, module: str,
                             files: object, *, based_on: str | None,
                             studio_held: bool | None) -> DraftFiles | None:
    """Write the five files of the module *module* into the draft of the
    package *package_id* of *member*, under ``modules/<module>/`` (CE-3a
    decision 2). The ONE writer of a module file.

    *files* maps each name of :data:`MODULE_FILES` to its text, and holds no
    other name. A bad name or a bad map raises :class:`PackageStoreError`
    before any statement. *db* is ONE session that the caller opened with
    ``tenant_session(org)``, so the org comes from the seam (R5). *member*
    comes from the caller, never from a tool argument. *studio_held* is the
    answer of ``members_holding_studio`` that the caller asked BEFORE it
    opened *db*, as ``_persist`` of ``user_tool_build`` does.

    Under the package row lock, a package whose live version is a tool version
    raises :class:`ToolPublishRefused` with :data:`TOOL_MODULE_REFUSED_TEXT`.
    Then the call reads the draft files and merges. Each entry stays
    byte-equal, except the files of a module of the same name, which the new
    five replace. The path rule lets only module files live under
    ``modules/``, so that prefix holds those five files only. Then :func:`_write_draft_files` writes the merged
    map, with ``author`` :data:`MIRA_AUTHOR`, so a G17b revision holds it.
    *based_on* is ``draft_files_sha256`` of the read, and None stands for a
    draft with no files. A stale value raises :class:`DraftChanged`. The
    code-right gate, the path rules, the limits (:data:`MAX_FILES_BYTES` on
    the whole merged draft) and the key shapes apply as for a save. Each
    refusal writes nothing. Answers None, and writes nothing, when the bound
    org holds no such package of *member*. No route calls it (CE-3b does)."""
    m = _member(member)
    pid = _package_id(package_id)
    name = _module_name(module)
    built = _module_doc(files)
    current = await get_package(db, m, pid, for_update=True)
    if current is None:
        return None
    if await _live_is_tool(db, m, pid, current.live_version):
        raise ToolPublishRefused(TOOL_MODULE_REFUSED_TEXT)
    prefix = f"{MODULES_DIR}/{name}/"
    draft = await _draft_files_now(db, m, pid)
    merged = {k: v for k, v in draft.doc.items() if not k.startswith(prefix)}
    merged.update({prefix + f: body for f, body in built.items()})
    return await _write_draft_files(db, m, pid, merged, author=MIRA_AUTHOR,
                                    expected_hash=based_on, studio_held=studio_held,
                                    modules=True)


async def _live_is_tool(db: Any, m: str, pid: str, live_version: int | None) -> bool:
    """True when the live version *live_version* of the package is a tool
    version (:func:`is_tool_version`). No live version and no row read as
    False. The caller holds the package row lock. The ONE test of a stored
    tool for a module: the merge (CE-3a) and :func:`_check_restored_files`
    (CE-3c) read it."""
    if live_version is None:
        return False
    live = (await db.execute(text(_VERSION_FILE_PATHS_SQL), {
        "m": m, "id": pid, "v": live_version})).first()
    return live is not None and is_tool_version(live[0])


async def _check_restored_files(db: Any, m: str, pid: str, live_version: int | None,
                                restored: Mapping[Any, Any]) -> None:
    """The checks of the files that a revert or a rollback restores into the
    draft, *restored* (CE-3c rule B). The caller holds the package row lock, calls this
    before any write, and asks the code-right gate itself (CE-3c decision c).

    A revert and a rollback restore the module set of their target, so a
    one-step undo of a Studio build drops its module (D245.6). Only
    :func:`merge_module_files` writes a NEW module, so the history holds only
    modules that passed a smoke run (D245.8). An empty map passes. Then
    :func:`check_file_paths` runs, so a stored path that the rule of today
    refuses (``modules/x/a.ts`` from before CE-3a) raises
    :class:`PackageStoreError`. Then a map with a module under a live tool
    version (:func:`_live_is_tool`) raises :class:`ToolPublishRefused` with
    :data:`TOOL_MODULE_REFUSED_TEXT`, as the merge does. Each refusal writes
    nothing."""
    if not restored:
        return
    with _path_refusal():
        check_file_paths(restored)
    if module_entries(restored) and await _live_is_tool(db, m, pid, live_version):
        raise ToolPublishRefused(TOOL_MODULE_REFUSED_TEXT)


async def _append_version(db: Any, m: str, pid: str, encoded: str, notes: str, *,
                          files: tuple[str, str] | None = None,
                          copy_from: int | None = None,
                          revision: int | None = None,
                          prepared: bool = False) -> PackageVersion:
    """Insert version N+1. *files* is the answer of :func:`check_files`, or
    None for no files. *copy_from* copies the files of that version (a
    rollback), and then *files* must be None. *revision* is the draft
    revision that the version holds (G17), or None. *prepared* marks a version
    that waits for a person (STU-MCP S3d)."""
    params: dict[str, Any] = {
        "id": pid, "manifest": encoded, "sha": _sha256(encoded), "notes": notes, "m": m,
        "rev": revision, "prepared": True if prepared else None}
    if copy_from is not None:
        if files is not None:  # pragma: no cover - a misuse of this private helper
            raise PackageStoreError("A copy takes the files of the old version only.")
        sql = _VERSION_COPY_SQL
        params["from_v"] = copy_from
    else:
        sql = _VERSION_INSERT_SQL
        params["files"], params["files_sha"] = files if files is not None else (None, None)
    row = (await db.execute(text(sql), params)).first()
    if row is None:  # pragma: no cover - the INSERT .. SELECT always answers a row
        raise PackageStoreError("The version was not written.")
    return _version(row)


async def _audit(db: Any, m: str, pid: str, version: int | None, kind: str,
                 detail: dict[str, Any]) -> None:
    """The audit row, in the caller's transaction. It never drops an error."""
    await db.execute(text(_AUDIT_SQL), {
        "id": pid, "v": version, "m": m, "kind": kind,
        "detail": json.dumps(detail, ensure_ascii=False)})


async def publish_version(db: Any, member: str, package_id: str, notes: str, *,
                          catalog: Mapping[str, str],
                          expected_hash: str | None = None,
                          files: Mapping[str, str] | None = None,
                          files_expected_hash: str | None = None,
                          studio_held: bool | None = None,
                          name_revision: bool = True,
                          live: bool = True,
                          via: str = "") -> PackageVersion | None:
    """Publish the draft of the package *package_id* of *member* as version N+1.

    Answers None when no package of the member has the id. The call locks the
    row, reads the stored draft, and runs :func:`check_manifest` on it again.
    Then it runs A2's ``validate_manifest`` WITH *catalog*, so a colour, a px
    size, an unknown block or an action that the catalog does not serve
    raises :class:`PackageStoreError` and writes nothing.

    *catalog* maps an action id to its class letter, as
    ``routes/studio/actions.catalog_rows`` serves it (``{row["id"]:
    row["class"]}``). The caller passes it, because a store must not import
    a route module. The caller reads it BEFORE it opens the store session.

    One transaction writes the version row (``review_status = 'auto'``,
    ``scope_set_hash = ''``, ``published_by`` the member), sets
    ``apps.status = 'live'`` and ``apps.live_version = N+1``, and writes the
    ``app_audit`` row (kind ``publish``). ``apps.manifest`` stays as it is.
    No review step runs here: J2 owns the organization approval.

    With *expected_hash*, the stored draft must hash to it under the row lock,
    or :class:`DraftChanged` raises and nothing is written (STU-G1c review
    round 1). A chat publish names the draft that its approved plan names, so
    a save that lands after its read cannot go live in its place.

    With *files* (SBX-5a), the version row also holds the files of a stored
    user tool and their hash. :func:`check_files` validates them before any
    statement, and the store computes ``files_sha256``. With no *files*,
    both columns stay NULL.

    With no *files*, when the live version is a tool version
    (:func:`is_tool_version`), it raises :class:`ToolPublishRefused` under
    the row lock and writes nothing (SBX-5b1, §12.6 decision 12, G8b
    decision 3). So a plain publish never makes a version of a stored tool,
    and never copies its files. A live version of TS files does not refuse.

    **The draft files (G8b).** With no *files*, the call reads
    ``draft_files`` under the same row lock. With *files_expected_hash*,
    ``draft_files_sha256`` must equal it, or :class:`DraftChanged` raises.
    The rule is strict, as for the save: when the draft holds files and
    *files_expected_hash* is None, :class:`DraftChanged` raises with
    :data:`DRAFT_FILES_UNNAMED_TEXT` and nothing is written. So a publish
    never copies files that its caller did not name. A draft with no files
    publishes with no hash. When the draft holds code files
    (:func:`code_paths`: each file but ``listing.json``, PUB-2a), the call
    asks the code-right gate in this session before any write (*studio_held*
    is the answer of ``members_holding_studio`` that the caller asked before
    it opened *db*). A refusal raises :class:`CodeRefused`. Then
    :func:`check_draft_files` runs again on each file, then the tool rule,
    and version N+1 holds the files and their hash with ``review_status =
    'auto'``. A draft with no files never reads the gate (J7a acceptance 9).
    A draft of ``listing.json`` alone reads no gate either. An explicit
    *files* (the build of :func:`persist_tool`) reads no draft.

    With *name_revision* (the default, G17), the version names the draft
    revision whose manifest it publishes, in ``draft_revision``. When the
    newest revision does not hold the draft, the publish first writes a
    ``system`` revision of the draft (:func:`_revision_holding`). The draft is
    the pair of the manifest and the draft files (G17b), so a save that
    changed only the files gets a new revision too. The row
    lock covers the read and both writes, so no save lands between them.
    Only :func:`persist_tool` passes False, because a stored tool keeps no
    draft (D187).

    With *live* False (STU-MCP S3d) the version row exists, and the app keeps its
    live version. :func:`make_live` moves the app to it after a person approves it.

    *via* is the stamp of an outside agent (STU-MCP S1), such as
    ``mcp:claude.ai``. The audit detail names it. Empty for a person.
    """
    m = _member(member)
    pid = _package_id(package_id)
    note = _notes(notes)
    known = _catalog(catalog)
    stored = None if files is None else check_files(files)
    current = await get_package(db, m, pid, for_update=True)
    if current is None:
        return None
    _expect(current.manifest, expected_hash)
    draft_files: _Files | None = None
    if files is None:
        draft = (await db.execute(text(_DRAFT_FILES_SQL), {"m": m, "id": pid})).first()
        draft_sha = None if draft is None or draft[1] is None else str(draft[1])
        draft_files = _draft_snap(None if draft is None else draft[0], draft_sha)
        if files_expected_hash is not None and files_expected_hash != draft_sha:
            raise DraftChanged(DRAFT_CHANGED_TEXT)
        if draft_sha is not None and files_expected_hash is None:
            # The strict rule of the save: a publish that names no hash of the
            # draft files never copies them (G8b review, P2).
            raise DraftFilesUnnamed(DRAFT_FILES_UNNAMED_TEXT)
        if draft_sha is not None:
            draft_doc = _files_doc(draft[0])
            if code_paths(draft_doc):  # PUB-2a: listing.json alone is not code
                refusal = await code_right.code_refusal(db, m, studio_held=studio_held)
                if refusal is not None:
                    raise CodeRefused(refusal)
            stored = await asyncio.to_thread(check_draft_files, draft_doc)
        if current.live_version is not None:
            paths = (await db.execute(text(_VERSION_FILE_PATHS_SQL), {
                "m": m, "id": pid, "v": current.live_version})).first()
            if paths is not None and is_tool_version(paths[0]):
                raise ToolPublishRefused(TOOL_PUBLISH_REFUSED_TEXT)
    encoded = await asyncio.to_thread(_check_publishable, current.manifest, known, pid)
    revision: int | None = None
    if name_revision:
        if draft_files is None:
            draft_files = await _draft_files_now(db, m, pid)
        revision = await _revision_holding(db, m, pid, current.manifest, encoded,
                                           files=draft_files)
    version = await _append_version(db, m, pid, encoded, note, files=stored,
                                    revision=revision, prepared=not live)
    if live:
        await db.execute(text(_PUBLISH_POINT_SQL), {"m": m, "id": pid, "v": version.version})
    detail: dict[str, Any] = {
        "version": version.version, "sha256": version.bundle_sha256, "notes": note}
    if revision is not None:
        detail["draft_revision"] = revision
    if via:
        detail["via"] = via
    if live:
        await _audit(db, m, pid, version.version, "publish", detail)
    else:
        await _audit(db, m, pid, version.version, "action", {"op": PREPARE_OP, **detail})
    return version


#: STU-MCP S3d. The op of the audit row of a version that is not live yet.
PREPARE_OP = "package.prepare"


async def make_live(db: Any, member: str, package_id: str, version: int, *,
                    catalog: Mapping[str, str],
                    studio_held: bool | None = None) -> PackageVersion | None:
    """Make a prepared *version* of the package of *member* the live one (STU-MCP
    S3d). It runs the checks of a publish again, because the catalog and the code
    right can change after :func:`publish_version` wrote the version. The draft
    stays as it is. Answers None for a missing package or version."""
    m = _member(member)
    pid = _package_id(package_id)
    v = _version_number(version)
    if await get_package(db, m, pid, for_update=True) is None:
        return None
    found = await get_version(db, m, pid, v)
    if found is None or found.manifest is None:
        return None
    await asyncio.to_thread(_check_publishable, found.manifest, _catalog(catalog), pid)
    paths = (await db.execute(text(_VERSION_FILE_PATHS_SQL), {"m": m, "id": pid, "v": v})).first()
    if paths is not None and holds_screen_files(paths[0]):
        refusal = await code_right.code_refusal(db, m, studio_held=studio_held)
        if refusal is not None:
            raise CodeRefused(refusal)
    await db.execute(text(_PUBLISH_POINT_SQL), {"m": m, "id": pid, "v": v})
    await _audit(db, m, pid, v, "publish", {
        "version": v, "sha256": found.bundle_sha256, "notes": found.release_notes,
        "prepared": True})
    return found


async def rollback(db: Any, member: str, package_id: str, version: int, *,
                   catalog: Mapping[str, str],
                   author: Author | _NoHistory,
                   fitted: dict[str, Any] | None = None,
                   studio_held: bool | None = None) -> PackageVersion | None:
    """Roll the package back to *version*. History stays append-only.

    ⚠️ This OVERWRITES THE DRAFT. In one transaction under the row lock it
    inserts version N+1 as a copy of the manifest of *version*, sets
    ``apps.manifest`` to that copy (the name and the description follow it),
    and sets ``apps.live_version = N+1``. It writes an ``app_audit`` row (kind
    ``rollback``) whose detail names both numbers, and says the draft was
    overwritten. Any edit of the draft since the last publish is lost. The
    copy keeps the ``logo`` stamp of the draft (STU-LOGO, :func:`_keep_logo`),
    because the store holds only the logo of now.

    Answers None for a missing package or a missing version. Raises
    :class:`PackageStoreError` (:data:`ROLLBACK_LIVE`) for the live version.
    *catalog* is required, as for :func:`publish_version`. The copy runs
    :func:`check_manifest` and A2's checks WITH the catalog before any write,
    so a version with an action that the catalog withdrew or reclassified is
    refused, and the draft stays as it is.

    The new version copies ``files`` and ``files_sha256`` of *version* in the
    INSERT itself (SBX-5a). A version with no files gives NULL in both.

    *fitted* (STU-MCP S3c) takes the place of the manifest of the copy. A restore
    passes the old manifest as the tables are now. It runs the same checks, but a view of
    then may read a field that is restricted now (:func:`_check_publishable`).

    *author* is required (G17). With an :class:`Author`, the rollback first
    appends a draft revision of the copy (:data:`ROLLBACK_TEXT`), so the
    draft that it overwrites stays in the history. The new version names
    that revision. :data:`NO_HISTORY` writes no revision, and the version
    names none. G17b: the revision holds the files that the rollback
    restores (``_ROLLBACK_TARGET_FILES_SQL``, read before the revision). A target
    tool version keeps the draft files, and the revision holds those.

    **The draft files (G8b).** The draft files follow the target, in SQL
    (``_DRAFT_FILES_ROLLBACK_SQL``), never from a caller. A target with TS
    files asks the code-right gate first (*studio_held* as for
    :func:`publish_version`), and a refusal raises :class:`CodeRefused` and
    writes nothing. Then ``draft_files`` and ``draft_files_sha256`` take
    ``files`` and ``files_sha256`` of the target, so a save with
    ``based_on`` of that hash passes. A target with no files clears both
    columns. A target tool version (:func:`is_tool_version`) leaves the draft
    files as they are. Its one route is the restore of a backup. PUB-2a: a target
    of ``listing.json`` alone holds no code (:func:`holds_screen_files`), so
    it asks no gate, as a target with no files asks none.

    **The module set (CE-3c rule B).** The draft files take the module set of
    the target too. Before any write, both author paths read the files of the
    target (``_ROLLBACK_TARGET_FILES_SQL``) and pass them to
    :func:`_check_restored_files`. So a target path that the rule of today
    refuses raises :class:`PackageStoreError`, and a module under a live tool
    version raises :class:`ToolPublishRefused`. Each refusal writes nothing.
    """
    m = _member(member)
    pid = _package_id(package_id)
    version = _version_number(version)
    known = _catalog(catalog)
    who = _author(author)
    current = await get_package(db, m, pid, for_update=True)
    if current is None:
        return None
    old = await get_version(db, m, pid, version)
    if old is None or old.manifest is None:
        return None
    if current.live_version == version:
        raise PackageStoreError(ROLLBACK_LIVE)
    # STU-LOGO (PR 4187 review P2-1): the copy keeps the stamp of the logo that the store
    # holds now, as a revert does. The rollback writes the copy to the draft and the new version.
    restored = await _held_pictures(
        db, pid, _keep_logo(old.manifest if fitted is None else fitted, current.manifest,
                       stored_wins=True))
    encoded = await asyncio.to_thread(_check_publishable, restored, known, pid, old_views=fitted is not None)
    found = (await db.execute(text(_VERSION_FILE_PATHS_SQL), {
        "m": m, "id": pid, "v": version})).first()
    paths = None if found is None else found[0]
    if holds_screen_files(paths):
        refusal = await code_right.code_refusal(db, m, studio_held=studio_held)
        if refusal is not None:
            raise CodeRefused(refusal)
    # The gate runs before the revision, so a refusal writes nothing (G8b, G17).
    now_files = _NO_FILES if who is None else await _draft_files_now(db, m, pid)
    if is_tool_version(paths):
        back_files = now_files  # G8b decision 3: a tool keeps the draft files
    else:
        # CE-3c: both author paths read the target in Python and check it
        # before any write. The write below stays one SQL statement.
        got = (await db.execute(text(_ROLLBACK_TARGET_FILES_SQL), {
            "m": m, "id": pid, "v": version})).first()
        await _check_restored_files(db, m, pid, current.live_version,
                                    {} if got is None else _files_doc(got[0]))
        back_files = (_NO_FILES if got is None
                      else _draft_snap(got[0], None if got[1] is None else str(got[1])))
    revision: int | None = None
    if who is not None:
        saved = await _record_save(db, m, pid, current.manifest, restored, encoded, who,
                                   ROLLBACK_TEXT.format(version=version),
                                   stored_files=now_files, files=back_files)
        revision = (saved.seq if saved is not None
                    else await _revision_holding(db, m, pid, restored, encoded,
                                                 files=back_files))
    new = await _append_version(db, m, pid, encoded, f"Rollback to version {version}.",
                                copy_from=version, revision=revision)
    await db.execute(text(_ROLLBACK_POINT_SQL), {
        "m": m, "id": pid, "manifest": encoded, "name": old.manifest["name"],
        "desc": old.manifest["purpose"], "v": new.version})
    if not is_tool_version(paths):
        await db.execute(text(_DRAFT_FILES_ROLLBACK_SQL), {"m": m, "id": pid, "from_v": version})
    await _audit(db, m, pid, new.version, "rollback", {
        "to_version": version, "new_version": new.version,
        "from_version": current.live_version, "draft_overwritten": True,
        "sha256": new.bundle_sha256, "draft_revision": revision})
    return new


#: The notes of the version that a build stores (SBX-5b3).
TOOL_NOTES = "Version 1 of a tool that a build made and ran."


async def persist_tool(db: Any, member: str, *, gap_id: str, manifest: dict[str, Any],
                       files: Mapping[str, str], catalog: Mapping[str, str],
                       ) -> tuple[Package, PackageVersion]:
    """Store a built user tool as a private package of *member*, with version
    1 and its files, and move the gap *gap_id* from ``no_match`` to
    ``built`` with the new package id (§12.6 decisions 3 and 18).

    *db* is ONE session that the caller opened with ``tenant_session(org)``,
    with the org of the run binding. The three writes share its
    transaction, so a fault of any one rolls back all three. *member* is the
    member of the run binding, never a tool argument. *catalog* is the map
    of ``gateway/studio/catalog.load_catalog``, read before the session.

    Raises :class:`PackageStoreError` for a manifest or files that the store
    refuses, :class:`ToolPersistRefused` when the gap row does not move, and
    each database error as it is. The caller must not catch one inside the
    session."""
    m = _member(member)
    known = _catalog(catalog)
    if files is None:
        raise _bad_files("$.files", "A stored tool needs its files.")
    check_files(files)
    # A stored tool keeps no draft (D187), so it writes no draft revision (G17).
    package = await create_package(db, m, manifest, author=NO_HISTORY)
    version = await publish_version(db, m, package.id, TOOL_NOTES, catalog=known, files=files,
                                    name_revision=False)
    if version is None:  # pragma: no cover - the package was made in this transaction
        raise ToolPersistRefused("The new package was not found.")
    moved = await tool_gaps.set_gap_outcome(db, gap_id, tool_gaps.BUILT, app_id=package.id)
    if not moved:
        raise ToolPersistRefused("The gap row did not move to built.")
    return package, version


#: The notes of a repair version (SBX-12a, ``agent_sandbox.md`` §12.12
#: decision 7).
REPAIR_NOTES = "A repair of the version before it, after a failed run of the tool."

#: The locked read of a repair (SBX-12a, §12.12 decision 7): the package row
#: of the member and version ``:v`` of it, in one statement. It locks the
#: ``apps`` row, as a pause does (``_STOP_ROW_SQL``), so a pause and a repair
#: wait for each other. Each table names the bound org, and ``owner_email``
#: names the member, so a package of another member or org gives no row.
_REPAIR_BASE_SQL = (
    "SELECT a.paused_at IS NOT NULL, a.status, a.live_version, v.manifest, "
    "v.files_sha256 "
    "FROM apps a JOIN app_versions v ON v.app_id = a.id "
    f"AND v.version = :v AND v.organization_id = {_BOUND_ORG} "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
    "FOR UPDATE OF a"
)


async def persist_repair(db: Any, member: str, package_id: str, *, base_version: int,
                         base_sha256: str, files: Mapping[str, str],
                         catalog: Mapping[str, str], gates: Callable[[], Any],
                         repair_of: str) -> PackageVersion:
    """Store version N+1 of a tool of *member* after a repair (SBX-12a,
    ``agent_sandbox.md`` §12.12 decision 7). *base_version* is version N,
    the version of the failed run, and *base_sha256* is the files hash that
    the run read (``CheckedCopy.sha256``).

    *db* is ONE session that the caller opened with ``tenant_session(org)``,
    with the org of the run binding. *member* is the member of the run
    binding, never a tool argument (R5). *catalog* is the map of
    ``gateway/studio/catalog.load_catalog``, read before the session.
    *gates* is a callable of the caller that answers True while the switches
    of a repair are on. The store does not import ``acb_skills``, so the
    caller passes the check. *repair_of* is the id of the failed run.

    First :func:`check_files` validates *files*. Then ``_REPAIR_BASE_SQL``
    locks the package row and reads version N. Under that lock each of these
    raises :class:`ToolPersistRefused` and writes nothing: no row (a package
    of another member or org, or no version N), a paused or an archived
    package, a ``live_version`` that is not N, a files hash of N that is not
    *base_sha256*, and *gates* that do not answer True. Then version N+1
    takes the manifest of version N, never the draft. It does not call
    :func:`publish_version`, so ``apps.manifest`` and the draft files stay
    as they are. ``live_version`` moves to N+1, and one ``app_audit`` row of
    kind ``publish`` names ``repair_of``. One transaction holds each write.
    """
    m = _member(member)
    pid = _package_id(package_id)
    base = _version_number(base_version)
    known = _catalog(catalog)
    if not callable(gates):
        raise PackageStoreError("gates is required: pass the check of the repair switches")
    if not isinstance(base_sha256, str) or not base_sha256:
        raise PackageStoreError("base_sha256 is required")
    try:
        failed = str(uuid.UUID(str(repair_of)))
    except ValueError:
        raise PackageStoreError("repair_of must be the id of the failed run") from None
    if files is None:
        raise _bad_files("$.files", "A stored tool needs its files.")
    stored = check_files(files)
    row = (await db.execute(text(_REPAIR_BASE_SQL), {"m": m, "id": pid, "v": base})).first()
    if row is None:
        raise ToolPersistRefused("not_found")
    paused, status, live_version, manifest, files_sha = row
    if bool(paused):
        raise ToolPersistRefused(TOOL_PAUSED)
    if str(status) == "archived":
        raise ToolPersistRefused(TOOL_ARCHIVED)
    if live_version is None or int(live_version) != base:
        raise ToolPersistRefused("live_version_moved")
    if files_sha is None or str(files_sha) != base_sha256:
        raise ToolPersistRefused("files_hash_mismatch")
    answer = gates()
    if inspect.isawaitable(answer):
        answer = await answer
    if answer is not True:
        raise ToolPersistRefused("gates_off")
    encoded = await asyncio.to_thread(_check_publishable, _json_doc(manifest), known, pid)
    version = await _append_version(db, m, pid, encoded, REPAIR_NOTES, files=stored)
    await db.execute(text(_PUBLISH_POINT_SQL), {"m": m, "id": pid, "v": version.version})
    await _audit(db, m, pid, version.version, "publish", {
        "version": version.version, "sha256": version.bundle_sha256,
        "notes": REPAIR_NOTES, "base_version": base, "repair_of": failed})
    return version


#: The notes of a repair version of a member who is not the owner (SBX-12c,
#: ``agent_sandbox.md`` §12.12, SBX-12c store function).
MEMBER_REPAIR_NOTES = (
    "A repair of the version before it, by a member who runs the tool, after a failed run.")
#: The op of the audit row of a member repair.
REPAIR_PIN_OP = "package.repair_pin"

#: The locked read of a member repair (SBX-12c): :data:`_REPAIR_BASE_SQL` with
#: no owner filter, and with the owner of the package. It locks the ``apps``
#: row ``FOR UPDATE OF a`` FIRST, so the lock order is the order of a publish
#: (the row, then the org lock of the install store). The member is not the
#: owner, so no other column names them. Each table names the bound org, so a
#: package of another org gives no row.
_MEMBER_REPAIR_BASE_SQL = (
    "SELECT a.paused_at IS NOT NULL, a.status, a.live_version, v.manifest, "
    "v.files_sha256, lower(a.owner_email) "
    "FROM apps a JOIN app_versions v ON v.app_id = a.id "
    f"AND v.version = :v AND v.organization_id = {_BOUND_ORG} "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.id = CAST(:id AS uuid) "
    "FOR UPDATE OF a"
)


#: A private install row of one member for one package, in any state
#: (SBX-12c). The gate of a repair reads it to tell a pin that is paused,
#: archived or ended from no pin. It writes nothing and takes no lock.
_MEMBER_PIN_ROW_SQL = (
    "SELECT 1 FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "AND scope_kind = 'private' AND scope_subject = :m"
)


async def member_pin_row_exists(db: Any, member: str, package_id: str) -> bool:
    """True when *member* holds a private install row of the package, in any
    state (SBX-12c). With :attr:`RunnableToolFiles.pin_version` None, such a
    row is a pin that is paused, archived or ended, and a repair refuses it
    (``pin_not_active``). *db* is ONE session that the caller opened with
    ``tenant_session(org)``. A read, no lock."""
    row = (await db.execute(text(_MEMBER_PIN_ROW_SQL), {
        "id": _package_id(package_id), "m": _member(member)})).first()
    return row is not None


def _member_repair_refusal(row: Sequence[Any], live: RunnableToolFiles | None, pin: Any,
                           base: int, base_sha256: str, base_via: str) -> str | None:
    """The code of the first refusal of a member repair that the locked read
    and the read under both locks give, or None (SBX-12c store function,
    step 6). A pure check: it writes nothing and reads nothing."""
    paused, status, _live, _manifest, files_sha, _owner = row
    if bool(paused):
        return TOOL_PAUSED
    if str(status) == "archived":
        return TOOL_ARCHIVED
    if live is None:
        return "not_found"
    if live.refusal is not None:
        return str(live.refusal)
    if live.version != base:
        return "version_moved"
    if (files_sha is None or str(files_sha) != base_sha256
            or live.files_sha256 is None or str(live.files_sha256) != base_sha256):
        return "files_hash_mismatch"
    if live.via != base_via:
        return "via_changed"
    if pin is not None and live.pin_version is None:
        # A pin row that the read does not list is paused, archived or ended.
        # A pin that a newer approved install retired is still listed, and
        # the repair moves it (P2-1).
        return "pin_not_active"
    return None


def _writes_declared(files: Any) -> bool:
    """True when ``tool.json`` of *files* names a write scope, or holds a
    ``write_scopes`` value that is not an empty list. A missing key, None and
    an empty list read as no write scope."""
    loaded = _loaded(files)
    if not is_tool_version(loaded):
        return False
    try:
        doc = json.loads(loaded[TOOL_MARKER])
    except (TypeError, ValueError):
        return False
    if not isinstance(doc, dict):
        return False
    return doc.get("write_scopes") not in (None, [])


def _member_writes_refusal(live: RunnableToolFiles, stored: Mapping[str, str]) -> str | None:
    """``not_owner_writes`` when version N or the new files name a write scope
    (q4a: level (b) does not cover a tool that writes), else None. A pure
    check, and the second layer under the gate of the build."""
    if _writes_declared(live.files) or _writes_declared(stored):
        return "not_owner_writes"
    return None


async def persist_member_repair(db: Any, member: str, package_id: str, *, base_version: int,
                                base_sha256: str, base_via: str, files: Mapping[str, str],
                                catalog: Mapping[str, str], gates: Callable[[], Any],
                                repair_of: str) -> PackageVersion:
    """Store version N+1 of a tool of ANOTHER member for *member*, and pin it
    to *member* only (SBX-12c, ``agent_sandbox.md`` §12.12, level (b) of
    §6.7). This is the one exception to D180.2 (D187.3(b)): a member who is
    not the owner writes a version into the package of the owner.

    *db* is ONE session that the caller opened with ``tenant_session(org)``,
    with the org of the run binding. *member* is the member of the run
    binding, never a tool argument (R5). *base_version* and *base_sha256* are
    the version of the failed run and its files hash. *base_via* is
    :data:`VIA_INSTALL` or :data:`VIA_PIN`, the way that the first read gave
    the version. *gates* answers True while the switches of a member repair
    are on, as for :func:`persist_repair`.

    The order, in one transaction. First :func:`check_files`. Then
    :data:`_MEMBER_REPAIR_BASE_SQL` locks the ``apps`` row. An owner caller
    raises :class:`ToolPersistRefused` (``owner_path``), because the owner
    keeps :func:`persist_repair`. Then ``install_at_scope`` takes the org lock
    of the install store and reads the private install of *member*, and
    :func:`runnable_tool_files` reads the version that *member* runs again,
    under both locks. Each of these raises :class:`ToolPersistRefused` and
    writes nothing: no row, a paused or an archived package, a refusal of the
    read, a version that is not *base_version*, a files hash that is not
    *base_sha256*, a way that is not *base_via*, a pin row that is not
    active (``pin_not_active``: it is paused, archived or ended), a version N
    or new files with a write scope (``not_owner_writes``, q4a), and *gates*
    that do not answer True.

    Then version N+1 takes the manifest of version N, with
    ``published_by`` = *member* and ``review_status = 'auto'``. With no pin
    row, a private install of *member* at N+1 is made. With an active pin
    row, the install moves to N+1. This holds also when a newer approved
    install retired the pin: N+1 is above each install, so the pin runs
    again. One ``app_audit`` row (kind ``publish``, op
    :data:`REPAIR_PIN_OP`, ``user_email`` = *member*) names ``repair_of``.

    It never runs ``_PUBLISH_POINT_SQL`` and never calls
    :func:`publish_version`. So ``apps.live_version``, ``apps.manifest`` and
    ``apps.status`` of the owner stay, and no other install moves.
    """
    from gateway.package_host import store as install_store

    m = _member(member)
    pid = _package_id(package_id)
    base = _version_number(base_version)
    known = _catalog(catalog)
    if not callable(gates):
        raise PackageStoreError("gates is required: pass the check of the repair switches")
    if not isinstance(base_sha256, str) or not base_sha256:
        raise PackageStoreError("base_sha256 is required")
    if base_via not in (VIA_PIN, VIA_INSTALL):
        raise PackageStoreError("base_via must be the way of a member who is not the owner")
    try:
        failed = str(uuid.UUID(str(repair_of)))
    except ValueError:
        raise PackageStoreError("repair_of must be the id of the failed run") from None
    if files is None:
        raise _bad_files("$.files", "A stored tool needs its files.")
    stored = check_files(files)
    row = (await db.execute(text(_MEMBER_REPAIR_BASE_SQL), {"id": pid, "v": base})).first()
    if row is None:
        raise ToolPersistRefused("not_found")
    if str(row[5] or "") == m:
        raise ToolPersistRefused("owner_path")
    # The org lock of the install store, after the ``apps`` row (the order of
    # a publish). It also reads the private install of the member, if any.
    try:
        pin = await install_store.install_at_scope(
            db, app_id=pid, scope_kind="private", scope_subject=m)
    except install_store.ScopeRefused:
        raise ToolPersistRefused("bad_member") from None
    live = await runnable_tool_files(db, m, pid)
    code = _member_repair_refusal(row, live, pin, base, base_sha256, base_via)
    if code is None and live is not None:
        code = _member_writes_refusal(live, files)
    if code is not None:
        raise ToolPersistRefused(code)
    answer = gates()
    if inspect.isawaitable(answer):
        answer = await answer
    if answer is not True:
        raise ToolPersistRefused("gates_off")
    encoded = await asyncio.to_thread(_check_publishable, _json_doc(row[3]), known, pid)
    version = await _append_version(db, m, pid, encoded, MEMBER_REPAIR_NOTES, files=stored)
    if pin is None:
        await install_store.install(
            db, app_id=pid, version=version.version, scope_subject=m, scope_kind="private",
            installed_by=m, ends_at=None, contributions=())
    elif await install_store.set_version(
            db, app_id=pid, version=version.version, scope_subject=m, scope_kind="private",
            contributions=()) is None:
        raise ToolPersistRefused("pin_not_active")
    await _audit(db, m, pid, version.version, "publish", {
        "op": REPAIR_PIN_OP, "version": version.version, "sha256": version.bundle_sha256,
        "notes": MEMBER_REPAIR_NOTES, "base_version": base, "repair_of": failed,
        "via": base_via})
    return version


#: The op of the audit row of a pin removal (SBX-12d).
REPAIR_PIN_REMOVE_OP = "package.repair_pin_remove"

#: The package row of a pin removal (SBX-12d), ``FOR KEY SHARE``, with the
#: owner. It has no status filter, so a pin of a paused or archived package
#: can go. ``FOR KEY SHARE`` conflicts with the ``FOR UPDATE`` of a publish, a
#: pause and a delete, so the lock order stays the row, then the org lock.
_MEMBER_PIN_LOCK_SQL = (
    "SELECT lower(owner_email) FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND id = CAST(:id AS uuid) "
    "FOR KEY SHARE"
)


async def remove_member_pin(db: Any, member: str, package_id: str) -> int:
    """Remove the repair pin of *member* on one package, and answer the
    version of the pin that went (SBX-12d, ``agent_sandbox.md`` §12.12).

    *db* is ONE session that the caller opened with ``tenant_session(org)``.
    *member* is the member of the session, never a request value (R5). The
    steps run in one transaction. First :data:`_MEMBER_PIN_LOCK_SQL` locks the
    ``apps`` row. Then ``install_at_scope`` takes the org lock and reads the
    private install of *member*. The lock order is the order of
    :func:`persist_member_repair`.

    Each of these raises :class:`ToolPersistRefused` and writes nothing. No
    package row gives ``not_found``. An owner caller gives ``owner_path``,
    because the private install of the owner is not a pin and the removal
    also deletes its share rows. No private install gives ``not_found``. An
    install that *member* did not make gives ``not_found`` too.

    One ``app_audit`` row (kind ``action``, op :data:`REPAIR_PIN_REMOVE_OP`,
    ``user_email`` = *member*) names the version. Version N+1 stays, and no
    other install moves.
    """
    from gateway.package_host import store as install_store

    m = _member(member)
    pid = _package_id(package_id)
    row = (await db.execute(text(_MEMBER_PIN_LOCK_SQL), {"id": pid})).first()
    if row is None:
        raise ToolPersistRefused("not_found")
    if str(row[0] or "") == m:
        raise ToolPersistRefused("owner_path")
    try:
        pin = await install_store.install_at_scope(
            db, app_id=pid, scope_kind="private", scope_subject=m)
    except install_store.ScopeRefused:
        raise ToolPersistRefused("not_found") from None
    if pin is None:
        raise ToolPersistRefused("not_found")
    # A second layer under the CHECK of migration 324.
    if str(pin.installed_by).lower() != m:
        raise ToolPersistRefused("not_found")
    # A repair pin always holds a version. An install with none is not a pin.
    if pin.version is None:
        raise ToolPersistRefused("not_found")
    await install_store.remove_install(db, install_id=pin.id)
    await _audit(db, m, pid, pin.version, "action", {
        "op": REPAIR_PIN_REMOVE_OP, "version": pin.version})
    return pin.version


async def list_versions(db: Any, member: str, package_id: str, *,
                        limit: int = MAX_VERSIONS_PAGE,
                        before: int | None = None) -> list[PackageVersion]:
    """One page of the versions of a package of *member*, newest first, with
    no manifest: at most *limit* (1 to :data:`MAX_VERSIONS_PAGE`), and only
    the versions older than *before* when it is given. A package of another
    member or org answers an empty list."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_VERSIONS_PAGE:
        raise PackageStoreError(f"limit must be an integer from 1 to {MAX_VERSIONS_PAGE}")
    cursor = MAX_VERSION + 1 if before is None else _version_number(before)
    rows = (await db.execute(text(_VERSION_LIST_SQL), {
        "m": _member(member), "id": _package_id(package_id), "before": cursor,
        "limit": limit})).all()
    return [_version(r) for r in rows]


async def get_version(db: Any, member: str, package_id: str,
                      version: int) -> PackageVersion | None:
    """One version, with its manifest, or None."""
    _version_number(version)
    row = (await db.execute(text(_VERSION_GET_SQL), {
        "m": _member(member), "id": _package_id(package_id), "v": version})).first()
    return None if row is None else _version(row)


async def declared_levels(db: Any, member: str, package_id: str,
                          version: int) -> dict[str, dict[str, str]]:
    """The level of each field at one version of a package of *member*, by object and field, as the
    versions up to it gave it, a computed field too (``studio_sensitivity.levels_over``). A read: no lock.
    An install can stay on an old version, and the stored levels are those of the live one (SHARE-2c-2)."""
    rows = (await db.execute(text(_LEVEL_PARTS_SQL), {
        "m": _member(member), "id": _package_id(package_id), "v": _version_number(version)})).all()
    # The fold is CPU work: 200 versions of 135 KB take seconds, so it leaves the event loop to the others.
    return await asyncio.to_thread(lambda: levels_over({"objects": _jsonb(row[0])} for row in rows))


async def version_files_sha256(db: Any, member: str, package_id: str,
                               version: int) -> str | None:
    """The ``files_sha256`` of one version of a package of *member*, or None
    when the version holds no files or no such version exists (STU-CF-1a).
    A read: no lock."""
    v = _version_number(version)
    row = (await db.execute(text(_VERSION_FILES_SHA_SQL), {
        "m": _member(member), "id": _package_id(package_id), "v": v})).first()
    return None if row is None or row[0] is None else str(row[0])


async def version_files(db: Any, member: str, package_id: str, version: int) -> dict[str, str]:
    """The files of one version of a package of *member*: path to text. Empty
    when the version holds no files or no such version exists. A read: no lock.
    The statement names the owner and the bound org, as :func:`get_version` does."""
    v = _version_number(version)
    row = (await db.execute(text(_ROLLBACK_TARGET_FILES_SQL), {
        "m": _member(member), "id": _package_id(package_id), "v": v})).first()
    return {} if row is None else _files_doc(row[0])


#: The codes of a stored tool that a member may not run (SBX-6b, §12.7
#: decision 5). ``acb_skills.user_tool_build`` answers with the same text.
TOOL_PAUSED = "paused"
TOOL_ARCHIVED = "archived"
TOOL_NOT_APPROVED = "not_approved"
#: How the member reaches the version that runs (§12.7 decision 5).
VIA_OWNER = "owner"
VIA_PIN = "pin"
VIA_INSTALL = "install"

#: A package of the bound org with no owner filter, and the bound org as
#: text (SBX-6b). Only :func:`runnable_tool_files` reads it, after the owner
#: read found no row, and only the share branches use its row.
_SHARED_PACKAGE_SQL = (
    f"SELECT a.id::text, a.status, a.paused_at IS NOT NULL, CAST({_BOUND_ORG} AS text) "
    f"FROM apps a WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.id = CAST(:id AS uuid)"
)

#: The files of ONE version of a package of the bound org, with its
#: publisher and its review state (SBX-6b).
_VERSION_FILES_SQL = (
    "SELECT v.files, v.files_sha256, lower(v.published_by), v.review_status "
    f"FROM app_versions v WHERE v.organization_id = {_BOUND_ORG} "
    "AND v.app_id = CAST(:id AS uuid) AND v.version = :v"
)


def _reach_any_state_sql() -> str:
    """The state of each install of ONE package that reaches the viewer, in
    any state (SBX-6b). It takes the reach rule of
    ``package_host/resolve.INSTALL_REACH_SQL`` and keeps no copy of it. Only a
    package that no active install gives to the viewer reads it, to tell a
    pause and an archive from ``not_found``."""
    from gateway.package_host.resolve import INSTALL_REACH_SQL

    return (
        "SELECT package_install.state, "
        "(package_install.ends_at IS NOT NULL AND package_install.ends_at <= now()) "
        f"FROM package_install WHERE package_install.organization_id = {_BOUND_ORG} "
        "AND package_install.app_id = CAST(:id AS uuid) "
        "AND package_install.version IS NOT NULL AND " + INSTALL_REACH_SQL
    )


def tool_share_open(org: str | None) -> bool:
    """True when the members of *org* may run a tool of another member
    (SBX-6b, ``agent_sandbox.md`` §12.7 decision 6, gate SBX-G7).

    ``user_tool_share_orgs`` is an allow list: the org ids, or ``*``. Empty,
    the default, opens no org, and then only the owner runs a tool. While
    ``self_serve_signup_enabled`` is true, a ``*`` entry reads as off, and
    only an explicit org entry opens an org. Both sides compare in lower case.
    It reads the settings on each call, so a SIGHUP reload needs no restart.
    A missing org and any fault read as off."""
    try:
        from acb_common import get_settings

        who = str(org or "").strip().lower()
        if not who or who == "*":
            return False
        settings = get_settings()
        raw = str(getattr(settings, "user_tool_share_orgs", "") or "")
        allowed = {item.lower() for item in re.split(r"[,\s]+", raw) if item}
        if who in allowed:
            return True
        if "*" not in allowed:
            return False
        signup = str(getattr(settings, "self_serve_signup_enabled", "") or "")
        # Anyone can sign up, so a wildcard would share tools with a stranger.
        return signup.strip().lower() != "true"
    except Exception:
        return False


@dataclass(frozen=True)
class RunnableToolFiles:
    """The version of one package that a member runs, for a run of a stored
    tool (SBX-5b4, SBX-6b). ``files`` and ``files_sha256`` are as the row
    holds them, or None when there is no version or the version has no files.
    The caller checks the hash (§12.6 decision 14).

    ``refusal`` is None, or :data:`TOOL_PAUSED`, :data:`TOOL_ARCHIVED` or
    :data:`TOOL_NOT_APPROVED` for a member who is not the owner. ``via`` says
    how the member reaches the version. ``pin_version`` is the version of the
    ACTIVE private install of the member (the repair pin), also when a newer
    approved install retired it, else None (SBX-12c). The row names no owner,
    so no caller can mint for the owner or write a run row in the owner's
    name."""

    package_id: str
    status: str
    paused: bool
    version: int | None
    files: Any = None
    files_sha256: str | None = None
    refusal: str | None = None
    via: str = VIA_OWNER
    pin_version: int | None = None


def _loaded(files: Any) -> Any:
    return json.loads(files) if isinstance(files, str | bytes) else files


def _tool_files(files: Any, sha: Any) -> tuple[Any, str | None]:
    """The files and the hash of a version, or ``(None, None)`` when the
    version is not a tool version (G8b decision 3), such as the TS files of
    a screen. So a run sees a package with no tool."""
    loaded = _loaded(files)
    if not is_tool_version(loaded):
        return None, None
    return loaded, None if sha is None else str(sha)


async def runnable_tool_files(db: Any, member: str,
                              package_id: str) -> RunnableToolFiles | None:
    """The version of the package *package_id* that *member* runs, or None
    for ``not_found`` (SBX-6b, ``agent_sandbox.md`` §12.7 decision 5).

    *db* is ONE session that the caller opened with ``tenant_session(org)``,
    with the org of the run binding. *member* is the member of the run
    binding, never a tool argument (R5). Each statement names the bound org,
    and RLS binds each table, so a package of another org answers None.

    The order: the owner runs the live version. A member who is not the owner
    runs their own active private install (the repair pin) when its version
    is theirs or approved. The pin ends while no other active install reaches
    the member, and while the widest install that reaches them (the install
    that runs without the pin) is approved and at or above the version of the
    pin (SBX-12c, q1a). An install that is not approved never ends the pin.
    Else the widest active
    install that reaches them, when its version is approved. Branches 2 and 3 need
    :func:`tool_share_open` of the bound org."""
    who = _member(member)
    pid = _package_id(package_id)
    row = (await db.execute(text(_LIVE_FILES_SQL), {"m": who, "id": pid})).first()
    if row is not None:
        files, sha = _tool_files(row[4], row[5])
        return RunnableToolFiles(
            package_id=str(row[0]), status=str(row[1]), paused=bool(row[2]),
            version=None if row[3] is None else int(row[3]), files=files,
            files_sha256=sha)
    shared = (await db.execute(text(_SHARED_PACKAGE_SQL), {"id": pid})).first()
    if shared is None or not tool_share_open(None if shared[3] is None else str(shared[3])):
        return None
    status, paused = str(shared[1]), bool(shared[2])
    from gateway.package_host.resolve import reaching_installs, widest_per_app

    seen, groups = await reaching_installs(db, viewer=who)
    reach = [r for r in seen if r.app_id == pid and r.version is not None]
    pin = next((r for r in reach if r.scope_kind == "private" and r.scope_subject == who),
               None)
    # SBX-12c (q1a): "that install" is the install that RUNS for the member
    # without the pin: the widest one that reaches them, as the menus pick it.
    # The pin ends while no other install reaches the member, and while that
    # install is APPROVED and at or above the version of the pin. An install
    # that is not approved never ends a working pin. An approved install at a
    # lower version does not end it. A narrower install at a newer version
    # does not end it either, because it is not the install that runs.
    pin_version = None if pin is None else int(pin.version or 0)
    rest = [r for r in reach if r is not pin]
    other = widest_per_app(rest)[0] if rest else None
    if pin is not None and (other is None or (
            other.review_status == "approved"
            and int(other.version or 0) >= int(pin.version or 0))):
        pin = None
    chosen = pin if pin is not None else other
    if chosen is None:
        return await _not_running(db, who, pid, status, paused, groups)
    version = int(chosen.version or 0)
    found = (await db.execute(text(_VERSION_FILES_SQL), {"id": pid, "v": version})).first()
    if found is None:
        return None
    review = None if found[3] is None else str(found[3])
    approved = review == "approved" or (pin is not None and found[2] == who)
    via = VIA_PIN if pin is not None else VIA_INSTALL
    if not approved:
        return RunnableToolFiles(package_id=pid, status=status, paused=paused,
                                 version=version, refusal=TOOL_NOT_APPROVED, via=via,
                                 pin_version=pin_version)
    files, sha = _tool_files(found[0], found[1])
    return RunnableToolFiles(
        package_id=pid, status=status, paused=paused, version=version,
        files=files, files_sha256=sha, via=via, pin_version=pin_version)


async def _not_running(db: Any, who: str, pid: str, status: str, paused: bool,
                       groups: Sequence[str]) -> RunnableToolFiles | None:
    """No active install gives the package to *who*. A pause or an archive
    of the package, or of an install that reaches *who*, gives its code.
    Else None. A member that no install reaches learns nothing of the
    package, so a pause never shows to them."""
    states = (await db.execute(text(_reach_any_state_sql()), {
        "id": pid, "viewer": who, "groups": list(groups)})).all()
    if not states:
        return None
    if status == "archived":
        code = TOOL_ARCHIVED
    elif paused or any(str(s[0]) == "paused" for s in states):
        code = TOOL_PAUSED
    elif any(str(s[0]) == "archived" or bool(s[1]) for s in states):
        code = TOOL_ARCHIVED
    else:
        return None
    return RunnableToolFiles(package_id=pid, status=status, paused=paused, version=None,
                             refusal=code, via=VIA_INSTALL)



# --- the module rows of the catalog (CE-4b) ---------------------------------

#: The most module rows that :func:`approved_module_names` gives (CE-4b
#: decision 3). The SQL reads one row more, so the answer knows a row was cut.
MAX_MODULE_ROWS = 200

#: The module names of the chosen ``(app_id, version)`` pairs, in ONE
#: statement (CE-4b). It reads only the paths of ``files``, never a value, so
#: no text of ``tool.json`` or ``SKILL.md`` leaves the database. Each table
#: names the bound org, and RLS binds both (R5). The regex is the shape of
#: :func:`is_module_path` for ``tool.json``, and Python checks the predicate
#: again. Only an ``approved`` version gives a row, so the read fails closed.
_APPROVED_MODULES_SQL = (
    "SELECT a.id::text, split_part(k.path, '/', 2), v.version "
    "FROM unnest(CAST(:ids AS uuid[]), CAST(:vs AS int[])) AS p(app_id, version) "
    "JOIN apps a ON a.id = p.app_id "
    "JOIN app_versions v ON v.organization_id = a.organization_id "
    "AND v.app_id = a.id AND v.version = p.version "
    "CROSS JOIN LATERAL jsonb_object_keys(CASE WHEN jsonb_typeof(v.files) = 'object' "
    "THEN v.files ELSE '{}'::jsonb END) AS k(path) "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND v.review_status = 'approved' "
    "AND k.path ~ '^modules/[a-z][a-z0-9_]{0,39}/tool[.]json$' "
    f"ORDER BY a.id, split_part(k.path, '/', 2) COLLATE \"C\", v.version "
    f"LIMIT {MAX_MODULE_ROWS + 1}"
)


@dataclass(frozen=True)
class ModuleName:
    """One module of an approved version (CE-4b): the package, the name of
    the module and the version that holds it."""

    package_id: str
    name: str
    version: int


@dataclass(frozen=True)
class ModuleNames:
    """The answer of :func:`approved_module_names`. ``truncated`` is True
    when the read cut a row past :data:`MAX_MODULE_ROWS`."""

    rows: tuple[ModuleName, ...]
    truncated: bool


async def approved_module_names(db: Any, member: str,
                                pairs: Sequence[tuple[str, int]]) -> ModuleNames:
    """The modules of the approved versions *pairs*, as ``(app_id, version)``
    (CE-4b decision 3). At most :data:`MAX_MODULE_ROWS` rows, sorted by the
    package id and then by the name.

    *db* is ONE session that the caller opened with ``tenant_session(org)``.
    *member* is the viewer of the session, never request input (R5). The
    store does not filter on the owner, because the caller chose each pair
    from the installs that reach *member* (``package_host.resolve``). A
    module counts only when ``modules/<name>/tool.json`` passes
    :func:`is_module_path`. No pair, or a member that is not an address,
    reads nothing."""
    who = _member(member)
    clean: dict[tuple[str, int], None] = {}
    for app_id, version in pairs:
        clean[(_package_id(app_id), _version_number(version))] = None
    if "@" not in who or not clean:
        return ModuleNames(rows=(), truncated=False)
    keys = list(clean)
    found = (await db.execute(text(_APPROVED_MODULES_SQL), {
        "ids": [k[0] for k in keys], "vs": [k[1] for k in keys]})).all()
    truncated = len(found) > MAX_MODULE_ROWS
    rows = tuple(
        ModuleName(package_id=str(r[0]), name=str(r[1]), version=int(r[2]))
        for r in found[:MAX_MODULE_ROWS]
        if is_module_path(f"{MODULES_DIR}/{r[1]}/tool.json"))
    return ModuleNames(rows=rows, truncated=truncated)


@dataclass(frozen=True)
class RunnableModuleFiles:
    """The version of one module that a member runs (CE-4c-2). ``files`` and
    ``files_sha256`` are of the WHOLE version, as the row holds them, so the
    caller checks the hash of the whole version first. ``refusal`` is None or
    :data:`TOOL_NOT_APPROVED`. The row names no owner and no author, so no
    caller can mint for the author."""

    package_id: str
    name: str
    version: int
    files: Any = None
    files_sha256: str | None = None
    refusal: str | None = None


async def runnable_module_files(db: Any, member: str, package_id: str,
                                name: str) -> RunnableModuleFiles | None:
    """The version that holds the module *name* of *package_id* for *member*,
    or None for ``not_found`` (CE-4c-2).

    The reach is the reach of CE-4b (``routes/studio/actions.module_rows``):
    ``resolve.reaching_installs``, then ``widest_per_app``. A widest install
    whose version is not ``approved`` gives :data:`TOOL_NOT_APPROVED`. Then
    :func:`approved_module_names` must name the module in that version.

    *db* is ONE session that the caller opened with ``tenant_session(org)``,
    with the org of the run binding. *member* is the member of the run
    binding, the viewer, never request input (R5). RLS binds each table."""
    from gateway.package_host.resolve import reaching_installs, widest_per_app

    who = _member(member)
    pid = _package_id(package_id)
    if "@" not in who or not _good_module_name(name):
        return None
    seen, _groups = await reaching_installs(db, viewer=who)
    chosen = next((i for i in widest_per_app(seen)
                   if i.app_id == pid and i.version is not None), None)
    if chosen is None:
        return None
    version = int(chosen.version or 0)
    if chosen.review_status != "approved":
        return RunnableModuleFiles(package_id=pid, name=name, version=version,
                                   refusal=TOOL_NOT_APPROVED)
    found = await approved_module_names(db, who, [(pid, version)])
    if not any(m.package_id == pid and m.name == name for m in found.rows):
        return None
    row = (await db.execute(text(_VERSION_FILES_SQL), {"id": pid, "v": version})).first()
    if row is None or row[3] != "approved":
        return RunnableModuleFiles(package_id=pid, name=name, version=version,
                                   refusal=TOOL_NOT_APPROVED)
    return RunnableModuleFiles(
        package_id=pid, name=name, version=version, files=_loaded(row[0]),
        files_sha256=None if row[1] is None else str(row[1]))


# --- the approval for the org (J2, PKG-11b-2) --------------------------------


#: The refusal of a move without the right ``studio:publish``.
NO_PUBLISH_RIGHT = "Only a holder of studio:publish can approve or reject a version."
#: The refusal of an approval by the publisher or the owner (PKG-Q10).
SELF_APPROVAL = ("The member who published this version, or the owner of the package, "
                 "cannot approve it here. Ask another holder of studio:publish to approve it.")
#: G8b decision 5. The refusal of an approve of a version with TS files. The
#: route answers 409 ``review_conflict`` with it. SBX-6c built the reader
#: (:func:`tool_version_for_review`), and it shows each file of a version.
#: CE-4a lifts the refusal only for a version of modules, behind its flag.
#: L1b lifts it for a version of screen and module files, behind both flags
#: (:func:`only_code_files`, L1b-2 D9). The text is true in each case that
#: keeps it: the flags are off, a file is not a module file, ``AGENTS.md`` or
#: a ``.ts`` or ``.tsx`` file outside ``modules/``, or the version is not
#: approved yet (``_approval_gate`` of the route).
SCREEN_REVIEW_WAITS = branded(
    "This version holds code files, so it needs an approval before other people get it. "
    "A version of modules needs Studio code approval on for your organization. A version "
    "with screens or AGENTS.md needs Studio code approval and Studio code screens on. Each "
    "file must be "
    "a module file in modules/<name>/, AGENTS.md, or a .ts or .tsx file outside modules/. "
    "Ask for the approval, or move the other files and publish again. Nothing was written.")


#: CE-4a decision 2. The refusal of an approve of a version of modules that
#: names no ``files_sha256``, or another hash than the stored one. The route
#: answers 409 ``review_conflict`` with it, and nothing is written.
FILES_NOT_READ = (
    "Read the files of this version, then approve it with their files_sha256. "
    "The hash is missing or the files changed. Nothing was written.")

#: STU-CF-1a (review round 2, P3 of the PR A review). The refusals of the
#: approval of an org account for a version that only its owner approved,
#: when a code setting is off. The settings are operator settings
#: (``STUDIO_CODE_APPROVAL_ORGS``, ``STUDIO_CODE_SCREENS_ORGS``), so an org
#: admin cannot turn them on. The text names what is off and a step that the
#: reader can take.
ACCOUNT_CODE_APPROVAL_OFF = branded(
    "This version holds code files, and Studio code approval is not on for your "
    "organization. So no org account can be approved for it. To use code files, ask "
    "Metorite support. Else publish a version with no code files, then approve its account. "
    "Nothing was written.")
ACCOUNT_CODE_SCREENS_OFF = branded(
    "This version holds screen files or AGENTS.md, and each of them needs Studio code "
    "screens. Studio code screens is not on for your organization. So no org account can be "
    "approved for it. To use screens, ask Metorite support. Else publish a version with no "
    "screen files and no AGENTS.md, then approve its account. Nothing was written.")
ACCOUNT_CODE_OUTSIDE = (
    "This version holds a file that is not a module file in modules/<name>/, AGENTS.md, or "
    "a .ts or .tsx file outside modules/. So no org account can be approved for it. Remove "
    "the file, publish again, then approve the account of the new version. Nothing was "
    "written.")

#: STU-CF-1a. The refusal of a self approval whose body does not name the
#: live version and its ``files_sha256``, as the consent read gives them.
#: The route answers 409 ``review_conflict`` with it, and nothing is written.
SELF_NOT_READ = (
    "Read the install terms again, then install with the version and the files_sha256 "
    "that they name. The version or the hash is missing or changed. Nothing was written.")


class ApprovalConflict(Exception):
    """The version is not in the state that the move expects. Nothing was
    written. The route answers 409. ``current`` is the state that the store
    read, or None when the guarded UPDATE changed no row or when the refusal
    does not hang on the state (a request of a version with TS files)."""

    def __init__(self, message: str, current: str | None = None) -> None:
        super().__init__(message)
        self.current = current


class ApprovalRefused(Exception):
    """The actor may not make this move. Nothing was written. The route
    answers 403."""


class SelfApproveClosed(Exception):
    """STU-CF-1a: the version takes no self move. It is a tool version
    (:func:`is_tool_version`), or the reject guard holds
    (:func:`_other_rejected`). Nothing was written.
    The route asks for the approval of another holder, as with the flag off."""


@dataclass(frozen=True)
class SelfApproval:
    """The answer of :func:`self_approve_for_org` (STU-CF-1a). ``moved`` is
    True only when THIS call made the self move under the row lock. A version
    that was ``approved`` already gives False, and nothing was written."""

    version: PackageVersion
    moved: bool


@dataclass(frozen=True)
class _ReviewRow:
    version: int
    published_by: str
    review_status: str
    owner_email: str


def _same(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


async def _review_row(db: Any, pid: str, version: int) -> _ReviewRow | None:
    """The version row, locked ``FOR UPDATE``, or None."""
    row = (await db.execute(text(_REVIEW_READ_SQL), {"id": pid, "v": version})).first()
    if row is None:
        return None
    return _ReviewRow(version=int(row[0]), published_by=str(row[1]),
                      review_status=str(row[2]), owner_email=str(row[3]))


def _right(can_publish: object) -> None:
    """Only ``True`` passes. A truthy value that is not a bool is refused."""
    if can_publish is not True:
        raise ApprovalRefused(NO_PUBLISH_RIGHT)


async def _move_review(db: Any, actor: str, pid: str, current: _ReviewRow, move: str,
                       requested_by: str,
                       account: Mapping[str, Any] | None = None,
                       extra: Mapping[str, Any] | None = None) -> PackageVersion:
    """Move one version along :data:`REVIEW_MOVES`, with its audit row.

    The caller holds the row lock of :func:`_review_row`. A state that is not
    the expected one raises :class:`ApprovalConflict`. The guarded UPDATE must
    change exactly one row, or :class:`ApprovalConflict` raises too. WS-STU
    I9b-2: *account* names the org account of an approval of an account, and
    the one audit row holds it. STU-CF-1a: *extra* adds keys to the detail of
    that row (``source`` and ``files_sha256`` of a self approval)."""
    expected, to = REVIEW_MOVES[move]
    if current.review_status != expected:
        raise ApprovalConflict(
            f"The version is {current.review_status}, so it cannot move to {to}. "
            f"Only a version that is {expected} can.", current.review_status)
    rows = (await db.execute(text(_REVIEW_MOVE_SQL), {
        "id": pid, "v": current.version, "expected": expected, "to": to})).all()
    if len(rows) != 1:
        raise ApprovalConflict("The version changed under this move. Nothing was written.")
    detail: dict[str, Any] = {"op": REVIEW_OP, "review": to, "by": actor,
                              "requested_by": requested_by}
    if account is not None:
        detail["account"] = dict(account)
    if extra is not None:
        detail.update({k: v for k, v in extra.items() if k not in detail})
    await _audit(db, actor, pid, current.version, "action", detail)
    return _version(rows[0])


def _review_waits(paths: object, code_approval: bool, code_screens: bool = False) -> bool:
    """True when a version with *paths* must keep :data:`SCREEN_REVIEW_WAITS`.
    A version with TS files waits. CE-4a: a version whose files are all
    module files opens only when *code_approval* is exactly True. L1b D3: a
    version whose files are each a module file, ``AGENTS.md`` or a screen
    file (L1b-2 D9) opens only when *code_approval* and *code_screens* are
    both exactly True."""
    if not holds_screen_files(paths):
        return False
    return not (code_approval is True
                and only_code_files(paths, screens=code_screens is True))


def _check_code_approve(found: Any, state: str, code_approval: bool,
                        files_sha256: str | None, code_screens: bool = False) -> None:
    """The file rules of an approve, under the row lock (G8b, CE-4a).

    *found* is the row of :data:`_REVIEW_FILE_PATHS_SQL`. A version that
    must wait raises :data:`SCREEN_REVIEW_WAITS`. A version of modules needs
    *files_sha256* equal to the stored hash, or :data:`FILES_NOT_READ` raises.
    A tool version and a version with no files pass. L1b: *code_screens*
    also opens a version of screen and module files, under the same hash
    rule."""
    paths = found[0]
    if _review_waits(paths, code_approval, code_screens):
        raise ApprovalConflict(SCREEN_REVIEW_WAITS, state)
    if not holds_screen_files(paths):
        return
    stored = None if found[1] is None else str(found[1])
    if stored is None or not isinstance(files_sha256, str) or files_sha256 != stored:
        raise ApprovalConflict(FILES_NOT_READ, state)


async def request_org_approval(db: Any, member: str, package_id: str, version: int, *,
                               code_approval: bool = False,
                               code_screens: bool = False) -> PackageVersion | None:
    """Ask for the approval of *version* for the org: ``auto`` to ``pending``.

    Only the owner of the package asks. Answers None when the bound org holds
    no such version of a package of *member*. A ``pending`` version answers
    as it is, and the call writes nothing. An ``approved`` or a ``rejected``
    version raises :class:`ApprovalConflict`: the owner publishes a new
    version and asks again. The move writes one audit row (``requested_by``
    is the member).

    G8b decision 5: a version that holds TS files (:func:`holds_screen_files`)
    raises :class:`ApprovalConflict` with :data:`SCREEN_REVIEW_WAITS` and no
    state, and nothing is written. The route answers 409 ``review_conflict``.
    :func:`approve_version` refuses such a version, so a
    request would only put a row in ``GET /approvals`` that no approver can
    move (G8b review, P3).

    CE-4a: with *code_approval* True, a version whose files are all module
    files (:func:`only_module_files`) is asked as any other version. The
    route reads the flag and passes it. A version with a screen file keeps
    the refusal, unless *code_screens* is True too (L1b D3) and each file is
    a module file, ``AGENTS.md`` or a screen file (L1b-2 D9)."""
    m = _member(member)
    pid = _package_id(package_id)
    v = _version_number(version)
    current = await _review_row(db, pid, v)
    if current is None or not _same(current.owner_email, m):
        return None
    found = (await db.execute(text(_REVIEW_FILE_PATHS_SQL), {"id": pid, "v": v})).first()
    if found is not None and _review_waits(found[0], code_approval, code_screens):
        # current None: the refusal does not hang on the state. The route
        # answers 404 for an ``auto`` state, and the owner must get the 409.
        raise ApprovalConflict(SCREEN_REVIEW_WAITS, None)
    if current.review_status == "pending":
        return await get_version(db, m, pid, v)
    return await _move_review(db, m, pid, current, "request", m)


async def self_approve_for_org(db: Any, member: str, package_id: str, version: int, *,
                               can_publish: bool, seen_version: int | None,
                               files_sha256: str | None, code_approval: bool = False,
                               code_screens: bool = False) -> SelfApproval | None:
    """The owner approves their own *version* for the org, in the org
    install only (STU-CF-1a, owner decision "yes go", 2026-12-07).

    The ONE exemption from PKG-Q10. :func:`approve_version` and
    :func:`review_for_account` still refuse the owner and the publisher.
    The route calls this only from the org install, and only while the flag
    ``STUDIO_SELF_INSTALL_ORGS`` holds the org. The store reads no flag.

    *can_publish* must be exactly True (:class:`ApprovalRefused`, before any
    statement). Answers None when the bound org holds no such version of a
    package of *member*. It locks the package row ``FOR SHARE``
    (:data:`_REVIEW_APP_SHARE_SQL`), then the version row. Under the locks:

    * An ``approved`` version answers with ``moved`` False, and nothing is
      written.
    * A ``rejected`` version raises :class:`ApprovalConflict` with its state.
    * While the reject guard holds (:func:`_other_rejected`), the call raises
      :class:`SelfApproveClosed`: no self move. So the owner cannot pass the
      reject of another holder by a publish of the same draft.
    * A tool version raises :class:`SelfApproveClosed`: no self move.
    * A version with code files follows the rule of an approve by another
      holder (:func:`_review_waits`): the same *code_approval* and
      *code_screens*, or :data:`SCREEN_REVIEW_WAITS` with no state.
    * *seen_version* must be *version*, and *files_sha256* must equal the
      stored hash (None for a version with no files). Else
      :data:`SELF_NOT_READ` raises with no state, and nothing is written.

    The move is ``self_auto`` or ``self_pending`` of :data:`REVIEW_MOVES`,
    through :func:`_move_review`. Its one audit row holds ``source: self``
    and the stored ``files_sha256``. The answer then has ``moved`` True."""
    m = _member(member)
    pid = _package_id(package_id)
    v = _version_number(version)
    _right(can_publish)
    await db.execute(text(_REVIEW_APP_SHARE_SQL), {"id": pid})
    current = await _review_row(db, pid, v)
    if current is None or not _same(current.owner_email, m):
        return None
    if current.review_status == "approved":
        kept = await get_version(db, m, pid, v)
        return None if kept is None else SelfApproval(version=kept, moved=False)
    move = SELF_MOVES.get(current.review_status)
    if move is None:
        raise ApprovalConflict(
            f"The version is {current.review_status}, so you cannot approve it for the "
            "organization. Publish a new version, then install again.", current.review_status)
    found = (await db.execute(text(_REVIEW_FILE_PATHS_SQL), {"id": pid, "v": v})).first()
    paths = None if found is None else found[0]
    stored = None if found is None or found[1] is None else str(found[1])
    if await _self_closed(db, pid, current.owner_email, paths):
        raise SelfApproveClosed(pid)
    if _review_waits(paths, code_approval, code_screens):
        raise ApprovalConflict(SCREEN_REVIEW_WAITS, None)
    if type(seen_version) is not int or seen_version != v or files_sha256 != stored:
        raise ApprovalConflict(SELF_NOT_READ, None)
    requested_by = m if current.review_status == "auto" else await _requester(db, pid, current)
    moved = await _move_review(db, m, pid, current, move, requested_by,
                               extra={"source": "self", "files_sha256": stored})
    return SelfApproval(version=moved, moved=True)


async def _self_closed(db: Any, pid: str, owner: str, paths: Any) -> bool:
    """True when *owner* may not approve a version with *paths* for the org: the reject
    guard holds, or the version is a tool."""
    return await _other_rejected(db, pid, owner) or is_tool_version(paths)


async def _other_rejected(db: Any, pid: str, owner: str) -> bool:
    """The reject guard (STU-CF-1a, review P2-3, round 2). True while a
    member who is not *owner* rejected some version of the package, and no
    member who is not *owner* approved a version number above the highest
    such reject (:data:`_REJECT_GUARD_SQL`). It reads ``app_audit`` in the
    transaction of the caller. In an org with one holder, no such reject
    exists, so the answer is False."""
    row = (await db.execute(text(_REJECT_GUARD_SQL), {
        "id": pid, "op": REVIEW_OP, "owner": owner})).first()
    return row is not None and row[0] is not None


def _account_code_refusal(paths: object, code_approval: bool) -> str:
    """The text of an account refusal for an approved code version that
    :func:`_review_waits` holds (STU-CF-1a, review round 2)."""
    if code_approval is not True:
        return ACCOUNT_CODE_APPROVAL_OFF
    if only_code_files(paths, screens=True):
        return ACCOUNT_CODE_SCREENS_OFF
    return ACCOUNT_CODE_OUTSIDE


async def _self_reviewed(db: Any, pid: str, version: int) -> bool:
    """True when the newest review row of *version* holds ``source: self``
    (STU-CF-1a, review P2-2): only the owner approved it, and nobody else
    read its files under a hash."""
    row = (await db.execute(text(_REVIEW_SOURCE_SQL), {
        "id": pid, "v": version, "op": REVIEW_OP})).first()
    return row is not None and row[0] == "self"


async def _requester(db: Any, pid: str, current: _ReviewRow) -> str:
    """The member of the newest request row, or the owner when no row exists."""
    row = (await db.execute(text(_REVIEW_REQUESTER_SQL), {
        "id": pid, "v": current.version, "op": REVIEW_OP})).first()
    return current.owner_email if row is None else str(row[0])


async def approve_version(db: Any, approver: str, package_id: str, version: int, *,
                          can_publish: bool, code_approval: bool = False,
                          files_sha256: str | None = None,
                          code_screens: bool = False) -> PackageVersion | None:
    """Approve *version* for the org: ``pending`` to ``approved``.

    *can_publish* is the check of ``studio:publish`` that the caller made for
    *approver*. Anything but ``True`` raises :class:`ApprovalRefused` before
    any statement. Answers None when the bound org holds no such version.
    The publisher of the version and the owner of the package raise
    :class:`ApprovalRefused` (PKG-Q10). A version that is not ``pending``
    raises :class:`ApprovalConflict`. The move touches this version only.

    G8b decision 5: a ``pending`` version that holds TS files
    (:func:`holds_screen_files`) raises :class:`ApprovalConflict` with
    :data:`SCREEN_REVIEW_WAITS`, and nothing is written. The reader of SBX-6c
    shows the files.

    CE-4a: with *code_approval* True, a ``pending`` version whose files are
    all module files approves only when *files_sha256* equals the stored
    hash, read under the row lock. A missing or another hash raises
    :class:`ApprovalConflict` with :data:`FILES_NOT_READ`, and nothing is
    written. Each other version ignores *files_sha256*.

    L1b D3: with *code_screens* True too, a version whose files are each a
    module file, ``AGENTS.md`` or a source file (:func:`is_source_file`,
    L1b-2 D9) follows the same rule."""
    a = _member(approver)
    pid = _package_id(package_id)
    v = _version_number(version)
    _right(can_publish)
    current = await _review_row(db, pid, v)
    if current is None:
        return None
    if _same(current.published_by, a) or _same(current.owner_email, a):
        raise ApprovalRefused(SELF_APPROVAL)
    if current.review_status == "pending":
        found = (await db.execute(text(_REVIEW_FILE_PATHS_SQL), {"id": pid, "v": v})).first()
        if found is not None:
            _check_code_approve(found, current.review_status, code_approval, files_sha256,
                                code_screens)
    return await _move_review(db, a, pid, current, "approve", await _requester(db, pid, current))


async def reject_version(db: Any, rejecter: str, package_id: str, version: int, *,
                         can_publish: bool) -> PackageVersion | None:
    """Reject *version* for the org: ``pending`` to ``rejected``.

    The rule of the right is the rule of :func:`approve_version`. Any holder of
    ``studio:publish`` can reject, the publisher and the owner too, because a
    reject only narrows the share. A rejected version stays rejected.

    STU-CF-1a: it locks the package row ``FOR NO KEY UPDATE`` first
    (:data:`_REVIEW_APP_LOCK_SQL`), so it never passes a self approval of
    another version, which holds that row ``FOR SHARE``."""
    r = _member(rejecter)
    pid = _package_id(package_id)
    v = _version_number(version)
    _right(can_publish)
    await db.execute(text(_REVIEW_APP_LOCK_SQL), {"id": pid})
    current = await _review_row(db, pid, v)
    if current is None:
        return None
    return await _move_review(db, r, pid, current, "reject", await _requester(db, pid, current))


#: WS-STU I9b-2. The states from which an approval of an org account runs:
#: a ``pending`` version moves to ``approved``, and an ``approved`` version
#: keeps its state, so an admin can approve a reconnected account.
ACCOUNT_REVIEW_STATES = frozenset({"pending", "approved"})


@dataclass(frozen=True)
class AccountReview:
    """One version under its row lock, ready for the approval of an org
    account (WS-STU I9b-2). :func:`review_for_account` makes it, and
    :func:`record_account_review` writes the move and the audit row."""

    package_id: str
    version: int
    approver: str
    row: _ReviewRow
    requested_by: str
    #: STU-CF-1a (review P2-2): the stored hash that the approver sent and the
    #: store compared, for a version that only its owner approved. Else None.
    files_sha256: str | None = None

    @property
    def review_status(self) -> str:
        """The state of the version under the lock."""
        return self.row.review_status


async def review_for_account(db: Any, approver: str, package_id: str, version: int, *,
                             can_publish: bool,
                             code_approval: bool = False,
                             files_sha256: str | None = None,
                             code_screens: bool = False) -> AccountReview | None:
    """Lock *version* for the approval of an org account (WS-STU I9b-2).

    The rules of :func:`approve_version` hold: *can_publish* must be exactly
    ``True`` (:class:`ApprovalRefused`, before any statement), the version row
    is read ``FOR UPDATE OF v`` (:func:`_review_row`), and the publisher of
    the version and the owner of the package raise :class:`ApprovalRefused`
    (PKG-Q10). Answers None when the bound org holds no such version. A
    version that is not ``pending`` or ``approved`` raises
    :class:`ApprovalConflict` with its state. A ``pending`` version must pass
    the file rules of an approve with no ``files_sha256`` (G8b, CE-4a), so a
    version of modules is approved first with ``.../approval/approve``.

    STU-CF-1a (review P2-2): an ``approved`` version whose newest review row
    holds ``source: self`` (:func:`_self_reviewed`) was read by its owner
    only. It must pass the same file rules, with *files_sha256* equal to the
    stored hash and the same *code_approval* and *code_screens*. The approver
    reads the files first with :func:`tool_version_for_review`.

    Nothing is written. The caller writes with :func:`record_account_review`
    in the same transaction."""
    who = _member(approver)
    pid = _package_id(package_id)
    v = _version_number(version)
    _right(can_publish)
    current = await _review_row(db, pid, v)
    if current is None:
        return None
    if _same(current.published_by, who) or _same(current.owner_email, who):
        raise ApprovalRefused(SELF_APPROVAL)
    if current.review_status not in ACCOUNT_REVIEW_STATES:
        raise ApprovalConflict(
            f"The version is {current.review_status}, so no org account can be approved for "
            "it. Only a version that is pending or approved can.", current.review_status)
    checked: str | None = None
    if current.review_status == "pending":
        found = (await db.execute(text(_REVIEW_FILE_PATHS_SQL), {"id": pid, "v": v})).first()
        if found is not None:
            _check_code_approve(found, current.review_status, code_approval, None)
    elif await _self_reviewed(db, pid, v):
        found = (await db.execute(text(_REVIEW_FILE_PATHS_SQL), {"id": pid, "v": v})).first()
        if found is not None and holds_screen_files(found[0]):
            if _review_waits(found[0], code_approval, code_screens):
                raise ApprovalConflict(
                    _account_code_refusal(found[0], code_approval), current.review_status)
            _check_code_approve(found, current.review_status, code_approval, files_sha256,
                                code_screens)
            checked = str(found[1])
    return AccountReview(package_id=pid, version=v, approver=who, row=current,
                         requested_by=await _requester(db, pid, current), files_sha256=checked)


async def record_account_review(db: Any, review: AccountReview,
                                account: Mapping[str, Any]) -> str:
    """Write the review side of an approval of an org account, and give the
    new state (WS-STU I9b-2). A ``pending`` version moves to ``approved``
    through :func:`_move_review`. An ``approved`` version keeps its state.
    Each case writes ONE ``app_audit`` row (op :data:`REVIEW_OP`, review
    ``approved``) that names *account*. The caller holds the lock of
    :func:`review_for_account`."""
    if review.review_status == "pending":
        moved = await _move_review(db, review.approver, review.package_id, review.row,
                                   "approve", review.requested_by, account=account)
        return moved.review_status
    detail: dict[str, Any] = {
        "op": REVIEW_OP, "review": review.review_status, "by": review.approver,
        "requested_by": review.requested_by, "account": dict(account)}
    if review.files_sha256 is not None:
        # STU-CF-1a (review P2-2): the hash that this approver read.
        detail["files_sha256"] = review.files_sha256
    await _audit(db, review.approver, review.package_id, review.version, "action", detail)
    return review.review_status


@dataclass(frozen=True)
class PendingVersion:
    """One version that waits for the approval for the org (J2b-1).

    ``manifest`` is the FULL manifest of the version. A two-version diff is a
    later slice. ``requested_by`` and ``requested_at`` come from the newest
    request row. With no such row, ``requested_by`` is the owner and
    ``requested_at`` is None."""

    package_id: str
    name: str
    owner_email: str
    version: int
    published_by: str
    published_at: datetime
    manifest: dict[str, Any]
    requested_by: str
    requested_at: datetime | None


def _pending(row: Any) -> PendingVersion:
    manifest = row[6]
    if isinstance(manifest, str | bytes):
        manifest = json.loads(manifest)
    owner = str(row[2])
    return PendingVersion(
        package_id=str(row[0]), name=str(row[1]), owner_email=owner, version=int(row[3]),
        published_by=str(row[4]), published_at=row[5], manifest=dict(manifest or {}),
        requested_by=owner if row[7] is None else str(row[7]), requested_at=row[8])


async def list_pending_versions(db: Any, *, can_publish: bool,
                                limit: int = MAX_PENDING_PAGE) -> tuple[list[PendingVersion], bool]:
    """The ``pending`` versions of each package of the bound org, oldest
    first, at most *limit* (1 to :data:`MAX_PENDING_PAGE`). The second value
    is True when more rows wait past the page.

    *can_publish* is the check of ``studio:publish`` that the caller made.
    Anything but ``True`` raises :class:`ApprovalRefused` before any
    statement. A version in another state never shows, so the read names no
    private package. The read takes no lock and writes nothing."""
    _right(can_publish)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PENDING_PAGE:
        raise PackageStoreError(f"limit must be an integer from 1 to {MAX_PENDING_PAGE}")
    rows = (await db.execute(text(_PENDING_SQL), {"op": REVIEW_OP, "limit": limit + 1})).all()
    return [_pending(r) for r in rows[:limit]], len(rows) > limit


# --- the approver's read of a pending version (SBX-6c) -----------------------

#: ONE ``pending`` version of a package of the bound org, with its files and
#: the ``runtime.packages`` of its manifest (SBX-6c, ``agent_sandbox.md``
#: §12.7 decision 11). Like :data:`_PENDING_SQL`, it does not filter on the
#: member, because the approver is not the owner. RLS and the bound org scope
#: it. STU-CF-1a (review P2-2): an ``approved`` version whose newest review
#: row holds ``source: self`` shows too, so a second holder can read the files
#: before an approval of an org account. A version in another state, and a
#: version of an archived package, give no row. A read only: no lock.
_REVIEW_VERSION_SQL = (
    "SELECT a.id::text, a.name, a.owner_email, v.version, v.published_by, v.published_at, "
    "v.files, v.files_sha256, v.manifest #> '{runtime,packages}' "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.status <> 'archived' AND a.id = CAST(:id AS uuid) "
    "AND v.version = :v AND (v.review_status = 'pending' OR (v.review_status = 'approved' "
    "AND (SELECT r.detail->>'source' FROM app_audit r "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.app_id = v.app_id "
    "AND r.app_version = v.version AND r.kind = 'action' AND r.detail->>'op' = :op "
    "ORDER BY r.id DESC LIMIT 1) = 'self'))"
)


@dataclass(frozen=True)
class VersionForReview:
    """What the approver of one ``pending`` version reads (§12.7 decision 11).

    ``files`` is the map of the version, or an empty map when it holds none.
    A tool version holds the five files of ``PACKAGE_FILES``. G8.md decision
    5 widens the read to the files of any version. ``read_scopes`` and
    ``write_scopes`` are the lists of ``tool.json``, or None when the version
    is not a tool version or its ``tool.json`` does not read as those lists.
    ``packages`` is ``runtime.packages`` of the manifest, name to version.
    ``runs`` holds at most 5 rows of ``user_tool_runs`` of the package,
    newest first."""

    package_id: str
    name: str
    owner_email: str
    version: int
    published_by: str
    published_at: datetime
    files: dict[str, str]
    files_sha256: str | None
    read_scopes: tuple[str, ...] | None
    write_scopes: tuple[str, ...] | None
    packages: dict[str, str]
    runs: tuple[Any, ...]


def _scope_list(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return None
    return tuple(value)


def _tool_scopes(files: Mapping[str, Any]) -> tuple[tuple[str, ...] | None,
                                                    tuple[str, ...] | None]:
    """The read and the write scopes of ``tool.json``, each None when the
    file is missing or does not hold a list of text there. The approver
    still reads the raw file in ``files``."""
    if not is_tool_version(files):
        return None, None
    try:
        doc = json.loads(files[TOOL_MARKER])
    except (TypeError, ValueError):
        return None, None
    if not isinstance(doc, dict):
        return None, None
    return _scope_list(doc.get("read_scopes")), _scope_list(doc.get("write_scopes"))


def _package_pins(value: Any) -> dict[str, str]:
    doc = _loaded(value)
    if not isinstance(doc, dict):
        return {}
    return {str(k): str(v) for k, v in doc.items()}


async def tool_version_for_review(db: Any, package_id: str, version: int,
                                  can_publish: bool) -> VersionForReview | None:
    """The files, the scopes, the packages and the last runs of ONE
    ``pending`` version of the bound org, for its approver (SBX-6c,
    ``agent_sandbox.md`` §12.7 decision 11). STU-CF-1a: also of an
    ``approved`` version that only its owner approved, for the approval of
    an org account (:func:`review_for_account`).

    *can_publish* is the check of ``studio:publish`` that the caller made.
    Anything but ``True`` raises :class:`ApprovalRefused` before any
    statement. Answers None for a version in another state, a version or a
    package that does not exist, an archived package and a package of
    another org, so a holder
    learns nothing of a private package. The owner and the publisher may
    read it too: it is a read, and PKG-Q10 binds the approve. The read takes
    no lock and writes nothing."""
    from gateway.studio import user_tool_runs

    _right(can_publish)
    pid = _package_id(package_id)
    v = _version_number(version)
    row = (await db.execute(text(_REVIEW_VERSION_SQL), {"id": pid, "v": v, "op": REVIEW_OP})).first()
    if row is None:
        return None
    files = _loaded(row[6])
    files = dict(files) if isinstance(files, dict) else {}
    reads, writes = _tool_scopes(files)
    runs = await user_tool_runs.last_runs(db, pid)
    return VersionForReview(
        package_id=str(row[0]), name=str(row[1]), owner_email=str(row[2]), version=int(row[3]),
        published_by=str(row[4]), published_at=row[5], files=files,
        files_sha256=None if row[7] is None else str(row[7]), read_scopes=reads,
        write_scopes=writes, packages=_package_pins(row[8]), runs=tuple(runs))


# --- the viewer read of a screen (L1b) ----------------------------------------

#: STU-RUN-2 (task 6019). The files, the stored hash and the review state of
#: the LIVE version of a package of the member. The statement takes the number
#: from ``a.live_version``, so no caller names a version. A paused or an
#: archived package, a package of another member or org, and a package with no
#: published version give no row. A read only: no lock.
_OWNER_SCREEN_SQL = (
    "SELECT v.files, v.files_sha256, v.review_status "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id AND v.version = a.live_version "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.status <> 'archived' AND a.paused_at IS NULL "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid)"
)

#: L1b D4. The files and the stored hash of ONE approved version of a package
#: of the bound org. Like :data:`_REVIEW_VERSION_SQL`, it does not filter on
#: the member, because a viewer is not the owner. RLS and the bound org scope
#: it. The caller passes the version of the install that the viewer sees
#: (``package_host/viewer.installed_app``), never request input. A version in
#: another state, a paused or archived package and a package of another org
#: give no row. A read only: no lock.
_APPROVED_SCREEN_SQL = (
    "SELECT v.files, v.files_sha256 "
    "FROM app_versions v JOIN apps a ON a.id = v.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND v.organization_id = {_BOUND_ORG} "
    "AND a.format = 'manifest' AND a.status <> 'archived' AND a.paused_at IS NULL "
    "AND a.id = CAST(:id AS uuid) AND v.version = :v AND v.review_status = 'approved'"
)


@dataclass(frozen=True)
class ScreenFiles:
    """The screen files of one approved version (L1b D4).

    ``files`` holds each path of :func:`is_screen_source` (L1b-2 D9): each
    ``.ts`` and ``.tsx`` file outside ``modules/`` with no segment that
    starts with ``.``, and never a module file or ``AGENTS.md``. ``files_sha256`` is the stored hash of the version, the
    hash that the approver read. It covers each file of the version, so each
    file of ``files`` is a file that the approver read."""

    files: dict[str, str]
    files_sha256: str | None


class ScreenRejected(Exception):
    """An admin rejected the live version, so its code runs for nobody. The
    route answers 403 ``not_approved``, as for a viewer (STU-RUN-2)."""


def _screen_files(files: object, sha: object) -> ScreenFiles | None:
    """The :class:`ScreenFiles` of the stored *files* of one version, or None
    when it holds no screen file. A value that is not text never shows. A tool
    version (:func:`is_tool_version`) is never a screen, even when it holds
    ``screens/`` paths, because its approve takes no files hash."""
    found = _loaded(files)
    if not isinstance(found, dict) or is_tool_version(found):
        return None
    shown = {k: t for k, t in found.items() if is_screen_source(k) and isinstance(t, str)}
    if not shown:
        return None
    return ScreenFiles(files=shown, files_sha256=None if sha is None else str(sha))


async def owner_screen_files(db: Any, member: str, package_id: str) -> ScreenFiles | None:
    """The screen files of the LIVE version of the package *package_id* of
    *member* (STU-RUN-2, task 6019).

    The owner runs their own published version with no approval, as the owner
    of a stored tool does (:func:`runnable_tool_files`). A version that an admin
    rejected raises :class:`ScreenRejected`. None for a package of another
    member or org, a paused or an archived package, no published version, and a
    version with no screen file. The draft files never leave here."""
    row = (await db.execute(text(_OWNER_SCREEN_SQL), {
        "m": _member(member), "id": _package_id(package_id)})).first()
    if row is None:
        return None
    if str(row[2]) == "rejected":
        raise ScreenRejected
    return _screen_files(row[0], row[1])


async def screen_paused(db: Any) -> bool:
    """True when the code switch of the bound org is paused, for the viewer
    read of a screen (L1b D4). A fault of the read answers True too, so the
    route fails closed. It reads ``code_right.read_setting`` only: a viewer is
    not a writer, so it never asks ``code_refusal``."""
    try:
        return (await code_right.read_setting(db)).paused
    except Exception as exc:  # a fault of the read fails closed
        _log.warning("studio.packages.screen_pause_read_failed", error=type(exc).__name__)
        return True


async def approved_screen_files(db: Any, package_id: str, version: int) -> ScreenFiles | None:
    """The screen files of *version* of *package_id*, for a viewer (L1b D4).

    *db* is a session that the caller opened with ``tenant_session()``. The
    caller checks first that the viewer sees an install of this version.
    Answers None when the bound org holds no such approved version, or when
    the version holds no screen file (:func:`_screen_files`)."""
    pid = _package_id(package_id)
    v = _version_number(version)
    row = (await db.execute(text(_APPROVED_SCREEN_SQL), {"id": pid, "v": v})).first()
    return None if row is None else _screen_files(row[0], row[1])


# --- the save history of a draft (WS-STU G17) --------------------------------
#
# Each save of a draft is a row of ``studio_draft_revisions`` (migration 596
# at build): the whole manifest, its ``manifest_hash``, a diff against the
# revision before it, a message and the author. History is append-only: no
# statement here updates or deletes a revision. A revert writes a NEW revision
# with the old manifest. The draft itself stays in ``apps.manifest``, so a
# revision store adds no second draft. The callers hold the package row
# ``FOR UPDATE`` (``update_manifest``, ``rollback``, ``publish_version``,
# ``revert_to_revision``), so the next number is MAX + 1 with no race, and
# ``UNIQUE (app_id, seq)`` is the backstop. A new package row
# (``create_package``) is not visible to any other session, so it needs no
# lock.
#
# G17b (migration 600 at merge, 598 at build): each revision holds the FULL draft, the
# manifest and the draft files (``files``, ``files_sha256``). A revision
# holds a draft when the pair (``manifest_hash``, ``files_sha256``) is the
# same. ``save_draft_files`` writes a revision too. A NULL in ``files`` is a
# revision from before G17b, and it never holds a draft.
#
# ⚠️ No draft loses a state. When the stored draft is not the newest revision
# (a draft from before G17, or a write with NO_HISTORY), the next save, publish
# or rollback first keeps the stored draft as a revision of the author
# ``system``. Then it goes on.

#: The kinds of author. The server sets each one, never a request body.
AUTHOR_KINDS = frozenset({"member", "mira", "system"})
#: The author name of a save by Mira.
MIRA = "mira"
#: The author name of a revision that the store keeps by itself.
SYSTEM_AUTHOR = "metorite"
#: The longest message, in characters. The CHECK of the migration holds the same number.
MAX_MESSAGE_CHARS = 500
#: The longest stored diff, in UTF-8 bytes. The CHECK of the migration holds the same number.
MAX_DIFF_BYTES = 262144
#: The most revisions in one page of :func:`list_revisions`.
MAX_REVISIONS_PAGE = 100
#: The message of revision 1 of a new package.
CREATED_TEXT = "Created the draft."
#: The message of a save that names no message.
SAVED_TEXT = "Saved the draft."
#: The message of the revision that keeps a stored draft that no revision holds.
OUTSIDE_TEXT = "The draft changed outside the save history. The store kept it."
#: The message of a revert that names no message.
REVERT_TEXT = "Reverted to revision {seq}."
#: The message of the revision that a rollback of A4 writes.
ROLLBACK_TEXT = "Rolled back to version {version}."
#: The refusal of a revert to the draft that the draft holds now.
REVERT_SAME = "The draft already holds that revision. Nothing was written."
#: The diff text of a diff that is too large to store.
DIFF_TOO_LARGE = ("The diff is larger than 256 KiB, so it is not stored. Compare the two "
                  "revisions.")
#: The text of a file whose change has no line diff (task 5988).
DIFF_FILE_TOO_LARGE = "This change is too large to list here. Compare the two revisions."
#: The message of a file save (G17b).
FILES_SAVED_TEXT = "Saved the draft files."
#: The message of a file save that clears the files (G17b).
FILES_CLEARED_TEXT = "Cleared the draft files."
#: The SHA-256 of the canonical JSON of no files, ``{}`` (G17b). A revision of
#: a draft with no files holds ``{}`` and this hash. NULL in a revision means
#: a revision from before G17b.
EMPTY_FILES_SHA = hashlib.sha256(b"{}").hexdigest()


@dataclass(frozen=True)
class _Files:
    """The draft files of one snapshot (G17b): the map, its JSON text for a
    revision row, and the hash of :func:`files_text`. No files is
    :data:`_NO_FILES`, never None."""

    doc: dict[str, str]
    encoded: str
    sha: str


_NO_FILES = _Files({}, "{}", EMPTY_FILES_SHA)


def _draft_snap(value: Any, sha: str | None) -> _Files:
    """The stored draft files and their stored hash as :class:`_Files`. A NULL
    hash is a draft with no files."""
    if sha is None:
        return _NO_FILES
    doc = _files_doc(value)
    if not doc:
        return _NO_FILES
    return _Files(doc, json.dumps(doc, ensure_ascii=False), str(sha))


async def _draft_files_now(db: Any, m: str, pid: str) -> _Files:
    """The draft files of the package as they are now. The caller holds the
    package row lock. No row reads as no files."""
    row = (await db.execute(text(_DRAFT_FILES_SQL), {"m": m, "id": pid})).first()
    if row is None:
        return _NO_FILES
    return _draft_snap(row[0], None if row[1] is None else str(row[1]))


@dataclass(frozen=True)
class Author:
    """Who made a save. ``kind`` is one of :data:`AUTHOR_KINDS`. ``name`` is
    the member email for ``member``, :data:`MIRA` for ``mira`` and
    :data:`SYSTEM_AUTHOR` for ``system``."""

    kind: str
    name: str


class _NoHistory:
    """The type of :data:`NO_HISTORY`. It has one value only."""

    def __repr__(self) -> str:
        return "NO_HISTORY"


#: The author value of a caller that the spec exempts from the save history.
#: The value is explicit, so no caller skips the history by a missing argument
#: (R7). ``None`` is not a legal author.
NO_HISTORY = _NoHistory()


def member_author(email: str) -> Author:
    """The author of a save that a member made. The caller takes the email
    from the session, never from a request body (R5)."""
    return Author("member", _member(email))


#: The author of a save that Mira made.
MIRA_AUTHOR = Author("mira", MIRA)
_SYSTEM = Author("system", SYSTEM_AUTHOR)


def _author(author: object) -> Author | None:
    """An :class:`Author` that the CHECKs of the migration take, or None for
    :data:`NO_HISTORY`. The refusal names no value."""
    if author is NO_HISTORY:
        return None
    if not isinstance(author, Author) or author.kind not in AUTHOR_KINDS:
        raise PackageStoreError("author must be an Author of a known kind, or NO_HISTORY")
    if author.kind == "member":
        return member_author(author.name)
    expected = MIRA if author.kind == "mira" else SYSTEM_AUTHOR
    if author.name != expected:
        raise PackageStoreError(f"the author of kind {author.kind} is {expected}")
    return author


def _message(message: object) -> str:
    """The text of a revision, with the checks of the release notes."""
    if not isinstance(message, str):
        raise _refuse("$.message", "The message is text.")
    if "\x00" in message:
        raise _refuse("$.message", "The message holds a NUL character. Remove it.")
    try:
        message.encode("utf-8")
    except UnicodeEncodeError:
        raise _refuse("$.message", "The message holds a lone surrogate. Remove it.") from None
    if looks_like_secret(message):
        raise _refuse("$.message", "The message looks like a secret. Remove it.")
    if len(message) > MAX_MESSAGE_CHARS:
        raise _refuse("$.message", f"The message is longer than {MAX_MESSAGE_CHARS} characters.")
    return message


def _revision_number(seq: object) -> int:
    """A revision number is an int from 1 to :data:`MAX_VERSION`."""
    if isinstance(seq, bool) or not isinstance(seq, int) or not 1 <= seq <= MAX_VERSION:
        raise PackageStoreError(f"revision must be an integer from 1 to {MAX_VERSION}")
    return seq


@dataclass(frozen=True)
class DraftRevision:
    """One save of a draft. ``manifest``, ``diff`` and ``files`` are None in
    the answer of :func:`list_revisions`, which carries the metadata only.

    G17b: ``files`` is the map of the draft files at this revision, and
    ``files_sha256`` its hash. ``{}`` is a draft with no files. A
    ``files_sha256`` of None is a revision from before G17b."""

    package_id: str
    seq: int
    manifest: dict[str, Any] | None
    manifest_hash: str
    diff: str | None
    message: str
    author_kind: str
    author: str
    on_behalf_of: str
    restores: int | None
    created_at: datetime
    files: dict[str, str] | None = None
    files_sha256: str | None = None


def _revision(row: Any) -> DraftRevision:
    """A revision row. The two G17b columns come last. A fake or an old
    caller can give the 11 columns of G17, and then both read None."""
    manifest = _jsonb(row[2])
    files = _jsonb(row[11]) if len(row) > 11 else None
    sha = row[12] if len(row) > 12 else None
    return DraftRevision(
        package_id=str(row[0]), seq=int(row[1]),
        manifest=None if manifest is None else dict(manifest),
        manifest_hash=str(row[3]), diff=None if row[4] is None else str(row[4]),
        message=str(row[5] or ""), author_kind=str(row[6]), author=str(row[7]),
        on_behalf_of=str(row[8]), restores=None if row[9] is None else int(row[9]),
        created_at=row[10],
        files=None if files is None else {str(k): str(v) for k, v in dict(files).items()},
        files_sha256=None if sha is None else str(sha))


_REVISION_RETURNING = (
    "app_id::text, seq, NULL, manifest_hash, NULL, message, author_kind, author, "
    "on_behalf_of, restores, created_at, NULL, files_sha256")

#: One statement takes the next number. The caller holds the package row lock.
#: The org comes from the column DEFAULT, the bound tenant. ``:files`` and
#: ``:files_sha`` are the full draft files of the revision (G17b), never NULL.
_REVISION_INSERT_SQL = (
    "INSERT INTO studio_draft_revisions (app_id, seq, manifest, manifest_hash, diff, "
    "message, author_kind, author, on_behalf_of, restores, files, files_sha256) "
    "SELECT CAST(:id AS uuid), COALESCE(MAX(seq), 0) + 1, CAST(:manifest AS jsonb), "
    ":hash, :diff, :message, :kind, :author, :m, CAST(:restores AS integer), "
    "CAST(:files AS jsonb), :files_sha "
    f"FROM studio_draft_revisions WHERE organization_id = {_BOUND_ORG} "
    "AND app_id = CAST(:id AS uuid) "
    f"RETURNING {_REVISION_RETURNING}"
)

#: The newest revision of a package, for the store only. The caller holds the
#: package row lock, so the member filter ran on that row. G17b: it reads the
#: files too, for the pair and the diff.
_REVISION_LATEST_SQL = (
    "SELECT seq, manifest, manifest_hash, files, files_sha256 FROM studio_draft_revisions "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "ORDER BY seq DESC LIMIT 1"
)

_REVISION_SCOPE = (
    "FROM studio_draft_revisions r JOIN apps a "
    "ON a.organization_id = r.organization_id AND a.id = r.app_id "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = :m AND a.id = CAST(:id AS uuid) "
)

#: One page of revisions, newest first: at most ``:limit``, each older than
#: the cursor ``:before``. No manifest, no diff and no files.
_REVISION_LIST_SQL = (
    "SELECT r.app_id::text, r.seq, NULL, r.manifest_hash, NULL, r.message, "
    "r.author_kind, r.author, r.on_behalf_of, r.restores, r.created_at, NULL, "
    "r.files_sha256 "
    f"{_REVISION_SCOPE}"
    "AND r.seq < CAST(:before AS bigint) ORDER BY r.seq DESC LIMIT :limit"
)

_REVISION_GET_SQL = (
    "SELECT r.app_id::text, r.seq, r.manifest, r.manifest_hash, r.diff, r.message, "
    "r.author_kind, r.author, r.on_behalf_of, r.restores, r.created_at, r.files, "
    "r.files_sha256 "
    f"{_REVISION_SCOPE}"
    "AND r.seq = :s"
)


def _file_diff(path: str, before: str | None, after: str | None, seq: int,
               budget: Budget | None = None) -> str:
    """The unified diff of one file of the draft (G17b). An added file comes
    from ``/dev/null``, and a removed file goes to it. A change of the line
    ends only, which the line diff cannot show, gives a short note."""
    old = f"revision {seq}/{path}" if before is not None else "/dev/null"
    new = f"revision {seq + 1}/{path}" if after is not None else "/dev/null"
    try:
        out = "\n".join(unified_diff(
            [] if before is None else before.splitlines(),
            [] if after is None else after.splitlines(),
            old, new, budget or Budget(), 3))
    except TooFar:  # task 5988: no line diff, and the text says so
        return f"--- {old}\n+++ {new}\n@@ {DIFF_FILE_TOO_LARGE} @@"
    return out or f"--- {old}\n+++ {new}\n@@ The line ends changed. @@"


def revision_diff(before: dict[str, Any] | None, after: dict[str, Any],
                  before_seq: int | None, *,
                  before_files: Mapping[str, str] | None = None,
                  after_files: Mapping[str, str] | None = None) -> str:
    """The unified diff of *before* to *after*, as text. "" when *before* is
    None (revision 1). Each side is the JSON of the manifest with sorted keys
    and an indent of 2, so a diff names lines that a person can read.

    G17b: then one unified diff for each draft file that changed, in the
    order of the paths. *before_files* of None (a revision from before G17b)
    reads as no files. The whole text has the one cap: a diff over
    :data:`MAX_DIFF_BYTES` gives :data:`DIFF_TOO_LARGE`. The two revisions
    still hold their whole manifests and files."""
    if before is None:
        return ""

    def lines(doc: dict[str, Any]) -> list[str]:
        return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False).splitlines()

    seq = before_seq or 0
    parts: list[str] = []
    budget = Budget()  # task 5988: one stop for the manifest and every file
    try:
        head = "\n".join(unified_diff(
            lines(before), lines(after), f"revision {seq}", f"revision {seq + 1}", budget, 3))
    except TooFar:
        head = f"--- revision {seq}\n+++ revision {seq + 1}\n@@ {DIFF_FILE_TOO_LARGE} @@"
    if head:
        parts.append(head)
    size = len(head.encode("utf-8", "surrogatepass"))
    old_files, new_files = dict(before_files or {}), dict(after_files or {})
    for path in sorted(old_files.keys() | new_files.keys()):
        a, b = old_files.get(path), new_files.get(path)
        if a == b:
            continue
        part = _file_diff(path, a, b, seq, budget)
        size += len(part.encode("utf-8", "surrogatepass")) + 1
        if size > MAX_DIFF_BYTES:
            return DIFF_TOO_LARGE
        parts.append(part)
    out = "\n".join(parts)
    if len(out.encode("utf-8", "surrogatepass")) > MAX_DIFF_BYTES:
        return DIFF_TOO_LARGE
    return out


@dataclass(frozen=True)
class _Latest:
    seq: int
    manifest: dict[str, Any]
    manifest_hash: str
    #: The draft files of the revision, or None for a revision from before G17b.
    files: _Files | None


def _holds(latest: _Latest | None, manifest: dict[str, Any], files: _Files) -> bool:
    """True when *latest* holds the draft: the pair (``manifest_hash``,
    ``files_sha256``) is the same (G17b). A revision from before G17b holds
    no known files, so it never holds a draft."""
    return (latest is not None and latest.files is not None
            and latest.manifest_hash == manifest_hash(manifest)
            and _same_pictures(latest.manifest, manifest)
            and latest.files.sha == files.sha)


async def _latest_revision(db: Any, pid: str) -> _Latest | None:
    row = (await db.execute(text(_REVISION_LATEST_SQL), {"id": pid})).first()
    if row is None:
        return None
    files: _Files | None = None
    if row[4] is not None:
        doc = _files_doc(row[3])
        files = _Files(doc, json.dumps(doc, ensure_ascii=False), str(row[4]))
    return _Latest(seq=int(row[0]), manifest=dict(_jsonb(row[1])), manifest_hash=str(row[2]),
                   files=files)


async def _insert_revision(db: Any, m: str, pid: str, manifest: dict[str, Any], encoded: str,
                           who: Author, message: str, *, files: _Files,
                           before: _Latest | None,
                           restores: int | None = None) -> DraftRevision:
    """Append one revision. *before* is the newest revision, or None. *files*
    are the full draft files of the revision (G17b)."""
    # Task 5988: in a thread, so a slow diff never stops the event loop. The function is
    # pure: it touches no session and no context variable.
    diff = await asyncio.to_thread(
        revision_diff,
        None if before is None else before.manifest, manifest,
        None if before is None else before.seq,
        before_files=None if before is None or before.files is None else before.files.doc,
        after_files=files.doc)
    row = (await db.execute(text(_REVISION_INSERT_SQL), {
        "id": pid, "manifest": encoded, "hash": manifest_hash(manifest), "diff": diff,
        "message": message, "kind": who.kind, "author": who.name, "m": m,
        "restores": restores, "files": files.encoded, "files_sha": files.sha})).first()
    if row is None:  # pragma: no cover - the INSERT .. SELECT always answers a row
        raise PackageStoreError("The revision was not written.")
    found = _revision(row)
    return DraftRevision(**{**found.__dict__, "manifest": dict(manifest), "diff": diff,
                            "files": dict(files.doc), "files_sha256": files.sha})


async def _keep_stored(db: Any, m: str, pid: str, stored: dict[str, Any],
                       stored_files: _Files) -> _Latest:
    """The newest revision, when it holds the stored draft: *stored* and
    *stored_files*. Else the store first keeps the stored draft as a revision
    of the author ``system``, and answers that one."""
    latest = await _latest_revision(db, pid)
    if latest is not None and _holds(latest, stored, stored_files):
        return latest
    kept = json.dumps(stored, ensure_ascii=False)
    found = await _insert_revision(db, m, pid, stored, kept, _SYSTEM, OUTSIDE_TEXT,
                                   files=stored_files, before=latest)
    return _Latest(seq=found.seq, manifest=dict(stored), manifest_hash=found.manifest_hash,
                   files=stored_files)


async def _record_save(db: Any, m: str, pid: str, stored: dict[str, Any],
                       manifest: dict[str, Any], encoded: str, who: Author, message: str, *,
                       stored_files: _Files, files: _Files,
                       restores: int | None = None) -> DraftRevision | None:
    """Append the revision of a save. The caller holds the package row lock and
    read the draft before the save: *stored* and *stored_files*. *manifest*
    and *files* are the draft after the save (G17b). Answers None when the
    save changed neither."""
    latest = await _keep_stored(db, m, pid, stored, stored_files)
    if _holds(latest, manifest, files):
        return None
    return await _insert_revision(db, m, pid, manifest, encoded, who, message, files=files,
                                  before=latest, restores=restores)


async def _revision_holding(db: Any, m: str, pid: str, draft: dict[str, Any],
                            encoded: str, *, files: _Files) -> int:
    """The number of the newest revision when it holds the draft: *draft* and
    *files* (G17b). Else the store writes a ``system`` revision of the draft
    first, and answers its number. The caller holds the package row lock.
    *encoded* is the JSON text of *draft*."""
    latest = await _latest_revision(db, pid)
    if latest is not None and _holds(latest, draft, files):
        return latest.seq
    found = await _insert_revision(db, m, pid, draft, encoded, _SYSTEM, OUTSIDE_TEXT,
                                   files=files, before=latest)
    return found.seq


async def list_revisions(db: Any, member: str, package_id: str, *,
                         limit: int = MAX_REVISIONS_PAGE,
                         before: int | None = None) -> list[DraftRevision]:
    """One page of the revisions of a package of *member*, newest first, with
    no manifest and no diff: at most *limit* (1 to :data:`MAX_REVISIONS_PAGE`),
    and only the revisions older than *before* when it is given. A package of
    another member or org answers an empty list."""
    if (isinstance(limit, bool) or not isinstance(limit, int)
            or not 1 <= limit <= MAX_REVISIONS_PAGE):
        raise PackageStoreError(f"limit must be an integer from 1 to {MAX_REVISIONS_PAGE}")
    cursor = MAX_VERSION + 1 if before is None else _revision_number(before)
    rows = (await db.execute(text(_REVISION_LIST_SQL), {
        "m": _member(member), "id": _package_id(package_id), "before": cursor,
        "limit": limit})).all()
    return [_revision(r) for r in rows]


async def get_revision(db: Any, member: str, package_id: str, seq: int) -> DraftRevision | None:
    """One revision, with its manifest and its diff, or None."""
    _revision_number(seq)
    row = (await db.execute(text(_REVISION_GET_SQL), {
        "m": _member(member), "id": _package_id(package_id), "s": seq})).first()
    return None if row is None else _revision(row)


#: The refusal of a revert that would remove a published part.
REVERT_DROPS_LIVE_TEXT = ("This revert would remove a published record type or field, and a "
                          "published part cannot be removed yet. Nothing was written.")


class RevertDropsLive(Exception):
    """A revert would remove a published record type or field that the draft
    holds now (G17 routes, task 5293). ``problems`` names each part, as the
    ``objects_store.SyncProblem`` of the sync plan. Nothing was written."""

    def __init__(self, problems: Sequence[objects_store.SyncProblem]) -> None:
        super().__init__(REVERT_DROPS_LIVE_TEXT)
        self.problems: list[objects_store.SyncProblem] = list(problems)


async def _check_keeps_live(db: Any, pid: str, now: Mapping[str, Any],
                            back: Mapping[str, Any]) -> None:
    """The rule of the G5 undo, for a revert: a revert must not remove a
    published record type or field that the draft *now* holds. The sync plan
    of ``objects_store`` names the removals (:func:`objects_store.removed_parts`)
    of each draft. A removal of *back* that *now* already has is no new
    removal, and neither is a field of an object that *now* already lacks. So
    a part that the draft lacks never blocks. A new removal raises
    :class:`RevertDropsLive`. The caller holds the package row lock and calls
    this before any write."""
    had = {(p.object, p.field)
           for p in await objects_store.removed_parts(db, pid, now.get("objects"))}
    lost = [p for p in await objects_store.removed_parts(db, pid, back.get("objects"))
            if (p.object, p.field) not in had and (p.object, None) not in had]
    if lost:
        raise RevertDropsLive(lost)


async def revert_to_revision(db: Any, member: str, package_id: str, seq: int, *,
                             author: Author, expected_hash: str | None = None,
                             message: str = "",
                             studio_held: bool | None = None,
                             files_expected_hash: str | None = None,
                             ) -> tuple[Package, DraftRevision] | None:
    """Set the draft to the manifest and the files of revision *seq*, as a NEW
    revision.

    No revision is lost: the revert appends one that copies *seq*, and
    ``restores`` names *seq*. Under the package row lock it reads the stored
    draft, its files and the revision, runs :func:`check_manifest` on the
    copy, and writes the draft through the statement of
    :func:`update_manifest`. So the name and the description follow the
    copy. The copy keeps the ``logo`` stamp of the draft (STU-LOGO,
    :func:`_keep_logo`), because the store holds only the logo of now. A revert always writes a revision, so *author* is an
    :class:`Author` and never :data:`NO_HISTORY`.

    **The files (G17b).** The draft files follow the revision. When the
    restored map holds a code file (:func:`code_paths`: each file but
    ``listing.json``, PUB-2a), the call asks the code-right gate in this
    session first (*studio_held* as for :func:`publish_version`), and a
    refusal raises :class:`CodeRefused`. Then :func:`check_draft_files` runs
    on the map, so a refusal of a path, a limit or a key shape raises. Each
    refusal writes nothing. An empty map clears the draft files with no
    gate. A revision from before G17b (``files_sha256`` None) holds no known
    files, so the revert keeps the current draft files as they are.

    **The module set (CE-3c rule B).** The draft takes the module set of the
    revision. So a revert to the revision before a merge drops the module,
    and a revert to a revision with a module brings it back. After the gate,
    :func:`_check_restored_files` refuses a module under a live tool version,
    and writes nothing.

    **The published parts (G17 routes, task 5293).** Then
    :func:`_check_keeps_live` runs the rule of the G5 undo: a revert that
    would remove a published record type or field that the draft holds now
    raises :class:`RevertDropsLive`, and writes nothing.

    Answers None for a missing package or a missing revision. Raises
    :class:`PackageStoreError` (:data:`REVERT_SAME`) when the draft holds that
    manifest and those files now, and :class:`DraftChanged` for a stale
    *expected_hash*. With *files_expected_hash*, ``draft_files_sha256`` must
    equal it under the same row lock, or :class:`DraftChanged` raises, as for
    :func:`publish_version` (task 5361). So a save of the files only is seen.
    A draft with no files has the hash :data:`EMPTY_FILES_SHA` here
    (:func:`_draft_snap`), never None. Each refusal writes nothing. The route
    ``POST /studio/packages/{id}/revisions/{seq}/revert`` calls this function.
    """
    m = _member(member)
    pid = _package_id(package_id)
    seq = _revision_number(seq)
    who = _author(author)
    if who is None:
        raise PackageStoreError("A revert writes a revision, so it needs an Author.")
    note = _message(message)
    current = await get_package(db, m, pid, for_update=True)
    if current is None:
        return None
    _expect(current.manifest, expected_hash)
    old = await get_revision(db, m, pid, seq)
    if old is None or old.manifest is None:
        return None
    # STU-LOGO (PR 4187 review P2-1): the copy keeps the stamp of the logo that the store
    # holds now. No revision keeps a logo, so an older stamp would name a logo that is gone.
    restored = await _held_pictures(
        db, pid, _keep_logo(old.manifest, current.manifest, stored_wins=True))
    # A stored revision holds its own dotted targets (REL-R4a), as a rollback
    # holds those of its version (_check_publishable).
    encoded = await asyncio.to_thread(check_manifest, restored, held=held_targets(restored), package_id=pid)
    if current.manifest.get("id") != old.manifest.get("id"):  # pragma: no cover - the id is fixed
        raise PackageStoreError(ID_FIXED, [ManifestError(path="$.id", message=ID_FIXED)])
    now_files = await _draft_files_now(db, m, pid)
    if files_expected_hash is not None and files_expected_hash != now_files.sha:
        raise DraftChanged(DRAFT_CHANGED_TEXT)
    back = (now_files if old.files_sha256 is None
            else _draft_snap(old.files, old.files_sha256))
    if (manifest_hash(old.manifest) == manifest_hash(current.manifest)
            and _same_pictures(restored, current.manifest)
            and back.sha == now_files.sha):
        raise PackageStoreError(REVERT_SAME)
    if code_paths(back.doc):  # PUB-2a: listing.json alone is not code
        refusal = await code_right.code_refusal(db, m, studio_held=studio_held)
        if refusal is not None:
            raise CodeRefused(refusal)
    if back.doc:
        await _check_restored_files(db, m, pid, current.live_version, back.doc)
        files_encoded, files_sha = await asyncio.to_thread(check_draft_files, back.doc)
        back = _Files(back.doc, files_encoded, files_sha)
    await _check_keeps_live(db, pid, current.manifest, old.manifest)
    row = (await db.execute(text(_UPDATE_SQL), {
        "m": m, "id": pid, "manifest": encoded, "name": old.manifest["name"],
        "desc": old.manifest["purpose"]})).first()
    if row is None:  # pragma: no cover - the row is locked
        return None
    if back.sha != now_files.sha:
        await db.execute(text(_DRAFT_FILES_UPDATE_SQL), {
            "m": m, "id": pid, "files": back.encoded if back.doc else None,
            "sha": back.sha if back.doc else None})
    revision = await _record_save(db, m, pid, current.manifest, restored, encoded, who,
                                  note or REVERT_TEXT.format(seq=seq), stored_files=now_files,
                                  files=back, restores=seq)
    if revision is None:  # pragma: no cover - REVERT_SAME refused an equal draft
        raise PackageStoreError(REVERT_SAME)
    return _package(row), revision


# --- the draft as a folder (WS-STU ONE-3, ai_studio.md §6.5) ----------------

#: ONE-3. The draft of ONE package of the member in ONE statement: the
#: manifest, the files and their stored hash. So the folder and its base
#: (``tree_sha``) always read the same draft.
_DRAFT_TREE_SQL = (
    "SELECT manifest, draft_files, draft_files_sha256 FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid)"
)

#: ONE-3. The ONE row lock of a folder save. It reads the package, the
#: files and their stored hash, as :data:`_DRAFT_FILES_LOCK_SQL` does, so the
#: base check, the checks and the one revision read one draft.
_DRAFT_TREE_LOCK_SQL = (
    f"SELECT {_PACKAGE_COLUMNS}, draft_files, draft_files_sha256 FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid) FOR UPDATE"
)


@dataclass(frozen=True)
class DraftTree:
    """The draft of one package as a folder (ONE-3). ``folder`` maps each
    folder path to its text (``studio_folder.split_folder``). ``tree_sha`` is
    the base that a save names (``studio_folder.tree_sha``). ``files`` is the
    stored file map, so a folder route checks the files only when a save
    changes them, as :func:`save_draft_tree` does (STU-ONE-5). ``manifest_id`` is
    the id of the stored manifest, which an overwrite keeps (STU-MCP S2).
    ``manifest`` is the stored manifest, for :func:`folder_changes`."""

    folder: dict[str, str]
    tree_sha: str
    manifest_hash: str
    files_sha256: str | None
    files: Mapping[str, str] = dataclasses.field(default_factory=dict)
    manifest_id: str | None = None
    manifest: Mapping[str, Any] = dataclasses.field(default_factory=dict)


@dataclass(frozen=True)
class FolderChanges:
    """The files that a save adds, changes and removes, by folder path (STU-MCP S2b)."""

    added: list[str]
    changed: list[str]
    removed: list[str]


def folder_changes(current: DraftTree, manifest: dict[str, Any],
                   files: Mapping[str, str]) -> FolderChanges:
    """What :func:`save_draft_tree` of *manifest* and *files* changes in the folder of
    *current*. Both sides come from the one split, so the spaces of a sent file are no
    change. The logo and the graphics that the save keeps are no change. Pure."""
    after = split_folder(
        _stored_pictures(_keep_logo(manifest, current.manifest), current.manifest), files)
    was = current.folder
    return FolderChanges(sorted(after.keys() - was.keys()),
                         sorted(p for p in after.keys() & was.keys() if after[p] != was[p]),
                         sorted(was.keys() - after.keys()))


def _draft_tree(manifest: dict[str, Any], files: Mapping[str, str],
                files_sha: str | None, *, split: bool = True) -> DraftTree:
    found = manifest_hash(manifest)
    folder = split_folder(manifest, files) if split else {}
    return DraftTree(folder=folder, tree_sha=tree_sha(found, files_sha), manifest_hash=found,
                     files_sha256=files_sha, files=dict(files),
                     manifest_id=manifest.get("id"), manifest=manifest)


async def get_draft_tree(db: Any, member: str, package_id: str) -> DraftTree | None:
    """The draft of the package *package_id* of *member* as a folder, or None
    (ONE-3). Only the owner reads it: a package of another member or of
    another org answers None. A stored path that the folder cannot show
    raises ``studio_folder.FolderRefused``."""
    m = _member(member)
    pid = _package_id(package_id)
    row = (await db.execute(text(_DRAFT_TREE_SQL), {"m": m, "id": pid})).first()
    if row is None:
        return None
    sha = None if row[2] is None else str(row[2])
    return _draft_tree(_json_doc(row[0]), _draft_snap(row[1], sha).doc, sha)


@dataclass(frozen=True)
class NamedTree:
    """The locked draft that a ``tree_sha`` names (STU-MCP S1). The two hashes
    are what :func:`publish_version` compares. ``live`` is the live version when
    it holds this same draft, so a publish of it would change nothing."""

    manifest_hash: str
    files_sha256: str | None
    live: PackageVersion | None


async def live_version(db: Any, package_id: str) -> int | None:
    """The live version of the package now (STU-MCP S3b-2). The caller holds the
    row lock of :func:`name_draft_tree`, so no publish changes it after this read."""
    return (await db.execute(text("SELECT live_version FROM apps WHERE id = CAST(:pid AS uuid)"),
                             {"pid": package_id})).scalar_one()


async def read_tree_sha(db: Any, member: str, package_id: str) -> str | None:
    """The ``tree_sha`` of the draft of *member*, as :func:`name_draft_tree` compares it, or None.
    It takes no lock and it splits no folder, so a draft that a folder cannot show has one too."""
    row = (await db.execute(text(_DRAFT_TREE_SQL), {
        "m": _member(member), "id": _package_id(package_id)})).first()
    if row is None:
        return None
    return tree_sha(manifest_hash(_json_doc(row[0])), None if row[2] is None else str(row[2]))


async def name_draft_tree(db: Any, member: str, package_id: str, expected: str
                          ) -> NamedTree | None:
    """Lock the draft of *member* and name it by its ``tree_sha`` (STU-MCP S1,
    ``ai_studio.md`` §6.9), or None when the member owns no such package.

    The lock is the row lock of :func:`save_draft_tree`, and it stays until the
    end of the transaction. So no save lands between this compare and the
    :func:`publish_version` that follows in the same session. A stored draft
    whose ``tree_sha`` is not *expected* raises :class:`DraftChanged`, and
    nothing is written.

    ``manifest_hash`` leaves the graphics and the logo out, so ``live`` compares
    them too. Without that, a draft with a new graphic reads as live, and an
    agent can never publish it."""
    m = _member(member)
    pid = _package_id(package_id)
    row = (await db.execute(text(_DRAFT_TREE_LOCK_SQL), {"m": m, "id": pid})).first()
    if row is None:
        return None
    current = _package(row)
    sha = None if row[14] is None else str(row[14])
    found = manifest_hash(current.manifest)
    if tree_sha(found, sha) != expected:
        raise DraftChanged(DRAFT_CHANGED_TEXT)
    live = (None if current.live_version is None
            else await get_version(db, m, pid, current.live_version))
    if (live is None or live.manifest is None or manifest_hash(live.manifest) != found
            or not _same_pictures(live.manifest, current.manifest)
            or live.manifest.get("logo") != current.manifest.get("logo")
            or await version_files_sha256(db, m, pid, live.version) != sha):
        live = None
    return NamedTree(found, sha, live)


async def tree_code_refusal(db: Any, member: str, files: Mapping[str, str],
                            stored: Mapping[str, str], *, studio_held: bool | None,
                            whole: bool = False) -> code_right.Refusal | None:
    """The code-right gate of :func:`save_draft_tree`, for a check that
    writes nothing (STU-ONE-5 review P2b). The save asks
    ``code_right.code_refusal`` only when the code files changed and are not
    empty, and so does this. So ``POST .../tree/check`` and ``POST
    /studio/folder/check`` agree with the push. *stored* is the stored file
    map, and empty for a new draft. Ask *studio_held* before *db*.

    PUB-2a: the code files are the files of :func:`_code_files`, each file
    but ``listing.json``. So an edit of ``listing.json`` alone asks no gate,
    as an edit of ``app.json`` asks none.

    STU-MCP S2: with *whole* (an overwrite), a folder with no code asks the gate
    too when the draft holds code. A revert asks the code right, so a member
    without it could not bring the removed files back."""
    if not _asks_code_right(files, stored, whole=whole):
        return None
    return await code_right.code_refusal(db, member, studio_held=studio_held)


def _asks_code_right(files: Mapping[str, str], stored: Mapping[str, str], *,
                     whole: bool) -> bool:
    """True when a tree save of *files* over *stored* needs the code right. The
    ONE rule of the save and of its check."""
    code = _code_files(files)
    return code != _code_files(stored) and (whole or bool(code))


def _code_files(files: Mapping[str, str]) -> dict[str, str]:
    """The entries of *files* whose path is code (:func:`code_paths`, PUB-2a).
    The tree save and its check compare these, so a change of ``listing.json``
    alone is not a change of code."""
    return {str(p): files[p] for p in code_paths(files)}  # type: ignore[index]


async def save_draft_tree(db: Any, member: str, package_id: str, manifest: dict[str, Any],
                          files: Mapping[str, str], *, base: str,
                          author: Author | _NoHistory,
                          studio_held: bool | None,
                          open_keys: Mapping[str, bool] | None = None,
                          whole: bool = False) -> DraftTree | None:
    """Save a joined folder as the draft of the package *package_id* of
    *member*: the manifest and the files, under ONE row lock, with ONE
    revision (ONE-3, ``ai_studio.md`` §6.5 rule 5).

    *manifest* and *files* come from ``studio_folder.join_folder``. *base* is
    the ``tree_sha`` that the caller read. The order is fixed, and each
    refusal writes nothing:

    1. :func:`check_manifest`, before the database, with the held targets of
       *manifest* (as :func:`update_manifest`).
    2. The row lock (:data:`_DRAFT_TREE_LOCK_SQL`). A stored draft whose
       ``tree_sha`` is not *base* raises :class:`DraftChanged`.
    3. The id rule (:data:`ID_FIXED`), the keys that an org off their flag may not add
       (:func:`dark_key_errors` with *open_keys*, STU-LAND), and the held targets (:func:`_check_held`).
    4. Only when the file map changed: the module files must stay byte-equal
       (:class:`ModuleReadOnly`), the code-right gate runs when the code files
       (:func:`_code_files`) changed and are not empty (:class:`CodeRefused`),
       and :func:`check_draft_files` runs on each file. So a member without the
       code right can still save ``app.json`` and ``listing.json`` (PUB-2a).
       With *whole*, an overwrite, the gate also runs when no code file is
       left (:func:`_asks_code_right`).
    5. The write of each part that changed, and :func:`_record_save` once.

    Answers the new :class:`DraftTree` with no folder (the caller holds it),
    or None when the member owns no such package. A save that changes nothing
    writes nothing and appends no revision."""
    m = _member(member)
    pid = _package_id(package_id)
    who = _author(author)
    asked = held_targets(manifest) if isinstance(manifest, dict) else frozenset()
    encoded = await asyncio.to_thread(check_manifest, manifest, held=asked, package_id=pid)
    if not isinstance(files, Mapping):
        raise _bad_path("The files are a JSON object of path to text.")
    row = (await db.execute(text(_DRAFT_TREE_LOCK_SQL), {"m": m, "id": pid})).first()
    if row is None:
        return None
    current = _package(row)
    stored_sha = None if row[14] is None else str(row[14])
    stored = _draft_snap(row[13], stored_sha)
    if _draft_tree(current.manifest, stored.doc, stored_sha, split=False).tree_sha != base:
        raise DraftChanged(DRAFT_CHANGED_TEXT)
    if current.manifest.get("id") != manifest["id"]:
        raise PackageStoreError(ID_FIXED, [ManifestError(path="$.id", message=ID_FIXED)])
    _refuse_new_dark_keys(manifest, current.manifest, open_keys)
    # STU-LOGO (PR 4187 review P2-1): a folder that names no logo keeps the stored stamp,
    # as a save of the manifest does (:func:`update_manifest`).
    kept = _stored_pictures(_keep_logo(manifest, current.manifest), current.manifest)
    if kept is not manifest:
        manifest = kept
        encoded = await asyncio.to_thread(check_manifest, manifest, held=asked, package_id=pid)
    if asked:
        await _check_held(db, m, current, manifest, asked)
    after = stored
    files_changed = dict(files) != stored.doc
    if files_changed:
        if module_entries(files) != module_entries(stored.doc):
            raise ModuleReadOnly(MODULE_READ_ONLY_TEXT)
        after = _NO_FILES
        if _asks_code_right(files, stored.doc, whole=whole):
            refused = await code_right.code_refusal(db, m, studio_held=studio_held)
            if refused is not None:
                raise CodeRefused(refused)
        if files:
            files_encoded, files_sha = await asyncio.to_thread(check_draft_files, files)
            after = _Files(dict(files), files_encoded, files_sha)
    manifest_changed = (manifest_hash(manifest) != manifest_hash(current.manifest)
                        or not _same_pictures(manifest, current.manifest))
    if manifest_changed:
        await db.execute(text(_UPDATE_SQL), {
            "m": m, "id": pid, "manifest": encoded, "name": manifest["name"],
            "desc": manifest["purpose"]})
    if files_changed:
        await db.execute(text(_DRAFT_FILES_UPDATE_SQL), {
            "m": m, "id": pid, "files": after.encoded if after.doc else None,
            "sha": after.sha if after.doc else None})
    if who is not None and (manifest_changed or files_changed):
        await _record_save(db, m, pid, current.manifest, manifest, encoded, who, SAVED_TEXT,
                           stored_files=stored, files=after)
    return _draft_tree(manifest, after.doc, after.sha if after.doc else None, split=False)


# --- the lock of an install (WS-PKG PKG-8b) ---------------------------------

#: The row of a package that the install route holds, ``FOR KEY SHARE``. A
#: publish takes ``FOR UPDATE`` on the same row, so the two wait for each
#: other here, before either takes the org lock of the install store.
_INSTALL_LOCK_SQL = (
    "SELECT live_version, paused_at IS NOT NULL FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    "AND owner_email = :m AND id = CAST(:id AS uuid) AND status <> 'archived' "
    "FOR KEY SHARE"
)

#: SBX-6c. The review state and the file paths of ONE version, read in a
#: SECOND statement after :data:`_INSTALL_LOCK_SQL`. Under READ COMMITTED
#: each statement takes a new snapshot, so this read sees the version row
#: that a publish committed while the lock waited. A join in the lock
#: statement would check the new ``apps`` row against the OLD version row,
#: find no version, and pass the gate (review of SBX-6c, the race).
_LIVE_STATE_SQL = (
    f"SELECT v.review_status, {_FILE_PATHS} FROM app_versions v "
    f"WHERE v.organization_id = {_BOUND_ORG} AND v.app_id = CAST(:id AS uuid) "
    "AND v.version = :v"
)


@dataclass(frozen=True)
class InstallTarget:
    """The package row that an install route holds (PKG-8b).

    ``live_version`` is ``apps.live_version``: the version that an org or a
    group install runs. None means that the package has no published version.
    ``paused`` is True when the kill switch of J3a holds the package. The org
    install of J2b-1 refuses a paused package.

    SBX-6c (``agent_sandbox.md`` §12.7 decision 7): ``live_review`` is the
    ``review_status`` of the live version, and ``live_holds_code`` is True
    when the live version holds ``files``. Such a package is a code package.
    PUB-2a (``app_store.md`` §4 items 5 and 6): a live version whose files
    are ``listing.json`` alone holds no code (:func:`code_paths`), so
    ``live_holds_code`` is False for it. A version with an empty file map
    stays a code package, as before.
    ``live_screen`` is True when those files are the TS files of a screen
    (:func:`holds_screen_files`). ``live_missing`` is True when the package
    names a live version and no version row answers. :attr:`approval_required`
    is the one rule of the group install and the share with people.
    """

    package_id: str
    live_version: int | None
    paused: bool = False
    live_review: str | None = None
    live_holds_code: bool = False
    live_screen: bool = False
    live_missing: bool = False

    @property
    def approval_required(self) -> bool:
        """True for a code package whose live version is not ``approved``
        (§12.7 decision 7), and for a live version that no row answers. That
        fails closed. The group install and the share with people then
        answer 409 ``approval_required`` and write nothing. A declarative
        package is never refused here."""
        if self.live_version is not None and self.live_missing:
            return True
        return self.live_holds_code and self.live_review != "approved"


async def read_install_target(db: Any, member: str, package_id: str) -> InstallTarget | None:
    """The answer of :func:`lock_for_install` with no lock (SHARE-3a-3a). A
    publish can move the package after it, so no write may trust it."""
    return await _install_target(
        db, member, package_id, _INSTALL_LOCK_SQL.removesuffix(" FOR KEY SHARE"))


async def lock_for_install(db: Any, member: str, package_id: str) -> InstallTarget | None:
    """Lock the package *package_id* of *member* ``FOR KEY SHARE``, and read
    its live version (``package_host.md`` §5.5, PKG-8b).

    The install route calls this BEFORE ``package_host/store.set_version``
    or ``store.install``. A publish holds the row ``FOR UPDATE``, then the
    org lock of the install store. So the route takes the row first, as the
    publish does. Else the FK check of the install INSERT waits for the row
    while the route holds the org lock, and the publish waits for that lock.

    SBX-6c: a second statement (:data:`_LIVE_STATE_SQL`) then reads the
    state of the version that the locked row names. The lock holds that row
    until the caller's transaction ends, so no publish moves it after the
    read.

    The lock ends with the caller's transaction. Answers None for a package
    of another member or org, an App Workshop app and an archived package.
    The read writes nothing.
    """
    return await _install_target(db, member, package_id, _INSTALL_LOCK_SQL)


async def _install_target(db: Any, member: str, package_id: str,
                          sql: str) -> InstallTarget | None:
    pid = _package_id(package_id)
    row = (await db.execute(text(sql), {"m": _member(member), "id": pid})).first()
    if row is None:
        return None
    live = None if row[0] is None else int(row[0])
    target = InstallTarget(package_id=pid, live_version=live, paused=bool(row[1]))
    if live is None:
        return target
    state = (await db.execute(text(_LIVE_STATE_SQL), {"id": pid, "v": live})).first()
    if state is None:
        return dataclasses.replace(target, live_missing=True)
    paths = state[1]
    return dataclasses.replace(
        target, live_review=None if state[0] is None else str(state[0]),
        live_holds_code=_holds_code(paths), live_screen=holds_screen_files(paths))


def _holds_code(paths: Any) -> bool:
    """PUB-2a: a version of listing.json alone holds no code. Each other version with
    files, an empty map too, is a code package."""
    return paths is not None and (not paths or len(code_paths(paths)) > 0)


async def approval_waits(db: Any, member: str, package_id: str, version: int, *,
                         org: bool, group: bool, self_install: bool, code_approval: bool,
                         code_screens: bool) -> bool:
    """True when another member must approve *version* of *member* before the installs
    of the *org* or of a *group* take it (STU-MCP S3d). It is the rule of
    :func:`self_approve_for_org` and of :func:`lock_for_install`, read before the
    version is live. The last three are flags of the org. It writes nothing."""
    m, pid, v = _member(member), _package_id(package_id), _version_number(version)
    found = await get_version(db, m, pid, v)
    if found is None or found.review_status == "approved":
        return False
    row = (await db.execute(text(_VERSION_FILE_PATHS_SQL), {"m": m, "id": pid, "v": v})).first()
    paths = None if row is None else row[0]
    if org:
        return (not self_install or found.review_status not in SELF_MOVES
                or _review_waits(paths, code_approval, code_screens)
                or await _self_closed(db, pid, m, paths))
    return group and _holds_code(paths)


# --- the kill switch of a package (J3a) --------------------------------------

#: The op of the audit row of a pause, and of a resume (J3a).
PAUSE_OP = "package.pause"
RESUME_OP = "package.resume"

#: The package row of a pause or a resume, ``FOR UPDATE``. ⚠️ It names the
#: bound org and the format, and NOT ``owner_email``: an admin stops a
#: package of another member (``ai_studio.md`` §9 item 7). The caller decides
#: who may call. The anchor row of a system package (OPM-1b) answers no row,
#: so no pause route can stop the crm package (``SYSTEM_OWNER_FILTER``).
_STOP_ROW_SQL = (
    "SELECT paused_at, live_version FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    f"AND {SYSTEM_OWNER_FILTER} AND id = CAST(:id AS uuid) FOR UPDATE"
)

#: A pause stamps the time and the actor once. A publish and a rollback name
#: neither column, so a publish keeps the pause.
_PAUSE_SQL = (
    "UPDATE apps SET paused_at = now(), paused_by = :by "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    f"AND {SYSTEM_OWNER_FILTER} AND id = CAST(:id AS uuid) AND paused_at IS NULL"
)

_RESUME_SQL = (
    "UPDATE apps SET paused_at = NULL, paused_by = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND format = 'manifest' "
    f"AND {SYSTEM_OWNER_FILTER} AND id = CAST(:id AS uuid) AND paused_at IS NOT NULL"
)

#: The installs of one package in one state, in id order. A read only: the
#: install store holds each write of an install.
_INSTALLS_IN_STATE_SQL = (
    "SELECT CAST(id AS text) FROM package_install "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:id AS uuid) "
    "AND state = :state ORDER BY id"
)


@dataclass(frozen=True)
class PackageStop:
    """The answer of :func:`pause_package` and :func:`resume_package` (J3a).

    ``paused`` is the state of the package after the call. ``changed`` is
    True when the call moved the package row or an install, and only then
    does the call write an audit row. ``installs`` counts the installs that
    the call moved."""

    package_id: str
    paused: bool
    changed: bool
    installs: int


async def _move_installs(db: Any, pid: str, was: str, pause: bool) -> int:
    """Move each install of the package *pid* that is in the state *was*,
    through the install store. Answers the count that moved.

    The caller holds the ``apps`` row ``FOR UPDATE``, so the lock order is the
    order of a publish: the row, then the org lock of the install store
    (``package_host.md`` §5.5). Each move takes that lock and the row lock of
    the install. The expiry job or the member purge can move an install after
    the read. The store then raises ``StateRefused`` or ``InstallNotFound``
    before any write, so the session stays usable and the install needs no
    move."""
    # A lazy import: the install store imports this module (``first_bad_value``).
    from gateway.package_host import store as install_store

    move = install_store.pause_install if pause else install_store.resume_install
    rows = (await db.execute(text(_INSTALLS_IN_STATE_SQL), {"id": pid, "state": was})).all()
    moved = 0
    for row in rows:
        try:
            if await move(db, install_id=str(row[0])):
                moved += 1
        except (install_store.InstallNotFound, install_store.StateRefused):
            continue
    return moved


async def pause_package(db: Any, actor: str, package_id: str) -> PackageStop | None:
    """Pause the package *package_id* of the bound org, for each member (J3a).

    The kill switch of ``ai_studio.md`` §9 item 7. In one transaction it
    locks the ``apps`` row ``FOR UPDATE``, stamps ``paused_at`` and
    ``paused_by`` (*actor*, the session member), moves each ``active`` install
    of the package to ``paused`` (``package_host/store.pause_install``), and
    writes one ``app_audit`` row (op :data:`PAUSE_OP`). The action door then
    refuses each action of the package (``package_paused``), and the resolve
    shows no install of it. The draft, the versions and the status stay.

    ⚠️ The store does not decide who may pause. It finds any package of the
    bound org, so a package of another org answers None and writes nothing.
    The route of J3 checks that *actor* is the owner or an admin.

    A pause of a paused package stamps nothing again, and it still pauses an
    active install, such as the one of a first publish during the pause.
    A call that moves nothing writes no audit row.
    """
    m = _member(actor)
    pid = _package_id(package_id)
    row = (await db.execute(text(_STOP_ROW_SQL), {"id": pid})).first()
    if row is None:
        return None
    stamped = row[0] is None
    if stamped:
        await db.execute(text(_PAUSE_SQL), {"id": pid, "by": m})
    moved = await _move_installs(db, pid, "active", pause=True)
    changed = stamped or moved > 0
    if changed:
        await _audit(db, m, pid, None if row[1] is None else int(row[1]), "action",
                     {"op": PAUSE_OP, "installs": moved})
    return PackageStop(package_id=pid, paused=True, changed=changed, installs=moved)


async def resume_package(db: Any, actor: str, package_id: str) -> PackageStop | None:
    """Resume the paused package *package_id* of the bound org (J3a).

    The twin of :func:`pause_package`, with the same lock order and the same
    rule of who may call. It clears ``paused_at`` and ``paused_by``, moves
    each ``paused`` install of the package to ``active``
    (``package_host/store.resume_install``), and writes one ``app_audit`` row
    (op :data:`RESUME_OP`).

    A package that is not paused changes nothing: the call moves no install
    and writes no audit row. No route pauses one install yet, so each paused
    install of a paused package is a pause of the package.
    """
    m = _member(actor)
    pid = _package_id(package_id)
    row = (await db.execute(text(_STOP_ROW_SQL), {"id": pid})).first()
    if row is None:
        return None
    if row[0] is None:
        return PackageStop(package_id=pid, paused=False, changed=False, installs=0)
    await db.execute(text(_RESUME_SQL), {"id": pid})
    moved = await _move_installs(db, pid, "paused", pause=False)
    await _audit(db, m, pid, None if row[1] is None else int(row[1]), "action",
                 {"op": RESUME_OP, "installs": moved})
    return PackageStop(package_id=pid, paused=False, changed=True, installs=moved)


# --- the delete of a package (A5c-1) ----------------------------------------


@dataclass(frozen=True)
class DeletePreview:
    """What a delete of one package removes, and the token that confirms it.

    ``objects`` holds each object by name, with its field count and its
    record count up to ``objects_store.COUNT_CAP``. ``confirm`` is
    :func:`confirm_token` of these counts. The preview holds no manifest
    text and no record value."""

    id: str
    name: str
    slug: str
    objects: tuple[objects_store.ObjectCount, ...]
    versions: int
    installs: int
    other_member_installs: int
    confirm: str
    #: The sidebar entry of the owner: an active private install of the owner
    #: (PKG-8a fix round 2). The dialog alone reads it, and the token does not.
    own_entries: int = 0
    #: The backups of the data that go with the app (STU-MCP S3a).
    data_backups: int = 0

    @property
    def fields(self) -> int:
        """The fields of all objects."""
        return sum(o.fields for o in self.objects)

    @property
    def records(self) -> int:
        """The records of all objects, each up to the cap."""
        return sum(o.records for o in self.objects)

    @property
    def capped(self) -> bool:
        """True when an object holds more records than the cap."""
        return any(o.capped for o in self.objects)


@dataclass(frozen=True)
class DeleteStep:
    """One step of a delete.

    ``deleted`` is True when the ``apps`` row is gone. ``removed`` is the
    records that this step removed. ``names`` are the object names of the
    preview that the member confirmed, so the next step of the call can
    check them. ``left`` is the preview of now when the call ends here with
    records left: the route answers 202 with its token. ``changed`` is True
    when a later step found an object that the confirmed preview did not
    hold (409). ``busy`` is True when a later step got ``StoreBusy``, or when
    the preview of the end was busy: then ``left`` can be None. ``gone`` is
    True when another call deleted the package between two steps of this
    call (404). ``owner_active`` is True when a later step of the admin path
    found that the owner is an active member again (403, A5c-2).
    ``history_left`` is True when the step ended with a full chunk of change
    history (C4a-1), so the package holds history rows still, also with no
    record left."""

    deleted: bool
    removed: int
    names: tuple[str, ...] = ()
    left: DeletePreview | None = None
    changed: bool = False
    busy: bool = False
    gone: bool = False
    owner_active: bool = False
    history_left: bool = False


class CountsChanged(Exception):
    """The confirm token is not the token of the package now, so nothing was
    deleted. ``preview`` is the preview of now, with its own token. The route
    answers 409 ``counts_changed`` with it."""

    def __init__(self, preview: DeletePreview) -> None:
        super().__init__(COUNTS_CHANGED_TEXT)
        self.preview = preview


class OwnerActive(Exception):
    """The admin path refuses the package of an owner who is an active member
    of the bound org (A5c-2). Nothing was read past the owner and nothing
    changed. The route answers 403 ``owner_active``."""

    def __init__(self) -> None:
        super().__init__(OWNER_ACTIVE_TEXT)


def confirm_token(package_id: str, objects: Sequence[objects_store.ObjectCount],
                  versions: int, installs: int, other_member_installs: int) -> str:
    """The SHA-256 of the canonical JSON of the id, the object names and the
    counts. The token stops a delete after a stale preview. It is not an
    authorization: the owner check runs before it."""
    doc = {
        "v": 1, "id": package_id, "versions": versions, "installs": installs,
        "other_member_installs": other_member_installs,
        "objects": [[o.name, o.fields, o.records, o.capped]
                    for o in sorted(objects, key=lambda o: o.name)],
    }
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _confirm(token: object) -> str:
    """A confirm token is 64 lower-case hex digits. The refusal names no value."""
    if not isinstance(token, str) or len(token) != 64 or not set(token) <= _TOKEN_HEX:
        raise PackageStoreError("confirm must be 64 lower-case hexadecimal digits")
    return token


def _count(value: object, what: str, low: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < low:
        raise PackageStoreError(f"{what} must be a whole number from {low}")
    return value


def _names(names: object) -> frozenset[str]:
    """The object names of the confirmed preview, as a later step takes them."""
    if (isinstance(names, str | bytes) or not isinstance(names, tuple | list | set | frozenset)
            or not all(isinstance(n, str) for n in names)):
        raise PackageStoreError("names must be the object names of the confirmed preview")
    return frozenset(names)


async def _preview(db: Any, current: Package) -> DeletePreview | None:
    """The preview of *current*, or None when its row is gone. A delete by
    another call can commit between the read of the package and this count.
    That is a 404, not a 500. The counts filter on the owner of the row, so
    the admin path (A5c-2) counts the same rows as the owner."""
    objects = await objects_store.package_counts(db, current.id)
    row = (await db.execute(text(_DELETE_COUNTS_SQL), {
        "m": current.owner_email, "id": current.id})).first()
    if row is None:
        return None
    versions, installs, other, own = (int(v) for v in row)
    found = tuple(objects)
    return DeletePreview(
        id=current.id, name=current.name, slug=current.slug, objects=found,
        versions=versions, installs=installs, other_member_installs=other,
        confirm=confirm_token(current.id, found, versions, installs, other), own_entries=own,
        data_backups=await data_backups.count(db, current.id))


async def _admin_package(db: Any, pid: str, *, for_update: bool = False) -> Package | None:
    """The package *pid* of any owner in the bound org, or None (A5c-2). Only
    the admin path reads it, and each caller checks the owner next."""
    sql = _ADMIN_GET_SQL + " FOR UPDATE" if for_update else _ADMIN_GET_SQL
    row = (await db.execute(text(sql), {"id": pid})).first()
    return None if row is None else _package(row)


async def _owner_active(db: Any, owner: str) -> bool:
    """True when *owner* has an active ``app_user`` row in the bound org. A
    fault of the read raises, so the admin path never reads it as "left"."""
    return bool((await db.execute(text(_OWNER_ACTIVE_SQL), {
        "owner": _member(owner)})).scalar_one())


async def admin_may_delete(db: Any, package_id: str) -> bool:
    """The precheck of the admin path (A5c-2). False when no package of the
    bound org has the id. :class:`OwnerActive` raises when its owner is an
    active member. True when the owner has no active row. A read: it takes no
    lock. Each step of the delete checks the owner again under the row lock.

    ⚠️ The caller checks ``admin:members:manage`` first. The store does not
    authenticate."""
    current = await _admin_package(db, _package_id(package_id))
    if current is None:
        return False
    if await _owner_active(db, current.owner_email):
        raise OwnerActive()
    return True


async def delete_preview(db: Any, member: str, package_id: str, *,
                         as_admin: bool = False) -> DeletePreview | None:
    """The preview of a delete of the package *package_id* of *member*, or
    None. A package of another member or org, an App Workshop app, and a
    package that a concurrent delete removes answer None. A read: it takes no
    lock. The record counts run under the 5 s deadline of the object store,
    and a timeout raises ``StoreBusy``.

    With *as_admin* (A5c-2) the package of any owner in the bound org
    answers, and :class:`OwnerActive` raises before any count when its owner
    is an active member. Only the route sets *as_admin*."""
    m = _member(member)
    pid = _package_id(package_id)
    if not as_admin:
        current = await get_package(db, m, pid)
    else:
        current = await _admin_package(db, pid)
        if current is not None and await _owner_active(db, current.owner_email):
            raise OwnerActive()
    return None if current is None else await _preview(db, current)


def _who(current: Package, admin: str | None = None) -> dict[str, Any]:
    """Who deletes: the owner, or an admin of the bound org (A5c-2)."""
    if admin is None:
        return {"by": "owner", "owner": current.owner_email, "name": current.name,
                "slug": current.slug}
    return {"by": "admin", "admin": admin, "owner": current.owner_email,
            "name": current.name, "slug": current.slug}


async def record_partial(db: Any, member: str, package_id: str, this_call: int,
                         reason: str, *, as_admin: bool = False) -> None:
    """The partial audit row of a call whose step could not read the package:
    another call deleted it (``gone``), or its row wait was busy (``busy``).
    ``app_audit`` has no foreign key, so the row can name a package that is
    gone. It names the member, the package id and the records of the earlier
    steps of this call, which committed. The route calls it for a busy row
    wait in a new session, because that wait ended the transaction of its
    step. With *as_admin* (A5c-2) the row names the admin as ``user_email``
    and ``by: "admin"``. The step could not read the row, so it names no
    owner: the earlier rows of the call name the owner."""
    m = _member(member)
    pid = _package_id(package_id)
    count = _count(this_call, "this_call", 0)
    who: dict[str, Any] = {"by": "admin", "admin": m} if as_admin else {"by": "owner", "owner": m}
    await _audit(db, m, pid, None, "action", {
        "op": PARTIAL_OP, **who, "records_this_call": count, "reason": reason})


async def _read_for_delete(db: Any, m: str, pid: str, as_admin: bool = False) -> Package | None:
    """The package row ``FOR UPDATE``, with a wait of at most
    :data:`ROW_LOCK_WAIT_MS`. A publish or another delete can hold the row.
    Past the bound it raises ``StoreBusy``, and the transaction is over. The
    admin path (A5c-2) reads the row of any owner in the bound org."""
    async with objects_store.bounded_wait(db, ROW_LOCK_WAIT_MS):
        if as_admin:
            return await _admin_package(db, pid, for_update=True)
        return await get_package(db, m, pid, for_update=True)


async def _end_call(db: Any, m: str, current: Package, seen: frozenset[str], this_call: int,
                    reason: str, *, removed: int = 0, admin: bool = False,
                    history_left: bool = False) -> DeleteStep:
    """The end of a call that leaves records: the partial audit row, in the
    transaction of this step, and the preview of now for the token of a 202.

    The audit row comes first. A failed insert rolls back this step, its
    purge too. A busy preview leaves the row in place and gives no token, so
    the route answers 503 and the caller reads the preview again. *m* is
    the caller: the owner, or the admin when *admin* (A5c-2)."""
    await _audit(db, m, current.id, current.live_version, "action", {
        "op": PARTIAL_OP, **_who(current, m if admin else None), "records_this_call": this_call,
        "reason": reason})
    try:
        left = await _preview(db, current)
    except objects_store.StoreBusy:
        left = None
    return DeleteStep(deleted=False, removed=removed, names=tuple(sorted(seen)), left=left,
                      changed=reason == "changed", busy=reason == "busy" or left is None,
                      history_left=history_left)


async def _finish_delete(db: Any, m: str, current: Package, seen: frozenset[str],
                         before: int, gone: int, *, first: bool,
                         admin: bool = False) -> DeleteStep | None:
    """The last step of a delete: no record is left, because the org lock
    keeps each record writer out. It deletes the ``apps`` row (the one
    ``DELETE FROM apps`` of a package, and the cascade takes the rest) and
    writes the final audit row in the same transaction. Its one caller is
    :func:`delete_package`.

    The counts of the final row can be busy. On the first step of a call
    ``StoreBusy`` raises, and the step rolls back. On a later step the
    earlier steps and this purge hold, so the call ends with the partial row
    (reason ``busy``), and the next call deletes the package.

    The ``DELETE FROM apps`` filters on the owner of the row, and the audit
    row names *m*, the caller: the owner, or the admin when *admin*."""
    pid = current.id
    try:
        left = await _preview(db, current)
    except objects_store.StoreBusy:
        if first:
            raise
        return await _end_call(db, m, current, seen, before + gone, "busy", removed=gone,
                               admin=admin)
    if left is None:  # pragma: no cover - the row lock holds the row
        return None
    earlier = int((await db.execute(text(_PARTIAL_TOTAL_SQL), {
        "id": pid, "op": PARTIAL_OP})).scalar_one())
    row = (await db.execute(text(_DELETE_SQL), {"m": current.owner_email, "id": pid})).first()
    if row is None:  # pragma: no cover - the row lock holds the row
        raise PackageStoreError("The package was not deleted.")
    await _audit(db, m, pid, current.live_version, "action", {
        "op": DELETE_OP, **_who(current, m if admin else None), "objects": len(left.objects),
        "fields": left.fields,
        "records_this_call": before + gone, "records_total": earlier + before + gone,
        "versions": left.versions, "installs": left.installs,
        "other_member_installs": left.other_member_installs})
    return DeleteStep(deleted=True, removed=gone, names=tuple(sorted(seen)))


async def _purge_chunk(db: Any, pid: str, size: int,
                       end_at: float | None) -> tuple[int, int, bool]:
    """One chunk of a delete step (C4a-1): at most *size* rows of change
    history first, then at most *size* records. Answers the history rows, the
    records and ``cut``. A full chunk of history keeps the package for a next
    step, so the last step leaves no history to the cascade.

    ``cut`` is True when the records purge ran out of time after the history
    purge removed rows. The step made progress, so it counts as a full chunk,
    and the budget check of :func:`delete_package` decides. Else a
    ``StoreBusy`` of either purge raises.

    STU-MCP S3a: the backups of the data go before both. A full chunk of them
    counts as ``cut``, so the cascade never meets a large backup."""
    if await data_backups.purge_chunk(db, pid, limit=size) >= size:
        return 0, 0, True
    history = await objects_store.purge_record_changes(db, pid, limit=size, deadline=end_at)
    try:
        gone = await objects_store.purge_records(db, pid, limit=size, deadline=end_at)
    except objects_store.StoreBusy:
        if history == 0:
            raise
        return history, 0, True
    return history, gone, False


async def delete_package(db: Any, member: str, package_id: str, *,
                         confirm: str | None = None, names: Any = None,
                         chunk: int | None = None, removed: int = 0,
                         end_at: float | None = None,
                         as_admin: bool = False) -> DeleteStep | None:
    """One step of the delete of the package *package_id* of *member*, in the
    caller's transaction (A5c-1). Answers None when no package of the member
    has the id: then nothing changes.

    **The lock order.** The ``apps`` row ``FOR UPDATE`` first, then the org
    lock (``objects_store.lock_org``), the order of a publish. So a delete
    and a publish of one package run one at a time, and no step deadlocks
    with a record write.

    **The row wait.** The step waits at most :data:`ROW_LOCK_WAIT_MS` for the
    ``apps`` row. Past it ``StoreBusy`` raises, and the transaction is over.
    For a later step the route writes the partial row in a new session
    (:func:`record_partial`). A later step that finds the package gone,
    because another call deleted it, writes the partial row of the earlier
    steps and answers ``gone``.

    **The first step of a call** takes *confirm*. It builds the preview under
    both locks. A token that is not :func:`confirm_token` of now raises
    :class:`CountsChanged`, and nothing changes. ``StoreBusy`` raises too,
    because the call removed nothing yet. The step answers the object names
    of that preview in ``names``.

    **Each later step** takes *names* in place of a token. It reads the
    object names under both locks. A name that is not in *names* (a publish
    between two steps added it) ends the call with ``changed``. A
    ``StoreBusy`` ends the call with ``busy``. Each end writes the partial
    audit row (:func:`_end_call`), because the earlier steps of the call
    removed records.

    **The purge** deletes at most *chunk* records (:data:`DELETE_CHUNK` when
    None), and it stops at *end_at* (a time of the object store clock) when
    that comes first. A full chunk can leave records. Then the step goes on
    to a next step only while :data:`STEP_SECONDS` more fit before *end_at*.
    Else this step is the last of the call. It writes the partial audit row
    (op :data:`PARTIAL_OP`) and builds the preview of the 202, in its own
    transaction, so a failed audit rolls back its purge too.

    **The last step of a delete** finds fewer records than the chunk. The org
    lock keeps each record writer out, so none is left. It deletes the
    ``apps`` row (the cascade takes the rest) and writes the final audit row
    (op :data:`DELETE_OP`) through :func:`_audit` in that transaction.
    *removed* is the records that the earlier steps of this call removed.
    ``records_this_call`` counts this call only. ``records_total`` adds the
    partial rows of the earlier calls.

    **The admin path (A5c-2).** With *as_admin*, *member* is the admin, and
    the step reads the row of any owner in the bound org. Under the row lock
    it checks that the owner has no active ``app_user`` row. An active owner
    raises :class:`OwnerActive` on the first step, before any other read. On
    a later step it ends the call with the partial row (reason
    ``owner_active``) and ``owner_active``, so the earlier steps keep their
    row. Each audit row names the admin. Only the route sets *as_admin*.
    """
    m = _member(member)
    pid = _package_id(package_id)
    token = None if confirm is None else _confirm(confirm)
    if (token is None) == (names is None):
        raise PackageStoreError("Send confirm on the first step of a call, and names after it.")
    seen: frozenset[str] = frozenset() if names is None else _names(names)
    size = _count(DELETE_CHUNK if chunk is None else chunk, "chunk", 1)
    before = _count(removed, "removed", 0)
    current = await _read_for_delete(db, m, pid, as_admin)
    if current is None:
        if token is None and before > 0:
            await record_partial(db, m, pid, before, "gone", as_admin=as_admin)
            return DeleteStep(deleted=False, removed=0, names=tuple(sorted(seen)), gone=True)
        return None
    if as_admin and await _owner_active(db, current.owner_email):
        if token is not None:
            raise OwnerActive()
        await _audit(db, m, pid, current.live_version, "action", {
            "op": PARTIAL_OP, **_who(current, m), "records_this_call": before,
            "reason": "owner_active"})
        return DeleteStep(deleted=False, removed=0, names=tuple(sorted(seen)), owner_active=True)
    if token is not None:
        await objects_store.lock_org(db)
        now = await _preview(db, current)
        if now is None:  # pragma: no cover - the row lock holds the row
            return None
        if now.confirm != token:
            raise CountsChanged(now)
        seen = frozenset(o.name for o in now.objects)
    else:
        try:
            await objects_store.lock_org(db)
            found = await objects_store.object_names(db, pid)
        except objects_store.StoreBusy:
            return await _end_call(db, m, current, seen, before, "busy", admin=as_admin)
        if not set(found) <= seen:
            return await _end_call(db, m, current, seen, before, "changed", admin=as_admin)
    try:
        history, gone, cut = await _purge_chunk(db, pid, size, end_at)
    except objects_store.StoreBusy:
        if token is not None:
            raise
        return await _end_call(db, m, current, seen, before, "busy", admin=as_admin)
    if history >= size or gone >= size or cut:
        if end_at is not None and objects_store._clock() + STEP_SECONDS > end_at:
            return await _end_call(db, m, current, seen, before + gone, "budget", removed=gone,
                                   admin=as_admin, history_left=history >= size or cut)
        return DeleteStep(deleted=False, removed=gone, names=tuple(sorted(seen)),
                          history_left=history >= size or cut)
    return await _finish_delete(db, m, current, seen, before, gone, first=token is not None,
                                admin=as_admin)
