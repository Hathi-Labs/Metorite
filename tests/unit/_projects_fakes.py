"""In-memory doubles for the ``gateway.routes.projects`` package.

One fake, shared by every ``test_projects_*.py``: two copies of a DB mirror
drift, and the copy that drifts is the one that stops failing (the
``_admin_fakes.py`` lesson, restated by ``_crm_fakes.py``).

Not named ``test_*``, so pytest imports it without collecting it.

Convention: route functions are called directly as async functions with
``core._get_db`` monkeypatched onto each SUT submodule, so nothing here touches
Postgres and no TestClient is started.

⚠️ **This is a MIRROR, and a mirror can only agree with itself.** It reads the
statement *text* to decide which rows a clause addresses. That matters most for
the visibility clause: the grant closure is applied **only when the statement
actually contains the ``pm_project_grants`` subquery**, so a route that drops
its visibility clause stops being filtered here too and its 404 test goes red.
A fake that re-implemented the predicate in Python and applied it regardless
would pass against an unscoped route — which is the whole defect class this
package exists to avoid.

⚠️ **The tenant predicate is mirrored the same way** (WS-29b). Three shapes all
say ``organization_id`` — the grant closure's own arm, the ``data:org:read``
subquery, and the outer ``AND`` composed above both — and each is applied only
when the statement carries THAT shape. A mirror that scoped everything by the
caller's organization regardless would agree with a route that dropped its
tenant clause, which is the leak ``specs/multi_tenancy.md`` §6 calls the most
dangerous line in the retrofit.

Its blind spots, stated so nobody reads a green suite as more than it is:

* **Foreign keys and therefore cascades.** Deleting a ``pm_projects`` row leaves
  seeded ``pm_tasks`` where they are; Postgres would take them. The delete
  routes' blast-radius counts are asserted against the statement text and the
  pre-delete counts, never against survivors here.
* **CHECK constraints.** The ``category`` / ``source`` / ``type`` vocabularies
  and ``pm_activities``' "at least one target" are enforced by the database;
  the API's matching guards are asserted structurally in
  ``test_projects_migration.py`` and behaviourally against each route's 422.
* **RESTRICT.** ``pm_tasks.status_id``'s restrict is Postgres's; the route's
  409-with-a-count is what is tested here.

An unreadable WHERE clause raises rather than matching every row: a clause the
fake cannot read must never silently mean "the whole table".
"""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

# ── Statement shapes the routes actually emit ───────────────────────────────

_FROM_RE = re.compile(
    r"(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|FROM)\s+([a-z_][a-z0-9_]*)", re.I
)
_WHERE_RE = re.compile(
    r"\bWHERE\b(.*?)(?:\bORDER\s+BY\b|\bLIMIT\b|\bRETURNING\b|$)", re.I | re.S
)
_ORDER_RE = re.compile(r"\bORDER\s+BY\s+(?:\w+\.)?([a-z_][a-z0-9_]*)\s*(ASC|DESC)?", re.I)

#: The whole ORDER BY list, up to LIMIT/OFFSET/FOR. `_ORDER_RE` reads only the
#: FIRST key, which is the H-130 defect: the fake honoured `created_at DESC`
#: and silently dropped the tie-break beside it. Postgres does not, so the fake
#: and the database disagreed about exactly the rows a tie-break exists for.
_ORDER_LIST_RE = re.compile(
    r"\bORDER\s+BY\s+(.+?)(?:\s+LIMIT\b|\s+OFFSET\b|\s+FOR\b|\s*$)",
    re.I | re.S,
)
_ORDER_KEY_RE = re.compile(r"^\s*(?:\w+\.)?([a-z_][a-z0-9_]*)\s*(ASC|DESC)?\s*$", re.I)


def _order_keys(statement: str) -> list[tuple[str, bool]]:
    """Every `(column, descending)` in the ORDER BY, in order.

    Returns `[]` for anything this cannot parse — an expression, a CASE, a
    function call — so the caller falls back to the single-key path rather
    than inventing an order. A fake that guesses is worse than one that
    admits it does not know.
    """
    found = _ORDER_LIST_RE.search(statement)
    if not found:
        return []
    keys: list[tuple[str, bool]] = []
    for part in found.group(1).split(","):
        key = _ORDER_KEY_RE.match(part)
        if not key:
            return []
        keys.append((key.group(1), (key.group(2) or "ASC").upper() == "DESC"))
    return keys
_LIMIT_RE = re.compile(r"\bLIMIT\s+:(\w+)", re.I)
_OFFSET_RE = re.compile(r"\bOFFSET\s+:(\w+)", re.I)
_INSERT_COLS_RE = re.compile(r"INSERT\s+INTO\s+\w+\s*\(([^)]*)\)", re.I)
_SET_RE = re.compile(r"\bSET\b(.*?)(?:\bWHERE\b|\bRETURNING\b|$)", re.I | re.S)
_BOUND_RE = re.compile(r":(\w+)")
_CONFLICT_RE = re.compile(r"ON\s+CONFLICT\s*\(([^)]*)\)", re.I)

#: ``<col> = CAST(:param AS uuid)``, with an optional table alias.
_UUID_EQ = re.compile(r"(?:\w+\.)?(\w+)\s*=\s*CAST\(:(\w+)\s+AS\s+uuid\)", re.I)
#: ``lower(<col>) = :param``, and ``lower(<col>) = lower(:param)`` — the second
#: spelling is `core.VOCABULARY_IDENTITY`'s, which lowers BOTH sides so the
#: column half and the bound half cannot drift apart. Both mean the same
#: case-insensitive comparison, and this mirror already lowers both.
_LOWER_EQ = re.compile(
    r"lower\((?:\w+\.)?(\w+)\)\s*=\s*(?:lower\()?:(\w+)\)?", re.I
)
#: ``<col> = :param`` — never inside a lower() or a CAST.
_PLAIN_EQ = re.compile(r"(?<!lower\()\b(?:\w+\.)?(\w+)\s*=\s*:(\w+)\b")
#: ``<col> = ANY(CAST(:param AS uuid[]))`` — a bounded id-set membership test
#: (WS-27w's relatives walk and picker exclusion).
_ANY_UUID = re.compile(
    r"(?:\w+\.)?(\w+)\s*=\s*ANY\(CAST\(:(\w+)\s+AS\s+uuid\[\]\)\)", re.I
)
#: ``<col> IN (CAST(:a AS uuid), CAST(:b AS uuid), ...)`` -- an id set
#: written out by NAME rather than bound as an array.
#:
#: WARNING: added 2026-09-19 for `core.assert_move_keeps_privacy`, which
#: reads BOTH ends of a move in one statement. The fake REFUSED that
#: statement rather than matching every row -- the right instinct, and the
#: reason this gap surfaced as a loud failure instead of a test passing for
#: the wrong reason. Every route calling that guard was untestable here.
_IN_CAST_LIST = re.compile(
    r"(?:\w+\.)?(\w+)\s+IN\s*\(\s*((?:CAST\(:\w+\s+AS\s+uuid\)\s*,?\s*)+)\)",
    re.I,
)
_CAST_PARAM = re.compile(r"CAST\(:(\w+)\s+AS\s+uuid\)", re.I)

#: ``<col> = 'literal'``
_LITERAL_EQ = re.compile(r"\b(?:\w+\.)?(\w+)\s*=\s*'([^']*)'")
#: ``<col> <> :param`` — NOT equals.
#:
#: ⚠️ Added 2026-09-06 with `core.load_default_status`'s triage exclusion, and
#: worth its own note: until then NO route used ``<>``, so this scanner had
#: never needed to read one. An unread predicate is not skipped — some OTHER
#: clause in the same WHERE sets `seen`, the "could not read" assertion never
#: fires, and the ``<>`` silently matches every row. That is exactly the
#: failure R8 warns about, and here it let a triage lane win the "where does a
#: new task start" question in a suite that otherwise read entirely green.
#: Also ``<col> <> CAST(:param AS uuid)`` (D79): `admin._other_lanes` reads
#: every OTHER status of a set that way. The fake used to drop that predicate
#: and keep the status itself among its "other" lanes.
_NOT_EQ = re.compile(r"\b(?:\w+\.)?(\w+)\s*<>\s*(?:CAST\(\s*)?:(\w+)\b", re.I)
#: ``(<a> = CAST(:p AS uuid) OR <b> = CAST(:p AS uuid))`` — a row addressed
#: from EITHER end, which is how `pm_task_links` is deleted (the caller may be
#: the source or the target). Read as the OR it is: the generic scanner ANDs the
#: predicates it finds, so without this the clause matches nothing and a route
#: that works in production looks broken here.
_EITHER_END = re.compile(
    r"\(\s*(?:\w+\.)?(\w+)\s*=\s*CAST\(:(\w+)\s+AS\s+uuid\)\s+OR\s+"
    r"(?:\w+\.)?(\w+)\s*=\s*CAST\(:(\w+)\s+AS\s+uuid\)\s*\)",
    re.I,
)
#: ``<col> IS [NOT] NULL``
_IS_NULL = re.compile(r"\b(?:\w+\.)?(\w+)\s+IS\s+(NOT\s+)?NULL", re.I)
#: WS-27bj — the tenant anchor on an org-wide vocabulary read: the root
#: project's own `organization_id`, read from `pm_projects` rather than taken as
#: a parameter (`core.vocabulary_scope`).
_PROJECT_TENANT_SUBSELECT = re.compile(
    r"SELECT\s+p\.organization_id\s+FROM\s+pm_projects\s+p", re.I
)
#: …and the union half, present only when the clause offers BOTH scopes.
_VOCABULARY_UNION = re.compile(
    r"project_id\s*=\s*CAST\(:root\s+AS\s+uuid\)\s+OR\s", re.I
)
#: ``<col> ILIKE :q``
_ILIKE = re.compile(r"(?:\w+\.)?(\w+)\s+ILIKE\s+:(\w+)", re.I)
#: ``<col> < now()`` — the date half of the `overdue` filter. Unmirrored until
#: WS-27q, which meant every `overdue` test was really only asserting the
#: status half and would have passed with the date comparison deleted.
_NOW_LT = re.compile(r"\b(?:\w+\.)?(\w+)\s*<\s*now\(\)", re.I)
#: WS-27ae: ``<col> <= :param`` — the delta feed's horizon. Distinct from
#: `_BOUND_LT` below, which requires `:` immediately after the `<` and so cannot
#: match `<=`; the two are told apart because the feed's whole boundary argument
#: is about which comparison is inclusive.
_BOUND_LTE = re.compile(r"\b(?:\w+\.)?(\w+)\s*<=\s*:(\w+)\b")
#: WS-27ae: the delta feed's KEYSET cursor —
#: ``(t.updated_at, t.id) > (:since_ts, CAST(:since_id AS uuid))``. Read as a
#: row comparison, not as two independent predicates: reading it loosely (`ts >`
#: OR `id >`) is exactly the mutation that reintroduces the boundary-second hole
#: this endpoint exists to close, so the mirror has to model the tuple.
_KEYSET_GT = re.compile(
    r"\((?:\w+\.)?(\w+),\s*(?:\w+\.)?(\w+)\)\s*>\s*"
    r"\(:(\w+),\s*CAST\(:(\w+)\s+AS\s+uuid\)\)",
    re.I,
)
#: ``<col> < :param`` — a bound strict-less-than (WS-27z's untouched-since
#: cutoff, and the `due_before` filter). The column must be a bare word right
#: before the `<`, so `coalesce(…) < :window_to` (handled by `_WINDOW_CMP`)
#: never matches, and `<=` never matches (`=` is not `:`).
_BOUND_LT = re.compile(r"\b(?:\w+\.)?(\w+)\s*<\s*:(\w+)\b")
#: WS-27q's calendar window: ``coalesce(<a>, <b>) < :window_to``. The captured
#: expression is what says WHICH interval endpoint the comparison is about, so
#: the mirror reads the SQL's coalesce order rather than assuming one.
_WINDOW_CMP = re.compile(
    r"coalesce\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*(<|>=)\s*:(window_to|window_from)",
    re.I | re.S,
)
#: WS-27t: ``l.source_task_id AS blocker`` — which END plays which ROLE. Read
#: rather than assumed, because swapping the two aliases points every arrow the
#: wrong way and a mirror that hard-codes the roles cannot see it.
_ALIASED_END = re.compile(
    r"l\.(source_task_id|target_task_id)\s+AS\s+(blocker|blocked)\b", re.I
)
#: WS-27t: which end is required to be inside the window.
_END_IN_WINDOW = re.compile(
    r"l\.(source_task_id|target_task_id)\s*=\s*ANY\(CAST\(:ids", re.I
)
#: The column a subquery restricts: ``t.project_id IN ( WITH RECURSIVE …``
_IN_SUBQUERY = re.compile(
    r"(?:\w+\.)?(\w+)\s+IN\s*\(\s*WITH\s+RECURSIVE\s+(\w+)", re.I
)

# ── The tenant predicate (WS-29b) ───────────────────────────────────────────
#
# Three shapes, and they must be told apart because all three say
# `organization_id`. Reading any of them as another is how a mirror agrees with
# a route that scoped the wrong table.

#: ``core._TENANT_PROJECTS_SQL`` — the unrestricted (`data:org:read`) clause,
#: which is the whole portfolio OF ONE ORGANIZATION.
_TENANT_PROJECTS = re.compile(
    r"SELECT id FROM pm_projects WHERE organization_id\s*=\s*CAST\(:vis_org", re.I
)
#: WS-64 OP-9 (D-OP-15): the tenant set leaves out every other member's
#: personal node. Read off the text, so a route that drops the line stops
#: being mirrored here.
_TENANT_PERSONAL = "personal_owner IS NULL OR lower(personal_owner) = :vis_email"
#: H-304: the unrestricted TASK clause ORs the assignee arm onto that set, so
#: the D63 hand-over reaches an admin who is the assignee. Read off the text,
#: so a route that drops the arm stops being mirrored here.
_TENANT_OR_ASSIGNEE = re.compile(
    r"SELECT id FROM pm_projects\s+WHERE organization_id\s*=\s*CAST\(:vis_org"
    r"[^()]*\)[^()]*"
    # WS-64 OP-9: the personal line may sit before the set closes.
    r"(?:\(personal_owner IS NULL OR lower\(personal_owner\)\s*=\s*:vis_email\)\s*)?"
    r"\)\s*OR EXISTS \(SELECT 1 FROM pm_task_assignees a\s+WHERE"
    r"\s+a\.task_id\s*=\s*\w+\.id\s+AND\s+lower\(a\.assignee\)\s*=\s*:vis_email",
    re.I,
)
def _personal_me(statement: str, args: dict) -> str | None:
    """The caller, when *statement* carries the OP-9 personal line, else None."""
    if _TENANT_PERSONAL not in statement:
        return None
    return str(args.get("vis_email") or "").lower()


