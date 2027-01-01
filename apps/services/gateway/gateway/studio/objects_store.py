"""The one writer of the typed object store of AI Studio (WS-STU C1).

Spec: ``project-docs/specs/ai_studio.md`` §3.1 and the §14 C1 row. Tables:
migration ``studio_objects`` (323 at build): ``studio_objects``,
``studio_object_fields``, ``studio_records`` and ``studio_record_hot``.
``tests/unit/test_studio_objects_r8.py`` runs this SQL on a real Postgres.

**Tenancy (R5).** Every function takes a session that the caller opened with
``tenant_session(org)``, so RLS binds each statement. No function takes an
org. An INSERT writes no ``organization_id``: the column DEFAULT reads the
bound tenant, and each statement filters on ``_BOUND_ORG`` too.

**The caller owns the transaction.** No function here commits, rolls back or
opens a transaction. A query (C2a) and a batch (C1b) each open a SAVEPOINT,
and it ends nothing of the caller's transaction. A
refusal before a statement raises a :class:`ObjectStoreError`, a
:class:`~acb_common.studio_fields.FieldError` or a
:class:`~acb_common.studio_fields.RecordError`, and the session stays usable.

**One check of a value.** Each record write runs
``acb_common.studio_fields.validate_record`` over the fields of the object,
and this module keeps no rule of a field type. A2 and PKG-13 call the same
module.

**The hot rows.** A record write fills the hot rows of the record in the
statement that writes the record, so the two cannot drift. A field that
turns hot gets its rows for the records that exist (the backfill), in the
caller's transaction, and only on an object of at most
:data:`~acb_common.studio_fields.MAX_HOT_BACKFILL` records.

**The locks, in one order.** Every write takes the advisory lock of the org
first, and then the row lock of the object. A registry change takes
``FOR UPDATE`` on the object row. A record write takes ``FOR KEY SHARE`` on it,
and then reads the fields. So a field that turns hot waits for each open
record write of the object, and a record write that starts later reads the
field as hot. The trigger ``studio_object_fields_hot_budget`` takes the
advisory lock on the same key. A read takes no lock.

The org lock is exclusive, so the writes of one org run one at a time, and
each holds the lock until its transaction ends. So two joined transactions
never wait for each other. A shared lock for record writes fails here. Two
transactions each hold it, and then each waits for the other before it can
take the exclusive lock of a registry change. That is a deadlock.
``test_studio_objects_r8.py`` runs the interleaving that deadlocked before.

**The wait for the org lock is bounded.** A waiter holds a pool connection for
the whole wait, so the writers of one org can delay each other tenant.
:func:`_lock_org` waits at most :data:`ORG_LOCK_WAIT_MS`, for every caller.
Past that it raises :class:`StoreBusy`, in its own SAVEPOINT, so the caller's
transaction stays usable. The old ``lock_timeout`` comes back as soon as the
lock is held, so the bound covers the wait only. The bound limits the delay and
does not end it, so B2b admits a bounded number of writers for each org.

**The reads.** :func:`get_record` reads one record by its id. The door (B2)
reads an object of one package by the name in its manifest
(:func:`get_object_by_name`). :func:`query_records` (C2a) reads a page of the
records of one object, with a filter and a sort. Each record function names
the package and the object. A statement finds a record only when the object
row of the bound org has that package. So a door of one package cannot read
or write a record of another package, also with a true object id.

**The query (C2a).** ``acb_common.studio_query`` holds the grammar: the
shape, the ops of each type and the caps. This module holds the SQL, because
it is the one module with SQL of the four tables. :func:`build_query` and
:func:`build_count` are pure, and they bind each field key and each value.
The SQL text takes a column name and an operator from a constant map only.
One statement reads a page and its total, so one snapshot serves both. The
candidates of each part are the hot rows of one hot condition, or the
records of the object by the records index. Each other condition tests the
candidate id. A condition that reads ``data`` runs after a lookup of the
record by its primary key, so it runs only on the candidates that the hot
conditions keep. With a filter on a field that is not hot, the guard
``hot_or_small`` counts those candidates in the same statement (at most
:data:`~acb_common.studio_query.SMALL_OBJECT`). A MATERIALIZED CTE then holds
them, and the count and the page read it. The statement also checks that
each field it reads as hot is still hot. If not, the store reads the fields
again and runs the query once more. The whole call has one deadline. Its
statements run in a SAVEPOINT, and each gets the time that is left as a LOCAL
``statement_timeout``, never less than ``acb_common.db.MIN_STATEMENT_MS``. A timeout
rolls back the SAVEPOINT only, so the
caller's transaction stays usable, and the old timeout comes back.
⚠️ ``v_num`` takes no index condition as the app role, because no ``numeric``
comparison is LEAKPROOF (``docs/rls_and_indexes.md``). So a number filter
reads the hot rows of its field. A sort on a number still reads the index in
order. **C2c** adds ``v_num_f8``, a float8 copy that a trigger fills
(migration 433). For an org on ``STUDIO_NUM_F8_ORGS`` (default OFF), a number
filter adds a float8 test with the non-strict operator beside the exact
``numeric`` test, so the app role reads the index ``studio_record_hot_num_f8_idx``.
The exact test stays as the filter, so the records do not change.

**The aggregate (C2b).** :func:`aggregate_records` groups the records of one
object by one hot field and takes a count, a sum or an average of each group.
``studio_query.parse_aggregate`` checks the input, and :func:`build_aggregate`
is pure. It reuses the candidates, the guard, the deadline and the check of the
hot fields of C2a, in one statement. The candidates come in no order, because
an order with no LIMIT made the planner sort the whole object. Each candidate
reads the hot row of the group field and of each measure field by its key.
The 50 groups with the most records stay, and one row ``other`` holds the rest.
A money sum reads the currency of each amount from ``data`` in the same
statement, and two currencies refuse the sum.

**The batch (C1b).** :func:`apply_writes` is the one path of a record write.
:func:`create_record`, :func:`update_record` and :func:`delete_record` are a
batch of one, with the same signatures and answers, so no single call skips
a rule. The lock order is the org lock once, then the object rows in
ascending object id (``FOR KEY SHARE``), then the record rows in ascending
``(object_id, record_id)`` (``FOR NO KEY UPDATE``). The store then applies
the writes in list order. The checks run after all the writes, so a stock
move is judged on the net. ``range`` runs on the last value of each written
record. A ``state_machine`` (C6) judges the net move of each record, from
its data before the batch to its data after it, with no SQL. A create takes
the ``initial`` state when the field is absent. ``unique`` and
``group_sum_min`` run once for each key that
``studio_rules.touched_keys`` names. The whole batch runs in one SAVEPOINT.
Any error rolls back the SAVEPOINT and raises :class:`BatchError`, so the
caller's transaction stays usable with its earlier work.

**The rules (C1b).** ``acb_common.studio_rules`` holds the grammar, and
``studio_objects.constraints`` holds the rules of an object.
:func:`set_constraints` replaces them, under the org lock and then the
``FOR UPDATE`` of the object row, in that order. A declaration does not check
old data. A rule binds each later write, and a ``unique`` key that clashes
already is refused only when a later write touches it. A field that a rule
holds cannot turn cold while the rule stands. A rule that the store cannot
read fails closed: each write of its object is refused.

**The formulas (C7a).** A rule of kind ``formula`` fills one field, its target,
from the other fields of the same record (``acb_common/studio_expr.py`` holds the
closed tree, and ``studio_rules.plan_formulas`` checks the formulas of an object
as a set). :func:`_lock_objects` builds the plan once for each object of a batch
that holds a create or an update (a delete computes nothing),
and a stored formula that does not fit refuses each write. :func:`_apply_write`
refuses a key for a target (also with the same value), validates the record
without its targets, and then runs each formula in order of dependency. So
``mark.after`` and the hot rows hold the stored result, and a ``range``, a
``unique``, a ``group_sum_min`` and a guard of C6 read it. A division by zero, a
currency mismatch or a result that is too large raises
:class:`~acb_common.studio_rules.FormulaError`, and the batch writes nothing. A
declaration of a new formula, or of one with a changed target, expression, scale,
rounding or currency, on an object that holds records is
refused (:func:`_check_formulas_first`), because there is no backfill. A removed
formula leaves its stored values as plain values.

**The roll-ups (C7b).** A rule of kind ``rollup`` fills a field of a parent record
with the sum, count, min or max of a hot field of the child records of another
object of the same package, found through a hot relation field of the child
(``acb_common/studio_rules.py`` holds the grammar and the pure checks). The
store recomputes each stale parent after all the writes of the batch, in the
same SAVEPOINT and under the org lock, so a read is exact. :func:`_find_rollups`
finds the parent objects from the package rules after the org lock, and
:func:`_lock_objects` locks them with the others in ascending id. The parent
records follow the child records, ``FOR NO KEY UPDATE`` in ascending id.
:func:`_recompute_parents` runs one aggregate (:func:`build_rollup`) for each
parent and each roll-up, and :func:`_derive_parent` writes the parent: the
formulas run again, the record is validated, and the hot rows are rebuilt. The
rules of the parent run on the derived write too, the key rules included. At
most :data:`~acb_common.studio_rules.MAX_ROLLUP_PARENTS` parents and
:data:`~acb_common.studio_rules.MAX_ROLLUP_STATEMENTS` aggregates run for each
batch, under the one deadline of the batch. A parent id that names no record is
skipped. A child that a money roll-up counts, in another currency than the rule,
is refused. A roll-up that does not fit now, or that the store cannot read,
refuses the batch.

**The lines (C13).** A relation field of a parent with ``lines`` names a line
object of the same package and its field ``via`` that points back. The parent
holds no value for it (``studio_fields.validate_record``). A write with
``parent`` names the create or the update of its parent earlier in the batch:
a linked create gets ``via`` from that record, and a linked update must be a
line of it. A line that names a parent by itself, on a create or a move, must
name a record of the parent object of this package, in one statement after
the writes. A record of another package or another org is not found, so the
line is refused. :func:`_find_lines` reads the relations after the org lock,
and a relation that no longer fits its line object refuses the batch.

**The cross-package relations (OPM-1f).** A relation field is covered when its
``to`` is ``<app>.<object>`` and ``packages_store.SYSTEM_MANIFESTS[<app>]``
declares ``<object>``. Today that is ``crm.product`` only. Each other target
(``crm.company``, ``crm.account``, a member package) and a relation inside one
package are not checked: REL-R4 (task 3385) owns them. After the writes,
:func:`_check_cross_relations` checks each new id of a covered field, under the
one deadline of the batch. A create checks each id. An update checks only an
id that the record did not hold before the batch, so an old dangling id never
blocks another edit. A delete, a null value and a derived write check nothing.
``studio_fields.relation_key`` normalizes each id, and an id that is not a
UUID refuses before any statement. One statement finds the anchor row
``system:<app>`` with the predicates of ``packages_store._SYSTEM_GET_SQL``, and
the target object. It never calls ``ensure_system_package``, because that call
writes and takes the ``apps`` row lock after the org lock. A missing anchor
row refuses. One more statement for each target object reads the ids as the
email of the viewer with NO roles, through the row rule of the target. A role
belongs to the source package, and the owner shortcut of the source package
does not apply. With no roles, the scope is open or reads nothing. So a row
rule of the target object does not bind row by row here, and the scoped read
cannot run. Any ``access`` on the target refuses every writer until REL-R4
(task 3385). A missing, hidden, deleted, malformed or other-org id gives
one :class:`~acb_common.studio_fields.FieldError` text that never holds the
id. A batch with no covered id runs no statement for it.

**The hierarchy (C18).** A rule of kind ``hierarchy`` makes the records of one
object a tree, through one hot relation field that points to the same object.
After the writes of a batch, :func:`_check_trees` walks up and down from each
record that got a new parent, in one statement for each object. It refuses a
cycle, a parent that is no record of this object, and a tree of more than
:data:`~acb_common.studio_rules.MAX_TREE_DEPTH` levels. :func:`read_tree` reads
a tree or the whole forest, to that depth, in one recursive statement.
``tests/unit/test_studio_hierarchy_r8.py`` runs both on a real Postgres.
D18-2a: :func:`read_tree` takes a REQUIRED ``viewer``, and the row rule of
the viewer binds each step of the walk. So the subtree below a record that the
viewer cannot read is cut. ``tests/unit/test_studio_tree_door_r8.py`` holds it.

**The timer (E9a).** A rule of kind ``timer`` refuses no write, and a write
writes nothing for it: :func:`_check_records` skips it. Its due field and its
pause field stay hot (``Rule.hot_keys``). :func:`timer_of` and
:func:`due_timer_records` are the two reads of the workflow scan
(``routes/workflows/scheduler.scan_due_timers``), its one caller.
``tests/unit/test_workflows_timer_r8.py`` runs them on a real Postgres.

**The sync of a manifest (A5).** :func:`sync_objects` brings the rows of one
package to the ``objects`` of a published manifest, and the publish route is
its one caller. It adds an object (:func:`define_object`, whose one caller it
is), adds a field, flips ``hot``, and brings each rules list to the manifest
through :func:`set_constraints`. The phases run in this order: rules pass 1
(only the stored rules that stay), fields that turn cold, new objects, new
fields, fields that turn hot, and rules pass 2 (the full lists). So a rule
that goes is gone before its field turns cold or a roll-up checks its
source, and a swap of hot fields at a cap passes, also when a rule moves
with it. It builds the whole plan from reads, then writes in a SAVEPOINT. An
object that goes, a field that goes or changes, a new required field on an
object with records, and each refusal of a store call (a rule included) raise
:class:`ObjectsOutOfSync` with a list of :class:`SyncProblem`. A refusal of a
field step names the field. ⚠️ The lock
order: the caller holds the ``apps`` row ``FOR UPDATE``, and the sync takes
the org lock after it. :func:`list_objects` reads the objects of one package
in two statements.

**The delete of a package (A5c-1).** ``packages_store.delete_package`` owns
it, in the same lock order: the ``apps`` row ``FOR UPDATE``, then
:func:`lock_org`. :func:`purge_records` deletes the records of the package
in chunks of :data:`PURGE_CHUNK` under the 5 s deadline, and the cascade
from ``apps`` deletes the objects, the fields and each hot row that is left.
:func:`package_counts` counts the objects, the fields and the records (up to
:data:`COUNT_CAP` for each object) for the preview.

**The org caps (C10a).** An org holds at most
:data:`~acb_common.studio_fields.MAX_RECORDS_PER_ORG` records and
:data:`~acb_common.studio_fields.MAX_RECORD_BYTES_PER_ORG` bytes of record
JSON. The gauge ``studio_org_usage`` holds both counts for each org. Three
statement triggers on ``studio_records`` keep it exact for every writer: this
store, the purge, a cascade and raw SQL. This module only reads it, in
:func:`_run_steps`, under the org lock. A batch past a cap that raised the
count raises :class:`OrgCapReached`.

**The change history (C4a-1).** Migration ``studio_record_changes`` (431 at
build) adds the fifth table. :func:`_apply_write` writes one row for each
create, update and delete, in the SAVEPOINT of the batch, so a refused batch
writes no row. A row holds the actor, the ``via`` of the batch and only the
keys that changed, each as ``{"old": ..., "new": ...}``. An update that
changes no value writes no row. A delete holds each old value. A derived
write of a roll-up parent writes no row. ``app_audit`` still holds no value.
:func:`purge_record_changes` deletes the rows of a package in chunks, before
:func:`purge_records`. :func:`list_record_changes` is the one reader
(C4a-2). It reads through the gate of a get, and it drops each key that the
viewer may not read, so the store keeps each value and the reader hides.

**On a floor of 0 or less, a write that does not lower a group never reads
the group.** The store adds up the net change of the batch on each key of
``group_sum_min``, in exact ``Decimal``, from the values that it read under
its locks. With a net change of zero or more, it skips the sum. The org lock
makes that safe, and a group with no rows starts at a sum of 0, which meets
the floor. So a receipt on a broken key passes, and a repair is possible. A
floor above 0 always reads its group, because a new group starts below it. A
key with no rows passes, because a group that no longer exists holds nothing
to break. A key with rows and no amount sums to 0, and the floor judges it.

**Why the checks are correct.** Under READ COMMITTED, a check and a write of
two transactions can pass each other, unless the writers run one at a time.
Every record write takes the exclusive org lock first, and holds it to the
end of its transaction. Each check runs in a later statement, so its new
snapshot holds each earlier committed write of the org. A database unique
index cannot hold these rules, because no tenant gets DDL. A check reuses the
builders of C2a, so it reads the hot rows only, under the deadline of
``_time_limit``.

⚠️ **The known limit.** The org lock serializes all record writes of one
org, also the writes of an object with no rule. A finer lock is a later
slice. A writer that skips the store skips the rules: raw SQL, and the
cascade of a package hard delete. A write that lowers a group past about
500,000 rows can reach ``query_timeout``, and so can each write on a floor
above 0. A running balance table is a later slice.

**The row rules (C8a).** ``studio_objects.access`` holds the grants of an
object (``acb_common/studio_access.py`` holds the grammar), and the sync of a
publish writes it, so a rule binds the published manifest and never the
draft. Each of :func:`get_record`, :func:`query_records`,
:func:`apply_writes`, :func:`create_record`, :func:`update_record`,
:func:`delete_record` and :func:`read_tree` (D18-2a) takes a REQUIRED keyword
``viewer``. The store reads the
owner of the package from its ``apps`` row: the owner passes every rule, and
so does each viewer of an object with no ``access``. Else the scope of the
viewer's roles binds. A row rule joins the one statement as one ``EXISTS`` on
the hot rows of the person fields (:func:`_q_access`). A hidden key leaves
each answer, a filter or a sort on it is refused, and a write that names it is
refused. A change or a delete of a record that the viewer cannot read answers
"not found", and a write must leave a record that the viewer can read. A
formula target that reads a hidden key is hidden too, and so is a roll-up
target over a source that the viewer cannot read whole. The text of a rule
that reads a hidden key, or of a key rule over records that the viewer cannot
read, names no field (:func:`_masked`). The parent of a line must be a record
that the viewer can read. ``test_studio_row_rules.py`` fails each call of
these eight that passes no viewer. C2d-a: :func:`aggregate_records` takes a REQUIRED
``viewer`` too, and it reads what :func:`query_records` reads.

**The sensitive fields (SHARE-2b).** :func:`_build_view` builds each view, from
the stored levels. ``studio_access.scope_for`` puts a sensitive key that a role
does not reveal beside its ``hide`` keys, so the rules above bind it too.
``studio_access.withheld_keys`` names the keys that leave the answer of a viewer
who has the right, by the surface of the viewer (SHARE-2c). A chat reads
``[restricted]`` for a restricted value, and a write that sends it is refused. A restricted key takes no filter, sort, group or measure.
``test_studio_sensitivity_r8.py`` runs each reader on a real Postgres.

**The object options (OPM-1a).** Migration ``studio_append_only`` (562 at
build) adds ``studio_objects.append_only`` and ``studio_objects.writer``, and
only the sync of a publish writes them (:func:`_sync_options`).

* ``append_only``: :func:`_lock_objects` refuses an update and a delete of a
  record of the object with :class:`AppendOnly`, before any record statement,
  and :func:`_derive_parent` refuses a derived write of a roll-up parent. The
  database trigger ``studio_records_append_only`` refuses the same acts as a
  backstop. It lets a delete of a cascade through (``pg_trigger_depth() > 1``),
  so the delete of a package, an object and an org still work, and a delete of
  :func:`purge_records`, which sets ``studio.purge`` for each chunk. The option
  is one-way: a sync that turns it off gives the problem ``option_changed``.
  :func:`drop_object` refuses such an object while it holds records. A sync
  never drops an object (``object_removed``). So only the delete of a package
  and the purge path take its records.
* ``writer``: the name of one logic module. :func:`_lock_objects` refuses each
  write of a record of the object, and :func:`_derive_parent` each derived
  write, with :class:`WriterOnly`, unless the batch names that module in the
  keyword ``logic_module`` of :func:`apply_writes`. Only
  ``gateway/studio/logic/apply.py`` passes it, after the module ran
  (``test_studio_append_only.py`` fails each other caller). So a form, the
  chat, the MCP, a workflow, a bulk batch and a CSV import cannot write such a
  record. The store checks ``writer``. The database does not, because it
  cannot tell one module from another.

⚠️ The store does not authenticate. It only scopes. The actor of a write is
an argument that the caller takes from the session, never from request input
(R5, contract R11). The door (B2) checks the package, and the viewer's email
comes from the session too.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
import uuid
from collections import Counter
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from dataclasses import field as dc_field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from acb_common import jsonb_casts, studio_query
from acb_common.db import statement_ms
from acb_common.paging import PAGE_MAX, page_line
from acb_common.studio_access import (
    MARK,
    MAX_ROLES,
    SURFACE_APP,
    SURFACE_CHAT,
    SURFACE_EXPORT,
    AccessChanged,
    AccessError,
    Grant,
    Scope,
    Viewer,
    access_reads,
    blocked_keys,
    check_access_fit,
    close_inputs,
    holds_mark,
    marked_keys,
    parse_access,
    quiet_keys,
    rollup_hidden,
    rollup_withheld,
    scope_for,
    source_scope,
    stored_access,
    tainted_rules,
    with_formulas,
    withheld_keys,
)
from acb_common.studio_fields import (
    CORE_BARE_TARGETS,
    CORE_CRM_TARGETS,
    CORE_TARGET_ALIASES,
    HISTORY_DECISION,
    HISTORY_VALUES,
    HOT_TEXT_CHARS,
    MAX_FIELDS_PER_OBJECT,
    MAX_HOT_BACKFILL,
    MAX_HOT_PER_OBJECT,
    MAX_HOT_PER_ORG,
    MAX_LABEL_CHARS,
    MAX_OBJECTS_PER_ORG,
    MAX_OBJECTS_PER_PACKAGE,
    MAX_RECORD_BYTES,
    MAX_RECORD_BYTES_PER_ORG,
    MAX_RECORDS_PER_ORG,
    NAME_PATTERN,
    NORMAL,
    RESTRICTED,
    FieldError,
    FieldSpec,
    RecordError,
    autonumber_fields,
    autonumber_pad,
    autonumber_reset,
    autonumber_text,
    check_can_be_hot,
    drop_blank_texts,
    drop_unsaveable_blanks,
    entry_bytes,
    filled_fields,
    hot_value,
    is_blank,
    lines_problem,
    max_entry_bytes,
    notes_parent,
    off_list_target,
    parse_field_spec,
    record_json,
    record_title,
    relation_key,
    storable_text,
    stored_field,
    stored_level,
    title_key_of,
    validate_record,
)
from acb_common.studio_flags import field_sensitivity_on, num_f8_org, search_meaning_on
from acb_common.studio_manifest import LOGIC_NAME, SEARCH_FIELD_TYPES
from acb_common.studio_query import Condition, Query, QueryError, parse_query
from acb_common.studio_rules import (
    FORMULA,
    GROUP_SUM_MIN,
    HIERARCHY,
    LOOKUP,
    MAX_LOOKUP_STATEMENTS,
    MAX_ROLLUP_PARENTS,
    MAX_ROLLUP_STATEMENTS,
    MAX_TREE_DEPTH,
    MAX_WRITES_PER_BATCH,
    RANGE,
    ROLLUP,
    ROLLUP_OF_ROLLUP,
    STATE_MACHINE,
    TIMER,
    UNIQUE,
    ConstraintError,
    ConstraintViolation,
    FormulaPlan,
    LookupRefused,
    RollupError,
    RollupSource,
    Rule,
    RuleViolation,
    add_change,
    check_group_sum,
    check_kind_known,
    check_lookups,
    check_move,
    check_range,
    check_rollup_currency,
    check_rollup_inputs,
    check_rollups,
    check_rule_is_hot,
    check_rules_fit,
    check_tree,
    check_unique_count,
    floor_holds_at_zero,
    key_filter,
    lookup_filter,
    lookup_inputs,
    lookup_missing,
    lookup_reads,
    lookup_result,
    lookup_source_keys,
    lookup_stale,
    parse_rules,
    plan_formulas,
    refuse_computed_keys,
    refuse_lookup_keys,
    rollup_parents,
    rollup_result,
    rule_reads,
    run_formulas,
    source_reads,
    states_of,
    stored_rules,
    touched_keys,
    tree_moves,
    where_filter,
    with_initial,
    with_rollup_zero,
    without_targets,
)
from acb_common.studio_sensitivity import (
    FieldRead,
    LevelObject,
    chat_opened,
    export_problems,
    level_problems,
    opened,
    package_levels,
    rank,
    read_problems,
    readers,
    search_problems,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, PendingRollbackError

from gateway.studio import files_store

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The advisory lock of the org. The trigger ``studio_object_fields_hot_budget``
#: builds the same key from ``NEW.organization_id``.
_ORG_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended("
    f"'studio_objects:' || CAST({_BOUND_ORG} AS text), 0))"
)

#: The longest wait for the org lock, in milliseconds. A waiter holds a pool
#: connection for the whole wait, and it can try again, so the pool matters more.
ORG_LOCK_WAIT_MS = 1_000

#: The old ``lock_timeout`` and the bound, in one statement. ``set_config`` as
#: a function, so the value is a bind.
_LOCK_WAIT_SQL = "SELECT current_setting('lock_timeout'), set_config('lock_timeout', :ms, true)"
_LOCK_WAIT_BACK_SQL = "SELECT set_config('lock_timeout', :ms, true)"
#: The SQLSTATEs of a wait that gives up: ``lock_timeout`` stopped it, or
#: Postgres picked it as the victim of a deadlock.
_BUSY_SQLSTATES = ("55P03", "40P01")
_BUSY_MESSAGE = "This app is busy. Try again in a moment."
#: The next step of a refusal at the hot budget. One sentence with the cap.
_TURN_COLD = ", so turn a hot field cold first."

#: A backfill reads and writes the records in pages of this size.
BACKFILL_PAGE = 2_000

_NAME_RE = re.compile(NAME_PATTERN, re.ASCII)
#: OPM-1a. The name of a logic module, for ``writer`` and ``logic_module``.
_LOGIC_NAME_RE = re.compile(LOGIC_NAME, re.ASCII)
_ZERO_UUID = "00000000-0000-0000-0000-000000000000"

_OBJECT_COLUMNS = (
    "id::text, package_id::text, name, label, created_by, created_at, updated_at, constraints, "
    "access, append_only, writer"
)
_RECORD_COLUMNS = "id::text, object_id::text, data, created_by, updated_by, created_at, updated_at"
#: The value columns of a hot row, as ``jsonb_to_recordset`` reads them.
_HOT_SET = "AS x(k text, t text, n numeric, ts timestamptz, b boolean)"

#: Only a Studio package owns an object. An App Workshop app (``format`` is
#: ``code`` or NULL) owns none (STU-B2a, the gap of C1).
_PACKAGE_SQL = (
    "SELECT 1 FROM apps "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:pid AS uuid) "
    "AND format = 'manifest'"
)

#: D13c. The ``apps`` row of the package, ``FOR KEY SHARE``, as the FIRST lock
#: of :func:`lock_record`. A ``studio_record_files`` row has a foreign key to
#: ``apps``, so its INSERT takes this lock too. A publish holds the row ``FOR
#: UPDATE`` and then waits for the org lock, so a render that took the org lock
#: first would wait for the row: a deadlock. This lock comes before the org lock.
_SHARE_PACKAGE_SQL = _PACKAGE_SQL + " FOR KEY SHARE"

_OBJECT_COUNTS_SQL = (
    "SELECT count(*) FILTER (WHERE package_id = CAST(:pid AS uuid)), count(*) "
    f"FROM studio_objects WHERE organization_id = {_BOUND_ORG}"
)

_ORG_HOT_SQL = (
    "SELECT count(*) FROM studio_object_fields "
    f"WHERE organization_id = {_BOUND_ORG} AND hot"
)

#: C10a. The gauge of the bound org: its records and the bytes of their JSON
#: text. Triggers on ``studio_records`` keep it exact, so a batch reads one row
#: and never counts. An org with no row holds nothing.
_ORG_USAGE_SQL = (
    "SELECT records, bytes FROM studio_org_usage "
    f"WHERE organization_id = {_BOUND_ORG}"
)

#: The object and its fields, in one statement. A name that the package
#: holds makes no row, and the store then refuses.
_DEFINE_SQL = (
    "WITH o AS ("
    "INSERT INTO studio_objects (package_id, name, label, created_by) "
    "VALUES (CAST(:pid AS uuid), :name, :label, :actor) "
    "ON CONFLICT (organization_id, package_id, name) DO NOTHING "
    f"RETURNING {_OBJECT_COLUMNS}), "
    "f AS ("
    "INSERT INTO studio_object_fields (object_id, key, type, spec, hot, position) "
    "SELECT CAST(o.id AS uuid), x.key, x.type, x.spec, x.hot, x.position FROM o "
    "CROSS JOIN jsonb_to_recordset(CAST(:fields AS jsonb)) "
    "AS x(key text, type text, spec jsonb, hot boolean, position integer) "
    "RETURNING 1) "
    "SELECT * FROM o"
)

_GET_OBJECT_SQL = (
    f"SELECT {_OBJECT_COLUMNS} FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid)"
)

#: An object of one package by its name. The pair is unique in an org.
_OBJECT_BY_NAME_SQL = (
    f"SELECT {_OBJECT_COLUMNS} FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND name = :name"
)

#: A registry change locks the object row, so it waits for each record write.
_LOCK_OBJECT_SQL = _GET_OBJECT_SQL + " FOR UPDATE"

#: A record write takes the weakest lock that a registry change waits for.
#: The foreign key check of the record takes the same lock. The object must be
#: of the package that the caller names. The org lock came in an earlier
#: statement, so this snapshot holds the last rules of the object.
#: C8a: the grants of the object, and the owner of the package in lower case.
#: The owner passes every row rule, so the store reads the owner here and never
#: takes it from a caller. The ``apps`` row takes no lock.
#: OPM-1a: the two object options, ``append_only`` and ``writer``.
_SHARE_OBJECT_SQL = (
    "SELECT name, constraints, access, (SELECT lower(a.owner_email) FROM apps a "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.id = CAST(:pid AS uuid)), "
    "append_only, writer "
    "FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    "AND package_id = CAST(:pid AS uuid) FOR KEY SHARE"
)

#: BRAIN-9c. The object and the key of each field of the app ``a`` that holds a level now, as
#: one list. It is a part of ``packages_store._COPY_TERMS_SQL``, and it stands here because only
#: this module names these tables in SQL.
HELD_LEVELS_SQL = (
    "(SELECT jsonb_agg(jsonb_build_array(o.name, f.key)) FROM studio_objects o "
    "JOIN studio_object_fields f ON f.organization_id = o.organization_id AND f.object_id = o.id "
    "WHERE o.organization_id = a.organization_id AND o.package_id = a.id "
    f"AND COALESCE(f.spec ->> 'sensitivity', '{NORMAL}') <> '{NORMAL}')"
)

#: SHARE-2b. The stored level of each sensitive field of the object ``o``, as a
#: JSON object, or NULL. It is a part of a statement that runs anyway, so an
#: object with no sensitive field costs no statement more.
_LEVELS_OF_O = (
    "(SELECT jsonb_object_agg(f.key, f.spec ->> 'sensitivity') FROM studio_object_fields f "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.object_id = o.id "
    "AND f.spec ->> 'sensitivity' IS NOT NULL)"
)


def field_levels_sql(package: str, name: str) -> str:
    """SHARE-2c. The level of EACH field of one object, by key, as one column of a
    statement that runs anyway. *package* and *name* are SQL of the caller, the
    package id and the name of the object, and never a value of a request. Read the
    column with :func:`field_levels`. NULL when the package holds no such object."""
    return (
        "(SELECT jsonb_object_agg(lf.key, COALESCE(lf.spec ->> 'sensitivity', "
        f"'{NORMAL}')) FROM studio_object_fields lf JOIN studio_objects lo "
        "ON lo.organization_id = lf.organization_id AND lo.id = lf.object_id "
        f"WHERE lf.organization_id = {_BOUND_ORG} AND lo.package_id = {package} "
        f"AND lo.name = {name})"
    )


#: C8a. The rules and the grants of one object of the package, and the owner
#: of the package, in one statement, for a read. No lock. SHARE-1a: the name of
#: the object, which finds its installed grants. SHARE-2b: the stored levels.
_VIEW_SQL = (
    f"SELECT o.constraints, o.access, lower(a.owner_email), o.name, {_LEVELS_OF_O} "
    "FROM studio_objects o "
    f"JOIN apps a ON a.organization_id = {_BOUND_ORG} AND a.id = o.package_id "
    f"WHERE o.organization_id = {_BOUND_ORG} AND o.id = CAST(:oid AS uuid) "
    "AND o.package_id = CAST(:pid AS uuid)"
)

#: C8a. The grants of the objects of the package that a roll-up reads, by name.
#: SHARE-2b: with the stored levels of each one.
_SOURCE_ACCESS_SQL = (
    f"SELECT o.name, o.access, o.constraints, {_LEVELS_OF_O} FROM studio_objects o "
    f"WHERE o.organization_id = {_BOUND_ORG} AND o.package_id = CAST(:pid AS uuid) "
    "AND o.name = ANY(CAST(:names AS text[]))"
)

#: C8a. The grants of one object of the package, for the parent of a line.
_OBJECT_ACCESS_SQL = (
    "SELECT access FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    "AND package_id = CAST(:pid AS uuid)"
)

#: C8a. The grants of an object. NULL means an open object.
_SET_ACCESS_SQL = (
    "UPDATE studio_objects SET access = CAST(:access AS jsonb), updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    f"AND package_id = CAST(:pid AS uuid) RETURNING {_OBJECT_COLUMNS}"
)

#: A declaration locks the object row of the package that the caller names.
_LOCK_PACKAGE_OBJECT_SQL = (
    f"SELECT {_OBJECT_COLUMNS} FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    "AND package_id = CAST(:pid AS uuid) FOR UPDATE"
)

#: The objects of one package that hold a roll-up rule, with their rules (C7b).
_ROLLUP_OBJECTS_SQL = (
    "SELECT id::text, name, constraints FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND constraints @> CAST(:probe AS jsonb)"
)
_ROLLUP_PROBE = '[{"kind": "rollup"}]'

#: The names of the objects that a batch writes. A name never changes, and every
#: registry change takes the org lock, so this read needs no row lock.
_OBJECT_NAMES_SQL = (
    "SELECT id::text, name FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND id = ANY(CAST(:oids AS uuid[]))"
)

#: Each lines relation of one package (C13): the parent object, the key of its
#: field, the field of the line object that names the parent, and the id of the
#: line object, which a name of the same package finds. Each alias names the org.
_LINES_SQL = (
    "SELECT p.id::text, p.name, f.key, f.spec ->> 'lines', c.id::text, c.name "
    "FROM studio_object_fields f "
    f"JOIN studio_objects p ON p.organization_id = {_BOUND_ORG} AND p.id = f.object_id "
    "AND p.package_id = CAST(:pid AS uuid) "
    f"LEFT JOIN studio_objects c ON c.organization_id = {_BOUND_ORG} "
    "AND c.package_id = CAST(:pid AS uuid) AND c.name = f.spec ->> 'to' "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.type = 'relation' "
    "AND (f.spec -> 'lines') IS NOT NULL ORDER BY p.id, f.key"
)

_SET_RULES_SQL = (
    "UPDATE studio_objects SET constraints = CAST(:rules AS jsonb), updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    f"AND package_id = CAST(:pid AS uuid) RETURNING {_OBJECT_COLUMNS}"
)

#: The object of a record statement is of the package that the caller names.
_IN_PACKAGE = (
    "EXISTS (SELECT 1 FROM studio_objects o "
    f"WHERE o.organization_id = {_BOUND_ORG} AND o.id = CAST(:oid AS uuid) "
    "AND o.package_id = CAST(:pid AS uuid))"
)

#: The parent records that the lines of a batch name (C13), of one parent
#: object of the package. A parent of another package or another org is not
#: found, so its line is refused.
_LINE_PARENTS_SQL = (
    "SELECT id::text FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    f"AND id = ANY(CAST(:ids AS uuid[])) AND {_IN_PACKAGE}"
)

#: C8a. The row rule of a viewer on a row of ``studio_records`` with no alias:
#: a hot row of one of the person fields ``:akeys`` holds the viewer ``:me``.
#: The text index of the hot rows serves it. A person field stays hot while a
#: grant reads it, and a field with no hot rows reads nothing (it fails closed).
_ACCESS_ROW_SQL = (
    "EXISTS (SELECT 1 FROM studio_record_hot ac "
    f"WHERE ac.organization_id = {_BOUND_ORG} AND ac.object_id = CAST(:oid AS uuid) "
    "AND ac.record_id = studio_records.id AND ac.field_key = ANY(CAST(:akeys AS text[])) "
    "AND ac.v_text = CAST(:me AS text))"
)

#: C8a. A parent of a line that the viewer can read. A parent that the viewer
#: cannot read is not found, so the refusal is the one of a parent that is gone.
_LINE_PARENTS_SCOPED_SQL = f"{_LINE_PARENTS_SQL} AND {_ACCESS_ROW_SQL}"

#: OPM-1f. The objects of the system packages that the covered relations of a
#: batch name: the owner of the anchor row, the object name, the package id,
#: the object id, the grants and the rules. The anchor row has the predicates of
#: ``packages_store._SYSTEM_GET_SQL``: ``format = 'manifest'`` and the owner and
#: the slug are both ``system:<app>``. A target that the org does not hold gives
#: no row, and each of its values then refuses. One statement for each batch.
_CROSS_TARGETS_SQL = (
    "SELECT a.owner_email, o.name, a.id::text, o.id::text, o.access, o.constraints "
    "FROM apps a "
    f"JOIN studio_objects o ON o.organization_id = {_BOUND_ORG} AND a.id = o.package_id "
    "AND o.name = ANY(CAST(:names AS text[])) "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest' "
    "AND a.owner_email = ANY(CAST(:owners AS text[])) AND a.slug = a.owner_email"
)

#: Every object of one package, and then every field of those objects. The
#: caller (``sync_objects``) holds the org lock, so the two reads agree.
_LIST_OBJECTS_SQL = (
    f"SELECT {_OBJECT_COLUMNS} FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "ORDER BY created_at, name"
)

_LIST_FIELDS_SQL = (
    "SELECT object_id::text, key, type, spec, hot FROM studio_object_fields "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id IN ("
    f"SELECT id FROM studio_objects WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid)) ORDER BY object_id, position, key"
)

#: BRAIN-9a. The two reads above for a list of packages, for :func:`list_objects_of`.
_LIST_OBJECTS_OF_SQL = _LIST_OBJECTS_SQL.replace(
    "= CAST(:pid AS uuid)", "= ANY(CAST(:pids AS uuid[]))")
_LIST_FIELDS_OF_SQL = _LIST_FIELDS_SQL.replace(
    "= CAST(:pid AS uuid)", "= ANY(CAST(:pids AS uuid[]))")

_FIELDS_SQL = (
    "SELECT key, type, spec, hot FROM studio_object_fields "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "ORDER BY position, key"
)

_ADD_FIELD_SQL = (
    "INSERT INTO studio_object_fields (object_id, key, type, spec, hot, position) "
    "VALUES (CAST(:oid AS uuid), :key, :type, CAST(:spec AS jsonb), :hot, :position) "
    "ON CONFLICT (organization_id, object_id, key) DO NOTHING RETURNING key"
)

_TOUCH_OBJECT_SQL = (
    "UPDATE studio_objects SET updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid)"
)

_HAS_RECORDS_SQL = (
    "SELECT EXISTS (SELECT 1 FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid))"
)

#: SHARE-2a. The org of the session, for the flag of a new level.
_BOUND_ORG_SQL = f"SELECT CAST({_BOUND_ORG} AS text)"

#: SHARE-2a. Whether an object holds a record or a row of change history. A
#: deleted record leaves its values in the history, so it counts too.
_HOLDS_VALUES_SQL = (
    "SELECT EXISTS (SELECT 1 FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid)) "
    "OR EXISTS (SELECT 1 FROM studio_record_changes "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid))"
)

#: The records of one object, counted to one past the backfill cap.
_RECORD_COUNT_SQL = (
    "SELECT count(*) FROM (SELECT 1 FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "LIMIT :cap) s"
)

_SET_HOT_SQL = (
    "UPDATE studio_object_fields SET hot = :hot "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND key = :key"
)

#: CRX-1a. The spec of one field (:func:`set_field_options`).
_SET_SPEC_SQL = (
    "UPDATE studio_object_fields SET spec = CAST(:spec AS jsonb) "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND key = :key"
)

_UNHOT_SQL = (
    "DELETE FROM studio_record_hot "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND field_key = :key"
)

#: One page of the backfill: the value of one field, in the order of the id.
#: The value comes back as JSON text, because a driver may decode a jsonb
#: string to a plain string, and then a parse of it fails.
_BACKFILL_READ_SQL = (
    "SELECT id::text, CAST(data -> CAST(:key AS text) AS text) FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND (data -> CAST(:key AS text)) IS NOT NULL AND id > CAST(:after AS uuid) "
    "ORDER BY id LIMIT :page"
)

_BACKFILL_WRITE_SQL = (
    "INSERT INTO studio_record_hot "
    "(object_id, record_id, field_key, v_text, v_num, v_ts, v_bool) "
    "SELECT CAST(:oid AS uuid), CAST(x.r AS uuid), :key, x.t, x.n, x.ts, x.b "
    "FROM jsonb_to_recordset(CAST(:rows AS jsonb)) "
    "AS x(r text, t text, n numeric, ts timestamptz, b boolean)"
)

_DROP_OBJECT_SQL = (
    "DELETE FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) RETURNING id"
)

#: OPM-1a. Whether an object is append-only and holds a record, read under the
#: org lock before a drop. Each record write takes the org lock, so no record
#: comes in between this read and the drop.
_DROP_GUARD_SQL = (
    "SELECT o.append_only, EXISTS (SELECT 1 FROM studio_records r "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.object_id = o.id) "
    f"FROM studio_objects o WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.id = CAST(:oid AS uuid)"
)

#: OPM-1a. The two object options, written by the sync of a publish only.
#: ``append_only`` is one-way: the statement keeps a stored true, so even a
#: caller that skips the check of :func:`_plan_sync` cannot turn it off.
_SET_OPTIONS_SQL = (
    "UPDATE studio_objects SET append_only = (append_only OR CAST(:append_only AS boolean)), "
    "writer = :writer, updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    "AND package_id = CAST(:pid AS uuid) RETURNING id"
)

#: The record and its hot rows, in one statement.
_CREATE_RECORD_SQL = (
    "WITH r AS ("
    "INSERT INTO studio_records (object_id, data, created_by, updated_by) "
    "VALUES (CAST(:oid AS uuid), CAST(:data AS jsonb), :actor, :actor) "
    "RETURNING object_id, id, data, created_by, updated_by, created_at, updated_at), "
    "h AS ("
    "INSERT INTO studio_record_hot "
    "(object_id, record_id, field_key, v_text, v_num, v_ts, v_bool) "
    "SELECT r.object_id, r.id, x.k, x.t, x.n, x.ts, x.b FROM r "
    f"CROSS JOIN jsonb_to_recordset(CAST(:hot AS jsonb)) {_HOT_SET} "
    "RETURNING 1) "
    "SELECT r.id::text, r.object_id::text, r.data, r.created_by, r.updated_by, "
    "r.created_at, r.updated_at FROM r"
)

#: D22b-1. The database clock of the batch: the start of the transaction, the
#: same value that ``studio_records.created_at`` takes by default. It reads no
#: table. :func:`_fill_notes` reads it once for each batch.
_NOW_SQL = "SELECT now()"

#: C15a. The next number of one autonumber field, in ONE atomic statement: an
#: insert that starts at 1, and on a second call an increment of the stored
#: value, under the row lock of the conflict. It never reads then writes. The
#: statement runs in the SAVEPOINT of the batch, so a refused batch rolls the
#: counter back, and a refusal leaves no gap. The org comes from the DEFAULT of
#: the table, the bound tenant, and the policy binds the row.
_NEXT_NUMBER_SQL = (
    "INSERT INTO studio_object_counters (object_id, field_key, period, last_value) "
    "VALUES (CAST(:oid AS uuid), :key, :period, 1) "
    "ON CONFLICT (organization_id, object_id, field_key, period) "
    "DO UPDATE SET last_value = studio_object_counters.last_value + 1, updated_at = now() "
    "RETURNING last_value"
)

_GET_RECORD_SQL = (
    f"SELECT {_RECORD_COLUMNS} FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    f"AND id = CAST(:rid AS uuid) AND {_IN_PACKAGE}"
)

#: REL-R1. The records of one object by id, for the titles of a page of relation
#: cells. One statement for the whole page. The scoped form adds the row rule.
_GET_RECORDS_SQL = (
    f"SELECT {_RECORD_COLUMNS} FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    f"AND id = ANY(CAST(:rids AS uuid[])) AND {_IN_PACKAGE}"
)
_GET_RECORDS_SCOPED_SQL = f"{_GET_RECORDS_SQL} AND {_ACCESS_ROW_SQL}"

#: BRAIN-7. The object and the package of each record id. It reads no value.
_RECORD_PLACES_SQL = (
    "SELECT r.id::text, r.object_id::text, o.name, o.package_id::text FROM studio_records r "
    f"JOIN studio_objects o ON o.organization_id = {_BOUND_ORG} AND o.id = r.object_id "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.id = ANY(CAST(:rids AS uuid[]))"
)

#: A batch locks each record that it changes, before its first write.
_LOCK_RECORD_SQL = _GET_RECORD_SQL + " FOR NO KEY UPDATE"

#: C8a. A record that the row rule of the viewer reads, for a get and for the
#: lock of a change or a delete. A record that the viewer cannot read is not found.
_GET_RECORD_SCOPED_SQL = f"{_GET_RECORD_SQL} AND {_ACCESS_ROW_SQL}"
_LOCK_RECORD_SCOPED_SQL = _GET_RECORD_SCOPED_SQL + " FOR NO KEY UPDATE"

#: The record and its hot rows, in one statement. The DELETE takes the hot
#: rows of the keys that hold no value now, and the INSERT writes the others.
#: The two touch different rows.
_UPDATE_RECORD_SQL = (
    "WITH r AS ("
    "UPDATE studio_records SET data = CAST(:data AS jsonb), updated_by = :actor, "
    "updated_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    f"AND id = CAST(:rid AS uuid) AND {_IN_PACKAGE} "
    "RETURNING object_id, id, data, created_by, updated_by, created_at, updated_at), "
    "gone AS ("
    "DELETE FROM studio_record_hot h USING r "
    f"WHERE h.organization_id = {_BOUND_ORG} AND h.record_id = r.id "
    f"AND NOT EXISTS (SELECT 1 FROM jsonb_to_recordset(CAST(:hot AS jsonb)) {_HOT_SET} "
    "WHERE x.k = h.field_key) "
    "RETURNING 1), "
    "put AS ("
    "INSERT INTO studio_record_hot "
    "(object_id, record_id, field_key, v_text, v_num, v_ts, v_bool) "
    "SELECT r.object_id, r.id, x.k, x.t, x.n, x.ts, x.b FROM r "
    f"CROSS JOIN jsonb_to_recordset(CAST(:hot AS jsonb)) {_HOT_SET} "
    "ON CONFLICT (organization_id, record_id, field_key) DO UPDATE SET "
    "v_text = EXCLUDED.v_text, v_num = EXCLUDED.v_num, v_ts = EXCLUDED.v_ts, "
    "v_bool = EXCLUDED.v_bool "
    "RETURNING 1) "
    "SELECT r.id::text, r.object_id::text, r.data, r.created_by, r.updated_by, "
    "r.created_at, r.updated_at FROM r"
)

_DELETE_RECORD_SQL = (
    "DELETE FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    f"AND id = CAST(:rid AS uuid) AND {_IN_PACKAGE} RETURNING id"
)

#: One row of the change history (C4a-1). The DEFAULT of the column gives the
#: org. :func:`_record_change` is its one caller.
_CHANGE_SQL = (
    "INSERT INTO studio_record_changes "
    "(object_id, record_id, op, actor, via_kind, via_id, changes) "
    "VALUES (CAST(:oid AS uuid), CAST(:rid AS uuid), :op, :actor, :via_kind, :via_id, "
    "CAST(:changes AS jsonb)) RETURNING id"
)

#: D22c-1 fix round 3. The sink of :func:`collect_change_ids`, or None.
_CHANGE_IDS: ContextVar[list[int | None] | None] = ContextVar("studio_change_ids",
                                                               default=None)


@contextmanager
def collect_change_ids() -> Iterator[list[int | None]]:
    """D22c-1 fix round 3. Collect the history row id of each write of the
    batches that commit in this block, one item for each write, in order. A
    write with no history row (an update that changes no value) gives None.
    A batch that rolls back adds nothing.

    The door (``routes/studio/invoke.py``) and the logic apply step use it, so
    the run of a record event names the change that caused it. The id never
    comes from a payload or a request. A fake ``apply_writes`` adds nothing,
    so its events carry no change id, and the runs read fails closed."""
    found: list[int | None] = []
    token = _CHANGE_IDS.set(found)
    try:
        yield found
    finally:
        _CHANGE_IDS.reset(token)


@dataclass
class FileCounts:
    """STU-FILE Q9. The staged uploads that the batches of a block claimed, and
    the uploads that they released."""

    claimed: int = 0
    released: int = 0


#: STU-FILE Q9. The sink of :func:`collect_file_counts`, or None.
_FILE_COUNTS: ContextVar[FileCounts | None] = ContextVar("studio_file_counts", default=None)


@contextmanager
def collect_file_counts() -> Iterator[FileCounts]:
    """STU-FILE Q9. Count the staged uploads that the batches that commit in
    this block claim, and the uploads that they release. A batch that rolls
    back adds nothing. The door puts the counts in its audit row. They never
    come from a payload or a request."""
    found = FileCounts()
    token = _FILE_COUNTS.set(found)
    try:
        yield found
    finally:
        _FILE_COUNTS.reset(token)


#: C4a-2. The rows of the change history of one record. The index
#: ``(organization_id, object_id, record_id, id)`` serves each statement below.
#: The bound org filters it beside RLS.
_CHANGES_OF_RECORD = (
    f"FROM studio_record_changes WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid)"
)

#: C4a-2. One page of the history, oldest first, by key. ``:keys`` are the keys
#: that the viewer reads. An update that changed none of them is not in the
#: statement, so the page and ``next`` never show that a hidden key changed
#: (fix round 1). ``jsonb_exists_any`` and not ``?|``, so no driver reads a
#: ``?`` as a bind. ``:n`` is one past the page, so the reader knows whether
#: a next page exists.
_CHANGES_PAGE_SQL = (
    f"SELECT id, op, actor, via_kind, via_id, changes, at {_CHANGES_OF_RECORD} "
    "AND id > :after AND (op <> 'update' OR jsonb_exists_any(changes, CAST(:keys AS text[]))) "
    "ORDER BY id LIMIT :n"
)

#: C4a-2 fix round 1. The last change of a key that a row rule of the viewer
#: reads: the change that brought the record into the scope of the viewer.
_CHANGES_SCOPE_START_SQL = (
    f"SELECT max(id) {_CHANGES_OF_RECORD} "
    "AND jsonb_exists_any(changes, CAST(:wkeys AS text[]))"
)


#: The kinds of a ``via`` (C4a-1). The CHECK ``studio_record_changes_via_kind``
#: holds the same two.
VIA_KINDS = ("workflow_run", "agent")
#: The longest ``via`` id. The CHECK ``studio_record_changes_via_id`` holds it.
MAX_VIA_ID_CHARS = 200


class ObjectStoreError(ValueError):
    """A registry write that the store refuses before it reaches the database."""


class ObjectNameTaken(ObjectStoreError):
    """The package holds an object with this name already."""


class FieldKeyTaken(ObjectStoreError):
    """The object holds a field with this key already."""


class BudgetExceeded(ObjectStoreError):
    """A cap: hot fields, fields, objects, the backfill size, or the size of a batch."""


class OrgCapReached(BudgetExceeded):
    """C10a. The batch takes the org past a cap of its records or of their
    bytes. The SAVEPOINT of the batch rolled back, so it wrote nothing. A
    delete and an update that makes a record smaller always pass."""

    code = "org_cap_reached"


class LookupBudgetExceeded(BudgetExceeded):
    """The lookups of one batch ran more reads than
    :data:`~acb_common.studio_rules.MAX_LOOKUP_STATEMENTS` (C19). A route
    gives it its own sentence, so the member sees that the lookup cap refused
    the write."""


class OptionGone(ObjectStoreError):
    """A new list of options leaves out a stored option (CRX-1a)."""


class RecordNotFound(ObjectStoreError):
    """A write names no such object or record in the package of the batch."""


class StoreBusy(ObjectStoreError):
    """The org lock did not come in time. The write ran no statement, and the
    caller's transaction stays usable. A caller may try again, and a route
    answers 503 with ``Retry-After``."""

    code = "store_busy"


class AccessDenied(ObjectStoreError):
    """C8a. The roles of the viewer give no write on the object, or the write
    would leave a record that the viewer cannot read. The text names the
    object and never a record."""

    code = "access_denied"


class AppendOnly(AccessDenied):
    """OPM-1a. A record of an append-only object never changes and never goes.
    An update, a delete, a derived write of a roll-up and the drop of such an
    object that holds records are refused. The text names the object and never
    a record. A correction posts a new record."""

    code = "append_only"


class WriterOnly(AccessDenied):
    """OPM-1a. The object names one logic module as its ``writer``, and the
    batch did not come from the apply step of that module. The text names the
    object and the module, and never a record."""

    code = "writer_only"


class ParentDenied(FieldError):
    """SHARE-1a. A child write whose parent record the viewer cannot change
    (:func:`_no_change_right`). It stays a :class:`FieldError`, and its text names
    the parent object. SHARE-1c-1: the door gives a chat no such name, so it needs
    to know this refusal from the refusal of a value."""


class RecordChanged(ObjectStoreError):
    """D13c. The record changed after the caller read it: its ``updated_at``
    is not the value that the caller read. :func:`lock_record` raises it under
    the lock, before any write. The door answers 409."""

    code = "record_changed"


def option_refusal(obj: StudioObject) -> AccessDenied | None:
    """OPM-1a, for D13c. The error that an update of a record of *obj* gets
    when no logic module sends it, or None. The texts are those of the batch.
    A ``writer`` comes first, as in :func:`_lock_objects`. The door asks it
    before a render, so no child process starts for a write that the store
    refuses. The batch checks again under the lock."""
    if obj.writer is not None:
        return WriterOnly(_writer_text(obj.writer, obj.name))
    if obj.append_only:
        return AppendOnly(_append_only_text(obj.name))
    return None


class NoTree(ObjectStoreError):
    """D18-2a. The object holds no hierarchy rule, or its parent field is not
    hot, so it has no tree to read. The door answers 422 for it."""


class BatchError(Exception):
    """One refused batch. Its SAVEPOINT rolled back, so it wrote nothing.

    ``index`` is the place of the write in the list. A rule runs after all
    the writes, so its index is the first write that touched the key.
    ``cause`` is the error. A database error keeps its text to ``cause``,
    because that text holds the statement and its binds, and so member data.
    """

    def __init__(self, index: int, cause: Exception) -> None:
        said = cause if isinstance(cause, ValueError) else type(cause).__name__
        super().__init__(f"Write {index} of the batch: {said}")
        self.index = index
        self.cause = cause


@dataclass(frozen=True)
class StudioObject:
    """One row of ``studio_objects``, with its fields in their order."""

    id: str
    package_id: str
    name: str
    label: str | None
    created_by: str
    created_at: datetime
    updated_at: datetime
    fields: tuple[FieldSpec, ...]
    constraints: tuple[Rule, ...] = ()
    #: C8a. The grants of the object, or None for an open object.
    access: tuple[Grant, ...] | None = None
    #: OPM-1a. A record of the object never changes and never goes.
    append_only: bool = False
    #: OPM-1a. The one logic module that writes records of the object, or None.
    writer: str | None = None

    @property
    def computed(self) -> tuple[str, ...]:
        """The keys of the fields that a formula (C7a), a roll-up (C7b) or a lookup
        (C19) computes. A caller writes none of them, so a Form shows each one
        read-only and sends no key."""
        return tuple(str(r.target) for r in self.constraints
                     if r.kind in (FORMULA, ROLLUP, LOOKUP))


@dataclass(frozen=True)
class Record:
    """One row of ``studio_records``."""

    id: str
    object_id: str
    data: dict[str, Any]
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class Write:
    """One write of a batch. ``create`` takes ``data``. ``update`` takes
    ``record_id`` and ``data``, the fields that change. ``delete`` takes
    ``record_id``.

    ``parent`` (C13) links a line to its parent in the same batch: the place
    of an earlier create or update of the parent record. A create of a line
    gets the parent field filled with that id. An update of a line must be a
    line of that parent, and cannot change the parent field. A delete takes
    no ``parent``.

    ``lines`` (SHARE-1f-2) names the lines keys that the save of the record holds.
    Their values are the linked writes, so ``data`` does not hold them. The rules
    of the roles refuse a hidden one here, as they refuse each key of ``data``."""

    op: str
    object_id: str
    record_id: str | None = None
    data: Mapping[str, Any] | None = None
    parent: int | None = None
    lines: tuple[str, ...] = ()


def _actor(actor: object) -> str:
    """The actor as the CHECKs ``studio_*_created_by`` hold it."""
    if not isinstance(actor, str) or not actor.strip() or not storable_text(actor):
        raise ObjectStoreError("actor must be a non-empty string")
    return actor.strip().lower()


def _via(via: object) -> tuple[str, str] | None:
    """The way a batch came, as ``(kind, id)``, or None (C4a-1).

    The caller sets it from the session, never from request input (R5). The
    kind is one of :data:`VIA_KINDS`. The id is a non-empty string of at most
    :data:`MAX_VIA_ID_CHARS` characters."""
    if via is None:
        return None
    if not isinstance(via, tuple) or len(via) != 2:
        raise ObjectStoreError("via is a pair (kind, id)")
    kind, ident = via
    if kind not in VIA_KINDS:
        raise ObjectStoreError(f"The kind of via is one of {', '.join(VIA_KINDS)}.")
    if (not isinstance(ident, str) or not ident.strip()
            or len(ident.strip()) > MAX_VIA_ID_CHARS or not storable_text(ident)):
        raise ObjectStoreError(
            f"The id of via is a non-empty string of at most {MAX_VIA_ID_CHARS} characters.")
    return str(kind), ident.strip()


def _changes(old: Mapping[str, Any] | None,
             new: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    """The keys whose value differs between *old* and *new*, each as
    ``{"old": ..., "new": ...}`` (C4a-1). A key that is absent holds None. So a
    create gives each key with ``old`` None, and a delete each key with
    ``new`` None."""
    before, after = old or {}, new or {}
    return {k: {"old": before.get(k), "new": after.get(k)}
            for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k)}


def _uuid(value: object, what: str) -> str:
    """An id must be a UUID. A bad one fails here, not in a statement that
    would end the caller's transaction."""
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ObjectStoreError(f"{what} must be a UUID") from exc


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str | bytes) else value


def _object(row: Any, fields: Sequence[FieldSpec]) -> StudioObject:
    return StudioObject(
        id=str(row[0]), package_id=str(row[1]), name=str(row[2]),
        label=None if row[3] is None else str(row[3]), created_by=str(row[4]),
        created_at=row[5], updated_at=row[6], fields=tuple(fields),
        constraints=stored_rules(_json(row[7])), access=stored_access(_json(row[8])),
        append_only=bool(row[9]), writer=None if row[10] is None else str(row[10]))


def _record(row: Any) -> Record:
    return Record(
        id=str(row[0]), object_id=str(row[1]), data=dict(_json(row[2])),
        created_by=str(row[3]), updated_by=str(row[4]), created_at=row[5],
        updated_at=row[6])


def _hot_rows(fields: Sequence[FieldSpec], data: Mapping[str, Any]) -> str:
    """The hot rows of one checked record, as the JSON that the SQL reads."""
    rows = []
    for f in fields:
        row = hot_value(f, data.get(f.key))
        if row is not None:
            rows.append(row)
    return json.dumps(rows, ensure_ascii=False, allow_nan=False)


async def _fields(db: Any, object_id: str) -> list[FieldSpec]:
    rows = (await db.execute(text(_FIELDS_SQL), {"oid": object_id})).all()
    return [stored_field(str(r[0]), str(r[1]), _json(r[2]), bool(r[3])) for r in rows]


def _sqlstate(exc: DBAPIError) -> str | None:
    orig = getattr(exc, "orig", None)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return None if code is None else str(code)


async def _lock_org(db: Any, share_package: str | None = None, *,
                    wait_ms: int | None = None) -> bool:
    """Take the advisory lock of the org, and wait at most *wait_ms*, or
    :data:`ORG_LOCK_WAIT_MS`. Each write and each registry change comes here.

    The wait sits in its own SAVEPOINT, because a lock timeout aborts the
    transaction around it. The lock stays when the SAVEPOINT releases. Raises
    :class:`StoreBusy` at the bound, and when Postgres picks this wait as the
    victim of a deadlock.

    ⚠️ **The one lock order is the ``apps`` row, then this lock.** A deadlock
    on a later statement stays a database error. So a caller that holds the
    ``apps`` row ``FOR UPDATE`` takes this lock next, before any other
    statement. A publish (A5, ``publish_version`` and then
    :func:`sync_objects`) and the delete of a package (A5c-1,
    ``packages_store.delete_package`` and then :func:`lock_org`) do that. No
    holder of this lock then waits for an ``apps`` row: a record write locks
    object rows and record rows only, and the foreign key of a record names
    ``studio_objects``, never ``apps``. The one exception is
    :func:`define_object`, whose foreign key check reads the ``apps`` row
    ``FOR KEY SHARE``, so its one caller is the sync of a publish, which holds
    that row already. Fence:
    ``test_r8_two_deletes_and_a_publish_in_one_org_never_deadlock`` in
    ``test_studio_package_delete_r8.py``.

    D13c: the render puts a file row, and its foreign key reads the ``apps``
    row ``FOR KEY SHARE``. So :func:`lock_record` takes that row FIRST, with
    the same bound: it passes *share_package*, and this function then runs
    ``_SHARE_PACKAGE_SQL`` in place of the org lock and answers True when the
    row is there. The bounded wait stays in this one function.
    """
    wait = await db.execute(text(_LOCK_WAIT_SQL), {
        "ms": str(ORG_LOCK_WAIT_MS if wait_ms is None else wait_ms)})
    old = str(wait.one()[0])
    found = True
    try:
        async with db.begin_nested():
            if share_package is None:
                await db.execute(text(_ORG_LOCK_SQL))
            else:
                found = (await db.execute(text(_SHARE_PACKAGE_SQL),
                                          {"pid": share_package})).first() is not None
    except DBAPIError as exc:
        if _sqlstate(exc) in _BUSY_SQLSTATES:
            raise StoreBusy(_BUSY_MESSAGE) from None
        raise
    finally:
        await db.execute(text(_LOCK_WAIT_BACK_SQL), {"ms": old})
    return found


async def _org_hot(db: Any) -> int:
    return int((await db.execute(text(_ORG_HOT_SQL))).scalar_one())


def _check_name(name: object) -> str:
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ObjectStoreError(
            "An object name is lower-case letters, digits and _, a letter first, at most 48.")
    return name


def _check_label(label: object) -> str | None:
    if label is None:
        return None
    if not isinstance(label, str) or len(label) > MAX_LABEL_CHARS or not storable_text(label):
        raise ObjectStoreError(f"An object label is text of at most {MAX_LABEL_CHARS} characters.")
    return label


def _check_fields(fields: Sequence[Mapping[str, Any]],
                  held: Mapping[str, str] | None = None) -> list[FieldSpec]:
    """The field specs of one object. *held* maps a field key to the ``to``
    that the stored field holds outside the closed list of targets (REL-R4a,
    :func:`_held_of`). Only the sync of a stored object passes it."""
    if isinstance(fields, str | bytes | Mapping):
        raise ObjectStoreError("fields must be a list of field specs")
    held = held or {}
    # A key that is no string (a list, a dict) must reach parse_field_spec and
    # get its FieldError. A held lookup with it would raise TypeError.
    specs = [parse_field_spec(f, held=held.get(f.get("key")) if isinstance(f, Mapping)
                              and isinstance(f.get("key"), str) else None)
             for f in fields]
    if len(specs) > MAX_FIELDS_PER_OBJECT:
        raise BudgetExceeded(f"An object holds at most {MAX_FIELDS_PER_OBJECT} fields.")
    keys = [s.key for s in specs]
    if len(set(keys)) != len(keys):
        raise ObjectStoreError("Each field key of an object must be unique.")
    if sum(s.hot for s in specs) > MAX_HOT_PER_OBJECT:
        raise BudgetExceeded(f"An object holds at most {MAX_HOT_PER_OBJECT} hot fields{_TURN_COLD}")
    return specs


async def define_object(db: Any, actor: str, *, package_id: str, name: str,
                        label: str | None = None,
                        fields: Sequence[Mapping[str, Any]] = ()) -> StudioObject | None:
    """Define the object *name* of the package *package_id*, with its fields.

    Answers None when the bound org holds no Studio package of the id. An App
    Workshop app is not a package, so it answers None too. Raises
    :class:`ObjectNameTaken` when the package holds the name already, and
    :class:`BudgetExceeded` past a cap: 50 objects for each package, 200 for
    each org, 60 fields for each object, and the hot budget. Each field spec
    is checked by ``studio_fields.parse_field_spec``. A bare ``to`` passes on
    its shape: the manifest check (A2) knows the other objects.

    ⚠️ Only the sync calls it. It takes the declared level of each field as it
    is, and :func:`_plan_levels` checks the levels of the package (SHARE-2a).
    """
    who = _actor(actor)
    pid = _uuid(package_id, "package_id")
    clean = _check_name(name)
    clean_label = _check_label(label)
    specs = _check_fields(fields)
    await _lock_org(db)
    if (await db.execute(text(_PACKAGE_SQL), {"pid": pid})).first() is None:
        return None
    in_package, in_org = (await db.execute(text(_OBJECT_COUNTS_SQL), {"pid": pid})).one()
    if int(in_package) >= MAX_OBJECTS_PER_PACKAGE:
        raise BudgetExceeded(f"A package holds at most {MAX_OBJECTS_PER_PACKAGE} objects.")
    if int(in_org) >= MAX_OBJECTS_PER_ORG:
        # The delete of a package (A5c-1) frees the room, so the refusal names it.
        raise BudgetExceeded(f"An organization holds at most {MAX_OBJECTS_PER_ORG} objects, "
                             "so delete a package that you do not use, or ask its owner "
                             "to delete it.")
    hot = sum(s.hot for s in specs)
    if hot and await _org_hot(db) + hot > MAX_HOT_PER_ORG:
        raise BudgetExceeded(
            f"An organization holds at most {MAX_HOT_PER_ORG} hot fields{_TURN_COLD}")
    rows = [{"key": s.key, "type": s.type, "spec": s.stored_spec(), "hot": s.hot,
             "position": i} for i, s in enumerate(specs)]
    row = (await db.execute(text(_DEFINE_SQL), {
        "pid": pid, "name": clean, "label": clean_label, "actor": who,
        "fields": json.dumps(rows, ensure_ascii=False)})).first()
    if row is None:
        raise ObjectNameTaken("This package has an object with this name. Choose another name.")
    return _object(row, specs)


async def get_object(db: Any, object_id: str) -> StudioObject | None:
    """The object *object_id* of the bound org with its fields, or None."""
    oid = _uuid(object_id, "object_id")
    row = (await db.execute(text(_GET_OBJECT_SQL), {"oid": oid})).first()
    if row is None:
        return None
    return _object(row, await _fields(db, oid))


async def get_object_by_name(db: Any, name: str, *, package_id: str) -> StudioObject | None:
    """The object *name* of the package *package_id* with its fields, or None.

    A manifest names an object by its name (``object:<name>.<op>``), and the
    door (B2) reads the id here. The name is unique in a package, so the
    answer is one object or None. An object of another package never answers.
    """
    pid = _uuid(package_id, "package_id")
    clean = _check_name(name)
    row = (await db.execute(text(_OBJECT_BY_NAME_SQL), {"pid": pid, "name": clean})).first()
    if row is None:
        return None
    return _object(row, await _fields(db, str(row[0])))


async def add_field(db: Any, object_id: str, spec: Mapping[str, Any]) -> FieldSpec | None:
    """Add one field to the object *object_id*. Answers None when the bound org
    holds no object of the id.

    A new field holds no value in a record yet, so a hot field needs no
    backfill. A required field goes only on an object with no records, because
    each record would then break the rule. Raises :class:`FieldKeyTaken`,
    :class:`BudgetExceeded`, or a :class:`FieldError` for a bad spec.

    ⚠️ Only the sync calls it, after :func:`_plan_levels` checked the level of
    the new field against the package (SHARE-2a).
    """
    oid = _uuid(object_id, "object_id")
    field = parse_field_spec(spec)
    await _lock_org(db)
    if (await db.execute(text(_LOCK_OBJECT_SQL), {"oid": oid})).first() is None:
        return None
    fields = await _fields(db, oid)
    if field.key in {f.key for f in fields}:
        raise FieldKeyTaken("This object has a field with this key. Choose another key.")
    if field.fill is not None:
        # D22b-1, belt and braces: `_plan_fields` refuses it first (`FILL_ADDED`).
        raise ObjectStoreError("A field with fill comes only with a new object.")
    if len(fields) >= MAX_FIELDS_PER_OBJECT:
        raise BudgetExceeded(f"An object holds at most {MAX_FIELDS_PER_OBJECT} fields.")
    if field.required and (await db.execute(text(_HAS_RECORDS_SQL), {"oid": oid})).scalar_one():
        raise ObjectStoreError(
            "This object has records, so a new field cannot be required. Add it as optional.")
    if field.hot:
        _check_hot_room(sum(f.hot for f in fields), await _org_hot(db))
    await db.execute(text(_ADD_FIELD_SQL), {
        "oid": oid, "key": field.key, "type": field.type,
        "spec": json.dumps(field.stored_spec(), ensure_ascii=False), "hot": field.hot,
        "position": len(fields)})
    await db.execute(text(_TOUCH_OBJECT_SQL), {"oid": oid})
    return field


def _check_hot_room(object_hot: int, org_hot: int) -> None:
    if object_hot >= MAX_HOT_PER_OBJECT:
        raise BudgetExceeded(f"An object holds at most {MAX_HOT_PER_OBJECT} hot fields{_TURN_COLD}")
    if org_hot >= MAX_HOT_PER_ORG:
        raise BudgetExceeded(
            f"An organization holds at most {MAX_HOT_PER_ORG} hot fields{_TURN_COLD}")


async def _backfill(db: Any, oid: str, field: FieldSpec) -> int:
    """Write the hot rows of *field* for each record that holds a value. The
    object row is locked, so no record write runs during it."""
    after, written = _ZERO_UUID, 0
    while True:
        page = (await db.execute(text(_BACKFILL_READ_SQL), {
            "oid": oid, "key": field.key, "after": after, "page": BACKFILL_PAGE})).all()
        if not page:
            return written
        rows = []
        for rid, value in page:
            row = hot_value(field, json.loads(value))
            if row is not None:
                rows.append({"r": str(rid), "t": row["t"], "n": row["n"], "ts": row["ts"],
                             "b": row["b"]})
        if rows:
            await db.execute(text(_BACKFILL_WRITE_SQL), {
                "oid": oid, "key": field.key,
                "rows": json.dumps(rows, ensure_ascii=False, allow_nan=False)})
        written += len(rows)
        after = str(page[-1][0])


def _check_no_rule_reads(rules: Sequence[Rule], key: str) -> None:
    """A field that turns cold loses its hot rows, so a rule that reads them
    would pass each write with no check."""
    for rule in rules:
        if key in rule.hot_keys():
            raise ObjectStoreError(
                f"Field `{key}` must stay hot, because rule `{rule.name}` reads it. "
                "Remove the rule first.")


def _check_no_access_reads(grants: Sequence[Grant] | None, key: str) -> None:
    """C8a. A person field that a row rule reads stays hot: the rule reads its
    hot rows, so a cold field would read no record."""
    if key in access_reads(grants):
        raise ObjectStoreError(
            f"Field `{key}` must stay hot, because a row rule of `access` reads it. "
            "Change the access first.")


async def _package_rollups(db: Any, pid: str, *, strict: bool = False) -> list[tuple[str, str, Rule]]:
    """Each roll-up rule of the package *pid*, as ``(object id, object name, rule)``.
    The org lock is held. With *strict*, a stored roll-up that this code cannot
    read raises :class:`RollupError`, because its source is unknown and a write
    of the package could skip it. A rule must never pass because the store
    could not read it."""
    out: list[tuple[str, str, Rule]] = []
    rows = (await db.execute(text(_ROLLUP_OBJECTS_SQL), {"pid": pid, "probe": _ROLLUP_PROBE})).all()
    for row in rows:
        raw = _json(row[2])
        for item, rule in zip(raw, stored_rules(raw), strict=True):
            if rule.kind == ROLLUP:
                out.append((str(row[0]), str(row[1]), rule))
            elif strict and isinstance(item, Mapping) and item.get("kind") == ROLLUP:
                raise RollupError(
                    rule.name, str(row[1]), "declaration",
                    f"Object `{row[1]}` holds a roll-up that the store cannot read. "
                    "Declare the rules of the object again.")
    return out


async def _check_no_rollup_reads(db: Any, row: Any, key: str) -> None:
    """A field of a source that a roll-up of the package reads stays hot: its
    hot rows are what the roll-up sums, so a cold field would skip the sum."""
    for _, owner, rule in await _package_rollups(db, str(row[1])):
        if rule.source == str(row[2]) and key in rule.source_keys():
            raise ObjectStoreError(
                f"Field `{key}` must stay hot, because rule `{rule.name}` of object `{owner}` "
                "reads it. Remove the rule first.")


async def set_field_hot(db: Any, object_id: str, key: str, hot: bool) -> bool:
    """Turn the field *key* of the object *object_id* hot, or not hot.

    A field that turns hot gets its hot rows for the records that exist, in
    the caller's transaction. Raises :class:`BudgetExceeded` past the hot
    budget, or when the object holds more than
    :data:`~acb_common.studio_fields.MAX_HOT_BACKFILL` records. A field that
    turns cold loses its hot rows. A field that a rule reads stays hot, and
    the store raises :class:`ObjectStoreError`. Answers False when the bound
    org holds no such object or field.
    """
    oid = _uuid(object_id, "object_id")
    if type(hot) is not bool:
        raise ObjectStoreError("hot must be true or false")
    await _lock_org(db)
    row = (await db.execute(text(_LOCK_OBJECT_SQL), {"oid": oid})).first()
    if row is None:
        return False
    fields = await _fields(db, oid)
    current = next((f for f in fields if f.key == key), None)
    if current is None:
        return False
    if current.hot == hot:
        return True
    if not hot:
        _check_no_rule_reads(_object(row, fields).constraints, key)
        _check_no_access_reads(_object(row, fields).access, key)
        await _check_no_rollup_reads(db, row, key)
        await _check_no_lookup_reads(db, row, key)
        await db.execute(text(_SET_HOT_SQL), {"oid": oid, "key": key, "hot": False})
        await db.execute(text(_UNHOT_SQL), {"oid": oid, "key": key})
        return True
    # The hot rule only. The other rules of a spec bind a new spec, never a
    # stored one (see `studio_fields.stored_field`).
    check_can_be_hot(current)
    field = replace(current, hot=True)
    _check_hot_room(sum(f.hot for f in fields), await _org_hot(db))
    count = (await db.execute(text(_RECORD_COUNT_SQL), {
        "oid": oid, "cap": MAX_HOT_BACKFILL + 1})).scalar_one()
    if int(count) > MAX_HOT_BACKFILL:
        raise BudgetExceeded(
            f"This object holds more than {MAX_HOT_BACKFILL} records, so a field cannot turn hot.")
    await db.execute(text(_SET_HOT_SQL), {"oid": oid, "key": key, "hot": True})
    await _backfill(db, oid, field)
    await db.execute(text(_TOUCH_OBJECT_SQL), {"oid": oid})
    return True


async def set_field_options(db: Any, object_id: str, key: str,
                            options: Sequence[str]) -> bool:
    """Give the select field *key* of the object *object_id* a longer list of
    *options*, in any order (CRX-1a, the stages of a CRM module).

    Each stored option stays, so no record holds an option that is not in the
    list: a list that leaves one out raises :class:`OptionGone`. The order is
    for a reader only. No record and no hot row reads it. Each new option goes
    through ``studio_fields.parse_field_spec``, which raises
    :class:`~acb_common.studio_fields.FieldError`. Answers False when the bound
    org holds no such select field.

    The locks are those of :func:`set_field_hot`: the org, then the object row.
    ⚠️ A sync compares the options of a manifest with the stored ones
    (``field_changed``), so the caller changes the manifest in the same
    transaction. The one caller is ``packages_store.set_org_object_options``."""
    oid = _uuid(object_id, "object_id")
    await _lock_org(db)
    if (await db.execute(text(_LOCK_OBJECT_SQL), {"oid": oid})).first() is None:
        return False
    current = next((f for f in await _fields(db, oid) if f.key == key), None)
    # Only a select field holds options (``studio_fields._check_options``).
    if current is None or not current.options:
        return False
    wanted = tuple(str(o) for o in options)
    if set(current.options or ()) - set(wanted):
        raise OptionGone("An option of a stored field cannot go.")
    if wanted == current.options:
        return True
    changed = replace(current, options=wanted)
    parse_field_spec({**changed.stored_spec(), "key": key, "type": current.type,
                      "hot": current.hot})
    await _write_edit(db, oid, current, changed)
    return True


async def _write_edit(db: Any, oid: str, cur: FieldSpec, spec: FieldSpec) -> None:
    """The one writer of a change in place (STU-MCP S3h). It takes the label, the options and
    ``required`` of *spec*, and it keeps each other part of the stored field *cur*, the level
    too. The caller holds the lock of the object row."""
    kept = replace(cur, label=spec.label, options=spec.options, required=spec.required)
    await db.execute(text(_SET_SPEC_SQL), {
        "oid": oid, "key": cur.key, "spec": json.dumps(kept.stored_spec(), ensure_ascii=False)})
    await db.execute(text(_TOUCH_OBJECT_SQL), {"oid": oid})


async def edit_field(db: Any, object_id: str, spec: FieldSpec) -> bool:
    """STU-MCP S3h. Change the stored field ``spec.key`` of the object *object_id* in place.
    It rewrites no record. It compares again under the locks of :func:`set_field_hot`, and a
    change that is not one of :func:`safe_edit` raises :class:`ObjectStoreError`. Answers False
    when the bound org holds no such field. ⚠️ Only the sync calls it, with a checked spec."""
    oid = _uuid(object_id, "object_id")
    await _lock_org(db)
    if (await db.execute(text(_LOCK_OBJECT_SQL), {"oid": oid})).first() is None:
        return False
    current = next((f for f in await _fields(db, oid) if f.key == spec.key), None)
    if current is None:
        return False
    if not _changed_attrs(current, spec):
        return True
    if not safe_edit(current, spec):
        raise ObjectStoreError("This change of a published field needs a migration.")
    await _write_edit(db, oid, current, spec)
    return True


_LOWERED = ("Field `{key}` of `{name}` is {old}, and `{name}` holds records or change history. "
            "Its level cannot go down. Remove `sensitivity` to keep it.")


async def set_field_level(db: Any, object_id: str, key: str, level: str) -> bool:
    """SHARE-2a. Store the *level* of the field *key* of the object *object_id*.
    ⚠️ Only the sync calls it, after :func:`_plan_levels` checked the
    package. A raise always passes. A lower level raises :class:`ObjectStoreError`
    while the object holds a record or change history. The locks are those of
    :func:`set_field_hot`. Answers False when the bound org holds no such field.

    BRAIN-10a: a level above normal deletes the vectors of the field, with the flag of
    the search on or off. ⚠️ The delete comes AFTER the update. The update waits for
    each open :func:`write_record_vector` of the field, and the delete then sees its row."""
    oid = _uuid(object_id, "object_id")
    await _lock_org(db)
    row = (await db.execute(text(_LOCK_OBJECT_SQL), {"oid": oid})).first()
    current = next((f for f in await _fields(db, oid) if f.key == key), None)
    if row is None or current is None:
        return False
    if rank(level) < rank(current.level) and (
            await db.execute(text(_HOLDS_VALUES_SQL), {"oid": oid})).scalar_one():
        raise ObjectStoreError(_LOWERED.format(key=key, name=row[2], old=current.level))
    if level != current.level:
        spec = replace(current, sensitivity=level).stored_spec()
        await db.execute(text(_SET_SPEC_SQL), {
            "oid": oid, "key": key, "spec": json.dumps(spec, ensure_ascii=False)})
        await db.execute(text(_TOUCH_OBJECT_SQL), {"oid": oid})
    if level != NORMAL:
        await db.execute(text(_DROP_VECTORS_SQL), {"oid": oid, "key": key})
    return True


#: BRAIN-10a. The numbers of one vector, as the column ``studio_record_vectors.embedding``.
VECTOR_DIMS = 1536
_DROP_VECTORS_SQL = (
    f"DELETE FROM studio_record_vectors WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid) AND field_key = :key"
)
#: The field row, while its level is normal. A level that this code does not know is not
#: ``normal``, so it closes the field, as ``studio_fields.stored_level`` does. After a wait
#: for a raise, Postgres tests the WHERE again on the new row.
_SHARE_NORMAL_FIELD_SQL = (
    f"SELECT 1 FROM studio_object_fields WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid) AND key = :key "
    f"AND COALESCE(spec ->> 'sensitivity', '{NORMAL}') = '{NORMAL}' FOR SHARE"
)
#: The org row, first. The insert takes this lock for its foreign key. An org purge locks the
#: org and then its fields, so a write with the field first would close a circle with it.
_SHARE_ORG_SQL = f"SELECT 1 FROM organization WHERE id = {_BOUND_ORG} FOR KEY SHARE"
#: SKIP LOCKED: this write holds the field row, so it never waits for a record that a delete
#: holds. ⚠️ An edit takes a weaker lock, so an open edit stops nothing here: this statement
#: reads the committed text, and the edit commits its new text after it.
_PUT_VECTOR_SQL = (
    "INSERT INTO studio_record_vectors "
    "(object_id, record_id, field_key, content_md5, embedding, embedded_at) "
    "SELECT r.object_id, r.id, CAST(:key AS text), CAST(:md5 AS text), "
    "CAST(:vec AS vector), now() FROM studio_records r "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.object_id = CAST(:oid AS uuid) "
    "AND r.id = CAST(:rid AS uuid) "
    "AND md5(r.data ->> CAST(:key AS text)) = CAST(:md5 AS text) FOR KEY SHARE SKIP LOCKED "
    "ON CONFLICT (organization_id, object_id, record_id, field_key) DO UPDATE SET "
    "content_md5 = EXCLUDED.content_md5, embedding = EXCLUDED.embedding, "
    "embedded_at = EXCLUDED.embedded_at, failures = 0, failed_at = NULL RETURNING 1"
)


async def write_record_vector(db: Any, *, object_id: str, record_id: str, key: str,
                              content_md5: str, embedding: Sequence[float]) -> bool:
    """BRAIN-10a. Store the finished vector *embedding* of the field *key* of one record.
    It is the one writer of a vector. It makes no embed call and reads no flag.

    *content_md5* is ``md5(data ->> key)`` of the text that the caller read before the embed.
    Answers False, and writes nothing, when the field is gone or has a level above normal,
    or when the record is gone, goes now, or holds another text. The next sweep tries again.

    ⚠️ **True does not mean current.** An edit that is open during this write commits its text
    after it. A later edit does the same. Only a compare of ``content_md5`` with the md5 of
    the text of now shows a stale vector, so each reader makes it.

    ⚠️ **The locks, in the order of an org purge.** The org row ``FOR KEY SHARE``, which waits
    for a delete of the org only. Then the field row ``FOR SHARE``, so a raise of the level
    waits for this transaction, or this write sees the raise. Each of the two waits has the
    bound of the org lock, and past it :class:`StoreBusy` ends the caller's transaction. Then
    the record ``FOR KEY SHARE``, with no wait. So this write waits for a field only while it
    holds the org row, and a purge of the org locks that row before the field. No publish,
    migration, record write or purge can deadlock with it. That holds for ONE vector in one
    transaction, with no lock before it: commit after each call."""
    oid, rid = _uuid(object_id, "object_id"), _uuid(record_id, "record_id")
    vec = [float(x) for x in embedding]
    if len(vec) != VECTOR_DIMS or not all(map(math.isfinite, vec)) or not any(vec):
        raise ObjectStoreError(f"A vector is {VECTOR_DIMS} finite numbers, and not all are 0.")
    if not await _hold_normal_field(db, oid, key):
        return False
    return (await db.execute(text(_PUT_VECTOR_SQL), {
        "oid": oid, "rid": rid, "key": key, "md5": content_md5,
        "vec": json.dumps(vec)})).first() is not None


async def _hold_normal_field(db: Any, oid: str, key: str) -> bool:
    """The first two locks of each writer of a row of a vector: the org, and then the field, while
    its level is normal. The order and the bound are in :func:`write_record_vector`."""
    async with bounded_wait(db, ORG_LOCK_WAIT_MS):
        if (await db.execute(text(_SHARE_ORG_SQL))).first() is None:
            return False
        return (await db.execute(text(_SHARE_NORMAL_FIELD_SQL),
                                 {"oid": oid, "key": key})).first() is not None


#: BRAIN-10b. One failure of one text. The count starts again at 1 for a new text. A vector of
#: the same text stays, because it is right.
_FAIL_VECTOR_SQL = (
    "INSERT INTO studio_record_vectors AS v "
    "(object_id, record_id, field_key, content_md5, failures, failed_at) "
    "SELECT r.object_id, r.id, CAST(:key AS text), CAST(:md5 AS text), 1, now() "
    f"FROM studio_records r WHERE r.organization_id = {_BOUND_ORG} "
    "AND r.object_id = CAST(:oid AS uuid) AND r.id = CAST(:rid AS uuid) "
    "AND md5(r.data ->> CAST(:key AS text)) = CAST(:md5 AS text) FOR KEY SHARE SKIP LOCKED "
    "ON CONFLICT (organization_id, object_id, record_id, field_key) DO UPDATE SET "
    "failures = CASE WHEN v.content_md5 = EXCLUDED.content_md5 "
    "THEN LEAST(v.failures + 1, 1000) ELSE 1 END, "
    "content_md5 = EXCLUDED.content_md5, embedding = NULL, embedded_at = NULL, failed_at = now() "
    "WHERE v.embedding IS NULL OR v.content_md5 <> EXCLUDED.content_md5 RETURNING 1"
)


async def write_vector_failure(db: Any, *, object_id: str, record_id: str, key: str,
                               content_md5: str) -> bool:
    """BRAIN-10b. Count one failure of the embed of one text, in a row with no vector. The locks,
    their order, the bound, the answer and the rule of one call in one transaction are those of
    :func:`write_record_vector`."""
    oid, rid = _uuid(object_id, "object_id"), _uuid(record_id, "record_id")
    if not await _hold_normal_field(db, oid, key):
        return False
    return (await db.execute(text(_FAIL_VECTOR_SQL), {
        "oid": oid, "rid": rid, "key": key, "md5": content_md5})).first() is not None


# --- the reads and the deletes of the sweep of the vectors (BRAIN-10b) -------

#: The characters of one text that go to the vendor.
VECTOR_TEXT_CHARS = 2000
#: The failures of one text that park it, and the days that it then waits.
VECTOR_FAILURES, VECTOR_PARK_DAYS = 3, 7
#: Each character that ``str.strip`` takes. A text of these only goes to no vendor, because the
#: vendor refuses the whole request for one empty text.
_BLANKS = "".join(chr(c) for c in range(0x3001) if chr(c).isspace())
#: A field that may go to the vendor: one text, at the level ``normal``. An unknown level is closed.
_VECTOR_FIELD = (
    f"COALESCE(f.spec ->> 'sensitivity', '{NORMAL}') = '{NORMAL}' "
    "AND COALESCE(f.spec ->> 'many', 'false') = 'false' "
    f"AND f.type IN ({', '.join(repr(t) for t in sorted(SEARCH_FIELD_TYPES))})"
)
_VECTOR_FIELDS_SQL = (
    "SELECT o.package_id::text, o.name, o.id::text, f.key FROM studio_objects o "
    "JOIN studio_object_fields f ON f.organization_id = o.organization_id AND f.object_id = o.id "
    f"WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.package_id IN (SELECT CAST(i AS uuid) FROM unnest(CAST(:pids AS text[])) AS i) "
    f"AND {_VECTOR_FIELD}"
)
#: SKIP LOCKED: a delete of the sweep waits for nothing, so it closes no circle of locks.
_DROP_OTHER_VECTORS_SQL = (
    "WITH gone AS (SELECT v.ctid AS at FROM studio_record_vectors v "
    f"WHERE v.organization_id = {_BOUND_ORG} AND NOT EXISTS ("
    "SELECT 1 FROM unnest(CAST(:oids AS text[]), CAST(:keys AS text[])) AS k(oid, key) "
    "WHERE CAST(k.oid AS uuid) = v.object_id AND k.key = v.field_key) "
    "LIMIT :n FOR UPDATE SKIP LOCKED) "
    "DELETE FROM studio_record_vectors v USING gone "
    f"WHERE v.ctid = gone.at AND v.organization_id = {_BOUND_ORG}"
)
_VECTOR_ORDER = "v.object_id, v.record_id, v.field_key"
_VECTOR_AFTER = (
    f"v.organization_id = {_BOUND_ORG} AND (CAST(:oid AS uuid) IS NULL OR ({_VECTOR_ORDER}) > "
    "(CAST(:oid AS uuid), CAST(:rid AS uuid), CAST(:key AS text)))"
)
#: The last row of the next page of vectors. No row means that the page ends the table.
_VECTOR_PAGE_SQL = (
    f"SELECT v.object_id::text, v.record_id::text, v.field_key FROM studio_record_vectors v "
    f"WHERE {_VECTOR_AFTER} ORDER BY {_VECTOR_ORDER} OFFSET :skip LIMIT 1"
)
def _text_of(oid: str, rid: str, key: str) -> str:
    """The text of ONE record, found by its full key. ⚠️ Each statement of the sweep opens a text
    here only. The LIMIT keeps this a lookup for each row that the caller gives. With a plain join
    the planner can read each record of the org and open its text first."""
    return (f"LATERAL (SELECT r.data ->> {key} AS words FROM studio_records r "
            f"WHERE r.organization_id = {_BOUND_ORG} AND r.object_id = {oid} AND r.id = {rid} "
            "LIMIT 1) AS t")


#: IS DISTINCT FROM: a text that is gone gives NULL, and its row must go too.
_DROP_STALE_VECTORS_SQL = (
    "WITH gone AS (SELECT v.ctid AS at FROM studio_record_vectors v "
    f"CROSS JOIN {_text_of('v.object_id', 'v.record_id', 'v.field_key')} "
    f"WHERE {_VECTOR_AFTER} AND (CAST(:to_oid AS uuid) IS NULL OR ({_VECTOR_ORDER}) <= "
    "(CAST(:to_oid AS uuid), CAST(:to_rid AS uuid), CAST(:to_key AS text))) "
    "AND v.content_md5 IS DISTINCT FROM md5(t.words) "
    "FOR UPDATE OF v SKIP LOCKED) "
    "DELETE FROM studio_record_vectors v USING gone "
    f"WHERE v.ctid = gone.at AND v.organization_id = {_BOUND_ORG}"
)
_VECTOR_COUNT_SQL = (
    f"SELECT count(*) FROM studio_record_vectors WHERE organization_id = {_BOUND_ORG}")
#: The count and the last record of the next page of one object. It opens no text.
_RECORD_PAGE_SQL = (
    "SELECT count(*), max(CAST(p.id AS text) COLLATE \"C\") FROM ("
    f"SELECT r.id FROM studio_records r WHERE r.organization_id = {_BOUND_ORG} "
    "AND r.object_id = CAST(:oid AS uuid) "
    "AND (CAST(:after AS uuid) IS NULL OR r.id > CAST(:after AS uuid)) "
    "ORDER BY r.id LIMIT :page) AS p"
)
#: The texts of one page of records that need a vector. ``miss`` reads no text, so a page with
#: nothing to do opens no large value. It is in order, so the LIMIT opens no text past the last. Each
#: vector is a lookup too: with old statistics a join compared each record with each vector.
_WAITING_TEXTS_SQL = (
    "WITH miss AS MATERIALIZED (SELECT r.id, f.key FROM studio_records r "
    "JOIN studio_object_fields f ON f.organization_id = r.organization_id "
    f"AND f.object_id = r.object_id AND f.key = ANY(CAST(:keys AS text[])) AND {_VECTOR_FIELD} "
    "LEFT JOIN LATERAL (SELECT v.record_id, v.embedding, v.failures, v.failed_at "
    f"FROM studio_record_vectors v WHERE v.organization_id = {_BOUND_ORG} "
    "AND v.object_id = r.object_id AND v.record_id = r.id AND v.field_key = f.key LIMIT 1) AS v ON true "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.object_id = CAST(:oid AS uuid) "
    "AND (CAST(:after AS uuid) IS NULL OR r.id > CAST(:after AS uuid)) "
    "AND (CAST(:upto AS uuid) IS NULL OR r.id <= CAST(:upto AS uuid)) "
    "AND (v.record_id IS NULL OR (v.embedding IS NULL AND (v.failures < :max_failures "
    "OR v.failed_at < now() - make_interval(days => :park_days))))) "
    "SELECT m.id::text, m.key FROM (SELECT id, key FROM miss ORDER BY id, key) AS m "
    f"CROSS JOIN {_text_of('CAST(:oid AS uuid)', 'm.id', 'm.key')} "
    "WHERE btrim(t.words, :blanks) <> '' ORDER BY m.id, m.key LIMIT :n"
)
#: The texts themselves, with the level, the version, the state and the owner of the app of now,
#: all in one statement. ``ok`` reads no record.
_READ_TEXTS_SQL = (
    "WITH ok AS MATERIALIZED (SELECT f.object_id, w.rid, f.key "
    "FROM unnest(CAST(:oids AS uuid[]), CAST(:rids AS uuid[]), CAST(:keys AS text[]), "
    "CAST(:versions AS int[])) AS w(oid, rid, key, version) "
    f"JOIN studio_object_fields f ON f.organization_id = {_BOUND_ORG} "
    f"AND f.object_id = w.oid AND f.key = w.key AND {_VECTOR_FIELD} "
    "JOIN studio_objects o ON o.organization_id = f.organization_id AND o.id = f.object_id "
    "JOIN apps a ON a.organization_id = o.organization_id AND a.id = o.package_id "
    "AND a.live_version = w.version AND a.owner_email = :owner "
    "AND a.status <> 'archived' AND a.paused_at IS NULL) "
    "SELECT ok.object_id::text, ok.rid::text, ok.key, md5(t.words), "
    "left(btrim(t.words, :blanks), :chars) "
    f"FROM ok CROSS JOIN {_text_of('ok.object_id', 'ok.rid', 'ok.key')} "
    "WHERE btrim(t.words, :blanks) <> ''"
)


@dataclass(frozen=True)
class VectorText:
    """BRAIN-10b. One text of one record that needs a vector. :func:`waiting_texts` gives it with
    no text, and :func:`read_vector_texts` gives the text and its md5."""

    object_id: str
    record_id: str
    key: str
    version: int
    content_md5: str = ""
    text: str = dc_field(default="", repr=False)


#: The time of one read of the sweep, and of one delete. A delete holds its rows this long at most.
#: The record delete of a member waits for them in its cascade, and it holds the org lock then. So
#: this is less than :data:`ORG_LOCK_WAIT_MS`, and no other member gets :class:`StoreBusy` for it.
VECTOR_READ_MS, VECTOR_DELETE_MS = 5_000, 800


@asynccontextmanager
async def vector_limit(db: Any, ms: int) -> AsyncIterator[None]:
    """BRAIN-10b. Give each statement of the sweep in this block *ms* (:func:`_time_limit`). A
    statement that is late raises ``QueryError(query_timeout)``."""
    async with _time_limit(db, _deadline(ms), "The sweep took too long.") as timed:
        await timed.arm()
        yield


async def vector_fields(db: Any, package_ids: Sequence[str]) -> dict[tuple[str, str, str], str]:
    """The id of the object of each ``(package id, object name, field key)`` that may go to the
    vendor by the STORED type and level. The caller keeps the keys that the live version names."""
    if not package_ids:
        return {}
    rows = (await db.execute(text(_VECTOR_FIELDS_SQL), {"pids": list(package_ids)})).all()
    return {(str(p), str(n), str(k)): str(o) for p, n, o, k in rows}


async def drop_other_vectors(db: Any, keep: Iterable[tuple[str, str]], *, limit: int) -> int:
    """Delete at most *limit* vectors of a field that *keep* does not name, as ``(object id,
    key)``. An empty *keep* takes each vector of the org. It reads no record and no text."""
    pairs = list(keep)
    return int((await db.execute(text(_DROP_OTHER_VECTORS_SQL), {
        "oids": [o for o, _ in pairs], "keys": [k for _, k in pairs], "n": limit})).rowcount or 0)


async def drop_stale_vectors(db: Any, after: tuple[str, str, str] | None, *,
                             page: int) -> tuple[int, tuple[str, str, str] | None]:
    """Compare the md5 of the next *page* of rows after *after* with the text of now, and delete
    each row of another text, or of a text that is gone. Answers the count, and the row where the
    next call starts, or None at the end. A paused app is no exception. It makes no vendor call."""
    start = dict(zip(("oid", "rid", "key"), after or (None,) * 3, strict=True))
    last = (await db.execute(text(_VECTOR_PAGE_SQL), {**start, "skip": page - 1})).first()
    upto = None if last is None else (str(last[0]), str(last[1]), str(last[2]))
    gone = await db.execute(text(_DROP_STALE_VECTORS_SQL), {
        **start, **dict(zip(("to_oid", "to_rid", "to_key"), upto or (None,) * 3, strict=True))})
    return int(gone.rowcount or 0), upto


async def count_vectors(db: Any) -> int:
    """The rows of vectors of the bound org, with the ones of a failure."""
    return int((await db.execute(text(_VECTOR_COUNT_SQL))).scalar_one())


async def waiting_texts(db: Any, object_id: str, keys: Sequence[str], version: int,
                        after: str | None, *, page: int, limit: int
                        ) -> tuple[list[VectorText], str | None, int]:
    """At most *limit* texts with no vector among the next *page* records after *after*, the record
    where the next call starts, or None at the end of the object, and the count of the records that
    the call read. A parked text is left out. ⚠️ It reads as the system, with no viewer, and it gives no text."""
    oid = _uuid(object_id, "object_id")
    binds: dict[str, Any] = {"oid": oid, "after": after}
    count, last_id = (await db.execute(text(_RECORD_PAGE_SQL), {**binds, "page": page})).one()
    upto = str(last_id) if count == page else None
    rows = (await db.execute(text(_WAITING_TEXTS_SQL), {
        **binds, "upto": upto, "keys": list(keys), "blanks": _BLANKS, "n": limit,
        "max_failures": VECTOR_FAILURES, "park_days": VECTOR_PARK_DAYS})).all()
    found = [VectorText(oid, str(r[0]), str(r[1]), version) for r in rows]
    if len(found) < limit:
        return found, upto, count
    # The page holds more. The last record can have one more key, so start at it again.
    last = found[-1].record_id
    return found, next((f.record_id for f in reversed(found) if f.record_id != last), last), count


async def read_vector_texts(db: Any, wanted: Sequence[VectorText], *, owner: str) -> list[VectorText]:
    """The texts of *wanted* that may go to the vendor NOW, cut to :data:`VECTOR_TEXT_CHARS`, each
    with the md5 of its whole text. ⚠️ Call it right before the embed, and close the session first.
    The level is in the same statement as the text. A field that has a level, an app that is
    paused, archived or has another live version or owner, and a text that is gone give nothing.
    ⚠️ It reads as the system, with no viewer. No member may see its answer."""
    rows = (await db.execute(text(_READ_TEXTS_SQL), {
        "oids": [w.object_id for w in wanted], "rids": [w.record_id for w in wanted],
        "keys": [w.key for w in wanted], "versions": [w.version for w in wanted],
        "owner": owner, "blanks": _BLANKS, "chars": VECTOR_TEXT_CHARS})).all()
    versions = {(w.object_id, w.record_id, w.key): w.version for w in wanted}
    return [VectorText(str(o), str(r), str(k), versions[str(o), str(r), str(k)], str(md5), str(t))
            for o, r, k, md5, t in rows]


async def drop_object(db: Any, object_id: str) -> bool:
    """Delete the object *object_id*, with its fields, records and hot rows (by
    cascade). Answers False when the bound org holds no object of the id.

    OPM-1a: an append-only object that holds a record raises
    :class:`AppendOnly` and deletes nothing. The cascade of the drop would pass
    the trigger (``pg_trigger_depth() > 1``), so this check is the guard."""
    oid = _uuid(object_id, "object_id")
    await _lock_org(db)
    guard = (await db.execute(text(_DROP_GUARD_SQL), {"oid": oid})).first()
    if guard is None:
        return False
    if bool(guard[0]) and bool(guard[1]):
        raise AppendOnly("This object is append-only and holds records, so it cannot go. "
                         "Delete its package to remove them.")
    return (await db.execute(text(_DROP_OBJECT_SQL), {"oid": oid})).first() is not None


def _formula_key(rule: Rule) -> str:
    """What makes a stored result stale: the target, the expression, and the
    scale, rounding and currency. The name and the message do not, so a rename
    or a new message passes. Key order does not matter."""
    stored = rule.stored()
    kept = {k: stored.get(k) for k in ("target", "expr", "scale", "rounding", "currency")}
    return json.dumps(kept, sort_keys=True, ensure_ascii=False)


def _rollup_key(rule: Rule) -> str:
    """What makes a stored roll-up stale: the target, the source, the relation,
    the aggregate, the read field, the filter and the currency. The name and the
    message do not. Key order does not matter."""
    stored = rule.stored()
    kept = {k: stored.get(k) for k in (
        "target", "source", "via", "agg", "field", "where", "currency")}
    return json.dumps(kept, sort_keys=True, ensure_ascii=False)


def _computed_key(rule: Rule) -> str:
    if rule.kind == LOOKUP:
        return _lookup_key(rule)  # C19
    return _formula_key(rule) if rule.kind == FORMULA else _rollup_key(rule)


def _fresh_computed(old: Sequence[Rule], new: Sequence[Rule]) -> list[Rule]:
    """The formulas, the roll-ups and the lookups of *new* that *old* does not hold as they are."""
    kinds = (FORMULA, ROLLUP, LOOKUP)
    kept = {(r.kind, _computed_key(r)) for r in old if r.kind in kinds}
    return [r for r in new if r.kind in kinds and (r.kind, _computed_key(r)) not in kept]


async def _check_formulas_first(db: Any, oid: str, old: Sequence[Rule],
                                new: Sequence[Rule]) -> None:
    """A new or changed formula or roll-up needs an object with no record (C7a,
    C7b). There is no backfill, and a stored result that the rule did not
    compute is worse than a refusal. A rule that stays as it is, and a removed
    one, pass: a removed rule leaves its stored values as plain values."""
    fresh = _fresh_computed(old, new)
    if fresh and (await db.execute(text(_HAS_RECORDS_SQL), {"oid": oid})).scalar_one():
        raise ConstraintError(
            fresh[0].name, f"Rule `{fresh[0].name}`: declare before the first record. This "
            "object holds records, so a new or changed formula, roll-up or lookup would leave "
            "their results stale.")


async def _rollup_sources(db: Any, pid: str, rules: Sequence[Rule]) -> dict[str, RollupSource]:
    """The objects of the package that the roll-ups of *rules* name, with their
    fields and rules. A name that the package does not hold is left out, and
    the check then refuses the rule. The org lock is held."""
    out: dict[str, RollupSource] = {}
    for name in sorted({str(r.source) for r in rules if r.kind in (ROLLUP, LOOKUP)}):
        row = (await db.execute(text(_OBJECT_BY_NAME_SQL), {"pid": pid, "name": name})).first()
        if row is not None:
            out[name] = RollupSource(
                name, tuple(await _fields(db, str(row[0]))), stored_rules(_json(row[7])))
    return out


async def set_constraints(db: Any, object_id: str, constraints: Any, *,
                          package_id: str) -> StudioObject | None:
    """Replace the rules of the object *object_id* of the package *package_id*.
    Answers None when the bound org holds no such object in that package.

    ``studio_rules.parse_rules`` checks the shape before any statement, and
    ``studio_rules.check_rules_fit`` checks the rules against the fields. Each
    raises :class:`~acb_common.studio_rules.ConstraintError`. This function
    never turns a field hot. The org lock comes first, then the object row.
    ⚠️ A declaration does not check old data. A rule binds each later write.
    """
    oid = _uuid(object_id, "object_id")
    pid = _uuid(package_id, "package_id")
    rules = parse_rules(constraints)
    await _lock_org(db)
    binds = {"oid": oid, "pid": pid}
    locked = (await db.execute(text(_LOCK_PACKAGE_OBJECT_SQL), binds)).first()
    if locked is None:
        return None
    fields = await _fields(db, oid)
    name = str(locked[2])
    sources = await _rollup_sources(db, pid, rules)
    check_rules_fit(rules, fields, object_name=name, sources=sources)
    # SHARE-2a: each target holds the level of its inputs already. The access is
    # out of this check, because the sync writes it last.
    own = LevelObject(name, [replace(f, sensitivity=f.level) for f in fields], rules, ())
    around = [LevelObject(s.name, s.fields, s.rules, ()) for s in sources.values()]
    for problem in level_problems([own, *around]):
        if problem.object == name:
            raise ConstraintError(problem.rule, problem.message)
    readers = [(owner, rule) for _, owner, rule in await _package_rollups(db, pid)
               if rule.source == name]
    # C19: the lookups of other objects that read this one, as the roll-ups.
    readers += [(owner, rule) for owner, rule in await _package_lookups(db, pid)
                if rule.source == name]
    check_rollup_inputs(name, rules, readers)
    await _check_formulas_first(db, oid, stored_rules(_json(locked[7])), rules)
    row = (await db.execute(text(_SET_RULES_SQL), {
        **binds, "rules": json.dumps([r.stored() for r in rules], ensure_ascii=False)})).one()
    return _object(row, fields)


def _access_json(grants: Sequence[Grant] | None) -> str | None:
    """The grants as the store keeps them, or None for an open object."""
    if grants is None:
        return None
    return json.dumps([g.stored() for g in grants], ensure_ascii=False)


async def _write_access(db: Any, oid: str, pid: str, grants: Sequence[Grant] | None) -> Any:
    return (await db.execute(text(_SET_ACCESS_SQL), {
        "oid": oid, "pid": pid, "access": _access_json(grants)})).one()


async def set_access(db: Any, object_id: str, access: Any, *,
                     package_id: str) -> StudioObject | None:
    """C8a. Replace the grants of the object *object_id* of the package
    *package_id*. None makes the object open. Answers None when the bound org
    holds no such object in that package.

    ``studio_access.parse_access`` checks the shape before any statement, and
    ``check_access_fit`` checks the grants against the fields: a ``where``
    names a hot person field, and ``hide`` names fields of the object. Each
    raises :class:`~acb_common.studio_access.AccessError`. The roles are not
    checked here, because A2 checked them at the publish. The org lock comes
    first, then the object row, as :func:`set_constraints` does.
    """
    oid = _uuid(object_id, "object_id")
    pid = _uuid(package_id, "package_id")
    grants = parse_access(access)
    await _lock_org(db)
    locked = (await db.execute(text(_LOCK_PACKAGE_OBJECT_SQL), {"oid": oid, "pid": pid})).first()
    if locked is None:
        return None
    fields = await _fields(db, oid)
    # Fix round 4 (rule 19): the field that links each line of this object to
    # its record. A grant cannot hide it.
    lines = (await db.execute(text(_LINES_SQL), {"pid": pid})).all()
    vias = {str(r[3]) for r in lines if r[4] is not None and str(r[4]) == oid}
    check_access_fit(grants, fields, vias)
    name = str(locked[2])
    for problem in level_problems([LevelObject(name, fields, (), grants)],
                                  {(name, via) for via in vias}):
        raise AccessError("", problem.message)  # SHARE-2a
    return _object(await _write_access(db, oid, pid, grants), fields)


# --- the sync of a manifest (STU-A5) ----------------------------------------

#: The kinds of a sync problem.
OBJECT_REMOVED = "object_removed"
FIELD_REMOVED = "field_removed"
FIELD_CHANGED = "field_changed"
REQUIRED_OVER_RECORDS = "required_over_records"
RULES_REFUSED = "rules_refused"
FIELD_REFUSED = "field_refused"
STORE_REFUSED = "store_refused"
#: C8a. The access of an object that the store refuses.
ACCESS_REFUSED = "access_refused"
#: OPM-1a. An object option that a sync cannot change: append_only turned off.
OPTION_CHANGED = "option_changed"
#: D22b-1. A new field with ``fill`` on an object that the rows hold already.
FILL_ADDED = "fill_added"
#: SHARE-2a. The level of a field, or a new ``reveal`` with the flag off.
SENSITIVITY_REFUSED = "sensitivity_refused"

#: The parts of a field that a sync cannot change. ``hot`` is not one of them.
_FIELD_ATTRS = (
    "type", "many", "options", "to", "required", "label", "lines", "min", "max", "units", "format",
    "normal", "critical", "conversions", "system", "fill")


#: D22b-1. The one text of a filled field that a sync adds to a stored object.
_FILL_ADDED_TEXT = ("Field `{key}` of `{name}` is new and has `fill`, but `{name}` is "
                    "published already. A notes object must be new. Make a new object.")


#: C15a. The parts of an autonumber field that a sync cannot change, each read
#: as the store reads it (a default for a part that the manifest leaves out).
_AUTONUMBER_ATTRS = (
    ("prefix", lambda f: f.prefix or ""),
    ("pad", autonumber_pad),
    ("reset", autonumber_reset),
)


@dataclass(frozen=True)
class SyncProblem:
    """One reason that a manifest does not fit the stored objects. ``message``
    is one sentence. It names the object, the field or the rule, and no value."""

    kind: str
    object: str
    field: str | None = None
    rule: str | None = None
    message: str = ""
    #: OPM-1b. True when the store refused at a cap (:class:`BudgetExceeded`).
    #: The message names the cap. A retry does not help, so a caller says so.
    budget: bool = False


class ObjectsOutOfSync(ObjectStoreError):
    """The manifest does not fit the stored objects. The sync wrote nothing.
    ``problems`` lists each reason."""

    def __init__(self, problems: Sequence[SyncProblem]) -> None:
        super().__init__("The objects of the manifest do not fit the stored objects.")
        self.problems: list[SyncProblem] = list(problems)


@dataclass(frozen=True)
class SyncResult:
    """What a sync wrote. All four are empty when the rows already matched."""

    objects_created: tuple[str, ...] = ()
    fields_added: tuple[tuple[str, str], ...] = ()
    hot_changed: tuple[tuple[str, str, bool], ...] = ()
    rules_set: tuple[str, ...] = ()
    #: C8a. The objects whose grants changed.
    access_set: tuple[str, ...] = ()
    #: OPM-1a. The objects whose options (``append_only``, ``writer``) changed.
    options_set: tuple[str, ...] = ()
    #: SHARE-2a. The fields whose stored level changed: the object, the key and the level.
    levels_set: tuple[tuple[str, str, str], ...] = ()
    #: SHARE-2c-2. What the publish opens: each new right to a sensitive field (the object, the role and
    #: the key, ``studio_sensitivity.opened``), and each level that went down (the object, the key, the old
    #: and the new level).
    revealed: tuple[tuple[str, str, str], ...] = ()
    lowered: tuple[tuple[str, str, str, str], ...] = ()
    #: Task 6886. Each sensitive field that a role now reads in the AI chat too: the object, the role and the
    #: key (``studio_sensitivity.chat_opened``).
    chat_readers: tuple[tuple[str, str, str], ...] = ()
    #: STU-MCP S3h. Each part of a stored field that changed in place: the object, the key and
    #: the part (``label``, ``options`` or ``required``).
    fields_edited: tuple[tuple[str, str, str], ...] = ()

    @property
    def changed(self) -> bool:
        return bool(self.objects_created or self.fields_added or self.hot_changed or self.rules_set
                    or self.access_set or self.options_set or self.levels_set
                    or self.fields_edited)


@dataclass
class _Item:
    """One object of the manifest, checked, with what the sync does for it."""

    name: str
    label: str | None
    raw_fields: list[Mapping[str, Any]]
    fields: list[FieldSpec]
    raw_rules: Any
    rules: tuple[Rule, ...]
    row: StudioObject | None = None
    add: list[Mapping[str, Any]] = dc_field(default_factory=list)
    heat: list[tuple[str, bool]] = dc_field(default_factory=list)
    #: STU-MCP S3h. Each stored field that changes in place, with the parts that change.
    edit: list[tuple[FieldSpec, list[str]]] = dc_field(default_factory=list)
    set_rules: bool = False
    #: BRAIN-10a. The fields of ``search`` that the search by meaning may read, or None.
    semantic: tuple[str, ...] | None = None
    #: C8a. The grants of the manifest, or None for an open object.
    access: tuple[Grant, ...] | None = None
    set_access: bool = False
    #: OPM-1a. The two object options of the manifest.
    append_only: bool = False
    writer: str | None = None
    set_options: bool = False
    #: SHARE-2a. The fields whose stored level the sync writes, with the level.
    levels: list[tuple[str, str]] = dc_field(default_factory=list)
    #: SHARE-2c-2. The new pairs of a role and a key, and the key, the old and the new level of a lower one.
    revealed: list[tuple[str, str]] = dc_field(default_factory=list)
    lowered: list[tuple[str, str, str]] = dc_field(default_factory=list)
    #: Task 6886. The new pairs of a role and a key of the AI chat.
    chat: list[tuple[str, str]] = dc_field(default_factory=list)


async def list_objects(db: Any, package_id: str) -> list[StudioObject]:
    """The objects of the package *package_id* in the bound org, with their
    fields and rules, in the order of their creation. It checks no owner:
    the caller reads the package as its member first. Two statements."""
    pid = _uuid(package_id, "package_id")
    rows = (await db.execute(text(_LIST_OBJECTS_SQL), {"pid": pid})).all()
    if not rows:
        return []
    return await _with_fields(rows, (await db.execute(text(_LIST_FIELDS_SQL), {"pid": pid})).all())


async def list_objects_of(db: Any, package_ids: Collection[str]) -> dict[str, list[StudioObject]]:
    """:func:`list_objects` of each package of *package_ids*, by package id, in two
    statements for any number of packages (BRAIN-9a). A package with no object in the
    bound org has no entry. The caller reads each package as its member first."""
    pids = sorted({_uuid(p, "package_id") for p in package_ids})
    if not pids:
        return {}
    rows = (await db.execute(text(_LIST_OBJECTS_OF_SQL), {"pids": pids})).all()
    if not rows:
        return {}
    out: dict[str, list[StudioObject]] = {}
    for obj in await _with_fields(
            rows, (await db.execute(text(_LIST_FIELDS_OF_SQL), {"pids": pids})).all()):
        out.setdefault(obj.package_id, []).append(obj)
    return out


#: STU-ISO-1. The fields that the store reads before it gives the event loop to the other
#: requests. An app holds up to 3,000 fields, and one field takes about 0.08 ms.
_FIELDS_A_TURN = 100


async def _with_fields(rows: Sequence[Any], found: Sequence[Any]) -> list[StudioObject]:
    """The objects of *rows*, each with its fields of *found*, joined by the object id."""
    by_object: dict[str, list[FieldSpec]] = {}
    for n, (oid, key, kind, spec, hot) in enumerate(found, 1):
        if n % _FIELDS_A_TURN == 0:
            await asyncio.sleep(0)
        by_object.setdefault(str(oid), []).append(
            stored_field(str(key), str(kind), _json(spec), bool(hot)))
    return [_object(r, by_object.get(str(r[0]), [])) for r in rows]


async def sensitive_keys_of_copy(db: Any, package_id: str, shape: Sequence[Any]
                                 ) -> dict[str, list[str]]:
    """The sensitive fields of a copy of the package (STU-MCP S3a, SHARE-2): the
    keys whose level is not ``normal``, by object id. *shape* holds the object and
    the field rows of the copy, each ``(kind, object id, row as JSON)``.

    The level of a field starts as the higher one of the copy and of the app of
    now, so a level that rises after the copy binds too. Then the rules of the
    COPY raise each target, because the app may have dropped a formula whose
    values the copy still holds. An unknown level is ``restricted``."""
    live: dict[str, dict[str, str]] = {}
    for o in await list_objects(db, package_id):
        for f in o.fields:
            if f.level != NORMAL:
                # By id, and by name for a table that was made again.
                live.setdefault(o.id, {})[f.key] = f.level
                live.setdefault(o.name, {})[f.key] = f.level
    names: dict[str, str] = {}
    rules: dict[str, Sequence[Rule]] = {}
    fields: dict[str, list[FieldSpec]] = {}
    for kind, oid, raw in shape:
        body = _json(raw)
        if kind == "object":
            names[oid], rules[oid] = str(body["name"]), stored_rules(body["constraints"])
        else:
            fields.setdefault(oid, []).append(stored_field(
                str(body["key"]), str(body["type"]), body["spec"], bool(body["hot"])))
    levels = package_levels([
        LevelObject(name, [replace(f, sensitivity=max(
            f.level, live.get(oid, {}).get(f.key, NORMAL), live.get(name, {}).get(f.key, NORMAL),
            key=rank)) for f in fields.get(oid, [])], rules[oid], ())
        for oid, name in names.items()])
    found = {oid: sorted(k for k, level in levels[name].items() if level != NORMAL)
             for oid, name in names.items()}
    return {oid: keys for oid, keys in found.items() if keys}


@dataclass(frozen=True)
class MoveGuard:
    """What a migration may not touch, because an agent cannot see it (STU-MCP S3b,
    SHARE-2). Each part is by table name, and it comes from the definitions only.
    So no answer of an import or of a migration tells what a hidden value is."""

    #: The changes of the draft that no migration may make: table, key and text.
    problems: tuple[tuple[str, str | None, str], ...]
    #: The sensitive keys.
    secret: Mapping[str, frozenset[str]]
    #: The visible keys that a rule reads together with a sensitive one.
    pinned: Mapping[str, frozenset[str]]
    #: The tables that lose no record.
    stay: frozenset[str]


_GUARD_FIELD = ("Field `{key}` of `{name}` is sensitive, so this migration cannot change or remove it. The "
                "member can change it in Studio first.")
_GUARD_TABLE = "Table `{name}` holds a sensitive field, so this migration cannot remove it."
_GUARD_RULE = ("Rule `{rule}` of `{name}` is new or changed, and it reads a sensitive field, so this migration "
               "cannot add it. The member can add it in Studio.")
_GUARD_FILL = ("Rule `{rule}` of `{name}` is new or changed, and it fills field `{key}`, which is "
               "sensitive or which a rule reads together with a sensitive field. So this migration "
               "cannot add it. The member can add it in Studio.")
_GUARD_PIN = ("A rule reads field `{key}` of `{name}` together with a sensitive field, so this "
              "migration cannot change its definition. The member can change it in Studio first.")
#: These two decide nothing in a migration.
_GUARD_SKIPS = (TIMER, STATE_MACHINE)


def move_guard(live: Sequence[StudioObject], objects: Sequence[Any],
               copied: Mapping[str, Collection[str]]) -> MoveGuard:
    """The guard of a migration from the *live* objects to the *objects* of the draft.
    *copied* holds the sensitive keys of the backup by table name. A table that
    the draft cannot give raises :class:`ObjectsOutOfSync`."""
    held = {o.name: o for o in live}
    levels = package_levels([LevelObject(
        o.name, [replace(f, sensitivity=f.level) for f in o.fields], o.constraints)
        for o in live])
    secret = {name: frozenset(copied.get(name, ())) | {
        k for k, level in levels.get(name, {}).items() if level != NORMAL}
        for name in {*held, *copied}}
    draft: dict[str, _Item] = {}
    problems: list[tuple[str, str | None, str]] = []
    for entry in objects:
        found: list[SyncProblem] = []
        item = _read_entry(entry, found, _held_of(
            held.get(entry.get("name")) if isinstance(entry, Mapping) else None))
        if item is None:
            raise ObjectsOutOfSync(found)
        draft[item.name] = item
    for name, keys in sorted(secret.items()):
        if not keys or name not in held:
            continue
        if name not in draft:
            problems.append((name, None, _GUARD_TABLE.format(name=name)))
            continue
        now = {f.key: f for f in held[name].fields}
        then = {f.key: f for f in draft[name].fields}
        problems += [(name, k, _GUARD_FIELD.format(name=name, key=k)) for k in sorted(keys & set(now))
                     if k not in then or set(_changed_attrs(now[k], then[k])) - {"label"}]
    old_forms = {o.name: {_rule_form(r) for r in o.constraints} for o in live}
    fresh = [(name, r) for name, item in draft.items() for r in item.rules
             if _rule_form(r) not in old_forms.get(name, ()) and r.kind not in _GUARD_SKIPS]
    pinned = _pinned([*((o.name, r) for o in live for r in o.constraints), *fresh], secret)
    none: frozenset[str] = frozenset()
    for name, r in fresh:
        closed = secret.get(name, none) | pinned.get(name, none)
        if _reads_hidden(name, r, secret):
            problems.append((name, None, _GUARD_RULE.format(name=name, rule=r.name)))
        elif r.kind in _FILLS and str(r.target) in closed:
            problems.append((name, str(r.target), _GUARD_FILL.format(
                name=name, rule=r.name, key=r.target)))
    for name, keys in sorted(pinned.items()):
        if name in held and name in draft:
            now = {f.key: f for f in held[name].fields}
            problems += [(name, f.key, _GUARD_PIN.format(name=name, key=f.key))
                         for f in draft[name].fields if f.key in keys and f.key in now
                         and set(_changed_attrs(now[f.key], f)) - {"label"}]
    aimed = {str(f.to) for o in live for f in o.fields
             if f.type == "relation" and f.key in secret[o.name]}
    return MoveGuard(tuple(problems), secret, pinned, frozenset(
        {n for n, keys in secret.items() if keys} | set(pinned) | aimed))


#: The rules that write their target.
_FILLS = (FORMULA, ROLLUP, LOOKUP)
#: The most bytes that the kept hidden values of a record count for, in
#: :func:`check_move_size` and in :func:`_record_text`: half of the record cap.
_HIDDEN_ROOM = MAX_RECORD_BYTES // 2
#: SHARE-1h. A hidden field with a bound of at most this counts at its bound, so
#: its value and its absence never show. A larger one counts in steps
#: (:func:`_kept_bytes`).
_SMALL_FIELD = 4_096
_HIDDEN_STEP = 1_024


def _reads_hidden(name: str, rule: Rule, secret: Mapping[str, frozenset[str]]) -> bool:
    """True when *rule* of the table *name* reads a sensitive key, in that table or
    in its source."""
    none: frozenset[str] = frozenset()
    return bool(rule_reads(rule) & secret.get(name, none)) or (
        rule.source is not None
        and bool(set(source_reads(rule)) & secret.get(str(rule.source), none)))


def _pinned(rules: Sequence[tuple[str, Rule]],
            secret: Mapping[str, frozenset[str]]) -> dict[str, frozenset[str]]:
    """The visible keys whose value could test a hidden one: each key that a rule
    reads beside a sensitive key, in its table and in its source. Then each
    input of a rule that fills one of these keys, also in another table."""
    none: frozenset[str] = frozenset()

    def reads(name: str, r: Rule) -> list[tuple[str, str]]:
        return [*((name, k) for k in rule_reads(r)),
                *((str(r.source), k) for k in (source_reads(r) if r.source is not None else ()))]

    todo = [node for name, r in rules
            if r.kind not in _GUARD_SKIPS and _reads_hidden(name, r, secret)
            for node in reads(name, r)]
    seen: set[tuple[str, str]] = set()
    while todo:
        node = todo.pop()
        if node in seen:
            continue
        seen.add(node)
        for name, r in rules:
            if r.kind in _FILLS and (name, str(r.target)) == node:
                todo += reads(name, r)
    out: dict[str, set[str]] = {}
    for name, key in seen:
        if key not in secret.get(name, none):
            out.setdefault(name, set()).add(key)
    return {name: frozenset(keys) for name, keys in out.items()}


def check_move_size(fields: Sequence[FieldSpec], secret: Collection[str],
                    data: Mapping[str, Any], before: Mapping[str, Any]) -> None:
    """The record cap for the visible *data* of a record that keeps its hidden
    values, as :func:`_record_text` decides it. *before* is the stored record. A
    hidden value counts at the largest size of its field, and never at its real
    size, so the answer does not tell that size. The room of the hidden values is
    at most half of the cap, or a sensitive long text would stop each change.
    So the real cap decides only for a hidden value above that half."""
    known = sum(entry_bytes(k, v) for k, v in data.items())
    seen = sum(entry_bytes(k, v) for k, v in before.items() if k not in secret)
    most = sum(max_entry_bytes(f) for f in fields if f.key in secret)
    if known + min(most, max(MAX_RECORD_BYTES - seen, 0), _HIDDEN_ROOM) > MAX_RECORD_BYTES:
        raise RecordError(_SIZE_TEXT)


def _rules_json(rules: Sequence[Rule]) -> str:
    """The rules as the store keeps them, in one stable text, for a compare."""
    return json.dumps([r.stored() for r in rules], sort_keys=True, ensure_ascii=False)


def _held_of(row: StudioObject | None) -> dict[str, str]:
    """REL-R4a. The ``to`` of each stored relation field of *row* that is
    outside the closed list of targets, by field key. A2 took such a target
    before REL-R4a, and a sync cannot change or drop the field. So the sync
    takes the same ``to`` at the same key again. A new object holds none."""
    if row is None:
        return {}
    return {f.key: str(f.to) for f in row.fields
            if f.type == "relation" and off_list_target(f.to)}


def _read_entry(entry: Any, problems: list[SyncProblem],
                held: Mapping[str, str] | None = None) -> _Item | None:
    """One object of the manifest, or None with a problem. The manifest check
    of A2 ran at publish, so this only guards the store. *held* is as for
    :func:`_check_fields`."""
    name = entry.get("name") if isinstance(entry, Mapping) else None
    try:
        clean = _check_name(name)
        label = _check_label(entry.get("label"))
        raw_fields = list(entry.get("fields") or [])
        fields = _check_fields(raw_fields, held)
    except FieldError as exc:
        problems.append(SyncProblem(
            FIELD_REFUSED, str(name), field=exc.field, message=exc.message))
        return None
    except ObjectStoreError as exc:
        problems.append(SyncProblem(STORE_REFUSED, str(name), message=str(exc)))
        return None
    raw_rules = entry.get("rules") or []
    try:
        rules = parse_rules(raw_rules)
    except ConstraintError as exc:
        problems.append(SyncProblem(RULES_REFUSED, clean, rule=exc.rule, message=exc.message))
        return None
    try:
        access = parse_access(entry.get("access"))
    except AccessError as exc:
        problems.append(SyncProblem(ACCESS_REFUSED, clean, message=exc.message))
        return None
    try:
        append_only, writer = _check_options(entry)
    except ObjectStoreError as exc:
        problems.append(SyncProblem(STORE_REFUSED, clean, message=str(exc)))
        return None
    return _Item(clean, label, raw_fields, fields, raw_rules, rules, access=access,
                 append_only=append_only, writer=writer, semantic=_semantic_keys(entry))


def _semantic_keys(entry: Mapping[str, Any]) -> tuple[str, ...] | None:
    """BRAIN-10a. The keys of ``search.fields`` of one object, or None with no ``search``.
    A2 owns the shape. A ``search`` of another shape still counts, so the flag refuses it."""
    search = entry.get("search")
    if search is None:
        return None
    keys = search.get("fields") if isinstance(search, Mapping) else None
    return tuple(k for k in (keys if isinstance(keys, list) else ()) if isinstance(k, str))


def manifest_object(entry: Mapping[str, Any], stored: StudioObject | None
                    ) -> tuple[list[FieldSpec], tuple[Rule, ...]]:
    """The fields of one object of a manifest, and its rules (STU-MCP S3b). *stored* is the live object of that name, or None. It reads the
    entry as the sync of a publish does, and it raises :class:`ObjectsOutOfSync`."""
    problems: list[SyncProblem] = []
    item = _read_entry(entry, problems, _held_of(stored))
    if item is None:
        raise ObjectsOutOfSync(problems)
    return item.fields, tuple(item.rules)


def computed_targets(rules: Sequence[Rule]) -> frozenset[str]:
    """The keys that a rule of *rules* computes."""
    return frozenset(str(r.target) for r in rules if r.kind in (FORMULA, ROLLUP, LOOKUP))


#: The two refusals of :func:`start_states`. Neither names a value.
STATE_BLANK = "Field `{key}` holds the state of the record, so it cannot be empty."
STATE_UNKNOWN = "Field `{key}` takes one of the states that rule `{rule}` declares."


def start_states(rules: Sequence[Rule], data: Mapping[str, Any],
                 before: Mapping[str, Any] | None, hidden: Collection[str]) -> dict[str, Any]:
    """*data* of a record that a migration sends, with the first state of each
    machine that it leaves blank, as a create gets it. Without a state, no move of
    the record ever passes :func:`check_move`. A record may go from one state to
    any other, because a migration is no move. It may not lose its state.

    *before* is the record in this same table, or None. A key of *hidden* of such a
    record keeps its value, and nothing here depends on it. The caller puts the
    sensitive keys and the pinned keys there (:class:`MoveGuard`)."""
    out = dict(data)
    for rule in rules:
        if rule.kind != STATE_MACHINE or (before is not None and rule.field in hidden):
            continue
        key = str(rule.field)
        if is_blank(out.get(key)):
            if before is not None and not is_blank(before.get(key)):
                raise FieldError(key, STATE_BLANK.format(key=key))
            out[key] = rule.initial
        elif (out[key] != (before or {}).get(key)
              and not (isinstance(out[key], str) and out[key] in states_of(rule))):
            raise FieldError(key, STATE_UNKNOWN.format(key=key, rule=rule.name))
    return out


def one_of_each_file(fields: Sequence[FieldSpec], data: Mapping[str, Any],
                     before: Mapping[str, Any] | None) -> dict[str, Any]:
    """Task 6735. The checked record *data* with each file of a ``many`` file field once, in the order of its
    first place. A list that held one file twice showed one file as two, and a remove by id took out both.

    ``validate_record`` ran first, so each id is in its one form. A value equal to the stored one of *before*
    stays: a double that is stored already is no change, so no access rule and no history row reads one. The
    card of an ask counts the files in the same way (``invoke._canon_file_ids``)."""
    out = dict(data)
    for f in fields:
        value = out.get(f.key)
        if f.type == "file" and f.many and isinstance(value, list) and value != (before or {}).get(f.key):
            out[f.key] = list({v["id"]: v for v in value}.values())
    return out


def check_file_counts(fields: Sequence[FieldSpec], data: Mapping[str, Any],
                      before: Mapping[str, Any] | None) -> None:
    """STU-FILE Q5 for a migration: the cap of a ``many`` file field, as a record
    write holds it (:func:`_file_moves`). A value that stays may keep its files."""
    for f in fields:
        if (f.type == "file" and data.get(f.key) != (before or {}).get(f.key)
                and len(_file_ids(data.get(f.key))) > MAX_FILES_PER_FIELD):
            raise FieldError(f.key, _TOO_MANY_FILES.format(key=f.key, n=MAX_FILES_PER_FIELD))


def _check_options(entry: Mapping[str, Any]) -> tuple[bool, str | None]:
    """OPM-1a. The options ``append_only`` and ``writer`` of one object of the
    manifest. ``append_only`` is a boolean, and ``writer`` is None or the name
    of a logic module. The manifest check of A2 holds the same rule."""
    append_only = entry.get("append_only", False)
    if not isinstance(append_only, bool):
        raise ObjectStoreError("append_only is true or false.")
    return append_only, _logic_name(entry.get("writer"), "writer")


def _logic_name(value: Any, what: str) -> str | None:
    """None, or the name of a logic module (``studio_manifest.LOGIC_NAME``)."""
    if value is None:
        return None
    if not isinstance(value, str) or not _LOGIC_NAME_RE.fullmatch(value):
        raise ObjectStoreError(
            f"{what} is the name of a logic module: lower-case letters, digits and _, "
            "a letter first, at most 48.")
    return value


def _changed_attrs(cur: FieldSpec, spec: FieldSpec) -> list[str]:
    """The attributes of a stored field that *spec* changes. The level and ``hot``
    are not in it, because the sync writes both."""
    changed = [a for a in _FIELD_ATTRS if getattr(cur, a) != getattr(spec, a)]
    if cur.type == spec.type == "autonumber":
        # C15a. The three are read as the store reads them, so an unset pad or
        # reset equals its default and an unchanged manifest is no change.
        changed += [a for a, read in _AUTONUMBER_ATTRS if read(cur) != read(spec)]
    return changed


def safe_edit(cur: FieldSpec, spec: FieldSpec) -> list[str]:
    """STU-MCP S3h. The parts of the stored field *cur* that a publish may change in place to
    *spec*, because no record changes: the label, a longer option list, and required to
    optional. An empty list means that nothing changed, or that some part needs a migration.
    The ONE reader of this rule."""
    changed = _changed_attrs(cur, spec)
    safe = {"label": True,
            "options": bool(cur.options and spec.options and set(cur.options) <= set(spec.options)),
            "required": cur.required and not spec.required}
    return changed if all(safe.get(part, False) for part in changed) else []


async def _plan_fields(db: Any, item: _Item, row: StudioObject,
                       problems: list[SyncProblem], edits: bool = False) -> None:
    """The field plan of an object that the rows hold: a new field is added,
    a change of ``hot`` flips, and each other difference is a problem. With
    *edits*, a change of :func:`safe_edit` lands in place (STU-MCP S3h)."""
    old = {f.key: f for f in row.fields}
    has_records: bool | None = None
    for raw, spec in zip(item.raw_fields, item.fields, strict=True):
        cur = old.get(spec.key)
        if cur is None and spec.fill is not None:
            # D22b-1: a filled field comes only with its object. Records written
            # before it would read as notes with no author, no time and an
            # unchecked parent. So the rule holds with records and without.
            problems.append(SyncProblem(
                FILL_ADDED, item.name, field=spec.key,
                message=_FILL_ADDED_TEXT.format(key=spec.key, name=item.name)))
            continue
        if cur is None:
            if spec.required:
                if has_records is None:
                    has_records = bool((await db.execute(
                        text(_HAS_RECORDS_SQL), {"oid": row.id})).scalar_one())
                if has_records:
                    problems.append(SyncProblem(
                        REQUIRED_OVER_RECORDS, item.name, field=spec.key,
                        message=f"Field `{spec.key}` of `{item.name}` is new and required, but the "
                        "object holds records. Add it as optional."))
                    continue
            item.add.append(raw)
            continue
        changed = _changed_attrs(cur, spec)
        if edits and (parts := safe_edit(cur, spec)):
            item.edit.append((spec, parts))
            changed = []
        if changed and set(changed) <= {a for a, _ in _AUTONUMBER_ATTRS}:
            problems.append(SyncProblem(
                FIELD_CHANGED, item.name, field=spec.key,
                message=f"Field `{spec.key}` of `{item.name}` changed ({', '.join(changed)}). "
                "A prefix, a pad and a reset of a published auto-number cannot change. "
                "Make a new field."))
            continue
        if changed:
            problems.append(SyncProblem(
                FIELD_CHANGED, item.name, field=spec.key,
                message=f"Field `{spec.key}` of `{item.name}` changed ({', '.join(changed)}). "
                "A published field cannot change yet."))
        else:
            if cur.hot != spec.hot:
                item.heat.append((spec.key, spec.hot))
    wanted = {f.key for f in item.fields}
    for key in old:
        if key not in wanted:
            problems.append(SyncProblem(
                FIELD_REMOVED, item.name, field=key,
                message=f"Field `{key}` of `{item.name}` is not in the manifest. "
                "A published field cannot go yet."))


async def _plan_sync(db: Any, rows: Sequence[StudioObject], objects: Sequence[Any],
                     keep: Collection[str] = (), reads: Sequence[FieldRead] = (),
                     held: Collection[str] = (), exports: object = None,
                     edits: bool = False) -> tuple[list[_Item], list[SyncProblem]]:
    """The whole plan, from reads only. A problem in the list means no write.
    *edits* is as for :func:`sync_objects`.
    *keep* names stored objects that the plan does not touch. *exports* is the
    ``exports`` list of the manifest (BRAIN-9a)."""
    problems: list[SyncProblem] = []
    items: list[_Item] = []
    by_name = {r.name: r for r in rows}
    for entry in objects:
        await asyncio.sleep(0)  # an app holds 50 objects, and one takes 5 ms (STU-ISO-1)
        name = entry.get("name") if isinstance(entry, Mapping) else None
        stored = by_name.get(name) if isinstance(name, str) else None
        item = _read_entry(entry, problems, _held_of(stored))
        if item is None:
            continue
        item.row = by_name.get(item.name)
        if item.row is None:
            item.set_rules = bool(item.rules)
            item.set_access = item.access is not None
            item.set_options = item.append_only or item.writer is not None
        else:
            await _plan_fields(db, item, item.row, problems, edits)
            item.set_rules = _rules_json(item.rules) != _rules_json(item.row.constraints)
            item.set_access = _access_json(item.access) != _access_json(item.row.access)
            _plan_options(item, item.row, problems)
        _plan_rollup_parent(item, problems)
        items.append(item)
    await _plan_levels(db, items, problems, reads, held, exports)
    kept = {i.name for i in items}
    for row in rows:
        if (row.name not in kept and row.name not in keep
                and not any(p.object == row.name for p in problems)):
            problems.append(SyncProblem(
                OBJECT_REMOVED, row.name,
                message=f"Object `{row.name}` is not in the manifest. A published object "
                "cannot go yet."))
    return items, problems


async def _plan_levels(db: Any, items: Sequence[_Item], problems: list[SyncProblem],
                       reads: Sequence[FieldRead] = (), held: Collection[str] = (),
                       exports: object = None) -> None:
    """SHARE-2a. The plan of the levels of the package.

    A field that declares no level keeps the stored one, also when an older
    manifest never held it. So the stored level wins, and the publish passes. A
    declared level that is not the stored one is new, and a new ``reveal`` is a
    pair of a role and a key that the stored grants do not hold. Each needs the
    flag of the bound org. A lower level needs an object with no record and no
    change history. ``studio_sensitivity`` then gives the level of each computed
    field and the other refusals. An object with no level costs no statement.

    The taint also reads the stored rules, because a target still holds the
    values of a rule that this publish drops. An object with no record and no
    history holds no such value, so its dropped rules do not count (SHARE-2b).
    One read tells it, and only in a package with a level. A rule that an
    earlier publish dropped is not covered.

    BRAIN-9a: an export of a field with a level is refused too, so a stored level
    that the manifest leaves out keeps the field away from the other apps.

    *reads* are the reads of the views (``studio_sensitivity.field_reads``). None may
    filter, sort, group or measure a ``restricted`` field, also when only the
    stored level says so (SHARE-2c-2).

    BRAIN-10a: each ``search`` of an object needs ``STUDIO_SEARCH_MEANING_ORGS``, also when
    an earlier version had it. No field of it may have a level, declared, computed or stored.

    *held* names the objects whose records a migration lifted before the sync (STU-MCP
    S3b). Such an object holds values, although its table is empty now."""
    def refuse(name: str, key: str, message: str) -> None:
        problems.append(SyncProblem(SENSITIVITY_REFUSED, name, field=key, message=message))

    async def holds_values(row: StudioObject) -> bool:
        return row.name in held or bool(
            (await db.execute(text(_HOLDS_VALUES_SQL), {"oid": row.id})).scalar_one())

    leveled = any(f.level != NORMAL for it in items
                  for f in (*it.fields, *(it.row.fields if it.row is not None else ())))
    # An object of `keep` is not in *items*. It was checked alone when it was made,
    # so no formula, roll-up or lookup joins it to an object of this package.
    objects: list[LevelObject] = []
    for it in items:
        stored = {f.key: f.level for f in it.row.fields} if it.row is not None else {}
        was = it.row.constraints if it.row is not None else ()
        if (leveled and it.row is not None
                and any(r.kind in (FORMULA, ROLLUP, LOOKUP) and r not in it.rules for r in was)
                and not await holds_values(it.row)):
            was = ()
        objects.append(LevelObject(it.name, it.fields, it.rules, it.access, stored, was))
        fresh = [f for f in it.fields
                 if f.sensitivity is not None and f.sensitivity != stored.get(f.key, NORMAL)]
        had = {(g.role, k) for g in (it.row.access or () if it.row is not None else ())
                for k in g.reveal}
        shown = [k for g in it.access or () for k in g.reveal if (g.role, k) not in had]
        if (fresh or shown) and not field_sensitivity_on(
                (await db.execute(text(_BOUND_ORG_SQL))).scalar_one()):
            for part, keys in (("sensitivity", [f.key for f in fresh]), ("reveal", shown)):
                for key in keys:
                    refuse(it.name, key, f"Your organization cannot use `{part}` yet. "
                           f"Remove `{part}` of field `{key}` of `{it.name}`.")
        lower = [f for f in fresh if rank(f.level) < rank(stored.get(f.key, NORMAL))]
        if lower and it.row is not None and await holds_values(it.row):
            for f in lower:
                refuse(it.name, f.key, _LOWERED.format(
                    key=f.key, name=it.name, old=stored[f.key]))
    semantic = {it.name: it.semantic for it in items if it.semantic is not None}
    if semantic and not search_meaning_on((await db.execute(text(_BOUND_ORG_SQL))).scalar_one()):
        problems.extend(SyncProblem(
            SENSITIVITY_REFUSED, name, message="Your organization cannot use `search` of an object "
            f"yet. Remove `search` of `{name}`.") for name in semantic)
    for problem in (*level_problems(objects), *export_problems(objects, exports),
                    *search_problems(objects, semantic)):
        refuse(problem.object, problem.field, problem.message)
    levels = package_levels(objects)
    for read, said in read_problems(reads, levels):
        refuse(read.object, read.field, f"{said} It is at `{read.path}`.")
    # The rights before and after, not the text of the grants: an object that turns open, or a `hide` that
    # goes, opens a field too, and a computed field with it.
    old = [LevelObject(it.name, (), it.row.constraints, it.row.access) for it in items if it.row is not None]
    stored_levels = {o.name: o.stored for o in objects}
    before, after = readers(old, stored_levels), readers(objects, levels)
    chat = chat_opened(old, stored_levels, objects, levels)
    for it, obj in zip(items, objects, strict=True):
        # A new field takes its declared level from `define_object` or `add_field`.
        it.levels = [(f.key, levels[it.name][f.key]) for f in it.fields
                     if levels[it.name][f.key] != obj.stored.get(f.key, f.level)]
        it.lowered = [(k, obj.stored[k], level) for k, level in it.levels
                      if rank(level) < rank(obj.stored.get(k, NORMAL))]
        it.revealed = opened(before.get(it.name, set()), after[it.name])
        it.chat = chat[it.name]


#: The two kinds of a sync problem that remove a published part (G17 routes).
REMOVED_KINDS = frozenset({OBJECT_REMOVED, FIELD_REMOVED})


async def removed_parts(db: Any, package_id: str, objects: Any) -> list[SyncProblem]:
    """The stored objects and fields of the package *package_id* that the
    list *objects* does not hold: the problems of kind ``object_removed`` and
    ``field_removed`` of the plan of :func:`sync_objects`. A publish makes
    each stored part, so each one is live. The revert of a draft revision
    asks it (``packages_store.revert_to_revision``, G17 routes, task 5293).

    It runs the one plan, :func:`_plan_sync`, so the rule of a removal stays
    in one place. It reads only, takes no lock and writes nothing. A
    package with no stored object answers an empty list. *objects* that is
    not a list reads as no objects."""
    pid = _uuid(package_id, "package_id")
    rows = await list_objects(db, pid)
    if not rows:
        return []
    if isinstance(objects, str | bytes | Mapping) or not isinstance(objects, Sequence):
        objects = []
    _, problems = await _plan_sync(db, rows, objects)
    return [p for p in problems if p.kind in REMOVED_KINDS]


#: STU-MCP S2b. The kinds that a migration can carry (S3b). Each other kind stays a refusal.
SHAPE_KINDS = frozenset({OBJECT_REMOVED, FIELD_REMOVED, FIELD_CHANGED, REQUIRED_OVER_RECORDS})


@dataclass(frozen=True)
class DataChanges:
    """What a manifest changes in the live tables of its app (STU-MCP S2b).

    ``added`` holds ``(object, None)`` for each new table and ``(object, key)`` for each new
    field of a live table. ``shape`` holds the problems that a migration can carry, and
    ``refused`` holds the ones that each publish refuses. A ledger (``append_only``) takes no
    shape change, so its problems are in ``refused``. ``labels`` names each table for a member."""

    added: tuple[tuple[str, str | None], ...] = ()
    shape: tuple[SyncProblem, ...] = ()
    refused: tuple[SyncProblem, ...] = ()
    labels: dict[str, str] = dc_field(default_factory=dict)
    #: STU-MCP S3h. The rows of ``SyncResult.fields_edited`` of this change.
    edited: tuple[tuple[str, str, str], ...] = ()


async def data_changes(db: Any, package_id: str, objects: Any, *,
                       reads: Sequence[FieldRead] = (), exports: object = None,
                       edits: bool = False) -> DataChanges:
    """Compare *objects* of a draft with the live tables of the package, with the one plan of
    :func:`sync_objects`. It reads only and takes no lock. An app with no live table changes
    none. A new or changed formula, roll-up or lookup over records is in ``shape`` too, although
    the plan of a publish finds it only in the write phase. When a migration is needed,
    ``refused`` also holds what :func:`move_guard` never lets one do with a sensitive field."""
    rows = await list_objects(db, _uuid(package_id, "package_id"))
    if not rows:
        return DataChanges()
    if isinstance(objects, str | bytes | Mapping) or not isinstance(objects, Sequence):
        objects = []
    items, problems = await _plan_sync(db, rows, objects, reads=reads, exports=exports,
                                       edits=edits)
    ledgers = {r.name for r in rows if r.append_only}
    added: list[tuple[str, str | None]] = []
    computed: list[SyncProblem] = []
    for item in items:
        if item.row is None:
            added.append((item.name, None))
        else:
            fresh = _fresh_computed(item.row.constraints, item.rules)
            if fresh and (await db.execute(
                    text(_HAS_RECORDS_SQL), {"oid": item.row.id})).scalar_one():
                computed += [SyncProblem(
                    RULES_REFUSED, item.name, field=str(r.target), rule=r.name,
                    message=f"Rule `{r.name}` of `{item.name}` is new or changed, and the table "
                    "holds records. A migration computes the results of each record again.")
                    for r in fresh]
            old = {f.key for f in item.row.fields}
            added += [(item.name, f.key) for f in item.fields if f.key not in old]
    carried = [p for p in (*(q for q in problems if q.kind in SHAPE_KINDS), *computed)
               if p.object not in ledgers]
    refused = [p for p in (*problems, *computed) if p not in carried]
    if carried and len(items) == len(objects):
        for table, key, said in move_guard(rows, objects, {}).problems:
            refused.append(SyncProblem(SENSITIVITY_REFUSED, table, field=key, message=for_person(said)))
            # A rule that the guard refuses has no field in its key, so its words name it.
            carried = [p for p in carried if p.object != table or not (
                p.field == key or (p.rule and said.startswith(f"Rule `{p.rule}` of ")))]
    # The label of the live table wins, because the member knows it.
    labels = {**{i.name: i.label or i.name for i in items}, **{r.name: r.label or r.name for r in rows}}
    return DataChanges(tuple(added), tuple(carried), tuple(refused), labels, tuple(
        (i.name, spec.key, part) for i in items for spec, parts in i.edit for part in parts))


def for_person(message: str) -> str:
    """The words of :func:`move_guard` for a member who is in Studio already (STU-MCP S2b).
    The last sentence sends an agent to its member, so it goes."""
    return message.split(" The member can ", 1)[0]


def _plan_rollup_parent(item: _Item, problems: list[SyncProblem]) -> None:
    """OPM-1a repair round 1. A roll-up writes its parent record at each write
    of a line (:func:`_derive_parent`). So a parent that is append-only, or
    that names a writer, would refuse every write of its lines. The publish
    refuses such a roll-up first, with a problem that names the rule."""
    stored = item.row.append_only if item.row is not None else False
    if not (item.append_only or stored or item.writer is not None):
        return
    why = ("is append-only" if item.append_only or stored
           else f"is written only by the logic module `{item.writer}`")
    for rule in item.rules:
        if rule.kind == ROLLUP:
            problems.append(SyncProblem(
                RULES_REFUSED, item.name, rule=rule.name,
                message=f"Roll-up `{rule.name}` changes records of `{item.name}`, which {why}. "
                "Remove the roll-up, or move its field to another object."))


def _plan_options(item: _Item, row: StudioObject, problems: list[SyncProblem]) -> None:
    """OPM-1a. The plan of the options of an object that the rows hold.
    ``append_only`` may turn on, and never off. ``writer`` may change."""
    if row.append_only and not item.append_only:
        problems.append(SyncProblem(
            OPTION_CHANGED, item.name,
            message=f"Object `{item.name}` is append-only, and a publish cannot turn that off. "
            "Keep append_only true."))
        return
    item.set_options = (row.append_only, row.writer) != (item.append_only, item.writer)


@dataclass
class _Done:
    """What the write phase did so far, and the object and the field it works
    on. The two name the place of a refusal."""

    ids: dict[str, str] = dc_field(default_factory=dict)
    where: str = ""
    field: str | None = None
    created: list[str] = dc_field(default_factory=list)
    added: list[tuple[str, str]] = dc_field(default_factory=list)
    heated: list[tuple[str, str, bool]] = dc_field(default_factory=list)
    ruled: list[str] = dc_field(default_factory=list)
    accessed: list[str] = dc_field(default_factory=list)
    optioned: list[str] = dc_field(default_factory=list)
    levelled: list[tuple[str, str, str]] = dc_field(default_factory=list)
    edited: list[tuple[str, str, str]] = dc_field(default_factory=list)


async def _sync_new_objects(db: Any, who: str, pid: str, items: Sequence[_Item],
                            done: _Done) -> None:
    for it in items:
        done.where, done.field = it.name, None
        if it.row is not None:
            continue
        made = await define_object(
            db, who, package_id=pid, name=it.name, label=it.label, fields=it.raw_fields)
        if made is None:
            raise ObjectStoreError("The package is gone.")
        done.ids[it.name] = made.id
        done.created.append(it.name)


async def _sync_options(db: Any, pid: str, items: Sequence[_Item], done: _Done) -> None:
    """OPM-1a. The two object options of each object whose options changed,
    after the new objects exist. This is the one writer of the two columns."""
    for it in items:
        if not it.set_options:
            continue
        done.where, done.field = it.name, None
        row = (await db.execute(text(_SET_OPTIONS_SQL), {
            "oid": done.ids[it.name], "pid": pid, "append_only": it.append_only,
            "writer": it.writer})).first()
        if row is None:
            raise ObjectStoreError("The object is gone.")
        done.optioned.append(it.name)


async def _sync_new_fields(db: Any, items: Sequence[_Item], done: _Done) -> None:
    for it in items:
        for raw in it.add:
            done.where, done.field = it.name, str(raw["key"])
            if await add_field(db, done.ids[it.name], raw) is None:
                raise ObjectStoreError("The object is gone.")
            done.added.append((it.name, str(raw["key"])))


async def _sync_edits(db: Any, items: Sequence[_Item], done: _Done) -> None:
    """STU-MCP S3h. The safe changes of the stored fields. It runs after the rules that go and
    before the rules that come, so a new rule reads the field as the manifest holds it."""
    for it in items:
        for spec, parts in it.edit:
            done.where, done.field = it.name, spec.key
            if not await edit_field(db, done.ids[it.name], spec):
                raise ObjectStoreError("The object is gone.")
            done.edited += [(it.name, spec.key, part) for part in parts]


async def _sync_levels(db: Any, items: Sequence[_Item], done: _Done) -> None:
    """SHARE-2a. The levels of :func:`_plan_levels`. It runs after each new field
    is in place, and before a field turns hot, a rule lands or a grant lands."""
    for it in items:
        for key, level in it.levels:
            done.where, done.field = it.name, key
            if not await set_field_level(db, done.ids[it.name], key, level):
                raise ObjectStoreError("The object is gone.")
            done.levelled.append((it.name, key, level))


async def _flip(db: Any, it: _Item, done: _Done, key: str, hot: bool) -> None:
    done.where, done.field = it.name, key
    if await set_field_hot(db, done.ids[it.name], key, hot):
        done.heated.append((it.name, key, hot))


async def _sync_heat(db: Any, items: Sequence[_Item], done: _Done, *, hot: bool) -> None:
    for it in items:
        for key, want in it.heat:
            if want is hot:
                await _flip(db, it, done, key, hot)


def _rule_form(rule: Rule) -> str:
    return json.dumps(rule.stored(), sort_keys=True, ensure_ascii=False)


def _staying_rules(it: _Item) -> list[Rule] | None:
    """The first pass of the rules of *it*: each stored rule that stays. A rule
    stays when the manifest holds the same stored form, or a formula or a
    roll-up with the same computed key. None when no stored rule goes, so the
    first pass writes nothing for *it*."""
    if it.row is None or not it.set_rules:
        return None
    forms = {_rule_form(r) for r in it.rules}
    kinds = (FORMULA, ROLLUP, LOOKUP)
    keys = {(r.kind, _computed_key(r)) for r in it.rules if r.kind in kinds}
    stored = it.row.constraints
    kept = [r for r in stored if _rule_form(r) in forms
            or (r.kind in kinds and (r.kind, _computed_key(r)) in keys)]
    return None if len(kept) == len(stored) else kept


async def _set_rules(db: Any, pid: str, it: _Item, done: _Done, rules: Any) -> None:
    done.where, done.field = it.name, None
    if await set_constraints(db, done.ids[it.name], rules, package_id=pid) is None:
        raise ObjectStoreError("The object is gone.")


async def _sync_rules_first(db: Any, pid: str, items: Sequence[_Item],
                            done: _Done) -> dict[str, str]:
    """Pass 1 of the rules: for each object, only the stored rules that stay.
    So each removal lands before a field turns cold, before a field takes the
    room in the hot budget, and before a roll-up checks its source. The list
    is a subset of a stored list, so it needs no new field and no new hot
    field. Answers the list that each object holds after it."""
    first: dict[str, str] = {}
    for it in items:
        kept = _staying_rules(it)
        if kept is not None:
            await _set_rules(db, pid, it, done, [r.stored() for r in kept])
            first[it.name] = _rules_json(kept)
    return first


async def _sync_rules_full(db: Any, pid: str, items: Sequence[_Item], done: _Done,
                           first: Mapping[str, str]) -> None:
    """Pass 2 of the rules: the full manifest list of each object, through the
    one store path :func:`set_constraints`. A list that equals the stored one
    writes nothing.

    A roll-up checks the stored rules of its source, and a source checks the
    stored roll-ups that read it (C7b). Pass 1 removed each rule that goes, so
    the order of the objects in the manifest never decides a valid manifest.
    """
    for it in items:
        if it.set_rules and first.get(it.name) != _rules_json(it.rules):
            await _set_rules(db, pid, it, done, it.raw_rules)
    done.ruled.extend(it.name for it in items if it.set_rules)


async def _sync_access_first(db: Any, pid: str, items: Sequence[_Item], done: _Done) -> None:
    """C8a, pass 1 of the grants: each stored grant list that changes goes, so
    a person field that it reads may turn cold. The sync runs in one
    transaction, so no reader sees the object open."""
    for it in items:
        if it.row is not None and it.set_access and it.row.access is not None:
            done.where, done.field = it.name, None
            await _write_access(db, it.row.id, pid, None)


async def _sync_access_full(db: Any, pid: str, items: Sequence[_Item], done: _Done) -> None:
    """C8a, pass 2 of the grants: the manifest list of each object, through the
    one store path :func:`set_access`, after the fields are in place and hot."""
    for it in items:
        if it.set_access and it.access is not None:
            done.where, done.field = it.name, None
            if await set_access(db, done.ids[it.name], [g.stored() for g in it.access],
                                package_id=pid) is None:
                raise ObjectStoreError("The object is gone.")
    done.accessed.extend(it.name for it in items if it.set_access)


async def _apply_sync(db: Any, who: str, pid: str, items: Sequence[_Item]) -> SyncResult:
    """Write the plan in one SAVEPOINT, so a refusal leaves no part of it.

    The phases run in this order: rules pass 1 (the stored rules that stay),
    fields that change in place (S3h), fields that turn cold, new objects, new fields, fields that turn hot, and
    rules pass 2 (the full lists). A rule that goes is gone before its field
    turns cold. A cold field frees its room in the hot budget before a new
    object, a new field or a field that turns hot takes it, so a swap at a
    cap passes, also when a rule moves with it. A rule needs its fields in
    place and hot, so pass 2 comes last. The store still refuses a cold flip
    that a staying rule reads. A refusal of a field step names the field.
    The grants of C8a go first and come back last, in the same way.
    """
    done = _Done(ids={it.name: it.row.id for it in items if it.row is not None})
    try:
        async with db.begin_nested():
            await _sync_access_first(db, pid, items, done)
            first = await _sync_rules_first(db, pid, items, done)
            await _sync_edits(db, items, done)
            await _sync_heat(db, items, done, hot=False)
            await _sync_new_objects(db, who, pid, items, done)
            await _sync_options(db, pid, items, done)
            await _sync_new_fields(db, items, done)
            await _sync_levels(db, items, done)
            await _sync_heat(db, items, done, hot=True)
            await _sync_rules_full(db, pid, items, done, first)
            await _sync_access_full(db, pid, items, done)
    except StoreBusy:
        raise
    except AccessError as exc:
        raise ObjectsOutOfSync([SyncProblem(
            ACCESS_REFUSED, done.where, message=exc.message)]) from None
    except ConstraintError as exc:
        raise ObjectsOutOfSync([SyncProblem(
            RULES_REFUSED, done.where, rule=exc.rule, message=exc.message)]) from None
    except FieldError as exc:
        raise ObjectsOutOfSync([SyncProblem(
            FIELD_REFUSED, done.where, field=exc.field or done.field,
            message=exc.message)]) from None
    except ObjectStoreError as exc:
        raise ObjectsOutOfSync([SyncProblem(
            STORE_REFUSED, done.where, field=done.field, message=str(exc),
            budget=isinstance(exc, BudgetExceeded))]) from None
    return SyncResult(
        tuple(done.created), tuple(done.added), tuple(done.heated), tuple(done.ruled),
        tuple(done.accessed), tuple(done.optioned), tuple(done.levelled),
        tuple((it.name, role, key) for it in items for role, key in it.revealed),
        tuple((it.name, *row) for it in items for row in it.lowered),
        tuple((it.name, role, key) for it in items for role, key in it.chat),
        tuple(done.edited))


async def sync_objects(db: Any, actor: str, *, package_id: str, objects: Sequence[Any],
                       keep: Collection[str] = (), reads: Sequence[FieldRead] = (),
                       held: Collection[str] = (), exports: object = None,
                       edits: bool = False) -> SyncResult | None:
    """Bring the stored objects of the package *package_id* to the list
    *objects*, the ``objects`` of one manifest (STU-A5, ``ai_studio.md`` §14).

    The manifest is the only source. The call adds an object with
    :func:`define_object`, a field with :func:`add_field`, a change of ``hot``
    with :func:`set_field_hot`, and a rules list with :func:`set_constraints`.
    The rules go in two passes, removals first, so the order of the objects
    in the manifest never decides a roll-up, and a rule that goes frees its
    field before a hot swap. A list of rules that equals the stored one
    writes nothing. ``pages`` and each other part of a manifest are not rows,
    so this call ignores them.

    It takes the org lock, reads the rows, and builds the whole plan before a
    write. Each other difference is a problem: an object that the manifest no
    longer holds, a field that is gone, a field that changed (its type, ``many``,
    ``options``, ``to``, ``required`` or label, less what *edits* allows), a new required field on an
    object with records, a refusal of a store call, rules included, and an
    append-only object that the manifest turns back (``option_changed``,
    OPM-1a), or a level that the package refuses (:func:`_plan_levels`,
    SHARE-2a). An object is never dropped, so an append-only object keeps its
    records. A problem raises :class:`ObjectsOutOfSync` with the list, and the write phase
    runs in a SAVEPOINT, so no part of it stays. Records are never rewritten.

    *keep* names stored objects that this call leaves as they are, and that
    *objects* does not hold. ``packages_store._sync_system`` passes the objects
    that an org made in a system package (CRX-1a), so a rule of a field that a
    later release makes stricter never refuses a stored one of them.

    *exports* is the ``exports`` list of the same manifest (BRAIN-9a). The sync
    stores nothing of it. It refuses an export of a field with a level.
    *reads* are the reads of the views of the same manifest, and *held* names the objects
    whose records the caller lifted in this transaction, both for :func:`_plan_levels`.

    *edits* lets a stored field take a change of :func:`safe_edit` in place (STU-MCP S3h).
    ⚠️ Only the publish of a Studio app sends it. A system package never does: after a roll
    back of the code, an older release would refuse the longer options, and the CRM would
    answer 503. Fence: ``test_only_the_publish_path_sends_edits``.

    Answers None when the bound org holds no Studio package of the id, and the
    :class:`SyncResult` otherwise. It raises :class:`StoreBusy` when the org
    lock does not come in time.

    ⚠️ **The lock order.** The caller holds the ``apps`` row ``FOR UPDATE``
    (inside ``packages_store.publish_version``), and this call takes the org
    lock after it. :func:`define_object` takes them the other way, so a caller
    of it outside a publish can deadlock with a publish. This function is its
    one caller (``test_define_object_has_one_caller``).
    """
    who = _actor(actor)
    pid = _uuid(package_id, "package_id")
    if isinstance(objects, str | bytes | Mapping) or not isinstance(objects, Sequence):
        raise ObjectStoreError("objects must be a list of objects")
    await _lock_org(db)
    if (await db.execute(text(_PACKAGE_SQL), {"pid": pid})).first() is None:
        return None
    rows = await list_objects(db, pid)
    items, problems = await _plan_sync(db, rows, objects, keep, reads, held, exports, edits)
    if problems:
        raise ObjectsOutOfSync(problems)
    return await _apply_sync(db, who, pid, items)


# --- the delete of a package (A5c-1) ----------------------------------------
#
# ``packages_store.delete_package`` owns the delete. It locks the ``apps`` row
# FOR UPDATE, takes the org lock through :func:`lock_org`, and then calls
# :func:`purge_records` here, because this module holds all SQL of the four
# tables. The cascade from ``apps`` deletes the objects, the fields and the hot
# rows of the records that are left. So the purge is the only step whose size
# has no cap: a record count has no limit.

#: The most records that one step of a package delete removes.
PURGE_CHUNK = 500
#: A count of the records of one object stops past this number. The preview
#: of a delete shows "100,000 or more" for a larger object.
COUNT_CAP = 100_000
#: The longest run of the counts of one preview, in milliseconds: the deadline
#: of C1b. The route of a delete adds it once past its budget (A5c-1).
COUNT_TIMEOUT_MS = studio_query.TIMEOUT_MS
#: The longest run of one purge, in milliseconds. A caller can make it end
#: earlier with ``deadline``, and never later.
PURGE_TIMEOUT_MS = studio_query.TIMEOUT_MS

#: The objects of one package by name, with their field count and their record
#: count up to one past the cap (``:cap``). One statement for the package.
_PACKAGE_COUNTS_SQL = (
    "SELECT o.name, "
    "(SELECT count(*) FROM studio_object_fields f "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.object_id = o.id), "
    "(SELECT count(*) FROM (SELECT 1 FROM studio_records r "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.object_id = o.id LIMIT :cap) c) "
    f"FROM studio_objects o WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.package_id = CAST(:pid AS uuid) ORDER BY o.name"
)

#: The object names of one package, for the check of a later step (A5c-1).
_PACKAGE_OBJECT_NAMES_SQL = (
    "SELECT name FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) ORDER BY name"
)

#: The object ids of one package, in id order, for the purge.
_PACKAGE_OBJECT_IDS_SQL = (
    "SELECT id::text FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) ORDER BY id"
)

#: At most ``:n`` records of one object, and their hot rows by cascade. The
#: unique key ``(organization_id, object_id, id)`` serves the subselect.
#: ⚠️ The ids come from an ARRAY of a subselect that names no outer column, so
#: Postgres runs it once (an InitPlan) and reads each record by its key. With
#: ``id IN (subselect)``, stale statistics after a bulk load made the planner
#: run the LIMIT again for each record of the object: 21.5 s for 500 of 60,000
#: records on the dev stack (2026-11-05). Fence:
#: ``test_r8_a_purge_after_a_bulk_load_reads_a_bounded_number_of_rows``.
_PURGE_SQL = (
    "DELETE FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND id = ANY(ARRAY(SELECT id FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "ORDER BY id LIMIT :n))"
)

#: OPM-1a. The mark of the purge path for the trigger ``studio_records_append_only``
#: (migration 562). It lets a delete of a record of an append-only object
#: through. ``set_config`` with ``true`` is local to the transaction, and the
#: store sets it back to ``off`` after each chunk. ⚠️ The setting is NOT a
#: privilege boundary: any SQL of the app role can set it. It only marks this
#: path, and the store refuses every other delete of such a record first.
_PURGE_ON_SQL = "SELECT set_config('studio.purge', 'on', true)"
_PURGE_OFF_SQL = "SELECT set_config('studio.purge', 'off', true)"

#: At most ``:n`` history rows of one object (C4a-1), by key as in
#: :data:`_PURGE_SQL`. The subselect needs no order, because each row goes.
#: The index ``(organization_id, object_id, record_id, id)`` serves it.
_PURGE_CHANGES_SQL = (
    "DELETE FROM studio_record_changes "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND id = ANY(ARRAY(SELECT id FROM studio_record_changes "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "LIMIT :n))"
)


@dataclass(frozen=True)
class ObjectCount:
    """The size of one object of a package, for the preview of a delete.

    ``records`` holds at most :data:`COUNT_CAP`. ``capped`` is True when the
    object holds more."""

    name: str
    fields: int
    records: int
    capped: bool


async def hot_room(db: Any) -> int:
    """The hot fields that the bound org can still add: :data:`MAX_HOT_PER_ORG`
    less the hot fields that it holds. Never below 0. One statement.

    ``packages_store._sync_system`` reads it under the org lock, so no other
    write changes the count before the sync (CRX 10f-1)."""
    return max(0, MAX_HOT_PER_ORG - await _org_hot(db))


async def lock_org(db: Any, *, wait_ms: int | None = None) -> None:
    """Take the advisory lock of the org with the bound of :func:`_lock_org`.

    The delete of a package (A5c-1) calls it right after it locks the
    ``apps`` row ``FOR UPDATE``: the one lock order. The lock holds to the end
    of the caller's transaction. Raises :class:`StoreBusy` at the bound.

    *wait_ms* is a shorter bound. The post of a web form passes one (WF-2c),
    because a visitor must not hold a pool connection while a publish runs. A
    write after it finds the lock held, so it waits no more."""
    await _lock_org(db, wait_ms=wait_ms)


async def lock_package(db: Any, package_id: str) -> bool:
    """STU-FILE Q2. The first two locks of :func:`lock_record`, for a write of a
    file row that names no record: the ``apps`` row of the package *package_id*
    ``FOR KEY SHARE``, then the org lock. False when the bound org holds no
    Studio package of the id, and then no org lock is held.

    The INSERT of a file row reads the ``apps`` row for its foreign key, so the
    row comes first here too, in the one lock order. The locks hold to the end
    of the caller's transaction. Raises :class:`StoreBusy` past the bound of a
    wait, and the caller's transaction stays usable. Fence:
    ``test_r8_an_upload_and_a_package_delete_never_deadlock``."""
    if not await _lock_org(db, share_package=_uuid(package_id, "package_id")):
        return False
    await _lock_org(db)
    return True


@asynccontextmanager
async def bounded_wait(db: Any, ms: int) -> AsyncIterator[None]:
    """Run the block with a LOCAL ``lock_timeout`` of *ms*, and put the old
    value back after it (A5c-1, the ``apps`` row of a delete step).

    A wait past the bound, or a deadlock at it, raises :class:`StoreBusy`.
    It reuses the statements and the codes of :func:`_lock_org`, but it opens
    no SAVEPOINT. So a busy wait aborts the caller's transaction, and the
    caller ends that transaction."""
    wait = await db.execute(text(_LOCK_WAIT_SQL), {"ms": str(ms)})
    old = str(wait.one()[0])
    try:
        yield
    except DBAPIError as exc:
        if _sqlstate(exc) in _BUSY_SQLSTATES:
            raise StoreBusy(_BUSY_MESSAGE) from None
        raise
    await db.execute(text(_LOCK_WAIT_BACK_SQL), {"ms": old})


def _deadline(ms: int = studio_query.TIMEOUT_MS, cap: float | None = None) -> float:
    """A deadline of *ms* from now, and never later than *cap* (a time of
    ``_clock``)."""
    end = float(_clock() + ms / 1000)
    return end if cap is None else min(end, float(cap))


async def object_names(db: Any, package_id: str) -> list[str]:
    """The names of the objects of the package *package_id* in the bound org,
    in name order (A5c-1). A later step of a delete compares them with the
    names of the preview that the member confirmed. One statement on the
    unique key of a name, under the 5 s deadline. A timeout raises
    :class:`StoreBusy`."""
    pid = _uuid(package_id, "package_id")
    try:
        async with _time_limit(db, _deadline(), _BUSY_MESSAGE) as timed:
            rows = (await timed.execute(text(_PACKAGE_OBJECT_NAMES_SQL), {"pid": pid})).all()
    except QueryError:
        raise StoreBusy(_BUSY_MESSAGE) from None
    return [str(r[0]) for r in rows]


async def package_counts(db: Any, package_id: str, *,
                         cap: int = COUNT_CAP) -> list[ObjectCount]:
    """The objects of the package *package_id* in the bound org, by name, with
    their field count and their record count up to *cap* (A5c-1).

    It checks no owner: the caller reads the package as its member first. The
    statement runs under the 5 s deadline of :func:`_time_limit`. A timeout
    raises :class:`StoreBusy`, and the caller's transaction stays usable."""
    pid = _uuid(package_id, "package_id")
    if isinstance(cap, bool) or not isinstance(cap, int) or cap < 1:
        raise ObjectStoreError("cap must be a whole number from 1")
    try:
        async with _time_limit(db, _deadline(COUNT_TIMEOUT_MS), _BUSY_MESSAGE) as timed:
            rows = (await timed.execute(
                text(_PACKAGE_COUNTS_SQL), {"pid": pid, "cap": cap + 1})).all()
    except QueryError:
        raise StoreBusy(_BUSY_MESSAGE) from None
    return [ObjectCount(name=str(r[0]), fields=int(r[1]), records=min(int(r[2]), cap),
                        capped=int(r[2]) > cap) for r in rows]


async def purge_records(db: Any, package_id: str, *, limit: int = PURGE_CHUNK,
                        deadline: float | None = None) -> int:
    """Delete at most *limit* records of the package *package_id*, and their
    hot rows by cascade (A5c-1). Answers the number of records deleted.

    ⚠️ The caller holds the ``apps`` row ``FOR UPDATE`` and then the org lock
    (:func:`lock_org`), in that order. Each record write takes the org lock,
    so no record of the package comes in while the caller holds it. So an
    answer below *limit* means that the package holds no record now.

    The statements run under one deadline of :data:`PURGE_TIMEOUT_MS`
    (:func:`_time_limit`), or under *deadline* (a time of ``_clock``) when it
    comes first. So the route of a delete keeps each purge inside its budget.
    A timeout rolls back this call only, deletes nothing, and raises
    :class:`StoreBusy`. A retry continues: nothing is lost. The purge runs no
    rule of an object, because each record of the package goes.

    OPM-1a: each chunk runs between :data:`_PURGE_ON_SQL` and
    :data:`_PURGE_OFF_SQL`, so the trigger lets the delete of a record of an
    append-only object through, and a later DELETE of the same transaction
    meets the trigger again. A failed chunk rolls back its SAVEPOINT, and that
    rolls the setting back too."""
    pid = _uuid(package_id, "package_id")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ObjectStoreError("limit must be a whole number from 1")
    left = limit
    try:
        async with _time_limit(db, _deadline(PURGE_TIMEOUT_MS, deadline),
                               _BUSY_MESSAGE) as timed:
            found = (await timed.execute(text(_PACKAGE_OBJECT_IDS_SQL), {"pid": pid})).all()
            for (oid,) in found:
                if left <= 0:
                    break
                await db.execute(text(_PURGE_ON_SQL))
                gone = await timed.execute(text(_PURGE_SQL), {"oid": str(oid), "n": left})
                await db.execute(text(_PURGE_OFF_SQL))
                left -= int(gone.rowcount or 0)
    except QueryError:
        raise StoreBusy(_BUSY_MESSAGE) from None
    return limit - left


async def purge_record_changes(db: Any, package_id: str, *, limit: int = PURGE_CHUNK,
                               deadline: float | None = None) -> int:
    """Delete at most *limit* rows of the change history of the package
    *package_id* (C4a-1). Answers the number of rows deleted.

    The delete of a package calls it before :func:`purge_records`, under the
    same locks, so no value of the package stays. The foreign key of the
    table to its object cascades too, but a chunk keeps each step inside its
    budget. An answer below *limit* means that the package holds no history
    row now. The deadline and a timeout work as in :func:`purge_records`."""
    pid = _uuid(package_id, "package_id")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ObjectStoreError("limit must be a whole number from 1")
    left = limit
    try:
        async with _time_limit(db, _deadline(PURGE_TIMEOUT_MS, deadline),
                               _BUSY_MESSAGE) as timed:
            found = (await timed.execute(text(_PACKAGE_OBJECT_IDS_SQL), {"pid": pid})).all()
            for (oid,) in found:
                if left <= 0:
                    break
                gone = await timed.execute(text(_PURGE_CHANGES_SQL),
                                           {"oid": str(oid), "n": left})
                left -= int(gone.rowcount or 0)
    except QueryError:
        raise StoreBusy(_BUSY_MESSAGE) from None
    return limit - left


async def create_record(db: Any, actor: str, object_id: str, data: Mapping[str, Any], *,
                        package_id: str, viewer: Viewer) -> Record | None:
    """Create one record of the object *object_id* of the package *package_id*.
    Answers None when the bound org holds no such object in that package.

    Each value is checked by ``studio_fields.validate_record``, and a bad one
    raises :class:`FieldError` with its field key. The record and its hot rows
    go in one statement. This is a batch of one, so a rule of the object runs,
    and a refusal raises
    :class:`~acb_common.studio_rules.ConstraintViolation`. The scope of
    *viewer* binds (C8a), and a refusal of it raises :class:`AccessDenied`.
    """
    who = _actor(actor)
    made = await _one_write(db, who, package_id, Write("create", object_id, data=data), viewer)
    return made if isinstance(made, Record) else None


def _check_viewer(viewer: Any) -> Viewer:
    """C8a. The viewer is a :class:`~acb_common.studio_access.Viewer`, which
    the caller builds from the session."""
    if not isinstance(viewer, Viewer):
        raise ObjectStoreError("viewer must be a Viewer of the session's member")
    return viewer


@dataclass(frozen=True)
class _View:
    """C8a. What one viewer reads of one object: the scope of the viewer's
    roles, the rules of the object, and the roll-up targets that it hides."""

    scope: Scope
    rules: tuple[Rule, ...] = ()
    tainted: frozenset[str] = frozenset()
    #: C4a-2. True when the viewer is the owner of the package, from the
    #: ``apps`` row. ``scope.open`` is True for an open object too.
    owner: bool = False
    #: SHARE-2b. The keys whose value leaves the answer of a viewer who has the
    #: right to it (``studio_access.withheld_keys``). They never sit behind
    #: ``scope.open``, and they never decide a write.
    withheld: frozenset[str] = frozenset()
    #: SHARE-2b. The restricted keys. Each query on one is refused to each
    #: viewer, the owner too (:func:`_refuse_query_key`).
    restricted: frozenset[str] = frozenset()
    #: SHARE-2c. The withheld keys that read :data:`MARK` (``studio_access.marked_keys``).
    marked: frozenset[str] = frozenset()

    def hidden(self, data: Mapping[str, Any]) -> frozenset[str]:
        """The keys hidden on the record *data*, with each formula that reads one."""
        if self.scope.open and not self.tainted and not self.withheld:
            return frozenset()
        return with_formulas(
            self.scope.hidden_for(data) | self.tainted | self.withheld, self.rules)

    def maybe_hidden(self) -> frozenset[str]:
        """The keys that a filter and a sort refuse, and that no answer promises."""
        return with_formulas(
            self.scope.maybe_hidden() | self.tainted | self.withheld, self.rules)

    def no_right(self) -> frozenset[str]:
        """SHARE-2b. :meth:`maybe_hidden` by the right alone. It decides a write:
        a value that only the surface withholds blocks none."""
        return with_formulas(self.scope.maybe_hidden() | self.tainted, self.rules)

    def no_right_on(self, data: Mapping[str, Any]) -> frozenset[str]:
        """SHARE-2b. :meth:`hidden` by the right alone, on the record *data*. It
        decides a write, as :meth:`no_right` does."""
        return with_formulas(self.scope.hidden_for(data) | self.tainted, self.rules)

    def shown(self, record: Record) -> Record:
        """*record* with each hidden key gone. SHARE-2c: a restricted value that
        the viewer has the right to reads :data:`MARK` on ``chat``."""
        hidden = self.hidden(record.data)
        if not hidden:
            return record
        marks = self.marked and self.marked - self.no_right_on(record.data)
        return replace(record, data={k: _mark(v) if k in marks else v
                                     for k, v in record.data.items()
                                     if k not in hidden or k in marks})

    def page_keys(self, rec: Record | None) -> tuple[frozenset[str], frozenset[str]]:
        """The keys that the history of *rec* hides, and the keys that it marks
        (SHARE-2c). *rec* is None for a deleted record."""
        hidden, denied = self.maybe_hidden(), self.no_right()
        if rec is not None:
            hidden, denied = hidden | self.hidden(rec.data), denied | self.no_right_on(rec.data)
        marks = self.marked - denied
        return hidden - marks, marks


def _mark(value: Any) -> Any:
    """SHARE-2c. What a chat reads for a restricted *value*. No value stays none."""
    return None if value is None else MARK


def _levels(raw: Any) -> dict[str, str]:
    """SHARE-2b. The level of each sensitive field of the column
    :data:`_LEVELS_OF_O`. A level that this code does not know is
    ``restricted``, and ``normal`` is left out."""
    return {str(k): level for k, v in (_json(raw) or {}).items()
            if (level := stored_level(v)) is not None}


def field_levels(raw: Any) -> dict[str, str]:
    """SHARE-2c. The level of each field of the column :func:`field_levels_sql`. A
    level that this code does not know is ``restricted``."""
    return {str(k): stored_level(v) or NORMAL for k, v in (_json(raw) or {}).items()}


async def _tainted(db: Any, pid: str, rules: Sequence[Rule], viewer: Viewer, owner: bool,
                   levels: Mapping[str, str]) -> tuple[frozenset[str], frozenset[str]]:
    """The roll-up and lookup (C19) targets of an object with *rules* that
    *viewer* may not read (C8a), and the ones that are withheld (SHARE-2b,
    ``studio_access.rollup_withheld``). One statement, only for a roll-up or a
    lookup and a viewer who is not the owner. A source that the package no
    longer holds hides the target. SHARE-2c: the owner on ``chat`` pays the
    statement too, for a target with a level in *levels*. No other surface needs
    it, because the level of the target decides there."""
    names = sorted({str(r.source) for r in rules
                    if r.kind in (ROLLUP, LOOKUP) and r.source is not None})
    if not names or (owner and (viewer.surface != SURFACE_CHAT or not any(
            r.kind in (ROLLUP, LOOKUP) and r.target in levels for r in rules))):
        return frozenset(), frozenset()
    rows = (await db.execute(text(_SOURCE_ACCESS_SQL), {"pid": pid, "names": names})).all()
    # Fix round 2 (P1-B): the source view runs the formulas of the source, so a
    # roll-up of a formula of a hidden key is hidden too.
    # SHARE-1a: a source with other grants than the installed version is closed.
    sources: dict[str, Scope] = {}
    kept: dict[str, frozenset[str]] = {}
    for r in rows:
        grants, found = stored_access(_json(r[1])), _levels(r[3])
        sources[str(r[0])] = source_scope(grants, viewer, name=str(r[0]), sensitive=found,
                                          rules=stored_rules(_json(r[2])))
        kept[str(r[0])] = withheld_keys(found, viewer.surface, owner=owner,
                                        is_open=grants is None)
    hidden = frozenset() if owner else rollup_hidden(rules, sources)
    return hidden, rollup_withheld(rules, kept)


async def _build_view(db: Any, pid: str, viewer: Viewer, scope: Scope, *,
                      rules: tuple[Rule, ...], owner: bool, is_open: bool,
                      levels: Mapping[str, str]) -> _View:
    """SHARE-2b. The ONE place that builds a :class:`_View`. *scope* comes from
    ``scope_for`` with the keys of *levels*, the stored level of each sensitive
    field. *is_open* is True for an object with no ``access``."""
    tainted, kept = await _tainted(db, pid, rules, viewer, owner, levels)
    return _View(scope, rules, tainted, owner,
                 kept | withheld_keys(levels, viewer.surface, owner=owner, is_open=is_open),
                 frozenset(k for k, level in levels.items() if level == RESTRICTED),
                 marked_keys(levels, viewer.surface, is_open=is_open))


async def _view(db: Any, oid: str, pid: str, viewer: Viewer) -> _View | None:
    """The view of *viewer* on the object *oid* of the package *pid*, or None
    when the package holds no such object. The owner comes from the ``apps``
    row of the package, never from the caller.

    SHARE-1a: for a viewer of an install, the grants of this statement must
    equal the installed ones, else :class:`AccessChanged` leaves the read."""
    row = (await db.execute(text(_VIEW_SQL), {"oid": oid, "pid": pid})).first()
    if row is None:
        return None
    owner = row[2] is not None and str(row[2]) == viewer.email
    rules = stored_rules(_json(row[0]))
    grants, levels = stored_access(_json(row[1])), _levels(row[4])
    scope = scope_for(grants, viewer, owner=owner, rules=rules, sensitive=levels,
                      name=None if viewer.installed is None else str(row[3]))
    return await _build_view(db, pid, viewer, scope, rules=rules, owner=owner,
                             is_open=grants is None, levels=levels)


async def query_hidden_keys(db: Any, *, package_id: str, object_id: str,
                            viewer: Viewer) -> frozenset[str] | None:
    """C8a, for a saved view (AF-10a). The keys of the object *object_id*
    that *viewer* may not name in a filter, a sort or a column: the keys that
    *viewer* has no right to (``_View.no_right``). A viewer whose
    roles read no record of the object gets each key of the object. Answers
    None when the package holds no such object. The owner gets an empty set.

    ⚠️ SHARE-2c: it answers for NAMES only, so the surface decides nothing here. A
    filter of a saved view also holds a VALUE. ``views_store`` reads the levels
    (:func:`field_levels_sql`), and ``routes/studio/views.py`` drops each condition
    on a sensitive field, for the owner too.

    It reads no record. Its caller is ``routes/studio/views.py``, which drops
    each part of a saved view that names one of these keys."""
    who = _check_viewer(viewer)
    oid, pid = _uuid(object_id, "object_id"), _uuid(package_id, "package_id")
    view = await _view(db, oid, pid, who)
    if view is None:
        return None
    if not view.scope.reads:
        return frozenset(f.key for f in await _fields(db, oid))
    return view.no_right()


def _scoped(sql: str, scoped_sql: str, scope: Scope, binds: dict[str, Any]) -> str:
    """*scoped_sql* with the binds of the row rule when one binds *scope*,
    else *sql*."""
    if not scope.row_bound:
        return sql
    binds["akeys"] = list(scope.where_keys)
    binds["me"] = scope.me
    return scoped_sql


async def get_record(db: Any, object_id: str, record_id: str, *,
                     package_id: str, viewer: Viewer,
                     budget_s: float | None = None) -> Record | None:
    """The record *record_id* of the object *object_id* of the package
    *package_id*, or None.

    C8a: a record that the row rule of *viewer* does not read answers None, as
    a record that is not there does, and each hidden key leaves the answer.

    OPM-1c: with *budget_s*, the read runs under that deadline in seconds, as
    in :func:`query_records`, and never above
    :data:`~acb_common.studio_query.TIMEOUT_MS`. A budget of 0 or less refuses
    with ``query_timeout`` before any statement. Without it, the read is as before."""
    if budget_s is None:
        view, rec = await _read_record(db, object_id, record_id, package_id=package_id,
                                       viewer=viewer)
    else:
        span = min(studio_query.TIMEOUT_MS / 1000, max(0.0, float(budget_s)))
        if span <= 0:
            raise QueryError(studio_query.TIMEOUT, _TIMEOUT_MESSAGE)
        async with _time_limit(db, _clock() + span) as timed:
            view, rec = await _read_record(timed, object_id, record_id,
                                           package_id=package_id, viewer=viewer)
    return None if view is None or rec is None else view.shown(rec)


#: D13c. The narrowest reader of a member: no role and no address of a real
#: member (``.invalid`` is a reserved name). It reads an open object, and no
#: record of an object with ``access``. The render reads the relation titles
#: as this reader, so a PDF names a related record only when every member may
#: read it. SHARE-2c: a PDF is an export, so it holds no sensitive value.
ANY_READER = Viewer("any-reader@studio.invalid", surface=SURFACE_EXPORT)


def object_scope(viewer: Viewer, obj: StudioObject) -> Scope:
    """SHARE-1f. The scope of *viewer*, who does not own the app, on the STORED
    object row *obj*, as the store builds it for a read and a write. Raises
    ``AccessChanged`` when the stored grants differ from the installed ones.
    It runs no statement. ``viewer.can_do`` and the upload ask it."""
    return scope_for(obj.access, viewer, owner=False, rules=obj.constraints, name=obj.name,
                     sensitive={f.key for f in obj.fields if f.level != NORMAL})


def source_scopes(viewer: Viewer, rows: Sequence[StudioObject]) -> dict[str, Scope]:
    """SHARE-1f. The scope of *viewer* on each object of *rows* that a roll-up or a
    lookup of the package reads, as :func:`_tainted` builds it. It runs no
    statement. Build it once for :func:`create_never_saves` of each object."""
    read = {str(r.source) for o in rows for r in o.constraints if r.kind in (ROLLUP, LOOKUP)}
    return {o.name: source_scope(o.access, viewer, name=o.name, rules=o.constraints,
                                 sensitive={f.key for f in o.fields if f.level != NORMAL})
            for o in rows if o.name in read}


def unread_keys(obj: StudioObject, scope: Scope, rows: Sequence[StudioObject],
                sources: Mapping[str, Scope]) -> frozenset[str]:
    """SHARE-1f-2. The keys of *obj* that some record hides from a viewer who does not
    own the app, on the surface ``app``, or each key when the viewer reads no record.
    The arguments are those of :func:`create_never_saves`. It asks
    ``_View.maybe_hidden``, so it holds no rule of its own. It runs no statement."""
    if not scope.reads:
        return frozenset(f.key for f in obj.fields)

    def withheld(one: StudioObject) -> frozenset[str]:
        return withheld_keys({f.key: f.level for f in one.fields if f.level != NORMAL},
                             SURFACE_APP, owner=False, is_open=one.access is None)

    rules = tuple(obj.constraints)
    kept = rollup_withheld(rules, {o.name: withheld(o) for o in rows if o.name in sources})
    return _View(scope, rules, rollup_hidden(rules, sources),
                 withheld=kept | withheld(obj)).maybe_hidden()


def create_never_saves(obj: StudioObject, scope: Scope, rows: Sequence[StudioObject],
                       sources: Mapping[str, Scope], known: frozenset[str],
                       link: str | None = None) -> bool:
    """SHARE-1f. True when the store refuses EACH create of a viewer on *obj*,
    whatever the body holds. *scope* is :func:`object_scope`, *rows* are the
    stored objects of the package, and *sources* is :func:`source_scopes`. *known*
    holds the keys of the installed version. It runs no statement, and it asks the
    helpers of :func:`_apply_write`. Three cases:

    * A required field that no write of the viewer sets, that a rule over unread
      data blocks, or that is not in *known*, and that the store does not fill. The
      store fills an initial state, an autonumber, a filled and a computed field.
    * No write grant reads the new record, because the viewer cannot set the
      person field of any ``where``.
    * A tainted rule reads a value that the store fills (:func:`_sent` and
      :func:`_lookup_pins`).

    SHARE-1f-2. With *link*, the create is a new line of a save (C13), and *link* is
    the field that names its parent. The store fills *link* after the check of a
    hidden key. So only a key that each write grant hides stops it.

    ⚠️ Not covered: a key that is blocked through a roll-up of a parent object
    (:func:`_block_children`)."""
    rules = tuple(obj.constraints)
    filled_link = set() if link is None else {link}
    hidden = with_formulas(scope.maybe_hidden() | rollup_hidden(rules, sources), rules)
    readers = [r for o in rows for r in o.constraints if r.kind == ROLLUP and r.source == obj.name]
    held = _Held(obj.name, list(obj.fields), rules, scope=scope,
                 blocked=blocked_keys(scope, rules, hidden, readers),
                 taint=tainted_rules(scope, rules, hidden))
    filled = {**with_initial(rules, {}), **{
        f.key: True for f in (*autonumber_fields(obj.fields), *filled_fields(obj.fields))}}
    if filled_link & scope.write_hides():
        return True
    if (_sent(held, {}) | _lookup_pins(held, filled) | filled_link) & held.blocked:
        return True
    stops = scope.closed_keys() | held.blocked
    if not scope.write_all and stops.issuperset(scope.write_keys):
        return True
    return any(f.required and f.lines is None and f.key not in filled_link
               and (f.key in stops or f.key not in known)
               and f.key not in held.computed and f.key not in filled for f in obj.fields)


async def reader_hidden_keys(db: Any, *, package_id: str, object_id: str) -> frozenset[str] | None:
    """D13c. Each key of the object *object_id* that SOME reader may not see
    on SOME record, or None when the package holds no such object.

    The readers are :data:`ANY_READER` and a reader with each one role of the
    grants of the object. A reader with more roles sees more, never less. For
    each, the one rule of C8a decides: ``_View.maybe_hidden``, with the
    formula taint and the roll-up taint of that reader (:func:`_tainted`). The
    answer is the union. A PDF that leaves these keys out shows no reader a
    value that the reader may not see, whoever opens the file. The owner
    passes no rule, so no owner view is in the union. SHARE-2c: each reader has
    the surface ``export``, so each sensitive key is in the union."""
    oid, pid = _uuid(object_id, "object_id"), _uuid(package_id, "package_id")
    row = (await db.execute(text(_VIEW_SQL), {"oid": oid, "pid": pid})).first()
    if row is None:
        return None
    rules = stored_rules(_json(row[0]))
    grants, levels = stored_access(_json(row[1])), _levels(row[4])
    roles = sorted({g.role for g in grants or ()})
    out: frozenset[str] = frozenset()
    for one in ((), *((r,) for r in roles)):
        reader = Viewer(ANY_READER.email, roles=frozenset(one), surface=SURFACE_EXPORT)
        scope = scope_for(grants, reader, owner=False, rules=rules, sensitive=levels)
        view = await _build_view(db, pid, reader, scope, rules=rules, owner=False,
                                 is_open=grants is None, levels=levels)
        out |= view.maybe_hidden()
    return out


async def _read_record(db: Any, object_id: str, record_id: str, *, package_id: str,
                       viewer: Viewer) -> tuple[_View | None, Record | None]:
    """The one gate of a record read (C8a): the view of *viewer*, and the
    record with each value, or None when the row rule of *viewer* does not
    read it or it is not there. The view is None when the package holds no
    such object, or when the viewer reads no record of it. The caller hides
    the keys. :func:`get_record` and :func:`list_record_changes` call it."""
    who = _check_viewer(viewer)
    oid = _uuid(object_id, "object_id")
    binds = {"oid": oid, "rid": _uuid(record_id, "record_id"),
             "pid": _uuid(package_id, "package_id")}
    view = await _view(db, oid, binds["pid"], who)
    if view is None or not view.scope.reads:
        return None, None
    sql = _scoped(_GET_RECORD_SQL, _GET_RECORD_SCOPED_SQL, view.scope, binds)
    row = (await db.execute(text(sql), binds)).first()
    return view, None if row is None else _record(row)


#: The history row of the write that caused a workflow run, as the history
#: shows it to a strict viewer (D22c-1). ``routes/workflows/record_runs.py``
#: puts it in its WHERE on ``workflow_runs``, with the binds ``rec``,
#: ``since`` and ``keys``. The org comes from the bound session. It lives
#: here because only this module holds SQL
#: on ``studio_record_changes``. It is the predicate of the history page.
RUN_CHANGE_SHOWN_SQL = f"""EXISTS (
                SELECT 1 FROM studio_record_changes c
                 WHERE c.organization_id = {_BOUND_ORG}
                   AND c.record_id = CAST(:rec AS uuid)
                   AND c.id = workflow_runs.change_id
                   AND (CAST(:since AS bigint) IS NULL OR c.id >= CAST(:since AS bigint))
                   AND (c.op <> 'update'
                        OR jsonb_exists_any(c.changes, CAST(:keys AS text[]))))"""


@dataclass(frozen=True)
class RecordGate:
    """D22c-1. What a viewer reads of the runs of one record: the two cuts of
    :func:`list_record_changes`, for a read that holds no value. A run is cut
    by the history row of the write that caused it (fix round 3).

    ``live`` is False for a deleted record, which only the owner reads.
    ``strict`` is False for the owner and for a viewer with no hidden key and
    no row rule: that viewer reads each run. For a strict viewer, ``shown``
    holds the keys that the history shows, ``timers`` the timers whose fields
    are shown, and ``since`` the id of the scope start change of a row rule,
    or None."""

    live: bool
    strict: bool = False
    shown: frozenset[str] = frozenset()
    timers: frozenset[str] = frozenset()
    since: int | None = None


async def record_gate(db: Any, object_id: str, record_id: str, *, package_id: str,
                      viewer: Viewer,
                      only: Collection[str] | None = None) -> RecordGate | None:
    """D22c-1. The gate and the cuts of a read about one record that holds no
    value of it, such as its runs. It is the gate of
    :func:`list_record_changes`, with the same two cuts: the hide and the scope
    start. *only* narrows the keys, as for the history (J2a). Answers None when
    the viewer may not read the record. A bad id raises
    :class:`ObjectStoreError` before the first statement.

    **Strict.** A viewer with a hidden key, with *only*, or that a row rule
    binds. The owner and each other viewer read each run.

    **The hide.** The same hidden set and the same shown keys as the history
    (``maybe_hidden``, ``hidden`` and :func:`_history_shown`). The reader
    applies them to the history row of the run, with the predicate of
    ``_CHANGES_PAGE_SQL``. A timer shows when its due field and its pause
    field are shown.

    **The scope start.** The change id of :func:`_scope_start`. The reader
    shows a run only when its change id is at or after it, as the history
    shows each row from that id on."""
    view, rec = await _read_record(db, object_id, record_id, package_id=package_id,
                                   viewer=viewer)
    if view is None or (rec is None and not view.owner):
        return None
    oid, rid = _uuid(object_id, "object_id"), _uuid(record_id, "record_id")
    hidden, _ = view.page_keys(rec)
    if not hidden and only is None and not view.scope.row_bound:
        return RecordGate(rec is not None)
    shown = _history_shown(await _fields(db, oid), hidden)
    if only is not None:
        shown &= frozenset(only)
    timers = frozenset(
        r.name for r in view.rules if r.kind == TIMER and r.field in shown
        and (r.pause is None or r.pause.field in shown))
    boundary = await _scope_start(db, view, oid, rid)
    return RecordGate(rec is not None, True, shown, timers, boundary)


async def lock_record(db: Any, object_id: str, record_id: str, *, package_id: str,
                      viewer: Viewer, updated_at: datetime) -> Record | None:
    """D13c. Lock the record *record_id* of the object *object_id* for a
    write, and check that it did not change. A twin of :func:`_read_record`.

    ⚠️ SHARE-2c: it returns the RAW values, with each hidden and each sensitive one.
    No answer may hold them. Read the record with :func:`get_record` for an answer.

    ⚠️ **The one lock order:** the ``apps`` row ``FOR KEY SHARE``, then the
    org lock (:func:`_lock_org`), then the object row (``_SHARE_OBJECT_SQL``),
    then the record row ``FOR NO KEY UPDATE`` with the row rule of *viewer*.
    The render puts a ``studio_record_files`` row, whose foreign key takes the
    ``apps`` row ``FOR KEY SHARE``. A publish holds that row ``FOR UPDATE`` and
    then takes the org lock. So the ``apps`` row comes first here, and the
    render waits at it while a publish runs. Fence:
    ``test_studio_document_render_r8.py``
    (``test_r8_a_holder_of_the_apps_row_takes_the_org_lock_while_a_render_waits``).

    Answers None when the package, the object or the record is not there, or
    when *viewer* cannot read the record now. Raises :class:`RecordChanged`
    when the ``updated_at`` of the record is not *updated_at*, the value that
    the caller read before it. Raises :class:`StoreBusy` past the bound of a
    lock wait. The locks hold to the end of the caller's transaction, and the
    caller's batch takes them again with no wait."""
    who = _check_viewer(viewer)
    oid = _uuid(object_id, "object_id")
    binds = {"oid": oid, "rid": _uuid(record_id, "record_id"),
             "pid": _uuid(package_id, "package_id")}
    # The apps row first, with the bound of the org lock (a publish may hold it).
    if not await _lock_org(db, share_package=binds["pid"]):
        return None
    await _lock_org(db)
    if (await db.execute(text(_SHARE_OBJECT_SQL),
                         {"oid": oid, "pid": binds["pid"]})).first() is None:
        return None
    view = await _view(db, oid, binds["pid"], who)
    if view is None or not view.scope.reads:
        return None
    sql = _scoped(_LOCK_RECORD_SQL, _LOCK_RECORD_SCOPED_SQL, view.scope, binds)
    row = (await db.execute(text(sql), binds)).first()
    if row is None:
        return None
    rec = _record(row)
    if rec.updated_at != updated_at:
        raise RecordChanged("This record changed after it was read. Make the PDF again.")
    return rec


@dataclass(frozen=True)
class RecordChange:
    """One row of the change history of a record, as a viewer reads it (C4a-2).

    ``changes`` holds ``{key: {"old": ..., "new": ...}}`` with only the keys
    that the viewer may read. ``actor`` is the address of the member who
    wrote, or None for a viewer of an install."""

    id: int
    op: str
    actor: str | None
    via_kind: str | None
    via_id: str | None
    changes: dict[str, Any]
    at: datetime


@dataclass(frozen=True)
class ChangePage:
    """One page of the change history of a record, oldest first (C4a-2).
    ``next`` is the id to send as ``after`` for the next page, or None when
    the page holds the last row."""

    changes: tuple[RecordChange, ...]
    next: int | None

    def without_writer(self) -> ChangePage:
        """The page with no actor and no ``via`` (J2a: a viewer of an install),
        as ``InstalledApp.project_record`` drops the writer."""
        return ChangePage(tuple(replace(r, actor=None, via_kind=None, via_id=None)
                                for r in self.changes), self.next)


def _history_bound(value: Any, what: str, low: int, high: int) -> int:
    """*value* as a whole number from *low* to *high*. A bool is no number."""
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ObjectStoreError(f"{what} must be a whole number from {low} to {high}")
    return value


def _history_shown(fields: Sequence[FieldSpec], hidden: frozenset[str]) -> frozenset[str]:
    """The keys of the history that a viewer reads (C4a-2): each field of the
    object that *hidden* does not hold and whose type
    ``studio_fields.HISTORY_DECISION`` shows. A key with no field now, or a
    type with no decision, is dropped (fail closed)."""
    return frozenset(f.key for f in fields if f.key not in hidden
                     and HISTORY_DECISION.get(f.type) == HISTORY_VALUES)


async def _scope_start(db: Any, view: _View, oid: str, rid: str) -> int | None:
    """C4a-2 fix round 1. For a viewer that a row rule binds, the id of the
    last change of a key that its row rules read, or None. Before that change
    the record may have been in the rows of another person, so the viewer
    reads the history from that change on. Each other viewer gets None."""
    if not view.scope.row_bound:
        return None
    found = (await db.execute(text(_CHANGES_SCOPE_START_SQL), {
        "oid": oid, "rid": rid, "wkeys": list(view.scope.where_keys)})).first()
    return None if found is None or found[0] is None else int(found[0])


def _change(row: Any, shown: frozenset[str], boundary: int | None,
            marks: frozenset[str] = frozenset()) -> RecordChange:
    """One row of the page with only the keys of *shown*. An update of the id
    *boundary* shows only the new values: the old ones are of the time before
    the record came into the scope of the viewer. A create has no old value.
    SHARE-2c: each value of a key of *marks* reads :data:`MARK`."""
    changes = {k: v if k not in marks else {
        side: _mark(one) for side, one in (v if isinstance(v, dict) else {}).items()}
        for k, v in (_json(row[5]) or {}).items() if k in shown}
    if boundary is not None and int(row[0]) == boundary and str(row[1]) == "update":
        changes = {k: {"new": v.get("new") if isinstance(v, dict) else None}
                   for k, v in changes.items()}
    return RecordChange(int(row[0]), str(row[1]), str(row[2]), _opt(row[3]), _opt(row[4]),
                        changes, row[6])


async def list_record_changes(db: Any, object_id: str, record_id: str, *, package_id: str,
                              viewer: Viewer, limit: int | None = None,
                              after: int | None = None,
                              only: Collection[str] | None = None) -> ChangePage | None:
    """The change history of the record *record_id*, oldest first, one page of
    at most *limit* rows with an id past *after* (C4a-2). Answers None when
    the viewer may not read the history. *only* narrows the keys further (J2a:
    the fields of the installed version).

    **The gate is the gate of a get.** :func:`_read_record` decides, with the
    row rule of *viewer*. A record that the viewer cannot read answers None,
    as :func:`get_record` does. **A deleted record** has no row, so no row
    rule can run on it. Only the owner of the package reads its history, and
    each other viewer gets None (fail closed).

    **The hide.** The store keeps each value, and this reader drops each key
    that some grant of the viewer may hide (``maybe_hidden``) or that the
    record hides now, with each formula that reads one. An old value can come
    from a time when other grants read the record, so the reader takes the
    wider set, and it can hide more than a get. It drops too each key with no
    field now, and each type that ``HISTORY_DECISION`` does not show. **The
    statement** leaves out each update that changed no shown key, so the page
    holds *limit* rows until the history ends, and ``next`` is always the id
    of a row of the page. A create or a delete stays, also with no shown key:
    it shows only that the record exists, and the viewer reads the record or
    owns the package.

    **The scope start (fix round 1).** A viewer that a row rule binds reads
    from the last change of a key that its row rules read, and that row shows
    only the new values. So a viewer who got a record by a move never reads
    the values of the time before the move. The owner and a viewer who reads
    each record read the whole history."""
    size = _history_bound(studio_query.DEFAULT_LIMIT if limit is None else limit,
                          "limit", 1, PAGE_MAX)
    start = _history_bound(0 if after is None else after, "after", 0, 2**63 - 1)
    view, rec = await _read_record(db, object_id, record_id, package_id=package_id,
                                   viewer=viewer)
    if view is None or (rec is None and not view.owner):
        return None
    oid, rid = _uuid(object_id, "object_id"), _uuid(record_id, "record_id")
    hidden, marks = view.page_keys(rec)
    shown = _history_shown(await _fields(db, oid), hidden)
    if only is not None:
        shown &= frozenset(only)
    boundary = await _scope_start(db, view, oid, rid)
    if boundary is not None:
        start = max(start, boundary - 1)
    rows = (await db.execute(text(_CHANGES_PAGE_SQL), {
        "oid": oid, "rid": rid, "after": start, "keys": sorted(shown), "n": size + 1})).all()
    if rec is None and not rows and start == 0:
        # The owner names a record that never had a change: not found.
        return None
    page = rows[:size]
    return ChangePage(tuple(_change(r, shown, boundary, marks) for r in page),
                      int(page[-1][0]) if len(rows) > size else None)


def _opt(value: Any) -> str | None:
    return None if value is None else str(value)


#: REL-R1. A page names at most this many relation targets. Later ids get None.
RELATION_NAMES_CAP = 200


async def record_titles(db: Any, object_id: str, ids: Sequence[str], *, package_id: str,
                        viewer: Viewer, only_keys: Collection[str] | None = None,
                        budget_s: float | None = None) -> dict[str, str | None]:
    """REL-R1. The title of each record in *ids* of the object *object_id* of
    the package *package_id*, as *viewer* may read it. The key is the id as the
    caller gave it. The value is None when the viewer may not read the record,
    when the record is not there, when the id is no UUID, when the viewer's
    ``hide`` hides the title field, or when the id is past the first
    :data:`RELATION_NAMES_CAP` distinct ids. A hidden record and a missing one
    look the same, so the answer is no oracle for an id. SHARE-2b: a sensitive
    title field names each record that the viewer reads by its id, for each
    viewer (``studio_fields.record_title``).

    The page costs a constant count of statements: the view, the fields and one
    read of the records. The view and the row rule are those of
    :func:`get_record`. A record with no title text is named by its id, as the
    client does. *only_keys* limits the fields to the keys that an installed
    version declares (J2a), so its title key is the one of that version.

    The statements run in a SAVEPOINT under one deadline (:func:`_time_limit`),
    as in :func:`query_records`. *budget_s* is a lower deadline in seconds. A
    timeout raises ``query_timeout``, and a database error raises. Both roll
    back the SAVEPOINT only, so the caller's transaction stays usable."""
    who = _check_viewer(viewer)
    oid, pid = _uuid(object_id, "object_id"), _uuid(package_id, "package_id")
    wanted = list(dict.fromkeys(str(i) for i in ids))[:RELATION_NAMES_CAP]
    out: dict[str, str | None] = dict.fromkeys((str(i) for i in ids), None)
    by_uuid: dict[str, list[str]] = {}
    for given in wanted:
        try:
            by_uuid.setdefault(_uuid(given, "record_id"), []).append(given)
        except ObjectStoreError:
            continue  # not a UUID: no record can have it, so no statement
    if not by_uuid:
        return out
    span = studio_query.TIMEOUT_MS / 1000
    if budget_s is not None:
        span = min(span, max(0.0, float(budget_s)))
    async with _time_limit(db, _clock() + span) as timed:
        view = await _view(timed, oid, pid, who)
        if view is None or not view.scope.reads:
            return out
        fields = [f for f in await _fields(timed, oid) if only_keys is None or f.key in only_keys]
        binds: dict[str, Any] = {"oid": oid, "pid": pid, "rids": sorted(by_uuid)}
        sql = _scoped(_GET_RECORDS_SQL, _GET_RECORDS_SCOPED_SQL, view.scope, binds)
        rows = (await timed.execute(text(sql), binds)).all()
    key = title_key_of(fields)
    if any(f.key == key and f.level != NORMAL for f in fields):
        key = None  # SHARE-2b: the title is the id, so no value leaves
    for row in rows:
        rec = _record(row)
        if key is not None and key in view.hidden(rec.data):
            continue  # the viewer may not read the title: the same None
        title = record_title(fields, rec.data) or rec.id
        for given in by_uuid.get(str(uuid.UUID(rec.id)), ()):
            out[given] = title
    return out


@dataclass(frozen=True)
class RecordPlace:
    """BRAIN-7. Where a record lives. Ids and the object name only."""

    record_id: str
    object_id: str
    object_name: str
    package_id: str


#: The table of each core target. Its row must be there, in the same org.
_CORE_TARGET_TABLES: dict[str, str] = {
    **dict(zip(CORE_CRM_TARGETS, ("crm_leads", "crm_contacts", "crm_companies", "crm_deals"),
               strict=True)),
    "task": "pm_tasks", "project": "pm_projects", "person": "people",
}


def relation_links_sql(target: str) -> str:
    """BRAIN-7. The ids of each record of the org ``:org``, and of the row of
    the core target *target* that a relation field of the record names. It
    reads ids and no text. The nightly sweep of the graph runs it
    (``kb_entities/graph.py``). It reads each spelling of the target. A bare
    name that is an object of the same app means that object, so it gives no
    row (``studio_fields.core_kind_of``). SHARE-2c: a sensitive field gives no
    row, and a level that this code does not know is sensitive."""
    spellings = (target, *(a for a, t in CORE_TARGET_ALIASES.items() if t == target))
    names = ", ".join(f"'{s}'" for s in spellings)
    own = ("" if target not in CORE_BARE_TARGETS else
           " AND NOT EXISTS (SELECT 1 FROM studio_objects o "
           "JOIN studio_objects d ON d.organization_id = o.organization_id "
           f"AND d.package_id = o.package_id AND d.name = '{target}' "
           "WHERE o.organization_id = f.organization_id AND o.id = f.object_id)")
    return (
        "SELECT r.id::text AS s, t.id::text AS t, 1 AS n FROM studio_object_fields f "
        "JOIN studio_records r ON r.organization_id = f.organization_id "
        "AND r.object_id = f.object_id "
        "CROSS JOIN LATERAL jsonb_array_elements(CASE jsonb_typeof(r.data -> f.key) "
        "WHEN 'array' THEN r.data -> f.key ELSE jsonb_build_array(r.data -> f.key) END) AS v(one) "
        f"JOIN {_CORE_TARGET_TABLES[target]} t ON t.organization_id = f.organization_id "
        "AND replace(t.id::text, '-', '') = replace(lower(v.one ->> 'id'), '-', '') "
        "WHERE f.organization_id = CAST(:org AS uuid) AND f.type = 'relation' "
        f"AND COALESCE(f.spec ->> 'sensitivity', '{NORMAL}') = '{NORMAL}' "
        f"AND f.spec ->> 'to' IN ({names}){own}")


async def record_places(db: Any, ids: Sequence[str]) -> list[RecordPlace]:
    """BRAIN-7. The place of each record id of the bound org, at most
    :data:`RELATION_NAMES_CAP`. It is no read of a record and no proof that a
    member may see one: the caller passes each place to
    :func:`read_records_by_id` with a viewer, after its own check of the app.
    Each id is a UUID that the caller checked."""
    rids = [_uuid(i, "record_id") for i in dict.fromkeys(ids)][:RELATION_NAMES_CAP]
    if not rids:
        return []
    rows = (await db.execute(text(_RECORD_PLACES_SQL), {"rids": rids})).all()
    return [RecordPlace(str(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows]


# --- the links of a CRM merge (BRAIN-12a) ----------------------------------------
#
# A merge of two CRM records moves each relation value that names the record that
# goes. The callers are ``routes/crm/merge.py``, in the transaction of the merge, and
# ``routes/crm/merge_links_repair.py``, the owner's repair of older merges (12c). The spec is ``project-docs/specs/ai_studio_rows/BRAIN-12.md``. No rule, no formula and no
# access rule runs, and no event starts, as for each other row that a merge moves.

#: The time of the count, and of the move, over all apps of the org. The Undo has twice
#: this time, so a merge that fits can go back on a slower box too.
CORE_LINK_BUDGET_S = 5.0
_NO_ROW_BY_ROW_SQL = (
    "SELECT set_config('enable_nestloop', 'off', true), set_config('jit', 'off', true)")
_CORE_LINK_TIMEOUT = ("The apps hold too many records to move their links in time. Try again in "
                      "a few minutes.")


def _core_link_fields(target: str) -> str:
    """Each relation field of the bound org that names *target*, by any spelling.
    A lines relation holds no value."""
    names = ", ".join(f"'{s}'" for s in (
        target, *(a for a, t in CORE_TARGET_ALIASES.items() if t == target)))
    return (
        "f AS MATERIALIZED (SELECT f.object_id, f.key, f.hot, o.append_only "
        "FROM studio_object_fields f JOIN studio_objects o "
        "ON o.organization_id = f.organization_id AND o.id = f.object_id "
        f"WHERE f.organization_id = {_BOUND_ORG} AND f.type = 'relation' "
        f"AND f.spec ->> 'lines' IS NULL AND f.spec ->> 'to' IN ({names}))"
    )


#: The objects of the fields ``f``. Each step names them, so its time follows these objects
#: and not all the apps of the org. ⚠️ Keep such an array short. Where Postgres uses no
#: index, it tests each row against each item. So no array of the records is here.
_CORE_LINK_OBJECTS = "ANY(ARRAY(SELECT f.object_id FROM f WHERE NOT f.append_only))"
#: The records of the fields ``f`` whose value holds the id ``:hex`` somewhere. It is a
#: quick first test on the text. The next step reads each item.
_CORE_LINK_ROWS = (
    "FROM f JOIN studio_records r "
    f"ON r.organization_id = {_BOUND_ORG} AND r.object_id = f.object_id "
    "AND r.object_id = ANY(ARRAY(SELECT f.object_id FROM f)) "
    "AND replace(lower((r.data -> f.key)::text), '-', '') LIKE '%' || :hex || '%' "
)
#: The items of one value, and whether each one names ``:hex``. The fold of the id is
#: the one of :func:`relation_links_sql`, so capitals and an id with no dashes match.
_CORE_LINK_ITEMS = (
    "(SELECT v.one, v.i, "
    "COALESCE(replace(lower(v.one ->> 'id'), '-', '') = :hex, false) AS hit "
    "FROM jsonb_array_elements(CASE jsonb_typeof(r.data -> f.key) WHEN 'array' "
    "THEN r.data -> f.key ELSE jsonb_build_array(r.data -> f.key) END) "
    "WITH ORDINALITY AS v(one, i))"
)


def _count_core_links_sql(target: str) -> str:
    return (
        f"WITH {_core_link_fields(target)} "
        "SELECT count(DISTINCT r.id) FILTER (WHERE NOT f.append_only), "
        f"count(DISTINCT r.id) FILTER (WHERE f.append_only) {_CORE_LINK_ROWS}"
        f"WHERE EXISTS (SELECT 1 FROM {_CORE_LINK_ITEMS} x WHERE x.hit)"
    )


def _move_core_links_sql(target: str) -> str:
    """The move, in one statement: the records, their hot rows and their history. With
    ``:only`` it changes at most ``n`` items of each named value, the last ones first.
    ``later`` of these items came with a later merge, and they stay for its Undo.
    A value past the size of a record stays as it is.

    ⚠️ No step joins ``hit`` or ``rec`` to another one of these sets. Postgres has no
    statistics on them, so it took a nested loop, and the time grew with the square of
    the links. Each step reads what it needs from the ``RETURNING`` of ``rec``."""
    return (
        f"WITH {_core_link_fields(target)}, "
        "w AS (SELECT * FROM jsonb_to_recordset(CAST(:only AS jsonb)) "
        "AS w(o uuid, c text, r uuid, n int, later int)), "
        "hit AS (SELECT r.object_id, r.id, f.key, f.hot, r.data -> f.key AS was, x.now, x.n "
        f"{_CORE_LINK_ROWS}"
        "LEFT JOIN w ON w.o = r.object_id AND w.c = f.key AND w.r = r.id "
        "CROSS JOIN LATERAL (SELECT CASE jsonb_typeof(r.data -> f.key) WHEN 'array' "
        "THEN jsonb_agg(z.now ORDER BY z.i) ELSE jsonb_agg(z.now) -> 0 END AS now, "
        "count(*) FILTER (WHERE z.moves) AS n FROM (SELECT y.i, y.moves, CASE WHEN y.moves "
        "THEN jsonb_build_object('id', CAST(:new AS text)) ELSE y.one END AS now FROM ("
        "SELECT x.one, x.i, x.hit AND (:every OR "
        "count(*) FILTER (WHERE x.hit) OVER (ORDER BY x.i DESC) <= "
        "LEAST(w.n, count(*) FILTER (WHERE x.hit) OVER () - w.later)) AS moves "
        f"FROM {_CORE_LINK_ITEMS} x) y) z) x "
        "WHERE NOT f.append_only AND x.n > 0 "
        "AND (:every OR w.r IS NOT NULL)), "
        "one AS (SELECT object_id, id, jsonb_object_agg(key, now) AS now, "
        "jsonb_object_agg(key, n) AS moved, array_agg(key) FILTER (WHERE hot) AS hot, "
        "jsonb_object_agg(key, jsonb_build_object('old', was, 'new', now)) AS changes "
        "FROM hit GROUP BY object_id, id), "
        "rec AS (UPDATE studio_records r SET data = r.data || one.now, updated_by = :actor, "
        f"updated_at = now() FROM one WHERE r.organization_id = {_BOUND_ORG} "
        f"AND r.object_id = {_CORE_LINK_OBJECTS} "
        "AND r.object_id = one.object_id AND r.id = one.id "
        f"AND octet_length((r.data || one.now)::text) <= {MAX_RECORD_BYTES} "
        "RETURNING r.object_id, r.id, one.moved, one.hot, one.changes), "
        "warm AS (UPDATE studio_record_hot t SET v_text = :new "
        "FROM rec CROSS JOIN LATERAL unnest(rec.hot) AS k(key) "
        f"WHERE t.organization_id = {_BOUND_ORG} AND t.object_id = {_CORE_LINK_OBJECTS} "
        "AND t.field_key = ANY(ARRAY(SELECT f.key FROM f WHERE f.hot)) "
        "AND t.object_id = rec.object_id AND t.record_id = rec.id "
        "AND t.field_key = k.key RETURNING 1), "
        "told AS (INSERT INTO studio_record_changes (object_id, record_id, op, actor, changes) "
        "SELECT object_id, id, 'update', :actor, changes FROM rec RETURNING 1) "
        "SELECT rec.object_id::text, m.key, rec.id::text, CAST(m.value AS int) "
        "FROM rec CROSS JOIN LATERAL jsonb_each_text(rec.moved) AS m(key, value) "
        "ORDER BY 1, 2, 3"
    )


@asynccontextmanager
async def _core_link_time(db: Any, budget: float) -> AsyncIterator[_Timed]:
    """The time limit, with nested loops and the compiler off for the statements inside.

    ⚠️ After a large import, the statistics of ``studio_records`` are old. Postgres then
    expects one record and takes a nested loop over thousands of them, so 2,500 links ran
    past 15 seconds. A hash join or a merge join reads each table once, with any
    statistics. A step that only a nested loop can do then has a fine of 1e10 in its price,
    and Postgres would compile the statement for that, so ``jit`` is off too. A failure
    rolls the SAVEPOINT back, and the settings with it. ⚠️ See :data:`_LATE_PLAN_SQL` for
    the binds."""
    async with _time_limit(db, _clock() + budget, _CORE_LINK_TIMEOUT) as timed:
        await timed.execute(text(_NO_ROW_BY_ROW_SQL), {})
        yield timed
        await timed.execute(text("SET LOCAL enable_nestloop TO DEFAULT"), {})
        await timed.execute(text(_LATE_PLAN_END_SQL), {})


def _crm_target(target: str) -> str:
    if target not in CORE_CRM_TARGETS:
        raise ObjectStoreError("target must be a CRM record kind")
    return target


async def count_core_links(db: Any, target: str, ident: str) -> tuple[int, int]:
    """BRAIN-12a. ``(moves, stays)``: the records of the bound org that link to the CRM
    record *ident*, and the ones of them that can never change (append-only). Counts
    only, over all apps, so it is for a CRM admin. Raises ``QueryError`` at
    :data:`CORE_LINK_BUDGET_S`."""
    sql, args = _count_core_links_sql(_crm_target(target)), {"hex": uuid.UUID(ident).hex}
    async with _core_link_time(db, CORE_LINK_BUDGET_S) as timed:
        row = (await timed.execute(text(sql), args)).one()
    return int(row[0]), int(row[1])


async def move_core_links(db: Any, actor: str, target: str, old: str, new: str, *,
                          only: Sequence[Mapping[str, Any]] | None = None,
                          later: Sequence[Mapping[str, Any]] = (),
                          ) -> list[dict[str, Any]]:
    """BRAIN-12a. Point each link to the CRM record *old* at *new*, in the bound org.

    It answers ``{"o": <object>, "c": <field key>, "ids": [<record>, ...]}`` for each
    field. A record is in ``ids`` once for each item that moved. *only* is such a list:
    the Undo gives it, and then no other link moves, and no more items than it names.
    *later* is such a list too (BRAIN-12d): what the later merges into the same record moved.
    That number of items stays, because their own Undo gives them back.

    A record of an append-only object stays. The history of each other record gets one
    row, with *actor*. It takes the org lock, as each write does, and the caller holds
    its CRM rows already. Raises :class:`StoreBusy`, and ``QueryError`` at
    :data:`CORE_LINK_BUDGET_S`, or at twice that time for an Undo."""
    who, sql = _actor(actor), _move_core_links_sql(_crm_target(target))
    held = Counter((m["o"], m["c"], rid) for m in later for rid in m["ids"])
    wanted = None if only is None else json.dumps([
        {"o": m["o"], "c": m["c"], "r": rid, "n": n, "later": held[(m["o"], m["c"], rid)]}
        for m in only for rid, n in Counter(m["ids"]).items()])
    budget = CORE_LINK_BUDGET_S * (1 if only is None else 2)
    await _lock_org(db)
    async with _core_link_time(db, budget) as timed:
        rows = (await timed.execute(text(sql), {
            "hex": uuid.UUID(old).hex, "new": str(uuid.UUID(new)), "actor": who,
            "only": wanted, "every": only is None})).all()
    out: dict[tuple[str, str], list[str]] = {}
    for oid, key, rid, n in rows:
        out.setdefault((oid, key), []).extend([rid] * int(n))
    return [{"o": oid, "c": key, "ids": ids} for (oid, key), ids in out.items()]


async def read_records_by_id(db: Any, object_id: str, ids: Sequence[str], *, package_id: str,
                             viewer: Viewer, budget_s: float) -> list[Record]:
    """BRAIN-7. The records *ids* of one object as *viewer* reads them, at
    most :data:`RELATION_NAMES_CAP`. The view and the row rule are those of
    :func:`get_record`: a record that the viewer may not read is left out, and
    each hidden key leaves the record. The statements run in a SAVEPOINT under
    *budget_s* seconds, as in :func:`record_titles`."""
    who = _check_viewer(viewer)
    oid, pid = _uuid(object_id, "object_id"), _uuid(package_id, "package_id")
    rids = [_uuid(i, "record_id") for i in dict.fromkeys(ids)][:RELATION_NAMES_CAP]
    span = min(studio_query.TIMEOUT_MS / 1000, max(0.0, float(budget_s)))
    if not rids:
        return []
    async with _time_limit(db, _clock() + span) as timed:
        view = await _view(timed, oid, pid, who)
        if view is None or not view.scope.reads:
            return []
        binds: dict[str, Any] = {"oid": oid, "pid": pid, "rids": rids}
        sql = _scoped(_GET_RECORDS_SQL, _GET_RECORDS_SCOPED_SQL, view.scope, binds)
        rows = (await timed.execute(text(sql), binds)).all()
    return [view.shown(_record(r)) for r in rows]


#: BRAIN-10c. The rows of one object that get their exact distance. In a mailbox of 57,366 vectors,
#: the 80 nearest by the bits held 119 of the 120 exact hits (``find_engine.md`` §3.2).
NEAREST_ROWS = 100
#: ``near`` ranks each vector of ONE object by its bits (migration 885), and it opens no vector and no
#: text. The row rule and the stored level are inside it, so 200 closed records hide no open one.
#: Then only the rows of ``near`` get their exact distance and the md5 of their text of now.
_NEAREST_SQL = (
    "WITH near AS MATERIALIZED (SELECT v.record_id, v.field_key FROM studio_record_vectors v "
    f"JOIN studio_object_fields f ON f.organization_id = {_BOUND_ORG} "
    f"AND f.object_id = v.object_id AND f.key = v.field_key AND {_VECTOR_FIELD} "
    f"WHERE v.organization_id = {_BOUND_ORG} AND v.object_id = CAST(:oid AS uuid) "
    f"AND v.field_key = ANY(CAST(:keys AS text[])) AND v.bits IS NOT NULL AND {_IN_PACKAGE}"
    "{rule} ORDER BY v.bits <~> CAST(binary_quantize(CAST(:vec AS vector)) AS bit(1536)), "
    f"v.record_id, v.field_key LIMIT {NEAREST_ROWS}), "
    "far AS MATERIALIZED (SELECT n.record_id, n.field_key, e.content_md5, "
    "e.embedding <=> CAST(:vec AS vector) AS far FROM near n CROSS JOIN LATERAL ("
    "SELECT v.content_md5, v.embedding FROM studio_record_vectors v "
    f"WHERE v.organization_id = {_BOUND_ORG} AND v.object_id = CAST(:oid AS uuid) "
    "AND v.record_id = n.record_id AND v.field_key = n.field_key LIMIT 1) AS e) "
    "SELECT n.record_id::text, n.field_key, n.far FROM far n "
    f"CROSS JOIN {_text_of('CAST(:oid AS uuid)', 'n.record_id', 'n.field_key')} "
    "WHERE n.far <= :max_far AND n.content_md5 = md5(t.words) "
    "ORDER BY n.far, n.record_id, n.field_key LIMIT :n"
)
_NEAREST_ALL_SQL = _NEAREST_SQL.replace("{rule}", "")
_NEAREST_SCOPED_SQL = _NEAREST_SQL.replace(
    "{rule}", " AND " + _ACCESS_ROW_SQL.replace("studio_records.id", "v.record_id"))
_HAS_VECTOR_SQL = (
    f"SELECT EXISTS (SELECT 1 FROM studio_record_vectors WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = ANY(CAST(:oids AS uuid[])) AND embedding IS NOT NULL)"
)


@dataclass(frozen=True)
class NearRecord:
    """BRAIN-10c. One record near a vector: the field that matched, and its cosine distance."""

    record_id: str
    key: str
    distance: float


async def has_vectors(db: Any, object_ids: Sequence[str]) -> bool:
    """BRAIN-10c. True when one of the objects holds a vector. It reads no record."""
    return bool(object_ids) and bool((await db.execute(
        text(_HAS_VECTOR_SQL), {"oids": [_uuid(i, "object_id") for i in object_ids]})).scalar_one())


async def nearest_records(db: Any, object_id: str, vector: Sequence[float], keys: Collection[str], *,
                          package_id: str, viewer: Viewer, limit: int, max_distance: float,
                          budget_s: float) -> list[NearRecord]:
    """BRAIN-10c. At most *limit* records of one object that *viewer* reads, the nearest to
    *vector* first, by the fields *keys* and no farther than *max_distance*. It gives ids only, and
    :func:`read_records_by_id` gives the values.

    A key that some record hides from the viewer is not asked (``_View.maybe_hidden``), because a
    hit would tell its value. The row rule, the stored level and the md5 of the text of now are in
    the one statement. It runs in a SAVEPOINT under *budget_s* seconds, as :func:`query_records`."""
    who = _check_viewer(viewer)
    oid, pid = _uuid(object_id, "object_id"), _uuid(package_id, "package_id")
    vec = [float(x) for x in vector]
    if len(vec) != VECTOR_DIMS or not all(map(math.isfinite, vec)) or not any(vec) or limit < 1:
        return []
    span = min(studio_query.TIMEOUT_MS / 1000, max(0.0, float(budget_s)))
    async with _time_limit(db, _clock() + span) as timed:
        view = await _view(timed, oid, pid, who)
        if view is None or not view.scope.reads:
            return []
        asked = sorted(set(keys) - view.maybe_hidden() - view.restricted)
        if not asked:
            return []
        # A record has at most one row for each key, so this holds *limit* records.
        binds: dict[str, Any] = {"oid": oid, "pid": pid, "keys": asked, "vec": json.dumps(vec),
                                 "max_far": float(max_distance), "n": limit * len(asked)}
        sql = _scoped(_NEAREST_ALL_SQL, _NEAREST_SCOPED_SQL, view.scope, binds)
        rows = (await timed.execute(text(sql), binds)).all()
    best: dict[str, NearRecord] = {}
    for rid, key, far in rows:
        best.setdefault(str(rid), NearRecord(str(rid), str(key), float(far)))
    return list(best.values())[:limit]


async def update_record(db: Any, actor: str, object_id: str, record_id: str,
                        changes: Mapping[str, Any], *, package_id: str,
                        viewer: Viewer) -> Record | None:
    """Change the record *record_id* of the object *object_id* of the package
    *package_id*. Answers None when the bound org holds no such record, and
    when the row rule of *viewer* does not read it (C8a).

    *changes* names the fields that change. A ``None`` value clears a field.
    The merged record is checked whole, so a required field stays filled.
    The record and its hot rows change in one statement. This is a batch of
    one, so a rule of the object runs.
    """
    who = _actor(actor)
    write = Write("update", object_id, record_id, changes)
    done = await _one_write(db, who, package_id, write, viewer)
    return done if isinstance(done, Record) else None


async def delete_record(db: Any, actor: str, object_id: str, record_id: str, *,
                        package_id: str, viewer: Viewer) -> bool:
    """Delete the record *record_id* of the object *object_id* of the package
    *package_id*, and its hot rows by cascade. Answers False when the bound org
    holds no such record, and when the row rule of *viewer* does not read it
    (C8a). This is a batch of one, so a rule of the object runs.

    The deleted record keeps no actor, but a roll-up parent of it gets a derived
    write (C7b), and that write names *actor* in ``updated_by``, as a batch does.
    """
    who = _actor(actor)
    write = Write("delete", object_id, record_id)
    return await _one_write(db, who, package_id, write, viewer) is True


# --- the query (C2a) --------------------------------------------------------
#
# ⚠️ An f-string below takes only an int index, a module constant, or a local
# that holds SQL built here. A field key and a value are always binds.
# `test_studio_query.py` reads the source of each `_q_*` and `build_*`
# function, and fails on any other name in an f-string.
#
# The shape of one page statement (one snapshot serves the page and its total):
#
#   v     the count of the fields that the query reads as hot and that are
#         hot now. A field that turned cold after the store read the fields
#         has lost its hot rows, so the store reads the fields again.
#   g     (a filter on a field that is not hot) the count of the candidates
#         that the hot conditions keep, up to one past SMALL_OBJECT. `m` reads
#         nothing when it passes SMALL_OBJECT, in the same snapshot.
#   t     the count of the records that match, up to the cap
#   p     the ids of the page: the candidates, then each condition, then the
#         order and the page. A sort reads the head (the records with a value,
#         in the order of the hot index) and the tail (the records with no
#         value, in the order of the id). `hc` counts the head, so the tail
#         reads only the rows that the page needs, and none when the head
#         fills the page.
#   r     each record of the page, by its primary key
#
# The candidates of a part are the hot rows of one condition (`d`), or the
# records of the object (`r0`). Each other condition tests the candidate id.
# A condition that reads `data` reads it after a lookup of the record by its
# key (`LATERAL ... OFFSET 0`), so it runs only on the candidates that the
# hot conditions keep. With a filter on a field that is not hot, the
# candidates go into the MATERIALIZED CTE `m` once, and the count and the
# page read `m` (at most SMALL_OBJECT records, by the guard).

#: The object of a query, of the package that the caller names. No lock.
_QUERY_OBJECT_SQL = (
    "SELECT id FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    "AND package_id = CAST(:pid AS uuid)"
)

#: The org and the object of each alias of the two record tables. One
#: constant each, so each part of a query names the same org and object.
_OF_ORG = f"organization_id = {_BOUND_ORG}"
_OF_OBJECT = "object_id = CAST(:oid AS uuid)"

#: The columns of a record, in the order that `_record` reads them.
_QUERY_COLUMNS = (
    "r.id::text, r.object_id::text, r.data, r.created_by, r.updated_by, "
    "r.created_at, r.updated_at"
)
_RECORD_ROW = "r.id, r.object_id, r.data, r.created_by, r.updated_by, r.created_at, r.updated_at"

#: The value column of `studio_record_hot` for each type of the op table.
_HOT_COLUMN: Mapping[str, str] = {
    "text": "v_text", "email": "v_text", "select": "v_text", "number": "v_num",
    "money": "v_num", "date": "v_ts", "datetime": "v_ts", "checkbox": "v_bool",
    "relation": "v_text", "person": "v_text",
}
assert set(_HOT_COLUMN) == set(studio_query.OPS_BY_TYPE), "each type of the op table has a column"

#: The 32 hex digits of an id, with or without the four dashes. The same shape as
#: `studio_fields._UUID_FORM_RE`, so a hot and a cold relation agree.
_UUID_FORM = "'^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$'"

#: The SQL type of each value column.
_SQL_TYPE: Mapping[str, str] = {
    "v_text": "text", "v_num": "numeric", "v_ts": "timestamptz", "v_bool": "boolean",
}

#: The comparison of each op that compares.
_CMP: Mapping[str, str] = {"eq": "=", "ne": "<>", "lt": "<", "lte": "<=", "gt": ">", "gte": ">="}

#: The count of the guard stops one past the limit, and `m` needs it at the limit.
_GUARD_CAP = "CAST(:small AS bigint) + 1"
_GUARD_GATE = "(SELECT g.n FROM g) <= CAST(:small AS bigint)"

#: The fields that the query reads as hot and that are hot now.
_STILL_HOT_SQL = (
    f"SELECT count(*) AS n FROM studio_object_fields f WHERE f.{_OF_ORG} AND f.{_OF_OBJECT} "
    "AND f.hot AND f.key = ANY(CAST(:hk AS text[]))"
)

_TIMEOUT_READ_SQL = "SELECT current_setting('statement_timeout')"
#: ``SET LOCAL`` as a function, so the value is a bind.
_TIMEOUT_SQL = "SELECT set_config('statement_timeout', :ms, true)"
#: The SQLSTATE of a statement that the timeout cancelled.
_QUERY_CANCELED = "57014"
_TIMEOUT_MESSAGE = "The query took too long. Narrow the filter."
_RULE_TIMEOUT_MESSAGE = "The rules of this object took too long to check. The batch wrote nothing."
_CHANGED_MESSAGE = "The fields of this object changed during the query. Try again."

#: The clock of the deadline. A test replaces it.
_clock = time.monotonic

@dataclass(frozen=True)
class RecordPage:
    """One page of the records of a query (C2a)."""

    records: tuple[Record, ...]
    #: The count of the records that match, when it is below
    #: :data:`~acb_common.studio_query.TOTAL_CAP`. Else None.
    total: int | None
    #: :data:`~acb_common.studio_query.TOTAL_CAP` when the count reached it.
    #: Else None.
    total_at_least: int | None
    offset: int
    limit: int
    #: The line of ``paging.page_line``: "" when the page holds everything.
    line: str


def _needs_row(cond: Condition) -> bool:
    """True when the SQL of *cond* reads ``data``: each condition on a field
    that is not hot, ``contains``, and a text of 256 characters or more."""
    if not cond.field.hot:
        return True
    if cond.op == "contains":
        return True
    if _HOT_COLUMN[cond.field.type] == "v_text" and cond.op in ("eq", "ne"):
        return len(cond.value) >= HOT_TEXT_CHARS
    if _HOT_COLUMN[cond.field.type] == "v_text" and cond.op == "in":
        return any(len(v) >= HOT_TEXT_CHARS for v in cond.value)
    return False


#: The org -> (ready, when it was read) of the float8 copy (C2c). Per process.
_F8_READY: dict[str, tuple[bool, float]] = {}
#: How long a "ready" and a "not ready" answer holds, in seconds.
_F8_TTL_READY, _F8_TTL_NOT_READY = 600.0, 30.0
#: The longest that the guard may take, in seconds. It never takes more than
#: what is left of the call's deadline. A slow guard fails closed.
_F8_GUARD_CAP_S = 1.0
#: It answers the org that it counts (the GUC of the session) and whether that
#: org has no row without its copy.
_F8_READY_SQL = (
    "SELECT current_setting('app.tenant_id', true), "
    "NOT EXISTS (SELECT 1 FROM studio_record_hot h "
    f"WHERE h.{_OF_ORG} AND h.v_num IS NOT NULL AND h.v_num_f8 IS NULL)"
)


def _f8_fresh(org: str) -> tuple[bool, bool]:
    """``(known, ready)`` for *org* from the cache."""
    got = _F8_READY.get(org)
    if got is None:
        return False, False
    ttl = _F8_TTL_READY if got[0] else _F8_TTL_NOT_READY
    if time.monotonic() - got[1] > ttl:
        return False, False
    return True, got[0]


def _f8_on() -> bool:
    """True when the bound tenant is on ``STUDIO_NUM_F8_ORGS`` (C2c) AND the
    float8 copy of its hot rows is complete. A row with a NULL copy would drop
    out of a float8 test, and a test of ``IS NULL`` beside it made the planner
    skip the index (a hot table holds NULL copies for every other type). So the
    store asks once for each org, with :func:`_warm_f8`, and keeps the answer
    for a short time. A cold or stale cache gives False, which is the SQL of
    C2a. The org comes from the tenant seam, never from request input (R5)."""
    org = num_f8_org()
    if org is None:
        return False
    known, ready = _f8_fresh(org)
    return known and ready


async def _warm_f8(db: Any, deadline: float) -> None:
    """Fill the cache of :func:`_f8_on` for the bound tenant, when it is on the
    flag and the cache is cold or stale. One cheap statement: the partial index
    ``studio_record_hot_num_f8_todo_idx`` holds only the rows that lack a copy.

    The guard runs inside the call's *deadline*, and it gets at most
    :data:`_F8_GUARD_CAP_S` of what is left, so it never eats the query's
    budget. A slow or failed guard is cached as "not ready" for the short
    time of a not-ready answer, and the query then uses the exact SQL. A lost
    connection goes to the caller, because the session is dead. The
    answer is stored under the org that the statement itself counted (the GUC),
    and only when that equals the org of the tenant seam. Otherwise nothing is
    cached."""
    org = num_f8_org()
    if org is None or _f8_fresh(org)[0]:
        return
    limit = min(deadline - _clock(), _F8_GUARD_CAP_S)
    if limit <= 0:
        return
    try:
        async with _time_limit(db, _clock() + limit) as timed:
            row = (await timed.execute(text(_F8_READY_SQL), {})).one()
    except (DBAPIError, QueryError) as exc:
        if getattr(exc, "connection_invalidated", False):
            raise  # The session is dead, so the query cannot run after this.
        _F8_READY[org] = (False, time.monotonic())
        return
    if str(row[0] or "").strip().lower() != org:
        return
    _F8_READY[org] = (bool(row[1]), time.monotonic())


def _q_num_f8(hcol: str, i: int, cond: Condition) -> str:
    """The float8 test that goes IN ADDITION to the exact test of a number
    filter (C2c). It reads ``v_num_f8``, whose comparisons are LEAKPROOF.
    Three rules keep the records the same. The operator is the non-strict one
    of the op, because float8 can round two numerics to one value. The bound is
    the same numeric cast to float8, with no column in it, so it is a
    constant. The exact test stays beside it as the filter. A row with no copy
    would drop out, so :func:`_f8_on` is False until the copy is complete."""
    hcol = hcol.rsplit(".", 1)[0] + ".v_num_f8"
    if cond.op == "in":
        return f"{hcol} = ANY(CAST(CAST(:v{i} AS numeric[]) AS float8[]))"
    cmp = _F8_CMP[cond.op]
    return f"{hcol} {cmp} CAST(CAST(:v{i} AS numeric) AS float8)"


def _drive_rank(cond: Condition) -> int | None:
    """How well the hot rows of *cond* serve as the candidates: 0 for an
    index condition (a text match, a time), 1 for a scan of the field, 2 for
    any value, 3 for ``ne`` (it keeps most rows). None when *cond* cannot
    give the candidates."""
    if not cond.field.hot or _needs_row(cond):
        return None
    if cond.op == "is_empty":
        return None if cond.value else 2
    if cond.op == "ne":
        return 3
    if cond.field.type == "checkbox" and not cond.value:
        return None  # it matches a record with no hot row
    col = _HOT_COLUMN[cond.field.type]
    if col == "v_ts" or (col == "v_text" and cond.op in ("eq", "in")):
        return 0
    if col == "v_num" and _f8_on():
        return 0  # the float8 test is an index condition (C2c); `ne` returned above
    return 1


def _q_hot_row(i: int, rid: str) -> str:
    """The hot row of the field of condition *i*, for the record id *rid*."""
    return (
        f"SELECT 1 FROM studio_record_hot h{i} "
        f"WHERE h{i}.{_OF_ORG} AND h{i}.{_OF_OBJECT} "
        f"AND h{i}.field_key = CAST(:fk{i} AS text) AND h{i}.record_id = {rid}"
    )


#: The jsonb column of a record, for the shared casts of ``acb_common.jsonb_casts``.
_RECORD_DATA = "r.data"


def _q_data(kind: str, i: int) -> str:
    """The value of a field that is not hot, read from ``data`` with the
    bound key of condition *i*, in the SQL type of its hot column.

    DATA-2c (``datasets.md`` §5.1): the casts are the checked forms of
    ``acb_common.jsonb_casts``, which the dataset compiler shares. The text
    is the same as before, byte for byte (``test_data_query_compile.py``)."""
    kref = f"CAST(:fk{i} AS text)"
    if kind == "relation":
        # The id, in the one form that `studio_fields.relation_key` gives a hot row.
        rid = f"(CASE WHEN jsonb_typeof(r.data -> {kref}) = 'object' THEN r.data -> {kref} ->> 'id' END)"
        return f"(CASE WHEN {rid} ~ {_UUID_FORM} THEN CAST({rid} AS uuid)::text ELSE {rid} END)"
    if kind in ("text", "email", "select", "person"):
        return jsonb_casts.text_of(_RECORD_DATA, kref)
    if kind == "number":
        return jsonb_casts.number_of(_RECORD_DATA, kref)
    if kind == "money":
        return jsonb_casts.minor_of(_RECORD_DATA, kref)
    if kind == "date":
        return jsonb_casts.date_of(_RECORD_DATA, kref)
    if kind == "datetime":
        return jsonb_casts.datetime_of(_RECORD_DATA, kref)
    return jsonb_casts.boolean_of(_RECORD_DATA, kref)


#: The number ops that get the float8 test (C2c), with its NON-STRICT operator.
#: `ne` and `is_empty` do not get one. `in` tests with `= ANY`.
_F8_CMP: Mapping[str, str] = {"eq": "=", "in": "=", "lt": "<=", "lte": "<=", "gt": ">=", "gte": ">="}


def _q_compare(expr: str, i: int, cond: Condition, params: dict[str, Any]) -> str:
    """A comparison of *expr* with the value of condition *i*."""
    kind = _SQL_TYPE[_HOT_COLUMN[cond.field.type]]
    if cond.op == "in":
        params[f"v{i}"] = list(cond.value)
        return f"{expr} = ANY(CAST(:v{i} AS {kind}[]))"
    params[f"v{i}"] = cond.value
    if cond.until is not None:  # eq on a day
        params[f"u{i}"] = cond.until
        return f"{expr} >= CAST(:v{i} AS {kind}) AND {expr} < CAST(:u{i} AS {kind})"
    cmp = _CMP[cond.op]
    return f"{expr} {cmp} CAST(:v{i} AS {kind})"


def _q_text_eq(h: str, i: int, value: str, params: dict[str, Any]) -> str:
    """Text eq on the hot row *h*. ``v_text`` holds the first 256 characters,
    so a value of 256 or more is checked against ``data`` too."""
    params[f"v{i}"] = value
    if len(value) < HOT_TEXT_CHARS:
        return f"{h}.v_text = CAST(:v{i} AS text)"
    params[f"p{i}"] = value[:HOT_TEXT_CHARS]
    return (f"{h}.v_text = CAST(:p{i} AS text) "
            f"AND r.data ->> CAST(:fk{i} AS text) = CAST(:v{i} AS text)")


def _q_text_in(h: str, i: int, values: Sequence[str], params: dict[str, Any]) -> str:
    """Text ``in`` on the hot row *h*, with the check of :func:`_q_text_eq`."""
    longs = [v for v in values if len(v) >= HOT_TEXT_CHARS]
    params[f"v{i}"] = [v for v in values if len(v) < HOT_TEXT_CHARS]
    frag = f"{h}.v_text = ANY(CAST(:v{i} AS text[]))"
    if not longs:
        return frag
    params[f"p{i}"] = [v[:HOT_TEXT_CHARS] for v in longs]
    params[f"l{i}"] = longs
    return (f"({frag} OR ({h}.v_text = ANY(CAST(:p{i} AS text[])) "
            f"AND r.data ->> CAST(:fk{i} AS text) = ANY(CAST(:l{i} AS text[]))))")


def _q_contains(h: str, i: int, pattern: str, params: dict[str, Any]) -> str:
    """Text ``contains`` on the hot row *h*. A ``v_text`` of 256 characters
    may hold a cut text, so the test then reads ``data``."""
    params[f"v{i}"] = pattern
    return (f"((char_length({h}.v_text) < {HOT_TEXT_CHARS} "
            f"AND {h}.v_text ILIKE CAST(:v{i} AS text) ESCAPE '\\') "
            f"OR (char_length({h}.v_text) = {HOT_TEXT_CHARS} "
            f"AND r.data ->> CAST(:fk{i} AS text) ILIKE CAST(:v{i} AS text) ESCAPE '\\'))")


def _q_frag(h: str, i: int, cond: Condition, params: dict[str, Any]) -> str:
    """The test of the value of condition *i* on the hot row *h*."""
    col = _HOT_COLUMN[cond.field.type]
    if col == "v_text" and cond.op == "eq":
        return _q_text_eq(h, i, cond.value, params)
    if col == "v_text" and cond.op == "ne":
        return f"NOT ({_q_text_eq(h, i, cond.value, params)})"
    if col == "v_text" and cond.op == "in":
        return _q_text_in(h, i, cond.value, params)
    if cond.op == "contains":
        return _q_contains(h, i, cond.value, params)
    hcol = f"{h}.{col}"
    frag = _q_compare(hcol, i, cond, params)
    if col == "v_num" and cond.op in _F8_CMP and _f8_on():
        return f"{_q_num_f8(hcol, i, cond)} AND {frag}"
    return frag


def _q_hot(i: int, cond: Condition, params: dict[str, Any], rid: str) -> str:
    """Condition *i* on a hot field: a test of its hot row ``h<i>``. A record
    with no value has no hot row, so only ``is_empty`` matches it."""
    params[f"fk{i}"] = cond.field.key
    row = _q_hot_row(i, rid)
    if cond.op == "is_empty":
        return f"NOT EXISTS ({row})" if cond.value else f"EXISTS ({row})"
    if cond.field.type == "checkbox" and not cond.value:
        # Not ticked: no ticked hot row, so a record with no value matches too.
        params[f"v{i}"] = True
        return f"NOT EXISTS ({row} AND h{i}.v_bool = CAST(:v{i} AS boolean))"
    frag = _q_frag(f"h{i}", i, cond, params)
    return f"EXISTS ({row} AND {frag})"


def _q_cold(i: int, cond: Condition, params: dict[str, Any]) -> str:
    """Condition *i* on a field that is not hot: a test of ``data``. A missing
    value reads as NULL, so only ``is_empty`` matches it."""
    params[f"fk{i}"] = cond.field.key
    if cond.op == "is_empty":
        if cond.value:
            return f"(r.data -> CAST(:fk{i} AS text)) IS NULL"
        return f"(r.data -> CAST(:fk{i} AS text)) IS NOT NULL"
    expr = _q_data(cond.field.type, i)
    if cond.op == "contains":
        params[f"v{i}"] = cond.value
        return f"{expr} ILIKE CAST(:v{i} AS text) ESCAPE '\\'"
    if cond.field.type == "checkbox" and not cond.value:
        return f"{expr} IS NOT TRUE"  # false, or no value
    return _q_compare(expr, i, cond, params)


def _q_lookup(rid: str) -> str:
    """The record of the id *rid*, by its primary key. ``OFFSET 0`` keeps it
    a lookup for each candidate, so the planner cannot scan the table."""
    return (f"CROSS JOIN LATERAL (SELECT {_RECORD_ROW} FROM studio_records r "
            f"WHERE r.{_OF_ORG} AND r.{_OF_OBJECT} AND r.id = {rid} OFFSET 0) r")


def _q_access(rid: str) -> str:
    """C8a. The row rule of the viewer on the record id *rid*: a hot row of one
    of the person fields ``:akeys`` holds the viewer ``:me``. One ``EXISTS``
    holds the UNION of the viewer's row rules."""
    return (f"EXISTS (SELECT 1 FROM studio_record_hot ac WHERE ac.{_OF_ORG} AND ac.{_OF_OBJECT} "
            f"AND ac.record_id = {rid} AND ac.field_key = ANY(CAST(:akeys AS text[])) "
            "AND ac.v_text = CAST(:me AS text))")


def _q_access_probe(rid: str) -> str:
    """The row rule of :func:`_q_access` for a WALK, as a probe by record id (task 3375).

    The plain EXISTS is flattened into a semi-join, and with no statistics the planner took
    ``studio_record_hot_num_f8_idx`` for ``ac`` and joined it to the walk by a filter: 2,003
    edges x 671 rows of ``ac`` for each of 3 passes, 267,466 buffers and 1.4 s for 2,000
    nodes on the box. Here the lookup sits in a subquery with ``OFFSET 0``, so it stays one
    probe for each record id, and the object test is ``IS NOT DISTINCT FROM`` so that the
    primary key ``(organization_id, record_id, field_key)`` is the only index with a full
    equality prefix. The rows are the same. :func:`_q_access` stays as it is for
    ``build_query``: a list over a big object may prefer to start from the person field."""
    return (f"EXISTS (SELECT 1 FROM (SELECT ac.record_id FROM studio_record_hot ac "
            f"WHERE ac.{_OF_ORG} AND ac.object_id IS NOT DISTINCT FROM CAST(:oid AS uuid) "
            f"AND ac.record_id = {rid} AND ac.field_key = ANY(CAST(:akeys AS text[])) "
            "AND ac.v_text = CAST(:me AS text) OFFSET 0) ap)")


def _q_where(conditions: Sequence[Condition], params: dict[str, Any], rid: str,
             skip: int | None = None, only_hot: bool = False) -> str:
    """Each condition, with its index in *conditions*, so one statement holds
    one bind for each condition. *only_hot* leaves out a field that is not hot.

    C8a: when *params* holds the viewer (``me``, set by :func:`build_query`
    only), each part also holds the row rule. So the count, the guard, the head
    and the tail of a page read the same records. A check of a rule (C1b) and a
    roll-up (C7b) set no viewer, and they read every record."""
    parts = [_IN_PACKAGE]
    if "me" in params:
        parts.append(_q_access(rid))
    for i, cond in enumerate(conditions):
        if i == skip or (only_hot and not cond.field.hot):
            continue
        parts.append(_q_hot(i, cond, params, rid) if cond.field.hot else _q_cold(i, cond, params))
    return " AND ".join(parts)


def _q_source(conditions: Sequence[Condition], params: dict[str, Any],
              ordered: bool = True) -> tuple[str, int | None]:
    """The candidates ``c`` of a part, and the condition that they meet
    already: the hot rows of the best condition, or the records of the object.
    *ordered* False drops the order of the records, for a read of each
    candidate with no LIMIT (an aggregate of C2b)."""
    ranked = sorted((rank, j) for j, cond in enumerate(conditions)
                    if (rank := _drive_rank(cond)) is not None)
    if not ranked:
        # In the order of the id: the records index `(org, object, id)` gives
        # it, so a LIMIT stops on the index and no plan scans the table. With
        # no LIMIT, that order made the planner pick a Seq Scan and a Sort of
        # an object of 50,000 records (C2b), so an aggregate reads no order.
        order = " ORDER BY r0.id" if ordered else ""
        return (f"(SELECT r0.id FROM studio_records r0 "
                f"WHERE r0.{_OF_ORG} AND r0.{_OF_OBJECT}{order}) c"), None
    j = ranked[0][1]
    cond = conditions[j]
    params[f"fk{j}"] = cond.field.key
    frag = "TRUE" if cond.op == "is_empty" else _q_frag("d", j, cond, params)
    return (f"(SELECT d.record_id AS id FROM studio_record_hot d "
            f"WHERE d.{_OF_ORG} AND d.{_OF_OBJECT} AND d.field_key = CAST(:fk{j} AS text) "
            f"AND {frag}) c"), j


def _q_filtered(conditions: Sequence[Condition], params: dict[str, Any], what: str,
                only_hot: bool = False, gate: str = "TRUE", ordered: bool = True) -> str:
    """``SELECT what`` from the candidates ``c`` that meet each condition.
    *gate* is a test of the whole statement, as the guard of ``m``. *ordered*
    goes to :func:`_q_source`."""
    source, skip = _q_source(conditions, params, ordered)
    used = [c for c in conditions if c.field.hot or not only_hot]
    lookup = f" {_q_lookup('c.id')}" if any(_needs_row(c) for c in used) else ""
    where = _q_where(conditions, params, "c.id", skip, only_hot)
    return f"SELECT {what} FROM {source}{lookup} WHERE {gate} AND {where}"


def _q_count(conditions: Sequence[Condition], params: dict[str, Any], cap: str,
             only_hot: bool = False) -> str:
    """The count of the candidates that meet each condition, up to *cap*."""
    counted = _q_filtered(conditions, params, "1", only_hot)
    return f"SELECT count(*) AS n FROM ({counted} LIMIT {cap}) x"


def _q_head(query: Query, params: dict[str, Any], what: str) -> str:
    """``SELECT what`` from the records with a value of the sort field that
    meet each condition, driven by the hot rows ``s`` of the sort field."""
    assert query.sort is not None
    params["sk"] = query.sort.field.key
    lookup = f" {_q_lookup('s.record_id')}" if any(_needs_row(c) for c in query.conditions) else ""
    where = _q_where(query.conditions, params, "s.record_id")
    return (f"SELECT {what} FROM studio_record_hot s{lookup} "
            f"WHERE s.{_OF_ORG} AND s.{_OF_OBJECT} AND s.field_key = CAST(:sk AS text) "
            f"AND {where}")


def _q_sorted_ids(query: Query, params: dict[str, Any]) -> str:
    """The ids of the page of a sort, as the head and then the tail. ``hc``
    is the count of the head up to the end of the page."""
    assert query.sort is not None
    col = _HOT_COLUMN[query.sort.field.type]
    kind = _SQL_TYPE[col]
    dirn = " DESC" if query.sort.desc else ""
    head = _q_head(query, params, f"0 AS part, s.{col} AS k, s.record_id AS id")
    no_value = Condition(query.sort.field, "is_empty", True)
    tail = _q_filtered((*query.conditions, no_value), params,
                       f"1 AS part, CAST(NULL AS {kind}) AS k, c.id AS id")
    return (f"({head} ORDER BY s.{col}{dirn}, s.record_id{dirn} "
            "LIMIT :lim OFFSET :off) "
            f"UNION ALL ({tail} ORDER BY c.id "
            "LIMIT (SELECT greatest(0, CAST(:lim AS bigint) "
            "- least(CAST(:lim AS bigint), greatest(0, hc.n - :off))) FROM hc) "
            "OFFSET (SELECT greatest(0, CAST(:off AS bigint) - hc.n) FROM hc))")


def _q_small_ids(query: Query, params: dict[str, Any]) -> str:
    """The ids of the page from ``m``, the candidates of a filter on a field
    that is not hot. ``m`` holds at most SMALL_OBJECT records, so the order
    is a sort in memory."""
    if query.sort is None:
        return ("SELECT 0 AS part, CAST(NULL AS text) AS k, m.id AS id FROM m "
                "ORDER BY m.id LIMIT :lim OFFSET :off")
    params["sk"] = query.sort.field.key
    col = _HOT_COLUMN[query.sort.field.type]
    dirn = " DESC" if query.sort.desc else ""
    return ("SELECT CASE WHEN s.k IS NULL THEN 1 ELSE 0 END AS part, s.k AS k, m.id AS id "
            f"FROM m LEFT JOIN LATERAL (SELECT s.{col} AS k FROM studio_record_hot s "
            f"WHERE s.{_OF_ORG} AND s.{_OF_OBJECT} AND s.field_key = CAST(:sk AS text) "
            "AND s.record_id = m.id OFFSET 0) s ON true "
            f"ORDER BY 1, 2{dirn}, (CASE WHEN s.k IS NULL THEN NULL ELSE m.id END){dirn}, 3 "
            "LIMIT :lim OFFSET :off")


def build_query(query: Query, *, object_id: str, package_id: str, limit: int,
                offset: int, access: tuple[Sequence[str], str] | None = None
                ) -> tuple[str, dict[str, Any]]:
    """The one statement of a page of *query*: its SQL and its binds. Pure.

    Each row holds the total (``t.n``), the count of the guard (``g.n``, or
    NULL with no filter on a field that is not hot), the count of the fields
    that are still hot (``v.n``) and one record. A page past the end gives one
    row with the counts and no record. With no sort, the records
    come in the order of their id. With a sort, the records with a value come
    first, in the order of the hot index and then the id, both in the
    direction of the sort. The records with no value come after, in the
    ascending order of their id.

    C8a: *access* is the row rule of the viewer, ``(person keys, address)``.
    Each part of the statement then holds it (:func:`_q_access`).
    """
    params: dict[str, Any] = {"oid": object_id, "pid": package_id, "lim": limit,
                              "off": offset, "cap": studio_query.TOTAL_CAP,
                              "hk": list(query.hot_keys())}
    if access is not None:
        params["akeys"], params["me"] = list(access[0]), access[1]
    dirn = " DESC" if query.sort is not None and query.sort.desc else ""
    guard = "CAST(NULL AS bigint)"
    if query.cold():
        params["small"] = studio_query.SMALL_OBJECT
        count_hot = _q_count(query.conditions, params, _GUARD_CAP, only_hot=True)
        found = _q_filtered(query.conditions, params, "c.id AS id", gate=_GUARD_GATE)
        with_sql = f"WITH g AS ({count_hot}), m AS MATERIALIZED ({found}), "
        guard = "(SELECT g.n FROM g)"
        total = "SELECT count(*) AS n FROM (SELECT 1 FROM m LIMIT :cap) x"
        ids = _q_small_ids(query, params)
    elif query.sort is not None:
        count_head = _q_head(query, params, "1")
        with_sql = ("WITH hc AS MATERIALIZED (SELECT count(*) AS n FROM "
                    f"({count_head} LIMIT CAST(:lim AS bigint) + CAST(:off AS bigint)) x), ")
        total = _q_count(query.conditions, params, ":cap")
        ids = _q_sorted_ids(query, params)
    else:
        with_sql = "WITH "
        total = _q_count(query.conditions, params, ":cap")
        page = _q_filtered(query.conditions, params,
                           "0 AS part, CAST(NULL AS text) AS k, c.id AS id")
        ids = f"{page} ORDER BY c.id LIMIT :lim OFFSET :off"
    return (f"{with_sql}v AS ({_STILL_HOT_SQL}), t AS ({total}), p AS ({ids}) "
            f"SELECT t.n, {guard}, v.n, {_QUERY_COLUMNS} FROM t CROSS JOIN v "
            f"LEFT JOIN (p {_q_lookup('p.id')}) ON true "
            f"ORDER BY p.part, p.k{dirn}, (CASE WHEN p.part = 0 THEN p.id END){dirn}, p.id"), params


def build_count(conditions: Sequence[Condition], *, object_id: str, package_id: str,
                cap: int) -> tuple[str, dict[str, Any]]:
    """The count of the records that meet *conditions*, up to *cap*, as the
    CTE ``t`` of :func:`build_query` reads it. Pure."""
    params: dict[str, Any] = {"oid": object_id, "pid": package_id, "cap": cap}
    return _q_count(conditions, params, ":cap"), params


def build_group_sum(conditions: Sequence[Condition], field_key: str, *, object_id: str,
                    package_id: str) -> tuple[str, dict[str, Any]]:
    """The sum of the hot field *field_key* over the records that meet
    *conditions*, for ``group_sum_min`` (C1b). Pure.

    The candidates are those of a query, so each part names the org, the
    object and the package, and each key and value is a bind. Each candidate
    reads its hot row of the field by the primary key. A record with no value
    has no hot row, and adds nothing to the sum.

    The answer is NULL only when the key has no rows, and then the rule passes
    (``studio_rules.check_group_sum``). A key with rows and no amount gives 0.
    """
    params: dict[str, Any] = {"oid": object_id, "pid": package_id, "sk": field_key}
    ids = _q_filtered(conditions, params, "c.id AS id")
    return (f"SELECT CASE WHEN count(*) > 0 THEN coalesce(sum(s.v_num), 0) END FROM ({ids}) g "
            "LEFT JOIN LATERAL (SELECT s.v_num FROM studio_record_hot s "
            f"WHERE s.{_OF_ORG} AND s.{_OF_OBJECT} AND s.field_key = CAST(:sk AS text) "
            "AND s.record_id = g.id OFFSET 0) s ON true"), params


def _is_timeout(exc: DBAPIError) -> bool:
    """True when the LOCAL ``statement_timeout`` cancelled the statement."""
    return _sqlstate(exc) == _QUERY_CANCELED


class _Timed:
    """The session of a query, under one deadline. Before each statement it
    sets the LOCAL ``statement_timeout`` to the time that is left
    (:func:`statement_ms`), and it refuses with ``query_timeout`` when none is
    left."""

    def __init__(self, db: Any, deadline: float, message: str) -> None:
        self._db = db
        self._deadline = deadline
        self._message = message

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        await self.arm()
        return await self._db.execute(stmt, params)

    async def arm(self) -> None:
        """Set the LOCAL ``statement_timeout`` for the next statement.
        :meth:`execute` uses it, and so does a statement that another module
        sends on the same session (E9c-1: the package check). It refuses with
        ``query_timeout`` when no time is left."""
        left = self._deadline - _clock()
        if left <= 0:
            raise QueryError(studio_query.TIMEOUT, self._message)
        await self._db.execute(text(_TIMEOUT_SQL), {"ms": statement_ms(left)})


@asynccontextmanager
async def _time_limit(db: Any, deadline: float,
                      message: str = _TIMEOUT_MESSAGE) -> AsyncIterator[_Timed]:
    """Run the statements of a query in a SAVEPOINT, under one deadline.

    A timeout aborts the SAVEPOINT only, so the caller's transaction stays
    usable. The old timeout comes back after each query, also after a success.
    The checks of a batch (C1b) use it too, with their own *message*.

    When the query lost its connection, the old timeout cannot come back, and
    the first error goes to the caller. The session stays broken: its next
    statement raises ``PendingRollbackError`` until the caller rolls back.
    """
    old = str((await db.execute(text(_TIMEOUT_READ_SQL))).scalar_one())
    failed = True
    try:
        async with db.begin_nested():
            yield _Timed(db, deadline, message)
        failed = False
    except DBAPIError as exc:
        if _is_timeout(exc):
            raise QueryError(studio_query.TIMEOUT, message) from None
        raise
    finally:
        try:
            await db.execute(text(_TIMEOUT_SQL), {"ms": old})
        except PendingRollbackError:
            if not failed:
                raise


def _check_hot_or_small(rows: Sequence[Any], query: Query) -> None:
    """``hot_or_small``: a filter on a field that is not hot reads ``data``,
    so it runs only when the hot filters leave at most
    :data:`~acb_common.studio_query.SMALL_OBJECT` records. The page statement
    holds the count, so a write between two statements cannot pass the guard."""
    guard, small = rows[0][1], studio_query.SMALL_OBJECT
    if guard is not None and int(guard) > small:
        key = query.cold()[0].field.key
        raise QueryError(
            studio_query.NOT_INDEXED,
            f"Field `{key}` is not hot, and the filter leaves more than {small} records to "
            "check. Turn it hot, or add a filter on a hot field.", key)


async def _read_page(timed: _Timed, oid: str, pid: str, filter: Any, sort: Any, size: int,
                     start: int, access: tuple[Sequence[str], str] | None = None) -> list[Any]:
    """The fields, then the page statement. A field that turned cold after
    the store read the fields has lost its hot rows, so the statement says so,
    and the store reads the fields and runs the query once more."""
    for _ in range(2):
        query = studio_query.parse_query(await _fields(timed, oid), filter, sort)
        sql, params = build_query(query, object_id=oid, package_id=pid, limit=size, offset=start,
                                  access=access)
        rows = (await timed.execute(text(sql), params)).all()
        if int(rows[0][2]) == len(query.hot_keys()):
            _check_hot_or_small(rows, query)
            return rows
    raise QueryError(studio_query.TIMEOUT, _CHANGED_MESSAGE)


def _refuse_query_key(view: _View, key: Any, act: str) -> None:
    """C8a. Refuse a query that names a *key* hidden from the viewer, because the
    records that it answers would show the value. *act* ends the sentence.

    SHARE-2b: a restricted key is refused to each viewer, the owner too.
    SHARE-2c: so is a key that the surface withholds, because a count or a total
    with a filter on it would tell the value."""
    # Fix round 1 (P2): `check_shape` refuses a field name that is not text, and
    # this test of the type stays, so a list never reaches the set (a TypeError).
    if not isinstance(key, str):
        return
    if key in view.no_right():
        raise QueryError(studio_query.OP_NOT_ALLOWED,
                         f"Field `{key}` is hidden from you, so a query cannot {act}.", key)
    if key in view.restricted:
        raise QueryError(studio_query.OP_NOT_ALLOWED,
                         f"Field `{key}` is restricted, so no query can {act}.", key)
    if key in view.maybe_hidden():
        raise QueryError(studio_query.OP_NOT_ALLOWED,
                         f"Field `{key}` is sensitive, so only a query in the app can {act}.", key)


def _refuse_hidden_query(view: _View, items: Sequence[Mapping[str, Any]], sort: Any) -> None:
    """C8a. A filter or a sort on a key that is hidden from the viewer would
    show the value, so it is refused before any read of a record."""
    for item in items:
        _refuse_query_key(view, item["field"], "filter by it")
    if isinstance(sort, Mapping):
        _refuse_query_key(view, sort.get("field"), "sort by it")


def _empty_page(start: int, size: int) -> RecordPage:
    """C8a. The page of a viewer whose roles read no record of the object."""
    line = page_line(0, start, 0, noun="records", reach=studio_query.MAX_OFFSET)
    return RecordPage(records=(), total=0, total_at_least=None, offset=start, limit=size, line=line)


async def _read_records(db: Any, *, package_id: str, object_id: str, viewer: Viewer,
                        filter: Any, sort: Any, start: int, size: int,
                        budget_s: float | None) -> tuple[int, tuple[Record, ...]] | None:
    """The ONE read of a set of records with a filter (C2a). The page of
    :func:`query_records` and the lines of :func:`read_lines` (D13c-2) both
    come from here. Each caller passes its own *size*.

    Answers ``(total, records)``, or None when the bound org holds no such
    object in the package. A viewer whose roles read no record gets
    ``(0, ())``. The deadline is :data:`~acb_common.studio_query.TIMEOUT_MS`,
    or *budget_s* when it is lower. The statements run in the SAVEPOINT of
    :func:`_time_limit`, so this function opens no SAVEPOINT of its own."""
    who = _check_viewer(viewer)
    span = studio_query.TIMEOUT_MS / 1000
    if budget_s is not None:
        span = min(span, max(0.0, float(budget_s)))
    deadline = _clock() + span
    oid = _uuid(object_id, "object_id")
    pid = _uuid(package_id, "package_id")
    items = studio_query.check_shape(filter, sort)
    await _warm_f8(db, deadline)
    async with _time_limit(db, deadline) as timed:
        view = await _view(timed, oid, pid, who)
        if view is None:
            return None
        _refuse_hidden_query(view, items, sort)
        if not view.scope.reads:
            return 0, ()
        access = (view.scope.where_keys, who.email) if view.scope.row_bound else None
        rows = await _read_page(timed, oid, pid, filter, sort, size, start, access)
    records = tuple(view.shown(_record(row[3:])) for row in rows if row[3] is not None)
    return int(rows[0][0]), records


async def read_lines(db: Any, *, package_id: str, object_id: str, via: str, parent_id: str,
                     viewer: Viewer, limit: int,
                     budget_s: float | None = None) -> tuple[Record, ...] | None:
    """D13c-2. The lines of the record *parent_id*: the records of the line
    object *object_id* whose back relation *via* names that record. Answers
    at most *limit* records in the order of the record id, or None when the
    bound org holds no such object in the package.

    It reads with one ``eq`` filter on *via*, the filter of the sheet
    (``relatedArgs``), through the one read of :func:`query_records`. So the
    package check, RLS, the row rule of *viewer* and ``hot_or_small`` bind it
    as they bind a page. It takes no lock. A refusal raises
    :class:`~acb_common.studio_query.QueryError`. The caller passes its own
    *limit*, and it is not cut to ``PAGE_MAX``."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ObjectStoreError("limit must be a whole number of 1 or more")
    parent = _uuid(parent_id, "parent_id")
    lines = [{"field": via, "op": "eq", "value": parent}]
    got = await _read_records(db, package_id=package_id, object_id=object_id, viewer=viewer,
                              filter=lines, sort=None, start=0, size=limit, budget_s=budget_s)
    return None if got is None else got[1]


async def query_records(db: Any, *, package_id: str, object_id: str, viewer: Viewer,
                        filter: Any = None, sort: Any = None, limit: Any = None,
                        offset: Any = None,
                        budget_s: float | None = None) -> RecordPage | None:
    """One page of the records of the object *object_id* of the package
    *package_id*, with a filter and a sort (C2a). Answers None when the bound
    org holds no such object in that package.

    ``acb_common.studio_query`` checks the input. A refusal raises
    :class:`~acb_common.studio_query.QueryError`, and the session stays
    usable. The whole call has one deadline of
    :data:`~acb_common.studio_query.TIMEOUT_MS`. One statement reads the
    page, its total and the guard, so a write between two statements cannot
    put a record on the page twice or pass the guard. If a field turns cold
    twice during the call, the store raises ``query_timeout``, and the caller
    may try again. A record with no value of the sort field comes
    after the records with a value. The total is exact below
    :data:`~acb_common.studio_query.TOTAL_CAP`.

    C8a: the row rule of *viewer* joins that one statement, so the page and
    its total hold only the records that the viewer reads. A filter or a sort
    on a hidden key is refused, and each hidden key leaves each record.

    C5a: *budget_s* is a lower deadline in seconds, for a caller with its own
    clock (company search). It never raises the deadline above the one of
    :data:`~acb_common.studio_query.TIMEOUT_MS`. A budget of 0 or less refuses
    with ``query_timeout`` before any statement.
    """
    start, size = studio_query.page_bounds(offset, limit)
    got = await _read_records(db, package_id=package_id, object_id=object_id, viewer=viewer,
                              filter=filter, sort=sort, start=start, size=size,
                              budget_s=budget_s)
    if got is None:
        return None
    count, records = got
    if count == 0 and not records:
        return _empty_page(start, size)
    exact = count < studio_query.TOTAL_CAP
    shown = len(records)
    reach = studio_query.MAX_OFFSET
    if exact:
        line = page_line(count, start, shown, noun="records", reach=reach)
    else:
        line = page_line(None, start, shown, more=shown == size, noun="records", reach=reach)
    return RecordPage(records=records, total=count if exact else None,
                      total_at_least=None if exact else count, offset=start, limit=size,
                      line=line)


# --- the aggregate (C2b) ----------------------------------------------------
#
# ⚠️ The f-string fence of C2a binds each `_q_agg_*` and `build_aggregate` too.
#
# The shape of one aggregate statement (one snapshot serves the groups, the
# total and the check of the currency):
#
#   g, m  (a filter on a field that is not hot) the guard and the candidates,
#         as in a page
#   v     the count of the fields that the aggregate reads as hot and that are
#         hot now
#   x     one row for each candidate: the key of its group, and the hot value
#         of each field that a measure reads. Each read is a lookup of one hot
#         row by its primary key. A money field also reads its currency from
#         `data`, by the primary key of the record, for a record with a value
#   a     one row for each group: the records, and the sum and the count of
#         the values of each field. A money field also keeps its lowest and
#         its highest currency
#   w     the count of the groups, the total over every group, and the lowest
#         and the highest currency of each money field
#   r, p  (a group) the rank of each group, by its records and then its key.
#         `p` holds the groups of rank 1 to `:groups`, then one row `other`
#         for the rest
#
# The candidates are those of a page: the hot rows of one hot condition, or
# the records of the object by the records index. A record with no value of
# the group field has the key NULL, so it joins the group with no value. A
# checkbox has two states, so a record with no value joins `false`.

#: The hot row of the group field, for each candidate.
_GROUP_ROW = (
    "LEFT JOIN LATERAL (SELECT gk.v_text, gk.v_num, gk.v_ts, gk.v_bool FROM studio_record_hot gk "
    f"WHERE gk.{_OF_ORG} AND gk.{_OF_OBJECT} AND gk.field_key = CAST(:gk AS text) "
    "AND gk.record_id = c.id OFFSET 0) gk ON true"
)

#: The key of a text group. `v_text` holds the first 256 characters, so a
#: value of 256 characters reads the whole text from `data`, as `eq` does.
_TEXT_KEY = (
    f"(CASE WHEN gk.v_text IS NULL OR char_length(gk.v_text) < {HOT_TEXT_CHARS} THEN gk.v_text "
    "ELSE (SELECT gr.data ->> CAST(:gk AS text) FROM studio_records gr "
    f"WHERE gr.{_OF_ORG} AND gr.{_OF_OBJECT} AND gr.id = c.id) END)"
)

#: The key of each type of a group with no bucket.
_GROUP_KEY: Mapping[str, str] = {
    "text": _TEXT_KEY, "email": "gk.v_text", "select": "gk.v_text", "relation": "gk.v_text",
    "number": "gk.v_num", "checkbox": "coalesce(gk.v_bool, false)",
}

#: The key of a date or a datetime group: the day or the month in UTC.
_BUCKET_KEY: Mapping[str, str] = {
    "day": "date_trunc('day', gk.v_ts AT TIME ZONE 'UTC')",
    "month": "date_trunc('month', gk.v_ts AT TIME ZONE 'UTC')",
}

#: C2d-b. The same keys for the second axis, with the alias `g2k` and the bind
#: `:g2k`, so the two hot rows of one candidate never meet.
_SECOND = re.compile(r"\b(gk|gr)\b")


def _second_axis(sql: str) -> str:
    return _SECOND.sub(lambda m: "g2k" if m.group(1) == "gk" else "g2r", sql)


_GROUP_ROW_2 = _second_axis(_GROUP_ROW)
_GROUP_KEY_2: Mapping[str, str] = {t: _second_axis(k) for t, k in _GROUP_KEY.items()}
_BUCKET_KEY_2: Mapping[str, str] = {b: _second_axis(k) for b, k in _BUCKET_KEY.items()}

#: The key of an aggregate with no group: one group for every record.
_NO_GROUP_KEY = "CAST(NULL AS text)"
assert set(_GROUP_KEY) | {"date", "datetime"} == studio_query.GROUP_TYPES, \
    "each type of a group has a key"

_CURRENCY_MESSAGE = ("Field `{key}` holds amounts in more than one currency, or an amount with no "
                     "currency. A sum never adds two currencies. Narrow the filter.")


@dataclass(frozen=True)
class AggregateGroup:
    """One group of an aggregate (C2b)."""

    #: The key: a text, a number, a bool, or the day (``YYYY-MM-DD``) or the
    #: month (``YYYY-MM``) in UTC. None for the records with no value, for
    #: ``other`` and for the total.
    key: Any
    #: The records of the group.
    count: int
    #: One value for each measure, in the order of the measures. A count is an
    #: ``int``. A sum of a number is a ``Decimal``, and a sum of money is an
    #: ``int`` of minor units. A sum with no value is 0. An average is a
    #: ``Decimal``, or None with no value.
    values: tuple[Any, ...]


@dataclass(frozen=True)
class AggregateResult:
    """The groups of an aggregate (C2b)."""

    measures: tuple[studio_query.Measure, ...]
    #: For each measure: the one currency of a money sum or a money average,
    #: or None. The grammar refuses an average of money today. If a later
    #: slice opens one, its currency comes with it, so a client never shows
    #: minor units as major units (STU-D4b, finding F1).
    currencies: tuple[str | None, ...]
    #: The groups with the most records, at most
    #: :data:`~acb_common.studio_query.MAX_GROUPS`, in the order of the key.
    #: A select is in the order of its options. The group with no value comes
    #: last. Empty with no group.
    groups: tuple[AggregateGroup, ...]
    #: The groups past the cap, folded into one. None when none fold.
    other: AggregateGroup | None
    #: The count of the groups in :attr:`other`.
    folded: int
    #: The measures over every record that the filter keeps.
    total: AggregateGroup
    #: C2d-b. With two group keys, one cell for each pair that holds a record,
    #: in the order of the first key and then the second. Empty with fewer.
    cells: tuple[AggregateCell, ...] = ()


@dataclass(frozen=True)
class AggregateCell:
    """One cell of a matrix (C2d-b): the records with one pair of keys."""

    #: The key of the first axis, as :attr:`AggregateGroup.key`.
    key: Any
    #: The key of the second axis.
    key2: Any
    #: The records of the cell.
    count: int
    #: One value for each measure, as :attr:`AggregateGroup.values`.
    values: tuple[Any, ...]


def _q_agg_key2(agg: studio_query.Aggregate, params: dict[str, Any]) -> tuple[str, str]:
    """C2d-b. The key of the second group of each candidate, and the join of
    its hot row. The statement of the cells reads it."""
    assert agg.group2 is not None
    params["g2k"] = agg.group2.field.key
    if agg.group2.bucket is not None:
        key = _BUCKET_KEY_2[agg.group2.bucket]
    else:
        key = _GROUP_KEY_2[agg.group2.field.type]
    return key, f" {_GROUP_ROW_2}"


def _q_agg_key(agg: studio_query.Aggregate, params: dict[str, Any]) -> tuple[str, str]:
    """The key of the group of each candidate, and the join of its hot row."""
    if agg.group is None:
        return _NO_GROUP_KEY, ""
    params["gk"] = agg.group.field.key
    if agg.group.bucket is not None:
        key = _BUCKET_KEY[agg.group.bucket]
    else:
        key = _GROUP_KEY[agg.group.field.type]
    return key, f" {_GROUP_ROW}"


def _q_agg_value(j: int) -> str:
    """The hot row of the field *j* of the measures, for each candidate."""
    return (f"LEFT JOIN LATERAL (SELECT mv{j}.v_num FROM studio_record_hot mv{j} "
            f"WHERE mv{j}.{_OF_ORG} AND mv{j}.{_OF_OBJECT} AND mv{j}.field_key = CAST(:mk{j} AS text) "
            f"AND mv{j}.record_id = c.id OFFSET 0) mv{j} ON true")


def _q_agg_currency(j: int) -> str:
    """The currency of the money field *j*, from ``data``, for a candidate
    with a value. An amount with no currency reads as ``''``, so the check
    fails closed."""
    return (f"(CASE WHEN mv{j}.v_num IS NOT NULL THEN coalesce((SELECT "
            f"mc{j}.data -> CAST(:mk{j} AS text) ->> 'currency' FROM studio_records mc{j} "
            f"WHERE mc{j}.{_OF_ORG} AND mc{j}.{_OF_OBJECT} AND mc{j}.id = c.id), '') END)")


def _q_agg_cands(agg: studio_query.Aggregate, params: dict[str, Any]) -> tuple[str, str, str]:
    """The ``WITH`` head, the guard and the candidates of an aggregate. Each
    statement of one aggregate reads the same records."""
    conditions = agg.conditions
    guard = "CAST(NULL AS bigint)"
    if agg.query().cold():
        params["small"] = studio_query.SMALL_OBJECT
        count_hot = _q_count(conditions, params, _GUARD_CAP, only_hot=True)
        found = _q_filtered(conditions, params, "c.id AS id", gate=_GUARD_GATE, ordered=False)
        with_sql = f"WITH g AS ({count_hot}), m AS MATERIALIZED ({found}), "
        guard = "(SELECT g.n FROM g)"
        cands = "m c"
    else:
        ids = _q_filtered(conditions, params, "c.id AS id", ordered=False)
        with_sql = "WITH "
        cands = f"({ids}) c"
    return with_sql, guard, cands


def build_aggregate(agg: studio_query.Aggregate, *, object_id: str, package_id: str,
                    access: tuple[Sequence[str], str] | None = None
                    ) -> tuple[str, dict[str, Any]]:
    """The one statement of the aggregate *agg*: its SQL and its binds. Pure.

    The first row holds the count of the fields that are still hot (``v.n``),
    the count of the guard (or NULL with no filter on a field that is not
    hot), and then the columns of ``w``: the count of the groups, the records,
    and for each field of the measures its sum and its count of values. A
    money field adds its lowest and its highest currency. With a group, each
    row then holds the columns of ``p``: the part (0 for a kept group, 1 for
    ``other``), the rank, the key, the records, and the sum and the count of
    each field. With no group in the result, the row holds NULL there.

    C2d-a: *access* is the row rule of the viewer, ``(person keys, address)``,
    as in :func:`build_query`. Each part then holds it (:func:`_q_access`), so
    the groups and the total count only the records that the viewer reads.
    With no *access*, the statement is the one of the owner.
    """
    params: dict[str, Any] = {"oid": object_id, "pid": package_id,
                              "hk": list(agg.hot_keys()), "groups": studio_query.MAX_GROUPS}
    if access is not None:
        params["akeys"], params["me"] = list(access[0]), access[1]
    with_sql, guard, cands = _q_agg_cands(agg, params)
    key, joins = _q_agg_key(agg, params)
    cols = sums = totals = keep = rest = ""
    for j, field in enumerate(agg.measure_fields()):
        params[f"mk{j}"] = field.key
        joins += f" {_q_agg_value(j)}"
        cols += f", mv{j}.v_num AS n{j}"
        sums += f", sum(x.n{j}) AS s{j}, count(x.n{j}) AS c{j}"
        totals += f", sum(a.s{j}) AS ts{j}, sum(a.c{j}) AS tc{j}"
        keep += f", r.s{j}, r.c{j}"
        rest += f", sum(r.s{j}), sum(r.c{j})"
        if field.type == "money":
            cur = _q_agg_currency(j)
            cols += f", {cur} AS q{j}"
            sums += f", min(x.q{j}) AS lo{j}, max(x.q{j}) AS hi{j}"
            totals += f", min(a.lo{j}) AS tlo{j}, max(a.hi{j}) AS thi{j}"
    head = (f"{with_sql}v AS ({_STILL_HOT_SQL}), "
            f"x AS (SELECT {key} AS k{cols} FROM {cands}{joins}), "
            f"a AS (SELECT x.k, count(*) AS n{sums} FROM x GROUP BY x.k), "
            f"w AS (SELECT count(*) AS groups, coalesce(sum(a.n), 0) AS n{totals} FROM a)")
    if agg.group is None:
        return f"{head} SELECT v.n, {guard}, w.* FROM v CROSS JOIN w", params
    ranks = "SELECT a.*, row_number() OVER (ORDER BY a.n DESC, a.k ASC NULLS LAST) AS rk FROM a"
    kept = f"SELECT 0 AS part, r.rk, r.k, r.n{keep} FROM r WHERE r.rk <= :groups"
    folded = f"SELECT 1, NULL, NULL, sum(r.n){rest} FROM r WHERE r.rk > :groups HAVING count(*) > 0"
    return (f"{head}, r AS ({ranks}), p AS (({kept}) UNION ALL ({folded})) "
            f"SELECT v.n, {guard}, w.*, p.* FROM v CROSS JOIN w LEFT JOIN p ON true "
            "ORDER BY p.part, p.rk"), params


def build_aggregate_cells(agg: studio_query.Aggregate, *, object_id: str, package_id: str,
                          access: tuple[Sequence[str], str] | None = None
                          ) -> tuple[str, dict[str, Any]]:
    """C2d-b. The one statement of the cells of the matrix of *agg*, which
    holds two group keys. Pure.

    The first row holds ``v.n`` and the guard, as :func:`build_aggregate`
    does. Then it holds the count of the distinct values of each axis (a
    record with no value is one value), and one row for each cell: the two
    keys, the records, and the sum and the count of each field of the
    measures. A money field adds its lowest and its highest currency in the
    cell. A cell row exists only when each axis holds at most
    ``:axis`` values. The count reads the records under the row rule *access*,
    so the cap never shows how many values hidden rows hold.
    """
    assert agg.group is not None and agg.group2 is not None
    params: dict[str, Any] = {"oid": object_id, "pid": package_id, "hk": list(agg.hot_keys()),
                              "axis": studio_query.MAX_AXIS_VALUES}
    if access is not None:
        params["akeys"], params["me"] = list(access[0]), access[1]
    with_sql, guard, cands = _q_agg_cands(agg, params)
    key, joins = _q_agg_key(agg, params)
    key2, more = _q_agg_key2(agg, params)
    joins += more
    cols = sums = ""
    for j, field in enumerate(agg.measure_fields()):
        params[f"mk{j}"] = field.key
        joins += f" {_q_agg_value(j)}"
        cols += f", mv{j}.v_num AS n{j}"
        sums += f", sum(x.n{j}) AS s{j}, count(x.n{j}) AS c{j}"
        if field.type == "money":
            cols += f", {_q_agg_currency(j)} AS q{j}"
            sums += f", min(x.q{j}) AS lo{j}, max(x.q{j}) AS hi{j}"
    head = (f"{with_sql}v AS ({_STILL_HOT_SQL}), "
            f"x AS (SELECT {key} AS k, {key2} AS k2{cols} FROM {cands}{joins}), "
            "d AS (SELECT (SELECT count(*) FROM (SELECT x.k FROM x GROUP BY x.k) s1) AS d1, "
            "(SELECT count(*) FROM (SELECT x.k2 FROM x GROUP BY x.k2) s2) AS d2), "
            f"a AS (SELECT x.k, x.k2, count(*) AS n{sums} FROM x GROUP BY x.k, x.k2)")
    return (f"{head} SELECT v.n, {guard}, d.d1, d.d2, a.* FROM v CROSS JOIN d "
            "LEFT JOIN a ON d.d1 <= :axis AND d.d2 <= :axis"), params


def _plain_number(value: Decimal) -> Decimal:
    """A number key in one form: ``1`` and ``1.0`` are one group, so the key
    of a whole number has no decimal places."""
    if value == value.to_integral_value():
        return value.quantize(Decimal(1))
    return value.normalize()


def _group_key(group: studio_query.GroupBy, raw: Any) -> Any:
    if raw is None:
        return None
    if group.bucket == "day":
        return raw.date().isoformat()
    if group.bucket == "month":
        return f"{raw.year:04d}-{raw.month:02d}"
    if group.field.type == "number":
        return _plain_number(Decimal(raw))
    if group.field.type == "checkbox":
        return bool(raw)
    return str(raw)


def _group_order(group: studio_query.GroupBy) -> Callable[[AggregateGroup], tuple[Any, ...]]:
    """The order of the kept groups: the key, a select in the order of its
    options, and the group with no value last."""
    options = {o: i for i, o in enumerate(group.field.options or ())}

    def order(g: AggregateGroup) -> tuple[Any, ...]:
        if g.key is None:
            return (2,)
        if group.field.type == "select":
            return (0, options[g.key], "") if g.key in options else (1, 0, str(g.key))
        return (0, g.key)
    return order


def _one_currency(field: FieldSpec, low: Any, high: Any) -> str | None:
    """The one currency of a money sum, or None when no record holds an
    amount. Two currencies, or an amount with no currency, refuse the sum."""
    if low is None and high is None:
        return None
    if low != high or not low:
        raise QueryError(studio_query.OP_NOT_ALLOWED, _CURRENCY_MESSAGE.format(key=field.key),
                         field.key)
    return str(low)


def _measure_values(agg: studio_query.Aggregate, count: int,
                    sums: Mapping[str, tuple[Any, Any]]) -> tuple[Any, ...]:
    """The value of each measure of one group, from its records and the sum
    and the count of the values of each field."""
    out: list[Any] = []
    for measure in agg.measures:
        if measure.field is None:
            out.append(count)
            continue
        total, values = sums[measure.field.key]
        if measure.op == "average":
            out.append(None if not values else Decimal(total) / Decimal(values))
        elif measure.field.type == "money":
            out.append(int(total or 0))
        else:
            out.append(Decimal(total or 0))
    return tuple(out)


_AXIS_MESSAGE = ("An axis of a matrix takes at most {cap} values, and this read holds more. "
                 "Filter first, or bucket the date.")


_RACE_MESSAGE = "The data changed during the read. Try again."


def _cell_rows(agg: studio_query.Aggregate, rows: Sequence[Any], n_records: int,
               currency: Mapping[str, str | None]) -> tuple[AggregateCell, ...]:
    """C2d-b. The cells of the rows of :func:`build_aggregate_cells`, in the
    order of the first key and then the second. A count past
    :data:`~acb_common.studio_query.MAX_AXIS_VALUES` on an axis raises
    :class:`QueryError` ``query_too_big``.

    The cells come from a second statement, so a write may land between the
    two. Each cell holds one currency per money measure, as the total does
    (else the same refusal), and that currency is the one that the first
    statement found. The counts of the cells add up to *n_records*, the count
    of the first statement. Any gap raises the retryable ``query_timeout``."""
    assert agg.group is not None and agg.group2 is not None
    first = rows[0]
    if int(first[2]) > studio_query.MAX_AXIS_VALUES or int(first[3]) > studio_query.MAX_AXIS_VALUES:
        raise QueryError(studio_query.TOO_BIG,
                         _AXIS_MESSAGE.format(cap=studio_query.MAX_AXIS_VALUES))
    fields = agg.measure_fields()
    cells: list[AggregateCell] = []
    seen = 0
    for row in rows:
        if row[6] is None:
            continue  # no record, so no cell
        count = int(row[6])
        seen += count
        at = 7
        sums: dict[str, tuple[Any, Any]] = {}
        for f in fields:
            sums[f.key] = (row[at], int(row[at + 1] or 0))
            at += 2
            if f.type == "money":
                # A cell with no amount has no currency, and its sum is 0.
                cur = _one_currency(f, row[at], row[at + 1])
                if cur is not None and cur != currency.get(f.key):
                    raise QueryError(studio_query.TIMEOUT, _RACE_MESSAGE)
                at += 2
        cells.append(AggregateCell(_group_key(agg.group, row[4]), _group_key(agg.group2, row[5]),
                                   count, _measure_values(agg, count, sums)))
    if seen != n_records:
        raise QueryError(studio_query.TIMEOUT, _RACE_MESSAGE)
    by_first, by_second = _group_order(agg.group), _group_order(agg.group2)
    cells.sort(key=lambda c: (by_first(AggregateGroup(c.key, 0, ())),
                              by_second(AggregateGroup(c.key2, 0, ()))))
    return tuple(cells)


def _aggregate_result(agg: studio_query.Aggregate, rows: Sequence[Any],
                      cell_rows: Sequence[Any] = ()) -> AggregateResult:
    """The result of the rows of :func:`build_aggregate`. A money sum of two
    currencies raises :class:`QueryError` here, before any value leaves."""
    fields = agg.measure_fields()
    first = rows[0]
    at = 2
    n_groups, n_records = int(first[at]), int(first[at + 1])
    at += 2
    totals: dict[str, tuple[Any, Any]] = {}
    currency: dict[str, str | None] = {}
    for field in fields:
        totals[field.key] = (first[at], int(first[at + 1] or 0))
        at += 2
        if field.type == "money":
            currency[field.key] = _one_currency(field, first[at], first[at + 1])
            at += 2
    currencies = tuple(currency.get(m.field.key) if m.field is not None
                       and m.op in ("sum", "average") else None for m in agg.measures)
    total = AggregateGroup(None, n_records, _measure_values(agg, n_records, totals))
    if agg.group is None:
        return AggregateResult(agg.measures, currencies, (), None, 0, total)
    kept: list[AggregateGroup] = []
    other: AggregateGroup | None = None
    for row in rows:
        part = row[at]
        if part is None:
            continue  # no record, so no group
        count = int(row[at + 3])
        sums = {f.key: (row[at + 4 + 2 * i], int(row[at + 5 + 2 * i] or 0))
                for i, f in enumerate(fields)}
        values = _measure_values(agg, count, sums)
        if int(part) == 0:
            kept.append(AggregateGroup(_group_key(agg.group, row[at + 2]), count, values))
        else:
            other = AggregateGroup(None, count, values)
    kept.sort(key=_group_order(agg.group))
    cells = (_cell_rows(agg, cell_rows, n_records, currency)
             if agg.group2 is not None else ())
    return AggregateResult(agg.measures, currencies, tuple(kept), other,
                           max(0, n_groups - studio_query.MAX_GROUPS), total, cells)


async def _read_aggregate(timed: _Timed, oid: str, pid: str, filter: Any, group_by: Any,
                          measures: Any, access: tuple[Sequence[str], str] | None = None
                          ) -> tuple[studio_query.Aggregate, list[Any], list[Any]]:
    """The fields, then the aggregate statement. A field that turned cold
    after the store read the fields has lost its hot rows, so the store reads
    the fields and runs the aggregate once more, as :func:`_read_page` does.
    With two group keys (C2d-b), a second statement reads the cells. It holds
    the same row rule, and it checks ``v.n`` too. The third item is its rows,
    and it is empty with fewer than two keys."""
    for _ in range(2):
        agg = studio_query.parse_aggregate(await _fields(timed, oid), filter, group_by, measures)
        sql, params = build_aggregate(agg, object_id=oid, package_id=pid, access=access)
        rows = (await timed.execute(text(sql), params)).all()
        if int(rows[0][0]) == len(agg.hot_keys()):
            _check_hot_or_small(rows, agg.query())
            if agg.group2 is None:
                return agg, rows, []
            sql, params = build_aggregate_cells(agg, object_id=oid, package_id=pid, access=access)
            cells = (await timed.execute(text(sql), params)).all()
            if int(cells[0][0]) == len(agg.hot_keys()):
                _check_hot_or_small(cells, agg.query())
                return agg, rows, cells
    raise QueryError(studio_query.TIMEOUT, _CHANGED_MESSAGE)


def _refuse_hidden_aggregate(view: _View, items: Sequence[Mapping[str, Any]],
                             groups: Sequence[Mapping[str, Any]],
                             measures: Sequence[Mapping[str, Any]]) -> None:
    """C2d-a. A filter, a group or a measure on a key that is hidden from the
    viewer would show the value, so it is refused before any read. C2d-b:
    *groups* holds each group key, so a hidden key on the second axis is
    refused too."""
    _refuse_hidden_query(view, items, None)
    for group in groups:
        _refuse_query_key(view, group.get("field"), "group by it")
    for measure in measures:
        _refuse_query_key(view, measure.get("field"), "total it")


def _empty_aggregate(agg: studio_query.Aggregate) -> AggregateResult:
    """C2d-a. The result for a viewer whose roles read no record: no group, a
    total of 0, and the measures that the caller asked for, each at zero."""
    zero = {f.key: (0, 0) for f in agg.measure_fields()}
    total = AggregateGroup(None, 0, _measure_values(agg, 0, zero))
    return AggregateResult(agg.measures, (None,) * len(agg.measures), (), None, 0, total)


async def aggregate_records(db: Any, *, package_id: str, object_id: str, viewer: Viewer,
                            filter: Any = None, group_by: Any = None,
                            measures: Any = None) -> AggregateResult | None:
    """Group the records of the object *object_id* of the package
    *package_id*, and take a count, a sum or an average of each group (C2b).
    Answers None when the bound org holds no such object in that package.

    ``acb_common.studio_query.parse_aggregate`` checks the input: the filter of
    C2a, one group and the measures, each on a hot field. A refusal raises
    :class:`~acb_common.studio_query.QueryError`, and the session stays usable.
    One statement reads the groups, the total and the currency of a money sum,
    under the one deadline of :data:`~acb_common.studio_query.TIMEOUT_MS` and
    the guard ``hot_or_small``. A money sum is refused unless the ``data`` of
    each record that it adds holds one currency, as the CRM does (HANDOFF
    H-333). The :data:`~acb_common.studio_query.MAX_GROUPS` groups with the
    most records stay, and the rest fold into :attr:`AggregateResult.other`.

    C2d-b: *group_by* may be a list of two groups, the row axis and the column
    axis. The result then also holds :attr:`AggregateResult.cells`. An axis
    with more than :data:`~acb_common.studio_query.MAX_AXIS_VALUES` values
    that the viewer reads is refused with ``query_too_big``, and nothing folds.

    C2d-a: *viewer* is REQUIRED, and the call reads what :func:`query_records`
    reads for it. The row rule joins each part of the one statement. A filter,
    a group or a measure on a hidden key is refused. A viewer whose roles read
    no record gets a total of 0 and no group.
    """
    who = _check_viewer(viewer)
    deadline = _clock() + studio_query.TIMEOUT_MS / 1000
    oid = _uuid(object_id, "object_id")
    pid = _uuid(package_id, "package_id")
    items, groups, shaped = studio_query.check_aggregate_shape(filter, group_by, measures)
    await _warm_f8(db, deadline)
    async with _time_limit(db, deadline) as timed:
        view = await _view(timed, oid, pid, who)
        if view is None:
            return None
        _refuse_hidden_aggregate(view, items, groups, shaped)
        if not view.scope.reads:
            fields = await _fields(timed, oid)
            return _empty_aggregate(
                studio_query.parse_aggregate(fields, filter, group_by, measures))
        access = (view.scope.where_keys, who.email) if view.scope.row_bound else None
        agg, rows, cell_rows = await _read_aggregate(
            timed, oid, pid, filter, group_by, measures, access)
    return _aggregate_result(agg, rows, cell_rows)


# --- the batch (C1b) --------------------------------------------------------
#
# The steps of one batch, in one SAVEPOINT:
#
#   1. the org lock, once
#   2. the object rows, in ascending object id, then the fields and the rules
#   3. the record rows, in ascending (object_id, record_id)
#   4. the writes, in list order
#   5. `range` on the last value of each written record
#   6. `unique` and `group_sum_min`, once for each touched key. On a floor of
#      0 or less, a key that the batch does not lower reads nothing.
#
# Steps 5 and 6 run after all the writes, so a stock move is judged on the net.
# Step 6 reads in a later statement than the lock, so its snapshot holds each
# committed write of the org (READ COMMITTED).

_WRITE_OPS = ("create", "update", "delete")


@dataclass(frozen=True)
class _Held:
    """An object of a batch, under its row lock."""

    name: str
    fields: list[FieldSpec]
    rules: tuple[Rule, ...]
    #: The formulas of the object, checked once for the batch (C7a). None when it has none.
    plan: FormulaPlan | None = None
    #: C8a. The scope of the viewer of the batch on this object.
    scope: Scope | None = None
    #: C8a. The roll-up targets of this object that the viewer may not read.
    tainted: frozenset[str] = frozenset()
    #: C8a fix round 1 (P1-4). The keys that the viewer may not write, because
    #: a rule answers from data that the viewer cannot read.
    blocked: frozenset[str] = frozenset()
    #: C8a fix round 3. The names of the rules that answer from data that the
    #: viewer cannot read (``studio_access.tainted_rules``). Each key that one
    #: reads is blocked, so on a change it never runs (:func:`_check_records`).
    taint: frozenset[str] = frozenset()
    #: OPM-1a. The two object options.
    append_only: bool = False
    writer: str | None = None
    #: SHARE-2b. The keys that no answer and no refusal text of the batch shows.
    withheld: frozenset[str] = frozenset()
    #: SHARE-2c. The keys that the answer marks, and the keys that no refusal
    #: text follows (``studio_access.marked_keys`` and ``quiet_keys``).
    marked: frozenset[str] = frozenset()
    quiet: frozenset[str] = frozenset()

    def view(self) -> _View:
        """The view of the viewer of the batch, as a read builds it."""
        assert self.scope is not None
        return _View(self.scope, self.rules, self.tainted, withheld=self.withheld,
                     marked=self.marked)

    @property
    def computed(self) -> frozenset[str]:
        """The keys that a formula, a roll-up or a lookup (C19) fills. No caller
        writes them."""
        return frozenset(str(r.target) for r in self.rules if r.kind in (FORMULA, ROLLUP, LOOKUP))

    @property
    def frozen(self) -> frozenset[str]:
        """Fix round 3. The formulas that keep their stored value on a change:
        a tainted formula, and a formula whose target is blocked. The viewer
        cannot change any key that one reads, so a new run would give the
        stored value, and it would read data that the viewer cannot read."""
        return frozenset(r.name for r in self.rules if r.kind == FORMULA and (
            r.name in self.taint or str(r.target) in self.blocked))

    @property
    def pinned(self) -> frozenset[str]:
        """Fix round 3 (rule 4). The keys that a create sets also at their
        default: the keys of a tainted ``unique``, and the groups of a tainted
        ``group_sum_min`` with a floor above 0. Each one counts the new record
        among records that the viewer cannot read."""
        return frozenset(str(k) for r in self.rules if r.name in self.taint and (
            r.kind == UNIQUE or (r.kind == GROUP_SUM_MIN and not floor_holds_at_zero(r)))
            for k in r.keys)


@dataclass
class _Mark:
    """One record that a batch writes. ``before`` is its data before the
    batch, and ``after`` its data now. None means no such record."""

    object_id: str
    index: int
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    #: True for a parent that only a roll-up changed (C7b). A formula of the parent
    #: can read a roll-up target and fill a key, so its key rules run too. A key rule
    #: that reads no field that the derived write changed is skipped
    #: (:func:`_derived_moves`).
    derived: bool = False


class _Batch:
    """The state of one batch. ``index`` names the write that runs now, so an
    error gets its place in the list."""

    def __init__(self, who: str, pid: str, steps: Sequence[Write], viewer: Viewer,
                 via: tuple[str, str] | None = None,
                 logic_module: str | None = None) -> None:
        self.who = who
        #: OPM-1a. The logic module whose apply step sent the batch, or None.
        #: Only ``logic/apply.py`` sets it (:func:`apply_writes`).
        self.logic_module = logic_module
        self.pid = pid
        self.steps = steps
        #: C8a. The viewer of the batch, and whether the viewer owns the package.
        self.viewer = viewer
        self.owner = False
        #: The way the batch came (C4a-1), checked by :func:`_via`. Each
        #: history row of the batch names it.
        self.via = via
        self.objects: dict[str, _Held] = {}
        self.marks: dict[tuple[str, str], _Mark] = {}
        self.index = 0
        #: D22c-1 fix round 3. The history row id of each write, by its index.
        self.change_ids: dict[int, int] = {}
        #: The roll-ups that read an object of this batch (C7b): the object id of
        #: the parent, its name and the rule.
        self.rollups: list[tuple[str, str, Rule]] = []
        #: The id of each object of the batch, by name.
        self.names: dict[str, str] = {}
        #: The fields that any roll-up of the package reads, for each source name.
        self.readers: dict[str, set[str]] = {}
        #: The first write that made each parent stale, for the place of an error.
        self.firsts: dict[tuple[str, str], int] = {}
        #: The lines relation of each line object of the batch (C13), by its id.
        self.lines: dict[str, _Lines] = {}
        #: The id of the record that each create of the batch made, by its place.
        self.made: dict[int, str] = {}
        #: The last write that gave each line a new parent (C13), for the place
        #: of a refusal.
        self.moved: dict[tuple[str, str], int] = {}
        #: C15a. The day of the batch in the zone of the org, as YYYY-MM-DD. It
        #: is read once, under the org lock, by :func:`_batch_day`.
        self.day: str | None = None
        #: D22b-1. The database clock of the batch, as a ``datetime`` value. It
        #: is read once, by :func:`_fill_notes`.
        self.now: str | None = None
        #: The sources, the deadline and the count of the lookups (C19).
        self.lookups: _Lookups = _Lookups()
        #: BRAIN-12d. The CRM record that a merge kept, by ``(target, id)`` of the one that went.
        self.kept: Mapping[tuple[str, str], str] = {}
        #: STU-FILE Q9. The staged uploads that the batch claimed, and the
        #: uploads that it released, for the audit row of the door.
        self.files_claimed = 0
        self.files_released = 0


@dataclass(frozen=True)
class _Lines:
    """One lines relation of the package (C13): the parent object, its field,
    and ``via``, the field of the line object that names the parent."""

    parent_id: str
    parent: str
    key: str
    via: str


def _clean_write(write: Any) -> Write:
    """One write with its ids in the UUID form. Runs no statement."""
    if not isinstance(write, Write) or write.op not in _WRITE_OPS:
        raise ObjectStoreError(f"A write is a Write with the op {', '.join(_WRITE_OPS)}.")
    oid = _uuid(write.object_id, "object_id")
    if write.parent is not None and (
            write.op == "delete" or type(write.parent) is not int or write.parent < 0):
        raise ObjectStoreError("parent is the place of an earlier write, on a create or an update.")
    if write.op == "create":
        if write.record_id is not None:
            raise ObjectStoreError("A create takes no record_id, because the store gives the id.")
        return replace(write, object_id=oid)
    rid = _uuid(write.record_id, "record_id")
    if write.op == "update" and not isinstance(write.data, Mapping):
        raise ObjectStoreError("changes must be an object of field values")
    if write.op == "delete" and write.data is not None:
        raise ObjectStoreError("A delete takes no data.")
    return replace(write, object_id=oid, record_id=rid)


def _clean_writes(writes: Any) -> list[Write]:
    """The checks of a batch that need no statement, the cap first."""
    if isinstance(writes, str | bytes | Mapping) or not isinstance(writes, Sequence):
        raise ObjectStoreError("writes must be a list of writes")
    if len(writes) > MAX_WRITES_PER_BATCH:
        raise BudgetExceeded(f"A batch holds at most {MAX_WRITES_PER_BATCH} writes.")
    out: list[Write] = []
    for i, write in enumerate(writes):
        try:
            clean = _clean_write(write)
            if clean.parent is not None and (
                    clean.parent >= i or out[clean.parent].op not in ("create", "update")):
                raise ObjectStoreError(
                    "parent is the place of an earlier create or update in the batch.")
            out.append(clean)
        except ObjectStoreError as exc:
            raise BatchError(i, exc) from exc
    return out


async def _find_rollups(db: Any, batch: _Batch) -> None:
    """Step 1b (C7b). Find the parent objects: the objects of the package whose
    rules hold a roll-up that reads an object of this batch. The org lock is
    held, and every change of a rule takes it too, so the answer is stable.
    A package with no roll-up costs one statement."""
    found = await _package_rollups(db, batch.pid, strict=True)
    if not found:
        return
    rows = (await db.execute(text(_OBJECT_NAMES_SQL), {
        "pid": batch.pid, "oids": sorted({s.object_id for s in batch.steps})})).all()
    batch.names = {str(r[1]): str(r[0]) for r in rows}
    for oid, owner, rule in found:
        batch.readers.setdefault(str(rule.source), set()).update(rule.source_keys())
        if rule.source in batch.names:
            batch.rollups.append((oid, owner, rule))


async def _lock_objects(db: Any, batch: _Batch) -> None:
    """Step 2. The second statement of each object follows its row lock. The
    parent objects of the roll-ups join the list, so all come in one order."""
    first: dict[str, int] = {}
    writes: set[str] = set()
    #: OPM-1a. The first update or delete of each object, for the place of a refusal.
    changing: dict[str, int] = {}
    for i, step in enumerate(batch.steps):
        first.setdefault(step.object_id, i)
        if step.op != "delete":
            writes.add(step.object_id)
        if step.op != "create":
            changing.setdefault(step.object_id, i)
    for parent, _, _ in batch.rollups:
        first.setdefault(parent, 0)
        writes.add(parent)  # a derived write computes the formulas of the parent
    stepped = {step.object_id for step in batch.steps}
    for oid in sorted(first):
        batch.index = first[oid]
        row = (await db.execute(text(_SHARE_OBJECT_SQL), {"oid": oid, "pid": batch.pid})).first()
        if row is None:
            raise RecordNotFound("This package holds no such object.")
        append_only, writer = bool(row[4]), None if row[5] is None else str(row[5])
        fields = await _fields(db, oid)
        rules = stored_rules(_json(row[1]))
        # A delete computes nothing, so only a create or an update builds the plan.
        plan = plan_formulas(rules, str(row[0]), fields) if oid in writes else None
        batch.owner = row[3] is not None and str(row[3]) == batch.viewer.email
        # SHARE-1a: under the row lock, so the grants of this scope are the ones
        # that bind until the commit. A difference raises AccessChanged.
        # SHARE-2b: the stored levels of the fields that this lock read.
        grants = stored_access(_json(row[2]))
        levels = {f.key: f.level for f in fields if f.level != NORMAL}
        scope = scope_for(grants, batch.viewer, owner=batch.owner,
                          rules=rules, name=str(row[0]), sensitive=levels)
        if oid in stepped and not scope.writes:
            raise AccessDenied(f"Your roles in this app cannot change records of `{row[0]}`.")
        if oid in stepped:
            # OPM-1a: the options refuse before any record statement. They come
            # after the scope check, so a viewer with no write role gets the
            # plain refusal and never learns the name of the writer module.
            _check_writer(batch, str(row[0]), writer)
            if append_only and oid in changing:
                batch.index = changing[oid]
                raise AppendOnly(_append_only_text(str(row[0])))
        view = await _build_view(db, batch.pid, batch.viewer, scope, rules=rules,
                                 owner=batch.owner, is_open=grants is None, levels=levels)
        # Fix round 1 (P1-4): the roll-ups of other objects that read this one.
        readers = [r for _, _, r in batch.rollups if r.source == str(row[0])]
        # SHARE-2b: the right decides a write, and the surface does not.
        hidden = view.no_right()
        blocked = blocked_keys(scope, rules, hidden, readers)
        taint = tainted_rules(scope, rules, hidden)
        batch.objects[oid] = _Held(str(row[0]), fields, rules, plan, scope, view.tainted, blocked,
                                   taint, append_only, writer, view.withheld, view.marked,
                                   quiet_keys(levels, batch.viewer.surface))
    _block_children(batch)


def _append_only_text(name: str) -> str:
    """OPM-1a. The one text of an update or a delete of an append-only record."""
    return (f"Records of `{name}` are append-only, so they cannot change or go. "
            "Post a new record that corrects it.")


def _writer_text(writer: str, name: str) -> str:
    """OPM-1a. The one text of a write of an object that a logic module writes."""
    return f"Only the logic module `{writer}` writes records of `{name}`, so use its action."


def _check_writer(batch: _Batch, name: str, writer: str | None) -> None:
    """OPM-1a. A record of an object with a ``writer`` is written only by the
    apply step of that module. The batch names its module in ``logic_module``."""
    if writer is not None and batch.logic_module != writer:
        raise WriterOnly(_writer_text(writer, name))


def _block_children(batch: _Batch) -> None:
    """Fix rounds 2 and 3, the second pass of step 2. A roll-up whose target is
    a blocked key of the parent moves with each child write, so the keys that
    the roll-up reads in the child are blocked too: a refusal of the parent
    rule would show the hidden data. The child then blocks each input of a
    formula that fills one of them (``close_inputs``), so `amount = qty *
    price` blocks `price`. The pass runs to a fixpoint, because a child can be
    the parent of another roll-up. The sets only grow, so it ends."""
    grown = True
    while grown:
        grown = False
        for parent, _, rule in batch.rollups:
            above = batch.objects.get(parent)
            if above is None or rule.target is None or rule.target not in above.blocked:
                continue
            child = batch.names.get(str(rule.source))
            held = batch.objects.get(child) if child is not None else None
            if held is None:
                continue
            more = close_inputs(held.blocked | set(rule.source_keys()), held.rules)
            if more != held.blocked:
                batch.objects[str(child)] = replace(held, blocked=more)
                grown = True


async def _lock_records(db: Any, batch: _Batch) -> None:
    """Step 3. A record that two writes name is locked once."""
    first: dict[tuple[str, str], int] = {}
    for i, step in enumerate(batch.steps):
        if step.record_id is not None:
            first.setdefault((step.object_id, step.record_id), i)
    for (oid, rid), index in sorted(first.items()):
        batch.index = index
        binds = {"oid": oid, "rid": rid, "pid": batch.pid}
        scope = batch.objects[oid].scope
        assert scope is not None
        # C8a: a record that the row rule of the viewer does not read is not found.
        sql = _scoped(_LOCK_RECORD_SQL, _LOCK_RECORD_SCOPED_SQL, scope, binds)
        row = (await db.execute(text(sql), binds)).first()
        if row is None:
            raise RecordNotFound("This package holds no such record.")
        data = dict(_json(row[2]))
        batch.marks[(oid, rid)] = _Mark(oid, index, data, data)


def _live_mark(batch: _Batch, step: Write) -> _Mark:
    """The mark of the record of an update or a delete. An earlier write of
    the batch may have deleted it."""
    mark = batch.marks[(step.object_id, str(step.record_id))]
    if mark.after is None:
        raise RecordNotFound("An earlier write of this batch deleted this record.")
    return mark


# --- a save that follows a CRM merge (BRAIN-12d) ---------------------------------
#
# A screen or a card that was open before a merge of two CRM records sends the id of the
# record that is gone. `_find_kept` asks once for a batch, after the locks, which record
# stayed. `_follow_merges` then puts it in each field, after the check of the form of the
# values and before the access rules. The spec is `ai_studio_rows/BRAIN-12.md`.
#
# The store imports no route and names no table of the CRM, so `routes/crm/merge.py` gives
# the read to :func:`set_core_follow` when Python imports it.


@dataclass(frozen=True)
class CoreFollow:
    """What the CRM gives to the store: the targets that can merge, a test with no statement
    that some org uses the follow, and the read. The read gets the session, the bound org and
    ``(target, id)`` pairs. It answers the live record that stayed, for each pair that a
    merge took away. It takes no lock."""

    targets: frozenset[str]
    on: Callable[[], bool]
    read: Callable[[Any, str, Sequence[tuple[str, str]]],
                   Awaitable[Mapping[tuple[str, str], str]]]


_CORE_FOLLOW: CoreFollow | None = None


def set_core_follow(follow: CoreFollow | None) -> None:
    """Register the read of the CRM. ``routes/crm/merge.py`` is the one caller."""
    global _CORE_FOLLOW
    _CORE_FOLLOW = follow


async def kept_core_records(db: Any, org: str, asked: Iterable[tuple[str, str]]
                            ) -> dict[tuple[str, str], str]:
    """BRAIN-12b. The live CRM record that stayed, for each ``(target, id)`` of *asked* that a
    merge took away. For the names of the action door, which holds no lock of the store."""
    follow = _CORE_FOLLOW
    if follow is None:
        return {}
    pairs = sorted({(t, i) for t, i in asked if t in follow.targets and _plain_id(i)})
    return dict(await follow.read(db, org, pairs)) if pairs else {}


def _core_fields(held: _Held, targets: Collection[str]) -> list[tuple[FieldSpec, str]]:
    """Each relation field of *held* that names a CRM kind of *targets*, with that kind."""
    return [(f, to) for f in held.fields
            if f.type == "relation" and f.lines is None and isinstance(f.to, str)
            and (to := CORE_TARGET_ALIASES.get(f.to, f.to)) in targets]


def _held_ids(field: FieldSpec, data: Mapping[str, Any] | None) -> set[str]:
    return {relation_key(i) for i in _relation_ids(field, (data or {}).get(field.key))}


async def _find_kept(db: Any, batch: _Batch) -> None:
    """Step 3b (BRAIN-12d). Ask once for the new CRM ids of the batch. A batch with none,
    and each batch while no org uses the follow, runs no statement."""
    follow = _CORE_FOLLOW
    if follow is None or not follow.on():
        return
    times = Counter((s.object_id, s.record_id) for s in batch.steps if s.record_id is not None)
    wanted: dict[tuple[str, str], int] = {}
    for index, step in enumerate(batch.steps):
        if step.op == "delete" or not isinstance(step.data, Mapping):
            continue
        ident = (step.object_id, str(step.record_id))
        # A record that two writes name can change in between, so each of its ids is asked.
        mark = batch.marks.get(ident) if times[(step.object_id, step.record_id)] == 1 else None
        for field, target in _core_fields(batch.objects[step.object_id], follow.targets):
            new = _held_ids(field, step.data) - _held_ids(field, mark.before if mark else None)
            for ident_ in new:
                if _plain_id(ident_):
                    wanted.setdefault((target, ident_), index)
    if not wanted:
        return
    # A timeout names the first write that asked, not the last record that was locked.
    batch.index = min(wanted.values())
    deadline = _clock() + studio_query.TIMEOUT_MS / 1000
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        org = (await timed.execute(text(_BOUND_ORG_SQL), {})).scalar_one()
        batch.kept = await follow.read(timed, str(org), sorted(wanted))


def _follow_merges(batch: _Batch, held: _Held, before: Mapping[str, Any] | None,
                   data: dict[str, Any]) -> dict[str, Any]:
    """*data* with the kept record in the place of each merged one that the field did not
    hold in *before*. An id that it holds already stays, so an old link blocks no edit."""
    if not batch.kept:
        return data
    out = dict(data)
    for field, target in _core_fields(held, {t for t, _ in batch.kept}):
        value, old = data.get(field.key), _held_ids(field, before)

        def kept(item: Any, target: str = target, old: set[str] = old) -> Any:
            ident = relation_key(item["id"]) if isinstance(item, Mapping) else ""
            stays = None if ident in old else batch.kept.get((target, ident))
            return item if stays is None else {**item, "id": stays}

        if value is not None:
            out[field.key] = [kept(v) for v in value] if isinstance(value, list) else kept(value)
    return out


# --- the lines (C13) ------------------------------------------------------------
#
# A lines relation is a relation field of a parent object, with `lines` naming
# the field of the line object (`via`) that points back to the parent. The
# parent holds no value for it. The door saves a parent and its lines as ONE
# batch, so they are written all or none. Three steps join the batch:
#
#   1c. `_find_lines` reads the lines relations of the package after the org
#       lock, and `_check_lines_fit` checks each one against the fields of its
#       line object after the object locks. A relation that does not fit
#       refuses the batch (it fails closed).
#   4.  A write with `parent` is linked to the create or the update of its parent
#       earlier in the batch (`_link`). A linked create gets `via` from that
#       record, and a linked update must be a line of it. Neither names `via`.
#   4a. `_check_line_parents` runs after the writes. A line that names a new
#       parent by itself, on a create or a move, must name a record of the
#       parent object of this package. A record of another package or another
#       org is not found, so the line is refused.


def _parent_of(via: str, data: Mapping[str, Any] | None) -> str | None:
    """The parent id that a line names in its field *via*, in the one form of
    a hot relation, or None."""
    raw = None if data is None else data.get(via)
    if isinstance(raw, Mapping) and isinstance(raw.get("id"), str):
        return relation_key(raw["id"])
    return None


def _link(batch: _Batch, step: Write) -> tuple[_Lines, str] | None:
    """The lines relation of a linked write, and the id of its parent record,
    or None for a write with no ``parent``. Runs no statement."""
    if step.parent is None:
        return None
    link = batch.lines.get(step.object_id)
    parent = batch.steps[step.parent]
    if link is None or parent.object_id != link.parent_id:
        raise RecordError("This write is not a line of the record of its parent write.")
    if isinstance(step.data, Mapping) and link.via in step.data:
        raise FieldError(link.via, f"Field `{link.via}` of a line comes from the record that "
                         "it is saved with. Remove it from the line.")
    rid = batch.made[step.parent] if parent.op == "create" else str(parent.record_id)
    return link, rid


async def _find_lines(db: Any, batch: _Batch) -> None:
    """Step 1c (C13). The lines relation of each line object of the batch. The
    org lock is held, and every change of a field takes it too, so the answer is
    stable. One statement. An object that two relations name refuses the batch,
    because its parent would be unclear."""
    rows = (await db.execute(text(_LINES_SQL), {"pid": batch.pid})).all()
    first: dict[str, int] = {}
    for i, step in enumerate(batch.steps):
        first.setdefault(step.object_id, i)
    for parent_id, parent, key, via, child_id, child in rows:
        if child_id is None or str(child_id) not in first:
            continue
        if str(child_id) in batch.lines:
            batch.index = first[str(child_id)]
            raise RecordError(f"Object `{child}` is the lines of two fields. "
                              "Publish the app again with one.")
        batch.lines[str(child_id)] = _Lines(str(parent_id), str(parent), str(key), str(via))


def _check_lines_fit(batch: _Batch) -> None:
    """Step 1c (C13), after the object locks. Fail closed: a stored lines
    relation that does not fit its line object now refuses the batch. The rule
    is ``studio_fields.lines_problem``, the one that A2 runs."""
    for oid, link in batch.lines.items():
        held = batch.objects[oid]
        spec = FieldSpec(key=link.key, type="relation", to=held.name, lines=link.via)
        problem = lines_problem(link.parent, spec, held.name, held.fields)
        if problem is not None:
            batch.index = next(i for i, s in enumerate(batch.steps) if s.object_id == oid)
            raise RecordError(f"The lines of `{link.parent}` do not fit now. {problem}")


def _plain_id(value: str) -> bool:
    """True for a record id in its one form: 36 lower-case characters with 4
    dashes. Python also reads `urn:uuid:`, `uuid:`, braces, capitals and 32 digits
    as a UUID, and Postgres refuses some of them, so the store takes none of them
    for a parent."""
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _bad_parent(link: _Lines) -> FieldError:
    return FieldError(link.via, f"Field `{link.via}` takes a record id of `{link.parent}` in "
                      "one form: 36 lower-case characters with 4 dashes. Send the id as the "
                      "app gave it.")


def _line_moves(batch: _Batch, oid: str, before: Mapping[str, Any] | None,
                after: Mapping[str, Any]) -> bool:
    """True when a write gives a line a new parent (C13). It runs before the
    statement of the write. A write that sets the parent field must send the
    one form of the id, also for the same parent, so a refusal comes before
    any statement reads it. A write that leaves the value as it is checks
    nothing, so an old value never blocks another change of the line."""
    link = batch.lines.get(oid)
    raw = None if link is None else after.get(link.via)
    rid = raw.get("id") if isinstance(raw, Mapping) else None
    if link is None or not isinstance(rid, str):
        return False
    old = None if before is None else before.get(link.via)
    if isinstance(old, Mapping) and old.get("id") == rid:
        return False
    if not _plain_id(rid):
        raise _bad_parent(link)
    return before is None or relation_key(rid) != _parent_of(link.via, before)


def _new_parents(batch: _Batch) -> dict[str, dict[str, tuple[int, _Lines]]]:
    """The parent ids that the lines of the batch name by themselves, by
    parent object, each with the last write that moved the line. A write that
    keeps the parent of the line names none.

    A linked create took its parent from the batch, so it needs no read. Its
    parent must still be there at the end of the batch: a later delete of the
    parent refuses the line. An id of another form is refused again here, so
    no such id reaches the statement."""
    out: dict[str, dict[str, tuple[int, _Lines]]] = {}
    for (oid, rid), mark in sorted(batch.marks.items(), key=lambda kv: kv[1].index):
        link = batch.lines.get(oid)
        if link is None or mark.after is None:
            continue
        new = _parent_of(link.via, mark.after)
        if new is None or (mark.before is not None and new == _parent_of(link.via, mark.before)):
            continue
        batch.index = batch.moved.get((oid, rid), mark.index)
        if not _plain_id(new):
            raise _bad_parent(link)
        if mark.before is None and batch.steps[mark.index].parent is not None:
            parent = batch.marks.get((link.parent_id, new))
            if parent is None or parent.after is None:
                raise _no_parent(link)
            continue
        out.setdefault(link.parent_id, {}).setdefault(new, (batch.index, link))
    return out


async def _parent_scope(db: Any, batch: _Batch, oid: str, name: str) -> Scope:
    """C8a. The scope of the viewer of the batch on the parent object *oid*,
    which has the name *name* (SHARE-1a: it finds the installed grants). It
    serves the row rule only, so it takes no level (SHARE-2b).
    A parent object that the batch writes has its scope already. A parent
    object that is gone reads nothing."""
    held = batch.objects.get(oid)
    if held is not None and held.scope is not None:
        return held.scope
    if batch.owner:
        return Scope(batch.viewer.email, True)
    rows = (await db.execute(text(_OBJECT_ACCESS_SQL), {"oid": oid, "pid": batch.pid})).all()
    if not rows:
        return Scope(batch.viewer.email, False)
    return scope_for(stored_access(_json(rows[0][0])), batch.viewer, owner=False, name=name)


def _no_parent(link: _Lines) -> FieldError:
    return FieldError(link.via, f"Field `{link.via}` names no `{link.parent}` record of this "
                      f"app. Pick a record of `{link.parent}` in this app.")


async def _check_line_parents(db: Any, batch: _Batch, deadline: float) -> None:
    """Step 4a (C13). Each new parent of a line is a record of the parent
    object of this package. One statement for each parent object, under the one
    deadline of the batch. The org lock is held, and every record write takes
    it first, so no parent goes before the commit."""
    wanted = _new_parents(batch)
    if not wanted:
        return
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        for parent_id, ids in sorted(wanted.items()):
            binds = {"oid": parent_id, "pid": batch.pid, "ids": sorted(ids)}
            # C8a: a parent that the viewer cannot read is not found, so its
            # refusal is the one of a parent that is not there.
            scope = await _parent_scope(timed, batch, parent_id,
                                        next(iter(ids.values()))[1].parent)
            sql = _scoped(_LINE_PARENTS_SQL, _LINE_PARENTS_SCOPED_SQL, scope, binds)
            found = {str(r[0]) for r in (await timed.execute(text(sql), binds)).all()}
            for rid, (index, link) in sorted(ids.items(), key=lambda kv: kv[1][0]):
                if rid not in found:
                    batch.index = index
                    raise _no_parent(link)


def _no_change_right(batch: _Batch, via: str, parent: str) -> Exception:
    """The one text of a child write whose parent the viewer cannot read, or
    cannot write, or that is not there. SHARE-1a: a parent object that only a
    newer version declares gives :class:`AccessChanged`, so no text names it."""
    if batch.viewer.installed is not None and parent not in batch.viewer.installed:
        return AccessChanged(parent)
    return ParentDenied(via, f"Field `{via}` names no `{parent}` record that you can change.")


def _line_parents_of(batch: _Batch) -> dict[tuple[str, str], dict[str, tuple[int, str]]]:
    """SHARE-1a. The parent records of each line that the batch writes, by the
    parent object (its id and name), each with the place of the write and the
    link field. A create gives the new parent, a delete the old one, and a move
    both. A parent that the batch writes too is left out, because its own write
    ran the row rule."""
    out: dict[tuple[str, str], dict[str, tuple[int, str]]] = {}
    for (oid, rid), mark in sorted(batch.marks.items(), key=lambda kv: kv[1].index):
        link = batch.lines.get(oid)
        if link is None:
            continue
        for data in (mark.before, mark.after):
            parent = _parent_of(link.via, data)
            if parent is None or (link.parent_id, parent) in batch.marks:
                continue
            out.setdefault((link.parent_id, link.parent), {}).setdefault(
                parent, (batch.moved.get((oid, rid), mark.index), link.via))
    return out


async def _check_line_rights(db: Any, batch: _Batch, deadline: float) -> None:
    """Step 4a' (SHARE-1a, finding 6). The viewer may write the parent record of
    each line that the batch writes, also with no roll-up. ``_lock_parents``
    sees only the parents of a roll-up. The owner, and a caller that no install
    binds, run no statement."""
    if batch.owner or batch.viewer.installed is None:
        return
    wanted = _line_parents_of(batch)
    if not wanted:
        return
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        for (parent_id, name), ids in sorted(wanted.items()):
            scope = await _parent_scope(timed, batch, parent_id, name)
            if scope.open:
                continue
            binds: dict[str, Any] = {"oid": parent_id, "pid": batch.pid,
                                     "rids": sorted(i for i in ids if _plain_id(i))}
            sql = _scoped(_GET_RECORDS_SQL, _GET_RECORDS_SCOPED_SQL, scope, binds)
            rows = [_record(r) for r in (await timed.execute(text(sql), binds)).all()]
            may = {r.id for r in rows if scope.may_write(r.data)}
            for rid, (index, via) in sorted(ids.items(), key=lambda kv: kv[1][0]):
                if rid not in may:
                    batch.index = index
                    raise _no_change_right(batch, via, name)


# --- the cross-package relations (OPM-1f) ---------------------------------------
#
# A relation field whose `to` is `<app>.<object>`, where `<object>` is an object
# of `packages_store.SYSTEM_MANIFESTS[<app>]`, is covered. Today that is
# `crm.product` only. Each other target stays unchecked: a core CRM target and
# a member package wait for REL-R4 (task 3385).
#
#   4b. `_check_cross_relations` runs after the writes, beside the check of the
#       line parents, under the one deadline of the batch. Each new id of a
#       covered field must name a record of the target object that the member
#       can read. A missing, hidden, deleted, malformed or other-org id gets one
#       text, so a refusal tells nothing more.


def _covered_fields(held: _Held, manifests: Mapping[str, Mapping[str, Any]]
                    ) -> list[tuple[FieldSpec, str, str]]:
    """OPM-1f. Each covered relation field of *held*, with its app and its
    target object. *manifests* is ``packages_store.SYSTEM_MANIFESTS``. Runs no
    statement."""
    out: list[tuple[FieldSpec, str, str]] = []
    for field in held.fields:
        if field.type != "relation" or field.lines is not None or not isinstance(field.to, str):
            continue
        app, dot, name = field.to.partition(".")
        objects = (manifests.get(app) or {}).get("objects") if dot else None
        if isinstance(objects, list) and any(
                isinstance(o, Mapping) and o.get("name") == name for o in objects):
            out.append((field, app, name))
    return out


def _relation_ids(field: FieldSpec, value: Any) -> list[str]:
    """The ids that a checked value of the relation *field* holds."""
    values = value if field.many and isinstance(value, list) else [value]
    return [str(v["id"]) for v in values if isinstance(v, Mapping) and isinstance(v.get("id"), str)]


def _cross_place(batch: _Batch, oid: str, rid: str, key: str, first: int) -> int:
    """The place of the last write of the batch that sent *key* for the record
    *rid*, or *first* when no write sent it."""
    place = first
    for i, step in enumerate(batch.steps):
        if step.object_id != oid or step.op == "delete" or not isinstance(step.data, Mapping):
            continue
        target = batch.made.get(i) if step.op == "create" else step.record_id
        if target == rid and key in step.data:
            place = i
    return place


def _no_target(key: str, app: str, name: str) -> FieldError:
    """OPM-1f. The one text of a covered id that names no record that the
    member can read. It never holds the id."""
    return FieldError(key, f"Field `{key}` names no `{app}.{name}` record that you can read.")


def _cross_wanted(batch: _Batch, manifests: Mapping[str, Mapping[str, Any]]
                  ) -> dict[tuple[str, str], dict[str, tuple[int, str]]]:
    """OPM-1f. The new ids of the covered fields of the batch, by target, each
    with the place of its write and the field key. A create names each id. An
    update names only an id that the record did not hold before the batch, so
    an old dangling id never blocks another edit. A delete and a null name
    none. An id that is not a UUID refuses here, before any statement."""
    covered = {oid: found for oid, held in batch.objects.items()
               if (found := _covered_fields(held, manifests))}
    out: dict[tuple[str, str], dict[str, tuple[int, str]]] = {}
    if not covered:
        return out
    for (oid, rid), mark in sorted(batch.marks.items(), key=lambda kv: kv[1].index):
        fields = covered.get(oid)
        if fields is None or mark.after is None or mark.derived:
            continue
        for field, app, name in fields:
            before = {relation_key(i) for i in _relation_ids(
                field, (mark.before or {}).get(field.key))}
            for raw in _relation_ids(field, mark.after.get(field.key)):
                key = relation_key(raw)
                if key in before:
                    continue
                index = _cross_place(batch, oid, rid, field.key, mark.index)
                if not _plain_id(key):
                    batch.index = index
                    raise _no_target(field.key, app, name)
                out.setdefault((app, name), {}).setdefault(key, (index, field.key))
    return out


async def _check_cross_relations(db: Any, batch: _Batch, deadline: float) -> None:
    """Step 4b (OPM-1f). Each new id of a covered relation names a record of the
    target object of the system package that the member can read.

    The member reads as ``Viewer(email)`` with NO roles, because a role belongs
    to the source package. The target rule binds through ``scope_for``. The
    check never takes the owner shortcut of the source package. A batch with no
    covered id runs no statement. Any other batch runs one resolve statement
    and one read for each target object, under the one deadline of the batch.

    The import is local, because ``packages_store`` imports this module. The
    check never calls ``ensure_system_package``: that call writes, and it takes
    the ``apps`` row lock after the org lock. A missing anchor row refuses."""
    from gateway.studio import packages_store

    wanted = _cross_wanted(batch, packages_store.SYSTEM_MANIFESTS)
    if not wanted:
        return
    owner_of = {app: packages_store.system_owner(app) for app, _ in wanted}
    binds: dict[str, Any] = {"owners": sorted(set(owner_of.values())),
                             "names": sorted({name for _, name in wanted})}
    reader = Viewer(batch.viewer.email)
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        rows = (await timed.execute(text(_CROSS_TARGETS_SQL), binds)).all()
        targets = {(str(r[0]), str(r[1])): r for r in rows}
        for (app, name), ids in sorted(wanted.items()):
            row = targets.get((owner_of[app], name))
            found: set[str] = set()
            if row is not None:
                scope = scope_for(stored_access(_json(row[4])), reader, owner=False,
                                  rules=stored_rules(_json(row[5])))
                if scope.reads:
                    read = {"oid": str(row[3]), "pid": str(row[2]), "ids": sorted(ids)}
                    sql = _scoped(_LINE_PARENTS_SQL, _LINE_PARENTS_SCOPED_SQL, scope, read)
                    found = {str(r[0]) for r in (await timed.execute(text(sql), read)).all()}
            for rid, (index, key) in sorted(ids.items(), key=lambda kv: kv[1][0]):
                if rid not in found:
                    batch.index = index
                    raise _no_target(key, app, name)


# --- the parent of a note (D22b-1) ---------------------------------------------
#
#   4b'. `_check_note_parents` runs after the cross-package check, under the one
#        deadline of the batch. Each new note names in `on` a record of the
#        parent object, of this package and this org. A missing, malformed,
#        other-package and other-org id gets one text. A parent object with
#        `access` refuses each note, so the check fails closed.


def _no_note_parent(parent: str) -> FieldError:
    """D22b-1. The one text of a note whose ``on`` names no record of its
    parent. It never holds the id."""
    return FieldError("on", f"Field `on` names no `{parent}` record of this app.")


async def _check_note_parents(db: Any, batch: _Batch, deadline: float) -> None:
    """Step 4b' (D22b-1). Each note that the batch creates names a record of
    its parent object (:func:`studio_fields.notes_parent`). An update of a
    note never comes here, because a notes object is append-only. A batch
    with no note runs no statement. Each other batch runs two statements for
    each notes object: the parent object, then its records."""
    notes = {oid: notes_parent(held.fields) for oid, held in batch.objects.items()
             if filled_fields(held.fields)}
    if not notes:
        return
    wanted: dict[str, dict[str, int]] = {}
    for (oid, _rid), mark in sorted(batch.marks.items(), key=lambda kv: kv[1].index):
        if oid not in notes or mark.before is not None or mark.after is None:
            continue
        parent = notes[oid]
        ids = _relation_ids(FieldSpec("on", "relation"), mark.after.get("on"))
        key = relation_key(ids[0]) if len(ids) == 1 else ""
        if parent is None or not _plain_id(key):
            batch.index = mark.index
            raise _no_note_parent(parent or "parent")
        wanted.setdefault(oid, {}).setdefault(key, mark.index)
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        for oid, ids in sorted(wanted.items()):
            parent = str(notes[oid])
            row = (await timed.execute(text(_OBJECT_BY_NAME_SQL), {
                "pid": batch.pid, "name": parent})).first()
            found: set[str] = set()
            if row is not None and _json(row[8]) is None:
                read = {"oid": str(row[0]), "pid": batch.pid, "ids": sorted(ids)}
                found = {str(r[0]) for r in (await timed.execute(
                    text(_LINE_PARENTS_SQL), read)).all()}
            for rid, index in sorted(ids.items(), key=lambda kv: kv[1]):
                if rid not in found:
                    batch.index = index
                    raise _no_note_parent(parent)


def _refuse_hidden_write(held: _Held, data: Any, *, create: bool = False,
                         lines: Collection[str] = ()) -> None:
    """C8a. A write that names a key hidden from the viewer is refused: the
    viewer cannot read the value back, and a refusal of it would show it.
    Fix round 3 (rule 5): a create sets no key that it sends with no value.
    *lines* are the lines keys of the save (:attr:`Write.lines`)."""
    if held.scope is None or held.scope.open or not isinstance(data, Mapping):
        return
    hidden = held.scope.maybe_hidden()
    for key in sorted({str(k) for k, v in data.items()
                       if k in hidden and not (create and v is None)} | (hidden & set(lines))):
        raise FieldError(key, f"Field `{key}` is hidden from you, so a write cannot set it.")


def refuse_mark(fields: Sequence[FieldSpec], data: Any) -> None:
    """SHARE-2c. A chat reads :data:`MARK` for a restricted value. A write that
    sends it back would store the mark over the value, so it is refused, for each
    key of an object that holds a sensitive field in its *fields*. Another object
    takes the text. The door calls it before it opens a card too."""
    if not isinstance(data, Mapping) or all(f.level == NORMAL for f in fields):
        return
    for key in sorted(f.key for f in fields if holds_mark(data.get(f.key))):
        raise FieldError(key, f"Field `{key}` holds the mark of a restricted value, and not the "
                         "value. Leave the field out, and the record keeps its value.")


def _changed(held: _Held, before: Mapping[str, Any] | None,
             after: Mapping[str, Any]) -> set[str]:
    """The keys that one write of the viewer sets or changes. The keys that a
    formula or a roll-up fills are left out, because the store fills them."""
    old = before or {}
    keys = {k for k in set(old) | set(after) if old.get(k) != after.get(k)}
    return keys - held.computed


def _sent(held: _Held, data: Any) -> set[str]:
    """Fix round 2 (P2). The keys that a create sets, from what the caller
    sent, before the machine fills its initial state. A state equal to the
    initial state is the default of the store, and a create holds no move, so
    no guard runs on it.

    Fix round 3 (rule 4). A pinned state (:attr:`_Held.pinned`) gets no such
    pass: a tainted key rule counts the new record in its initial state, so
    the state counts as set, also when the caller leaves it out."""
    if not isinstance(data, Mapping):
        return set()
    pinned = held.pinned
    initial = {str(r.field): r.initial for r in held.rules if r.kind == STATE_MACHINE}
    sent = {str(k) for k, v in data.items()
            if v is not None and not (k in initial and k not in pinned and v == initial[k])}
    return (sent | (set(initial) & pinned)) - held.computed


def _lookup_pins(held: _Held, checked: Mapping[str, Any]) -> set[str]:
    """C19. The keys of a tainted lookup that a create holds with a value, also
    when the store filled one (an autonumber, or the initial state of a
    machine). They count as set, so ``_check_write`` refuses them for a viewer
    who cannot read the table. A tainted lookup then never runs, and save
    against refuse tells the viewer nothing of the rows of the table."""
    return {k for r in held.rules if r.kind == LOOKUP and r.name in held.taint
            for k in lookup_reads(r) if not is_blank(checked.get(k))}


def _check_row(held: _Held, before: Mapping[str, Any] | None) -> None:
    """Fix round 1 (P1-1). Before a change, ONE grant must read and write the
    record. The text is the one of ``_check_write``."""
    if held.scope is not None and before is not None and not held.scope.may_write(before):
        raise AccessDenied(f"Your roles in this app cannot change this record of `{held.name}`.")


def _check_write(held: _Held, before: Mapping[str, Any] | None,
                 after: Mapping[str, Any] | None, sent: set[str] | None = None) -> None:
    """C8a and fix round 1. The rules of one write of a viewer that a row rule
    binds (``Scope.write_problem`` and ``studio_access.blocked_keys``). Each
    refusal is :class:`AccessDenied`, and its text names the object and at
    most one key that the viewer can see. It names no value, and it is the
    same for each value, so a viewer learns nothing by trying values. The
    owner and a viewer of an open object pass."""
    scope = held.scope
    if scope is None:
        return
    problem = scope.write_problem(before, after)
    if problem is not None:
        code, key = problem
        if code == "row":
            raise AccessDenied(f"Your roles in this app cannot change this record of `{held.name}`.")
        if code == "leaves":
            keys = ", ".join(f"`{k}`" for k in scope.write_keys)
            raise AccessDenied(f"This write leaves a record of `{held.name}` that you cannot "
                               f"change. Name yourself in {keys or 'the record'}.")
        if code == "guarded":
            raise AccessDenied(f"Your roles cannot set `{key}` of `{held.name}`. A role that "
                               "changes every record sets it.")
        raise AccessDenied(f"This write would show you more of this record of `{held.name}`, "
                           "so your roles cannot make it.")
    if after is None:
        # Fix round 4 (rule 14): `_check_delete` decides a delete, because most
        # blocked keys come from rules that never run on one.
        return
    changed = _changed(held, before, after) if sent is None else sent
    # SHARE-1a (finding 1): a role that only reads never widens a write role.
    hides = scope.unwritable(after) | (frozenset() if before is None else scope.unwritable(before))
    for key in sorted(changed & hides):
        raise AccessDenied(f"Your roles cannot set `{key}` of `{held.name}`. The role that "
                           "changes this record hides it.")
    for key in sorted(changed & held.blocked):
        raise AccessDenied(f"Your roles cannot set `{key}` of `{held.name}`, because a rule "
                           "over data that you cannot read uses it.")


def _check_delete(batch: _Batch, held: _Held, before: Mapping[str, Any]) -> None:
    """Fix rounds 2 to 4 (rule 14). A delete runs no formula, no ``range``, no
    move, no ``unique`` and no walk of a tree. Two rules move on a delete, so
    a delete is refused when one of them reads data that the viewer cannot
    read:

    * a tainted ``group_sum_min`` that the delete would read again. A key or a
      field that the viewer cannot see on the record refuses it, so the test
      reads only visible values.
    * a roll-up that counts the record in a parent, when the roll-up target is
      blocked on the parent, or when the viewer cannot read each record and
      key that the roll-up reads. A parent field that the viewer cannot see
      refuses it.

    The text is one for each value."""
    refusal = AccessDenied(f"Your roles cannot delete this record of `{held.name}`, because "
                           "a rule over data that you cannot read uses it.")
    if held.scope is None:
        return
    hidden = held.view().no_right_on(before)
    for rule in held.rules:
        if rule.kind != GROUP_SUM_MIN or rule.name not in held.taint:
            continue
        if rule_reads(rule) & hidden or any(
                not floor_holds_at_zero(rule) or add_change(rule, key, before, None) < 0
                for key in touched_keys(rule, before, None)):
            raise refusal
    for parent, _, rule in batch.rollups:
        if rule.source != held.name:
            continue
        above = batch.objects.get(parent)
        moves = (above is not None and rule.target in above.blocked) or (
            not held.scope.shows_all(rule.source_keys()))
        if moves and (str(rule.via) in hidden or rollup_parents(rule, before, None)):
            raise refusal


def _check_line_of(held: _Held, link: _Lines, parent: str,
                   before: Mapping[str, Any] | None) -> None:
    """C13: an update of a line must be a line of its parent write. Fix round 4
    (rule 19): for a viewer that a rule binds, the test runs after the row
    rule. A hidden link field refuses the save whatever it holds, and a line
    of another record gets the one text of a blocked write."""
    bound = held.scope is not None and not held.scope.open
    if bound and link.via in held.view().no_right_on(before or {}):
        raise AccessDenied(_BLOCKED.format(name=held.name))
    if _parent_of(link.via, before) != parent:
        if bound:
            raise AccessDenied(_BLOCKED.format(name=held.name))
        raise RecordError("A line of this save is not a line of this record. "
                          "Change it through its own record.")


#: Fix round 4 (rule 18). The one text of a record over the cap, for a viewer
#: that cannot read each value of the record.
_SIZE_TEXT = (f"A record holds at most {MAX_RECORD_BYTES} bytes of JSON. The store keeps room "
              "for the values that you cannot read. Keep the text that you can read shorter.")


def _kept_bytes(field: FieldSpec | None, real: int) -> tuple[int, int]:
    """SHARE-1h. What one kept hidden value of *field* counts for: its part of
    the test against :data:`_HIDDEN_ROOM`, and the most bytes that it can take.
    *real* is the stored size of its entry, or 0 with no value. Neither number is
    ever less than *real*, and the first one never tells *real*.

    A field with a bound of at most :data:`_SMALL_FIELD` bytes counts at the
    bound. A larger one counts at *real*, rounded up to a step of
    :data:`_HIDDEN_STEP`, and no value counts one step. ⚠️ An exact size here is
    a leak: a second member, who reads another hidden key, moves the edge one
    byte at a time. A value over its bound comes from an older version of the
    field, so it counts as a whole record. A key with no field has the whole
    record as its bound."""
    bound = MAX_RECORD_BYTES if field is None else max_entry_bytes(field)
    if real > bound:
        return MAX_RECORD_BYTES, MAX_RECORD_BYTES
    if bound <= _SMALL_FIELD:
        return bound, bound
    steps = max(1, -(-real // _HIDDEN_STEP))
    return min(bound, steps * _HIDDEN_STEP), bound


def _record_text(held: _Held, before: Mapping[str, Any] | None, after: Mapping[str, Any],
                 fresh: Collection[str] = ()) -> str:
    """Fix round 4 (rule 18). The JSON of a change, under the record cap. For a
    viewer that cannot read each value of the record, the cap decides on
    data that the viewer can read: the size of each value that the viewer
    reads, plus a room for the values that it cannot. That room is at least
    the real size, so the real cap never decides on hidden data.

    The hidden values that the change keeps take the smallest of three rooms:
    the largest value of each field (``max_entry_bytes``), what the other values
    of the stored record leave, and half of the cap (SHARE-1h). ⚠️ The half
    holds only while their counted size (:func:`_kept_bytes`) is at most that
    half. Above it, only the first two hold, so the visible data cannot grow. A
    member write that does not grow the visible data always fits.

    ⚠️ What a member can still learn. One member learns one fact at any time:
    "over half or not". Beside a hidden roll-up target, whose own save and
    whose child write count differently, the fact is also "in the last 1 KB
    under half". Two members whose roles hide different keys can together
    learn the size of a hidden text or list, to a step of 1 KB. They learn no
    checkbox, choice, number or date of a field with one value.

    A hidden roll-up target in *fresh*, which a derived write computes again,
    counts at its largest, outside these rooms. A hidden formula target that does
    not read hidden data counts as it is, before and after the change.
    Each refusal gets one text. The owner gets the real cap. A value that only
    the surface withholds counts as it is (SHARE-2b, :meth:`_View.no_right_on`)."""
    if held.scope is None or before is None:
        return record_json(after)
    hidden = held.view().no_right_on(before)
    if not hidden:
        return record_json(after)
    by_key = {f.key: f for f in held.fields}
    again = {str(r.target) for r in held.rules
             if r.kind == FORMULA and r.name not in held.frozen}
    new = hidden & set(fresh)
    same = hidden - again - new

    known = sum(entry_bytes(k, v) for k, v in after.items() if k not in same and k not in new)
    seen = sum(entry_bytes(k, v) for k, v in before.items() if k not in same and k not in new)
    counts = [_kept_bytes(by_key.get(k), entry_bytes(k, before[k]) if k in before else 0)
              for k in same]
    room = min(sum(most for _, most in counts), max(MAX_RECORD_BYTES - seen, 0))
    if sum(size for size, _ in counts) <= _HIDDEN_ROOM:
        room = min(room, _HIDDEN_ROOM)
    # A derived write computes these again, so each counts at its largest.
    room += sum(_kept_bytes(by_key.get(k), 0)[1] for k in new)
    if known + room > MAX_RECORD_BYTES:
        raise RecordError(_SIZE_TEXT)
    try:
        return record_json(after)
    except RecordError:
        raise RecordError(_SIZE_TEXT) from None


def _formulas(held: _Held, checked: Mapping[str, Any],
              before: Mapping[str, Any] | None) -> dict[str, Any]:
    """Fix round 3. The formulas of one write: ``run_formulas``, with the
    stored value of each frozen target (:attr:`_Held.frozen`) on a change. A
    frozen formula never runs on a change, so its result and its errors
    cannot follow data that the viewer cannot read. A create runs each
    formula, because it holds only what the viewer sent."""
    frozen = held.frozen
    if held.plan is None or before is None or not frozen:
        return run_formulas(held.plan, held.name, checked)
    plan = replace(held.plan, ordered=tuple(
        (rule, field) for rule, field in held.plan.ordered if rule.name not in frozen))
    kept = {field.key: before[field.key] for rule, field in held.plan.ordered
            if rule.name in frozen and field.key in before}
    return run_formulas(plan, held.name, {**checked, **kept})


def _wall_now() -> datetime:
    """C15a. The wall clock of the store, in UTC. A test patches this name. The
    period of a counter never comes from SQL ``now()``, which is the start of the
    transaction, so a batch that waits for the org lock would count the old day."""
    return datetime.now(UTC)


async def _batch_day(db: Any, batch: _Batch) -> str:
    """C15a. The day of the batch, as YYYY-MM-DD, in ``default_timezone`` of the
    work-schedule policy of the org (UTC when it has none). It is read once for
    each batch, and the caller holds the org lock, so two writers of one org
    never read two days for one batch."""
    if batch.day is None:
        from gateway.work_schedule import load_policy  # lazy, as brief/planner does

        batch.day = _wall_now().astimezone(_org_zone(
            (await load_policy(db)).get("default_timezone"))).date().isoformat()
    return batch.day


def _org_zone(name: Any) -> ZoneInfo:
    """The zone of a stored name, UTC when it has none, a bad name or a name that
    no zone has. The shell reads a zone name the same way (``zone_of``), but a
    store never imports a route, so the three lines are here."""
    try:
        return ZoneInfo(str(name or "UTC"))
    except (ValueError, OSError, ZoneInfoNotFoundError):
        return ZoneInfo("UTC")


def _refuse_autonumber_keys(held: _Held, data: Any) -> None:
    """C15a. A caller never writes an autonumber field: the store fills it. A body
    that names the key is refused, on a create and on an update, whatever the
    value (on an update a blank text that the field cannot hold drops first as no
    change, task 6685). The refusal names the field and shows no value."""
    if not isinstance(data, Mapping):
        return
    hidden = (held.scope.maybe_hidden()
              if held.scope is not None and not held.scope.open else frozenset())
    for f in autonumber_fields(held.fields):
        if f.key in data:
            if f.key in hidden:
                # ``_refuse_hidden_write`` ran first and refused each non-null value of a
                # hidden key (create and update) with the sentence of any hidden key. A
                # create may send a hidden key with no value, and the store accepts that
                # for every type. So a hidden autonumber gets no refusal of its own here:
                # it must not tell the type (the store then fills the number).
                continue
            raise FieldError(
                f.key, f"Field `{f.key}` is filled by the store, one number for each new "
                "record. Write no value for it.")


async def _fill_autonumbers(db: Any, batch: _Batch, oid: str, held: _Held, data: Any) -> Any:
    """C15a. The record *data* of a create with the next number of each autonumber
    field, in the order of the fields. It runs after the lock of the org, inside
    the SAVEPOINT of the batch, and before ``validate_record``."""
    fields = autonumber_fields(held.fields)
    if not fields or not isinstance(data, Mapping):
        return data
    out = dict(data)
    for f in fields:
        period = await _batch_day(db, batch) if autonumber_reset(f) == "day" else ""
        number = (await db.execute(text(_NEXT_NUMBER_SQL), {
            "oid": oid, "key": f.key, "period": period})).scalar_one()
        out[f.key] = autonumber_text(f, int(number))
    return out


def _refuse_filled_keys(held: _Held, data: Any) -> None:
    """D22b-1. A caller never writes a filled field (``fill``): the store fills
    the author and the time of a note. A body that names the key is refused,
    on a create and on an update, whatever the value (on an update a blank text that the field cannot hold
    drops first as no change, task 6685). The refusal names the
    field and shows no value. A hidden key gets no refusal of its own, as in
    :func:`_refuse_autonumber_keys`. A2 lets no notes object take ``access``."""
    if not isinstance(data, Mapping):
        return
    hidden = (held.scope.maybe_hidden()
              if held.scope is not None and not held.scope.open else frozenset())
    for f in filled_fields(held.fields):
        if f.key in data and f.key not in hidden:
            raise FieldError(
                f.key, f"Field `{f.key}` is filled by the store, from who writes and when. "
                "Write no value for it.")


async def _fill_notes(db: Any, batch: _Batch, held: _Held, data: Any) -> Any:
    """D22b-1. The record *data* of a create with each filled field: the email
    of the session viewer for ``author``, and the database clock for
    ``created``. It never reads a value from the body, which
    :func:`_refuse_filled_keys` refused first."""
    fields = filled_fields(held.fields)
    if not fields or not isinstance(data, Mapping):
        return data
    out = dict(data)
    for f in fields:
        if f.fill == "author":
            out[f.key] = batch.viewer.email
        elif f.fill == "created":
            if batch.now is None:
                when = (await db.execute(text(_NOW_SQL))).scalar_one()
                utc = when.astimezone(UTC).replace(tzinfo=None)
                batch.now = utc.isoformat(timespec="microseconds") + "Z"
            out[f.key] = batch.now
    return out


#: D13b-2 and STU-FILE Q3. The one sentence of a file id that a write may not
#: set. It is the same for each cause: a file of another org, package, object,
#: record, field or member, a released file, a file that another write claimed,
#: or an id that names no file. So a refusal tells nothing of a file elsewhere.
_FILE_NOT_CLAIMED = ("Field `{key}` takes a file that you uploaded to this field. "
                     "Upload it again.")
#: STU-FILE Q5. The most files of one ``many`` file field.
MAX_FILES_PER_FIELD = 20
_TOO_MANY_FILES = "Field `{key}` holds at most {n} files."
#: The same sentence, for the card of an ask (``invoke._ask_files``), so the card and the store refuse alike.
TOO_MANY_FILES_TEXT = _TOO_MANY_FILES


def _file_ids(value: Any) -> list[str]:
    """D13b-2. The file ids of one value of a ``file`` field, as
    ``validate_record`` keeps it: one ``{"id": ...}``, or a list of them for a
    ``many`` field."""
    items = value if isinstance(value, list) else [value]
    return [v["id"] for v in items if isinstance(v, Mapping) and isinstance(v.get("id"), str)]


@dataclass
class _FileMoves:
    """STU-FILE Q3. The file ids that one write adds to its file fields, and
    the ids that it takes out, each as ``(field_key, id)`` in field order."""

    added: list[tuple[str, str]] = dc_field(default_factory=list)
    removed: list[tuple[str, str]] = dc_field(default_factory=list)


def _file_moves(held: _Held, changes: Mapping[str, Any] | None,
                before: Mapping[str, Any] | None, checked: Mapping[str, Any]) -> _FileMoves:
    """STU-FILE Q3 and Q5. The file ids that a write adds and removes. A create
    (*changes* None) adds each id. An update reads only a key that it names, so
    a value that the write does not name stays, and an id that the field held
    before is not added again: the Form block sends each field on an edit. A
    ``many`` field that the write names holds at most
    :data:`MAX_FILES_PER_FIELD` ids. No statement runs."""
    moves = _FileMoves()
    for f in held.fields:
        if f.type != "file" or (changes is not None and f.key not in changes):
            continue
        new = _file_ids(checked.get(f.key))
        if len(new) > MAX_FILES_PER_FIELD:
            raise FieldError(f.key, _TOO_MANY_FILES.format(key=f.key, n=MAX_FILES_PER_FIELD))
        old = _file_ids((before or {}).get(f.key))
        for fid in new:
            if fid not in old and (f.key, fid) not in moves.added:
                moves.added.append((f.key, fid))
        for fid in old:
            if fid not in new and (f.key, fid) not in moves.removed:
                moves.removed.append((f.key, fid))
    return moves


async def _claim_files(db: Any, batch: _Batch, oid: str, rid: str,
                       wanted: Sequence[tuple[str, str]], *, held_first: bool) -> None:
    """STU-FILE Q3. Each pair of *wanted* must name a file that the record
    *rid* already holds in that field (:func:`files_store.held_files`, an
    update only), or a staged upload that this write claims for the record
    (:func:`files_store.claim_staged`, ONE statement). The claim binds the
    bound org, the package, the object, the field and the member of the
    batch. A pair that neither reads is refused with one sentence, and the
    SAVEPOINT of the batch rolls the claim back."""
    if not wanted:
        return
    found: set[tuple[str, str]] = set()
    if held_first:
        found = await files_store.held_files(db, package_id=batch.pid, object_id=oid,
                                             record_id=rid, wanted=wanted)
    rest = [pair for pair in wanted if pair not in found]
    if rest:
        found |= await files_store.claim_staged(db, batch.who, package_id=batch.pid,
                                                object_id=oid, record_id=rid, wanted=rest)
        batch.files_claimed += sum(1 for pair in rest if pair in found)
    for key, fid in wanted:
        if (key, fid) not in found:
            raise FieldError(key, _FILE_NOT_CLAIMED.format(key=key))


async def _check_files(db: Any, batch: _Batch, oid: str, rid: str, held: _Held,
                       changes: Mapping[str, Any], before: Mapping[str, Any] | None,
                       checked: Mapping[str, Any]) -> None:
    """D13b-2 and STU-FILE Q3, for an update. Each file id that the update adds
    names a file that this field of this record holds, or a staged upload of
    the member that the update claims (:func:`_claim_files`). Then each upload
    that the update takes out of a field is released
    (:func:`files_store.release_files`): the row stays until the sweep, and a
    later write cannot take it back. A render row is not released: the sweep
    of D13c-3 owns it. Only a key that the update names is read, and each id
    of a ``many`` list is checked."""
    moves = _file_moves(held, changes, before, checked)
    await _claim_files(db, batch, oid, rid, moves.added, held_first=True)
    if moves.removed:
        batch.files_released += await files_store.release_files(
            db, package_id=batch.pid, object_id=oid, record_id=rid, released=moves.removed)


async def _apply_write(db: Any, batch: _Batch, step: Write) -> Record | bool:
    """Step 4, for one write. Only this function runs the three write statements."""
    oid = step.object_id
    held = batch.objects[oid]
    plain = held.fields if held.plan is None else list(held.plan.plain)
    linked = _link(batch, step)
    if step.op == "create":
        # Task 6674: a blank text of an optional field is no value on a create, so it counts as not sent.
        step = replace(step, data=drop_blank_texts(held.fields, step.data))
        _refuse_hidden_write(held, step.data, create=True, lines=step.lines)
        refuse_mark(held.fields, step.data)
        _refuse_autonumber_keys(held, step.data)
        _refuse_filled_keys(held, step.data)
        if linked is not None and isinstance(step.data, Mapping):
            # C13: the line takes its parent from the batch, never from its data.
            step = replace(step, data={**step.data, linked[0].via: {"id": linked[1]}})
        data = with_initial(held.rules, step.data)
        refuse_computed_keys(held.plan, held.name, data)
        refuse_lookup_keys(held.rules, held.name, data)
        data = with_rollup_zero(held.plan, data)
        # C15a: the number comes in this SAVEPOINT, so a refusal below rolls it back.
        data = await _fill_autonumbers(db, batch, oid, held, data)
        # D22b-1: the author and the time of a note come from the session and the clock.
        data = await _fill_notes(db, batch, held, data)
        checked = one_of_each_file(plain, validate_record(plain, data), None)
        checked = _follow_merges(batch, held, None, checked)
        # Fix round 3 (rule 2): the access rules come before each formula.
        _check_write(held, None, checked,
                     _sent(held, step.data) | _lookup_pins(held, checked) | set(step.lines))
        # STU-FILE Q3: the file ids of a create, and the cap of a `many` field.
        file_moves = _file_moves(held, None, None, checked)
        # C19: the lookups come after the access rules and before the formulas.
        checked = await _fill_lookups(db, batch, held, None, checked)
        clean = run_formulas(held.plan, held.name, checked)
        moves = _line_moves(batch, oid, None, clean)
        row = (await db.execute(text(_CREATE_RECORD_SQL), {
            "oid": oid, "data": record_json(clean), "actor": batch.who,
            "hot": _hot_rows(held.fields, clean)})).one()
        batch.lookups.forget(oid)
        made = _record(row)
        # STU-FILE Q3: the create claims its staged uploads, after the INSERT
        # gives the record an id, in the SAVEPOINT of the batch.
        await _claim_files(db, batch, oid, made.id, file_moves.added, held_first=False)
        await _record_change(db, batch, "create", oid, made.id, _changes(None, clean))
        batch.marks[(oid, made.id)] = _Mark(oid, batch.index, None, clean)
        batch.made[batch.index] = made.id
        if moves:
            batch.moved[(oid, made.id)] = batch.index
        return made
    mark = _live_mark(batch, step)
    binds = {"oid": oid, "rid": step.record_id, "pid": batch.pid}
    if step.op == "delete":
        # Fix round 1 (P1-1): a grant that reads the record must also write.
        _check_write(held, mark.after, None)
        assert mark.after is not None
        _check_delete(batch, held, mark.after)
        await db.execute(text(_DELETE_RECORD_SQL), binds)
        await _record_change(db, batch, "delete", oid, str(step.record_id),
                             _changes(mark.after, None))
        batch.lookups.forget(oid)
        mark.after = None
        return True
    changes = dict(step.data or {})
    # The row rule before the change (P1-1). The delete rule of P1-C is no
    # part of it, so `_check_row` asks the scope alone.
    _check_row(held, mark.after)
    if linked is not None:
        # Fix round 4 (rule 19): the test of the link comes after the row rule.
        _check_line_of(held, linked[0], linked[1], mark.after)
    _refuse_hidden_write(held, changes, lines=step.lines)
    refuse_mark(held.fields, changes)
    # Task 6685: a resent blank that the field cannot hold (an email, a phone, a number) is no change. It comes
    # after the hidden-key refusal, so a hidden key answers the same for every type (review of PR 4929).
    changes = dict(drop_unsaveable_blanks(held.fields, changes))
    _refuse_autonumber_keys(held, changes)
    _refuse_filled_keys(held, changes)
    refuse_computed_keys(held.plan, held.name, changes)
    refuse_lookup_keys(held.rules, held.name, changes)
    merged = without_targets(held.plan, {**(mark.after or {}), **changes})
    checked = one_of_each_file(plain, validate_record(plain, merged), mark.after)
    checked = _follow_merges(batch, held, mark.after, checked)
    # Fix round 3 (rule 2): the access rules come before each formula, so no
    # formula error or rule refusal comes first. The formulas then keep the
    # stored value of each frozen target (`_formulas`).
    _check_write(held, mark.after, checked, _changed(held, mark.after, checked) | set(step.lines))
    # D13b-2 and STU-FILE Q3: each file id that the update sets names a file of
    # this record or a staged upload that it claims. A removed upload is released.
    await _check_files(db, batch, oid, str(step.record_id), held, changes, mark.after,
                       checked)
    # C19: the lookups come after the access rules and before the formulas.
    checked = await _fill_lookups(db, batch, held, mark.after, checked)
    clean = _formulas(held, checked, mark.after)
    if _line_moves(batch, oid, mark.after, clean):
        batch.moved[(oid, str(step.record_id))] = batch.index
    row = (await db.execute(text(_UPDATE_RECORD_SQL), {
        **binds, "data": _record_text(held, mark.after, clean), "actor": batch.who,
        "hot": _hot_rows(held.fields, clean)})).one()
    diff = _changes(mark.after, clean)
    if diff:
        # C4a-1: an update that changes no value writes no history row.
        await _record_change(db, batch, "update", oid, str(step.record_id), diff)
    batch.lookups.forget(oid)
    mark.after = clean
    return _record(row)


async def _record_change(db: Any, batch: _Batch, op: str, oid: str, rid: str,
                         changes: Mapping[str, Any]) -> None:
    """Step 4, the history row of one write (C4a-1). It runs in the SAVEPOINT of
    the batch, after the write statement, so a refused or rolled back batch
    writes no row. The row holds the values, and ``app_audit`` holds none.
    Its one caller is :func:`_apply_write`. A derived write of a roll-up
    parent (:func:`_derive_parent`) writes no row."""
    kind, ident = batch.via if batch.via is not None else (None, None)
    made = await db.execute(text(_CHANGE_SQL), {
        "oid": oid, "rid": rid, "op": op, "actor": batch.who, "via_kind": kind,
        "via_id": ident,
        "changes": json.dumps(dict(changes), ensure_ascii=False, allow_nan=False)})
    # D22c-1 fix round 3: the id of the row, for the run of the event. A
    # hermetic fake of the session may answer no row, so its write has none.
    found = made.scalar() if hasattr(made, "scalar") else None
    if isinstance(found, int):
        batch.change_ids[batch.index] = found


def _derived_moves(rule: Rule, mark: _Mark) -> bool:
    """True when the derived write of a roll-up parent changed a field that
    *rule* reads (C7b). A derived write changes only computed fields, so a key
    rule that reads none of them cannot break, and the store reads no key for
    it. An old clash on such a key then does not block a child write."""
    before, after = mark.before or {}, mark.after or {}
    return any(before.get(k) != after.get(k) for k in rule_reads(rule))


def _check_records(batch: _Batch) -> dict[tuple[str, Rule, tuple[Any, ...]], int]:
    """Step 5, and the keys of step 6, each with its first write. On a floor
    of 0 or less, a key that the batch does not lower stays out: the values of
    the batch prove that its sum cannot fall, and the org lock holds each
    other writer out. A floor above 0 always stays in."""
    keys: dict[tuple[str, Rule, tuple[Any, ...]], int] = {}
    nets: dict[tuple[str, Rule, tuple[Any, ...]], Decimal] = {}
    for mark in sorted(batch.marks.values(), key=lambda m: m.index):
        batch.index = mark.index
        held = batch.objects[mark.object_id]
        for rule in held.rules:
            if rule.kind == TIMER:
                # E9a. A timer refuses no write. The workflow scan reads its
                # hot rows, and `set_field_hot` keeps its fields hot.
                continue
            check_kind_known(rule, held.name)
            check_rule_is_hot(rule, held.name, held.fields)
            if rule.name in held.taint and mark.before is not None:
                # Fix round 3. The viewer cannot change a key that a tainted
                # rule reads, so the rule answers as it did before the batch.
                # It never runs on a change, and its answer cannot follow
                # data that the viewer cannot read.
                continue
            if rule.kind == RANGE and mark.after is not None:
                check_range(rule, held.name, mark.after)
            if rule.kind == STATE_MACHINE:
                check_move(rule, held.name, mark.before, mark.after)
            if mark.derived and not _derived_moves(rule, mark):
                continue
            for key in touched_keys(rule, mark.before, mark.after):
                at = (mark.object_id, rule, key)
                keys.setdefault(at, mark.index)
                if floor_holds_at_zero(rule):
                    nets[at] = add_change(rule, key, mark.before, mark.after,
                                          nets.get(at, Decimal(0)))
    checked = {at: index for at, index in keys.items() if at not in nets or nets[at] < 0}
    for (oid, rule, _key), index in checked.items():
        held = batch.objects[oid]
        if rule.name in held.taint:
            # Fix round 3. A create that a tainted key rule would count among
            # records that the viewer cannot read is refused before the read.
            batch.index = index
            raise AccessDenied(_BLOCKED.format(name=held.name))
    return checked


async def _check_key(timed: _Timed, oid: str, pid: str, held: _Held, rule: Rule,
                     key: tuple[Any, ...]) -> None:
    """Step 6, for one key. The filter of the key runs through the grammar of
    C2a, and the statement comes from its builders. So it reads hot rows only.
    The one exception is a key of 256 characters or more: C2a has no hot
    candidates for it, so it reads the records of the object, under the deadline."""
    conditions = studio_query.parse_query(held.fields, key_filter(rule, key)).conditions
    if rule.kind == UNIQUE:
        sql, params = build_count(conditions, object_id=oid, package_id=pid, cap=2)
        count = (await timed.execute(text(sql), params)).scalar_one()
        check_unique_count(rule, held.name, int(count))
        return
    sql, params = build_group_sum(conditions, str(rule.field), object_id=oid, package_id=pid)
    total = (await timed.execute(text(sql), params)).scalar_one()
    check_group_sum(rule, held.name, None if total is None else Decimal(total))


async def _check_keys(db: Any, batch: _Batch,
                      keys: Mapping[tuple[str, Rule, tuple[Any, ...]], int],
                      deadline: float) -> None:
    """Step 6, under the one *deadline* of the batch, which the recompute of the
    roll-ups (C7b) shares. A timeout refuses the batch."""
    if not keys:
        return
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        for (oid, rule, key), index in keys.items():
            batch.index = index
            await _check_key(timed, oid, batch.pid, batch.objects[oid], rule, key)


# --- the roll-ups (C7b) -----------------------------------------------------
#
# The batch gets four more steps. Step 1b finds the parent objects (`_find_rollups`),
# and step 2 locks them with the others, in ascending id. Step 4b runs after all
# the writes:
#
#   1. `rollup_parents` names the parents that the net of the batch made stale (a
#      skip rule: only a change of the relation, the read field or a `where` field
#      counts).
#   2. The parent records are locked in ascending `(object_id, record_id)`
#      (`FOR NO KEY UPDATE`). A parent that no record holds is dangling and skipped.
#   3. One aggregate for each (parent, roll-up), then one derived write for each
#      parent. Both run under the one deadline of the batch. The aggregate of a money
#      roll-up also names the written children that it counts, and the currency of
#      each one is checked. A child that the roll-up does not count passes.
#
# The derived write is a store write: it re-runs the formulas of the parent,
# validates, rebuilds the hot rows, and sets `updated_at` and `updated_by`. It
# writes no history row. The checks of the parent run in `_check_records`, with the
# marks of the batch: `range`, a state machine, and each `unique` and
# `group_sum_min` that reads a field which the derived write changed. A formula
# can read a roll-up target and fill a key, so a child write can break a key rule
# of its parent, and then the whole batch is refused.

#: The aggregate of a sum, a min and a max over the hot rows of the read field.
_ROLLUP_NUMBER_AGG: Mapping[str, str] = {
    "sum": "sum(s.v_num)", "min": "min(s.v_num)", "max": "max(s.v_num)"}
_ROLLUP_DATE_AGG: Mapping[str, str] = {"min": "min(s.v_ts)", "max": "max(s.v_ts)"}
#: The ids of the children of `:mine` that the aggregate counts. A money roll-up
#: reads it, so the store checks the currency of each written child that counts.
_ROLLUP_MINE = "array_agg(g.id::text) FILTER (WHERE g.id = ANY(CAST(:mine AS uuid[])))"


def build_rollup(rule: Rule, fields: Sequence[FieldSpec], *, object_id: str, package_id: str,
                 parent_id: str, mine: Sequence[str] = ()) -> tuple[str, dict[str, Any]]:
    """The aggregate of the roll-up *rule* for the parent *parent_id*: its SQL
    and its binds. *fields* and *object_id* are those of the SOURCE. Pure.

    The candidates are the children of one parent, found by the hot rows of the
    relation field, as the index serves them. The ``where`` of the rule joins
    the conditions of a query, and so it reads hot rows too. Each child reads its
    hot row of the read field by the primary key. A child with no value adds
    nothing. The answer is a count, or the aggregate: NULL when no child holds a
    value, and the store gives 0 for a sum then. A money roll-up also answers
    which ids of *mine* (the children that the batch wrote) it counts, or NULL.
    So the one statement that counts a child also decides its currency check.
    """
    via = next(f for f in fields if f.key == rule.via)
    where = parse_query(fields, where_filter(rule)).conditions
    conditions = (Condition(via, "eq", parent_id), *where)
    params: dict[str, Any] = {"oid": object_id, "pid": package_id, "sk": rule.field}
    ids = _q_filtered(conditions, params, "c.id AS id")
    if rule.agg == "count":
        return f"SELECT count(*) FROM ({ids}) g", params
    read = next(f for f in fields if f.key == rule.field)
    what = (_ROLLUP_DATE_AGG if read.type == "date" else _ROLLUP_NUMBER_AGG)[str(rule.agg)]
    if rule.currency is not None:
        params["mine"] = list(mine)
        what = f"{what}, {_ROLLUP_MINE}"
    return (f"SELECT {what} FROM ({ids}) g "
            "LEFT JOIN LATERAL (SELECT s.v_num, s.v_ts FROM studio_record_hot s "
            f"WHERE s.{_OF_ORG} AND s.{_OF_OBJECT} AND s.field_key = CAST(:sk AS text) "
            "AND s.record_id = g.id OFFSET 0) s ON true"), params


def _check_rollups_fit(batch: _Batch) -> None:
    """Fail closed. A stored roll-up that does not fit its object or its source
    now (a source dropped and made again, a field that turned cold by raw SQL)
    refuses the batch, and never gives a sum from fields it cannot read."""
    for oid, owner, rule in batch.rollups:
        held, source = batch.objects[oid], batch.objects[batch.names[str(rule.source)]]
        try:
            check_rollups([rule], held.fields, owner, {
                source.name: RollupSource(source.name, tuple(source.fields), source.rules)})
        except ConstraintError as exc:
            raise RollupError(
                rule.name, owner, "declaration",
                f"Object `{owner}`: {exc.message}") from None


def _stale_parents(batch: _Batch) -> dict[tuple[str, str], list[Rule]]:
    """The parents that the net of the batch made stale, each with its roll-ups.
    The caps hold before any statement of the recompute."""
    work: dict[tuple[str, str], list[Rule]] = {}
    firsts: dict[tuple[str, str], int] = {}
    for oid, _owner, rule in batch.rollups:
        source_id = batch.names[str(rule.source)]
        for mark in sorted(batch.marks.values(), key=lambda m: m.index):
            if mark.object_id != source_id:
                continue
            batch.index = mark.index
            for rid in rollup_parents(rule, mark.before, mark.after):
                rules = work.setdefault((oid, rid), [])
                if rule not in rules:
                    rules.append(rule)
                firsts.setdefault((oid, rid), mark.index)
    if len(work) > MAX_ROLLUP_PARENTS:
        raise BudgetExceeded(
            f"A batch recomputes at most {MAX_ROLLUP_PARENTS} parent records of roll-ups.")
    if sum(len(rules) for rules in work.values()) > MAX_ROLLUP_STATEMENTS:
        raise BudgetExceeded(
            f"A batch runs at most {MAX_ROLLUP_STATEMENTS} aggregates of roll-ups.")
    batch.firsts = firsts
    return work


def _written(batch: _Batch, source_id: str) -> list[str]:
    """The ids of the records of the object *source_id* that the batch wrote
    and did not delete."""
    return sorted(rid for (oid, rid), mark in batch.marks.items()
                  if oid == source_id and mark.after is not None)


def _check_counted(batch: _Batch, rule: Rule, owner: str, source_id: str,
                   counted: Sequence[str] | None) -> None:
    """The currency of each written child that the aggregate of *rule* counted
    (C7b). The aggregate decides which children count, so a child that the
    ``where`` leaves out, or that names no parent record, passes in any
    currency. An update that makes a child count is checked at that write."""
    marks = [batch.marks[(source_id, rid)] for rid in counted or ()]
    for mark in sorted(marks, key=lambda m: m.index):
        batch.index = mark.index
        check_rollup_currency(rule, owner, mark.after or {})


async def _lock_parents(db: Any, batch: _Batch,
                        work: dict[tuple[str, str], list[Rule]]) -> None:
    """Step 4b, locks. A parent in the batch is locked already. The others come
    in ascending `(object_id, record_id)`. A parent that no record holds is
    dangling, and it leaves the work. So does a parent that the batch deleted.

    C8a fix round 1 (P1-3). A child write changes its parent, so a viewer that
    a row rule binds on the parent object must read the parent record AND
    write it. The lock reads with the row rule of the viewer, and a parent
    that the viewer cannot read, cannot write, or that is not there, refuses
    the batch with ONE text. A missing parent then tells such a viewer
    nothing. The owner and a viewer of an open parent object keep the skip."""
    for key in sorted(work):
        mark = batch.marks.get(key)
        if mark is not None:
            if mark.after is None:
                del work[key]
            continue
        oid, rid = key
        batch.index = batch.firsts[key]
        scope = batch.objects[oid].scope
        bound = scope if scope is not None and not scope.open else None
        binds = {"oid": oid, "rid": rid, "pid": batch.pid}
        sql = _LOCK_RECORD_SQL if bound is None else _scoped(
            _LOCK_RECORD_SQL, _LOCK_RECORD_SCOPED_SQL, bound, binds)
        row = (await db.execute(text(sql), binds)).first()
        data = None if row is None else dict(_json(row[2]))
        if bound is not None and (data is None or not bound.may_write(data)):
            raise _no_change_right(batch, str(work[key][0].via), batch.objects[oid].name)
        if data is None:
            del work[key]
            continue
        batch.marks[key] = _Mark(oid, batch.firsts[key], data, data, derived=True)


async def _derive_parent(timed: _Timed, batch: _Batch, key: tuple[str, str],
                         data: dict[str, Any], fresh: Collection[str] = ()) -> None:
    """Step 4b, the derived write of one parent. It is a store write: the
    formulas of the parent run again, the record is checked, and the hot rows
    are rebuilt. It writes no history row. The actor is the member of the batch,
    also for a single delete (:func:`delete_record` takes one)."""
    oid, rid = key
    held, mark = batch.objects[oid], batch.marks[key]
    # OPM-1a: a derived write is a write of the parent record too.
    if held.append_only:
        raise AppendOnly(_append_only_text(held.name))
    _check_writer(batch, held.name, held.writer)
    plan = held.plan
    assert plan is not None  # the parent holds a roll-up, so it has a plan
    clean = _formulas(held, validate_record(list(plan.plain), without_targets(plan, data)),
                      mark.after)
    old = mark.after or {}
    moved = sorted(k for k in batch.readers.get(held.name, set()) if clean.get(k) != old.get(k))
    if moved:
        raise RollupError(
            plan.rollups[0][0].name, held.name, ROLLUP_OF_ROLLUP,
            f"Object `{held.name}`: field `{moved[0]}` is read by a roll-up of another object, "
            "and a roll-up of this object fills it. A roll-up cannot read a roll-up.")
    await timed.execute(text(_UPDATE_RECORD_SQL), {
        "oid": oid, "rid": rid, "pid": batch.pid,
        # Fix round 4 (rule 18): the cap of a parent with a hidden roll-up target.
        "data": _record_text(held, mark.after, clean, fresh),
        "actor": batch.who, "hot": _hot_rows(held.fields, clean)})
    batch.lookups.forget(oid)
    mark.after = clean


async def _recompute_parents(db: Any, batch: _Batch, deadline: float) -> None:
    """Step 4b. After all the writes, recompute each parent that the net of the
    batch made stale. The aggregates, the derived writes and the key checks of
    step 6 share the one *deadline* of the batch (`query_timeout`), and a
    timeout refuses the whole batch. One aggregate runs for each parent and
    each roll-up, so 50 children of one parent cost one."""
    if not batch.rollups:
        return
    _check_rollups_fit(batch)
    work = _stale_parents(batch)
    await _lock_parents(db, batch, work)
    if not work:
        return
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        for key in sorted(work):
            oid, rid = key
            batch.index = batch.firsts[key]
            held, mark = batch.objects[oid], batch.marks[key]
            assert held.plan is not None
            data = dict(mark.after or {})
            for rule in work[key]:
                source_id = batch.names[str(rule.source)]
                sql, params = build_rollup(
                    rule, batch.objects[source_id].fields, object_id=source_id,
                    package_id=batch.pid, parent_id=rid, mine=_written(batch, source_id))
                row = (await timed.execute(text(sql), params)).one()
                raw = row[0]
                if rule.currency is not None:
                    _check_counted(batch, rule, held.name, source_id, row[1])
                    batch.index = batch.firsts[key]
                field = next(f for r, f in held.plan.rollups if r.name == rule.name)
                value = rollup_result(rule, held.name, field, raw)
                if value is None:
                    data.pop(field.key, None)
                else:
                    data[field.key] = value
            await _derive_parent(timed, batch, key, data,
                                 frozenset(str(r.target) for r in work[key]))


async def _org_usage(db: Any) -> tuple[int, int]:
    """C10a. The records and the bytes of the bound org, from the gauge."""
    row = (await db.execute(text(_ORG_USAGE_SQL))).first()
    return (0, 0) if row is None else (int(row[0]), int(row[1]))


def _size_words(size: int) -> str:
    """A byte cap in words: ``2 GiB``, or a count of bytes."""
    gib = 1024**3
    return f"{size // gib} GiB" if size % gib == 0 else f"{size:,} bytes"


def _check_org_caps(batch: _Batch, before: tuple[int, int], after: tuple[int, int]) -> None:
    """C10a. Refuse the batch when the org is past a cap and this batch raised
    that count. So a delete and an update that makes a record smaller always
    pass, also past a cap (the D108.5 idiom). The refusal names the whole
    batch, so its index is 0."""
    (records_were, bytes_were), (records, size) = before, after
    if records > MAX_RECORDS_PER_ORG and records > records_were:
        batch.index = 0
        raise OrgCapReached(
            f"This organization holds {MAX_RECORDS_PER_ORG:,} records, the most it can hold, "
            "so delete records that you do not use.")
    if size > MAX_RECORD_BYTES_PER_ORG and size > bytes_were:
        batch.index = 0
        raise OrgCapReached(
            f"This organization holds {_size_words(MAX_RECORD_BYTES_PER_ORG)} of records, "
            "the most it can hold, so delete records that you do not use.")


async def _run_steps(db: Any, batch: _Batch) -> list[Record | bool]:
    """The six steps, in their order, with the roll-up steps (C7b) between them.
    The caller holds the SAVEPOINT.

    C10a. The gauge of the org is read under the org lock before the writes,
    and again after the writes and the derived writes of the roll-ups. A batch
    that takes the org past a cap raises :class:`OrgCapReached` before the
    rule checks, and the SAVEPOINT writes nothing."""
    await _lock_org(db)
    usage = await _org_usage(db)
    await _find_rollups(db, batch)
    await _find_lines(db, batch)
    await _lock_objects(db, batch)
    _check_lines_fit(batch)
    await _lock_records(db, batch)
    await _find_kept(db, batch)
    answers: list[Record | bool] = []
    for i, step in enumerate(batch.steps):
        batch.index = i
        answers.append(await _apply_write(db, batch, step))
    # One deadline (C1b) for every read after the writes: the parents of the
    # lines (C13), the targets of the cross-package relations (OPM-1f), the
    # aggregates and the derived writes of the roll-ups (C7b), then the key checks.
    deadline = _clock() + studio_query.TIMEOUT_MS / 1000
    await _check_line_parents(db, batch, deadline)
    await _check_line_rights(db, batch, deadline)
    await _check_cross_relations(db, batch, deadline)
    await _check_note_parents(db, batch, deadline)
    await _recompute_parents(db, batch, deadline)
    _check_org_caps(batch, usage, await _org_usage(db))
    keys = _check_records(batch)
    # C18: the walk of each record that got a new parent, after the checks
    # with no SQL, so a parent field that is not hot fails closed there first.
    await _check_trees(db, batch, deadline)
    await _check_keys(db, batch, keys, deadline)
    # C8a: each hidden key leaves the answer of a create and of an update.
    return [batch.objects[a.object_id].view().shown(a) if isinstance(a, Record) else a
            for a in answers]


#: C8a. The text of a refusal that would name a hidden key, or show a record
#: that the viewer cannot read. It names the rule and the object only.
_MASKED = "Rule `{rule}` of object `{object}` refuses this write. Ask the owner of the app why."
#: Fix round 3. The one text of a write that a tainted rule would judge. It
#: names the object only, so it is the same for each value.
_BLOCKED = ("Your roles cannot make this write to `{name}`, because a rule over data that "
            "you cannot read uses it.")


def _masked(batch: _Batch, exc: Exception) -> Exception:
    """C8a. The refusal of a rule as the viewer may read it. A rule that reads
    or fills a key hidden from the viewer, and a ``unique`` or a
    ``group_sum_min`` that reads records past the viewer's row rule, get one
    plain text that names no field. The owner, and a viewer that no rule
    binds, get the full text. SHARE-2c: on each surface but ``app``, a rule that
    reads a sensitive key gives the plain text to the owner too."""
    name = getattr(exc, "object", None)
    held = next((h for h in batch.objects.values() if h.name == name), None)
    if not isinstance(exc, RuleViolation) or held is None or held.scope is None:
        return exc
    if exc.rule in held.taint:
        # Fix round 3, belt and braces. A tainted rule never runs on a change,
        # and a create that it would judge is refused. A refusal of one still
        # gets the one text of a blocked write.
        return AccessDenied(_BLOCKED.format(name=held.name))
    if held.scope.open and not held.tainted and not held.withheld and not held.quiet:
        return exc
    rule = next((r for r in held.rules if r.name == exc.rule), None)
    reads: set[str] = set()
    if rule is not None:
        reads = set(rule_reads(rule)) | ({rule.target} if rule.target is not None else set())
    hidden = held.view().maybe_hidden() | with_formulas(held.quiet, held.rules)
    others = rule is not None and rule.kind in (UNIQUE, GROUP_SUM_MIN) and held.scope.row_bound
    if rule is None or others or reads & hidden:
        return ConstraintViolation(exc.rule, held.name, _MASKED.format(rule=exc.rule, object=held.name))
    return exc


async def _apply_batch(db: Any, who: str, pid: str, steps: list[Write],
                       viewer: Viewer,
                       via: tuple[str, str] | None = None,
                       logic_module: str | None = None) -> list[Record | bool]:
    """The one path of a record write. An error rolls back the SAVEPOINT as it
    leaves the block, so the batch writes nothing and the caller's earlier work
    stays."""
    if not steps:
        return []
    batch = _Batch(who, pid, steps, viewer, via, logic_module)
    try:
        async with db.begin_nested():
            answers = await _run_steps(db, batch)
    except Exception as exc:
        shown = _masked(batch, exc)
        if shown is not exc:
            # The cause would carry the text that the mask hides.
            raise BatchError(batch.index, shown) from None
        raise BatchError(batch.index, exc) from exc
    sink = _CHANGE_IDS.get()
    if sink is not None:
        sink.extend(batch.change_ids.get(i) for i in range(len(steps)))
    counts = _FILE_COUNTS.get()
    if counts is not None:
        counts.claimed += batch.files_claimed
        counts.released += batch.files_released
    return answers


async def apply_writes(db: Any, actor: str, *, package_id: str,
                       writes: Sequence[Write], viewer: Viewer,
                       via: tuple[str, str] | None = None,
                       logic_module: str | None = None) -> list[Record | bool]:
    """Apply *writes* to the package *package_id*, all or none (C1b).

    Answers one item for each write: the :class:`Record` of a create or an
    update, and True for a delete. *writes* holds at most
    :data:`~acb_common.studio_rules.MAX_WRITES_PER_BATCH` writes, and a longer
    list raises :class:`BudgetExceeded` before any statement. Any other error
    rolls back the batch and raises :class:`BatchError`, with the place of the
    write and the cause. The cause of a broken rule is a
    :class:`~acb_common.studio_rules.ConstraintViolation`. The cause of a
    write that names no such object or record is a :class:`RecordNotFound`.
    A timeout in a check gives ``query_timeout``. The caller's transaction
    stays usable with its earlier work.

    C8a: the scope of *viewer* binds each write. Roles with no write give
    :class:`AccessDenied`, and so does a write that leaves a record that the
    viewer cannot read. A change or a delete of a record that the row rule
    does not read gives :class:`RecordNotFound`. A key that is hidden from the
    viewer leaves each answer, and a write that names one is refused.
    Each write gives one row of the change history (C4a-1), and an update
    that changes no value gives none. *via* names the way the batch came, as
    ``(kind, id)`` with a kind of :data:`VIA_KINDS`. The caller takes it from
    the session, never from request input (R5). A bad *via* raises
    :class:`ObjectStoreError` before any statement.

    OPM-1a: *logic_module* names the logic module whose apply step sent the
    batch. ⚠️ Only ``gateway/studio/logic/apply.py`` passes it, with the name
    of the module that ran, never a name from request input. The fence
    ``test_studio_append_only.py`` fails each other caller. A write of an
    object whose ``writer`` is another module, or that has a ``writer`` while
    *logic_module* is None, gives :class:`WriterOnly`. An update or a delete
    of a record of an append-only object gives :class:`AppendOnly`.

    OPM-1f: a batch also reads past its own package for one check. Each new id
    of a relation to an object of a system package (today ``crm.product``) must
    name a record of that object in the bound org. The read runs as the email
    of *viewer* with no roles, through the row rule of the target object. An id
    that is missing, hidden, deleted, of another form or of another org gives
    :class:`~acb_common.studio_fields.FieldError` with one text for the key. A
    relation to any other target is not checked.
    """
    who = _actor(actor)
    seen = _check_viewer(viewer)
    pid = _uuid(package_id, "package_id")
    how = _via(via)
    module = _logic_name(logic_module, "logic_module")
    return await _apply_batch(db, who, pid, _clean_writes(writes), seen, how, module)


# --- the access of a write, before the write (SHARE-1c-1) -----------------------
#
# A chat asks first and writes later. The ask must refuse a write that the roles do
# not give, and it must tell the chat nothing more. So `check_write_access` asks the rules
# of the roles that `_run_steps` asks, on the same helpers, and nothing else.


def _held_for_access(batch: _Batch, row: StudioObject, sources: Mapping[str, Scope]) -> _Held:
    """The object *row* as :func:`_lock_objects` holds it, with no lock, for the
    rules of the roles. ``no_right`` gives the hidden keys, and the object takes no
    ``withheld`` key, so a value that only the surface withholds blocks no write. A
    changed access raises ``AccessChanged``."""
    scope, rules = object_scope(batch.viewer, row), tuple(row.constraints)
    held = _Held(row.name, list(row.fields), rules, scope=scope,
                 tainted=rollup_hidden(rules, sources))
    hidden = held.view().no_right()
    readers = [r for _, _, r in batch.rollups if r.source == row.name]
    return replace(held, blocked=blocked_keys(scope, rules, hidden, readers),
                   taint=tainted_rules(scope, rules, hidden))


async def _records_for_access(timed: _Timed, batch: _Batch) -> None:
    """The RAW record of each update and each delete, as a mark of *batch*. A row
    rule can read a key that the chat does not show, so no mark is a shown record.
    One statement for each object. A record that the viewer cannot read is not
    found. For a line it is a denied save, because the text of a line names a key."""
    wanted: dict[str, dict[str, int]] = {}
    for i, step in enumerate(batch.steps):
        if step.record_id is not None:
            wanted.setdefault(step.object_id, {}).setdefault(step.record_id, i)
    for oid, ids in sorted(wanted.items()):
        scope = batch.objects[oid].scope
        assert scope is not None
        binds: dict[str, Any] = {"oid": oid, "pid": batch.pid, "rids": sorted(ids)}
        sql = _scoped(_GET_RECORDS_SQL, _GET_RECORDS_SCOPED_SQL, scope, binds)
        found = {r.id: r.data for r in map(_record, (await timed.execute(text(sql), binds)).all())}
        for rid, index in ids.items():
            if rid in found:
                batch.marks[(oid, rid)] = _Mark(oid, index, found[rid], found[rid])
            elif batch.steps[index].parent is None:
                raise RecordNotFound("This package holds no such record.")
            else:
                raise AccessDenied(_BLOCKED.format(name=batch.objects[oid].name))


def _check_step_access(batch: _Batch, index: int, step: Write) -> None:
    """The rules of the roles for one write of :func:`check_write_access`: the row rule on
    the raw record, the closed keys, the blocked keys and the parent of a line.
    ⚠️ It compares no sent value with a stored value."""
    held = batch.objects[step.object_id]
    scope = held.scope
    assert scope is not None
    denied = AccessDenied(_BLOCKED.format(name=held.name))
    mark = None if step.record_id is None else batch.marks[(step.object_id, step.record_id)]
    before = None if mark is None else mark.before
    _check_row(held, before)
    if step.op == "delete":
        assert before is not None
        _check_delete(batch, held, before)
        return
    data = dict(step.data or {})
    # A closed key refuses the write whatever it holds, so the answer follows no value.
    if (set(data) | set(step.lines)) & scope.closed_keys():
        raise denied
    link = _link(batch, step)
    if mark is not None:
        if link is not None:
            _check_line_of(held, link[0], link[1], before)
        prior = mark.after or {}
        # Task 7267: `_apply_write` reads a blank that the field cannot hold as no change, so the
        # record after the write keeps the old value. ⚠️ Only this record drops it. `named` keeps
        # each key that the write names, so the answer for a hidden key follows no sent value.
        mark.after = {**prior, **drop_unsaveable_blanks(held.fields, data)}
        named = set(data) | set(step.lines)
        # As `_check_write`: the keys that each role of this record hides, before and after.
        hides = scope.unwritable(prior) | scope.unwritable(mark.after)
    else:
        named = _sent(held, drop_blank_texts(held.fields, data)) | set(step.lines)
        if link is not None:
            # The store fills the link of a new line, after its check of a hidden key.
            named.add(link[0].via)
            if link[0].via in scope.write_hides():
                raise denied
        elif step.object_id in batch.lines:
            batch.marks[(step.object_id, f"new:{index}")] = _Mark(
                step.object_id, index, None, data)
        if scope.write_problem(None, data) is not None:
            raise denied
        hides = scope.unwritable(data)
        batch.made[index] = f"new:{index}"
    if named & (hides | held.blocked):
        raise denied


async def check_write_access(db: Any, *, package_id: str, writes: Sequence[Write],
                             viewer: Viewer) -> None:
    """SHARE-1c-1. Say if the roles of *viewer*, who does not own the package, give
    the batch *writes* of :func:`apply_writes`. It answers None, or it raises. It
    writes nothing and it takes no lock.

    The door asks it for a chat, before a card opens and again at the spend. It
    tests, on the helpers of :func:`_run_steps`:

    * the write right on each object of the batch, so on the object of each line
    * the row rule, on the RAW record of an update or a delete, and on the sent
      record of a create
    * each named key that no write of the viewer sets (``Scope.closed_keys``), and
      each one that a rule over unread data blocks (``blocked_keys``)
    * each named key that each role which writes THIS record hides (``Scope.unwritable``)
    * the parent record of each line, the old one and the new one
    * the two options of an object: a change of an append-only one, and each write of
      one that a logic module writes (:func:`option_refusal`)

    Each refusal is :class:`AccessDenied`, or its subclass for an option. A record that the viewer cannot read is
    :class:`RecordNotFound`, and a changed access is ``AccessChanged``.

    ⚠️ It is no dry run. It runs no formula, no ``unique``, no ``range`` and no
    roll-up, and it compares no sent value with a stored value. So an ask tells a
    chat nothing about a value that it cannot read. The write finds each other
    refusal: a type, a rule, a write that moves the record out of the rights of the
    viewer, and a parent that only a roll-up names."""
    seen = _check_viewer(viewer)
    pid = _uuid(package_id, "package_id")
    steps = _clean_writes(writes)
    if seen.installed is None:
        raise AccessDenied(_BLOCKED.format(name="this app"))
    rows = await list_objects(db, pid)
    by_id = {o.id: o for o in rows}
    batch = _Batch(seen.email, pid, steps, seen)
    for i, step in enumerate(steps):
        batch.index = i
        if step.object_id not in by_id:
            raise RecordNotFound("This package holds no such object.")
        batch.names[by_id[step.object_id].name] = step.object_id
    batch.rollups = [(o.id, o.name, r) for o in rows for r in o.constraints
                     if r.kind == ROLLUP and r.source in batch.names]
    sources = source_scopes(seen, rows)
    stepped = {s.object_id for s in steps}
    for oid in sorted(stepped | {parent for parent, _, _ in batch.rollups}):
        held = batch.objects[oid] = _held_for_access(batch, by_id[oid], sources)
        if oid in stepped and (held.scope is None or not held.scope.writes):
            raise AccessDenied(_BLOCKED.format(name=held.name))
    for step in steps:
        # OPM-1a: after the scope of each object, as `_lock_objects` does. A module
        # writes each record of its object, and an append-only object takes a create.
        row = by_id[step.object_id]
        refused = option_refusal(row)
        if refused is not None and (row.writer is not None or step.op != "create"):
            raise refused
    _block_children(batch)
    await _find_lines(db, batch)
    deadline = _clock() + studio_query.TIMEOUT_MS / 1000
    async with _time_limit(db, deadline) as timed:
        await _records_for_access(timed, batch)
    for i, step in enumerate(steps):
        batch.index = i
        _check_step_access(batch, i, step)
    try:
        await _check_line_rights(db, batch, deadline)
    except ParentDenied:
        raise AccessDenied(_BLOCKED.format(name="this app")) from None


async def _one_write(db: Any, who: str, package_id: str, write: Write,
                     viewer: Viewer) -> Record | bool | None:
    """A batch of one, for the three record functions. Each raises the cause
    of a refusal, and answers None for a record that is not there."""
    seen = _check_viewer(viewer)
    pid = _uuid(package_id, "package_id")
    try:
        return (await _apply_batch(db, who, pid, _clean_writes([write]), seen))[0]
    except BatchError as exc:
        if isinstance(exc.cause, RecordNotFound):
            return None
        raise exc.cause from None


# --- the hierarchy (C18) ------------------------------------------------------
#
# A rule of kind `hierarchy` makes the records of one object a tree. Each record
# names its parent in one hot relation field of the same object. A record with
# no value is a root, and a root is level 1. Two statements use the hot rows of
# that field: the primary key finds the parent of a record, and the text index
# finds its children.
#
#   4c. `_check_trees` runs after the writes of a batch, in the same SAVEPOINT
#       and under the org lock. So it reads the tree as the batch leaves it. One
#       statement for each object walks up from each record that got a new
#       parent, and down to its children. The walk up refuses a cycle and a
#       parent that is no record of this object. Its level plus the levels
#       below it must be at most MAX_TREE_DEPTH. A new cycle and a new long path
#       each hold a record that got a new parent, so this check finds each one.
#   The read. `read_tree` reads a tree, or the whole forest, to a depth of at
#       most MAX_TREE_DEPTH levels in ONE recursive statement.
#
# Each walk carries its path and stops at a record that it saw, so an old cycle
# (raw SQL, or a rule declared over old data) cannot make a walk run forever.
# ⚠️ A declaration does not check old data (C1b). A rule binds each later write.

#: The most nodes of one read of a tree. The tree block (D18) opens a tree of
#: 2,000 nodes in one read.
MAX_TREE_NODES = 2_000

#: The child edges of the field, read once: one range scan on the full prefix
#: ``(organization_id, object_id, field_key)`` of the object (51 buffers for 2,000 edges). The
#: walk down, in a READ and in the C18 WRITE CHECK, joins this set by the text of the parent id,
#: so the plan does not choose an index for each step (task 3308 and its follow-up 3346). A
#: lookup per step took the wrong index under stale statistics: 102,010 buffers and 0.8 s on the
#: box to check a write that moves a node with a subtree of 2,000 nodes.
#: COST, stated: a write that sets a parent now reads ALL child edges of the field of its object
#: (a leaf write too), where the lookup per step read O(subtree). Estimated, not measured, at
#: 1M edges in one object: 0.1 to 0.5 s for each batch that sets a parent; 100k edges: tens of ms.
#: The join may also be a nested loop over the materialised set under odd statistics: the buffer
#: fence in the R8 test cannot see that CPU shape (task 3346 keeps the read at 100k edges open).
_TREE_KIDS = (
    "kids AS MATERIALIZED (SELECT h.record_id, h.v_text FROM studio_record_hot h "
    "WHERE h.organization_id = " + _BOUND_ORG + " AND h.object_id = CAST(:oid AS uuid) "
    "AND h.field_key = CAST(:fk AS text) AND h.v_text IS NOT NULL)"
)


#: The object test of a lookup in ``studio_record_hot`` BY RECORD ID (the parent step, the
#: roots). The primary key is ``(organization_id, record_id, field_key)``. With a plain
#: ``object_id = ...`` test the planner can also take an index that leads with
#: ``(organization_id, object_id, field_key)`` and filter ``record_id`` row by row, and under
#: stale statistics it does: 2,000 lookups of 2,000 rows (task 3308, measured). Written as
#: ``IS NOT DISTINCT FROM`` the test is no index qual, so the primary key is the one path
#: with a full equality prefix. Do NOT use it for the lookup by parent text: that lookup needs
#: the object in the index prefix, or it scans the whole org.
_HOT_OF_OBJECT = "h.object_id IS NOT DISTINCT FROM CAST(:oid AS uuid)"
#: THE PARENT RECORD by id (task 3308, CI run 43696143611, never analyzed): the parent id is
#: computed in the hot-row select (``pid``) and the record lookup compares two plain uuids.
#: Before, ``p.id = CASE WHEN v_text ~ uuid-form THEN CAST(v_text AS uuid) END`` was a
#: row-by-row FILTER in every CI plan, never an index condition (the org index: 249,875
#: buffers for 2,000 lookups on the runner). PROBABLE cause, an inference that no planner
#: trace has confirmed: the regex is not leakproof and the tables are under FORCE RLS. The fix
#: does not depend on the cause. A lead for later: ``build_query`` compares a relation with
#: the same regex shape (``_UUID_FORM``) and may be a Filter for the same reason.

#: The parent of a record, by the primary key of the hot row. A parent id that
#: is no UUID, or that names no record of this object, ends the walk.
_TREE_PARENT = (
    "JOIN LATERAL (SELECT CASE WHEN h.v_text ~ " + _UUID_FORM + " THEN CAST(h.v_text AS uuid) END AS pid "
    "FROM studio_record_hot h "
    "WHERE h.organization_id = " + _BOUND_ORG + " "
    "AND " + _HOT_OF_OBJECT + " AND h.record_id = u.id "
    "AND h.field_key = CAST(:fk AS text) OFFSET 0) h ON true "
    "JOIN LATERAL (SELECT p.id FROM studio_records p "
    "WHERE p.organization_id = " + _BOUND_ORG + " "
    "AND p.object_id = CAST(:oid AS uuid) AND p.id = h.pid "
    "OFFSET 0) p ON true "
)

#: The walk of each record of `:rids` (C18): its level (the walk up, which stops
#: one past the cap), a cycle, the levels below it (the walk down, to the cap),
#: and whether its parent is a record of this object.
_TREE_CHECK_SQL = (
    "WITH RECURSIVE " + _TREE_KIDS + ", s AS (SELECT DISTINCT x.id FROM unnest(CAST(:rids AS uuid[])) AS x(id) "
    "WHERE " + _IN_PACKAGE + "), "
    "up(start, id, depth, path, cyc) AS ("
    "SELECT s.id, s.id, 1, ARRAY[s.id], false FROM s "
    "UNION ALL "
    "SELECT u.start, p.id, u.depth + 1, u.path || p.id, p.id = u.start FROM up u "
    + _TREE_PARENT +
    "WHERE NOT u.cyc AND u.depth <= CAST(:cap AS int) "
    "AND (p.id = u.start OR NOT p.id = ANY(u.path))), "
    "down(start, id, depth, path, key) AS ("
    "SELECT s.id, s.id, 0, ARRAY[s.id], CAST(s.id AS text) FROM s "
    "UNION ALL "
    "SELECT t.start, h.record_id, t.depth + 1, t.path || h.record_id, CAST(h.record_id AS text) "
    "FROM down t JOIN kids h ON h.v_text = t.key "
    "WHERE t.depth < CAST(:cap AS int) AND NOT h.record_id = ANY(t.path)) "
    "SELECT s.id::text, "
    "(SELECT max(u.depth) FROM up u WHERE u.start = s.id), "
    "(SELECT bool_or(u.cyc) FROM up u WHERE u.start = s.id), "
    "(SELECT max(d.depth) FROM down d WHERE d.start = s.id), "
    "EXISTS (SELECT 1 FROM up u WHERE u.start = s.id AND u.depth = 2) "
    "FROM s"
)

#: The object of a tree read, with its rules, of the package that the caller
#: names. No lock.
_TREE_OBJECT_SQL = (
    "SELECT name, constraints FROM studio_objects "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:oid AS uuid) "
    "AND package_id = CAST(:pid AS uuid)"
)

#: The roots of a read of the whole forest: each record of the object with no
#: parent record of this object. A record whose parent is gone is a root too.
_TREE_ALL_ROOTS = (
    "SELECT r.id FROM studio_records r "
    f"WHERE r.{_OF_ORG} AND r.{_OF_OBJECT} AND NOT EXISTS ("
    "SELECT 1 FROM (SELECT CASE WHEN h.v_text ~ " + _UUID_FORM + " THEN CAST(h.v_text AS uuid) END AS pid "
    "FROM studio_record_hot h "
    f"WHERE h.{_OF_ORG} AND " + _HOT_OF_OBJECT + " AND h.record_id = r.id "
    "AND h.field_key = CAST(:fk AS text) OFFSET 0) h "
    "JOIN LATERAL (SELECT 1 FROM studio_records p "
    "WHERE p.organization_id = " + _BOUND_ORG + " "
    "AND p.object_id = CAST(:oid AS uuid) AND p.id = h.pid "
    "OFFSET 0) p ON true)"
)

#: The root of a read of one tree: the record `:root` of the object.
_TREE_ONE_ROOT = (
    "SELECT r.id FROM studio_records r "
    f"WHERE r.{_OF_ORG} AND r.{_OF_OBJECT} AND r.id = CAST(:root AS uuid)"
)


def _tree_read_sql(roots: str, scoped: bool = False) -> str:
    """The one statement of a tree read, from the SQL of its *roots* (one of
    the two constants above). Each node comes once, with its level and the id
    of its parent in the read. The order is by level, then by parent, then by
    the time of the create. The statement reads one node past the limit, so
    the store knows that the read is cut.

    D18-2a: a *scoped* statement holds the row rule of the viewer
    (:func:`_q_access`) on each root and on each step down. So the walk stops
    at a record that the viewer cannot read, and the subtree below it is cut.
    The limit, the levels and the parent ids count only the records that the
    viewer reads."""
    root_rule = " AND " + _q_access_probe("r.id") if scoped else ""
    step_rule = " AND " + _q_access_probe("h.record_id") if scoped else ""
    return (
        "WITH RECURSIVE " + _TREE_KIDS + ", roots AS (" + roots + " AND " + _IN_PACKAGE + root_rule + "), "
        "tree(id, parent, depth, path, key) AS ("
        "SELECT roots.id, CAST(NULL AS uuid), 1, ARRAY[roots.id], CAST(roots.id AS text) FROM roots "
        "UNION ALL "
        "SELECT h.record_id, t.id, t.depth + 1, t.path || h.record_id, CAST(h.record_id AS text) "
        "FROM tree t JOIN kids h ON h.v_text = t.key "
        "WHERE t.depth < CAST(:depth AS int) AND NOT h.record_id = ANY(t.path)" + step_rule + ") "
        "SELECT t.depth, t.parent::text, " + _QUERY_COLUMNS + " FROM tree t "
        + _q_lookup("t.id") + " "
        "ORDER BY t.depth, t.parent NULLS FIRST, r.created_at, r.id "
        "LIMIT CAST(:limit AS int) + 1"
    )


_TREE_ALL_SQL = _tree_read_sql(_TREE_ALL_ROOTS)
_TREE_ROOT_SQL = _tree_read_sql(_TREE_ONE_ROOT)
#: D18-2a. The two statements with the row rule of the viewer.
_TREE_ALL_SCOPED_SQL = _tree_read_sql(_TREE_ALL_ROOTS, scoped=True)
_TREE_ROOT_SCOPED_SQL = _tree_read_sql(_TREE_ONE_ROOT, scoped=True)


@dataclass(frozen=True)
class TreeNode:
    """One record of a tree read (C18)."""

    record: Record
    #: The level in the read: 1 for each root of the read.
    level: int
    #: The id of the parent in the read, or None for a root of the read.
    parent_id: str | None


@dataclass(frozen=True)
class TreePage:
    """The nodes of one tree read (C18), level by level."""

    nodes: tuple[TreeNode, ...]
    #: True when the tree holds more nodes than the limit, so the read is cut.
    truncated: bool


def _tree_rule(rules: Sequence[Rule]) -> Rule | None:
    return next((r for r in rules if r.kind == HIERARCHY), None)


def _no_tree_parent(rule: Rule, name: str) -> FieldError:
    key = str(rule.field)
    return FieldError(key, f"Field `{key}` names no `{name}` record of this app. "
                      f"Pick a record of `{name}` in this app.")


async def _check_trees(db: Any, batch: _Batch, deadline: float) -> None:
    """Step 4c (C18). For each object of the batch with a hierarchy, walk each
    record that got a new parent, in one statement, under the one deadline of
    the batch. A refusal names the first write of the record."""
    work: dict[str, dict[str, int]] = {}
    for (oid, rid), mark in batch.marks.items():
        rule = _tree_rule(batch.objects[oid].rules)
        if rule is not None and tree_moves(rule, mark.before, mark.after) is not None:
            work.setdefault(oid, {})[rid] = mark.index
    if not work:
        return
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        for oid, starts in sorted(work.items()):
            held = batch.objects[oid]
            rule = _tree_rule(held.rules)
            assert rule is not None
            rows = (await timed.execute(text(_TREE_CHECK_SQL), {
                "oid": oid, "pid": batch.pid, "fk": str(rule.field), "rids": sorted(starts),
                "cap": MAX_TREE_DEPTH})).all()
            for row in sorted(rows, key=lambda r: starts[str(r[0])]):
                batch.index = starts[str(row[0])]
                if not row[4]:
                    raise _no_tree_parent(rule, held.name)
                check_tree(rule, held.name, cycle=bool(row[2]),
                           depth=int(row[1]) + int(row[3] or 0))


def _tree_bound(value: Any, what: str, most: int) -> int:
    if type(value) is not int or not 1 <= value <= most:
        raise ObjectStoreError(f"{what} is a whole number from 1 to {most}.")
    return value


async def read_tree(db: Any, *, package_id: str, object_id: str, viewer: Viewer,
                    root_id: str | None = None, depth: Any = MAX_TREE_DEPTH,
                    limit: Any = MAX_TREE_NODES) -> TreePage | None:
    """The tree of the object *object_id* of the package *package_id* (C18), in
    ONE statement. Answers None when the bound org holds no such object in that
    package.

    *root_id* names the record at the top of the read. None reads the whole
    forest: each record with no parent record of this object is a root. *depth*
    is the most levels to read, from 1 to
    :data:`~acb_common.studio_rules.MAX_TREE_DEPTH`, and *limit* is the most
    nodes, from 1 to :data:`MAX_TREE_NODES`. A root id that names no record of
    the object gives no nodes. An object with no hierarchy, or with a parent
    field that is not hot, raises :class:`NoTree`. The whole call has
    the deadline of :data:`~acb_common.studio_query.TIMEOUT_MS`.

    D18-2a: *viewer* is REQUIRED, as for :func:`query_records`. The row rule
    of the viewer binds each root and each step down, so a record that the
    viewer cannot read is not in the read, and its subtree is cut. A root id
    that the viewer cannot read gives no nodes, as a root id that names
    nothing does. Each hidden key leaves each record. A parent field that a
    grant can hide from the viewer refuses the read with
    :class:`~acb_common.studio_query.QueryError`, because each parent id would
    show its value.
    """
    who = _check_viewer(viewer)
    deadline = _clock() + studio_query.TIMEOUT_MS / 1000
    oid = _uuid(object_id, "object_id")
    pid = _uuid(package_id, "package_id")
    root = None if root_id is None else _uuid(root_id, "root_id")
    levels = _tree_bound(depth, "depth", MAX_TREE_DEPTH)
    size = _tree_bound(limit, "limit", MAX_TREE_NODES)
    async with _time_limit(db, deadline) as timed:
        found = (await timed.execute(text(_TREE_OBJECT_SQL), {"oid": oid, "pid": pid})).first()
        if found is None:
            return None
        view = await _view(timed, oid, pid, who)
        if view is None:
            return None
        rule = _tree_rule(stored_rules(_json(found[1])))
        if rule is None:
            raise NoTree(f"Object `{found[0]}` holds no hierarchy rule.")
        key = str(rule.field)
        hot = {f.key for f in await _fields(timed, oid) if f.hot}
        if key not in hot:
            raise NoTree(f"Field `{key}` is not hot, so the tree cannot be read.")
        if key in view.maybe_hidden():
            raise QueryError(studio_query.OP_NOT_ALLOWED,
                             f"Field `{key}` is hidden from you, so the tree cannot be read.", key)
        if not view.scope.reads:
            return TreePage(nodes=(), truncated=False)
        binds: dict[str, Any] = {"oid": oid, "pid": pid, "fk": key, "depth": levels,
                                 "limit": size}
        if root is not None:
            binds["root"] = root
        plain = _TREE_ALL_SQL if root is None else _TREE_ROOT_SQL
        scoped = _TREE_ALL_SCOPED_SQL if root is None else _TREE_ROOT_SCOPED_SQL
        rows = (await timed.execute(text(_scoped(plain, scoped, view.scope, binds)), binds)).all()
    nodes = tuple(TreeNode(record=view.shown(_record(row[2:])), level=int(row[0]),
                           parent_id=None if row[1] is None else str(row[1]))
                  for row in rows[:size])
    return TreePage(nodes=nodes, truncated=len(rows) > size)


# ── The backfill of v_num_f8 (C2c) ──────────────────────────────────────────

_NUM_F8_BATCH = (
    "WITH b AS (SELECT h.record_id, h.field_key FROM studio_record_hot h "
    f"WHERE h.{_OF_ORG} AND h.v_num IS NOT NULL AND h.v_num_f8 IS NULL "
    "AND (h.record_id, h.field_key) > (CAST(:last_rid AS uuid), CAST(:last_fk AS text)) "
    "ORDER BY h.record_id, h.field_key LIMIT :n FOR UPDATE) "
    "UPDATE studio_record_hot h SET v_num_f8 = CASE WHEN h.v_num > 1e300 THEN 'Infinity'::float8 WHEN h.v_num < -1e300 THEN '-Infinity'::float8 WHEN abs(h.v_num) < 1e-300 THEN 0.0::float8 "
    "ELSE h.v_num::float8 END FROM b "
    f"WHERE h.{_OF_ORG} AND h.record_id = b.record_id AND h.field_key = b.field_key "
    "RETURNING h.record_id, h.field_key"
)
_NUM_F8_LEFT = (
    f"SELECT count(*) FROM studio_record_hot h WHERE h.{_OF_ORG} "
    "AND h.v_num IS NOT NULL AND h.v_num_f8 IS NULL"
)
_NO_UUID = "00000000-0000-0000-0000-000000000000"
NUM_F8_START = (_NO_UUID, "")


async def fill_num_f8_batch(db: Any, after: tuple[str, str], n: int) -> list[tuple[str, str]]:
    """Fill ``studio_record_hot.v_num_f8`` for at most *n* rows of the bound
    tenant that have a ``v_num`` and no float8 copy, after the key *after*
    (``(record_id, field_key)``, start at :data:`NUM_F8_START`). Answers the
    keys that it filled. The caller owns the transaction and binds the tenant
    (C2c, migration 433). The UPDATE sets only ``v_num_f8``, so the trigger
    does not fire. A value beyond 1e300 takes the float8 infinity of its sign, and a value
    with |v| < 1e-300 takes 0.0, as the trigger does, because the cast would
    raise. Both maps are non-decreasing, and only direct SQL reaches them."""
    rows = (await db.execute(text(_NUM_F8_BATCH),
                             {"last_rid": after[0], "last_fk": after[1], "n": n})).all()
    return [(str(r[0]), str(r[1])) for r in rows]


async def count_num_f8_left(db: Any) -> int:
    """The rows of the bound tenant that have a ``v_num`` and no float8 copy."""
    return int((await db.execute(text(_NUM_F8_LEFT))).scalar_one())


# ── The timers (E9a) ───────────────────────────────────────────────────────
#
# The workflow scan (`routes/workflows/scheduler.scan_due_timers`) is the one
# caller. It reads, and it never writes a record, a hot row or a rule. The SQL
# of the hot table stays in this module (`test_one_writer_of_the_four_tables`).

#: The most records that one read of :func:`due_timer_records` answers.
MAX_TIMER_READ = 100
#: A breach whose due time is older than this many days starts no run. It
#: bounds the walk of each read: the records that fired, and the paused ones,
#: are the oldest, so a LIMIT alone does not stop the walk over them.
TIMER_LOOKBACK_DAYS = 7
#: The deadline of one read of :func:`due_timer_records`, in milliseconds. It
#: becomes the LOCAL ``statement_timeout`` (``_time_limit``), as in C2.
TIMER_READ_TIMEOUT_MS = 2_000
_TIMER_TIMEOUT_MESSAGE = "The breaches of this timer took too long to read."

#: The breaches of one timer, oldest due first. A record breaches when its due
#: value is after the arm time *armed*, inside the lookback window and at or
#: before the DB clock, while its pause field holds no pause value. A breach whose run exists for the workflow
#: (the delivery key of migration 420) is left out, so a fired record never
#: holds the head of the list. The due time is the hot ``v_ts``, in UTC, with
#: microseconds. Each table names the bound org.
_TIMER_DUE_SQL = (
    "SELECT h.record_id::text, d.due_at, (SELECT max(c.id) FROM studio_record_changes c "
    f"WHERE c.{_OF_ORG} AND c.object_id = h.object_id AND c.record_id = h.record_id) "
    "FROM studio_record_hot h "
    "CROSS JOIN LATERAL (SELECT to_char(h.v_ts AT TIME ZONE 'UTC', "
    "'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"') AS due_at) d "
    f"WHERE h.{_OF_ORG} AND h.object_id = CAST(:oid AS uuid) "
    "AND h.field_key = :field AND h.v_ts > CAST(:armed AS timestamptz) "
    "AND h.v_ts > now() - make_interval(days => CAST(:lookback AS integer)) "
    "AND h.v_ts <= now() "
    "AND (CAST(:pfield AS text) IS NULL OR NOT EXISTS ("
    "SELECT 1 FROM studio_record_hot p "
    f"WHERE p.{_OF_ORG} AND p.record_id = h.record_id "
    "AND p.field_key = CAST(:pfield AS text) "
    "AND p.v_text = ANY(CAST(:pvalues AS text[])))) "
    "AND NOT EXISTS (SELECT 1 FROM workflow_runs r "
    f"WHERE r.{_OF_ORG} AND r.workflow_id = CAST(:wid AS uuid) "
    "AND r.delivery_key = CAST(:prefix AS text) || h.record_id::text || ':' || d.due_at) "
    "ORDER BY h.v_ts, h.record_id LIMIT :n"
)


@dataclass(frozen=True)
class Timer:
    """One timer of an object (E9a): the object, its package and the rule."""

    object_id: str
    package_id: str
    object_name: str
    rule: Rule


@dataclass(frozen=True)
class TimerDue:
    """One breach: the record, and its due time as ``YYYY-MM-DDTHH:MM:SS.ffffffZ``."""

    record_id: str
    due_at: str
    #: D22c-1 fix round 3. The last history row of the record in the snapshot
    #: of the read, so the breach is of the state after that change. None
    #: when the record has no history row.
    change_id: int | None = None


async def timer_of(db: Any, *, package_id: Any, object_name: Any,
                   rule_name: Any) -> Timer | None:
    """The timer *rule_name* of the object *object_name* of the package
    *package_id*, in the bound org, or None.

    It reads the stored rules, which the sync of a publish writes, so a timer
    binds the published manifest. It fails closed: a package id that is not a
    UUID, an object or a rule that is not there, a rule of another kind, and a
    timer whose fields no longer fit (not hot, another type) answer None."""
    if not isinstance(object_name, str) or not isinstance(rule_name, str):
        return None
    try:
        pid = _uuid(package_id, "package_id")
    except ObjectStoreError:
        return None
    row = (await db.execute(text(_OBJECT_BY_NAME_SQL), {"pid": pid, "name": object_name})).first()
    if row is None:
        return None
    obj = _object(row, await _fields(db, str(row[0])))
    rule = next((r for r in obj.constraints if r.name == rule_name and r.kind == TIMER), None)
    if rule is None:
        return None
    try:
        check_rules_fit([rule], obj.fields, object_name=obj.name)
    except ConstraintError:
        return None
    return Timer(object_id=obj.id, package_id=pid, object_name=obj.name, rule=rule)


async def due_timer_records(db: Any, timer: Timer, *, armed_at: datetime, workflow_id: str,
                            key_prefix: str, limit: int) -> list[TimerDue]:
    """The breaches of *timer* that no run of *workflow_id* holds, oldest due
    first, at most *limit* (1 to :data:`MAX_TIMER_READ`).

    *armed_at* is the arm time of the trigger: a record due at or before it
    never breaches. The DB clock decides "due", never the app clock. The run of
    a breach holds the delivery key ``<key_prefix><record id>:<due_at>``, so a
    record that fired is left out until its due value changes. The read holds
    no lock and writes nothing.

    ⚠️ The walk is bounded twice. A record due more than
    :data:`TIMER_LOOKBACK_DAYS` days ago never breaches, so the fired and the
    paused records of the past do not grow the walk without end. The read runs
    under :func:`_time_limit` with :data:`TIMER_READ_TIMEOUT_MS`, the LOCAL
    ``statement_timeout`` of C2. A timeout raises ``QueryError``
    (``query_timeout``), and the caller's transaction stays usable."""
    if type(limit) is not int or not 1 <= limit <= MAX_TIMER_READ:
        raise ObjectStoreError(f"limit is 1 to {MAX_TIMER_READ}")
    pause = timer.rule.pause
    binds = {
        "oid": _uuid(timer.object_id, "object_id"), "field": str(timer.rule.field),
        "armed": armed_at, "lookback": TIMER_LOOKBACK_DAYS,
        "pfield": None if pause is None else pause.field,
        "pvalues": [] if pause is None else list(pause.value),
        "wid": _uuid(workflow_id, "workflow_id"), "prefix": key_prefix, "n": limit,
    }
    deadline = _clock() + TIMER_READ_TIMEOUT_MS / 1000
    async with _time_limit(db, deadline, _TIMER_TIMEOUT_MESSAGE) as timed:
        rows = (await timed.execute(text(_TIMER_DUE_SQL), binds)).all()
    return [TimerDue(record_id=str(r[0]), due_at=str(r[1]),
                     change_id=r[2] if len(r) > 2 and isinstance(r[2], int) else None)
            for r in rows]


def timer_print(rule: Rule) -> dict[str, Any]:
    """What makes a breach a new one (E9a): the due field of the timer, and
    nothing else. The workflow scan keeps it beside the arm time, and a new
    print arms the trigger again, so a changed field never starts runs for the
    records that were already overdue. The pause is not in it on purpose. A
    new pause value only stops breaches, and an arm at that time would drop
    the breach of a record that was overdue in a pause and then leaves it."""
    return {"field": str(rule.field)}


# ── The bell of a timer near its end (E9c-1) ───────────────────────────────
#
# ``gateway/studio/timer_bell.py`` is the one caller, for the needs source
# ``studio_timers`` of the shell bell. It reads, and it never writes. A timer
# joins the bell when its rule names ``warn_before`` and ``person``. The member
# is the address in the person field of a record, so the read filters on the
# viewer. The row rules and the ``hide`` of C8a bind each read, and each check
# fails closed. The DB clock decides the window, never the app clock.

#: The most timers that one bell read reads. Past it the answer is ``capped``.
MAX_BELL_TIMERS = 10
#: The deadline of one bell read, in milliseconds. It is less than the time
#: limit of one needs provider (``needs.PROVIDER_TIMEOUT_S``), so a slow read
#: ends in Postgres before the provider gives up on it.
TIMER_BELL_TIMEOUT_MS = 1_000
_BELL_TIMEOUT_MESSAGE = "The timers that end soon took too long to read."
_UTC_ISO = "'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"'"

#: The objects of the bound org with a timer that names a person, with the
#: package, the name, the label and the rules. One statement, so an org with
#: no such timer costs one statement for each poll of the bell (P2). The order
#: is the order of the timers of the read: package, then object.
_BELL_OBJECTS_SQL = (
    "SELECT o.id::text, o.package_id::text, o.name, o.label, o.constraints "
    "FROM studio_objects o "
    f"WHERE o.organization_id = {_BOUND_ORG} "
    "AND jsonb_path_exists(o.constraints, "
    "'$[*] ? (@.kind == \"timer\" && exists(@.person))') "
    "ORDER BY o.package_id, o.name LIMIT :n"
)

#: The records of one timer that wait on the member ``:me``: a future due
#: value in the hot row, the member in the person field, and no pause value.
_BELL_MINE = (
    f"h.{_OF_ORG} AND h.{_OF_OBJECT} AND h.field_key = CAST(:field AS text) "
    "AND h.v_ts > now() "
    "AND EXISTS (SELECT 1 FROM studio_record_hot pr "
    f"WHERE pr.{_OF_ORG} AND pr.{_OF_OBJECT} AND pr.record_id = h.record_id "
    "AND pr.field_key = CAST(:person AS text) AND pr.v_text = CAST(:me AS text)) "
    "AND (CAST(:pfield AS text) IS NULL OR NOT EXISTS ("
    "SELECT 1 FROM studio_record_hot p "
    f"WHERE p.{_OF_ORG} AND p.record_id = h.record_id "
    "AND p.field_key = CAST(:pfield AS text) "
    "AND p.v_text = ANY(CAST(:pvalues AS text[]))))"
)
_BELL_WARN = "make_interval(secs => CAST(:warn AS double precision))"


def _bell_sql(access: str) -> str:
    """The read of one timer: the records in the window ``(now(), now() +
    warn]``, the oldest due first, then the one record that enters the window
    next. A row of the second part has no id, and its time is that entry time.
    *access* is the row rule of C8a, or empty."""
    return (
        f"(SELECT h.record_id::text, to_char(h.v_ts AT TIME ZONE 'UTC', {_UTC_ISO}), false "
        f"FROM studio_record_hot h WHERE {_BELL_MINE} AND h.v_ts <= now() + {_BELL_WARN}"
        f"{access} ORDER BY h.v_ts, h.record_id LIMIT :n) "
        "UNION ALL "
        f"(SELECT NULL, to_char((h.v_ts - {_BELL_WARN}) AT TIME ZONE 'UTC', {_UTC_ISO}), true "
        f"FROM studio_record_hot h WHERE {_BELL_MINE} AND h.v_ts > now() + {_BELL_WARN}"
        f"{access} ORDER BY h.v_ts, h.record_id LIMIT 1)"
    )


_TIMER_SOON_SQL = _bell_sql("")
_TIMER_SOON_SCOPED_SQL = _bell_sql(f" AND {_q_access('h.record_id')}")


@dataclass(frozen=True)
class TimerSoon:
    """One record whose timer ends soon, for its member. ``due_at`` is the due
    time as ``YYYY-MM-DDTHH:MM:SS.ffffffZ``. ``title`` is the title that the
    viewer may read, or a sentence that names the object only."""

    package_id: str
    object_id: str
    object_name: str
    rule: str
    record_id: str
    due_at: str
    title: str


@dataclass(frozen=True)
class TimersSoon:
    """What one bell read found. ``capped`` says that the read stopped at a
    bound, so more records may wait. ``next_edge`` is the next instant at which
    the clock changes the answer: the earliest due time of a row, or the
    earliest entry time of a record not yet in its window. None when neither."""

    rows: tuple[TimerSoon, ...]
    capped: bool
    next_edge: str | None


_NO_TIMERS = TimersSoon((), False, None)


@runtime_checkable
class InstalledView(Protocol):
    """The installed version of an app, as an install viewer reads it (J2a):
    ``package_host.viewer.InstalledApp``. This module cannot import that
    class, because ``viewer`` imports this module."""

    @property
    def object_names(self) -> frozenset[str]: ...

    def field_keys(self, object_name: str) -> frozenset[str]: ...


#: The answer of a package check for the owner of the package: the owner reads
#: the draft, so every object and every field of it.
OWNER_READ = object()


def _bell_reach(app: Any, name: str, rule: Rule) -> tuple[bool, Collection[str] | None]:
    """``(reads, only_keys)`` of the timer *rule* of object *name* for the
    answer *app* of a package check. The owner reads every key. An install
    viewer reads only an object that the installed version declares, and only
    when that version declares the due field, the person field and the pause
    field. Its title keys are the keys of that version. Any other answer reads
    nothing (fail closed)."""
    if app is OWNER_READ:
        return True, None
    if not isinstance(app, InstalledView) or name not in app.object_names:
        return False, None
    keys = app.field_keys(name)
    needed = {str(rule.field), str(rule.person)}
    if rule.pause is not None:
        needed.add(rule.pause.field)
    return needed <= keys, keys


async def _open_timers(timed: _Timed, app: Any, viewer: Viewer, *, pid: str, oid: str, name: str,
                       rules: Sequence[Rule],
                       ) -> tuple[Scope, list[Rule], Collection[str] | None, frozenset[str]] | None:
    """The one check of the timers *rules* of ONE object for *viewer*, or None when
    no timer gives them a record. The bell (:func:`timers_soon`) and the late read
    (:func:`late_records`, BRAIN-11) both call it, so one rule decides both. It opens
    the object one time, for each number of timers.

    It fails closed on each of these: an *app* that does not read the object or
    a field of the timer (:func:`_bell_reach`), an object whose access changed
    after the install, a scope that reads no record, a hidden due or person
    field, and a rule that no longer fits the fields.

    The answer is the scope for :func:`_scoped`, the timers that stay, the keys that a
    title may use, and the keys that the viewer may not read. A hidden pause field
    closes nothing here, so the bell keeps its answer, and :func:`late_records`
    refuses it."""
    only_keys: Collection[str] | None = None
    kept = []
    for rule in rules:
        reads, keys = _bell_reach(app, name, rule)
        if reads:
            kept.append(rule)
            only_keys = keys  # the keys of the object, so each timer gives the same
    if not kept:
        return None
    try:
        view = await _view(timed, oid, pid, viewer)
    except AccessChanged:
        return None  # SHARE-1a: the read leaves the object out, and the app says why
    if view is None or not view.scope.reads:
        return None
    hidden = view.maybe_hidden()
    kept = [r for r in kept if str(r.field) not in hidden and str(r.person) not in hidden]
    if not kept:
        return None
    fields = await _fields(timed, oid)
    fit = []
    for rule in kept:
        try:
            check_rules_fit([rule], fields, object_name=name)
        except ConstraintError:
            continue
        fit.append(rule)
    return (view.scope, fit, only_keys, hidden) if fit else None


def _timer_binds(oid: str, viewer: Viewer, rule: Rule, limit: int) -> dict[str, Any]:
    """The binds that each read of a timer takes."""
    pause = rule.pause
    return {
        "oid": oid, "field": str(rule.field), "person": str(rule.person),
        "me": viewer.email, "n": limit + 1,
        "pfield": None if pause is None else pause.field,
        "pvalues": [] if pause is None else list(pause.value),
    }


async def timers_soon(db: Any, viewer: Viewer, *, limit: int,
                      package_of: Callable[[str], Awaitable[Any]],
                      viewer_of: Callable[[Any], Viewer] | None = None) -> TimersSoon:
    """The records of the bound org whose timer ends soon and that name
    *viewer* in the person field of the timer, the oldest due first, at most
    *limit* (1 to :data:`MAX_TIMER_READ`). E9c-1.

    One read of the store lists the timers with a ``person`` key. With none,
    the read ends there (P2). It reads at most :data:`MAX_BELL_TIMERS` timers,
    by package, object and rule, and past that it sets ``capped``. Each check
    fails closed.

    * **The package.** The awaitable ``package_of`` answers how *viewer* reads
      a package: :data:`OWNER_READ`, an :class:`InstalledView`, or None. An
      install viewer reads only an object of the installed version, and only
      when that version declares the due, person and pause fields. Its titles
      take only the keys of that version, as the record doors of
      ``routes/studio/invoke.py`` do.
      SHARE-1a: ``viewer_of`` gives the viewer for that answer, with the roles
      of the install. None keeps *viewer*. An object whose access changed
      after the install is left out.
    * **The object.** It counts only when the scope of *viewer* reads a record
      of it, and its due field and its person field are not in
      ``maybe_hidden``. A row-bound scope adds the row rule to the SQL. A
      record in a pause never shows. A timer whose fields no longer fit is
      left out.

    The WHOLE read runs under ONE :func:`_time_limit` of
    :data:`TIMER_BELL_TIMEOUT_MS`: the list, each package check, each timer
    and the titles. A timeout raises ``QueryError`` (``query_timeout``). The
    title comes from :func:`record_titles` with the same viewer. A record with
    no title that the viewer may read is "A record of <object label>". No
    other field value leaves the read."""
    who = _check_viewer(viewer)
    if type(limit) is not int or not 1 <= limit <= MAX_TIMER_READ:
        raise ObjectStoreError(f"limit is 1 to {MAX_TIMER_READ}")
    deadline = _clock() + TIMER_BELL_TIMEOUT_MS / 1000
    found: list[tuple[str, str, str, str, Rule, str, str]] = []
    edges: list[str] = []
    capped = False
    keys_of: dict[tuple[str, str], Collection[str] | None] = {}
    async with _time_limit(db, deadline, _BELL_TIMEOUT_MESSAGE) as timed:
        listed = (await timed.execute(text(_BELL_OBJECTS_SQL),
                                      {"n": MAX_BELL_TIMERS + 1})).all()
        if not listed:
            return _NO_TIMERS
        timers: list[tuple[str, str, str, str, Rule]] = []
        for row in listed:
            label = str(row[3] or "").strip() or str(row[2])
            for rule in stored_rules(_json(row[4])):
                if rule.kind == TIMER and rule.person is not None and rule.warn_before is not None:
                    timers.append((str(row[1]), str(row[2]), str(row[0]), label, rule))
        timers.sort(key=lambda t: (t[0], t[1], t[4].name))
        capped = len(timers) > MAX_BELL_TIMERS
        packages: dict[str, Any] = {}
        viewers: dict[str, Viewer] = {}
        for pid, name, oid, label, rule in timers[:MAX_BELL_TIMERS]:
            if pid not in packages:
                # The check runs on the same session, so the LOCAL timeout of
                # the deadline binds its statements too (decision 9).
                await timed.arm()
                packages[pid] = await package_of(pid)
                viewers[pid] = who if viewer_of is None else _check_viewer(
                    viewer_of(packages[pid]))
            opened = await _open_timers(timed, packages[pid], viewers[pid], pid=pid, oid=oid,
                                        name=name, rules=[rule])
            if opened is None:
                continue
            scope, _rules, only_keys, _hidden = opened
            binds = _timer_binds(oid, viewers[pid], rule, limit)
            binds["warn"] = rule.warn_before
            sql = _scoped(_TIMER_SOON_SQL, _TIMER_SOON_SCOPED_SQL, scope, binds)
            rows = (await timed.execute(text(sql), binds)).all()
            soon = [r for r in rows if not r[2]]
            capped = capped or len(soon) > limit
            for r in rows:
                edges.append(str(r[1]))
            keys_of[(pid, oid)] = only_keys
            for r in soon[:limit]:
                found.append((pid, name, oid, label, rule, str(r[0]), str(r[1])))
        titles = await _bell_titles(db, found, viewers, deadline, keys_of)
    found.sort(key=lambda f: (f[6], f[5]))
    capped = capped or len(found) > limit
    out = tuple(
        TimerSoon(package_id=pid, object_id=oid, object_name=name, rule=rule.name,
                  record_id=rid, due_at=due,
                  title=titles.get((oid, rid)) or f"A record of {label}")
        for pid, name, oid, label, rule, rid, due in found[:limit])
    return TimersSoon(out, capped, min(edges) if edges else None)


async def _bell_titles(db: Any, found: Sequence[tuple[Any, ...]],
                       viewers: Mapping[str, Viewer],
                       deadline: float,
                       keys_of: Mapping[tuple[str, str], Collection[str] | None],
                       ) -> dict[tuple[str, str], str]:
    """The title of each found record, by ``(object id, record id)``, through
    :func:`record_titles` with the viewer of its package, inside what is left of *deadline*. For an
    install viewer, ``keys_of`` holds the keys of the installed version, and
    the title takes no other key. A title that is only the record id counts
    as no title."""
    by_object: dict[tuple[str, str], list[str]] = {}
    for pid, _name, oid, _label, _rule, rid, _due in found:
        by_object.setdefault((pid, oid), []).append(rid)
    out: dict[tuple[str, str], str] = {}
    for (pid, oid), ids in by_object.items():
        try:
            named = await record_titles(db, oid, ids, package_id=pid, viewer=viewers[pid],
                                        only_keys=keys_of.get((pid, oid)),
                                        budget_s=deadline - _clock())
        except AccessChanged:
            continue  # SHARE-1a: a publish between the two reads, so no title
        for rid, title in named.items():
            if title and title != rid:
                out[(oid, rid)] = title
    return out


# ── The late records of a timer (BRAIN-11) ─────────────────────────────────
#
# ``gateway/studio/late_records.py`` is the one caller, for the My Day source
# ``studio_late``. It reads, and it never writes. A timer joins it when its rule
# names ``warn_before``, ``person`` and ``pause``. With no pause, a closed record
# would stay late for all time, so such a timer gives nothing.
#
# The bell and this read never hold one timer together: the bell takes a due
# time after ``now()``, and this read takes one at or before it. Both ask the DB
# clock.
#
# **The order of the walk.** Old closed records grow for all time, and late ones
# do not. So the walk drops the closed records first, and it reads the due fields
# of what is left. All timers of one object with one person field and one pause
# share a walk. The walk starts from the hot rows of the member, so the records
# of other members cost nothing. A member with more than :data:`LATE_FEW` records
# starts from the date limit instead, when at most :data:`LATE_FEW` records of
# the object are due inside it. ``OFFSET 0`` keeps each probe on the primary key,
# as in :func:`_q_access_probe`.

#: The most timers that the first read lists, before any right is known. When it
#: reaches this number, the caller writes a log line.
MAX_TIMER_LIST = 200
#: A record that is due more than this many days ago gives nothing.
LATE_LOOKBACK_DAYS = 90
#: The size at which a walk is large. See the order of the walk above.
LATE_FEW = 1_000
_LATE_TIMEOUT_MESSAGE = "The late records took too long to read."


def _late_walk(oid: str, person: str, dues: str, paused: str, access: str = "") -> str:
    """The late records of the member ``:me``, as the rows ``h`` with
    ``record_id``, ``field_key`` (the due field) and ``v_ts``. Each argument is SQL
    that this module wrote: the object id, the key of the person field, the array
    of the due fields, the test that the hot row ``p`` holds a pause value, and the
    row rule on ``c.record_id``."""
    mine = (f"FROM studio_record_hot pr WHERE pr.{_OF_ORG} AND pr.object_id = {oid} "
            f"AND pr.field_key = {person} AND pr.v_text = CAST(:me AS text)")
    in_time = ("AND d.v_ts > now() - make_interval(days => CAST(:late AS integer)) "
               "AND d.v_ts <= now()")
    window = (f"FROM studio_record_hot d WHERE d.{_OF_ORG} AND d.object_id = {oid} "
              f"AND d.field_key = ANY({dues}) {in_time}")
    return (
        "FROM (SELECT CASE WHEN (SELECT count(*) FROM (SELECT 1 "
        f"{mine} LIMIT {LATE_FEW + 1}) n) <= {LATE_FEW} THEN false "
        f"ELSE (SELECT count(*) FROM (SELECT 1 {window} LIMIT {LATE_FEW + 1}) n) "
        f"<= {LATE_FEW} END AS by_date OFFSET 0) pick "
        f"CROSS JOIN LATERAL (SELECT c.record_id FROM (SELECT pr.record_id {mine} "
        "AND NOT pick.by_date UNION ALL "
        f"SELECT DISTINCT d.record_id {window} AND pick.by_date AND EXISTS (SELECT 1 "
        f"FROM studio_record_hot pr WHERE pr.{_OF_ORG} AND pr.record_id = d.record_id "
        f"AND pr.field_key = {person} AND pr.object_id IS NOT DISTINCT FROM {oid} "
        "AND pr.v_text IS NOT DISTINCT FROM CAST(:me AS text) OFFSET 0)) c "
        "WHERE NOT EXISTS (SELECT 1 FROM studio_record_hot p "
        f"WHERE p.{_OF_ORG} AND p.record_id = c.record_id AND {paused} OFFSET 0) OFFSET 0) c "
        "CROSS JOIN LATERAL (SELECT c.record_id, d.field_key, d.v_ts "
        f"FROM studio_record_hot d WHERE d.{_OF_ORG} AND d.record_id = c.record_id "
        f"AND d.field_key = ANY({dues}) AND d.object_id IS NOT DISTINCT FROM {oid} "
        f"{in_time} OFFSET 0) h{access}"
    )


#: The timers of the bound org that hold a late record of the member, in one
#: statement for all apps. It answers the timers only, and it is no proof that
#: the member may see a record: :func:`late_records` decides that.
_LATE_TIMERS_SQL = (
    "WITH t AS MATERIALIZED (SELECT o.id AS oid, o.package_id, o.name, r.rule ->> 'name' AS rule, "
    "r.rule ->> 'field' AS due_key, r.rule ->> 'person' AS person, "
    "r.rule #>> '{pause,field}' AS pfield, r.rule #> '{pause,in}' AS pin "
    "FROM studio_objects o "
    "CROSS JOIN LATERAL jsonb_array_elements(CASE jsonb_typeof(o.constraints) "
    "WHEN 'array' THEN o.constraints ELSE CAST('[]' AS jsonb) END) AS r(rule) "
    f"WHERE o.organization_id = {_BOUND_ORG} "
    "AND r.rule ->> 'kind' = 'timer' AND jsonb_typeof(r.rule -> 'person') = 'string' "
    "AND jsonb_typeof(r.rule #> '{pause,in}') = 'array'), "
    # MATERIALIZED: a join that reads the walk again for each timer costs it again.
    "found AS MATERIALIZED (SELECT g.oid, g.person, g.pfield, g.pin, late.field_key, late.due "
    "FROM (SELECT oid, person, pfield, pin, array_agg(DISTINCT due_key) AS dues FROM t GROUP BY oid, person, pfield, pin) g "
    "CROSS JOIN LATERAL (SELECT h.field_key, min(h.v_ts) AS due "
    + _late_walk("g.oid", "g.person", "g.dues",
                 "p.field_key = g.pfield AND g.pin @> to_jsonb(p.v_text)")
    + " GROUP BY h.field_key) late) "
    "SELECT t.oid::text, t.package_id::text, t.name, t.rule FROM found f "
    "JOIN t ON t.oid = f.oid AND t.person = f.person AND t.pfield = f.pfield AND t.pin = f.pin "
    "AND t.due_key = f.field_key "
    "ORDER BY f.due, t.package_id, t.name, t.rule LIMIT :n"
)


def _late_sql(access: str) -> str:
    """The late records of the timers of one object with one person field and one
    pause, the oldest due first. A record with two late timers is one row, with its
    oldest due time. *access* is the row rule of C8a, or empty."""
    walk = _late_walk("CAST(:oid AS uuid)", "CAST(:person AS text)",
                      "CAST(:dues AS text[])",
                      "p.field_key = CAST(:pfield AS text) "
                      "AND p.v_text = ANY(CAST(:pvalues AS text[]))", access)
    return (f"SELECT h.record_id::text, to_char(min(h.v_ts) AT TIME ZONE 'UTC', {_UTC_ISO}) "
            f"{walk} GROUP BY h.record_id ORDER BY min(h.v_ts), h.record_id LIMIT :n")


_LATE_RECORDS_SQL = _late_sql("")
_LATE_RECORDS_SCOPED_SQL = _late_sql(f" WHERE {_q_access_probe('c.record_id')}")


#: Postgres guesses a high cost for the lateral walks, and it then compiles the
#: plan for 0.3 to 0.6 s. The walk itself takes about 1 ms. So ``jit`` is off for
#: the one statement, and it comes back at once. ⚠️ No bind of these statements may
#: need a type that asyncpg looks up (``package_host/store._AUDIENCE_PLAN_SQL``): a
#: look-up inside this window leaves ``jit`` off on the pooled connection.
_LATE_PLAN_SQL = "SET LOCAL jit = off"
_LATE_PLAN_END_SQL = "SET LOCAL jit TO DEFAULT"


async def _late_rows(timed: _Timed, sql: str, binds: dict[str, Any]) -> Sequence[Any]:
    """The rows of one late statement, with no compile. An error rolls the
    SAVEPOINT of :func:`_time_limit` back, and the setting with it."""
    await timed.execute(text(_LATE_PLAN_SQL), {})
    rows = (await timed.execute(text(sql), binds)).all()
    await timed.execute(text(_LATE_PLAN_END_SQL), {})
    return rows


@dataclass(frozen=True)
class LateTimer:
    """A timer that holds a late record of the member, by the rules of the
    newest publish. Ids and names only, and no value of a record."""

    object_id: str
    package_id: str
    object_name: str
    rule: str


@dataclass(frozen=True)
class LateRecord:
    """One late record. ``due_at`` is ``YYYY-MM-DDTHH:MM:SS.ffffffZ``."""

    record_id: str
    due_at: str


def _late_limit(limit: Any, most: int) -> int:
    if type(limit) is not int or not 1 <= limit <= most:
        raise ObjectStoreError(f"limit is 1 to {most}")
    return limit


async def late_timers(db: Any, viewer: Viewer, *, limit: int = MAX_TIMER_LIST,
                      budget_s: float) -> tuple[tuple[LateTimer, ...], bool]:
    """BRAIN-11. The timers of the bound org that hold a late record of *viewer*,
    the oldest due first, and whether the read stopped at *limit*. One statement
    for all apps, under *budget_s* seconds (:func:`_time_limit`).

    ⚠️ It checks no app and no right. Its answer never reaches a member. The
    caller passes each timer to :func:`late_records` after its own check of the
    app."""
    who, size = _check_viewer(viewer), _late_limit(limit, MAX_TIMER_LIST)
    deadline = _clock() + max(0.0, float(budget_s))
    async with _time_limit(db, deadline, _LATE_TIMEOUT_MESSAGE) as timed:
        rows = await _late_rows(timed, _LATE_TIMERS_SQL, {
            "me": who.email, "late": LATE_LOOKBACK_DAYS, "n": size + 1})
    return tuple(LateTimer(str(r[0]), str(r[1]), str(r[2]), str(r[3]))
                 for r in rows[:size]), len(rows) > size


async def late_records(db: Any, viewer: Viewer, timer: LateTimer, rules: Sequence[Rule], *,
                       app: InstalledView, limit: int, budget_s: float,
                       ) -> tuple[tuple[LateRecord, ...], bool] | None:
    """BRAIN-11. The late records of the timers *rules* of ONE object that *viewer*
    may see, the oldest due first, at most *limit*, and whether more wait. *timer*
    names the object. None says that *viewer* may read no timer of them, and then
    no record was read.

    *app* is the version that runs for the member: the published version for the
    owner, and the installed version for a viewer. *rules* are the timers of THAT
    version. Each right comes from :func:`_open_timers`, as for the bell, and the
    row rule goes into the SQL. A rule with no person, no warn time or no pause
    gives nothing. A pause field that the viewer may not read gives nothing too,
    because the card would tell that the record is not in a pause.

    Timers with one person field and one pause share a walk, as in the first read
    (task 6860). The statements run under *budget_s* seconds, and a timeout raises
    ``QueryError`` (``query_timeout``)."""
    who, size = _check_viewer(viewer), _late_limit(limit, MAX_TIMER_READ)
    asked = [r for r in rules if r.kind == TIMER and r.person is not None
             and r.warn_before is not None and r.pause is not None]
    oid, pid = _uuid(timer.object_id, "object_id"), _uuid(timer.package_id, "package_id")
    deadline = _clock() + max(0.0, float(budget_s))
    found: dict[str, str] = {}
    async with _time_limit(db, deadline, _LATE_TIMEOUT_MESSAGE) as timed:
        opened = await _open_timers(timed, app, who, pid=pid, oid=oid, name=timer.object_name,
                                    rules=asked)
        if opened is None:
            return None
        scope, open_rules, _keys, hidden = opened
        walks: dict[tuple[str, str, frozenset[str]], list[Rule]] = {}
        for rule in open_rules:
            if rule.pause is not None and rule.pause.field not in hidden:
                walks.setdefault((str(rule.person), rule.pause.field,
                                  frozenset(rule.pause.value)), []).append(rule)
        if not walks:
            return None
        for walk in walks.values():
            binds = _timer_binds(oid, who, walk[0], size)
            del binds["field"]
            binds |= {"dues": sorted({str(r.field) for r in walk}), "late": LATE_LOOKBACK_DAYS}
            sql = _scoped(_LATE_RECORDS_SQL, _LATE_RECORDS_SCOPED_SQL, scope, binds)
            for rid, due in await _late_rows(timed, sql, binds):
                found[str(rid)] = min(str(due), found.get(str(rid), str(due)))
    # One text form of UTC, so the order of the texts is the order of the times. A walk
    # that stops gives one row more than *size*, so the count below knows of it.
    oldest = sorted(found.items(), key=lambda f: (f[1], f[0]))
    return tuple(LateRecord(rid, due) for rid, due in oldest[:size]), len(oldest) > size


# --- the lookup tables (C19) ------------------------------------------------
#
# A lookup table is a plain object of the same package (a rate card, a price
# list, a material master). It needs no new table. A rule of kind `lookup` on
# another object reads ONE row of it by its keys, inside the write of the
# record: after `validate_record`, before `run_formulas`. So a formula reads the
# target as a plain field, and `mark.after` and the hot rows hold it.
#
# * The org is the bound session only. Each statement names the bound org, the
#   source object and the package (`_q_filtered` adds `_IN_PACKAGE`).
# * The source object needs no row lock. The org lock of the batch holds every
#   record write and every registry change of the org out, so the rows and the
#   fields of the source cannot change during the batch. A row that an earlier
#   write of the same batch made or changed is read as it is now.
# * The keys read hot rows (`build_lookup`, under the f-string fence). A field
#   that the lookup finds its row by must stay hot. A source that no longer
#   fits refuses the write with `declaration` (it fails closed).
# * No row is `lookup_missing`, never a zero. Two rows on one date is
#   `lookup_ambiguous`. A key of the record with no value clears the target.
# * All lookups of a batch share one deadline (`query_timeout`) and at most
#   `MAX_LOOKUP_STATEMENTS` statements (`LookupBudgetExceeded`).
# * The batch keeps the rows of each read, by its SQL and its binds. A second
#   read with the same keys uses those rows and runs no statement. A write to a
#   source object drops the kept rows of that source (`_Lookups.forget`), so a
#   row that an earlier write of the batch made or changed is still read.


@dataclass
class _Lookups:
    """The lookup state of one batch: each source by name, as its object id,
    fields and rules, the one deadline, the count of the statements, and the rows of
    each read, by the source object id and then by the read."""

    sources: dict[str, tuple[str, list[FieldSpec], tuple[Rule, ...]]] = dc_field(
        default_factory=dict)
    deadline: float | None = None
    statements: int = 0
    rows: dict[str, dict[str, list[tuple[Any, Any]]]] = dc_field(default_factory=dict)

    def forget(self, object_id: str) -> None:
        """Drop the kept rows of the source *object_id*. A write to a record
        of that object calls it after its statement."""
        self.rows.pop(object_id, None)


def _read_key(sql: str, params: Mapping[str, Any]) -> str:
    """The key of one read in the batch: its SQL and its binds. ``repr`` keeps
    the type of each value, so ``1`` and ``"1"`` are two keys."""
    return repr((sql, sorted(params.items())))


_LOOKUP_PROBE = '[{"kind": "lookup"}]'


async def _package_lookups(db: Any, pid: str) -> list[tuple[str, Rule]]:
    """Each lookup rule of the package *pid*, as ``(object name, rule)``. The
    org lock is held. A stored lookup that this code cannot read is MALFORMED,
    and it refuses each write of its own object (``check_kind_known``)."""
    rows = (await db.execute(text(_ROLLUP_OBJECTS_SQL), {
        "pid": pid, "probe": _LOOKUP_PROBE})).all()
    return [(str(found[1]), rule) for found in rows
            for rule in stored_rules(_json(found[2])) if rule.kind == LOOKUP]


async def _check_no_lookup_reads(db: Any, row: Any, key: str) -> None:
    """A field of a source that a lookup of the package finds its row by stays
    hot: the lookup reads its hot rows. *row* is the locked object row."""
    for owner, rule in await _package_lookups(db, str(row[1])):
        if rule.source == str(row[2]) and key in lookup_source_keys(rule):
            raise ObjectStoreError(
                f"Field `{key}` must stay hot, because rule `{rule.name}` of object "
                f"`{owner}` reads it. Remove the rule first.")


def _lookup_key(rule: Rule) -> str:
    """What makes a stored lookup value stale: the target, the source, the read
    field, the keys and the dates. The name and the message do not."""
    stored = rule.stored()
    kept = {k: stored.get(k) for k in (
        "target", "source", "field", "match", "as_of", "valid_from")}
    return json.dumps(kept, sort_keys=True, ensure_ascii=False)


def build_lookup(rule: Rule, conditions: Sequence[Condition], *, object_id: str,
                 package_id: str) -> tuple[str, dict[str, Any]]:
    """The read of the row of the lookup *rule*: its SQL and its binds. Pure.

    *conditions* are the keys of the record on the SOURCE *object_id*, from
    ``studio_rules.lookup_filter`` through the grammar of C2a. So the candidates
    are hot rows, and each key and each value is a bind. Each row holds the data
    of one record of the source and its ``valid_from`` (or NULL). With
    ``valid_from`` the latest date comes first. At most two rows come back, so
    the store can see a tie.
    """
    params: dict[str, Any] = {"oid": object_id, "pid": package_id}
    ids = _q_filtered(conditions, params, "c.id AS id")
    if rule.valid_from is None:
        return (f"SELECT r.data, CAST(NULL AS timestamptz) FROM ({ids}) g "
                f"{_q_lookup('g.id')} ORDER BY r.id LIMIT 2"), params
    params["vk"] = rule.valid_from
    return (f"SELECT r.data, s.v_ts FROM ({ids}) g "
            "CROSS JOIN LATERAL (SELECT s.v_ts FROM studio_record_hot s "
            f"WHERE s.{_OF_ORG} AND s.{_OF_OBJECT} AND s.field_key = CAST(:vk AS text) "
            "AND s.record_id = g.id OFFSET 0) s "
            f"{_q_lookup('g.id')} ORDER BY s.v_ts DESC, r.id LIMIT 2"), params


async def _lookup_source(db: Any, batch: _Batch, rule: Rule,
                         held: _Held) -> tuple[str, list[FieldSpec]]:
    """The source object of *rule*, read once for each batch, and checked
    against the rule again. A source that is gone, or that no longer fits,
    refuses the write with ``declaration``."""
    name = str(rule.source)
    found = batch.lookups.sources.get(name)
    if found is None:
        row = (await db.execute(text(_OBJECT_BY_NAME_SQL), {"pid": batch.pid, "name": name})).first()
        found = ("", [], ()) if row is None else (
            str(row[0]), await _fields(db, str(row[0])), stored_rules(_json(row[7])))
        batch.lookups.sources[name] = found
    oid, fields, rules = found
    try:
        if not oid:
            raise ConstraintError(rule.name, f"Rule `{rule.name}`: `{name}` is not an object "
                                  "of this package.")
        # The rules of the source too: a field that a roll-up or a lookup of the
        # source fills fails closed, also when the source changed after this rule.
        check_lookups([rule], held.fields, held.name,
                      {name: RollupSource(name, tuple(fields), tuple(rules))})
    except ConstraintError as exc:
        raise LookupRefused(rule.name, held.name, "declaration",
                            f"Object `{held.name}`: {exc.message}", field=str(rule.target)) from None
    return oid, fields


async def _read_lookup(db: Any, batch: _Batch, rule: Rule, held: _Held,
                       inputs: Mapping[str, Any], target: FieldSpec) -> Any:
    """The value of the target from the one row of the source."""
    oid, fields = await _lookup_source(db, batch, rule, held)
    state = batch.lookups
    try:
        conditions = parse_query(fields, lookup_filter(rule, inputs)).conditions
    except QueryError:
        # A value that a key of the source cannot hold matches no row.
        raise lookup_missing(rule, held.name) from None
    sql, params = build_lookup(rule, conditions, object_id=oid, package_id=batch.pid)
    kept = state.rows.setdefault(oid, {})
    key = _read_key(sql, params)
    found = kept.get(key)
    if found is None:
        state.statements += 1
        if state.statements > MAX_LOOKUP_STATEMENTS:
            raise LookupBudgetExceeded(f"A batch runs at most {MAX_LOOKUP_STATEMENTS} lookups.")
        if state.deadline is None:
            state.deadline = _deadline()
        async with _time_limit(db, state.deadline, _RULE_TIMEOUT_MESSAGE) as timed:
            rows = (await timed.execute(text(sql), params)).all()
        found = [(dict(_json(r[0])), r[1]) for r in rows]
        kept[key] = found
    return lookup_result(rule, held.name, target, [(dict(d), v) for d, v in found])


async def _fill_lookups(db: Any, batch: _Batch, held: _Held, before: Mapping[str, Any] | None,
                        clean: dict[str, Any]) -> dict[str, Any]:
    """The checked record *clean* with each lookup target filled (C19). *before*
    is the record before this write, or None for a create. A lookup whose
    inputs did not change keeps its stored value. Raises ``LookupRefused``."""
    rules = [r for r in held.rules if r.kind == LOOKUP]
    if not rules:
        return clean
    out = dict(clean)
    by_key = {f.key: f for f in held.fields}
    for rule in rules:
        key = str(rule.target)
        if not lookup_stale(rule, before, out):
            continue
        inputs = lookup_inputs(rule, out)
        target = by_key.get(key)
        if target is None:
            raise LookupRefused(rule.name, held.name, "declaration",
                                f"Object `{held.name}`: `{key}` is not a field of this object.",
                                field=key)
        if inputs is None:
            out.pop(key, None)
            continue
        out[key] = await _read_lookup(db, batch, rule, held, inputs, target)
    return {f.key: out[f.key] for f in held.fields if f.key in out}


# ── STU-MCP S3a: the copy of the data into a backup (ai_studio.md §6.9) ─────

#: Each kind of row of a backup, and its statement. The copy stays in Postgres.
#: The hot rows are not copied, because the store computes them from the data.
#: ``to_jsonb`` keeps each column with its exact value, the ids and the times.
_COPY_OBJECTS_SQL = (
    "INSERT INTO studio_backup_rows (backup_id, kind, object_id, row_key, body) "
    "SELECT CAST(:bid AS uuid), 'object', o.id, o.id::text, to_jsonb(o) - 'organization_id' "
    f"FROM studio_objects o WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.package_id = CAST(:pid AS uuid)"
)


def _copy_child_sql(kind: str, table: str, key: str) -> str:
    """The copy of *table*, a child of ``studio_objects``. Each argument is a
    constant of :data:`_COPY_CHILDREN`, and never a value of a request."""
    return (
        "INSERT INTO studio_backup_rows (backup_id, kind, object_id, row_key, body) "
        f"SELECT CAST(:bid AS uuid), '{kind}', t.object_id, {key}, "
        "to_jsonb(t) - 'organization_id' "
        f"FROM {table} t JOIN studio_objects o ON o.organization_id = t.organization_id "
        f"AND o.id = t.object_id WHERE t.organization_id = {_BOUND_ORG} "
        "AND o.package_id = CAST(:pid AS uuid)"
    )


_COPY_CHILDREN = (
    ("field", _copy_child_sql("field", "studio_object_fields", "t.key")),
    ("counter", _copy_child_sql("counter", "studio_object_counters",
                                "t.field_key || '|' || t.period")),
    ("record", _copy_child_sql("record", "studio_records", "t.id::text")),
    ("history", _copy_child_sql("history", "studio_record_changes", "t.id::text")),
)

#: The stored bytes of the records and the history of one app.
_DATA_BYTES_SQL = (
    "SELECT coalesce((SELECT sum(pg_column_size(r.data)) FROM studio_records r "
    "JOIN studio_objects o ON o.organization_id = r.organization_id AND o.id = r.object_id "
    f"WHERE r.organization_id = {_BOUND_ORG} AND o.package_id = CAST(:pid AS uuid)), 0) "
    "+ coalesce((SELECT sum(pg_column_size(c.changes)) FROM studio_record_changes c "
    "JOIN studio_objects o ON o.organization_id = c.organization_id AND o.id = c.object_id "
    f"WHERE c.organization_id = {_BOUND_ORG} AND o.package_id = CAST(:pid AS uuid)), 0)"
)

_MARK_SQL = (
    "SELECT o.id::text, "
    "(SELECT count(*) FROM studio_records r "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.object_id = o.id), "
    "(SELECT coalesce(max(c.id), 0) FROM studio_record_changes c "
    f"WHERE c.organization_id = {_BOUND_ORG} AND c.object_id = o.id) "
    f"FROM studio_objects o WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.package_id = CAST(:pid AS uuid) ORDER BY o.id"
)


async def data_bytes(db: Any, package_id: str) -> int:
    """The stored bytes of the records and the history of the package
    *package_id*, for the size limit of a backup (STU-MCP S3a)."""
    pid = _uuid(package_id, "package_id")
    return int((await db.execute(text(_DATA_BYTES_SQL), {"pid": pid})).scalar_one())


async def copy_to_backup(db: Any, package_id: str, backup_id: str) -> dict[str, int]:
    """Copy each object, field, counter, record and history row of the package
    *package_id* into the backup *backup_id*, and answer the rows of each kind.

    The caller opened a REPEATABLE READ transaction, so the five statements
    read ONE state of the data. The copy takes no org lock and stops no write.
    It never reads a value into this process. Fence:
    ``tests/unit/test_studio_data_backup_r8.py``."""
    binds = {"pid": _uuid(package_id, "package_id"), "bid": _uuid(backup_id, "backup_id")}
    made = {"object": int((await db.execute(text(_COPY_OBJECTS_SQL), binds)).rowcount or 0)}
    for kind, sql in _COPY_CHILDREN:
        made[kind] = int((await db.execute(text(sql), binds)).rowcount or 0)
    return made


async def data_mark(db: Any, package_id: str, live_version: int | None) -> str:
    """The mark of the data of the package *package_id* now (STU-MCP S3a): a
    hash of *live_version*, and of the id, the record count and the newest
    history id of each object. Each record write makes a history row, so any
    later write gives another mark. A read changes nothing."""
    pid = _uuid(package_id, "package_id")
    rows = (await db.execute(text(_MARK_SQL), {"pid": pid})).all()
    state = [live_version, [[str(o), int(n), int(h)] for o, n, h in rows]]
    return hashlib.sha256(json.dumps(state, separators=(",", ":")).encode()).hexdigest()


# ── STU-MCP S3b: the writer of a migration (ai_studio.md §6.9) ──────────────
#
# ``data_migrate.py`` owns the job, its locks and its checks of the backup. This
# part holds each statement that it runs on a live table of the records:
#
#   1. :func:`lift_records` takes the records of the app out. The caller holds
#      them in memory, and the backup holds them too.
#   2. :func:`reshape` removes the fields and the tables that go, and it changes a
#      changed field in place. Then the caller runs :func:`sync_objects`.
#   3. :func:`put_records` writes each record back with its id, author and times.
#
# All of it runs in ONE transaction, so no member sees a step of it.

#: The rows of one bulk statement.
MOVE_PAGE = 500
#: The most problems that a refusal names.
MAX_MOVE_PROBLEMS = 50

_LIFT_SQL = (
    f"DELETE FROM studio_records WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid)"
)
_REMOVE_FIELD_SQL = (
    f"DELETE FROM studio_object_fields WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid) AND key = :key"
)
_REMOVE_COUNTERS_SQL = (
    f"DELETE FROM studio_object_counters WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid) AND field_key = :key"
)
_CHANGE_FIELD_SQL = (
    "UPDATE studio_object_fields SET type = :type, spec = CAST(:spec AS jsonb), hot = :hot "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) AND key = :key"
)
_ORDER_FIELDS_SQL = (
    "UPDATE studio_object_fields f SET position = k.n - 1 "
    "FROM unnest(CAST(:keys AS text[])) WITH ORDINALITY AS k(key, n) "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.object_id = CAST(:oid AS uuid) "
    "AND f.key = k.key AND f.position <> k.n - 1"
)
_PUT_RECORDS_SQL = (
    "INSERT INTO studio_records "
    "(object_id, id, data, created_by, updated_by, created_at, updated_at) "
    "SELECT CAST(:oid AS uuid), r.id, r.data, r.created_by, r.updated_by, "
    "coalesce(r.created_at, now()), coalesce(r.updated_at, now()) "
    "FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(id uuid, data jsonb, created_by text, "
    "updated_by text, created_at timestamptz, updated_at timestamptz)"
)
_PUT_HOT_SQL = (
    "INSERT INTO studio_record_hot (object_id, record_id, field_key, v_text, v_num, v_ts, v_bool) "
    "SELECT CAST(:oid AS uuid), x.r, x.k, x.t, x.n, x.ts, x.b "
    "FROM jsonb_to_recordset(CAST(:rows AS jsonb)) "
    "AS x(r uuid, k text, t text, n numeric, ts timestamptz, b boolean)"
)
_PUT_CHANGES_SQL = (
    "INSERT INTO studio_record_changes "
    "(object_id, record_id, op, actor, via_kind, via_id, changes) "
    "SELECT x.oid, x.rid, x.op, :actor, :via_kind, :via_id, x.changes "
    "FROM ROWS FROM (jsonb_to_recordset(CAST(:rows AS jsonb)) "
    "AS (oid uuid, rid uuid, op text, changes jsonb)) "
    "WITH ORDINALITY AS x(oid, rid, op, changes, n) ORDER BY x.n"
)


@dataclass
class Moved:
    """One record of a migration. ``before`` is its data in this same table
    before the migration, or None for a new record and for one that moved here.
    ``data`` is what it holds now, and :func:`put_records` fills the computed
    values. The three times and authors are None for a new record. ``staged``
    is True when the agent sent it. ``fixed`` marks a record of an append-only
    table: it stays in place, and only the relations are checked."""

    table: str
    id: str
    data: dict[str, Any]
    before: dict[str, Any] | None = None
    staged: bool = False
    fixed: bool = False
    created_by: str | None = None
    updated_by: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class MoveRefused(ObjectStoreError):
    """Records that do not fit the new shape. The caller must roll back. Each
    problem holds ``object``, ``id``, ``field`` and ``message``, and no value."""

    def __init__(self, problems: Sequence[Mapping[str, Any]], count: int) -> None:
        super().__init__("Some records do not fit the new shape.")
        self.problems = [dict(p) for p in problems[:MAX_MOVE_PROBLEMS]]
        self.count = count


class _Problems:
    def __init__(self) -> None:
        self.found: list[dict[str, Any]] = []
        self.count = 0

    def add(self, rec: Moved, field: str | None, message: str) -> None:
        self.count += 1
        if len(self.found) < MAX_MOVE_PROBLEMS:
            self.found.append({"object": rec.table, "id": rec.id, "field": field,
                               "message": message})

    def check(self) -> None:
        if self.count:
            raise MoveRefused(self.found, self.count)


async def lift_records(db: Any, package_id: str) -> None:
    """Take each record of the package *package_id* out of the live tables, with
    its hot rows and its file rows (by cascade). The records of an append-only
    table stay. ⚠️ The caller holds the ``apps`` row and the org lock, and it
    holds each record from a backup whose mark equals the data of now."""
    for o in await list_objects(db, package_id):
        if not o.append_only:
            await db.execute(text(_LIFT_SQL), {"oid": o.id})


async def reshape(db: Any, package_id: str, objects: Sequence[Any]) -> None:
    """Remove each field and table that *objects* does not hold, and change each
    changed field in place, so that the sync that follows finds no difference
    that it refuses. A changed field keeps its place and its stored level, and a
    higher declared level is for the sync. The caller lifted the records first.
    An append-only table is not touched, so the sync refuses its change."""
    by_name = {e.get("name"): e for e in objects if isinstance(e, Mapping)}
    for o in await list_objects(db, package_id):
        if o.append_only:
            continue
        entry = by_name.get(o.name)
        if entry is None:
            await drop_object(db, o.id)
            continue
        wanted = {f.key: f for f in manifest_object(entry, o)[0]}
        for cur in o.fields:
            spec = wanted.get(cur.key)
            binds = {"oid": o.id, "key": cur.key}
            if spec is None:
                await db.execute(text(_REMOVE_FIELD_SQL), binds)
                await db.execute(text(_REMOVE_COUNTERS_SQL), binds)
            elif _changed_attrs(cur, spec):
                if cur.type == "autonumber" and spec.type != "autonumber":
                    await db.execute(text(_REMOVE_COUNTERS_SQL), binds)
                kept = replace(spec, sensitivity=cur.level if cur.level != NORMAL else None)
                await db.execute(text(_CHANGE_FIELD_SQL), {
                    **binds, "type": spec.type, "hot": cur.hot and spec.hot,
                    "spec": json.dumps(kept.stored_spec(), ensure_ascii=False)})


async def order_fields(db: Any, package_id: str, objects: Sequence[Any]) -> None:
    """Bring the fields of each table to the order of the manifest. The sync adds
    a new field at the end, so its place would count the fields that went."""
    ids = {o.name: o.id for o in await list_objects(db, package_id)}
    for e in objects:
        await db.execute(text(_ORDER_FIELDS_SQL), {
            "oid": ids[e["name"]], "keys": [f["key"] for f in e.get("fields") or []]})


def _move_order(batch: _Batch) -> list[str]:
    """The object ids, each after the tables that its roll-ups and lookups read.
    Two tables that read each other raise :class:`ObjectStoreError`."""
    out: list[str] = []
    open_: set[str] = set()

    def visit(oid: str) -> None:
        if oid in out:
            return
        if oid in open_:
            raise ObjectStoreError(
                f"`{batch.objects[oid].name}` and another table compute values from each other, "
                "so a migration cannot fill them.")
        open_.add(oid)
        for rule in batch.objects[oid].rules:
            source = batch.names.get(str(rule.source)) if rule.kind in (ROLLUP, LOOKUP) else None
            if source is not None and source != oid:
                visit(source)
        out.append(oid)

    for oid in sorted(batch.objects):
        visit(oid)
    return out


async def _move_batch(db: Any, who: str, pid: str, viewer: Viewer,
                      via: tuple[str, str] | None) -> _Batch:
    """The state of a batch with each object of the package, as step 2 of a
    record write builds it. The org lock is held, so no row lock is needed."""
    batch = _Batch(who, pid, (), viewer, via)
    batch.owner = True
    for o in await list_objects(db, pid):
        levels = {f.key: f.level for f in o.fields if f.level != NORMAL}
        scope = scope_for(o.access, viewer, owner=True, rules=o.constraints, name=o.name,
                          sensitive=levels)
        fields = list(o.fields)
        batch.names[o.name] = o.id
        batch.objects[o.id] = _Held(o.name, fields, o.constraints,
                                    plan_formulas(o.constraints, o.name, fields), scope,
                                    append_only=o.append_only, writer=o.writer)
    return batch


async def _roll_up(db: Any, batch: _Batch, held: _Held, rec: Moved, data: dict[str, Any],
                   mine: Mapping[tuple[str, str], list[str]],
                   by_id: Mapping[str, Moved]) -> None:
    """Fill each roll-up of one parent record in *data*. Its children are in place."""
    assert held.plan is not None
    for rule, target in held.plan.rollups:
        source = batch.names[str(rule.source)]
        sql, params = build_rollup(
            rule, batch.objects[source].fields, object_id=source, package_id=batch.pid,
            parent_id=rec.id, mine=mine.get((rule.name, rec.id), ()))
        row = (await db.execute(text(sql), params)).one()
        if rule.currency is not None:
            for rid in row[1] or ():
                check_rollup_currency(rule, held.name, by_id[str(rid)].data)
        value = rollup_result(rule, held.name, target, row[0])
        if value is None:
            data.pop(target.key, None)
        else:
            data[target.key] = value


async def _compute(db: Any, batch: _Batch, oid: str, rec: Moved, kept: Collection[str],
                   mine: Mapping[tuple[str, str], list[str]],
                   by_id: Mapping[str, Moved], hidden: Collection[str],
                   pinned: Collection[str]) -> dict[str, Any]:
    """The whole checked record *rec*, with each value that the store fills. *kept*
    holds the lookups that did not change, so their stored value may stay.
    *hidden* holds the sensitive keys, also the ones that a rule makes so, and
    *pinned* is :attr:`MoveGuard.pinned` of the table."""
    held = batch.objects[oid]
    plan = held.plan
    computed = {str(r.target) for r in held.rules if r.kind in (FORMULA, ROLLUP)}
    looked = {str(r.target) for r in held.rules if r.kind == LOOKUP}
    data = {k: v for k, v in rec.data.items()
            if k not in computed and (k not in looked or k in kept)}
    if rec.before is None:
        numbers = autonumber_fields(held.fields)
        if numbers:
            data = await _fill_autonumbers(
                db, batch, oid, held,
                {k: v for k, v in data.items() if k not in {f.key for f in numbers}})
        fills = filled_fields(held.fields)
        if fills:
            data = await _fill_notes(db, batch, held, data)
    if rec.staged:
        data = start_states(held.rules, data, rec.before, {*hidden, *pinned})
    data = dict(with_rollup_zero(plan, data))
    checked = validate_record(held.fields if plan is None else list(plan.plain), data)
    before = rec.before if kept and rec.before is not None else None
    if rec.staged:
        checked = one_of_each_file(held.fields, checked, rec.before)
        check_file_counts(held.fields, checked, rec.before)
    checked = await _fill_lookups(db, batch, held, before, checked)
    if plan is not None and plan.rollups:
        await _roll_up(db, batch, held, rec, checked, mine, by_id)
    clean = run_formulas(plan, held.name, checked)
    if hidden and rec.before is not None:
        # The import cannot count the values that the store fills, and a new lookup
        # can fill a record that no import sent.
        check_move_size(held.fields, hidden,
                        {k: v for k, v in clean.items() if k not in hidden}, rec.before)
    record_json(clean)
    return clean


async def _put_page(db: Any, batch: _Batch, oid: str, page: Sequence[Moved]) -> None:
    held = batch.objects[oid]
    rows = [{"id": r.id, "data": r.data, "created_by": r.created_by or batch.who,
             "updated_by": r.updated_by or batch.who, "created_at": r.created_at,
             "updated_at": r.updated_at} for r in page]
    await db.execute(text(_PUT_RECORDS_SQL), {
        "oid": oid, "rows": json.dumps(rows, ensure_ascii=False, allow_nan=False)})
    hot = [{"r": r.id, **row} for r in page for f in held.fields
           if (row := hot_value(f, r.data.get(f.key))) is not None]
    if hot:
        await db.execute(text(_PUT_HOT_SQL), {
            "oid": oid, "rows": json.dumps(hot, ensure_ascii=False, allow_nan=False)})


def _check_links(batch: _Batch, records: Sequence[Moved], gone: Mapping[str, Collection[str]],
                 problems: _Problems) -> None:
    """Each relation inside the app. No record may name one that this migration
    takes out of the table, and a staged record names one that is there. An old
    link to nothing in a record that the agent did not send stays as it is."""
    here: dict[str, set[str]] = {}
    for rec in records:
        here.setdefault(rec.table, set()).add(rec.id)
    links = {h.name: [f for f in h.fields if f.type == "relation" and f.to in batch.names
                      and f.lines is None] for h in batch.objects.values()}
    for rec in records:
        for f in links.get(rec.table, ()):
            old = set(_relation_ids(f, (rec.before or {}).get(f.key)))
            for raw in _relation_ids(f, rec.data.get(f.key)):
                rid = relation_key(raw)
                if rid in here.get(str(f.to), ()):
                    continue
                if rid in gone.get(str(f.to), ()):
                    problems.add(rec, f.key, f"Field `{f.key}` names the record {rid} of "
                                 f"`{f.to}`, and this migration takes that record away.")
                elif rec.staged and raw not in old:
                    problems.add(rec, f.key, f"Field `{f.key}` names no record of `{f.to}`.")


async def _check_move_rules(db: Any, batch: _Batch, records: Sequence[Moved],
                            removed: Mapping[str, Mapping[str, Any]],
                            old_rules: Mapping[str, Collection[str]], problems: _Problems,
                            deadline: float) -> None:
    """The constraints. A rule reads each staged record, each one that goes, and each
    other one where a key that it reads changed. So a field that goes checks no
    old data. A rule that is new or changed reads each record. A floor of 0 reads
    only a group whose sum goes down, as a record write does. A ``state_machine``
    reads none, because a migration is no move of the record."""
    async with _time_limit(db, deadline, _RULE_TIMEOUT_MESSAGE) as timed:
        for oid, held in batch.objects.items():
            mine = [r for r in records if r.table == held.name and not r.fixed]
            gone = [(Moved(held.name, rid, {}), old, None)
                    for rid, old in removed.get(held.name, {}).items()]
            for rule in held.rules:
                if rule.kind in (TIMER, STATE_MACHINE):
                    continue
                fresh = _rule_form(rule) not in old_rules.get(held.name, ())
                reads = rule_reads(rule)
                work = [(r, r.before, r.data) for r in mine if fresh or r.staged or any(
                    (r.before or {}).get(k) != r.data.get(k) for k in reads)]
                await _check_move_rule(timed, batch, oid, rule, [*work, *gone], fresh, problems)


async def _check_move_rule(timed: _Timed, batch: _Batch, oid: str, rule: Rule,
                           work: Sequence[tuple[Moved, Any, Any]], fresh: bool,
                           problems: _Problems) -> None:
    """One rule, over the records of *work*: each with its data before and after."""
    held = batch.objects[oid]
    seen: dict[tuple[Any, ...], Moved] = {}
    nets: dict[tuple[Any, ...], Decimal] = {}
    lowers = not fresh and floor_holds_at_zero(rule)
    for n, (rec, before, after) in enumerate(work):
        if n % MOVE_PAGE == 0:
            await asyncio.sleep(0)
        if rule.kind == RANGE and after is not None:
            try:
                check_range(rule, held.name, after)
            except RuleViolation:
                problems.add(rec, None, _RULE_REFUSES.format(rule=rule.name))
        for key in touched_keys(rule, before, after):
            seen.setdefault(key, rec)
            if lowers:
                nets[key] = add_change(rule, key, before, after, nets.get(key, Decimal(0)))
    for key, rec in seen.items():
        if lowers and nets[key] >= 0:
            continue
        try:
            await _check_key(timed, oid, batch.pid, held, rule, key)
        except RuleViolation:
            problems.add(rec, None, _RULE_REFUSES.format(rule=rule.name))


#: The text of a rule in a problem. The text of the rule itself may tell a sum.
_RULE_REFUSES = "Rule `{rule}` refuses this record."


async def _check_move_batch(db: Any, batch: _Batch, records: Sequence[Moved],
                            old_rules: Mapping[str, Collection[str]], problems: _Problems,
                            deadline: float) -> None:
    """The checks of a record write that read other records: the relations to a
    system package, the parent of a note and the hierarchy. They are the same
    functions, over the marks of the staged records. A hierarchy that is new
    reads each record of its table."""
    new_trees = {h.name for h in batch.objects.values() if (rule := _tree_rule(h.rules))
                 is not None and _rule_form(rule) not in old_rules.get(h.name, ())}
    staged = [r for r in records if r.staged and not r.fixed]
    trees = [r for r in records if not r.fixed and (r.staged or r.table in new_trees)]
    for check, over in ((_check_cross_relations, staged), (_check_note_parents, staged),
                        (_check_trees, trees)):
        batch.marks.clear()
        for i, rec in enumerate(over):
            oid = batch.names[rec.table]
            batch.marks[(oid, rec.id)] = _Mark(
                oid, i, None if over is trees and rec.table in new_trees else rec.before,
                rec.data)
        try:
            await check(db, batch, deadline)
        except (FieldError, RuleViolation) as exc:
            problems.add(over[batch.index], getattr(exc, "field", None), exc.message)


def _sent_children(batch: _Batch, by_table: Mapping[str, Sequence[Moved]]
                   ) -> dict[tuple[str, str], list[str]]:
    """The staged children of each parent of a money roll-up, by rule and parent,
    for the check of their currency."""
    mine: dict[tuple[str, str], list[str]] = {}
    rules = [r for h in batch.objects.values() for r in h.rules
             if r.kind == ROLLUP and r.currency is not None]
    for rule in rules:
        for rec in by_table.get(str(rule.source), ()):
            for parent in rollup_parents(rule, None, rec.data) if rec.staged else ():
                mine.setdefault((rule.name, parent), []).append(rec.id)
    return mine


async def put_records(db: Any, actor: str, *, package_id: str, viewer: Viewer,
                      records: Sequence[Moved], removed: Mapping[str, Mapping[str, Any]],
                      old_rules: Mapping[str, Collection[str]], deadline: float,
                      usage: tuple[int, int], guard: MoveGuard,
                      via: tuple[str, str] | None = None) -> None:
    """Write *records* into the tables of the package *package_id*, after
    :func:`sync_objects` gave them the new shape.

    *removed* holds the data of each record that the migration takes out of a
    table, by table and id. *old_rules* holds the stored form of the rules of each
    table before (:func:`rule_forms`), and *usage* is :func:`org_usage` before the
    records went out. *guard* names the keys that the migration may not touch.
    Raises :class:`MoveRefused` with each record that does not fit, and :class:`OrgCapReached` past a cap of the org.
    The caller then rolls back."""
    who = _actor(actor)
    pid = _uuid(package_id, "package_id")
    batch = await _move_batch(db, who, pid, _check_viewer(viewer), _via(via))
    by_id = {r.id: r for r in records}
    by_table: dict[str, list[Moved]] = {}
    for rec in records:
        if not rec.fixed:
            by_table.setdefault(rec.table, []).append(rec)
    mine = _sent_children(batch, by_table)
    problems = _Problems()
    _check_links(batch, records, {t: set(m) for t, m in removed.items()}, problems)
    for oid in _move_order(batch):
        held = batch.objects[oid]
        forms = old_rules.get(held.name, ())
        kept = {str(r.target) for r in held.rules
                if r.kind == LOOKUP and _rule_form(r) in forms}
        hidden = {f.key for f in held.fields if f.level != NORMAL} | set(
            guard.secret.get(held.name, ()))
        pinned = guard.pinned.get(held.name, frozenset())
        rows = by_table.get(held.name, [])
        for start in range(0, len(rows), MOVE_PAGE):
            page = rows[start:start + MOVE_PAGE]
            batch.lookups = _Lookups(sources=batch.lookups.sources, deadline=deadline)
            for rec in page:
                try:
                    rec.data = await _compute(
                        db, batch, oid, rec, kept, mine, by_id, hidden, pinned)
                except FieldError as exc:
                    problems.add(rec, exc.field, exc.message)
                except RuleViolation as exc:
                    problems.add(rec, getattr(exc, "field", None),
                                 _RULE_REFUSES.format(rule=exc.rule))
                except RecordError as exc:
                    problems.add(rec, None, str(exc))
            if not problems.count:
                await _put_page(db, batch, oid, page)
            # The other requests of this process run between two pages.
            await asyncio.sleep(0)
    problems.check()
    await _check_move_rules(db, batch, records, removed, old_rules, problems, deadline)
    await _check_move_batch(db, batch, records, old_rules, problems, deadline)
    problems.check()
    _check_org_caps(batch, usage, await _org_usage(db))
    await _put_history(db, batch, records, removed)


async def _put_history(db: Any, batch: _Batch, records: Sequence[Moved],
                       removed: Mapping[str, Mapping[str, Any]]) -> None:
    """One history row for each record that changed, came or went. A record of a
    table that is gone has none, because the history of a table goes with it."""
    rows: list[dict[str, Any]] = []
    for table, found in removed.items():
        if table in batch.names:
            rows += [{"oid": batch.names[table], "rid": rid, "op": "delete",
                      "changes": _changes(data, None)} for rid, data in found.items()]
    for rec in records:
        diff = {} if rec.fixed else _changes(rec.before, rec.data)
        if rec.before is None or diff:
            rows.append({"oid": batch.names[rec.table], "rid": rec.id,
                         "op": "create" if rec.before is None else "update", "changes": diff})
    kind, ident = batch.via if batch.via is not None else (None, None)
    for start in range(0, len(rows), MOVE_PAGE):
        await db.execute(text(_PUT_CHANGES_SQL), {
            "actor": batch.who, "via_kind": kind, "via_id": ident,
            "rows": json.dumps(rows[start:start + MOVE_PAGE], ensure_ascii=False,
                               allow_nan=False)})


def rule_forms(obj: StudioObject) -> frozenset[str]:
    """The stored form of each rule of *obj*, to tell a new rule from an old one."""
    return frozenset(_rule_form(r) for r in obj.constraints)


async def org_usage(db: Any) -> tuple[int, int]:
    """The records and the bytes of the bound org, from the gauge (C10a)."""
    return await _org_usage(db)


def file_ids(value: Any) -> list[str]:
    """The file ids of one value of a ``file`` field (:func:`_file_ids`)."""
    return _file_ids(value)


# ── STU-MCP S3c: the writer of a restore (ai_studio.md §6.9) ────────────────
#
# ``data_restore.py`` owns the job. This part puts the rows of a backup back into
# the live tables: each id, author and time stays, and no value comes into a
# message. It copies in SQL, so a record keeps its bytes. Only the hot rows
# pass through this process, because :func:`hot_value` makes them.
#
# An append-only table of now is a ledger. Its rows and its shape stay as they are,
# so :func:`fit_to_rows` can give it the entry of now.

_BACKUP_SHAPE_SQL = (
    "SELECT kind, object_id::text, body FROM studio_backup_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND kind IN ('object', 'field') "
    "ORDER BY kind, object_id, (body ->> 'position')::int, row_key"
)
_CLEAR_HISTORY_SQL = (
    f"DELETE FROM studio_record_changes WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid)"
)
_CLEAR_FIELDS_SQL = (
    f"DELETE FROM studio_object_fields WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid)"
)
_ORG_OBJECTS_SQL = f"SELECT count(*) FROM studio_objects WHERE organization_id = {_BOUND_ORG}"
_BACK_OBJECTS_SQL = (
    "INSERT INTO studio_objects (id, package_id, name, label, created_by, created_at, updated_at, "
    "constraints, access, append_only, writer) "
    "SELECT r.id, CAST(:pid AS uuid), r.name, r.label, r.created_by, r.created_at, r.updated_at, "
    "r.constraints, r.access, r.append_only, r.writer FROM studio_backup_rows b "
    "CROSS JOIN LATERAL jsonb_to_record(b.body) AS r(id uuid, name text, label text, "
    "created_by text, created_at timestamptz, updated_at timestamptz, constraints jsonb, "
    "access jsonb, append_only boolean, writer text) "
    f"WHERE b.organization_id = {_BOUND_ORG} AND b.backup_id = CAST(:bid AS uuid) "
    "AND b.kind = 'object' AND b.object_id <> ALL(CAST(:stay AS uuid[])) "
    "ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, label = EXCLUDED.label, "
    "created_by = EXCLUDED.created_by, created_at = EXCLUDED.created_at, "
    "updated_at = EXCLUDED.updated_at, constraints = EXCLUDED.constraints, "
    "access = EXCLUDED.access, append_only = EXCLUDED.append_only, writer = EXCLUDED.writer"
)
_BACK_FIELDS_SQL = (
    "INSERT INTO studio_object_fields (object_id, key, type, spec, hot, position, created_at) "
    "SELECT x.object_id, x.key, x.type, x.spec, x.hot, x.position, x.created_at "
    "FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS x(object_id uuid, key text, type text, "
    "spec jsonb, hot boolean, position integer, created_at timestamptz)"
)
#: A counter of a field that the backup does not have goes with the field.
_CLEAR_COUNTERS_SQL = (
    f"DELETE FROM studio_object_counters c WHERE c.organization_id = {_BOUND_ORG} "
    "AND c.object_id = CAST(:oid AS uuid) AND NOT EXISTS (SELECT 1 FROM studio_object_fields f "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.object_id = c.object_id "
    "AND f.key = c.field_key AND f.type = 'autonumber')"
)
#: The larger value wins, so no number comes twice.
_BACK_COUNTERS_SQL = (
    "INSERT INTO studio_object_counters (object_id, field_key, period, last_value, updated_at) "
    "SELECT r.object_id, r.field_key, r.period, r.last_value, r.updated_at "
    "FROM studio_backup_rows b CROSS JOIN LATERAL jsonb_to_record(b.body) AS r(object_id uuid, "
    "field_key text, period text, last_value bigint, updated_at timestamptz) "
    f"WHERE b.organization_id = {_BOUND_ORG} AND b.backup_id = CAST(:bid AS uuid) "
    "AND b.kind = 'counter' AND b.object_id <> ALL(CAST(:stay AS uuid[])) "
    "ON CONFLICT (organization_id, object_id, field_key, period) DO UPDATE SET "
    "last_value = EXCLUDED.last_value, updated_at = EXCLUDED.updated_at "
    "WHERE studio_object_counters.last_value < EXCLUDED.last_value"
)
_BACK_RECORDS_SQL = (
    "INSERT INTO studio_records "
    "(object_id, id, data, created_by, updated_by, created_at, updated_at) "
    "SELECT r.object_id, r.id, r.data, r.created_by, r.updated_by, r.created_at, r.updated_at "
    "FROM studio_backup_rows b CROSS JOIN LATERAL jsonb_to_record(b.body) AS r(object_id uuid, "
    "id uuid, data jsonb, created_by text, updated_by text, created_at timestamptz, "
    "updated_at timestamptz) "
    f"WHERE b.organization_id = {_BOUND_ORG} AND b.backup_id = CAST(:bid AS uuid) "
    "AND b.kind = 'record' AND b.object_id <> ALL(CAST(:stay AS uuid[]))"
)
_BACK_HISTORY_SQL = (
    "INSERT INTO studio_record_changes "
    "(id, object_id, record_id, op, actor, via_kind, via_id, changes, at) "
    "SELECT r.id, r.object_id, r.record_id, r.op, r.actor, r.via_kind, r.via_id, r.changes, r.at "
    "FROM studio_backup_rows b CROSS JOIN LATERAL jsonb_to_record(b.body) AS r(id bigint, "
    "object_id uuid, record_id uuid, op text, actor text, via_kind text, via_id text, "
    "changes jsonb, at timestamptz) "
    f"WHERE b.organization_id = {_BOUND_ORG} AND b.backup_id = CAST(:bid AS uuid) "
    "AND b.kind = 'history' AND b.object_id <> ALL(CAST(:stay AS uuid[]))"
)
_BACK_PAGE_SQL = (
    "SELECT row_key, body -> 'data' FROM studio_backup_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND kind = 'record' AND object_id = CAST(:oid AS uuid) AND row_key > :after "
    "ORDER BY row_key LIMIT :n"
)
#: The records of now that the backup does not have.
_NEWER_SQL = (
    "SELECT count(*) FROM studio_records r JOIN studio_objects o "
    "ON o.organization_id = r.organization_id AND o.id = r.object_id "
    f"WHERE r.organization_id = {_BOUND_ORG} AND o.package_id = CAST(:pid AS uuid) "
    "AND NOT o.append_only AND NOT EXISTS (SELECT 1 FROM studio_backup_rows b "
    f"WHERE b.organization_id = {_BOUND_ORG} AND b.backup_id = CAST(:bid AS uuid) "
    "AND b.kind = 'record' AND b.object_id = r.object_id AND b.row_key = r.id::text)"
)


class CapReached(ObjectStoreError):
    """A restore passes a cap of the org: *holds* is the count after it."""

    def __init__(self, message: str, holds: int, limit: int) -> None:
        super().__init__(message)
        self.holds, self.limit = holds, limit


@dataclass(frozen=True)
class PutBack:
    """What :func:`put_copy_back` did."""

    #: The append-only tables of now. Their rows and files stayed.
    stay: tuple[str, ...]
    #: The tables that the backup does not have. They went.
    gone: tuple[str, ...]
    #: The records of now that the backup does not have. They went.
    newer: int


def _hot_needs(rows: Sequence[StudioObject]) -> set[tuple[str, str]]:
    """The fields that must stay hot, as table and key: each one that a rule, a
    roll-up, a lookup or a row rule of ``access`` finds records by. A cold one would
    stop each write of its table."""
    out: set[tuple[str, str]] = set()
    for o in rows:
        out |= {(o.name, k) for k in access_reads(o.access)}
        for rule in o.constraints:
            out |= {(o.name, k) for k in rule.hot_keys()}
            keys = lookup_source_keys(rule) if rule.kind == LOOKUP else rule.source_keys()
            out |= {(str(rule.source), k) for k in keys}
    return out


#: The role of a table that must stay closed when no grant of it is left. No member has
#: it until the owner of the app gives it to one.
_CLOSED_ROLE = "restored_closed"


@dataclass(frozen=True)
class Fitted:
    """What :func:`fit_to_rows` gives."""

    #: The manifest of the version that comes back, as the rows are now.
    manifest: dict[str, Any]
    #: Its objects for :func:`sync_objects`, with ``hot`` as the rows have it.
    objects: list[Any]
    #: Each field that came back with no index, for want of room.
    cold: list[tuple[str, str]]
    #: The ledgers that keep their entry of now, because the old one does not fit.
    ledgers: list[str]
    #: The manifest with no level that the old version left out (:func:`_name_levels`). A member who
    #: agreed to the old version agreed to these terms.
    agreed: dict[str, Any]


def fit_to_rows(manifest: Mapping[str, Any], now: Sequence[Any], rows: Sequence[StudioObject],
                before: Sequence[StudioObject], stay: Collection[str]) -> Fitted:
    """The *manifest* of the version of a backup, as :func:`put_copy_back` left the
    tables. The new version and the draft hold it, so the next publish and an undo
    find a manifest that equals the rows.

    *rows* are the tables that are in place, *before* the tables before the restore,
    and *now* the objects of the version that was live. The sync takes no field away
    and lowers no level. So:

    - A table of *stay* is a ledger. When its old entry does not hold each field of
      now, or has other computed fields, it keeps its entry of *now*.
    - A field of a table of *stay* takes the label, the options and ``required`` of its row (S3h).
    - A declared level is never lower than the stored one.
    - An open table with a restricted field keeps the ``access`` of *before*, less what
      names a field that is not there.
    - A field that has a level now leaves ``exports`` (BRAIN-9a). The door gives no such
      field to another app, so the export must not stop an undo.
    - A field that has a level now leaves ``search`` (BRAIN-10a), and so does an object that is
      not in ``shell.search``. The version keeps the rest. The sync of a restore gets no
      ``search``, so a flag that is off now never stops an undo. The sweep reads the flag.
    - A field with a stored level declares it (S3f). Then ``packages_store.declared_levels``,
      which reads the versions only, never gives a lower level than the store."""
    held = {r.name: r for r in rows}
    ledgers = {e.get("name"): e for e in now if isinstance(e, Mapping)}
    grants = {o.name: o.access for o in before}
    needs = _hot_needs(rows)
    entries: list[Any] = []
    synced: list[Any] = []
    cold: list[tuple[str, str]] = []
    kept: list[str] = []
    closed: list[dict[str, Any]] = []
    for old in manifest.get("objects") or []:
        row = held.get(old["name"])
        if row is None:
            entries.append(old)
            synced.append(old)
            continue
        stored = {f.key: f for f in row.fields}
        keys = {f["key"] for f in old.get("fields") or []}
        entry = dict(old)
        if row.id in stay and not (
                keys >= set(stored) and bool(old.get("append_only")) == row.append_only
                and _computed_forms(stored_rules(old.get("rules") or []))
                == _computed_forms(row.constraints)):
            entry = dict(ledgers.get(row.name, old))
            kept.append(row.name)
        fields = [_fit_field(raw, stored.get(raw["key"])) for raw in entry.get("fields") or []]
        if row.id in stay:
            fields = [_fit_edit(f, stored.get(f["key"])) for f in fields]
        entry["fields"] = fields
        if (entry.get("access") is None and grants.get(row.name) is not None
                and any(f.level == RESTRICTED for f in row.fields)):
            entry["access"] = _fit_grants(grants[row.name] or (), {f["key"] for f in fields})
            closed.append(entry)
        entries.append(entry)
        synced.append(entry)
        cold += [(row.name, f["key"]) for f in fields
                 if f.get("hot") and f["key"] in stored and not stored[f["key"]].hot
                 and (row.name, f["key"]) not in needs]
    roles = _roles_of(manifest, entries)
    if len(roles) > MAX_ROLES:
        for entry in closed:
            entry["access"] = [{"role": _CLOSED_ROLE, "read": "all"}]
        roles = _roles_of(manifest, entries)
    synced = [e if (row := held.get(e["name"])) is None else {**e, "fields": [
        _fit_hot(f, next((x for x in row.fields if x.key == f["key"]), None),
                 (row.name, f["key"]) in needs) for f in e["fields"]]} for e in synced]
    synced = [{k: v for k, v in e.items() if k != "search"} for e in synced]
    entries = _fit_search(manifest, entries, rows)
    fitted = {**manifest, "objects": entries, **({"roles": roles} if roles else {})}
    if manifest.get("exports"):
        fitted["exports"] = _fit_exports(manifest["exports"], entries, rows)
    named = {**fitted, "objects": _name_levels(entries, rows)}
    return Fitted(named, synced, cold, kept, fitted)


def _entry_levels(entries: Sequence[Mapping[str, Any]],
                  rows: Sequence[StudioObject]) -> dict[str, dict[str, str]]:
    """The level of each field of *entries*, as :func:`_plan_levels` finds it over *rows*."""
    held = {r.name: r for r in rows}
    return package_levels([LevelObject(
        o["name"], [FieldSpec(key=f["key"], type=f["type"], sensitivity=f.get("sensitivity"))
                    for f in o.get("fields") or []],
        stored_rules(o.get("rules") or []), None,
        {} if (row := held.get(o["name"])) is None else {f.key: f.level for f in row.fields},
        () if row is None else row.constraints) for o in entries])


def _name_levels(entries: Sequence[Mapping[str, Any]],
                 rows: Sequence[StudioObject]) -> list[dict[str, Any]]:
    """The *entries*, where each field that declares no level declares the stored one. A field that
    the sync raises above the stored level stays as it is: its rule gives that level again, and an
    explicit lower one would be refused (``studio_sensitivity.level_problems``)."""
    levels = _entry_levels(entries, rows)
    stored = {(r.name, f.key): f.level for r in rows for f in r.fields}

    def field(name: str, f: Mapping[str, Any]) -> dict[str, Any]:
        level = stored.get((name, f["key"]), NORMAL)
        if f.get("sensitivity") is not None or level == NORMAL or levels[name][f["key"]] != level:
            return dict(f)
        return {**f, "sensitivity": level}
    return [{**o, "fields": [field(o["name"], f) for f in o.get("fields") or []]} for o in entries]


def _fit_exports(exports: Sequence[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]],
                 rows: Sequence[StudioObject]) -> list[dict[str, Any]]:
    """The *exports* of an old version, less each field that has a level now or that its
    entry does not declare. An export with no field left goes."""
    # The objects as :func:`_plan_levels` reads them, so the sync refuses no export that is left.
    levels = _entry_levels(entries, rows)
    out = []
    for e in exports:
        own = levels.get(e["object"], {})
        left = [k for k in e["fields"] if own.get(k) == NORMAL]
        if left:
            out.append({**e, "fields": left})
    return out


def _fit_search(manifest: Mapping[str, Any], entries: Sequence[Mapping[str, Any]],
                rows: Sequence[StudioObject]) -> list[dict[str, Any]]:
    """BRAIN-10a. The *entries* of an old version, each ``search`` less the fields that have a
    level now or that its entry does not declare. A ``search`` with no field left goes, and so
    does one of an object outside ``shell.search``: a ledger can bring it from another version."""
    if not any(e.get("search") for e in entries):
        return [dict(e) for e in entries]
    levels = _entry_levels(entries, rows)
    listed = (manifest.get("shell") or {}).get("search") or []
    out = []
    for e in entries:
        keys = _semantic_keys(e) if e["name"] in listed else None
        left = [k for k in keys or () if levels.get(e["name"], {}).get(k) == NORMAL]
        kept = {k: v for k, v in e.items() if k != "search"}
        out.append({**kept, "search": {**e["search"], "fields": left}} if left else kept)
    return out


def _roles_of(manifest: Mapping[str, Any], entries: Sequence[Mapping[str, Any]]) -> list[str]:
    """The roles of the *manifest*, and each other role that a grant of *entries* names."""
    return list(dict.fromkeys([*(manifest.get("roles") or []), *(
        g["role"] for e in entries for g in e.get("access") or [])]))


def _computed_forms(rules: Sequence[Rule]) -> set[str]:
    """The rules that fill a field. None of them can come to a table with records."""
    return {_rule_form(r) for r in rules if r.kind in (FORMULA, ROLLUP, LOOKUP)}


def _fit_field(raw: Mapping[str, Any], at: FieldSpec | None) -> dict[str, Any]:
    """One field entry with the level of its row, when the entry declares a lower one.
    A restricted field takes no index."""
    out = dict(raw)
    if at is not None:
        declared = out.get("sensitivity")
        if declared is not None and rank(declared) < rank(at.level):
            out["sensitivity"] = at.level
        if at.level == RESTRICTED:
            out.pop("hot", None)
    return out


def _fit_edit(raw: Mapping[str, Any], at: FieldSpec | None) -> dict[str, Any]:
    """One field entry of a ledger that stays, with the label, the options and ``required`` of
    its row (STU-MCP S3h). A publish after the backup may have changed them in place, and the
    sync of a restore takes no such change."""
    out = dict(raw)
    if at is None or at.type != out.get("type"):
        return out
    for name, value in (("label", at.label), ("options", at.options and list(at.options)),
                        ("required", at.required or None)):
        if value is None:
            out.pop(name, None)
        else:
            out[name] = value
    return out


def _fit_hot(raw: Mapping[str, Any], at: FieldSpec | None, needed: bool) -> dict[str, Any]:
    if at is None:
        return dict(raw)
    return {**raw, "hot": bool(needed or (raw.get("hot") and at.hot))}


def _fit_grants(grants: Sequence[Grant], keys: Collection[str]) -> list[dict[str, Any]]:
    """The *grants* less each name of a field that is not in *keys*. A row rule on such a
    field goes with its grant, because a grant with no rule would open each record."""
    left = [replace(g, hide=tuple(k for k in g.hide if k in keys),
                    reveal=tuple(k for k in g.reveal if k in keys)).stored()
            for g in grants if g.where is None or g.where in keys]
    return left or [{"role": _CLOSED_ROLE, "read": "all"}]


def _back_fields(shape: Sequence[Any], live: Sequence[StudioObject], stay: Collection[str],
                 needs: Collection[tuple[str, str]], room: int) -> list[dict[str, Any]]:
    """The field rows to write. The higher level of the copy and of now wins, so a
    restore opens no value that is closed now. The *room* for an index goes to the
    fields of *needs* first, and a restricted field takes none."""
    now: dict[tuple[str, str], str] = {}
    for o in live:
        for f in o.fields:
            now[(o.id, f.key)] = now[(o.name, f.key)] = f.level
    names = {str(oid): str(_json(body)["name"]) for kind, oid, body in shape if kind == "object"}
    rows: list[dict[str, Any]] = []
    for kind, oid, raw in shape:
        if kind != "field" or oid in stay:
            continue
        body = _json(raw)
        key, spec = str(body["key"]), body["spec"]
        level = stored_field(key, str(body["type"]), spec, bool(body["hot"])).level
        high = max(level, now.get((oid, key), NORMAL), now.get((names[oid], key), NORMAL), key=rank)
        if high != level:
            spec = {**spec, "sensitivity": high}
        rows.append({**body, "spec": spec, "hot": bool(body["hot"]) and high != RESTRICTED})
    first = [r for r in rows if r["hot"] and (names[r["object_id"]], r["key"]) in needs]
    if len(first) > room:
        most = MAX_HOT_PER_ORG
        raise CapReached(f"Your organization can hold {most} hot fields, and the rules of the "
                         f"backup need {len(first) - room} more.", most - room + len(first), most)
    room -= len(first)
    for r in rows:
        if r["hot"] and (names[r["object_id"]], r["key"]) not in needs:
            r["hot"] = room > 0
            room -= r["hot"]
    return rows


async def _back_hot(db: Any, backup_id: str, objects: Sequence[StudioObject]) -> None:
    """Write the index rows of the records that came back, a page at a time."""
    for o in objects:
        hot = [f for f in o.fields if f.hot]
        after = "" if hot else None
        while after is not None:
            page = (await db.execute(text(_BACK_PAGE_SQL), {
                "bid": backup_id, "oid": o.id, "after": after, "n": MOVE_PAGE})).all()
            rows = [{"r": rid, **row} for rid, data in page for f in hot
                    if (row := hot_value(f, _json(data).get(f.key))) is not None]
            if rows:
                await db.execute(text(_PUT_HOT_SQL), {
                    "oid": o.id, "rows": json.dumps(rows, ensure_ascii=False, allow_nan=False)})
            after = str(page[-1][0]) if len(page) == MOVE_PAGE else None
            await asyncio.sleep(0)


#: The parents that the relation ``:via`` names in the rows of a ledger that came,
#: went or changed since the backup. The total of any other parent is right.
_FOLLOW_SAME = (
    "b.organization_id = r.organization_id AND b.backup_id = CAST(:bid AS uuid) "
    "AND b.kind = 'record' AND b.object_id = r.object_id AND b.row_key = r.id::text "
    "AND b.body -> 'data' = r.data"
)
_FOLLOW_PARENTS_SQL = (
    "SELECT DISTINCT d #>> ARRAY[CAST(:via AS text), 'id'] FROM ("
    f"SELECT r.data AS d FROM studio_records r WHERE r.organization_id = {_BOUND_ORG} "
    "AND r.object_id = CAST(:oid AS uuid) "
    f"AND NOT EXISTS (SELECT 1 FROM studio_backup_rows b WHERE {_FOLLOW_SAME}) "
    "UNION ALL "
    f"SELECT o.body -> 'data' FROM studio_backup_rows o WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.backup_id = CAST(:bid AS uuid) AND o.kind = 'record' "
    "AND o.object_id = CAST(:oid AS uuid) AND NOT EXISTS (SELECT 1 FROM studio_records r "
    "WHERE r.organization_id = o.organization_id AND r.object_id = o.object_id "
    "AND r.id::text = o.row_key AND r.data = o.body -> 'data')) x "
    "WHERE d #>> ARRAY[CAST(:via AS text), 'id'] IS NOT NULL"
)
_FOLLOW_PAGE_SQL = (
    "SELECT id::text, data FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND id = ANY(CAST(:ids AS uuid[])) ORDER BY id"
)
#: The children of a ledger whose money is in another currency than the roll-up takes.
_OTHER_MONEY_SQL = (
    "SELECT id::text FROM studio_records "
    f"WHERE organization_id = {_BOUND_ORG} AND object_id = CAST(:oid AS uuid) "
    "AND data -> CAST(:key AS text) ->> 'currency' <> :currency"
)
#: A value that follows the ledger is no edit, so the times of the record stay.
_FOLLOW_SQL = (
    "UPDATE studio_records r SET data = x.data "
    "FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS x(id uuid, data jsonb) "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.object_id = CAST(:oid AS uuid) AND r.id = x.id"
)
_FOLLOW_HOT_SQL = (
    f"DELETE FROM studio_record_hot WHERE organization_id = {_BOUND_ORG} "
    "AND object_id = CAST(:oid AS uuid) AND record_id = ANY(CAST(:ids AS uuid[])) "
    "AND field_key = ANY(CAST(:keys AS text[]))"
)


async def follow_ledgers(db: Any, actor: str, *, package_id: str, backup_id: str,
                         ledgers: Collection[str], viewer: Viewer, deadline: float,
                         tick: Callable[[], Awaitable[None]]) -> None:
    """Compute each roll-up of the package *package_id* over a table of *ledgers*
    again, and each formula of the record. A restore keeps the rows of a ledger, so
    the total that came back from the backup is not the total of those rows. Only the
    parents of a ledger row that differs from the backup are read.

    The caller holds the org lock, and :func:`sync_objects` ran. *tick* runs before
    each page, and it holds the time limit. Raises :class:`AppendOnly` when a roll-up
    of the old version cannot read the ledger of now, or when a rule refuses a new
    total. Its text is the labels of the ledgers."""
    pid = _uuid(package_id, "package_id")
    tables = await list_objects(db, pid)
    by_name = {o.name: o for o in tables}
    kept = {o.name for o in tables if o.id in ledgers}
    moved: list[Moved] = []
    names: dict[str, set[str]] = {}
    for o in tables:
        rules = [r for r in o.constraints if r.kind == ROLLUP and str(r.source) in kept]
        if not rules or o.id in ledgers:
            continue
        names[o.name] = {by_name[str(r.source)].label or str(r.source) for r in rules}
        try:
            check_rollups(rules, o.fields, o.name, {n: RollupSource(
                n, tuple(by_name[n].fields), by_name[n].constraints)
                for n in {str(r.source) for r in rules}})
            moved += await _follow_table(db, o, rules, by_name, backup_id, tick)
        except (ConstraintError, RuleViolation, FieldError) as exc:
            raise AppendOnly(", ".join(sorted(names[o.name]))) from exc
    if not moved:
        return
    batch = await _move_batch(db, _actor(actor), pid, _check_viewer(viewer), None)
    problems = _Problems()
    await _check_move_rules(db, batch, moved, {}, {o.name: rule_forms(o) for o in tables},
                            problems, deadline)
    if problems.count:
        raise AppendOnly(", ".join(sorted(set().union(
            *(names[str(p["object"])] for p in problems.found)))))


async def _follow_table(db: Any, o: StudioObject, rules: Sequence[Rule],
                        by_name: Mapping[str, StudioObject], backup_id: str,
                        tick: Callable[[], Awaitable[None]]) -> list[Moved]:
    """The records of *o* whose total changed, after their write."""
    plan = plan_formulas(o.constraints, o.name, list(o.fields))
    assert plan is not None  # the table holds a roll-up
    keys = {str(r.target) for r in o.constraints if r.kind in (FORMULA, ROLLUP)}
    hot = [f for f in o.fields if f.hot and f.key in keys]
    targets = {f.key: f for f in o.fields}
    stale: dict[str, set[str]] = {}
    other: dict[str, list[str]] = {}
    for rule in rules:
        await tick()
        source = by_name[str(rule.source)].id
        found = [relation_key(str(r[0])) for r in (await db.execute(text(_FOLLOW_PARENTS_SQL), {
            "oid": source, "bid": backup_id, "via": rule.via})).all()]
        stale[rule.name] = {rid for rid in found if _is_uuid(rid)}
        if rule.currency is not None and stale[rule.name]:
            other[rule.name] = [str(r[0]) for r in (await db.execute(text(_OTHER_MONEY_SQL), {
                "oid": source, "key": rule.field, "currency": rule.currency})).all()]
    ids = sorted(set().union(*stale.values()))
    out: list[Moved] = []
    for start in range(0, len(ids), MOVE_PAGE):
        await tick()
        page = (await db.execute(text(_FOLLOW_PAGE_SQL), {
            "oid": o.id, "ids": ids[start:start + MOVE_PAGE]})).all()
        moved: list[Moved] = []
        for rid, raw in page:
            old = dict(_json(raw))
            data = without_targets(plan, old)
            for rule in rules:
                if rid not in stale[rule.name]:
                    continue
                source_table = by_name[str(rule.source)]
                sql, params = build_rollup(
                    rule, source_table.fields, object_id=source_table.id,
                    package_id=o.package_id, parent_id=rid, mine=other.get(rule.name, ()))
                row = (await db.execute(text(sql), params)).one()
                if rule.currency is not None and row[1]:
                    raise RollupError(rule.name, o.name, "currency_mismatch",
                                      "The ledger holds another currency.")
                value = rollup_result(rule, o.name, targets[str(rule.target)], row[0])
                if value is None:
                    data.pop(str(rule.target), None)
                else:
                    data[str(rule.target)] = value
            clean = run_formulas(plan, o.name, data)
            if clean != old:
                moved.append(Moved(o.name, rid, clean, old))
        if moved:
            await db.execute(text(_FOLLOW_SQL), {"oid": o.id, "rows": json.dumps(
                [{"id": m.id, "data": m.data} for m in moved],
                ensure_ascii=False, allow_nan=False)})
        if moved and hot:
            await db.execute(text(_FOLLOW_HOT_SQL), {
                "oid": o.id, "ids": [m.id for m in moved], "keys": [f.key for f in hot]})
            rows = [{"r": m.id, **row} for m in moved for f in hot
                    if (row := hot_value(f, m.data.get(f.key))) is not None]
            if rows:
                await db.execute(text(_PUT_HOT_SQL), {
                    "oid": o.id, "rows": json.dumps(rows, ensure_ascii=False, allow_nan=False)})
        out += moved
        await asyncio.sleep(0)
    return out


def _is_uuid(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


async def put_copy_back(db: Any, *, package_id: str, backup_id: str) -> PutBack:
    """Make the tables, the records and the history of the package *package_id*
    equal to the backup *backup_id*. Each row keeps its id and its times.

    ⚠️ The caller holds the ``apps`` row and the org lock, and it copied the data
    of now in this transaction. It then runs :func:`sync_objects`. The files are
    of ``files_store.put_copy_back``. Raises :class:`AppendOnly` for a ledger that
    the backup does not have, and :class:`CapReached`."""
    pid, bid = _uuid(package_id, "package_id"), _uuid(backup_id, "backup_id")
    shape = (await db.execute(text(_BACKUP_SHAPE_SQL), {"bid": bid})).all()
    held = {str(oid) for kind, oid, _ in shape if kind == "object"}
    live = await list_objects(db, pid)
    usage = await _org_usage(db)
    newer = int((await db.execute(text(_NEWER_SQL), {"pid": pid, "bid": bid})).scalar_one())
    gone = [o for o in live if o.id not in held]
    for o in gone:
        await drop_object(db, o.id)
    stay = sorted(o.id for o in live if o.append_only and o.id in held)
    for o in live:
        if o.id in held and o.id not in stay:
            for sql in (_LIFT_SQL, _CLEAR_HISTORY_SQL, _CLEAR_FIELDS_SQL):
                await db.execute(text(sql), {"oid": o.id})
    binds = {"pid": pid, "bid": bid, "stay": stay}
    await db.execute(text(_BACK_OBJECTS_SQL), binds)
    tables = int((await db.execute(text(_ORG_OBJECTS_SQL))).scalar_one())
    if tables > MAX_OBJECTS_PER_ORG:
        raise CapReached(f"Your organization can hold {MAX_OBJECTS_PER_ORG} tables, and the "
                         f"restore makes {tables}.", tables, MAX_OBJECTS_PER_ORG)
    fields = _back_fields(shape, live, stay, _hot_needs(await list_objects(db, pid)),
                          MAX_HOT_PER_ORG - await _org_hot(db))
    await db.execute(text(_BACK_FIELDS_SQL), {"rows": json.dumps(fields, ensure_ascii=False)})
    back = [o for o in await list_objects(db, pid) if o.id not in stay]
    for o in back:
        await db.execute(text(_CLEAR_COUNTERS_SQL), {"oid": o.id})
    for sql in (_BACK_COUNTERS_SQL, _BACK_RECORDS_SQL, _BACK_HISTORY_SQL):
        await db.execute(text(sql), {"bid": bid, "stay": stay})
    for was, now, limit, what in zip(
            usage, await _org_usage(db), (MAX_RECORDS_PER_ORG, MAX_RECORD_BYTES_PER_ORG),
            ("records", "bytes of records"), strict=True):
        if now > limit and now > was:
            raise CapReached(f"Your organization can hold {limit:,} {what}, and the restore makes "
                             f"{now:,}.", now, limit)
    await _back_hot(db, bid, back)
    return PutBack(tuple(stay), tuple(sorted(o.name for o in gone)), newer)


async def rows_after(db: Any, live: Sequence[StudioObject], backup_id: str
                     ) -> tuple[list[StudioObject], list[str]]:
    """The tables as :func:`put_copy_back` would leave them over the tables *live*, and the ids of
    the ledgers that stay (S3f). It writes nothing and takes no lock, so the owner can read what
    a restore opens before the press. It does not check a cap or the room for an index."""
    shape = (await db.execute(text(_BACKUP_SHAPE_SQL), {"bid": _uuid(backup_id, "backup_id")})).all()
    tables = [(str(oid), _json(body)) for kind, oid, body in shape if kind == "object"]
    held = {oid for oid, _ in tables}
    stay = {o.id: o for o in live if o.append_only and o.id in held}
    fields: dict[str, list[FieldSpec]] = {}
    for r in _back_fields(shape, live, stay, (), MAX_HOT_PER_ORG):
        fields.setdefault(str(r["object_id"]), []).append(
            stored_field(str(r["key"]), str(r["type"]), r["spec"], bool(r["hot"])))
    return [stay.get(oid) or StudioObject(
        id=oid, package_id=str(b.get("package_id") or ""), name=str(b["name"]), label=b.get("label"),
        created_by=str(b["created_by"]), created_at=b["created_at"], updated_at=b["updated_at"],
        fields=tuple(fields.get(oid, ())), constraints=tuple(stored_rules(b["constraints"])),
        access=stored_access(b["access"]), append_only=bool(b["append_only"]),
        writer=b.get("writer")) for oid, b in tables], sorted(stay)


async def same_reach(db: Any, *, package_id: str, backup_id: str) -> bool:
    """STU-MCP S3c. True when each table of the backup *backup_id* has the ``access``
    and the field levels of the backup now. A render prints its record, the lines and
    the titles of other tables, so one table that differs answers False for the app.

    ⚠️ Call it after :func:`sync_objects`, which can raise a computed field too."""
    pid, bid = _uuid(package_id, "package_id"), _uuid(backup_id, "backup_id")
    now = {o.id: (o.access, {f.key: f.level for f in o.fields}) for o in await list_objects(db, pid)}
    for kind, oid, raw in (await db.execute(text(_BACKUP_SHAPE_SQL), {"bid": bid})).all():
        body = _json(raw)
        access, levels = now.get(str(oid), ((), {}))
        if kind == "object":
            if str(oid) not in now or stored_access(_json(body["access"])) != access:
                return False
        elif levels.get(str(body["key"])) != stored_field(
                str(body["key"]), str(body["type"]), body["spec"], bool(body["hot"])).level:
            return False
    return True