#: The column that subquery restricts: ``t.root_project_id IN ( SELECT id FROM…``
_IN_TENANT_SUBQUERY = re.compile(
    r"(?:\w+\.)?(\w+)\s+IN\s*\(\s*SELECT id FROM pm_projects WHERE organization_id",
    re.I,
)
#: The grant closure's own tenant arm — ⚠️ the line that makes `subject = 'org'`
#: mean "everybody **in this organization**".
_CLOSURE_IS_TENANTED = re.compile(
    r"g\.organization_id\s*=\s*CAST\(:vis_org", re.I
)
#: ⚠️ And the closure's RECURSIVE step, read SEPARATELY from its seed step.
#: They are two predicates on two tables and a mirror that inferred one from
#: the other cannot see a mutant that deletes just the second — which is
#: exactly what happened, and this is the fix.
_DESCENT_IS_TENANTED = re.compile(
    r"p\.organization_id\s*=\s*CAST\(:vis_org", re.I
)
#: ``<alias>.organization_id = CAST(:vis_org AS uuid)`` — the tenant composed
#: ABOVE the grant closure, and the whole of the unrestricted task clause.
_ROW_TENANT = re.compile(
    r"\w+\.organization_id\s*=\s*CAST\(:vis_org\s+AS\s+uuid\)", re.I
)
#: The closure body, removed before looking for ``_ROW_TENANT`` — it contains
#: `g.organization_id`, and mistaking that for the outer AND would filter the
#: statement's own table by a predicate that is about the grant rows.
_CLOSURE_BODY = re.compile(
    r"WITH RECURSIVE granted AS.*?SELECT id FROM granted", re.I | re.S
)

#: The one organization this fake models. `organization` has exactly one seeded
#: row in the real schema (`slug='default'`), and every test that is not ABOUT
#: tenancy is written against that deployment.
DEFAULT_ORGANIZATION = "00000000-0000-4000-8000-0000000000aa"

#: Migration 161's trigger table, mirrored: ``table → (parent table, FK column)``.
#:
#: The DATABASE derives a child's `organization_id` from its parent on write, so
#: 43 INSERT sites in 16 modules did not have to grow a tenant argument. That
#: derivation has to happen here too, or every one of those inserts would land a
#: NULL and every scoped read of it would come back empty — which looks exactly
#: like the scoping working.
#:
#: Only the first parent is listed. The real trigger also declares SECOND
#: attachments (`pm_tasks.root_project_id`, `pm_task_links.target_task_id`,
#: `pm_view_task_positions.task_id`) whose job is to REFUSE a row straddling two
#: organizations. Those are a database constraint, and constraints are this
#: fake's stated blind spot — they are proved against a real Postgres.
_ORGANIZATION_PARENT: dict[str, tuple[str, str]] = {
    "pm_projects": ("pm_projects", "parent_project_id"),
    "pm_project_grants": ("pm_projects", "project_id"),
    "pm_task_statuses": ("pm_projects", "project_id"),
    "pm_task_types": ("pm_projects", "project_id"),
    "pm_task_counters": ("pm_projects", "project_id"),
    "pm_custom_fields": ("pm_projects", "project_id"),
    "pm_tags": ("pm_projects", "project_id"),
    "pm_recurrences": ("pm_projects", "project_id"),
    "pm_views": ("pm_projects", "project_id"),
    "pm_tasks": ("pm_projects", "project_id"),
    "pm_activities": ("pm_tasks", "task_id"),
    "pm_task_assignees": ("pm_tasks", "task_id"),
    "pm_task_watchers": ("pm_tasks", "task_id"),
    "pm_task_links": ("pm_tasks", "source_task_id"),
    "pm_task_attachments": ("pm_tasks", "task_id"),
    "pm_task_personal": ("pm_tasks", "task_id"),
    "pm_notifications": ("pm_tasks", "task_id"),
    "pm_view_task_positions": ("pm_views", "view_id"),
    # WS-27u. The wrapper's SECOND attachment (`duplicate_of_task_id`) is a
    # refuse-a-straddle constraint, which is this fake's stated blind spot.
    "pm_intake": ("pm_tasks", "task_id"),
    # WS-27ae. `pm_task_tombstones` is deliberately ABSENT: it has no live
    # parent (its task is gone), and migration 168 fills its tenant from the
    # deleted row inside the AFTER DELETE trigger `_delete` mirrors below.
    "pm_view_user_state": ("pm_views", "view_id"),
}


_SUBQUERY_RE = re.compile(r"\b(SELECT|WITH)\b", re.I)


def like_to_regex(pattern: str) -> re.Pattern[str]:
    """A SQL LIKE pattern → the regex it means, honouring the backslash escape.

    Written properly rather than as a `%`-strip-and-substring, because WS-27r's
    whole defect was that `_` and `%` are METACHARACTERS: a fake that treated
    the pattern as a literal substring would agree with both the escaped and
    the unescaped implementation, and the bug this exists to catch would be
    invisible here.
    """
    out = ["(?is)^"]
    escaped = False
    for char in pattern:
        if escaped:
            out.append(re.escape(char))
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "%":
            out.append(".*")
        elif char == "_":
            out.append(".")
        else:
            out.append(re.escape(char))
    out.append("$")
    return re.compile("".join(out))


def _strip_subqueries(where: str) -> tuple[str, list[str]]:
    """Split a WHERE into its top-level text and its subquery blocks.

    Only blocks that actually contain a subquery are removed. ``CAST(:id AS
    uuid)`` keeps its parentheses and stays in the remainder — stripping it too
    would leave ``id = CAST`` and every id predicate would silently stop
    matching, which is the failure mode where a fake quietly returns the wrong
    row instead of raising.

    The simple column predicates then run against the remainder only, so a
    column named inside an ``EXISTS`` over another table (``a.assignee``) can
    never be mistaken for a column of the row being filtered.
    """
    out: list[str] = []
    blocks: list[str] = []
    depth = 0
    current: list[str] = []
    for char in where:
        if char == "(":
            depth += 1
            if depth == 1:
                current = []
                continue
        elif char == ")":
            depth -= 1
            if depth == 0:
                block = "".join(current)
                if _SUBQUERY_RE.search(block):
                    blocks.append(block)
                else:
                    out.append(f"({block})")
                continue
        if depth == 0:
            out.append(char)
        else:
            current.append(char)
    return "".join(out), blocks


def _depth_zero(statement: str) -> str:
    """``statement`` with every parenthesised group blanked out.

    Index-preserving — every removed character becomes a space — so a match
    found in the result slices the ORIGINAL.
    """
    out: list[str] = []
    depth = 0
    for char in statement:
        if char == "(":
            depth += 1
            out.append(" ")
        elif char == ")":
            depth -= 1
            out.append(" ")
        else:
            out.append(" " if depth else char)
    return "".join(out)


def _where_clause(statement: str) -> str | None:
    """The OUTER query's WHERE clause, or ``None``.

    ⚠️ Located at parenthesis depth ZERO, not by a plain regex. A subquery in
    the SELECT list carries a WHERE of its own that comes FIRST in the text —
    ``tags.list_tags`` computes each tag's usage count that way — and a plain
    search hands back that one instead. Every predicate of the real query then
    reads as a predicate of the subquery's table (``t.root_project_id`` against
    a ``pm_tags`` row), so the mirror answers with **no rows at all** and the
    failure looks like a broken route rather than a mis-read statement.
    """
    match = _WHERE_RE.search(_depth_zero(statement))
    if match is None:
        return None
    return statement[match.start(1):match.end(1)]


def _values_exprs(statement: str) -> list[str]:
    """The expressions inside ``VALUES (...)``, in order, split on depth-1 commas.

    A balanced scan rather than a regex, because values are wrapped in
    ``CAST(... AS uuid)`` and a non-greedy ``\\((.*?)\\)`` stops inside the first
    cast — which produced one expression for a three-column insert and a row of
    NULLs. Expressions rather than bind names, because a column may be written
    as a **literal** (``is_system`` is a hard-coded ``false``), and dropping
    those would misalign every value after it.
    """
    head = statement.upper().find(" VALUES ")
    if head < 0:
        return []
    start = statement.find("(", head)
    if start < 0:
        return []
    depth = 0
    current: list[str] = []
    out: list[str] = []
    for char in statement[start:]:
        if char == "(":
            depth += 1
            if depth == 1:
                continue
        elif char == ")":
            depth -= 1
            if depth == 0:
                out.append("".join(current).strip())
                break
        if depth == 1 and char == ",":
            out.append("".join(current).strip())
            current = []
            continue
        current.append(char)
    return out


def _literal(expr: str) -> Any:
    """A VALUES expression that binds nothing → the value Postgres would store."""
    text_value = expr.strip()
    lowered = text_value.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    if lowered == "null":
        return None
    if lowered.startswith("now()"):
        return _now()
    if text_value.startswith("'") and text_value.endswith("'"):
        return text_value[1:-1]
    try:
        return int(text_value)
    except ValueError:
        return None


class _Result:
    """The slice of the SQLAlchemy result surface these routes use."""

    def __init__(self, rows: list[Any], scalar: Any = None,
                 rowcount: int | None = None):
        self._rows = rows
        self._scalar = scalar
        #: How many rows the statement AFFECTED — which is not always how many
        #: it returns. `ON CONFLICT DO NOTHING` hands back the row that was
        #: already there while affecting nothing, and `tags.register` reports
        #: "how many were created" straight off this number.
        self.rowcount = len(rows) if rowcount is None else rowcount

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None

    def first(self) -> Any:
        return self.fetchone()

    def fetchall(self) -> list[Any]:
        return list(self._rows)

    def scalar(self) -> Any:
        return self._scalar


def _now() -> datetime:
    return datetime.now(UTC)


#: ``RETURNING … (xmax = 0) AS inserted`` — true for a row the statement made,
#: false for a row the conflict arm found. Only a statement that asks gets it.
_INSERTED_FLAG = re.compile(r"\(\s*xmax\s*=\s*0\s*\)\s+AS\s+inserted", re.I)


def _returned(row: dict[str, Any], statement: str, *, inserted: bool) -> SimpleNamespace:
    """One row of an INSERT, with the ``inserted`` flag when the SQL asks."""
    flag = {"inserted": inserted} if _INSERTED_FLAG.search(statement) else {}
    return SimpleNamespace(**row, **flag)


#: Column defaults migration 145 declares. Kept here so a row read back after an
#: INSERT looks like Postgres would have returned it.
_DEFAULTS: dict[str, dict[str, Any]] = {
    "pm_projects": {
        "status": "active", "source": "manual", "parent_project_id": None,
        # Migration 196. False is the DEFAULT the table declares; the
        # factory below stamps true on a root, which is what the CHECK
        # requires and what the resolution walk terminates on.
        "owns_statuses": False,
        "position": None, "archived_at": None, "clickup_id": None,
        "clickup_kind": None, "task_prefix": None, "lead": None,
        "description": None,
        # Migration 147/191. NULL is a team project; `assert_move_keeps_privacy`
        # reads the column off every row it compares, so a seeded team project
        # must carry the NULL Postgres would have returned.
        "personal_owner": None,
        # Migration 215 / D63. NULL is a LIVE project, and every seeded row
        # must carry it for the same reason `personal_owner` does: the grant
        # closure reads the key off every row, and a row missing it would be
        # treated as sealed by `.get()` returning None only by luck of the
        # comparison, not by construction.
        "sealed_at": None,
        # WS-27z — migration 166's lifecycle policy. NULL = off, the default.
        "archive_after_months": None, "close_after_months": None,
        "timezone": "UTC",
    },
    "pm_project_grants": {},
    "pm_task_statuses": {"color": "gray", "position": 0, "is_default": False},
    # `is_epic` mirrors migration 168:230 (`NOT NULL DEFAULT false`). Absent
    # here, a seeded type reached `TypeModel.is_epic: bool` as None and 422'd.
    "pm_task_types": {"is_default": False, "is_system": False, "icon": None,
                      "color": None, "is_epic": False,
                      # WM-5: migration 516, `NOT NULL DEFAULT false`.
                      "is_goal": False},
    "pm_task_counters": {"last_value": 0},
    # WS-27bj — the two vocabularies no fake-backed suite reached until the
    # effective-vocabulary union gave them behaviour worth exercising here.
    # Mirrors migrations 156 and 155; `color` carries 156's own DEFAULT.
    "pm_tags": {"color": "gray", "description": None, "created_by": None},
    "pm_custom_fields": {
        "description": None, "field_type": "text", "options": [],
        "position": 0, "created_by": None,
    },
    "pm_tasks": {
        "source": "manual", "parent_task_id": None, "type_id": None,
        # WM-5: migration 516, a nullable link with no default.
        "goal_task_id": None,
        "description": None, "importance": None, "estimate_mins": None,
        "start_date": None, "due_at": None, "completed_at": None,
        "tags": [], "archived_at": None, "clickup_id": None,
        "clickup_synced_at": None, "task_number": 1,
    },
    "pm_task_assignees": {},
    "pm_task_watchers": {"created_by": None},
    "pm_task_links": {},
    "pm_activities": {"body": None, "meta": None, "task_id": None,
                      "project_id": None, "deleted_at": None},
    "pm_views": {"view_type": "list", "config": {}, "position": None},
    "pm_view_task_positions": {"group_key": None},
    # Composite key, no `id` column — the upsert path keys on (task_id,
    # member_email) via ON CONFLICT, which _insert already handles generically.
    "pm_task_personal": {
        "disposition": None, "next_action": None, "context": None,
        "energy": None, "time_estimate_mins": None, "is_two_minute": False,
        "defer_until": None, "clarified_at": None,
    },
    # WS-27u — migration 164's defaults, mirrored.
    "pm_intake": {
        "status": "pending", "snoozed_until": None,
        "duplicate_of_task_id": None, "source": None, "source_ref": None,
    },
}

#: Tables whose rows carry a BIGSERIAL the database would mint. Only the
#: activity spine has one today (migration 213); a second belongs here rather
#: than in a second mechanism.
_SERIAL_SEQ = frozenset({"pm_activities"})

_TIMESTAMPED = {
    "pm_projects", "pm_tasks", "pm_task_statuses", "pm_task_types",
    "pm_activities", "pm_views", "pm_intake", "pm_view_user_state",
    # WS-27bj. Both carry `updated_at NOT NULL DEFAULT now()` (155:63, 156:50),
    # and `update_row` stamps it on every write to them.
    "pm_tags", "pm_custom_fields",
}


class FakeProjectsDB:
    """An in-memory ``pm_*`` schema that answers the package's statements."""

    def __init__(self) -> None:
        #: The tenant every seeded `pm_*` row belongs to, and the answer this
        #: fake gives when a route asks the directory which organization the
        #: caller is in. Set it to ``None`` to model somebody with no
        #: ``app_user`` row; seed real ``app_user`` rows to model two tenants.
        self.organization_id: str | None = DEFAULT_ORGANIZATION
        self.tables: dict[str, list[dict[str, Any]]] = {}
        self.statements: list[str] = []
        #: ``(statement, params)`` in order — how a test proves a write happened
        #: with the values it expects rather than merely that a write happened.
        self.calls: list[tuple[str, dict[str, Any]]] = []
        #: What each `_tenant_session(...)` opened by `bind_db` was handed —
        #: `None` for the ambient form. WS-27aa's background paths must never
        #: appear here as `None`.
        self.bound_tenants: list[str | None] = []
        self.committed = 0
        self.closed = False
        #: Stands in for migration 213's sequence. Monotonic across the whole
        #: fake, exactly like a Postgres sequence, so two rows written in one
        #: "transaction" still order.
        self._seq = 0

    # seeding ------------------------------------------------------------
    def seed(self, table: str, **columns: Any) -> SimpleNamespace:
        row = {
            "id": columns.pop("id", str(uuid4())),
            **_DEFAULTS.get(table, {}),
            **columns,
        }
        # WS-29a — every `pm_*` table carries the tenant key (D-MT-3), so a
        # seeded row that lacked one would be invisible to every scoped read and
        # would make the whole suite red for the wrong reason. Derived from the
        # parent exactly as the database does. An explicit `organization_id=`
        # still wins: that is how the two-tenant tests place a row.
        if table.startswith("pm_") and row.get("organization_id") is None:
            row["organization_id"] = self.derive_organization(table, row)
        if table in _TIMESTAMPED:
            row.setdefault("created_at", _now() - timedelta(days=1))
            row.setdefault("updated_at", _now() - timedelta(days=1))
        # Migration 213's BIGSERIAL. Minted here because the real column is
        # minted by the database: a fake that left it None would sort every
        # activity into one undifferentiated tie, which is the state this
        # column exists to end.
        if table in _SERIAL_SEQ:
            self._seq += 1
            row.setdefault("seq", self._seq)
        self.tables.setdefault(table, []).append(row)
        return SimpleNamespace(**row)

    def rows(self, table: str) -> list[dict[str, Any]]:
        return self.tables.get(table, [])

    def derive_organization(self, table: str, row: dict[str, Any]) -> str | None:
        """One row's tenant, the way migration 161's trigger derives it.

        The parent's value, or — for a ROOT project, which has no parent — this
        fake's own organization, standing in for the value the application is
        required to supply. ``pm_activities`` is the one row that may hang off
        either a task or a project, so its second parent is tried too.
        """
        parent = _ORGANIZATION_PARENT.get(table)
        candidates = [parent] if parent else []
        if table == "pm_activities":
            candidates.append(("pm_projects", "project_id"))
        named_a_parent = False
        for parent_table, column in candidates:
            parent_id = row.get(column)
            if parent_id is None:
                continue
            named_a_parent = True
            for candidate in self.rows(parent_table):
                if str(candidate.get("id")) == str(parent_id):
                    return candidate.get("organization_id")
        # ⚠️ The fallback is for a row the APPLICATION must tenant itself, and
        # 161's trigger is explicit that it "does NOT invent a tenant": with a
        # NULL parent it returns NEW unchanged and `NOT NULL` refuses the insert.
        # Two rows are legitimately in that position — a ROOT project, and (since
        # WS-27bj) an ORG-WIDE vocabulary row with no `project_id` — and both are
        # required to pass the tenant explicitly.
        #
        # Handing them this fake's own organization instead made the mirror agree
        # with a route that had stopped passing one: an org-wide INSERT that
        # dropped the tenant kept its 61 green tests here and would have hit
        # `organization_id NOT NULL` against Postgres.
        if candidates and not named_a_parent and table != "pm_projects":
            return None
        return self.organization_id

    def _dispatch_ledger(self, statement: str, args: dict[str, Any]) -> _Result:
        """The three statements of the dispatch cap on `pm_agent_dispatch_runs`."""
        rows = self.tables.setdefault("pm_agent_dispatch_runs", [])
        if "AS open_dispatch_runs" in statement:
            return _Result([], scalar=sum(
                1 for r in rows
                if str(r["organization_id"]) == str(args.get("org"))
                and r["member"] == args.get("member") and r["closed_at"] is None
            ))
        if statement.startswith("INSERT"):
            rows.append({
                "run_id": str(args["run_id"]), "organization_id": args["org"],
                "member": args["member"], "agent": args["agent"],
                "task_id": str(args["task_id"]), "started_at": _now(),
                "closed_at": None, "close_state": None,
            })
            return _Result([])
        if statement.startswith("UPDATE"):
            hit = [r for r in rows
                   if r["run_id"] == str(args["run_id"]) and r["closed_at"] is None]
            for r in hit:
                r.update(closed_at=_now(), close_state=args["state"])
            return _Result([], rowcount=len(hit))
        raise AssertionError(f"the fake does not know this ledger statement: {statement}")

    def statements_touching(self, needle: str) -> list[str]:
        return [s for s in self.statements if needle in s]

    def activities(self, kind: str | None = None) -> list[dict[str, Any]]:
        """Timeline rows, with ``meta`` decoded.

        The stored value is the JSON **string** the route bound — which is
        faithful: raw ``text()`` over asyncpg hands jsonb back as a string too,
        which is why ``core.from_jsonb`` exists. Decoding it here lets a test
        read ``meta["from"]`` the way the API's own consumer does, instead of
        asserting against a serialization detail.
        """
        import json

        out: list[dict[str, Any]] = []
        for row in self.rows("pm_activities"):
            if kind is not None and row.get("type") != kind:
                continue
            copy = dict(row)
            if isinstance(copy.get("meta"), str):
                copy["meta"] = json.loads(copy["meta"])
            out.append(copy)
        return out

    # convenience scaffolding --------------------------------------------
    def seed_project(
        self, *, name: str = "Root", parent: str | None = None,
        subject: str | None = "org", **columns: Any,
    ) -> SimpleNamespace:
        """A project, its default status, and (optionally) one grant.

        ``subject=None`` seeds a project nobody has been granted — the shape
        every 404 test needs.
        """
        columns.setdefault("owns_statuses", parent is None)
        project = self.seed(
            "pm_projects", name=name, parent_project_id=parent,
            created_by="owner@fracktal.in", **columns,
        )
        if subject is not None:
            self.seed(
                "pm_project_grants", project_id=project.id, subject=subject,
                created_by="owner@fracktal.in",
            )
        return project

    def seed_in_space(
        self, *, name: str = "Root", subject: str | None = "org",
        space: str = "Company", **columns: Any,
    ) -> SimpleNamespace:
        """A project that sits in a fresh SPACE and keeps its own lanes.

        A space holds projects, not tasks (``core.assert_holds_tasks``,
        2026-10-26), so a test that creates, moves or captures a task needs a
        project under a root, not the root itself. The project owns its status
        set (migration 196), so lanes seeded on it are the lanes it uses. The
        ROOT is the space, so root-scoped rows (types, fields, the task
        counter) belong on ``project.parent_project_id``.
        """
        root = self.seed_project(name=space, subject=subject)
        columns.setdefault("owns_statuses", True)
        return self.seed_project(
            name=name, parent=root.id, subject=subject, **columns,
        )

    def seed_status(
        self, project_id: str, *, name: str = "To do", category: str = "todo",
        is_default: bool = True, position: int = 10,
    ) -> SimpleNamespace:
        return self.seed(
            "pm_task_statuses", project_id=project_id, name=name,
            category=category, is_default=is_default, position=position,
        )

    def seed_task(
        self, project_id: str, status_id: str, *, root: str | None = None,
        title: str = "A task", **columns: Any,
    ) -> SimpleNamespace:
        return self.seed(
            "pm_tasks", project_id=project_id, root_project_id=root or project_id,
            status_id=status_id, title=title, created_by="owner@fracktal.in",
            **columns,
        )

    # session surface ----------------------------------------------------
    async def commit(self) -> None:
        self.committed += 1

    async def close(self) -> None:
        self.closed = True

    def _workflow_owner_org(self, args: dict) -> list[Any]:
        """One workflow owner's organization, or NO ROW.

        No row is the answer for all three misses — the workflow is unknown,
        its owner is not in the directory, or the owner has no organization —
        because the caller must refuse identically in every one of them rather
        than sort them into a default.
        """
        owners = {
            str(w.get("id")): str(w.get("owner_email") or "").lower()
            for w in self.rows("workflows")
        }
        who = owners.get(str(args.get("wid") or ""))
        if who is None:
            return []
        for row in self.rows("app_user"):
            if str(row.get("email") or "").lower() == who:
                org = row.get("organization_id")
                return [SimpleNamespace(organization_id=org)] if org else []
        return []

    async def execute(self, sql: Any, params: dict | None = None) -> _Result:
        statement = " ".join(str(sql).split())
        args = dict(params or {})
        self.statements.append(statement)
        self.calls.append((statement, args))
        # A lock returns nothing that a route reads, and one process holds it.
        if "pg_advisory_xact_lock" in statement:
            return _Result([])
        # H-444 gap 1: the ledger of the dispatch cap (migration 575,
        # `agent_dispatch._OPEN_RUNS_SQL`, `_INSERT_RUN_SQL` and
        # `_CLOSE_RUN_SQL`). The fake skips the time window.
        # `test_projects_agent_dispatch_cap_r8.py` runs the real statements
        # on Postgres (R8).
        if "pm_agent_dispatch_runs" in statement:
            return self._dispatch_ledger(statement, args)
        # WS-39 SP-1: the cycle rows that a move can break
        # (`cycles.detach_moved_tasks`). A JOIN over three tables, and the
        # node form adds two walks. The fake holds no cycle, so no row. The
        # real queries run in `test_sprint_store_r8.py` (R8).
        if "AS cycle_node" in statement:
            return _Result([])
        # WS-SF SF-4b: the one report count (`relations.report_counts_sql`).
        # A recursive walk over three kinds of edge, which the generic WHERE
        # reader cannot parse. Fingerprinted on its own alias.
        if "AS report_root" in statement:
            return _Result(self._report_counts(statement, args))
        # WS-27aa's tenant source for the scheduled lifecycle sweep:
        # `workflows.owner_email` → `app_user.organization_id`
        # (`routes/workflows/service._workflow_organization`). Taught
        # explicitly — a JOIN is not a shape the generic WHERE reader can
        # parse — and fingerprinted on the JOIN itself, so a caller that stops
        # resolving through `app_user` stops being answered here.
        if "FROM workflows w JOIN app_user" in statement:
            return _Result(self._workflow_owner_org(args))
        # WS-29b's tenant lookup: `X-User-Email` → `app_user.organization_id`.
        # Answered from seeded `app_user` rows when a test has them — the
        # two-tenant tests do — and otherwise from this fake's single
        # organization, which is the deployment every other test is written
        # against. `self.organization_id = None` models a caller the directory
        # does not know, who then sees nothing because `column = NULL` is NULL.
        if "au.organization_id AS organization_id" in statement:
            who = str(args.get("email") or "").lower()
            for row in self.rows("app_user"):
                if str(row.get("email") or "").lower() == who:
                    return _Result([SimpleNamespace(
                        organization_id=row.get("organization_id"),
                    )])
            if self.rows("app_user") or self.organization_id is None:
                return _Result([])
            return _Result([SimpleNamespace(
                organization_id=self.organization_id,
            )])
        # WS-27k's assignee roll-up: one aggregate for a whole page of tasks,
        # rather than a query per card. Taught to the fake explicitly because
        # `GROUP BY` + `array_agg` is not a shape the generic WHERE reader can
        # parse — and an unparsed WHERE is an assertion here, deliberately, so
        # that a route which loses its filter cannot silently match every row.
        if "array_agg(assignee" in statement:
            wanted = {str(i) for i in (args.get("ids") or [])}
            grouped: dict[str, list[str]] = {}
            for row in self.tables.get("pm_task_assignees", []):
                task_id = str(row.get("task_id"))
                if task_id in wanted:
                    grouped.setdefault(task_id, []).append(str(row.get("assignee")))
            return _Result([
                SimpleNamespace(task_id=task_id, people=sorted(people))
                for task_id, people in grouped.items()
            ])
        # WS-55 EA-13d and EA-13e: the PR chip and the agent-worked flag that
        # `filters.attach_agent_state` now fills on every task row it hands
        # back. Both are page aggregates that the generic WHERE reader cannot
        # parse. The fake holds no pull request reference and no agent act, so
        # both answer with no row. The real queries run against Postgres in
        # `test_projects_pr_chip_r8.py` and `test_projects_agent_summary_r8.py`.
        if "PARTITION BY r.task_id" in statement or (
            "FROM unnest(CAST(:ids AS uuid[])) AS t(id)" in statement
        ):
            return _Result([])
        # WS-27ae's attachment roll-up: one aggregate over the exported ids,
        # the same page-aggregate shape as the assignee one above and taught
        # for the same reason. Fingerprinted on its own ALIAS rather than on
        # `pm_task_attachments`, which several statements name.
        if "count(*) AS files" in statement:
            return _Result(self._attachment_counts(args))
        # `tree._OWN_LIVE_TASKS_SQL` (2026-10-26): the live tasks on ONE node,
        # never its subtree. Fingerprinted on its own alias.
        if "AS own_live_tasks" in statement:
            pid = str(args.get("pid"))
            held = sum(
                1 for row in self.rows("pm_tasks")
                if str(row.get("project_id")) == pid and row.get("archived_at") is None
            )
            return _Result([SimpleNamespace(own_live_tasks=held)])
        # The tree's subtree roll-up (2026-09-23): per project, how many tasks
        # and how many are finished, for the sidebar's completion wheel.
        # `GROUP BY` is not a shape the generic WHERE reader can parse, so it
        # is taught here like the aggregates around it.
        #
        # ⚠️ Fingerprinted on `AS done` AND `GROUP BY t.project_id` together.
        # `count(*) AS total` alone looked specific and was not: the task
        # list pages on a count of the same name, so that fingerprint hijacked
        # every paginated read and 57 tests died at once. Exactly the
        # "merely *present* in the target" collision this file warns about
        # three aggregates above.
        #
        # 🔴 It is taught because `get_tree` is on the hot path of a dozen
        # hermetic tests that care nothing about counts. Without it every one
        # of them dies on `AttributeError: 'SimpleNamespace' has no attribute
        # 'total'` - a failure that names the wrong thing entirely.
        if "AS done" in statement and "GROUP BY t.project_id" in statement:
            return _Result(self._tree_progress_counts(args))
        # The two card-badge roll-ups, taught for the same reason as the
        # assignee one above: `GROUP BY` is not a shape the generic WHERE
        # reader can parse. Both fingerprints name a statement-specific ALIAS
        # rather than a table, because `pm_tasks` and `pm_task_links` each
        # appear in several statements and a fingerprint that is merely
        # *present* in the target is how the WS-27n audience-clause collision
        # happened.
        if "AS parent," in statement and "GROUP BY" in statement:
            return _Result(self._subtask_counts(statement, args))
        if "AS blocked," in statement and "GROUP BY" in statement:
            return _Result(self._blocker_counts(statement, args))
        # WS-27t's drawable edges. Fingerprinted on `AS blocker,` — the count
        # aggregate above uses `AS blocked,` and this one uses BOTH, so the
        # order of these two branches is load-bearing and the more specific
        # fingerprint has to be tested first.
        if "AS blocker," in statement:
            return _Result(self._window_links(statement, args))
        # WS-27r's ranked search. Three joins and a CASE — a shape the generic
        # WHERE reader cannot parse, and one where `:number IS NOT NULL` would
        # be mistaken for a column predicate and drop every row.
        if "END AS rank" in statement:
            return _Result(self._search_hits(statement, args))
        # WS-27v's audience: watchers ∪ assignees, a UNION the generic WHERE
        # reader cannot parse (it would filter watcher rows by the SECOND
        # SELECT's predicates too). Each arm is honoured ONLY when the
        # statement carries it — the `_select` convention — so an audience that
        # loses either arm loses it here as well and the fan-out test goes red.
        if "AS who" in statement and "pm_task_watchers" in statement:
            wanted = str(args.get("tid"))
            people: set[str] = set()
            if "watcher AS who" in statement:
                people |= {
                    str(r.get("watcher"))
                    for r in self.rows("pm_task_watchers")
                    if str(r.get("task_id")) == wanted
                }
            if "assignee AS who" in statement:
                people |= {
                    str(r.get("assignee"))
                    for r in self.rows("pm_task_assignees")
                    if str(r.get("task_id")) == wanted
                }
            return _Result([SimpleNamespace(who=w) for w in sorted(people)])
        # WS-27u's intake queue: a join the generic reader cannot parse, and an
        # OR over the wrapper's two queue states it must not try to. Answered
        # explicitly, every arm keyed off the statement like the inbox's.
        if "JOIN pm_intake i" in statement:
            found = self._intake_queue(statement, args)
            if re.search(r"SELECT\s+count\(\*\)", statement, re.I):
                return _Result([], scalar=len(found))
            offset = _OFFSET_RE.search(statement)
            if offset:
                found = found[int(args.get(offset.group(1), 0)):]
            limit = _LIMIT_RE.search(statement)
            if limit:
                found = found[: int(args.get(limit.group(1), len(found)))]
            return _Result(found)
        # WS-27ae — the delta feed's HORIZON read. It names no table (`_table`
        # would raise), and it deliberately asks the DATABASE for the instant
        # rather than computing it gateway-side, because the two clocks are not
        # the same one and `updated_at` comes from Postgres's.
        if "AS delta_horizon" in statement:
            # ⚠️ The LAG is read out of the statement, never assumed. A mirror
            # that answered a bare `now()` would agree with a route that had
            # dropped the horizon entirely — which is precisely the property
            # `test_the_horizon_withholds_the_most_recent_writes` exists to
            # pin.
            lag = re.search(r"interval '(\d+) seconds'", statement)
            return _Result([SimpleNamespace(
                delta_horizon=_now() - timedelta(seconds=int(lag.group(1)))
                if lag else _now(),
            )])

        # WS-27ae — one member's overlays for a project's views
        # (`views.list_views`). A subquery over `pm_views` the generic WHERE
        # reader cannot parse. Each arm is honoured ONLY when the statement
        # carries it, the `_select` convention: a route that dropped the
        # `member` predicate would start returning colleagues' arrangements
        # here too, and the privacy test goes red.
        if "FROM pm_view_user_state s" in statement:
            out = []
            wanted = str(args.get("member") or "").lower()
            scoped = (
                {
                    str(v["id"]) for v in self.rows("pm_views")
                    if str(v.get("project_id")) == str(args.get("pid"))
                }
                if "project_id = CAST(:pid AS uuid)" in statement else None
            )
            for row in self.rows("pm_view_user_state"):
                if ("lower(s.member) = :member" in statement
                        and str(row.get("member") or "").lower() != wanted):
                    continue
                if scoped is not None and str(row.get("view_id")) not in scoped:
                    continue
                out.append(SimpleNamespace(
                    view_id=row.get("view_id"), config=row.get("config"),
                ))
            return _Result(out)

        head = statement.split(None, 1)[0].upper()
        table = self._table(statement)
        if head == "INSERT":
            return self._insert(statement, table, args)
        if head == "UPDATE":
            return self._update(statement, table, args)
        if head == "DELETE":
            return self._delete(statement, table, args)
        return self._select(statement, table, args)

    def _table(self, sql: str) -> str:
        # ⚠️ At parenthesis depth ZERO, for the same reason `_where_clause` is:
        # a SELECT-list subquery names its own table first (`tags.list_tags`
        # counts usage out of `pm_tasks`), and reading that one means filtering
        # the wrong table and answering with no rows.
        match = _FROM_RE.search(_depth_zero(sql)) or _FROM_RE.search(sql)
        if match is None:  # pragma: no cover — every statement names a table
            raise AssertionError(f"fake could not find a table in: {sql}")
        return match.group(1)

    # page roll-ups ------------------------------------------------------
    def _categories(self) -> dict[str, str]:
        return {
            str(s["id"]): str(s.get("category") or "")
            for s in self.rows("pm_task_statuses")
        }

    def _tree_progress_counts(self, args: dict) -> list[SimpleNamespace]:
        """Per project: live tasks, delivered ones, and abandoned ones.

        ⚠️ **This mirrors the SHAPE the handler reads, not the counting rule.**
        `project_id`, `total`, `done`, `cancelled` - the four names
        `_open_and_done` takes off each row. Whether the SQL itself is right is
        fenced against a real Postgres in `test_projects_tree_progress.py`,
        because a hermetic fake agrees with whatever SQL it is handed (R8), and
        asserting the rule here would be asserting it against its own mirror.

        ⚠️ **`done` and `cancelled` read SEPARATE binds.** They were one bind
        (`closed`) until 2026-09-23, which is how the ring came to count an
        abandoned task as a delivered one. A fake still reading one bind would
        answer the new SQL with the old rule and report nothing wrong.
        """
        def ids_for(bind: str) -> set[str]:
            wanted = set(args.get(bind) or ())
            return {
                str(s["id"]) for s in self.rows("pm_task_statuses")
                if s.get("category") in wanted
            }

        done_ids = ids_for("done")
        abandoned_ids = ids_for("abandoned")
        per: dict[str, list[int]] = {}
        for task in self.rows("pm_tasks"):
            if task.get("archived_at"):
                continue
            entry = per.setdefault(str(task.get("project_id")), [0, 0, 0])
            entry[0] += 1
            status_id = str(task.get("status_id"))
            if status_id in done_ids:
                entry[1] += 1
            elif status_id in abandoned_ids:
                entry[2] += 1
        return [
            SimpleNamespace(
                project_id=pid, total=total, done=done, cancelled=cancelled,
            )
            for pid, (total, done, cancelled) in per.items()
        ]

    def _attachment_counts(self, args: dict) -> list[Any]:
        """WS-27ae — ``{task_id, files}`` per task, over the exported ids.

        A task with no attachments is ABSENT rather than zero, exactly as the
        `GROUP BY` produces: the export fills its own default, and a mirror
        that returned zeroes would hide a route that stopped doing so.
        """
        wanted = {str(i) for i in (args.get("ids") or [])}
        counts: dict[str, int] = {}
        for row in self.rows("pm_task_attachments"):
            task_id = str(row.get("task_id"))
            if task_id in wanted:
                counts[task_id] = counts.get(task_id, 0) + 1
        return [
            SimpleNamespace(task_id=task_id, files=total)
            for task_id, total in counts.items()
        ]

    def _subtask_counts(self, statement: str, args: dict) -> list[Any]:
        """``{parent, total, done}`` per parent, over the page's ids.

        Every clause is applied ONLY when the statement carries it, the
        ``_select`` convention: a mirror that filters unconditionally agrees
        with itself no matter what the route stops emitting, which is how a
        deleted WHERE clause survives a green suite.
        """
        wanted = {str(i) for i in (args.get("ids") or [])}
        closed = set(args.get("closed") or [])
        skips_archived = "t.archived_at IS NULL" in statement
        counts_closed = "FILTER (WHERE s.category = ANY(:closed))" in statement
        categories = self._categories()
        # D-PM-38 (B4) — the children are counted under the READER's
        # visibility. Applied only when the statement carries the closure,
        # the `_select` convention, so a roll-up that drops the clause counts
        # every child here too and the leak test goes red.
        scoped = "pm_project_grants" in statement
        visible = self.visible_project_ids(
            str(args.get("vis_email") or ""), list(args.get("vis_groups") or []),
            organization_id=(
                str(args.get("vis_org"))
                if _CLOSURE_IS_TENANTED.search(statement) else None
            ),
            descendant_organization_id=(
                str(args.get("vis_org"))
                if _DESCENT_IS_TENANTED.search(statement) else None
            ),
        ) if scoped else set()
        me = str(args.get("vis_email") or "").lower()
        assignee_escape = (
            "pm_task_assignees" in statement and "vis_email" in statement
        )
        grouped: dict[str, list[str]] = {}
        for task in self.rows("pm_tasks"):
            parent = str(task.get("parent_task_id") or "")
            if parent not in wanted:
                continue
            if skips_archived and task.get("archived_at") is not None:
                continue
            if scoped and str(task.get("project_id")) not in visible and not (
                assignee_escape and me in self._assignees_of(task.get("id"))
            ):
                continue
            grouped.setdefault(parent, []).append(
                categories.get(str(task.get("status_id")), "")
            )
        return [
            SimpleNamespace(
                parent=parent,
                total=len(found),
                done=(
                    sum(1 for c in found if c in closed)
                    if counts_closed else len(found)
                ),
            )
            for parent, found in grouped.items()
        ]

    def _search_hits(self, statement: str, args: dict) -> list[Any]:
        """WS-27r's ranked hits.

        Every clause honoured only when the statement carries it — including
        the visibility closure, so a search that loses it stops being scoped
        here too and the leak test goes red.
        """
        projects = {str(p["id"]): p for p in self.rows("pm_projects")}
        statuses = {str(x["id"]): x for x in self.rows("pm_task_statuses")}
        term = like_to_regex(str(args.get("term") or ""))
        prefix = like_to_regex(str(args.get("prefix") or ""))
        number = args.get("number")
        where = statement.split("END AS rank", 1)[-1].split("ORDER BY", 1)[0]
        # The text arm, word by word (2026-10-13): for each bound `q_w<i>`,
        # the COLUMNS the WHERE tests it against, read off the statement. A
        # route that drops the description from the arm drops it here too.
        word_columns: dict[str, list[str]] = {}
        for column, param in _ILIKE.findall(where):
            if param.startswith("q_w"):
                word_columns.setdefault(param, []).append(column)
        words = {p: like_to_regex(str(args.get(p) or "")) for p in word_columns}
        texted = bool(word_columns)
        exact = "t.task_number = CAST(:number AS bigint)" in where
        scoped = "pm_project_grants" in statement
        visible = self.visible_project_ids(
            str(args.get("vis_email") or ""), list(args.get("vis_groups") or []),
            organization_id=(
                str(args.get("vis_org"))
                if _CLOSURE_IS_TENANTED.search(statement) else None
            ),
            descendant_organization_id=(
                str(args.get("vis_org"))
                if _DESCENT_IS_TENANTED.search(statement) else None
            ),
        )
        skips_archived = "t.archived_at IS NULL" in statement
        # Same rule as everywhere else: the tenant is applied only when the
        # statement carries it. Search reaches every task in the app, so this is
        # the read where losing it costs the most.
        tenanted = bool(_ROW_TENANT.search(_CLOSURE_BODY.sub("", statement)))
        org = str(args.get("vis_org"))
        tenant_only = bool(_TENANT_PROJECTS.search(statement))
        # WS-27w's picker exclusion — applied ONLY when the statement carries
        # the clause, so a search that drops it stops excluding here too and
        # the four-class test goes red.
        excluded = (
            {str(i) for i in (args.get("excluded") or [])}
            if "NOT (t.id = ANY" in statement else set()
        )
        # WS-27u — search excludes the intake queue unless `include_triage`
        # formatted the predicate away. Keyed on the clause's own alias.
        parked = (
            {
                str(s["id"]) for s in self.rows("pm_task_statuses")
                if s.get("category") == "triage"
            }
            if "s_triage" in statement else None
        )

        found: list[Any] = []
        for task in self.rows("pm_tasks"):
            if str(task.get("id")) in excluded:
                continue
            if tenanted and str(task.get("organization_id")) != org:
                continue
            if parked is not None and str(task.get("status_id")) in parked:
                continue
            if tenant_only and str(task.get("project_id")) not in self.tenant_project_ids(
                    org, _personal_me(statement, args)):
                continue
            if scoped and str(task.get("project_id")) not in visible:
                continue
            if skips_archived and task.get("archived_at") is not None:
                continue
            title = str(task.get("title") or "")
            body = str(task.get("description") or "")
            numbered = number is not None and task.get("task_number") == number
            # D-PM-31: the text arm and the exact arm are alternatives, and
            # each is honoured only when the WHERE carries it. A route that
            # sent a number query through the text arm goes red here.
            text_of = {"title": title, "description": body}
            worded = texted and all(
                any(words[p].match(text_of.get(c, "")) for c in columns)
                for p, columns in word_columns.items()
            )
            if not (worded or (exact and numbered)):
                continue
            rank = (
                0 if numbered
                else 1 if prefix.match(title)
                else 2 if term.match(title)
                else 3 if words and all(w.match(title) for w in words.values())
                else 4 if term.match(body)
                else 5
            )
            # The snippet window, the SQL's way: the first needle the
            # description holds, `lead` characters back, `window` long.
            snippet: dict[str, Any] = {}
            if "snippet_raw" in statement and rank >= int(args.get("description_rank") or 99):
                lowered = body.lower()
                for needle in args.get("needles") or []:
                    at = lowered.find(str(needle).lower()) + 1
                    if at > 0:
                        start = max(at - int(args.get("snippet_lead") or 0), 1)
                        window = int(args.get("snippet_window") or 0)
                        snippet = {
                            "snippet_from": start,
                            "snippet_raw": body[start - 1:start - 1 + window],
                            "description_length": len(body),
                        }
                        break
            project = projects.get(str(task.get("project_id")), {})
            status = statuses.get(str(task.get("status_id")), {})
            found.append(SimpleNamespace(
                **task,
                project_name=project.get("name"),
                status_name=status.get("name"),
                category=status.get("category"),
                rank=rank,
                **snippet,
            ))

        # The tie-break is read off the statement, not assumed: `rank` alone
        # leaves ties in seeding order, which would agree with any tie-break
        # the route chose — including none.
        recent_first = "t.updated_at DESC" in statement
        found.sort(key=lambda r: str(r.id))
        if recent_first:
            found.sort(key=lambda r: _sortable(r.updated_at), reverse=True)
        found.sort(key=lambda r: r.rank)
        cap = int(args.get("cap") or len(found))
        return found[:cap]

    def _window_links(self, statement: str, args: dict) -> list[Any]:
        """The `blocks` edges with BOTH ends inside the page's ids.

        **Which column is the blocker and which columns are membership-tested
        are both read off the statement**, never assumed. Assuming them was a
        real mirror gap found by mutation: hard-coding `blocker=source` let a
        mutant swap the SQL's two aliases — an arrow drawn the wrong way round,
        the chart asserting the opposite sequence — with every test still green,
        and counting the membership tests rather than naming their columns let a
        mutant check the wrong end.
        """
        wanted = {str(i) for i in (args.get("ids") or [])}
        only_blocks = "l.link_type = 'blocks'" in statement
        roles = {role: column for column, role in _ALIASED_END.findall(statement)}
        checked = set(_END_IN_WINDOW.findall(statement))
        out: list[Any] = []
        for link in self.rows("pm_task_links"):
            if only_blocks and link.get("link_type") != "blocks":
                continue
            ends = {
                column: str(link.get(column) or "")
                for column in ("source_task_id", "target_task_id")
            }
            if any(ends[column] not in wanted for column in checked):
                continue
            out.append(SimpleNamespace(
                id=link.get("id"),
                blocker=ends.get(roles.get("blocker", ""), ""),
                blocked=ends.get(roles.get("blocked", ""), ""),
            ))
        return sorted(out, key=lambda r: str(r.id))

    def _intake_queue(self, statement: str, args: dict) -> list[Any]:
        """WS-27u's front-door queue: pending wrappers, plus snoozes past due.

        Every arm is applied ONLY when the statement carries it — the module
        docstring's rule, so a route that drops its visibility clause or its
        queue-state arm stops being filtered here and its test goes red. The
        reappearance is mirrored as the SQL means it: a comparison against
        now(), never a status flip, because nothing in the system wakes a
        snoozed row — it reappears by being read.
        """
        wrappers = {str(w.get("task_id")): w for w in self.rows("pm_intake")}
        scoped = "pm_project_grants" in statement
        me = str(args.get("vis_email") or "").lower()
        visible = self.visible_project_ids(
            me, list(args.get("vis_groups") or []),
            organization_id=(
                str(args.get("vis_org"))
                if _CLOSURE_IS_TENANTED.search(statement) else None
            ),
            descendant_organization_id=(
                str(args.get("vis_org"))
                if _DESCENT_IS_TENANTED.search(statement) else None
            ),
        )
        assignee_escape = (
            "pm_task_assignees" in statement and "vis_email" in statement
        )
        tenanted = bool(_ROW_TENANT.search(_CLOSURE_BODY.sub("", statement)))
        tenant_only = bool(_TENANT_PROJECTS.search(statement))
        org = str(args.get("vis_org"))
        skips_archived = "t.archived_at IS NULL" in statement
        wants_pending = "i.status = 'pending'" in statement
        reappears = "i.snoozed_until <= now()" in statement
        subtree = (
            self._subtree_ids(str(args.get("pid")))
            if "RECURSIVE sub" in statement else None
        )

        out: list[Any] = []
        for task in self.rows("pm_tasks"):
            wrap = wrappers.get(str(task.get("id")))
            if wrap is None:
                continue
            if tenanted and str(task.get("organization_id")) != org:
                continue
            if tenant_only and (
                str(task.get("project_id")) not in self.tenant_project_ids(
                    org, _personal_me(statement, args))
            ):
                continue
            if scoped and str(task.get("project_id")) not in visible and not (
                assignee_escape and me in self._assignees_of(task.get("id"))
            ):
                continue
            if skips_archived and task.get("archived_at") is not None:
                continue
            if subtree is not None and str(task.get("project_id")) not in subtree:
                continue
            state = wrap.get("status")
            queued = (wants_pending and state == "pending") or (
                reappears and state == "snoozed"
                and wrap.get("snoozed_until") is not None
                and _as_datetime(wrap["snoozed_until"]) <= _now()
            )
            if not queued:
                continue
            out.append(SimpleNamespace(
                **task,
                intake_id=wrap.get("id"),
                intake_status=state,
                intake_snoozed_until=wrap.get("snoozed_until"),
                intake_source=wrap.get("source"),
                intake_source_ref=wrap.get("source_ref"),
                intake_duplicate_of_task_id=wrap.get("duplicate_of_task_id"),
                intake_created_at=wrap.get("created_at"),
            ))
        out.sort(key=lambda r: (_sortable(r.intake_created_at), str(r.id)))
        return out

    def _report_counts(self, statement: str, args: dict) -> list[Any]:
        """SF-4b: for each root, itself and each task that reaches it.

        The edges are the merges, the duplicate rulings and the `duplicates`
        links, each arm only when the statement carries it. The visibility
        of the reader is applied to the root and to each step only when the
        statement carries the closure, so a count that drops the clause on a
        step counts the hidden report here too, and its test goes red."""
        org = str(args.get("vis_org"))
        me = str(args.get("vis_email") or "").lower()
        scoped = "pm_project_grants" in statement
        visible = self.visible_project_ids(
            me, list(args.get("vis_groups") or []),
            organization_id=(
                org if _CLOSURE_IS_TENANTED.search(statement) else None
            ),
            descendant_organization_id=(
                org if _DESCENT_IS_TENANTED.search(statement) else None
            ),
        ) if scoped else set()
        assignee_escape = (
            "pm_task_assignees" in statement and "vis_email" in statement
        )
        tenant_only = bool(_TENANT_PROJECTS.search(statement))
        tenant_projects = (
            self.tenant_project_ids(org, _personal_me(statement, args))
            if tenant_only else set()
        )
        tasks = {str(t.get("id")): t for t in self.rows("pm_tasks")}

        def same_org(row: dict) -> bool:
            return str(row.get("organization_id")) == org

        def opens(tid: str) -> bool:
            task = tasks.get(tid)
            if task is None or not same_org(task):
                return False
            project = str(task.get("project_id"))
            by_project = (
                (not tenant_only or project in tenant_projects)
                and (not scoped or project in visible)
            )
            return by_project or (assignee_escape and me in self._assignees_of(tid))

        edges: set[tuple[str, str]] = set()
        if "m.merged_into_task_id = v.id" in statement:
            edges |= {(tid, str(t["merged_into_task_id"])) for tid, t in tasks.items()
                      if t.get("merged_into_task_id") is not None and same_org(t)}
        if "i.status = 'duplicate'" in statement:
            for wrap in self.rows("pm_intake"):
                task = tasks.get(str(wrap.get("task_id")))
                if (task is not None and same_org(task)
                        and wrap.get("status") == "duplicate"
                        and wrap.get("duplicate_of_task_id") is not None
                        and task.get("archived_at") is not None
                        and task.get("merged_into_task_id") is None):
                    edges.add((str(wrap["task_id"]), str(wrap["duplicate_of_task_id"])))
        if "l.target_task_id = v.id AND l.link_type = 'duplicates'" in statement:
            for link in self.rows("pm_task_links"):
                if link.get("link_type") == "duplicates" and same_org(link):
                    edges.add((str(link["source_task_id"]), str(link["target_task_id"])))

        hops = int(args.get("report_hops") or 0)
        out: list[Any] = []
        for root in [str(i) for i in (args.get("report_ids") or [])]:
            if not opens(root):
                continue
            counted, frontier = {root}, {root}
            for _ in range(hops):
                frontier = {c for c, p in edges if p in frontier and opens(c)} - counted
                counted |= frontier
            out.append(SimpleNamespace(report_root=root, reports=len(counted)))
        return out

    def _blocker_counts(self, statement: str, args: dict) -> list[Any]:
        """``{blocked, blockers}`` counting only blockers that are still OPEN.

        Which end of the link is the blocked one is read off the statement
        rather than assumed, so reversing the SQL's direction reverses this
        mirror's answer instead of being invisible to it.
        """
        wanted = {str(i) for i in (args.get("ids") or [])}
        closed = set(args.get("closed") or [])
        blocked_col = (
            "target_task_id" if "l.target_task_id AS blocked" in statement
            else "source_task_id"
        )
        blocker_col = (
            "source_task_id" if "t.id = l.source_task_id" in statement
            else "target_task_id"
        )
        only_blocks = "l.link_type = 'blocks'" in statement
        skips_closed = "NOT (s.category = ANY(:closed))" in statement
        categories = self._categories()
        tasks = {str(t["id"]): t for t in self.rows("pm_tasks")}
        counted: dict[str, int] = {}
        for link in self.rows("pm_task_links"):
            blocked = str(link.get(blocked_col) or "")
            if blocked not in wanted:
                continue
            if only_blocks and link.get("link_type") != "blocks":
                continue
            blocker = tasks.get(str(link.get(blocker_col) or ""))
            if blocker is None:
                continue
            category = categories.get(str(blocker.get("status_id")), "")
            if skips_closed and category in closed:
                continue
            counted[blocked] = counted.get(blocked, 0) + 1
        return [
            SimpleNamespace(blocked=blocked, blockers=count)
            for blocked, count in counted.items()
        ]

    # verbs --------------------------------------------------------------
    def _insert(self, statement: str, table: str, args: dict) -> _Result:
        # The task counter is a read-modify-write in one statement; modelling it
        # as a plain insert would hand every task number 1 and hide a collision
        # the real UNIQUE(root_project_id, task_number) would have caught.
        if table == "pm_task_counters":
            rows = self.tables.setdefault(table, [])
            root = str(args.get("root"))
            for row in rows:
                if str(row.get("project_id")) == root:
                    row["last_value"] = int(row.get("last_value") or 0) + 1
                    return _Result([SimpleNamespace(**row)])
            row = {"project_id": root, "last_value": 1}
            rows.append(row)
            return _Result([SimpleNamespace(**row)])

        columns = [
            c.strip() for c in _INSERT_COLS_RE.search(statement).group(1).split(",")
        ]
        # A column NAMED in the INSERT takes the bound value even when that value
        # is None — Postgres applies a DEFAULT only to an omitted column, and
        # collapsing the two would hide "the route explicitly sent NULL".
        # `VALUES (CAST(:root AS uuid), :name, …)` binds by POSITION, not by
        # column name, so the statement's own bind order is the authority and a
        # same-named parameter is only the fallback.
        exprs = _values_exprs(statement)
        if len(exprs) == len(columns):
            values = {}
            for column, expr in zip(columns, exprs, strict=True):
                bound = _BOUND_RE.search(expr)
                values[column] = (
                    args.get(bound.group(1)) if bound else _literal(expr)
                )
        else:
            values = {c: args.get(c) for c in columns}

        # Task 6850: the key of `uq_pm_projects_personal_root` is an expression
        # with a predicate, and `_CONFLICT_RE` reads plain columns only.
        # `DO NOTHING RETURNING` gives no row for a key that is taken.
        personal_root = "ON CONFLICT (lower(personal_owner)) " in statement
        if personal_root and any(
            str(row.get("personal_owner") or "").lower() == values["personal_owner"].lower()
            and row.get("parent_project_id") is None
            for row in self.rows(table)
        ):
            return _Result([], rowcount=0)

        conflict = None if personal_root else _CONFLICT_RE.search(statement)
        if conflict:
            keys = [k.strip() for k in conflict.group(1).split(",")]
            for row in self.tables.setdefault(table, []):
                if all(str(row.get(k)) == str(values.get(k)) for k in keys):
                    updated = "DO UPDATE" in statement.upper()
                    if updated:
                        # ⚠️ Every NAMED column is applied, INCLUDING None.
                        #
                        # This filtered `if v is not None` until 2026-08-25, and
                        # that made the fake disagree with Postgres about the
                        # one operation nothing else can express: CLEARING a
                        # field. `SET col = EXCLUDED.col` with a NULL excluded
                        # value writes NULL; the fake kept the old value and
                        # returned 200, so "unset my defer date", "cancel this
                        # block" and "the delegation resolved" all passed their
                        # tests while doing nothing.
                        #
                        # It also contradicted this function's own INSERT path
                        # thirty lines up, which already documents the rule —
                        # a named column takes its bound value even when that
                        # value is None, because Postgres applies a DEFAULT only
                        # to an OMITTED column. `clean_payload` is built on that
                        # distinction (`exclude_unset`, deliberately not
                        # `exclude_none`), so a fake that erases it cannot see
                        # the difference between "leave it alone" and "clear it".
                        row.update(values)
                    # DO NOTHING affects nothing, so `rowcount` is 0 — the number
                    # `tags.register` reports as "created".
                    return _Result(
                        [_returned(row, statement, inserted=False)],
                        rowcount=1 if updated else 0,
                    )

        row = {"id": str(uuid4()), **_DEFAULTS.get(table, {}), **values}
        # Migration 161's `pm_organization_from_parent` trigger, mirrored: a
        # child row inserted without a tenant INHERITS its parent's rather than
        # being refused, which is what lets 43 INSERT sites stay unedited.
        if table.startswith("pm_") and row.get("organization_id") is None:
            row["organization_id"] = self.derive_organization(table, row)
        if table in _TIMESTAMPED:
            row.setdefault("created_at", _now())
            row.setdefault("updated_at", _now())
        # Migration 213's BIGSERIAL, on the INSERT path as well as `seed`.
        # Stamping it in only one of the two is what made the H-159 fix look
        # half-applied: `record_activity` writes through HERE, so every row
        # the test actually exercises had no `seq` and fell back into the tie.
        if table in _SERIAL_SEQ:
            self._seq += 1
            row.setdefault("seq", self._seq)
        self.tables.setdefault(table, []).append(row)
        return _Result([_returned(row, statement, inserted=True)])

    def _update(self, statement: str, table: str, args: dict) -> _Result:
        assignments = _SET_RE.search(statement)
        matched = self._matching(statement, table, args)
        for row in matched:
            for part in (assignments.group(1) if assignments else "").split(","):
                column, _, value = part.partition("=")
                column, value = column.strip(), value.strip()
                if not column or "." in column:
                    continue
                bound = _BOUND_RE.search(value)
                if bound:
                    row[column] = args.get(bound.group(1))
                elif value.lower().startswith("now()"):
                    row[column] = _now()
                elif value.lower() in ("false", "true"):
                    row[column] = value.lower() == "true"
        return _Result([SimpleNamespace(**r) for r in matched])

    def _delete(self, statement: str, table: str, args: dict) -> _Result:
        matched = self._matching(statement, table, args)
        self.tables[table] = [
            r for r in self.tables.get(table, []) if r not in matched
        ]
        # WS-27ae — migration 168's `trg_pm_tasks_tombstone`, mirrored for the
        # reason 161's tenant trigger is: the tombstone is written by the
        # DATABASE, so a fake that did not model it would make every delta test
        # about deletion pass against a route with no tombstone table at all.
        #
        # ⚠️ This mirrors the TRIGGER, not the cascade that also fires it. FKs
        # are this fake's stated blind spot, so deleting a `pm_projects` row
        # here leaves its tasks — and therefore writes no tombstones — where
        # Postgres would take both. `tests/live/live_ws27ae_delta.py` is what proves
        # the cascade path.
        if table == "pm_tasks":
            tombstones = self.tables.setdefault("pm_task_tombstones", [])
            known = {str(t.get("task_id")) for t in tombstones}
            for row in matched:
                if str(row.get("id")) in known:
                    continue
                tombstones.append({
                    "task_id": str(row.get("id")),
                    "project_id": row.get("project_id"),
                    "root_project_id": row.get("root_project_id"),
                    "task_number": row.get("task_number"),
                    "organization_id": row.get("organization_id"),
                    "deleted_by": None,
                    "deleted_at": _now(),
                })
        return _Result([SimpleNamespace(**r) for r in matched])

    def _select(self, statement: str, table: str, args: dict) -> _Result:
        # `WITH RECURSIVE status_chain AS (…)` — migration 196's ownership
        # walk (`core.status_owner_id`): the NEAREST node at or above this one
        # that carries `owns_statuses`.
        #
        # Answered explicitly for the reason the `chain` block below records. A
        # fall-through here returns no row, which the route turns into a 404,
        # so every status read in the suite would fail as "project not found" —
        # a plausible-looking answer to a question the fake cannot actually
        # answer. Note the CTE is deliberately named `status_chain` and not
        # `chain`, so the two dispatch separately rather than by accident.
        if re.match(r"^\s*WITH\s+RECURSIVE\s+status_chain\b", statement, re.I):
            pid = str(args.get("id") or "")
            seen: set[str] = set()
            while pid and pid not in seen:
                seen.add(pid)
                row = next(
                    (r for r in self.rows("pm_projects") if str(r["id"]) == pid),
                    None,
                )
                if row is None:
                    break
                if row.get("owns_statuses"):
                    return _Result([SimpleNamespace(id=pid)])
                pid = str(row.get("parent_project_id") or "")
            return _Result([])

        # `WITH RECURSIVE scope AS (…) SELECT id FROM scope` — the projects a
        # status switch would move (`core.status_scope_ids`): this node, plus
        # descendants, stopping AT any descendant that owns a set of its own.
        if re.match(r"^\s*WITH\s+RECURSIVE\s+scope\b", statement, re.I):
            start = str(args.get("pid") or "")
            found: list[str] = []
            queue = [start]
            seen = set()
            while queue:
                current = queue.pop(0)
                if not current or current in seen:
                    continue
                seen.add(current)
                found.append(current)
                for row in self.rows("pm_projects"):
                    if str(row.get("parent_project_id") or "") != current:
                        continue
                    # The stop condition, and it belongs on the CHILD: a node
                    # that owns a set is outside the blast radius, and so is
                    # everything under it.
                    if row.get("owns_statuses"):
                        continue
                    queue.append(str(row["id"]))
            return _Result([SimpleNamespace(id=i) for i in found])

        # `WITH RECURSIVE chain AS (…) SELECT bool_and(…)` — WS-27bg's
        # ancestor-runnable verdict (`core.is_runnable_with_ancestors`).
        #
        # Answered explicitly rather than left to fall through, because the
        # fall-through answer is `None` → False → "nothing is ever runnable",
        # which silently disables recurrence and agent dispatch across the whole
        # suite while every assertion still reads as a real refusal. That is the
        # hermetic-fake failure mode this file keeps re-learning: a fake that
        # cannot answer a query must not answer it *plausibly*.
        if re.match(r"^\s*WITH\s+RECURSIVE\s+chain\b", statement, re.I):
            pid = str(args.get("pid") or "")
            verdict: bool | None = None
            seen: set[str] = set()
            while pid and pid not in seen:
                seen.add(pid)
                row = next(
                    (r for r in self.rows("pm_projects") if str(r["id"]) == pid),
                    None,
                )
                if row is None:
                    break
                ok = (
                    str(row.get("status") or "active") == "active"
                    and row.get("archived_at") is None
                )
                verdict = ok if verdict is None else (verdict and ok)
                pid = str(row.get("parent_project_id") or "")
            return _Result([], scalar=verdict)

        # `WITH RECURSIVE anc AS (…) SELECT count(*) … kind = 'project'` —
        # migration 193's generation count, walked UP from a node. Answered
        # explicitly for the `chain` reason above: the fall-through is 0,
        # which reads as "at the root" and would silently pass every depth
        # check in the suite while the grammar refused nothing.
        if re.match(r"^\s*WITH\s+RECURSIVE\s+anc\b", statement, re.I):
            pid = str(args.get("pid") or "")
            generations = 0
            seen: set[str] = set()
            while pid and pid not in seen:
                seen.add(pid)
                row = next(
                    (r for r in self.rows("pm_projects") if str(r["id"]) == pid),
                    None,
                )
                if row is None:
                    break
                if str(row.get("kind") or "project") == "project":
                    generations += 1
                pid = str(row.get("parent_project_id") or "")
            return _Result([], scalar=generations)

        # `WITH RECURSIVE sub AS (… d …) SELECT coalesce(max(d), 0)` —
        # migration 193's subtree depth, walked DOWN. Checked BEFORE the
        # plain `sub` shape below, whose count answer would be a plausible
        # wrong number here (a node count is not a chain length).
        if re.match(r"^\s*WITH\s+RECURSIVE\s+sub\b", statement, re.I) and \
                re.search(r"coalesce\(max\(d\)", statement, re.I):
            by_parent: dict[str, list[dict]] = {}
            for row in self.rows("pm_projects"):
                by_parent.setdefault(
                    str(row.get("parent_project_id") or ""), [],
                ).append(row)

            def _depth(node_id: str, guard: frozenset[str]) -> int:
                if node_id in guard:
                    return 0
                row = next(
                    (r for r in self.rows("pm_projects")
                     if str(r["id"]) == node_id),
                    None,
                )
                if row is None:
                    return 0
                own = 1 if str(row.get("kind") or "project") == "project" else 0
                below = [
                    _depth(str(child["id"]), guard | {node_id})
                    for child in by_parent.get(node_id, [])
                ]
                return own + (max(below) if below else 0)

            return _Result([], scalar=_depth(str(args.get("pid") or ""), frozenset()))

        # `WITH RECURSIVE sub AS (…) SELECT count(*) FROM sub` — the subtree
        # size, asked by the project delete before it destroys anything. It does
        # not start with SELECT, so the generic count path never sees it and the
        # route would have reported zero.
        # `remove_my_area` asks for the child nodes and the tasks of a whole
        # subtree in one row (`AS nodes … AS tasks`). Answered explicitly.
        if re.match(r"^\s*WITH\s+RECURSIVE\s+sub\b", statement, re.I) and "AS nodes" in statement:
            subtree = self._subtree_ids(str(args.get("aid")))
            return _Result([SimpleNamespace(
                nodes=len(subtree) - 1,
                tasks=sum(
                    1 for t in self.rows("pm_tasks")
                    if str(t.get("project_id")) in subtree
                ),
            )])
        if re.match(r"^\s*WITH\s+RECURSIVE\s+sub\b", statement, re.I):
            subtree = self._subtree_ids(str(args.get("pid")))
            if re.search(r"SELECT\s+count\(\*\)\s+FROM\s+sub", statement, re.I):
                return _Result([], scalar=len(subtree))
            return _Result([SimpleNamespace(id=i) for i in sorted(subtree)])

        # The importer's existing-mapping read joins pm_projects to
        # pm_project_grants. The fake models no joins, so this shape is
        # answered explicitly rather than silently returning project rows with
        # no `subject` attribute — which is how a "no previous mapping" answer
        # would look identical to a broken query.
        # The personal inbox (147/§6.1) joins pm_tasks to its status, to the
        # caller's overlay row and to the project, and computes `is_mine` and
        # `assignee_count`. That is past what a text mirror can read, so the
        # shape is answered explicitly — like the mapping join below. The
        # DISCRIMINATOR is the overlay join, which no other statement carries.
        if "LEFT JOIN pm_task_personal p" in statement:
            return _Result(self._inbox_rows(statement, args))

        # Matched on the JOIN specifically: the visibility CTE also names both
        # tables, and a looser check short-circuited every scoped read.
        if "JOIN pm_project_grants g" in statement:
            return _Result([
                SimpleNamespace(
                    space_id=project.get("clickup_id"), subject=grant.get("subject"),
                )
                for project in self.rows("pm_projects")
                for grant in self.rows("pm_project_grants")
                if project.get("clickup_kind") == "space"
                and project.get("clickup_id")
                and str(grant.get("project_id")) == str(project.get("id"))
                and str(grant.get("subject") or "").startswith("group:")
            ])

        matched = self._matching(statement, table, args)
        if statement.upper().startswith("SELECT COUNT(*)"):
            return _Result([], scalar=len(matched))
        matched = self._ordered(statement, matched)
        matched = self._paged(statement, matched, args)
        rows = [SimpleNamespace(**r) for r in matched]

        # WS-27m — `tags.list_tags` computes each tag's usage as a correlated
        # subquery in the SELECT list, which no text mirror can read; answered
        # explicitly, the same convention as the personal inbox above.
        #
        # ⚠️ Counted against `:root`, mirroring the statement rather than the
        # row. An org-wide tag (WS-27bj) has no `project_id`, so a mirror that
        # correlated on the ROW would report every org-wide tag as used by 0
        # tasks — and would then agree with the very bug that scoping prevents.
        if "AS task_count" in statement:
            # ⚠️ WHAT the count correlates on is READ OFF THE STATEMENT, not
            # assumed. Computing it from `:root` regardless would make this
            # mirror agree with `t.root_project_id = g.project_id` too — and
            # that spelling reports every org-wide tag (WS-27bj: no project_id)
            # as used by 0 tasks, which is the number people decide merges on.
            # A mirror that answers the same for both spellings is a dead fence;
            # this one was dead until a mutant walked through it.
            correlates_on_row = "t.root_project_id = g.project_id" in statement
            for row in rows:
                scope = (
                    str(row.project_id) if correlates_on_row
                    else str(args.get("root"))
                )
                row.task_count = sum(
                    1 for task in self.rows("pm_tasks")
                    if str(task.get("root_project_id")) == scope
                    and task.get("archived_at") is None
                    and row.name in list(task.get("tags") or [])
                )
        return _Result(rows)

    # visibility ---------------------------------------------------------
    def visible_project_ids(
        self, email: str, groups: list[str],
        organization_id: str | None = None,
        descendant_organization_id: str | None = None,
    ) -> set[str]:
        """The grant closure: directly granted projects, plus their descendants.

        Deliberately computed the same way the SQL does — seeds, then descend —
        rather than by walking each project's ancestry, so a subtree granted
        without its parent resolves identically in both.

        ⚠️ ``organization_id=None`` means the STATEMENT carried no tenant arm,
        not "any tenant is fine". The caller reads that off the SQL, so a route
        (or the closure itself) that loses its tenant filter stops being scoped
        here too and the cross-tenant test goes red. Defaulting it to the fake's
        own organization would have made the leak invisible.

        ⚠️ The SEED step and the DESCENT step are told apart, and they are two
        separate arguments for that reason. Inferring the second from the first
        let a mutant delete the recursive term's tenant filter and survive a
        green suite — the descent is the arm that would matter most if the
        database's parent-consistency trigger were ever dropped.
        """
        wanted = {str(g).lower() for g in groups}
        # D63 (migration 215): a SEALED project leaves the closure, and so does
        # everything beneath it. Filtered on BOTH arms, exactly as the SQL does
        # — the seed reaches `pm_projects` through a JOIN, because a grant row
        # carries no `sealed_at`, and the descent filters again so the walk
        # cannot pass THROUGH a sealed Area into what hangs off it.
        #
        # ⚠️ Teaching the fake this is not bookkeeping. H-130 records what
        # happens when a fake disagrees with Postgres about the one thing a
        # feature exists for: `_ordered` honoured only the first ORDER BY key,
        # and the hermetic suite could not have caught the fix landing OR
        # failing. A fake that kept returning sealed projects would make every
        # future seal test pass for the wrong reason.
        sealed = {
            str(p["id"]) for p in self.rows("pm_projects")
            if p.get("sealed_at") is not None
        }
        # WS-64 OP-9 fix round 1 (D-OP-15): a personal node of somebody else
        # leaves the closure on BOTH arms, as the SQL does. A stray grant on
        # it seeds nothing, and the descent does not enter it.
        me = (email or "").lower()
        sealed |= {
            str(p["id"]) for p in self.rows("pm_projects")
            if p.get("personal_owner")
            and str(p.get("personal_owner")).lower() != me
        }
        seeds = {
            str(g.get("project_id")) for g in self.rows("pm_project_grants")
            if (
                organization_id is None
                or str(g.get("organization_id")) == organization_id
            )
            and str(g.get("project_id")) not in sealed
            and (
                g.get("subject") == "org"
                or str(g.get("subject") or "").lower() == (email or "").lower()
                or str(g.get("subject") or "").lower() in wanted
            )
        }
        out = set(seeds)
        changed = True
        while changed:
            changed = False
            for project in self.rows("pm_projects"):
                parent = project.get("parent_project_id")
                if descendant_organization_id is not None and (
                    str(project.get("organization_id"))
                    != descendant_organization_id
                ):
                    continue
                if str(project["id"]) in sealed:
                    continue
                if parent is not None and str(parent) in out and str(project["id"]) not in out:
                    out.add(str(project["id"]))
                    changed = True
        return out

    def tenant_project_ids(
        self, organization_id: str | None, me: str | None = None,
    ) -> set[str]:
        """Every project in one organization — the `data:org:read` answer.

        ⚠️ Sealed projects are excluded HERE TOO, and that is D63's point
        rather than a copy-paste. `data:org:read` is the widest grant in the
        product and the People Center holds it. The decision says an admin
        reading a departed colleague's private tasks "must never be an
        invisible act", and allows one door for it: owner-only and logged. An
        unrestricted answer that included sealed rows would BE that invisible
        act, handed to every HR admin by default.

        With *me* (the statement carries :data:`_TENANT_PERSONAL`), the set
        also leaves out every personal node whose owner is not *me* (WS-64
        OP-9, D-OP-15).
        """
        return {
            str(p["id"]) for p in self.rows("pm_projects")
            if str(p.get("organization_id")) == str(organization_id)
            and p.get("sealed_at") is None
            and (me is None or not p.get("personal_owner")
                 or str(p.get("personal_owner")).lower() == me)
        }

    def _subtree_ids(self, root_id: str) -> set[str]:
        out = {str(root_id)}
        changed = True
        while changed:
            changed = False
            for project in self.rows("pm_projects"):
                parent = project.get("parent_project_id")
                if parent is not None and str(parent) in out and str(project["id"]) not in out:
                    out.add(str(project["id"]))
                    changed = True
        return out

    def _inbox_rows(self, statement: str, args: dict) -> list[Any]:
        """The personal inbox's joined shape, computed in Python.

        Mirrors the SQL's own arms rather than restating them loosely: a task is
        mine if I am assigned OR its project is my personal one — and the second
        arm is the one that keeps a self-captured task visible after I clear my
        own name off it.

        The two optional clauses are keyed off the statement text, so a route
        that stops emitting them stops being filtered here too.
        """
        who = str(args.get("who") or "").lower()
        personal_projects = {
            str(p["id"]) for p in self.rows("pm_projects")
            if str(p.get("personal_owner") or "").lower() == who
        }
        statuses = {str(s["id"]): s for s in self.rows("pm_task_statuses")}
        overlay = {
            str(o["task_id"]): o for o in self.rows("pm_task_personal")
            if str(o.get("member_email") or "").lower() == who
        }

        # Each arm is applied ONLY when the statement carries it. Applying them
        # unconditionally is what let a mutant delete the personal-project arm
        # from the SQL with every test still green — the exact failure this
        # module's docstring warns about, caught by mutation rather than review.
        wants_assigned = "lower(a.assignee) = :who" in statement
        wants_personal = "lower(proj.personal_owner) = :who" in statement
        # WS-39 S6a — the third arm: a task I delegated away stays mine while
        # my overlay says I am waiting on it. Keyed off the statement like the
        # other two, so dropping the arm from the SQL drops it here.
        wants_waiting = "p.disposition = 'WAITING'" in statement
        # ⚠️ WS-29b's tenant, composed above both arms. Read off the statement
        # like everything else here: the inbox has no GRANT clause by design, so
        # this line is the ONLY thing standing between it and another
        # organization's task, and a mirror that applied it unconditionally
        # could not tell whether the route still emits it.
        tenanted = "t.organization_id = CAST(:vis_org AS uuid)" in statement
        org = str(args.get("vis_org"))

        # ⚠️ The archived predicate is a BIND now (WS-39 S3a-client), not a
        # literal, because the Archive view needed a source. Mirrored the same
        # way as everything else here — off the statement, then off the arg —
        # so a route that drops the bind stops being filtered here too, and the
        # test that notices is the one asserting the archive is empty.
        binds_archived = "t.archived_at IS NULL OR CAST(:archived AS boolean)" in statement
        with_archived = bool(args.get("archived")) if binds_archived else False
        # The singular read (`GET /my/tasks/{id}`) is the same query plus one
        # clause. Answering it through the same mirror is the point: a fake with
        # its own single-task path could agree with itself while the two routes
        # disagreed in Postgres.
        only_task = str(args.get("tid")) if "AND t.id = CAST(:tid AS uuid)" in statement else None

        # D-PM-38 — the roll-up counts only children the MEMBER can see
        # (`personal._CHILD_VISIBLE`, alias `c`). Honoured only when the
        # statement carries the clause on that alias, the `_select`
        # convention: a query that drops it counts every child here too, and
        # the My Tasks count test goes red.
        counts_visible = "c.project_id IN (" in statement
        child_closure = self.visible_project_ids(
            str(args.get("vis_email") or ""),
            list(args.get("vis_groups") or []),
            organization_id=args.get("vis_org"),
        ) if counts_visible else set()
        child_me = str(args.get("vis_email") or "").lower()

        def child_visible(c: dict) -> bool:
            if not counts_visible:
                return True
            if str(c.get("organization_id")) != str(args.get("vis_org")):
                return False
            return str(c.get("project_id")) in child_closure or (
                "a.task_id = c.id" in statement
                and child_me in self._assignees_of(c.get("id"))
            )

        out: list[Any] = []
        for task in self.rows("pm_tasks"):
            if task.get("archived_at") is not None and not with_archived:
                continue
            if only_task is not None and str(task.get("id")) != only_task:
                continue
            if tenanted and str(task.get("organization_id")) != org:
                continue
            assignees = self._assignees_of(task["id"])
            mine = overlay.get(str(task["id"]), {})
            # The WAITING arm is BOUNDED by the member's grant closure on the
            # task's root (S6a P0): mirrored through the same closure helper
            # the visibility clauses use, off the binds the route supplied.
            waiting_reaches = (
                wants_waiting and mine.get("disposition") == "WAITING"
                and str(task.get("root_project_id")) in self.visible_project_ids(
                    str(args.get("vis_email") or ""),
                    list(args.get("vis_groups") or []),
                    organization_id=args.get("vis_org"),
                )
            )
            reached = (wants_assigned and who in assignees) or (
                wants_personal and str(task.get("project_id")) in personal_projects
            ) or waiting_reaches
            if not reached:
                continue

            if _not_yet(statement, mine, task, args):
                continue
            if "lower(p.context) = :context" in statement:
                wanted = str(args.get("context") or "").lower()
                if str(mine.get("context") or "").lower() != wanted:
                    continue
            # WS-39 S6e — `?untriaged=true`: no STATED disposition of mine.
            # Keyed off the statement: `p.task_id IS NULL` alone means "no
            # row", and with `p.disposition IS NULL` beside it a row that
            # holds only a context or a planner block still counts.
            if "p.task_id IS NULL" in statement and mine:
                stated = mine.get("disposition") is not None
                if "p.disposition IS NULL" not in statement or stated:
                    continue
            # …and never from my own tree (`proj.personal_owner IS NULL`).
            if "proj.personal_owner IS NULL" in statement and str(
                task.get("project_id"),
            ) in personal_projects:
                continue
            # WS-39 S6e — `/my/led` narrows the fragment to the led projects.
            if "t.project_id = ANY(CAST(:led_ids AS uuid[]))" in statement:
                led_ids = {str(v) for v in (args.get("led_ids") or [])}
                if str(task.get("project_id")) not in led_ids:
                    continue

            status = statuses.get(str(task.get("status_id")), {})
            project = next(
                (
                    p for p in self.rows("pm_projects")
                    if str(p.get("id")) == str(task.get("project_id"))
                ),
                {},
            )
            out.append(SimpleNamespace(
                **task,
                # S6e — `proj.name AS project_name`, off the LEFT JOIN.
                project_name=project.get("name"),
                status_category=status.get("category", ""),
                p_disposition=mine.get("disposition"),
                p_next_action=mine.get("next_action"),
                p_context=mine.get("context"),
                p_energy=mine.get("energy"),
                # D77: no `p_time_estimate_mins` — the SQL stopped selecting
                # it, and a mirror that kept it would answer a retired column
                # as if it were read.
                p_is_two_minute=bool(mine.get("is_two_minute", False)),
                p_defer_until=mine.get("defer_until"),
                # The scheduled block (187, WS-39 S3a). ⚠️ Projected here
                # because the route reads `p_*` aliases: a fake that omits an
                # alias answers None, which reads as "no block" rather than as
                # "the fake does not know", and that is a green test for a
                # feature that does not work.
                p_scheduled_start=mine.get("scheduled_start"),
                p_scheduled_end=mine.get("scheduled_end"),
                p_flexible=mine.get("flexible"),
                p_is_hard_date=mine.get("is_hard_date"),
                p_actual_start=mine.get("actual_start"),
                p_actual_end=mine.get("actual_end"),
                # The matrix, the rank, Waiting-For and the clarified instant
                # (188, WS-39 S3a-server-2). Same warning as the block above,
                # and it now covers nine more columns: an omitted alias is not a
                # missing test, it is a PASSING one — `getattr(row, "p_x", None)`
                # answers None just as happily for "the member never set it" as
                # for "this fake has never heard of it".
                p_important=mine.get("important"),
                p_leveraged=mine.get("leveraged"),
                p_deep_work=mine.get("deep_work"),
                p_kept_mine=mine.get("kept_mine"),
                p_sort_key=mine.get("sort_key"),
                p_waiting_on=mine.get("waiting_on"),
                p_delegated_at=mine.get("delegated_at"),
                p_expected_by=mine.get("expected_by"),
                p_last_nudged_at=mine.get("last_nudged_at"),
                p_clarified_at=mine.get("clarified_at"),
                # The team's board column, by NAME (WS-39 S3a-client). Same
                # warning as the aliases above: omitted, it answers None, and
                # None is exactly what an un-staged task looks like.
                workflow_stage=status.get("name"),
                # The lane's stored colour, and each tag's registry colour
                # (continuity P3). Mirrors the correlated subquery: the task's
                # root and tenant, root-local over org-wide, NULL when no tag
                # has a registry row.
                status_color=status.get("color"),
                tag_colors=(
                    self._tag_colours(task)
                    if "tag_colors" in statement else None
                ),
                # Non-archived children only, mirroring the correlated
                # subquery — a mirror that counted every child would disagree
                # with Postgres precisely when somebody archives a subtask,
                # which is the only time the number is interesting.
                subtask_count=sum(
                    1 for c in self.rows("pm_tasks")
                    if str(c.get("parent_task_id") or "") == str(task["id"])
                    and c.get("archived_at") is None
                    and child_visible(c)
                ),
                # D-PM-38 — the closed children, the chip's "done" half. Only
                # when the statement selects it, so a query that drops the
                # column answers None here and the test that reads it fails.
                subtask_done=(
                    sum(
                        1 for c in self.rows("pm_tasks")
                        if str(c.get("parent_task_id") or "") == str(task["id"])
                        and c.get("archived_at") is None
                        and statuses.get(str(c.get("status_id")), {}).get(
                            "category",
                        ) in ("done", "cancelled")
                        and child_visible(c)
                    )
                    if "AS subtask_done" in statement else None
                ),
                assignee_count=len(assignees),
                is_mine=who in assignees,
                # D77 — the ARRAY subquery: everybody else on the task, in
                # assignment order (`assigned_at`, then the address).
                other_assignees=(
                    self._others_on(task["id"], who)
                    if "other_assignees" in statement else None
                ),
            ))
        return out

    def _tag_colours(self, task: dict) -> dict[str, str] | None:
        """The `tag_colors` subquery: lower(name) → the registry colour.

        The task's root arm first, the tenant's org-wide arm second, so a
        root-local row shadows an org-wide row of the same name. NULL (None)
        when no tag on the task has a registry row, as `jsonb_object_agg`
        answers over zero rows.
        """
        wanted = {str(t).lower() for t in (task.get("tags") or [])}
        root = str(task.get("root_project_id") or "")
        org = str(task.get("organization_id") or "")
        local: dict[str, str] = {}
        wide: dict[str, str] = {}
        for g in self.rows("pm_tags"):
            name = str(g.get("name") or "").lower()
            if name not in wanted:
                continue
            if g.get("project_id") is not None and str(g.get("project_id")) == root:
                local[name] = g.get("color")
            elif g.get("project_id") is None and str(g.get("organization_id") or "") == org:
                wide[name] = g.get("color")
        out = {**wide, **local}
        return out or None

    def _others_on(self, task_id: str, who: str) -> list[str]:
        """D77 — the ARRAY subquery: everybody else on the task, in
        assignment order (`assigned_at`, then the address)."""
        return [
            str(a.get("assignee")) for a in sorted(
                (a for a in self.rows("pm_task_assignees")
                 if str(a.get("task_id")) == str(task_id)
                 and str(a.get("assignee") or "").lower() != who),
                key=lambda a: (str(a.get("assigned_at") or ""),
                               str(a.get("assignee") or "")),
            )
        ]

    def _assignees_of(self, task_id: str) -> set[str]:
        return {
            str(a.get("assignee") or "").lower()
            for a in self.rows("pm_task_assignees")
            if str(a.get("task_id")) == str(task_id)
        }

    # predicate ----------------------------------------------------------
    def _matching(
        self, statement: str, table: str, args: dict,
    ) -> list[dict[str, Any]]:
        """The rows a statement's WHERE addresses.

        Split in two — subquery blocks, then plain column predicates — because
        the two read different halves of the clause and mixing them made one
        function nobody could follow. Either half may be the one that "saw" a
        readable clause; only if NEITHER did do we refuse.
        """
        rows = list(self.tables.get(table, []))
        where = _where_clause(statement)
        if where is None:
            return rows
        top, blocks = _strip_subqueries(where)

        rows, seen_sub = self._apply_subqueries(rows, table, blocks, where, args)
        rows, seen_top = self._apply_columns(rows, top, args)

        if not (seen_sub or seen_top):
            raise AssertionError(
                f"fake could not read the WHERE clause — refusing to match every "
                f"row of {table}: {statement}"
            )
        return rows

    def _apply_subqueries(
        self, rows: list[dict], table: str, blocks: list[str], where: str,
        args: dict,
    ) -> tuple[list[dict], bool]:
        seen = False

        # ── WS-27bj — the effective-vocabulary scope (`core.vocabulary_scope`)
        #
        # `org-wide ∪ root-local`, with the org arm anchored on the ROOT
        # PROJECT's tenant. Modelled as the UNION it is: the generic column
        # scanner would read `project_id = :root` and `project_id IS NULL` as an
        # AND and match nothing, so every vocabulary list would come back empty
        # and every test would fail for a reason that is not the code's.
        #
        # ⚠️ Keyed on the tenant subselect, never assumed. A route that keeps
        # `project_id = :root` and drops the org arm stops matching org-wide
        # rows here too, so the union tests go red rather than this mirror
        # inventing a feature the SQL no longer has.
        if any(_PROJECT_TENANT_SUBSELECT.search(b) for b in blocks):
            seen = True
            root = str(args.get("root"))
            root_org = next(
                (str(p.get("organization_id"))
                 for p in self.rows("pm_projects") if str(p.get("id")) == root),
                None,
            )
            in_tenant = [
                r for r in rows
                if root_org is not None
                and str(r.get("organization_id")) == root_org
            ]
            if any(_VOCABULARY_UNION.search(b) for b in blocks):
                rows = [
                    r for r in rows
                    if str(r.get("project_id")) == root
                    or (r.get("project_id") is None and r in in_tenant)
                ]
            else:
                # `core.org_wide_exists` and the org-wide re-read: the tenant
                # subselect without the union. `project_id IS NULL` and the
                # identity comparison are plain columns the scanner handles.
                rows = in_tenant

        # ⚠️ The tenant, composed ABOVE the grant closure (WS-29b). Read from
        # the statement with the closure's own body removed first, because that
        # body ALSO says `organization_id` and the two predicates are about
        # different tables.
        #
        # This is what scopes `load_visible_task`'s assignee escape hatch and
        # the whole of the unrestricted (`data:org:read`) task clause. Delete
        # either from the route and this stops applying, which is the point.
        if _ROW_TENANT.search(_CLOSURE_BODY.sub("", where)):
            seen = True
            org = str(args.get("vis_org"))
            rows = [r for r in rows if str(r.get("organization_id")) == org]

        # `data:org:read` — every project in ONE organization, grants ignored.
        if any(_TENANT_PROJECTS.search(b) for b in blocks):
            seen = True
            column_match = _IN_TENANT_SUBQUERY.search(where)
            column = column_match.group(1) if column_match else "id"
            tenant = self.tenant_project_ids(
                args.get("vis_org"), _personal_me(where, args))
            # H-304: the assignee arm, ORed onto the set. A second copy of the
            # set is the agent's narrowing (`core._narrow_for_agent`), an AND
            # over both arms, so it still binds the assignee arm.
            escape = bool(_TENANT_OR_ASSIGNEE.search(where))
            narrowed = len(_TENANT_PROJECTS.findall(where)) > 1
            me = str(args.get("vis_email") or "").lower()
            rows = [
                r for r in rows
                if str(r.get(column)) in tenant
                or (escape and not narrowed
                    and me in self._assignees_of(r.get("id")))
            ]

        # The grant closure — applied ONLY when the statement actually carries
        # the subquery. A route that loses its visibility clause therefore stops
        # being filtered here, and its 404 test fails.
        if any("pm_project_grants" in b for b in blocks):
            seen = True
            # ⚠️ And whether the CLOSURE is tenant-scoped is read off the
            # closure's own text, not assumed. `subject = 'org'` means
            # "everybody"; only `g.organization_id = :vis_org` makes it mean
            # "everybody in this organization". Assuming it were always there
            # is exactly how the leak §6 names would pass a green suite.
            visible = self.visible_project_ids(
                str(args.get("vis_email") or ""), list(args.get("vis_groups") or []),
                organization_id=(
                    str(args.get("vis_org"))
                    if _CLOSURE_IS_TENANTED.search(where) else None
                ),
                descendant_organization_id=(
                    str(args.get("vis_org"))
                    if _DESCENT_IS_TENANTED.search(where) else None
                ),
            )
            column_match = _IN_SUBQUERY.search(where)
            column = column_match.group(1) if column_match else "id"
            assignee_escape = any(
                "pm_task_assignees" in b and "vis_email" in b for b in blocks
            )
            me = str(args.get("vis_email") or "").lower()
            rows = [
                r for r in rows
                if str(r.get(column)) in visible
                or (assignee_escape and me in self._assignees_of(r.get("id")))
            ]

        # `WITH RECURSIVE sub` — a project-subtree filter, used by the task list,
        # the move re-stamp and the delete counts.
        if any("RECURSIVE sub" in b for b in blocks):
            seen = True
            subtree = self._subtree_ids(str(args.get("pid")))
            key = "id" if table == "pm_projects" else "project_id"
            rows = [r for r in rows if str(r.get(key)) in subtree]

        # EXISTS over pm_task_assignees with a non-visibility parameter: the
        # `?assignee=` list filter and /assigned-to-me.
        for block in blocks:
            if "pm_task_assignees" not in block or "vis_email" in block:
                continue
            bound = [b for b in _BOUND_RE.findall(block) if b != "tid"]
            if not bound:
                continue
            seen = True
            who = str(args.get(bound[-1]) or "").lower()
            rows = [r for r in rows if who in self._assignees_of(r.get("id"))]

        # WS-27u — the default-list exclusion: `NOT EXISTS` over a
        # triage-category status (`core.triage_exclusion_clause`). Applied only
        # when the statement carries the `s_triage` alias, so a surface that
        # drops the predicate — or silently drops `include_triage` — leaks the
        # queue here too and the exclusion tests go red.
        if any("s_triage" in b for b in blocks):
            seen = True
            parked = {
                str(s["id"]) for s in self.rows("pm_task_statuses")
                if s.get("category") == "triage"
            }
            rows = [r for r in rows if str(r.get("status_id")) not in parked]

        # ⚠️ WS-27k's POSITIVE category filter: `EXISTS (… s.category =
        # ANY(:categories))`. It has to be told apart from the two NEGATIVE
        # category clauses below, and it was not until WS-27ae — the branch
        # underneath matched any block naming `pm_task_statuses` and
        # `category`, so `?status_category=` was silently read as "hide closed
        # work". Every behavioural test in the tree happened to filter on
        # `todo`, where the two answers coincide; `status_category=done`
        # returned the OPEN tasks. Keyed on the bound parameter, which only
        # this clause carries.
        if any(":categories" in b for b in blocks):
            seen = True
            wanted_categories = set(args.get("categories") or [])
            by_category = {
                str(s["id"]) for s in self.rows("pm_task_statuses")
                if s.get("category") in wanted_categories
            }
            rows = [r for r in rows if str(r.get("status_id")) in by_category]

        # NOT EXISTS over pm_task_statuses — /assigned-to-me hiding closed work
        # (`IN ('done', 'cancelled')`) and the `overdue` filter's still-open
        # half (`= ANY(:closed)`). The triage predicate above and the positive
        # filter here name the same table, so both are excluded by their own
        # fingerprints and this branch keys on the closed vocabulary itself.
        if any(
            "pm_task_statuses" in b and "s_triage" not in b
            and ("'done', 'cancelled'" in b or ":closed" in b)
            for b in blocks
        ):
            seen = True
            closed = {
                str(s["id"]) for s in self.rows("pm_task_statuses")
                if s.get("category") in ("done", "cancelled")
            }
            rows = [r for r in rows if str(r.get("status_id")) not in closed]

        return rows, seen

    def _apply_columns(
        self, rows: list[dict], top: str, args: dict,
    ) -> tuple[list[dict], bool]:
        seen = False
        # Consumed FIRST and removed from `top`, or the generic scanner below
        # would read the two arms as an AND and match nothing.
        either = _EITHER_END.search(top)
        if either:
            seen = True
            a_column, a_param, b_column, b_param = either.groups()
            rows = [
                r for r in rows
                if str(r.get(a_column)) == str(args.get(a_param))
                or str(r.get(b_column)) == str(args.get(b_param))
            ]
            top = _EITHER_END.sub(" ", top)
        for column, param in _UUID_EQ.findall(top):
            seen = True
            rows = [r for r in rows if str(r.get(column)) == str(args.get(param))]
        for column, param in _LOWER_EQ.findall(top):
            seen = True
            want = str(args.get(param) or "").lower()
            rows = [r for r in rows if str(r.get(column) or "").lower() == want]
        for column, param in _ANY_UUID.findall(top):
            seen = True
            wanted_ids = {str(v) for v in (args.get(param) or [])}
            rows = [r for r in rows if str(r.get(column)) in wanted_ids]
        for column, params in _IN_CAST_LIST.findall(top):
            seen = True
            wanted_ids = {
                str(args.get(name)) for name in _CAST_PARAM.findall(params)
            }
            rows = [r for r in rows if str(r.get(column)) in wanted_ids]
        for column, param in _PLAIN_EQ.findall(top):
            seen = True
            rows = [r for r in rows if r.get(column) == args.get(param)]
        for column, literal in _LITERAL_EQ.findall(top):
            seen = True
            rows = [r for r in rows if str(r.get(column)) == literal]
        for column, param in _NOT_EQ.findall(top):
            seen = True
            rows = [r for r in rows if str(r.get(column)) != str(args.get(param))]
        for column, negated in _IS_NULL.findall(top):
            seen = True
            rows = [r for r in rows if (r.get(column) is not None) is bool(negated)]
        ilike = _ILIKE.findall(top)
        if ilike:
            seen = True
            # One group per bound parameter: a row must match EVERY parameter
            # in at least one of the columns that parameter is tested against
            # (`filters.text_match_clause` binds one per word, 2026-10-13).
            groups: dict[str, list[str]] = {}
            for column, param in ilike:
                groups.setdefault(param, []).append(column)
            for param, columns in groups.items():
                needle = str(args.get(param) or "").strip("%").lower()
                rows = [
                    r for r in rows
                    if any(needle in str(r.get(c) or "").lower() for c in columns)
                ]
        if re.search(r"\bAND\s+is_default\b", top, re.I):
            seen = True
            rows = [r for r in rows if r.get("is_default")]
        for column in _NOW_LT.findall(top):
            seen = True
            rows = [
                r for r in rows
                if r.get(column) is not None and _as_datetime(r[column]) < _now()
            ]
        # WS-27z — `<col> < :param` with SQL's NULL semantics (a NULL column
        # never matches). Datetimes compare as instants however they were
        # stored; anything else falls back to `_sortable`'s total order.
        for column, param in _BOUND_LT.findall(top):
            if param not in args:
                continue
            seen = True
            edge = args[param]
            if isinstance(edge, datetime):
                rows = [
                    r for r in rows
                    if r.get(column) is not None
                    and _as_datetime(r[column]) < edge
                ]
            else:
                rows = [
                    r for r in rows
                    if r.get(column) is not None
                    and _sortable(r.get(column)) < _sortable(edge)
                ]
        # WS-27ae — the delta feed's horizon (`<col> <= :param`). SQL's NULL
        # semantics: a NULL column never matches.
        for column, param in _BOUND_LTE.findall(top):
            if param not in args:
                continue
            seen = True
            edge = _as_datetime(args[param])
            rows = [
                r for r in rows
                if r.get(column) is not None and _as_datetime(r[column]) <= edge
            ]
        # WS-27ae — the delta feed's keyset cursor, modelled as the ROW
        # COMPARISON it is. The columns and the bound names are read off the
        # statement, so a route that compares the wrong pair — or drops the id
        # half back to a bare timestamp — changes this mirror's answer instead
        # of being invisible to it.
        keyset = _KEYSET_GT.search(top)
        if keyset and keyset.group(3) in args:
            seen = True
            ts_column, id_column, ts_param, id_param = keyset.groups()
            edge = (_as_datetime(args[ts_param]), str(args[id_param]))
            rows = [
                r for r in rows
                if r.get(ts_column) is not None
                and (_as_datetime(r[ts_column]), str(r.get(id_column))) > edge
            ]
        # WS-27q's calendar window. Applied ONLY when the statement carries the
        # bound, and each comparison is evaluated against the interval endpoint
        # the SQL's own `coalesce` order names — so swapping that order, which
        # is the mutation that turns "overlaps" back into "due inside", changes
        # this mirror's answer instead of being invisible to it.
        window = _WINDOW_CMP.findall(top)
        if window:
            seen = True
            for expr, operator, bound in window:
                edge = _as_datetime(args[bound])
                rows = [
                    r for r in rows
                    if _compare_window(_coalesced(r, expr), operator, edge)
                ]
        if re.search(r"\bTRUE\b", top, re.I):
            # The unrestricted (`data:org:read`) form of the visibility clause.
            # It is a readable clause that filters nothing, which is different
            # from a clause the fake failed to parse — hence `seen`, not a skip.
            seen = True
        return rows, seen

    def _ordered(self, statement: str, rows: list[dict]) -> list[dict]:
        # WS-27w's semantic status sort: category rank, then lane position,
        # then the `(created_at, id)` tiebreaker. The RANK ORDER is read off
        # the statement's own ARRAY literal rather than assumed, so a route
        # that reordered — or alphabetised — the vocabulary changes this
        # mirror's answer instead of being invisible to it.
        if "array_position" in statement and "s.category" in statement:
            literal = re.search(r"ARRAY\[([^\]]*)\]", statement)
            rank = [
                v.strip().strip("'")
                for v in (literal.group(1).split(",") if literal else [])
            ]
            reverse = bool(re.search(r"t\.id\s+DESC", statement, re.I))
            uses_position = "s.position" in statement
            statuses = {str(s["id"]): s for s in self.rows("pm_task_statuses")}

            def status_key(row: dict) -> tuple:
                status = statuses.get(str(row.get("status_id")), {})
                category = str(status.get("category") or "")
                return (
                    rank.index(category) if category in rank else len(rank),
                    _sortable(status.get("position")) if uses_position else 0,
                    _sortable(row.get("created_at")),
                    str(row.get("id")),
                )

            return sorted(rows, key=status_key, reverse=reverse)
        # Task 1792 — the ONE status lane order (`core.status_order_sql`):
        # `CASE [<alias>.]category WHEN '<stage>' THEN <n> … ELSE <n> END`, then
        # position, then name. The rank is read off the statement's own WHEN
        # pairs, as the branch above reads its ARRAY, so a route that reordered
        # the stages changes this mirror's answer too. Without this branch
        # `_ORDER_RE` read `CASE` as a column and kept the insert order.
        stage = re.search(
            r"ORDER\s+BY\s+CASE\s+(?:\w+\.)?category\s+"
            r"((?:WHEN\s+'\w+'\s+THEN\s+\d+\s+)+)ELSE\s+(\d+)\s+END",
            statement, re.I,
        )
        if stage:
            rank = {
                name: int(n)
                for name, n in re.findall(r"WHEN\s+'(\w+)'\s+THEN\s+(\d+)", stage.group(1), re.I)
            }
            other = int(stage.group(2))
            return sorted(
                rows,
                key=lambda r: (
                    rank.get(str(r.get("category") or ""), other),
                    r.get("position") is None,  # Postgres sorts NULL last
                    _sortable(r.get("position")),
                    str(r.get("name") or ""),
                ),
            )
        # WS-27ae — the delta feed's total order, `(<stamp>, <id>)` ascending.
        # It is the SAME pair the cursor encodes, so a mirror that ordered on
        # the stamp alone would break ties differently from Postgres and the
        # boundary cases would pass or fail by luck.
        pair = re.search(
            r"ORDER\s+BY\s+(?:\w+\.)?(\w+)\s+ASC\s*,\s*(?:\w+\.)?(\w+)\s+ASC",
            statement, re.I,
        )
        if pair:
            first, second = pair.groups()
            return sorted(
                rows,
                key=lambda r: (_sortable(r.get(first)), str(r.get(second))),
            )
        # Every key, not just the first (H-130). Applied innermost-LAST so
        # each key keeps its own direction: Python's sort is stable, so
        # sorting by the last key first and the first key last gives exactly
        # the SQL meaning, and a `DESC, ASC` pair no longer collapses into one
        # direction the way a single tuple key would.
        keys = _order_keys(statement)
        if len(keys) > 1:
            out = list(rows)
            for column, reverse in reversed(keys):
                out.sort(
                    key=lambda r, c=column: (r.get(c) is None, _sortable(r.get(c))),
                    reverse=reverse,
                )
            return out
        order = _ORDER_RE.search(statement)
        if order is None:
            return rows
        column = order.group(1)
        reverse = (order.group(2) or "ASC").upper() == "DESC"
        return sorted(
            rows,
            key=lambda r: (r.get(column) is None, _sortable(r.get(column))),
            reverse=reverse,
        )

    def _paged(self, statement: str, rows: list[dict], args: dict) -> list[dict]:
        offset = _OFFSET_RE.search(statement)
        if offset:
            rows = rows[int(args.get(offset.group(1), 0)):]
        limit = _LIMIT_RE.search(statement)
        if limit:
            rows = rows[: int(args.get(limit.group(1), len(rows)))]
        elif re.search(r"\bLIMIT\s+1\b", statement, re.I):
            rows = rows[:1]
        return rows


def _not_yet(statement: str, mine: dict, task: dict, args: dict) -> bool:
    """The tickler, mirrored off the statement: my own `defer_until` in the
    future, or — D77, `DEFERRED_CLAUSE` — the work's shared `start_date`
    after the bound `:today`, the member's own date (F5)."""
    if "p.defer_until IS NULL OR p.defer_until <= now()" in statement:
        deferred = mine.get("defer_until")
        if deferred is not None and _as_datetime(deferred) > _now():
            return True
    if "t.start_date <= CAST(:today AS date)" in statement:
        starts = task.get("start_date")
        today = str(args["today"])[:10]
        if starts is not None and str(starts)[:10] > today:
            return True
    return False


def _as_datetime(value: Any) -> datetime:
    """A stored `defer_until` as an aware instant, however it was written."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    parsed = datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _coalesced(row: dict, expression: str) -> datetime | None:
    """What one ``coalesce(...)`` from the window clause evaluates to.

    The argument ORDER is read off the SQL rather than assumed, because that
    order is the whole rule: `coalesce(start_date, due_at)` is the interval's
    start and `coalesce(due_at, start_date)` is its end, and a mirror that
    hard-coded either would agree with a route that swapped them.
    """
    for part in expression.split(","):
        column = "start_date" if "start_date" in part else "due_at"
        value = row.get(column)
        if value is not None:
            return _as_datetime(value)
    return None


def _compare_window(value: datetime | None, operator: str, edge: datetime) -> bool:
    """One window comparison, with SQL's NULL semantics.

    A task with neither date has no interval, so both comparisons are NULL and
    the row is not matched — the behaviour the endpoint relies on to keep
    undated tasks off the calendar without a clause anybody can see.
    """
    if value is None:
        return False
    return value < edge if operator == "<" else value >= edge


def _sortable(value: Any) -> Any:
    """A total order across the mixed types one column can hold in a fake."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, bool | int | float):
        return float(value)
    return str(value)


# ── Principals ──────────────────────────────────────────────────────────────

def projects_user(
    email: str = "owner@fracktal.in", *, features: str = "*",
) -> Any:
    """A caller holding ``feature:projects``.

    Built with the real ``build_access`` so the permission the routes are gated
    on is the one this principal actually resolves.
    """
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE, access=build_access([features]),
    )


def member_user(email: str) -> Any:
    """A colleague holding the feature but **not** ``data:org:read``.

    This is the principal every scoping test needs: without it a suite proves
    only that the owner (who holds ``*``) can see everything, which is true of
    an unscoped route too.
    """
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:projects"]),
    )


def page(number: int = 1, size: int = 50) -> Any:
    """A ``core.Page`` built without FastAPI, with the same defaults.

    ``_crm_fakes``' ``_params()`` convention: the parameter defaults in the
    signature are FastAPI ``Query`` objects, so a handler called directly must
    be handed a real one rather than left to resolve it.
    """
    from gateway.routes.projects.core import Page

    return Page(page=number, page_size=size)


def bind_db(monkeypatch: Any, fake: FakeProjectsDB, modules: tuple[Any, ...]) -> None:
    """Point each submodule's ``_tenant_session`` seam at ``fake``.

    Per-module and not per-package because each module imports the seam from
    ``core`` by name, so patching ``core`` alone would not reach them.

    H2 note: the real seam is ``acb_common.db.tenant_session`` — an async
    context manager that begins a transaction, issues ``SET LOCAL
    app.tenant_id`` and commits on exit. The fake mirrors only the SHAPE
    (``async with … as db``); transaction semantics stay out of the mirror
    exactly as ``commit``/``close`` no-ops did before, because what these
    tests pin is SQL behaviour, not the GUC plumbing —
    ``test_tenant_session.py`` owns that.

    ⚠️ One thing the mirror DOES record: the argument. ``fake.bound_tenants``
    collects what each ``_tenant_session(...)`` was opened with, so a test can
    assert an EXPLICIT tenant was passed (WS-27aa / H4) rather than the
    ambient no-argument form. A fake that swallowed the argument would agree
    with either, which is exactly the class of blindness the live harnesses
    exist for — ``tests/live/live_ws27aa.py`` proves the rows.
    """
    @asynccontextmanager
    async def _tenant_session(organization_id: str | None = None) -> Any:
        # Commit-on-clean-exit, exactly like the real wrapper — so "these
        # writes share one transaction" stays an OBSERVABLE fact
        # (`db.committed == 1`) rather than a comment, and a handler that
        # raises mid-block commits nothing here just as it commits nothing
        # against Postgres.
        fake.bound_tenants.append(organization_id)
        yield fake
        await fake.commit()

    async def _get_db() -> FakeProjectsDB:
        return fake

    for module in modules:
        if hasattr(module, "_tenant_session"):
            monkeypatch.setattr(module, "_tenant_session", _tenant_session)
        else:  # pragma: no cover — no Projects module is on `_get_db` today
            # Kept for the shape, not for a current caller: WS-27aa retired
            # the package's last unbound site (`agent_dispatch`, which now
            # takes its tenant off the event payload). A module that reappears
            # here is a new H4 exemption and needs the ratchet entry to match.
            monkeypatch.setattr(module, "_get_db", _get_db)


def silence_events(monkeypatch: Any, modules: tuple[Any, ...]) -> list[tuple[str, dict]]:
    """Capture ``core.emit`` calls instead of reaching the event bus.

    Returned list is ``(event_type, payload)`` in order, so a test can assert
    that a mutation announced itself — WS-27f's automation binding is built on
    these events, and a write that silently stops emitting would break it with
    every route test still green.
    """
    captured: list[tuple[str, dict]] = []

    async def _emit(event_type: str, payload: dict) -> None:
        captured.append((event_type, payload))

    for module in modules:
        # raising=False: only the modules that actually mutate import `emit`.
        # Demanding it everywhere would make adding a read-only module fail a
        # test that has nothing to do with it.
        monkeypatch.setattr(module, "emit", _emit, raising=False)
    return captured
