"""Projects · the task-list filter vocabulary (WS-27k).

Spec: ``project-docs/specs/project_management_app.md`` §11.2 item 3.

*"My open bugs in Ops, grouped by assignee"* is a daily question the board had
no way to answer. This is the filter half; grouping is presentation and lives in
the browser, over rows this module makes groupable.

**One builder, used by the list endpoint AND by saved views.** A saved view is
nothing but a stored set of these filters, so if the two had separate
implementations a view would eventually show a different set of tasks than the
same filters typed by hand — which is the one thing a *saved* view may not do.

**Every filter is a WHERE clause, never a post-filter in Python.** Pagination
happens in SQL; a filter applied after `LIMIT` would silently return short
pages, and "page 2 is empty but there are 40 more tasks" is the kind of bug
people work around for months instead of reporting.
"""

from __future__ import annotations

import functools
import json
import os
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from acb_auth import agent_oauth as _agent_oauth
from acb_common import get_settings
from acb_common.db import current_tenant
from fastapi import HTTPException
from gateway.routes.projects import due_day, limit_pause
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    EPIC_TYPE_NAME,
    is_system_label,
    task_visibility_clause,
    wire,
)
from gateway.routes.projects.due_day import overdue_sql
from gateway.routes.projects.milestone_rows import (
    TOP_OR_IN_MILESTONE,
    attach_milestone_for_agent,
)
from sqlalchemy import text

#: `pm_task_statuses.category`. Mirrored from the CHECK the migrations leave in
#: force (146, widened by 164's `triage` — WS-27u) and pinned by
#: `test_projects_filters`, which reads the LAST migration to constrain it.
STATUS_CATEGORIES: tuple[str, ...] = (
    "backlog", "todo", "in_progress", "done", "cancelled", "triage",
)

#: Categories that mean "this task is finished". Shared with
#: `core.CLOSING_CATEGORIES` in spirit; kept here as the *filter* vocabulary so
#: the SQL and the status-transition logic can be read independently.
CLOSED_CATEGORIES: tuple[str, ...] = ("done", "cancelled")

#: How many values one multi-valued filter may carry. A filter is a convenience;
#: an unbounded `IN` list is a way to hand the database a megabyte of literals.
MAX_MULTI = 100

#: The shortest text query either search surface will run (WS-27be).
#:
#: **It lives here, not in `search.py`, because there is one rule and two
#: readers.** `search.py` enforced this from the day it was written and the list
#: endpoint's `?q=` did not, so `GET /projects/tasks?q=a` was an unbounded
#: substring scan at the one surface nothing capped — the exact query the search
#: palette has always refused. `search.py` imports the constant from here (this
#: module is the one it already depends on, so the arrow only points one way);
#: two copies of a threshold is how they stop matching.
#:
#: **3, by D-PM-31** (owner, 2026-08-13; built 2026-10-06). `pg_trgm` extracts
#: whole trigrams from the pattern, and `%ab%` contains none — measured on 240k
#: rows, a 2-character term was a 168 ms full scan while a 3-character one is
#: 0.4 ms off `idx_pm_tasks_title_trgm` (migration 170). At 3, every accepted
#: text query is one the index can serve.
#:
#: ⚠️ **A task number is not text, and it passes at any length** (the owner's
#: exception, 2026-10-06). `#7` is an exact lookup on `task_number`, served by
#: `idx_pm_tasks_task_number` (migration 170), so the trigram reason does not
#: apply to it. :func:`task_number` decides what counts as one, and
#: :func:`short_text_query` is the one test both endpoints ask.
#:
#: Two other readers hold a copy, because they cannot import this: the chat tool
#: (`skill_projects/reads.py`) and the browser (`app/projects/lib/search.ts`).
#: `tests/unit/test_projects_search_minimum_lockstep.py` holds all three equal.
MIN_QUERY = 3


#: Whitespace at either end, plus U+FEFF. ``str.strip`` keeps U+FEFF and
#: JavaScript's ``trim`` drops it, so a pasted "\ufeff7" was a task number in
#: the browser and a 422 here. ``search.ts`` ``cleanQuery`` strips this set.
_EDGE_SPACE = re.compile(r"^[\s\ufeff]+|[\s\ufeff]+$")


def clean_query(raw: str) -> str:
    """A query with its edge whitespace (and U+FEFF) removed. The one trim
    the minimum rule reads, here and in the browser."""
    return _EDGE_SPACE.sub("", raw or "")


def task_number(raw: str) -> int | None:
    """``#42`` or ``42`` → 42, else ``None``.

    Bounded to what the column can hold: `task_number` is a BIGINT, and a
    forty-digit "number" is a phrase somebody typed, not a lookup. Without the
    bound it would also be an unbounded integer parse on user input.

    ASCII digits only. ``str.isdigit`` is also true for ``²``, and ``int("²")``
    raises, so without ``isascii`` a superscript answered a 500.
    """
    stripped = clean_query(clean_query(raw).lstrip("#"))
    if not (stripped.isascii() and stripped.isdigit()) or len(stripped) > 18:
        return None
    return int(stripped)


#: ``mt-`` and the first 8 hex digits of a task id: the ``short_id`` that
#: ``get_task`` gives, and the form a branch name carries (IDLE-1b, task 4234).
_SHORT_ID = re.compile(r"^mt-([0-9a-fA-F]{8})$")


def task_short_id(raw: str) -> str | None:
    """``mt-ca6db440`` → ``ca6db440`` (lower case), else ``None``.

    A short id is a lookup, like a task number. The route matches it against
    the start of the task id, inside the same visibility clause as every hit.
    """
    m = _SHORT_ID.match(clean_query(raw))
    return m.group(1).lower() if m else None


#: The parser of :func:`task_number`, by a second name. ``build_task_filters``
#: has a ``task_number`` parameter that hides the function inside it.
_parse_task_number = task_number


def short_text_query(term: str) -> bool:
    """True when ``term`` is text too short to search (D-PM-31).

    An empty term is not a query at all, and a task number passes at any
    length, so neither is "short".
    """
    return bool(term) and len(term) < MIN_QUERY and task_number(term) is None


def short_query_message(term: str) -> str:
    """The 422 detail for a short text query. The chat tool says the same
    sentence with the term in «guillemets», because it fences member text."""
    return (
        f"Give at least {MIN_QUERY} characters to search ('{term}' is"
        f" {len(term)}). A task number works at any length: #7."
    )


def split_csv(raw: str | None) -> list[str]:
    """``"a, b ,,c"`` → ``["a", "b", "c"]``.

    Blanks are dropped rather than becoming an empty-string filter value that
    matches nothing — a trailing comma is a typo, not a request for no results.
    """
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


def validate_categories(values: list[str]) -> list[str]:
    """Refuse a category the schema does not have.

    422 rather than an empty board: a client filtering on `in-progress`
    (hyphen) would otherwise see "no tasks" and conclude the project is empty.
    """
    unknown = [v for v in values if v not in STATUS_CATEGORIES]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown status category {unknown}. "
                   f"One of: {list(STATUS_CATEGORIES)}.",
        )
    return values


def like_escape(term: str) -> str:
    """Neutralise LIKE's metacharacters in a term a human typed (WS-27r).

    ⚠️ **This was a live defect, not a precaution for new code.** `_` matches
    any single character, so searching `task_id` also returned `taskXid` and
    `task-id` — and in a workspace where people search for identifiers all day,
    that is a steady drip of hits nobody asked for. `%` matches any run, so
    `50%` quietly meant `50`.

    Backslash first, or escaping it afterwards would double the backslashes
    this function has just introduced. Postgres' default LIKE escape is the
    backslash and the pattern is BOUND rather than interpolated, so
    `standard_conforming_strings` does not enter into it.
    """
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


#: The most words one text query matches one by one (owner request,
#: 2026-10-13). Words past this are ignored, so a pasted paragraph cannot
#: become a fifty-arm WHERE.
MAX_QUERY_WORDS = 8


def query_words(term: str) -> list[str]:
    """The words a text query must each find, in the order typed.

    **Why words and not the phrase.** Until 2026-10-13 both routes matched the
    query as ONE substring. "invoice approval" then missed a task whose
    description says "approval of the invoice", and the chat concluded that
    descriptions are not searched at all. Every word must still appear, in the
    title or in the description, so a phrase match is always a word match too:
    the change only widens.

    Words repeat case-insensitively only once. When no word reaches
    :data:`MIN_QUERY` (``"to do"``), the trigram index could serve none of
    them, so the whole term is the one word, which is the old phrase rule.
    """
    seen: dict[str, str] = {}
    for word in term.split():
        seen.setdefault(word.lower(), word)
    words = list(seen.values())[:MAX_QUERY_WORDS]
    if not any(len(word) >= MIN_QUERY for word in words):
        return [term]
    return words


def text_match_clause(
    term: str, *, alias: str = "t", param: str = "q",
) -> tuple[str, dict[str, str]]:
    """``(clause, params)``: every word of ``term`` is in the title or the
    description. The ONE text predicate, read by ``/projects/search`` and by
    the list endpoint's ``?q=`` alike, so the two cannot drift.

    Each arm is ``title ILIKE :w OR description ILIKE :w``, the shape the two
    trigram indexes of migration 170 serve. A word shorter than three letters
    cannot use a trigram, so the planner checks it as a filter on the rows the
    longer words found (``query_words`` keeps at least one long word).
    """
    arms: list[str] = []
    params: dict[str, str] = {}
    for i, word in enumerate(query_words(term)):
        key = f"{param}_w{i}"
        arms.append(f"({alias}.title ILIKE :{key} OR {alias}.description ILIKE :{key})")
        params[key] = f"%{like_escape(word)}%"
    return "(" + " AND ".join(arms) + ")", params


def parse_when(raw: str, *, field: str) -> datetime:
    """A query-string timestamp → a real ``datetime``.

    **Parsed here rather than left to Postgres.** ``CAST(:x AS timestamptz)``
    looks like it would take the string, but asyncpg infers the parameter's type
    from that cast and then refuses to encode a ``str`` at all — the query never
    reaches the database, and the endpoint answers 500. Binding a `datetime` is
    the only shape that works, so the parsing has to happen on this side.

    A value that is not a timestamp is a **422**: it is the client's mistake,
    and `due_before=tomorrow` deserves to be told so rather than to read as a
    server fault.

    A naive value is taken as UTC. ``due_at`` is a ``timestamptz``, and UTC is
    the frame this module works in, stated rather than left to whatever the
    connection's TimeZone happens to be.
    """
    try:
        parsed = datetime.fromisoformat(raw.strip())
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"'{raw}' is not a valid {field}. "
                   f"Expected an ISO 8601 date or timestamp, e.g. 2026-08-31 "
                   f"or 2026-08-31T17:00:00Z.",
        ) from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def build_task_filters(
    *,
    parent_task_id: str | None = None,
    status_id: str | None = None,
    status_category: str | None = None,
    assignee: str | None = None,
    assignees: str | None = None,
    unassigned: bool = False,
    overdue: bool = False,
    day_start: datetime | None = None,
    due_before: str | None = None,
    importance_gte: int | None = None,
    q: str | None = None,
    tags: str | None = None,
    tags_all: str | None = None,
    include_archived: bool = False,
    archived_only: bool = False,
    watching: bool = False,
    viewer: str | None = None,
    top_level: bool = False,
    milestone_children: bool = False,
    has_parent: bool | None = None,
    is_epic: bool | None = None,
    assigned: bool | None = None,
    updated_before: str | None = None,
    updated_after: str | None = None,
    created_after: str | None = None,
    title_prefix: str | None = None,
    type_id: str | None = None,
    type_name: str | None = None,
    task_number: int | None = None,
    organization_id: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """The WHERE fragments for one task query, and their bound parameters.

    Pure: no database, no request. That is what lets the same function serve the
    endpoint and a saved view, and lets the interesting claims — *which clauses
    exist at all* — be tested without a fake Postgres agreeing with itself.

    Every fragment addresses ``t`` (``pm_tasks``); the caller supplies the
    visibility clause and any project scoping, because those need a database
    round trip and a 404 decision this function must not make.
    """
    clauses: list[str] = []
    params: dict[str, Any] = {}

    if parent_task_id:
        clauses.append("t.parent_task_id = CAST(:parent AS uuid)")
        params["parent"] = parent_task_id

    if top_level:
        # D-PM-38. A view with `subtasks = hidden` sends this. It is a
        # PRESENTATION choice that the server applies, because paging is in
        # SQL: a client that dropped subtasks after `LIMIT` would draw short
        # pages. It is not in `VIEW_FILTER_KEYS`, because the view stores the
        # `subtasks` mode and the client turns that mode into this flag.
        # WS-39 EM-7: with `milestone_children`, a task of a milestone stays.
        # The route passes it only while the plan view is on for the org.
        if milestone_children:
            clauses.append(TOP_OR_IN_MILESTONE)
            params["milestone_type"] = EPIC_TYPE_NAME
        else:
            clauses.append("t.parent_task_id IS NULL")

    if status_id:
        clauses.append("t.status_id = CAST(:status_id AS uuid)")
        params["status_id"] = status_id

    categories = validate_categories(split_csv(status_category))[:MAX_MULTI]
    if categories:
        # Joined through the status row rather than stored on the task: the
        # category is the status's property, and denormalising it onto tasks
        # would need re-stamping every task whenever a lane is recategorised.
        clauses.append(
            "EXISTS (SELECT 1 FROM pm_task_statuses s "
            "        WHERE s.id = t.status_id AND s.category = ANY(:categories))"
        )
        params["categories"] = categories

    wanted = [a.lower() for a in split_csv(assignees)][:MAX_MULTI]
    if assignee and assignee.strip():
        wanted.append(assignee.strip().lower())
    if wanted:
        clauses.append(
            "EXISTS (SELECT 1 FROM pm_task_assignees a "
            "        WHERE a.task_id = t.id AND lower(a.assignee) = ANY(:assignees))"
        )
        params["assignees"] = sorted(set(wanted))

    if unassigned:
        # Compatible with an assignee filter on purpose — "assigned to Priya OR
        # to nobody" is not a question anyone asks, so the two together
        # correctly return nothing rather than being silently reconciled.
        clauses.append(
            "NOT EXISTS (SELECT 1 FROM pm_task_assignees a WHERE a.task_id = t.id)"
        )

    if watching:
        # WS-27bk §9.12.2 — "what am I watching", as a FILTER and not a fourth
        # lens. One task store, three lenses (D52/D53/D54): a watched-tasks
        # view would fork that, and it would not compose. As a filter it does —
        # "things I watch, in Ops, that are overdue" is one query.
        #
        # ⚠️ TWO PARAMETERS, ON PURPOSE. `watching` is the saved INTENT and
        # `viewer` is the identity that completes it. A view stores the first
        # and the endpoint supplies the second, so one shared board shows each
        # person their OWN subscriptions. Folding them into a single
        # `watched_by` address would pin one member's list into a view other
        # people open — and it would break `VIEW_FILTER_KEYS`, whose fence
        # asserts every savable key is a parameter of this function.
        #
        # ⚠️ A WATCH IS AN INTENT TO HEAR, NEVER A RIGHT TO SEE (WS-27v). This
        # clause is additive only: the endpoint's visibility clause still
        # applies, so a watcher who lost the project's grant sees nothing.
        # Filtering may narrow and must never widen.
        if not (viewer and viewer.strip()):
            # Asked to narrow to a person, and given none. Refusing is the only
            # honest answer — dropping the clause would silently return the
            # WHOLE board as though it were one person's subscriptions.
            raise HTTPException(
                status_code=422,
                detail="watching needs a signed-in viewer.",
            )
        # `lower()` on both sides because `watchable()` folds an address before
        # it is stored, so an unfolded parameter would match nothing.
        clauses.append(
            "EXISTS (SELECT 1 FROM pm_task_watchers w "
            "        WHERE w.task_id = t.id AND lower(w.watcher) = :viewer)"
        )
        params["viewer"] = viewer.strip().lower()

    if overdue:
        # Overdue means "past due AND still open". A finished task with a past
        # due date is not overdue, it is done — colouring it red forever is how
        # a board teaches people to ignore red. The date half is the one
        # rule (`due_day`): `day_start` is the reader's own, and a caller that
        # has none reads the UTC day.
        clauses.append(
            f"{overdue_sql()} AND NOT EXISTS ("
            "  SELECT 1 FROM pm_task_statuses s "
            "  WHERE s.id = t.status_id AND s.category = ANY(:closed))"
        )
        params["closed"] = list(CLOSED_CATEGORIES)
        params["day_start"] = day_start or due_day.day_start("UTC", datetime.now(UTC))

    if due_before:
        clauses.append("t.due_at < :due_before")
        params["due_before"] = parse_when(due_before, field="due_before")

    # MCP-G19a. The audit filters of the agent door. Each is optional, and
    # they combine with every filter above. `list_tasks` and `board_stats`
    # both call this builder, so a count and a list cannot disagree.
    if has_parent is True:
        clauses.append("t.parent_task_id IS NOT NULL")
    elif has_parent is False:
        clauses.append("t.parent_task_id IS NULL")
    if assigned is True:
        clauses.append(
            "EXISTS (SELECT 1 FROM pm_task_assignees aa WHERE aa.task_id = t.id)"
        )
    elif assigned is False:
        clauses.append(
            "NOT EXISTS (SELECT 1 FROM pm_task_assignees aa WHERE aa.task_id = t.id)"
        )
    if is_epic is not None:
        # The same rule as `core.is_epic_type`: the flag, or the system seed
        # type named Epic. A task with no type is not an epic.
        epic = (
            "EXISTS (SELECT 1 FROM pm_task_types ty WHERE ty.id = t.type_id"
            " AND (coalesce(ty.is_epic, false)"
            " OR (coalesce(ty.is_system, false) AND ty.name = 'Epic')))"
        )
        clauses.append(epic if is_epic else f"NOT {epic}")
    if updated_before:
        clauses.append("t.updated_at < :updated_before")
        params["updated_before"] = parse_when(updated_before, field="updated_before")
    if updated_after:
        clauses.append("t.updated_at >= :updated_after")
        params["updated_after"] = parse_when(updated_after, field="updated_after")
    if created_after:
        clauses.append("t.created_at >= :created_after")
        params["created_after"] = parse_when(created_after, field="created_after")
    if title_prefix and title_prefix.strip():
        clauses.append("t.title ILIKE :title_prefix")
        params["title_prefix"] = like_escape(title_prefix.strip()) + "%"
    # MCP-G19c. The type filters and the number of the agent door. They
    # combine with every filter above. A type is the property of a project,
    # so a type name can match a type in each project. The name form matches
    # them all, not case sensitive. The number is unique only in one root
    # project, so it can match one task in each root project.
    if type_id:
        try:
            params["type_id"] = str(uuid.UUID(type_id))
        except ValueError:
            raise HTTPException(
                status_code=422, detail="type_id is not a valid id.",
            ) from None
        clauses.append("t.type_id = CAST(:type_id AS uuid)")
    if type_name and type_name.strip():
        # EM-6. "Milestone" is the word of the system type "Epic" while the
        # plan flag holds *organization_id* (the bound tenant). The stored
        # name still matches, so "Epic" works, and an older team type named
        # "Milestone" comes back beside the system type.
        named = "lower(tn.name) = lower(:type_name)"
        if is_system_label(type_name, organization_id):
            named = f"({named} OR (coalesce(tn.is_system, false) AND tn.name = 'Epic'))"
        clauses.append(
            "EXISTS (SELECT 1 FROM pm_task_types tn WHERE tn.id = t.type_id"
            f" AND {named})"
        )
        params["type_name"] = type_name.strip()
    if task_number is not None:
        clauses.append("t.task_number = :task_number")
        params["task_number"] = task_number

    if importance_gte is not None:
        clauses.append("t.importance >= :importance_gte")
        params["importance_gte"] = importance_gte

    # WS-27be. A text query shorter than `MIN_QUERY` matches NOTHING rather than
    # being dropped — the same answer `/projects/search` has always given
    # (`{"rows": []}`, not a 422), now given by the list endpoint too.
    #
    # **Dropping the clause would be the worse bug.** A one-character `q` would
    # then return the whole board, so the client that sent it renders an
    # unfiltered list while believing it is filtered — a filter that silently
    # does not filter. `FALSE` keeps the contract "you asked for a substring
    # search and got the tasks that match it"; there are simply none, because we
    # will not run a substring scan that short.
    #
    # A literal, not a bound parameter: the planner constant-folds it into a
    # one-time filter and the query never touches `pm_tasks` at all, which is
    # the entire point.
    #
    # D-PM-31's exception: a query that is only a task number (`#7`, `7`) is
    # an exact lookup on `task_number`, at any length, and never a text scan.
    # The search route answers it the same way, so the two endpoints agree.
    term = clean_query(q or "")
    # `task_number` is also a parameter of this function (MCP-G19c), so the
    # parser is read through its module alias.
    number = _parse_task_number(term) if term else None
    if number is not None:
        clauses.append("t.task_number = :q_number")
        params["q_number"] = number
    elif short_text_query(term):
        clauses.append("FALSE")
    elif term:
        # Every word, in the title or the description (`text_match_clause`):
        # the same predicate `/projects/search` runs.
        match, match_params = text_match_clause(term)
        clauses.append(match)
        params.update(match_params)

    # WS-27m. TWO tag filters, because both questions get asked and one cannot
    # answer the other: `tags` is ANY (`&&` — "show me bugs or regressions"),
    # `tags_all` is ALL (`@>` — "the ones that are both"). Collapsing them into
    # one parameter would silently pick a meaning, and with three tags the two
    # answers differ by almost everything.
    #
    # Both use the array operators the GIN index on `pm_tasks.tags` (146) serves,
    # so a tag filter across an imported workspace is an index scan.
    wanted_any = split_csv(tags)[:MAX_MULTI]
    if wanted_any:
        clauses.append("t.tags && CAST(:tags_any AS text[])")
        params["tags_any"] = wanted_any

    wanted_all = split_csv(tags_all)[:MAX_MULTI]
    if wanted_all:
        clauses.append("t.tags @> CAST(:tags_all AS text[])")
        params["tags_all"] = wanted_all

    if archived_only:
        # ── The archive, as a place you can go ────────────────────────────
        #
        # `include_archived` answers "show me everything"; this answers "show
        # me what I filed". They are different questions and the second one is
        # the one somebody asks when they want a task BACK — mixed in with
        # every live task, an archived one is not findable.
        #
        # ⚠️ **Two booleans rather than one tri-state, and that is a wire
        # decision, not a modelling one.** `include_archived` is already on
        # four endpoints and inside saved views (`VIEW_FILTER_KEYS`), so
        # changing its type would break stored configs. Both are read HERE,
        # in one place, so no caller can compose them wrongly: `archived_only`
        # simply wins.
        #
        # ⚠️ This is the task's OWN archive flag. A task sitting in an
        # archived PROJECT is filed by its project, not by anybody choosing to
        # file it, so it does not belong in "things I archived" — and
        # unarchiving it here would not bring it back anyway. That is a
        # project-level act (`unarchive_node`).
        clauses.append("t.archived_at IS NOT NULL")
    elif not include_archived:
        clauses.append("t.archived_at IS NULL")
        # WS-27bg. A task is also out of the default reads when the PROJECT
        # holding it is filed — that is what "archive a project and its tasks"
        # means, and D-PM-26 says it must cost no `pm_tasks` write to mean it.
        #
        # The task's own project, with no ancestor walk: `archive_node` stamps
        # the whole subtree at write time precisely so this stays a plain
        # indexed join rather than a recursive CTE on every list read.
        #
        # Deliberately governed by the SAME `include_archived` flag rather than
        # a second one: "show me the archived things" is one question, and two
        # flags would make a caller who set the obvious one still miss half the
        # answer. ⚠️ Note this is the ARCHIVE axis only — a paused or stopped
        # project's tasks are still listed, because pausing files nothing
        # (D-PM-25's two axes). What paused changes is overdue, My Work and the
        # dated views, which is slice 3.
        clauses.append(
            "EXISTS (SELECT 1 FROM pm_projects p "
            "        WHERE p.id = t.project_id AND p.archived_at IS NULL)"
        )

    return clauses, params


#: The keys a saved view's `config.filters` may carry — exactly the arguments
#: `build_task_filters` accepts, minus the ones a view has no business pinning
#: (`parent_task_id` is navigation, not a filter).
VIEW_FILTER_KEYS: frozenset[str] = frozenset({
    "status_id", "status_category", "assignee", "assignees", "unassigned",
    "overdue", "due_before", "importance_gte", "q", "tags", "tags_all",
    "include_archived", "archived_only",
    # ⚠️ `watching`, NOT `watched_by`. The view stores the INTENT — "things I
    # watch" — and the endpoint resolves it to whoever is asking. Storing an
    # address instead would pin one person's subscriptions into a view other
    # people open, so a shared board would show them a colleague's list and
    # call it theirs. Same shape as `unassigned`: a boolean whose meaning is
    # completed by the caller.
    "watching",
})

#: What a board may group by. `status` is the board's own axis; the others are
#: what §11.2 asked for by name.
#:
#: ⚠️ `category` is the STAGE axis (§9.12.3), and it stopped being decoration
#: on 2026-09-06. The spec parked it as "value latent" because every root then
#: held exactly four statuses — one per stage — so grouping by stage drew the
#: same four columns as grouping by status. Migration 196 ended that: a
#: subproject may keep its own lanes, so one subtree can hold "Doing" and
#: "In progress" meaning the same thing. `category` is the only vocabulary two
#: sets share, which makes it the only axis that stays legible across them, and
#: the one every cross-project number in §9.12.7 will rest on.
#:
#: WS-55 EA-13e (EA3-43): ``agent`` groups by the agent state of a row. The
#: client draws the lanes from ``agent_state``, and a drop between two agent
#: lanes writes nothing, because a person does not set a run state.
GROUP_BY: tuple[str, ...] = (
    "status", "category", "assignee", "project", "importance", "tag", "agent",
    # WS-39 EM-7. The value stays valid with the flag off, so a saved view
    # does not lose its choice. The client then draws its default axis.
    "milestone", "none",
)

#: WS-27x — the field keys a view's `shown_fields` may name. Mirrors the
#: client vocabulary (`lib/shownFields.ts`), which is the single source the
#: table's columns and the chip gate read; this tuple is the server's copy so
#: a stored view cannot accumulate junk keys.
SHOWN_FIELDS: tuple[str, ...] = (
    # ⚠️ `type` added with WS-27bh, in the SAME change as the client's
    # `FIELD_KEYS`. `shownFields.ts` warns why: a key added on one side only
    # is "a preference the server silently strips on the next save" — the
    # member ticks Type, it draws, and their next saved view drops it.
    "status", "type", "source", "assignees", "start_date", "due_at", "importance",
    # WS-55 EA-13d: `pr`, the pull request chip, in the SAME change as the
    # client's `FIELD_KEYS` and the export's `FIELD_LABELS`.
    "subtasks", "blocked", "pr", "tags", "attachments", "estimate", "created_at",
)

#: D-PM-38 — how a view draws a subtask. `nested` puts it under its parent,
#: `separate` draws it as its own row or card with a "↳ Parent" line, and
#: `hidden` leaves it out (the list endpoint's `top_level`).
#:
#: ⚠️ **No default is stored.** Each surface owns its own default (the list is
#: nested, the board is separate), so writing one here would freeze today's
#: default into every stored view — `shown_fields`' rule. Mirrored by
#: `SUBTASK_MODES` in `app/projects/lib/grouping.ts`, and
#: `test_projects_filters` fails if the two differ.
SUBTASK_MODES: tuple[str, ...] = ("nested", "separate", "hidden")

#: Every top-level key :func:`normalise_view_config` can keep. Mirrored by
#: `VIEW_CONFIG_KEYS` in `app/projects/lib/grouping.ts`, whose `toConfig`
#: writes them. `test_projects_filters` fails if the two sets differ: a key
#: the client writes and this drops is a setting that a save loses (S3 found
#: `subtasks` in that state on the client side).
VIEW_CONFIG_KEYS: frozenset[str] = frozenset({
    "filters", "group_by", "sub_group_by", "collapsed_lanes",
    "show_empty_lanes", "shown_fields", "subtasks",
})

#: A project's custom fields ride the same list as ``custom.<field_key>`` —
#: the spelling ``patch_task`` already files a custom edit under. Checked by
#: SHAPE rather than against the registry: this function is pure, and a view
#: must survive its field being deleted after the save.
_CUSTOM_FIELD_PREFIX = "custom."


def normalise_view_config(config: Any) -> dict[str, Any]:
    """A stored view's config, reduced to what the board can actually apply.

    Unknown keys are DROPPED rather than rejected. A view is a saved preference
    written by an older client, and refusing to open one because it carries a
    key this version does not know would turn every deploy into a migration of
    everybody's saved views. Dropping is forgiving in the direction that keeps
    the board usable.

    A bad *value* is different from a bad key and is not silently coerced: an
    unknown `group_by` falls back to `status` because rendering must produce
    something, and that fallback is the board's own default rather than a guess.
    """
    if not isinstance(config, dict):
        return {"filters": {}, "group_by": "status"}
    raw = config.get("filters")
    filters = {
        key: value for key, value in (raw or {}).items()
        if key in VIEW_FILTER_KEYS
    } if isinstance(raw, dict) else {}
    group_by = config.get("group_by")
    out: dict[str, Any] = {
        "filters": filters,
        "group_by": group_by if group_by in GROUP_BY else "status",
    }
    # WS-27y — lane state rides the same config. The client's rules mirrored
    # exactly (grouping.ts `fromConfig`): a sub-axis equal to the main axis is
    # nonsense and is dropped, lane keys must be strings, and the flags are
    # stored only when they say something — so a lane-less view stays
    # byte-identical to one saved before lanes existed.
    sub = config.get("sub_group_by")
    if sub in GROUP_BY and sub != "none" and sub != out["group_by"]:
        out["sub_group_by"] = sub
        lanes = config.get("collapsed_lanes")
        if isinstance(lanes, list):
            kept = [key for key in lanes if isinstance(key, str)]
            if kept:
                out["collapsed_lanes"] = kept
        if config.get("show_empty_lanes") is True:
            out["show_empty_lanes"] = True
    # WS-27x — the shown-fields set. The client's rules mirrored exactly
    # (`shownFields.sanitizeShownFields`): a list of known field keys, with
    # unknown and non-string entries dropped and duplicates collapsed to the
    # first appearance. ABSENT (or not a list) stays absent — the default set
    # is the client's to apply, and writing it here would freeze today's
    # default into every stored view. An explicitly stored empty list is KEPT:
    # "every column hidden" is a choice, not the default.
    shown = config.get("shown_fields")
    if isinstance(shown, list):
        kept_fields: list[str] = []
        for key in shown:
            if not isinstance(key, str) or key in kept_fields:
                continue
            known = key in SHOWN_FIELDS or (
                key.startswith(_CUSTOM_FIELD_PREFIX)
                and len(key) > len(_CUSTOM_FIELD_PREFIX)
            )
            if known:
                kept_fields.append(key)
        out["shown_fields"] = kept_fields
    # D-PM-38. Kept only when it is one of the three words. Absent stays
    # absent, so the surface applies its own default.
    if config.get("subtasks") in SUBTASK_MODES:
        out["subtasks"] = config["subtasks"]
    return out


#: The keys ONE MEMBER's private overlay on a shared view may carry (WS-27ae /
#: P-28). Presentation only — deliberately **no filters**: a per-person filter
#: set would make one saved view mean two different task sets for two people,
#: which is precisely what a *shared* view may not do. What a member is allowed
#: to disagree about is how their own screen is arranged.
#:
#: ⚠️ **One exception, on purpose: `subtasks` (D-PM-38, spec §12.9).** It is
#: the one key here that can FOLD ROWS. `hidden` makes the client send
#: `top_level`, so two members of one shared view can see different rows. The
#: approved design remembers the setting for each member, so this is not a
#: leak of the rule above but a named exception to it. It only ever hides
#: subtasks, never adds a task, and a hidden subtask still counts in its
#: parent's chip, so the parent still says it has children. No other key may
#: follow it without a decision of its own.
VIEW_USER_STATE_KEYS: frozenset[str] = frozenset({
    "group_by", "sub_group_by", "collapsed_lanes", "show_empty_lanes",
    "shown_fields",
    # D-PM-38 — the exception named above. `hidden` folds subtask rows for
    # this member only. The list, the calendar, the export and (since S3)
    # the delta feed all take `top_level`, so a synced Hidden board stays
    # folded. `test_every_list_surface_declares_it` is the fence.
    "subtasks",
})


def normalise_view_user_state(config: Any) -> dict[str, Any]:
    """One member's overlay on a shared view, reduced to what it may say.

    ⚠️ **Not `normalise_view_config` with a different key set, and the
    difference is the whole point.** That function fills a DEFAULT (`group_by`
    falls back to `status`) because a view must always render something. An
    overlay must not: a key it does not carry means *"I have no opinion, use the
    view's"*, and a normaliser that injected `status` would make every member's
    first collapse silently re-group the board for themselves.

    So this is absent-preserving, and it shares the vocabulary — `GROUP_BY`,
    `SHOWN_FIELDS`, the custom-field prefix — with the shared parser rather than
    restating it. Unknown keys and bad values are dropped for
    `normalise_view_config`'s reason: an overlay written by a newer client must
    not make an older one refuse to open the view.
    """
    if not isinstance(config, dict):
        return {}
    out: dict[str, Any] = {}
    for axis in ("group_by", "sub_group_by"):
        value = config.get(axis)
        if value in GROUP_BY:
            out[axis] = value
    # A sub-axis equal to the main axis is nonsense — the same rule the shared
    # parser applies, and it has to be applied to the MERGED pair, so it is
    # checked here only when this overlay states both.
    if out.get("sub_group_by") is not None and out.get("sub_group_by") == out.get("group_by"):
        out.pop("sub_group_by")
    lanes = config.get("collapsed_lanes")
    if isinstance(lanes, list):
        # An explicit empty list is KEPT: "I have expanded every lane" is an
        # opinion, and dropping it would make the shared config's collapse
        # state reappear on the next load.
        out["collapsed_lanes"] = [key for key in lanes if isinstance(key, str)]
    if isinstance(config.get("show_empty_lanes"), bool):
        out["show_empty_lanes"] = config["show_empty_lanes"]
    shown = config.get("shown_fields")
    if isinstance(shown, list):
        kept: list[str] = []
        for key in shown:
            if not isinstance(key, str) or key in kept:
                continue
            if key in SHOWN_FIELDS or (
                key.startswith(_CUSTOM_FIELD_PREFIX)
                and len(key) > len(_CUSTOM_FIELD_PREFIX)
            ):
                kept.append(key)
        out["shown_fields"] = kept
    if config.get("subtasks") in SUBTASK_MODES:
        out["subtasks"] = config["subtasks"]
    return out


#: Assignees for a page of tasks, in ONE query.
#:
#: Not a subquery on the list itself (which would repeat a task per assignee and
#: break `LIMIT`), and emphatically not one query per row: an imported ClickUp
#: workspace is hundreds of tasks, and N+1 there is a board that takes a visible
#: second to paint.
_ASSIGNEES_SQL = """
SELECT task_id, array_agg(assignee ORDER BY assignee) AS people
  FROM pm_task_assignees
 WHERE task_id = ANY(CAST(:ids AS uuid[]))
 GROUP BY task_id
"""


#: Subtask progress and open-blocker counts for a page of tasks, in TWO queries.
#:
#: The same trade `_ASSIGNEES_SQL` makes and for the same reason: a board draws
#: these badges on every card, and asking per card is N+1 across an imported
#: workspace of hundreds. Aggregated over the page's ids rather than joined onto
#: the list itself, because a join would repeat the task row per child and break
#: `LIMIT`.
#:
#: ⚠️ **Children are counted under the READER's visibility (D-PM-38, B4).** The
#: chip read every child until 2026-09-26, and the task panel's progress
#: (`relations._SUBTASKS_SQL`) read only the visible ones. So a parent with a
#: child in an ungranted project drew "0/2" on the card and "0 of 1" in the
#: panel. The two now apply the same two rules: visible to the reader, and not
#: archived. `{visible}` is `core.task_visibility_clause`, formatted by the
#: caller of this SQL, never by a request.
_SUBTASK_COUNTS_SQL = """
SELECT t.parent_task_id AS parent,
       count(*) AS total,
       count(*) FILTER (WHERE s.category = ANY(:closed)) AS done
  FROM pm_tasks t
  JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE t.parent_task_id = ANY(CAST(:ids AS uuid[]))
   AND t.archived_at IS NULL
   AND {visible}
 GROUP BY t.parent_task_id
"""

#: The parents of a page of tasks, in ONE query (D-PM-38).
#:
#: ⚠️ **The visibility clause is the WHERE, not a column.** A parent the reader
#: cannot see returns no row at all, so its title never leaves the database.
#: Selecting every parent and masking the title in Python would put the title
#: in this process's memory and one careless edit away from the wire.
#:
#: `archived` is the parent's OWN flag. A parent in an archived project is
#: filed by its project, and the list's default reads already leave that out.
_PARENT_CONTEXT_SQL = """
SELECT t.id, t.task_number, t.title, t.archived_at
  FROM pm_tasks t
 WHERE t.id = ANY(CAST(:parent_ids AS uuid[]))
   AND {visible}
"""


def task_ref(task_number: Any) -> str | None:
    """``42`` → ``"#42"``. The reference the whole app draws (`card.taskRef`)."""
    return None if task_number is None else f"#{task_number}"


async def attach_parent_context(
    db: Any, vis: Any, rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fill each row's ``parent``, mutating and returning the list (D-PM-38).

    ``parent`` is ``None`` for a top-level task. For a subtask it is
    ``{id, ref, title, archived}`` when the reader can see the parent, and
    ``{hidden: True}`` when they cannot. The hidden form adds no id and no
    title. The child's own ``parent_task_id`` was on the wire before this, and
    it says only that the task HAS a parent, which is all a reader without a
    grant may learn.

    ONE query over the distinct parent ids, never one per row. A board of
    three hundred subtasks is the case this exists for.

    ``vis`` is the caller's `core.Visibility`, resolved from the session. It
    is never built from request input (R5).
    """
    for row in rows:
        row["parent"] = None
    wanted = sorted({
        str(r["parent_task_id"]) for r in rows if r.get("parent_task_id")
    })
    if not wanted:
        return rows
    found = (await db.execute(
        text(_PARENT_CONTEXT_SQL.format(visible=task_visibility_clause(vis))),
        {"parent_ids": wanted, **vis.params},
    )).fetchall()
    seen = {
        str(r.id): {
            "id": str(r.id),
            "ref": task_ref(r.task_number),
            "title": r.title,
            "archived": r.archived_at is not None,
        }
        for r in found
    }
    # H-444 gap 4: for a dispatched run, a hidden parent also drops its id.
    # The run reads only its tree, and an id is a fact about another task.
    agent = getattr(vis, "agent", None)
    run = agent is not None and bool(getattr(agent, "run_task", ""))
    for row in rows:
        parent = row.get("parent_task_id")
        if parent:
            row["parent"] = seen.get(str(parent), {"hidden": True})
            if run and str(parent) not in seen:
                row["parent_task_id"] = None
    return rows

async def hide_run_parents(
    db: Any, vis: Any, rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """What an outside agent may learn about the parent of a task. For a person,
    nothing. Each route that answers an agent with a task row calls this.

    H-444 gap 4. A read that returns a task row with no parent context (the
    single read, the PATCH answer) calls this. For a run, a parent out of the
    run's reach then drops its id.

    WS-39 EM-14a (§13.10.12, rule 3). For each outside agent the rows first get
    the mark of a hidden milestone (``attach_milestone_for_agent``), and the
    edge then shows no id of it. At most one query for the page, none while the
    plan flag is off, and none for a page with no subtask.
    """
    await attach_milestone_for_agent(db, vis, rows)
    agent = getattr(vis, "agent", None)
    if agent is None or not getattr(agent, "run_task", ""):
        return rows
    return await attach_parent_context(db, vis, rows)


def open_block_sql(link: str, blocker_status: str) -> str:
    """The ONE SQL text of an open ``blocks`` link: the link *link* is a
    ``blocks`` link, and the status *blocker_status* of its SOURCE task is not
    in a closed category. A finished blocker blocks nothing (WS-27p).

    ``blocked_by_count`` (:data:`_BLOCKER_COUNTS_SQL`) and the "blocked by
    parked work" kind of Needs attention (``needs_attention.py``, WS-55
    SW-11a, spec §12.7) read it, so a card and the list cannot disagree about
    what blocks. It binds ``:closed``, a list of :data:`CLOSED_CATEGORIES`.
    """
    return (
        f"({link}.link_type = 'blocks'"
        f" AND NOT ({blocker_status}.category = ANY(:closed)))"
    )


#: How many still-OPEN tasks block each of these.
#:
#: Filtered to open blockers in SQL rather than counted and filtered after: a
#: finished blocker blocks nothing (WS-27p), and a card that stays marked
#: blocked after its dependency shipped is a card people learn to ignore.
_BLOCKER_COUNTS_SQL = f"""
SELECT l.target_task_id AS blocked, count(*) AS blockers
  FROM pm_task_links l
  JOIN pm_tasks t ON t.id = l.source_task_id
  JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE {open_block_sql('l', 's')}
   AND l.target_task_id = ANY(CAST(:ids AS uuid[]))
 GROUP BY l.target_task_id
"""


#: The `blocks` edges BETWEEN tasks in one window (WS-27t).
#:
#: **Both ends must be in the set**, because an arrow is drawn between two bars
#: and a bar that is not on screen has no end to attach to. The edge to an
#: off-window blocker is not lost, only undrawable — `blocked_by_count` already
#: puts a badge on the bar, which is the honest rendering of "something you
#: cannot see is holding this up".
#:
#: Only `blocks`. `relates_to` and `duplicates` are associations with no
#: direction that means anything to a schedule (WS-27p's `DIRECTED_TYPES`), and
#: drawing them as arrows would claim a sequence that was never asserted.
_WINDOW_LINKS_SQL = """
SELECT l.id, l.source_task_id AS blocker, l.target_task_id AS blocked
  FROM pm_task_links l
 WHERE l.link_type = 'blocks'
   AND l.source_task_id = ANY(CAST(:ids AS uuid[]))
   AND l.target_task_id = ANY(CAST(:ids AS uuid[]))
 ORDER BY l.id
"""


async def window_links(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The drawable dependency edges among ``rows``, in ONE query.

    Returned beside the rows rather than folded into them: an edge belongs to
    two tasks, and hanging it off one of them makes the client reconstruct the
    other end — which is how a chart ends up drawing an arrow to a bar it has
    already scrolled past.
    """
    ids = [str(r["id"]) for r in rows if r.get("id")]
    if not ids:
        return []
    found = (await db.execute(text(_WINDOW_LINKS_SQL), {"ids": ids})).fetchall()
    return [
        {
            "id": str(r.id),
            "blocker_id": str(r.blocker),
            "blocked_id": str(r.blocked),
        }
        for r in found
    ]


async def attach_relation_counts(
    db: Any, rows: list[dict[str, Any]], vis: Any,
) -> list[dict[str, Any]]:
    """Fill each row's ``subtasks`` and ``blocked_by_count``, mutating in place.

    Every row gets both keys, including the ones with neither — a missing key
    and a zero read the same to a careless client, and "has no subtasks" is a
    state the card draws nothing for rather than an absence it guesses at.

    ``vis`` is REQUIRED (D-PM-38). The subtask count reads only the children
    the reader can see, so the chip and the panel's progress agree. A default
    would let a new caller count every child and bring B4 back.
    """

    for row in rows:
        row["subtasks"] = {"done": 0, "total": 0}
        row["blocked_by_count"] = 0
    ids = [str(r["id"]) for r in rows if r.get("id")]
    if not ids:
        return rows

    args = {"ids": ids, "closed": list(CLOSED_CATEGORIES)}
    counts = (await db.execute(
        text(_SUBTASK_COUNTS_SQL.format(visible=task_visibility_clause(vis))),
        {**args, **vis.params},
    )).fetchall()
    by_parent = {
        str(r.parent): {"done": int(r.done or 0), "total": int(r.total or 0)}
        for r in counts
    }
    blocked = (await db.execute(text(_BLOCKER_COUNTS_SQL), args)).fetchall()
    by_blocked = {str(r.blocked): int(r.blockers or 0) for r in blocked}

    for row in rows:
        key = str(row["id"])
        row["subtasks"] = by_parent.get(key, {"done": 0, "total": 0})
        row["blocked_by_count"] = by_blocked.get(key, 0)
    return rows


async def attach_assignees(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fill each row's ``assignees``, mutating and returning the list.

    Every row gets the key, including the ones with nobody on them — a missing
    key and an empty list read the same to a careless client, and "unassigned"
    is a state the board draws, not an absence it ignores.
    """
    for row in rows:
        row["assignees"] = []
    ids = [str(r["id"]) for r in rows if r.get("id")]
    if not ids:
        return rows
    found = (await db.execute(text(_ASSIGNEES_SQL), {"ids": ids})).fetchall()
    by_task = {str(r.task_id): list(r.people or []) for r in found}
    for row in rows:
        row["assignees"] = by_task.get(str(row["id"]), [])
    return rows


# ── WS-55 EA-12a: the agent pill (external_agent_access.md §12.1, EA12-10) ──

#: The runs that are OPEN (EA12-6). The partial unique index of the
#: `pm_agent_runs` migration lists the same four values.
AGENT_RUN_OPEN_STATUSES: tuple[str, ...] = ("created", "in_progress", "awaiting", "stopping")

#: Seconds with no activity before an `in_progress` run reads `stale`.
AGENT_RUN_STALE_AFTER_S = 300

# ── WS-55 EA-14a: one AI for each task, and the lease ──────────────────────

#: A task has at most ONE open run. A run keeps the task while its last
#: activity is newer than the lease. After that, the next claim takes over.
AGENT_RUN_LEASE_DEFAULT_S = 7200
#: An `awaiting` run waits for a person, not for the agent. It keeps the task
#: this many leases, so a question that waits one night does not lose the task.
AGENT_RUN_QUESTION_LEASE_FACTOR = 3
#: The environment variable that overrides the lease, in seconds.
AGENT_RUN_LEASE_ENV = "AGENT_RUN_LEASE_SECONDS"

#: H-409 item 3 (task 748). The org of the bound tenant session, in SQL. The
#: seam (``acb_common.db.tenant_session``) sets ``app.tenant_id`` in each
#: transaction, so this is the session's org and never request input (R5).
#: An unbound session reads NULL, and a compare with NULL matches no row, so
#: the predicate fails closed. It is defence in depth beside FORCE RLS: the
#: holder reads of a run (``agent_runs._HOLDER_SQL`` and ``_RUN_SELECT``) and
#: the pill (:func:`agent_state_sql`) name the org themselves. The reads over
#: a task alias (:func:`unheld_clause`, :func:`holder_sql`) derive it from
#: the task row instead.
BOUND_ORG_SQL = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"


def agent_run_lease_s() -> int:
    """The lease in seconds. The default is two hours. A value that is not a
    whole number above zero reads as the default."""
    raw = os.environ.get(AGENT_RUN_LEASE_ENV, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return AGENT_RUN_LEASE_DEFAULT_S
    return value if value > 0 else AGENT_RUN_LEASE_DEFAULT_S


# ── Task 1045a: the `waiting` time (agent_coordination.md §3.2, D140.8) ────

#: What a `waiting` line may wait on. The CHECK `pm_agent_runs_waiting_on` of
#: the migration lists the same five.
#: The one copy is ``acb_auth.agent_oauth.RUN_WAITING_ON``, which the edge
#: reads too.
AGENT_RUN_WAITING_ON: tuple[str, ...] = _agent_oauth.RUN_WAITING_ON
#: The longest wait, in minutes (D140.8).
AGENT_RUN_WAITING_MAX_MIN = _agent_oauth.RUN_WAITING_MAX_MIN


def agent_run_waiting_cap_min() -> int:
    """The longest wait in minutes: 120, or the lease when the lease is
    shorter (D140.8, SW-4 item 2). A wait never passes one lease, so a
    waiting run always keeps its task. Read on each call, so the environment
    override of the lease works in a running process."""
    return max(1, min(AGENT_RUN_WAITING_MAX_MIN, agent_run_lease_s() // 60))


def agent_run_hold_s(status: str) -> int:
    """How long a run in *status* keeps its task with no activity."""
    factor = AGENT_RUN_QUESTION_LEASE_FACTOR if status == "awaiting" else 1
    return agent_run_lease_s() * factor


def lease_expired(status: str, idle_s: float) -> bool:
    """True when a run in *status* idle for *idle_s* seconds no longer keeps
    its task. The ONE Python rule of the lease. The ``unheld`` filter reads
    the same constants in SQL (:func:`unheld_clause`)."""
    return idle_s > agent_run_hold_s(status)


def run_life_at_sql(alias: str) -> str:
    """The life clock of the run *alias*, in SQL (task 1045b): the newer of
    ``last_activity_at`` and ``last_signal_at``. A linked event (a push to a
    linked pull request or a check event) moves ``last_signal_at`` only.

    ONE text for every reader of the run clock: the stale band
    (:data:`AGENT_RUN_STATE_SQL`), the lease (:func:`lease_held_sql`), the
    idle seconds of each run read, and the strand fit
    (:func:`strand_fits_sql`). The answered rule
    (:data:`AGENT_RUN_ANSWER_WAITS_SQL`) does NOT read it, so a linked event
    never makes a run read ``answered``. ``GREATEST`` skips a NULL, so a run
    with no linked event reads ``last_activity_at``."""
    return f"GREATEST({alias}.last_activity_at, {alias}.last_signal_at)"


def run_idle_s_sql(alias: str) -> str:
    """The seconds since the life clock of the run *alias*
    (:func:`run_life_at_sql`), for the lease rule in Python
    (:func:`lease_expired`). ONE text for each read that carries ``idle_s``."""
    return f"EXTRACT(EPOCH FROM (clock_timestamp() - {run_life_at_sql(alias)}))"


def connection_gone_sql(alias: str) -> str:
    """SW-13c. True in SQL when the agent connection of the run *alias* is
    revoked or expired (``agent_connection``, migration 248). Such a run can
    never send a heartbeat again, so it keeps its task no longer than a run
    whose lease ended. A run with no ``connection_id`` is NOT gone: no code
    deletes a connection, so that state has no meaning to act on, and the
    lease rule alone decides. ONE text for the gate (``agent_runs._HOLDER_SQL``),
    the ``unheld`` filter and ``held_by``, so the three cannot disagree."""
    # The organization arm is defence in depth beside FORCE RLS, as
    # `agent_tokens._CONNECTION_LIVE_SQL` has it (fix round 1, P3).
    return (
        f"EXISTS (SELECT 1 FROM agent_connection gc WHERE gc.id = {alias}.connection_id"
        f" AND gc.organization_id = {alias}.organization_id"
        " AND (gc.revoked_at IS NOT NULL OR gc.expires_at <= now()))"
    )


def box_checked_sql(alias: str) -> str:
    """SW-106 (``agent_coordination.md`` §3.12.3). True in SQL when the
    connection of the run *alias* is a box token (``credential = 'box'``) of
    the run's own organization. A box token is the one proof of a machine.
    ONE text for the map read (``agent_summary._SEEN_RUNS_SQL``) and the run
    reads (``agent_runs._RUN_SELECT``, task 3887). Display data only: no
    ``WHERE``, gate, holder rule or visibility helper reads it."""
    # The organization arm is defence in depth beside FORCE RLS: a box row of
    # another organization never proves the machine of this run.
    return (
        f"EXISTS (SELECT 1 FROM agent_connection bc WHERE bc.id = {alias}.connection_id"
        f" AND bc.organization_id = {alias}.organization_id"
        " AND bc.credential = 'box')"
    )


#: SW-106. The words of ``host_source``. The edge holds a pinned copy.
HOST_SOURCES: tuple[str, ...] = ("checked", "reported")


def host_source_of(host: str | None, kind: str | None, box_checked: Any) -> str | None:
    """SW-106. The source of the machine of a run: ``checked`` when a box
    token proves it (``box_checked`` of :func:`box_checked_sql` is True),
    ``reported`` when the agent named it, and ``None`` when the run has no
    machine and no kind. *host* and *kind* are the clean values of the
    caller. ONE rule for the map read and the run reads (task 3887). The
    value grants nothing."""
    if host is None and kind is None:
        return None
    return HOST_SOURCES[0] if box_checked is True else HOST_SOURCES[1]


def holder_free(status: str, idle_s: float, connection_gone: bool) -> bool:
    """True when an open run no longer keeps its task, so the next claim
    takes it over (EA-14a, SW-13c): its lease ended, or its connection is
    revoked or expired. The ONE Python rule of the gate and of
    ``held_by.stale``. :func:`holder_free_sql` is its SQL twin."""
    return connection_gone is True or lease_expired(status, idle_s)


def lease_held_sql(alias: str) -> str:
    """True in SQL while the lease of the open run *alias* holds: its last
    activity is newer than the lease, or three leases while it waits on a
    question. The SQL twin of NOT :func:`lease_expired`. ONE text for the
    ``unheld`` filter (:func:`unheld_clause`) and :func:`holder_free_sql`.
    The idle time is the life clock (:func:`run_life_at_sql`), so ANY
    activity renews it, a member's answer too. Task 1045b: so does a linked
    event.

    The lease is read when the text is built, never at import, so the
    environment override works in a running process.
    """
    lease = agent_run_lease_s()
    hold = lease * AGENT_RUN_QUESTION_LEASE_FACTOR
    return (
        f"{run_life_at_sql(alias)} >= now() - (CASE WHEN {alias}.status = 'awaiting'"
        f" THEN {hold} ELSE {lease} END) * interval '1 second'"
    )


def holder_free_sql(alias: str) -> str:
    """The SQL twin of :func:`holder_free` over the open run *alias*: its
    lease ended (:func:`lease_held_sql` fails), or its connection is revoked
    or expired. The stranded rule (:func:`stranded_clause`) and the close of
    a run of a closed task (``agent_runs``, SW-10a) read it, and the
    ``unheld`` filter reads its two parts."""
    return f"(NOT ({lease_held_sql(alias)}) OR {connection_gone_sql(alias)})"


#: SW-10a (spec §12.6). The RAW answered rule over the alias ``r``: the newest
#: activity of the run is a member's prompt, and no agent activity followed
#: it. ONE text: the derived state, the ``needs_agent`` filter
#: (``agent_runs._NEEDS_AGENT_SQL``) and the strand reason all read it.
#: ⚠️ Task 1045b: it reads ``last_activity_at`` and never
#: :func:`run_life_at_sql`. A linked event moves ``last_signal_at`` only, so
#: it never makes a run read ``answered``.
AGENT_RUN_ANSWER_WAITS_SQL = (
    "(r.last_agent_activity_at IS NULL"
    " OR r.last_activity_at > r.last_agent_activity_at)"
)

#: The derived state of one run, in SQL, over the alias ``r``. ONE copy:
#: ``agent_runs.py`` reads it for each run, and :func:`attach_agent_state`
#: reads it for the pill. The database ``now()`` decides ``stale`` (EA12-10).
#:
#: * Only ``in_progress`` goes ``stale``. ``created`` reads ``queued``, and an
#:   ``awaiting`` run waits for a person, not for the agent.
#: * SW-10a (spec §12.6): ``stale`` comes BEFORE ``answered``. An answer is
#:   the newest activity of its run, so an answered run reads ``answered``
#:   for :data:`AGENT_RUN_STALE_AFTER_S` after the answer, and ``stale``
#:   after that, while no agent activity follows. Before SW-10a an answer
#:   that no agent read stayed ``answered`` for ever (EA12-5 as amended).
#:   The age limit is the stale band and not the lease: the state says
#:   whether an agent works on the task NOW, and the lease is read from the
#:   environment, which this import-time constant cannot follow.
#: * Task 1045a (``agent_coordination.md`` §3.2): ``waiting`` comes FIRST. The
#:   newest activity set a ``waiting_until`` that has not passed. Any later
#:   activity clears it (``agent_runs._move_run``), so the rule holds only
#:   while the waiting line is the newest activity. A wait whose time passed
#:   reads ``stale`` at once, before the stale band ends.
#: * Task 1045b: the stale band reads the life clock
#:   (:func:`run_life_at_sql`), so a linked event refreshes a quiet run to
#:   ``working``. The answered arm still reads ``last_activity_at`` only.
#: * Every other status reads as itself.
AGENT_RUN_STATE_SQL = (
    "CASE r.status"
    " WHEN 'created' THEN 'queued'"
    " WHEN 'in_progress' THEN CASE"
    "   WHEN r.waiting_until > now() THEN 'waiting'"
    f"   WHEN {run_life_at_sql('r')} < now() - interval '{AGENT_RUN_STALE_AFTER_S} seconds'"
    "     OR r.waiting_until IS NOT NULL"
    "     THEN 'stale'"
    f"   WHEN {AGENT_RUN_ANSWER_WAITS_SQL} THEN 'answered'"
    "   ELSE 'working' END"
    " ELSE r.status END"
)

# ── WS-55 SW-10a: stranded runs (external_agent_access.md §12.6) ───────────

#: The two reasons of a strand of ONE run. ``answer_unread``: a member
#: answered and no agent read it. ``agent_quiet``: the agent sent nothing.
STRAND_REASONS: tuple[str, ...] = ("agent_quiet", "answer_unread")

#: SW-62 item 1. The kind of the ONE strand row that holds many runs of one
#: org: the digest of a backlog. It is not a reason of a run, so it is not in
#: :data:`STRAND_REASONS`, and the edge never sends it.
DIGEST_REASON = "digest"

#: Every value of ``pm_agent_run_strands.reason``. The last CHECK of the
#: ladder lists the same three (``test_agent_run_sweep_r8.py`` reads it).
STRAND_KINDS: tuple[str, ...] = (*STRAND_REASONS, DIGEST_REASON)

#: The reason of a stranded run, in SQL, over the alias ``r``.
STRAND_REASON_SQL = (
    f"(CASE WHEN {AGENT_RUN_ANSWER_WAITS_SQL} THEN 'answer_unread'"
    " ELSE 'agent_quiet' END)"
)


def task_closed_sql(alias: str) -> str:
    """The ONE SQL text of "the task of run *alias* is closed" (SW-10a fix
    round): the task is archived, or its status is in a closed category
    (:data:`CLOSED_CATEGORIES`). Such a run is never stranded, and the sweep
    closes it instead (``agent_runs.closed_task_run_ids``)."""
    closed = ", ".join(f"'{c}'" for c in CLOSED_CATEGORIES)
    return (
        "EXISTS (SELECT 1 FROM pm_tasks ct"
        " LEFT JOIN pm_task_statuses cs ON cs.id = ct.status_id"
        f" WHERE ct.id = {alias}.task_id"
        f" AND (ct.archived_at IS NOT NULL OR cs.category IN ({closed})))"
    )


def stranded_clause() -> str:
    """The ONE SQL text of a stranded run, over the alias ``r`` (SW-10a).

    A run is stranded when its status is ``in_progress``, its derived state
    is ``stale`` (a quiet run, or an answer older than the stale band), and
    it has no live path: its lease ended, or its connection is revoked or
    expired. That last part is the SQL twin of :func:`holder_free` for an
    ``in_progress`` run. An ``awaiting`` run waits on a person and never
    matches, and neither does a ``created`` or a ``stopping`` run.

    Fix round: a run whose task is closed (:func:`task_closed_sql`) is never
    stranded. Nobody can claim a closed task, so a bell that says "start a
    session" would be false. The sweep closes such a run instead.

    The lease is read when the clause is built, never at import, as
    :func:`unheld_clause` reads it.
    """
    return (
        "(r.status = 'in_progress'"
        f" AND ({AGENT_RUN_STATE_SQL}) = 'stale'"
        f" AND {holder_free_sql('r')}"
        f" AND NOT {task_closed_sql('r')})"
    )


def strand_fits_sql(strand: str, run: str) -> str:
    """True in SQL when the strand row *strand* still fits the run *run*
    (SW-10a): the strand is not cleared, the run is still ``in_progress``,
    and no activity came on the run since the first miss. ONE text for
    ``needs_agent`` (:func:`open_strand_sql`) and for ``stranded`` on the runs
    wire and ``agent_stranded`` on the task row (:data:`OPEN_STRANDS_SQL`).

    Task 1045b: ``seen_activity_at`` holds the life clock of the run at the
    first miss (:func:`run_life_at_sql`), so a linked event ends the fit
    too."""
    return (
        f"({strand}.run_id = {run}.id AND {strand}.organization_id = {run}.organization_id"
        f" AND {strand}.cleared_at IS NULL AND {run}.status = 'in_progress'"
        f" AND {strand}.seen_activity_at = {run_life_at_sql(run)})"
    )


def open_strand_sql(alias: str) -> str:
    """True in SQL when the run *alias* has an open strand that still fits
    it (:func:`strand_fits_sql`). ``needs_agent`` reads it, so a strand stops
    at once when an activity comes, before the next tick writes
    ``cleared_at``."""
    return (
        "EXISTS (SELECT 1 FROM pm_agent_run_strands fs"
        f" WHERE {strand_fits_sql('fs', alias)})"
    )


#: SW-10a (spec §12.6). The open strand of each run that still fits it, by
#: the rule of :func:`strand_fits_sql`. ONE text for ``stranded`` on the runs
#: wire (``agent_runs._runs_out``) and ``agent_stranded`` on the task row
#: (:func:`attach_agent_state`, task 1045d), so the card and the run panel
#: cannot disagree.
OPEN_STRANDS_SQL = f"""
SELECT DISTINCT ON (s.run_id) s.run_id, s.reason, s.nudged_at, s.recovered_at
  FROM pm_agent_run_strands s
  JOIN pm_agent_runs r ON {strand_fits_sql('s', 'r')}
 WHERE s.run_id = ANY(CAST(:ids AS uuid[])) AND r.task_id IS NOT NULL
 ORDER BY s.run_id, s.nudged_at DESC
"""


def stranded_of(found: Any, idle_s: Any) -> dict[str, Any]:
    """The shape of one open strand: the reason, the first miss, the second
    miss (the recovery record) and the seconds since the last activity. ONE
    shape for ``stranded`` on the runs wire and ``agent_stranded`` on the
    task row (task 1045d)."""
    return {
        "reason": found.reason,
        "nudged_at": wire(found.nudged_at),
        "recovered_at": wire(found.recovered_at),
        "idle_s": int(float(idle_s)) if idle_s is not None else None,
    }


def open_recovery_sql(strand: str, run: str) -> str:
    """True in SQL when the strand row *strand* is an OPEN RECOVERY RECORD of
    the run *run* (WS-55 SW-11a, spec §12.7): the second miss of SW-10a
    happened (``recovered_at``), and the strand still fits the run
    (:func:`strand_fits_sql`: not cleared, the run is ``in_progress``, and no
    activity came after it).

    ONE text for the "stalled" kind of Needs attention and for the check of
    the Resume route (``agent_runs.resume_agent_run``). So a row that the list
    shows is a row that Resume takes, and a row that left the list is one
    that Resume refuses. A new activity ends it at once, before the next tick
    of the sweep writes ``cleared_at``.
    """
    return f"({strand}.recovered_at IS NOT NULL AND {strand_fits_sql(strand, run)})"


# ── SW-62 items 1 to 3: the digest of a backlog ────────────────────────────
# Spec: ``agent_coordination.md`` SW-62. ONE strand row of the kind
# :data:`DIGEST_REASON` holds many runs of one org. ``evidence -> 'runs'``
# holds one entry for each run: ``run_id``, ``reason`` and
# ``seen_activity_at``, the life clock of the run when it joined.


def digest_entry_fits_sql(entry: str, run: str) -> str:
    """True in SQL when the digest entry *entry* (a jsonb element) still fits
    the run *run*: the same run, the run is still ``in_progress``, and its
    life clock did not move since it joined. The rule of
    :func:`strand_fits_sql`, for an entry. So a run that a session takes
    again, a run that ends and a run of a new activity leave the digest at
    once, before the next tick prunes the entry."""
    return (
        f"(CAST({entry} ->> 'run_id' AS uuid) = {run}.id AND {run}.status = 'in_progress'"
        f" AND CAST({entry} ->> 'seen_activity_at' AS timestamptz) = {run_life_at_sql(run)})"
    )


def open_digest_from_sql(digest: str, entry: str) -> str:
    """The FROM part of a read of the entries of the open digest of the
    bound org: the strand *digest* of the kind :data:`DIGEST_REASON`, not
    cleared, and one row for each entry *entry*. The tenant session binds
    the org, so RLS shows only that org's digest."""
    return (
        f"pm_agent_run_strands {digest}"
        f" CROSS JOIN LATERAL jsonb_array_elements("
        f"coalesce({digest}.evidence -> 'runs', '[]'::jsonb)) {entry}"
    )


def in_open_digest_sql(run: str) -> str:
    """True in SQL when an open digest holds the run *run* and still fits it
    (:func:`digest_entry_fits_sql`). ONE text for the sweep, which never
    nudges such a run, and for Needs attention, which never lists it twice."""
    return (
        f"EXISTS (SELECT 1 FROM {open_digest_from_sql('dg', 'de')}"
        f" WHERE dg.reason = '{DIGEST_REASON}' AND dg.cleared_at IS NULL"
        f" AND dg.organization_id = {run}.organization_id"
        f" AND {digest_entry_fits_sql('de', run)})"
    )


# ── EOS-5 (task 5465): an early nudge for a quiet run that blocks open work ─
# Spec: ``agent_coordination.md`` §3.3, "An early nudge".

#: The seconds of quiet before the early nudge. The life clock decides
#: (:func:`run_life_at_sql`), as it does for the lease.
BLOCKER_NUDGE_QUIET_S = 1800

#: The ``reason`` of an early quiet blocking run on a stalled row of Needs
#: attention. It is NOT a strand reason: the CHECK of ``pm_agent_run_strands``
#: does not hold it, and no code writes it there.
QUIET_BLOCKING_REASON = "quiet_blocking"


def blocker_nudge_allowed(organization_id: str | None) -> bool:
    """True when ``AGENT_BLOCKER_NUDGE_ORGS`` holds the org, or holds ``*``.
    Default OFF (EOS-5, task 5465).

    The one reader of the flag. The sweep (``agent_run_sweep``) and Needs
    attention (``needs_attention``) each ask here, so a flip moves the bell
    and the list together. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agent_blocker_nudge_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def blocked_open_from_sql(task: str, task_status: str) -> str:
    """The ``FROM`` and ``WHERE`` of the open tasks that the task *task*
    blocks (EOS-5). *task_status* is the status alias of *task*.

    The link is an open ``blocks`` link (:func:`open_block_sql`, the one
    text). The blocked task ``bt`` is not archived, and its status ``bts`` is
    not in a closed category, the rule of :func:`task_closed_sql`. A caller
    adds ``AND`` clauses over ``bt``, for example the visibility of the
    reader. Binds ``:closed``, a list of :data:`CLOSED_CATEGORIES`.
    """
    return (
        " FROM pm_task_links bl"
        " JOIN pm_tasks bt ON bt.id = bl.target_task_id"
        " JOIN pm_task_statuses bts ON bts.id = bt.status_id"
        f" WHERE bl.source_task_id = {task}.id"
        f"   AND {open_block_sql('bl', task_status)}"
        "   AND bt.archived_at IS NULL"
        "   AND NOT (bts.category = ANY(:closed))"
    )


def quiet_blocking_clause(
    *, skip_paused: bool, blocked_where: str = "TRUE", task_status: str = "ts",
    only_in_lease: bool = True,
) -> str:
    """The ONE SQL text of an early quiet blocking run (EOS-5), over the run
    ``r``, its task ``t`` and the task status *task_status*.

    The run is ``in_progress`` and reads ``stale``, so a ``waiting`` run and
    an ``awaiting`` run never match. Its life clock is older than
    :data:`BLOCKER_NUDGE_QUIET_S`. With *only_in_lease* (the sweep), its lease
    still holds and its connection is live (NOT :func:`holder_free_sql`):
    after the lease, the first miss of SW-10a takes over. Needs attention
    passes False, so a run does not leave the list at the lease end or at a
    revoke. The list drops it when a recovery record opens. Its task is not
    closed, and it blocks at least one
    open task (:func:`blocked_open_from_sql`) that passes *blocked_where*.

    With *skip_paused* (LIMIT-1b on for the org), a run that reads paused
    (``limit_pause.paused_limit_sql``, the display rule) never matches.

    The sweep sends its bell by this text, and Needs attention lists its
    stalled row by it, so the two differ in *only_in_lease* only. Built when a caller runs,
    because :func:`holder_free_sql` reads the lease then.
    """
    paused = ""
    if skip_paused:
        from gateway.routes.projects.limit_pause import paused_limit_sql

        paused = f" AND {paused_limit_sql('r')} IS NULL"
    in_lease = f" AND NOT {holder_free_sql('r')}" if only_in_lease else ""
    return (
        "(r.status = 'in_progress'"
        f" AND ({AGENT_RUN_STATE_SQL}) = 'stale'"
        f" AND {run_life_at_sql('r')} < now() - make_interval(secs => {BLOCKER_NUDGE_QUIET_S})"
        f"{in_lease}"
        f" AND NOT {task_closed_sql('r')}"
        f" AND EXISTS (SELECT 1{blocked_open_from_sql('t', task_status)}"
        f" AND ({blocked_where}))"
        f"{paused})"
    )


_OPEN_LIST = ", ".join(f"'{s}'" for s in AGENT_RUN_OPEN_STATUSES)

#: The newest line of the open run, for the hover of the pill (EA-13d, EA3-41):
#: the first line of the body of the newest `thought`, `response` or
#: `elicitation`. A leading blank line is skipped. Python cuts it to
#: :data:`AGENT_NOTE_MAX` characters.
#:
#: SW-123 (``agent_coordination.md`` §5.13, FM 9): a line that the server
#: wrote (``content.system``, ``agent_runs._system_activity``) is never the
#: note, so the pill never shows server text as the agent's own line.
_AGENT_NOTE_SQL = (
    "(SELECT split_part(btrim(a.content->>'body', E' \t\r\n'), E'\n', 1)"
    "   FROM pm_agent_run_activities a"
    "  WHERE a.run_id = r.id AND a.type IN ('thought', 'response', 'elicitation')"
    "    AND COALESCE(a.content->>'system', '') <> 'true'"
    "  ORDER BY a.seq DESC LIMIT 1)"
)

#: The longest ``agent_note``, in characters (EA3-41, EA-13d P4).
AGENT_NOTE_MAX = 140


def unheld_clause() -> str:
    """The fragment of the ``unheld`` filter, over the task alias ``t``.

    A task is unheld when no open run keeps it. A run whose lease ended does
    not keep it, because the next claim takes the task over. SW-13c: nor does
    a run whose connection is revoked or expired (:func:`holder_free`). The
    lease is read when the clause is built, never at import, so the
    environment override works in a running process.

    H-409 item 3: the run must be of the task's own org
    (``h.organization_id = t.organization_id``), as defence in depth beside
    FORCE RLS.
    """
    open_list = ", ".join(f"'{s}'" for s in AGENT_RUN_OPEN_STATUSES)
    return (
        "NOT EXISTS (SELECT 1 FROM pm_agent_runs h"
        " WHERE h.task_id = t.id AND h.task_id IS NOT NULL"
        "   AND h.organization_id = t.organization_id"
        f"   AND h.status IN ({open_list})"
        f"   AND {lease_held_sql('h')}"
        f"   AND NOT {connection_gone_sql('h')})"
    )


def holder_sql() -> str:
    """The member who holds the task now, or null for a free task. The same
    open-run, lease and connection rules as :func:`unheld_clause`, so
    ``holder`` is null exactly where ``unheld`` is true. The org arm is the
    one of :func:`unheld_clause` (H-409 item 3)."""
    open_list = ", ".join(f"'{s}'" for s in AGENT_RUN_OPEN_STATUSES)
    return (
        "(SELECT lower(h.member_email) FROM pm_agent_runs h"
        " WHERE h.task_id IS NOT NULL AND h.task_id = t.id"
        "   AND h.organization_id = t.organization_id"
        f"   AND h.status IN ({open_list})"
        f"   AND {lease_held_sql('h')}"
        f"   AND NOT {connection_gone_sql('h')}"
        f" ORDER BY {run_life_at_sql('h')} DESC LIMIT 1)"
    )


#: The age bands of ``updated_age``, in order.
UPDATED_AGE_BANDS: tuple[str, ...] = ("<1d", "1-3d", "3-7d", "7-30d", ">30d")

UPDATED_AGE_SQL = (
    "(CASE"
    " WHEN t.updated_at >= now() - interval '1 day' THEN '<1d'"
    " WHEN t.updated_at >= now() - interval '3 days' THEN '1-3d'"
    " WHEN t.updated_at >= now() - interval '7 days' THEN '3-7d'"
    " WHEN t.updated_at >= now() - interval '30 days' THEN '7-30d'"
    " ELSE '>30d' END)"
)


def agent_state_sql(task_filter: str) -> str:
    """The pill query over the tasks that *task_filter* selects (alias ``r``).

    ONE text of the pick rule. The list rows bind ``:ids`` through
    :data:`_AGENT_STATE_SQL`, and the project summary (EA-13e) binds a
    subquery, so a count and a card cannot disagree about a task's state.

    The pill of each task comes from its OPEN runs (§12.1, "The task pill"):

    1. an `awaiting` run, because a person must act, and a newer run of
       another member must not hide the question;
    2. else an `answered` run, so the answer stays in view;
    3. else the newest open run.

    A task with no open run shows a `failed` run that is the newest run of its
    task (EA12-12: the pill stays until a newer run exists). One query for the
    page, as `_ASSIGNEES_SQL` does.

    H-409 item 3: ``held_by`` comes from this text, so it names the org of
    the bound session (:data:`BOUND_ORG_SQL`), and the newer-run test stays
    in the org of the run. Defence in depth beside FORCE RLS.
    """
    return f"""
SELECT DISTINCT ON (r.task_id) r.task_id, r.id AS run_id, {AGENT_RUN_STATE_SQL} AS state,
       r.client_via, r.member_email, r.status AS run_status, {_AGENT_NOTE_SQL} AS note,
       r.agent_label,
       r.waiting_on, r.waiting_until, r.plan,
       COALESCE(r.started_at, r.created_at) AS held_since,
       r.last_activity_at AS held_last,
       {run_idle_s_sql('r')} AS idle_s,
       {connection_gone_sql('r')} AS connection_gone,
       (SELECT u.display_name FROM app_user u
         WHERE lower(u.email) = lower(r.member_email) LIMIT 1) AS member_name
  FROM pm_agent_runs r
 WHERE {task_filter}
   AND r.task_id IS NOT NULL
   AND r.organization_id = {BOUND_ORG_SQL}
   AND (r.status IN ({_OPEN_LIST})
        OR (r.status = 'failed'
            AND NOT EXISTS (SELECT 1 FROM pm_agent_runs n
                             WHERE n.task_id = r.task_id
                               AND n.organization_id = r.organization_id
                               AND (n.created_at, n.id) > (r.created_at, r.id))))
 ORDER BY r.task_id, (r.status IN ({_OPEN_LIST})) DESC,
          CASE {AGENT_RUN_STATE_SQL} WHEN 'awaiting' THEN 0 WHEN 'answered' THEN 1
               ELSE 2 END,
          r.created_at DESC, r.id DESC
"""


_AGENT_STATE_SQL = agent_state_sql("r.task_id = ANY(CAST(:ids AS uuid[]))")


def answer_change_enabled() -> bool:
    """The flag ``agent_answer_change_enabled`` (default OFF, SW-43). The
    gateway side of the one reader in ``acb_auth.agent_oauth``."""
    from acb_auth import agent_oauth

    return agent_oauth.answer_change_enabled()


def answer_changeable_sql(r: str, p: str) -> str:
    """SW-43. The ONE text of "the member may still take this answer back",
    over the run alias *r* and the answer alias *p*. The route and the runs
    wire both read it. All of these hold: the run works (``in_progress``),
    the answer is not withdrawn, no agent has read it (``content.read_at``),
    and no agent activity of the run follows it (an agent write carries
    ``actor_via``). The window closes at the first read or post."""
    return (
        f"({r}.status = 'in_progress'"
        f" AND NOT ({p}.type = 'prompt' AND {p}.content ? 'withdrawn')"
        f" AND NOT ({p}.content ? 'read_at')"
        " AND NOT EXISTS (SELECT 1 FROM pm_agent_run_activities x"
        f"                 WHERE x.run_id = {p}.run_id AND x.seq > {p}.seq"
        "                   AND x.actor_via IS NOT NULL))"
    )


#: AP-16. The key of ``content`` of an elicitation that holds the address of
#: the person the question is for, in lower case. ``agent_runs.ASK_FOR_KEY``
#: is this name, and only ``agent_runs.ask_for_of`` fills it.
ASK_FOR_KEY = "for"
#: SW-121f (task 5042, Q24g choice (d), amends D239.1). The key of ``content``
#: of an elicitation that holds a second named person, in lower case, beside
#: ``for``. Only ``agent_runs.also_for_of`` fills it, and only with ``for``.
ALSO_FOR_KEY = "also_for"

#: Task 5284 (migration 640). The type of the activity that a person writes
#: when they take a question that names nobody ("Send to me"). Its
#: ``content.for`` is the address of that person, from the session, and its
#: ``content.question`` is the id of the question. The question row does not
#: change. ``agent_runs.take_agent_question`` is the one writer.
ADDRESSED_TYPE = "addressed"
#: Task 5284. The ``content`` key of an ``addressed`` row that holds the id of
#: its question. It is not ``in_reply_to``: a row that replies to a question
#: closes it for each open-question read.
ADDRESSED_QUESTION_KEY = "question"


def addressee_sql(question: str) -> str:
    """Task 5284. The ONE text of "the person that the question alias
    *question* is for", in lower case, or NULL. The NEWEST ``addressed`` row
    of the question wins over the ``for`` that the agent wrote on the
    question. With no such row, it is that ``for`` (AP-16). The alias
    *question* must give ``id``, ``run_id`` and ``content``.

    :func:`ask_for_is_sql` and :func:`addressed_answer_sql` read it, and
    ``agent_runs`` reads it as the column ``addressee`` of each question row
    (``agent_runs.addressee_of``). So For me, the reason ``asked_you``, the
    answer rule and the card cannot drift. Fence:
    ``tests/unit/test_question_send_to_me_r8.py``.
    """
    return (
        "coalesce((SELECT lower(adq.content ->> '" + ASK_FOR_KEY + "')"
        " FROM pm_agent_run_activities adq"
        f" WHERE adq.run_id = {question}.run_id AND adq.type = '{ADDRESSED_TYPE}'"
        f" AND adq.content ->> '{ADDRESSED_QUESTION_KEY}' = CAST({question}.id AS text)"
        " ORDER BY adq.seq DESC LIMIT 1),"
        f" lower(nullif({question}.content ->> '{ASK_FOR_KEY}', '')))"
    )


def ask_for_is_sql(question: str, who: str, *, also_for: bool = False) -> str:
    """SW-120. The ONE text of "the question alias *question* is for *who*".
    *who* is an SQL expression of an address in lower case. ``ask_for_of``
    writes the address in lower case, and the test folds it again.

    ``agent_runs.asked_you_sql`` (who may answer, For me) and
    :func:`live_answer_sql` (whose answer is the run's answer) both read it,
    so the two rules cannot drift. Task 5284: it reads
    :func:`addressee_sql`, so a person who took the question counts.

    SW-121f (task 5042). With *also_for* true, the second named person
    (``content.also_for``) counts too. Only ``why`` of For me passes it
    (``agent_runs.question_reason_sql``). The answer set, the bell and the
    live answer keep the default, so with ``AGENT_ANSWER_ADDRESSEE_ORGS`` off
    nobody gets a right from ``also_for``. With the flag on,
    ``agent_runs.answer_right`` gives that right, and the stamp ``addressee``
    makes the answer live (:func:`answerer_sql`).
    """
    named = f"{addressee_sql(question)} = {who}"
    if not also_for:
        return named
    second = f"lower(nullif({question}.content ->> '{ALSO_FOR_KEY}', '')) = {who}"
    return f"({named} OR {second})"


#: SW-121 (``agent_coordination.md`` §5.13.8, item 2 of "The one answerer
#: text"). The keys of ``content`` of an answer that only the server writes:
#: who answered (``answered_as``), for whom (``on_behalf_of``, a stand-in only)
#: and whether the rule of the flag bound the answer (``rule_bound``).
#: ``agent_runs._write_activity`` is the one writer.
ANSWERED_AS_KEY = "answered_as"
ON_BEHALF_OF_KEY = "on_behalf_of"
RULE_BOUND_KEY = "rule_bound"

#: SW-121. The stamps that answer an addressed question while the flag binds:
#: the addressee, or a stand-in of the addressee (SW-121a).
ANSWERER_STAMPS: tuple[str, ...] = ("addressee", "stand_in")

#: SW-121. The SQL value of ``addressee_only`` that a caller binds as
#: ``:addressee_only``, the answer of :func:`answer_addressee_only`.
ADDRESSEE_ONLY_PARAM = "CAST(:addressee_only AS boolean)"


def _question_of_sql(prompt: str, test: str) -> str:
    """The question that the prompt alias *prompt* answers (``in_reply_to``)
    passes *test* over the alias ``aq``."""
    return (
        "EXISTS (SELECT 1 FROM pm_agent_run_activities aq"
        f" WHERE aq.id = {prompt}.in_reply_to AND aq.run_id = {prompt}.run_id"
        f" AND aq.type = 'elicitation' AND {test})"
    )


def addressed_answer_sql(prompt: str) -> str:
    """SW-121. The prompt alias *prompt* answers an addressed question: its
    question names a person in ``for`` (AP-16), or a person took it (task
    5284, :func:`addressee_sql`)."""
    return _question_of_sql(prompt, f"coalesce({addressee_sql('aq')}, '') <> ''")


def _member_wrote_sql(prompt: str, run: str) -> str:
    """The member of the run alias *run* wrote the prompt alias *prompt*. Only
    the two answerer texts below read it."""
    return f"lower({prompt}.actor) = lower({run}.member_email)"


def rule_bound_sql(prompt: str) -> str:
    """The server stamped the prompt alias *prompt* with ``rule_bound`` true:
    the flag bound it, on an addressed question (item 8)."""
    return f"(({prompt}.content ->> '{RULE_BOUND_KEY}') = 'true')"


def _stamped_answerer_sql(prompt: str) -> str:
    stamps = ", ".join(f"'{s}'" for s in ANSWERER_STAMPS)
    return f"coalesce({prompt}.content ->> '{ANSWERED_AS_KEY}' IN ({stamps}), false)"


def answerer_sql(prompt: str, run: str, addressee_only: str) -> str:
    """SW-121. The ONE text of "the prompt alias *prompt* is the answer of its
    question", over the run alias *run* (spec §5.13.8, item 3).

    *addressee_only* is an SQL boolean. A caller binds the answer of
    :func:`answer_addressee_only`, the one reader of the flag
    (:data:`ADDRESSEE_ONLY_PARAM`), or passes ``TRUE`` for the rule that bound
    a stamped row.

    * Off, or a row that the rule did not bind (no stamp, or ``rule_bound``
      false, items 4 and 8), it is the text of SW-120: the run's member wrote
      it, or the addressee of the question in ``in_reply_to`` wrote it
      (:func:`ask_for_is_sql`). So the flip changes no old row.
    * On, a row that the rule bound needs the stamp ``addressee`` or
      ``stand_in``.
    * A question with no ``for`` reads the run's member in both states.

    No other SQL compares ``actor`` or ``member_email`` to decide an answer.
    Fence: ``tests/unit/test_answerer_one_text.py``.
    """
    sw120 = (
        f"({_member_wrote_sql(prompt, run)}"
        f" OR {_question_of_sql(prompt, ask_for_is_sql('aq', f'lower({prompt}.actor)'))})"
    )
    return (
        f"(CASE WHEN {addressee_only} AND {rule_bound_sql(prompt)}"
        f" AND {addressed_answer_sql(prompt)}"
        f" THEN {_stamped_answerer_sql(prompt)} ELSE {sw120} END)"
    )


def answer_giver_sql(prompt: str) -> str:
    """SW-121a rule 7 (FM 15). The addressee, in lower case, for whom a
    stand-in wrote the answer alias *prompt*, or NULL. The addressee may take
    back the answer of a stand-in, beside the stand-in that wrote it
    (:func:`answer_taker_sql`). Only a row that the rule bound has it, so the
    stamp decides here too, never the flag of today alone."""
    return (
        f"(CASE WHEN {rule_bound_sql(prompt)}"
        f" AND ({prompt}.content ->> '{ANSWERED_AS_KEY}') = 'stand_in'"
        f" THEN lower(nullif({prompt}.content ->> '{ON_BEHALF_OF_KEY}', '')) END)"
    )


def answer_taker_sql(prompt: str, run: str, addressee_only: str) -> str:
    """SW-121 rule 7 (FM 15). The address, in lower case, of the person who
    may take back the answer alias *prompt*, or NULL.

    * Off, a question with no ``for``, or a row that the rule did not bind
      (no stamp, or ``rule_bound`` false): the run's member, when the member
      wrote it (SW-43). An answer of anybody else has no taker.
    * On, a row that the rule bound: the person who wrote it, when the stamp
      is ``addressee`` or ``stand_in``. The run's member has no such right.
      SW-121a: the addressee may also take back the answer of a stand-in
      (:func:`answer_giver_sql`).

    The guard is the one of :func:`answerer_sql`, so the stamp decides here
    too, never the flag of today alone.
    """
    return (
        f"(CASE WHEN {addressee_only} AND {rule_bound_sql(prompt)}"
        f" AND {addressed_answer_sql(prompt)}"
        f" THEN (CASE WHEN {_stamped_answerer_sql(prompt)} THEN lower({prompt}.actor) END)"
        f" WHEN {_member_wrote_sql(prompt, run)} THEN lower({run}.member_email) END)"
    )


def steers_sql(prompt: str, run: str) -> str:
    """SW-121 item 7 and 8. ``steers`` of the answer alias *prompt*: for a row
    that the rule bound (``content.rule_bound``, stamped at the write), it is
    :func:`answerer_sql` under the rule, true or false. Else NULL. It reads
    the stamp and not the flag of today, so a row written with the flag off
    keeps NULL after the flip. :func:`steers_of` is the twin for one row."""
    return f"(CASE WHEN {rule_bound_sql(prompt)} THEN {answerer_sql(prompt, run, 'TRUE')} END)"


def steers_of(content: Any) -> bool | None:
    """The twin of :func:`steers_sql` over the ``content`` of one activity.
    The server stamps ``rule_bound`` true only on an answer to an addressed
    question while the flag binds, so the stamp alone decides here."""
    if not isinstance(content, dict) or content.get(RULE_BOUND_KEY) is not True:
        return None
    return content.get(ANSWERED_AS_KEY) in ANSWERER_STAMPS


def live_answer_sql(where: str, addressee_only: str = ADDRESSEE_ONLY_PARAM) -> str:
    """SW-43. The newest answer of each run that *where* picks (a ``prompt``
    with ``in_reply_to`` set), with ``changeable``. The marker row of a
    withdraw has no ``in_reply_to``, so it is never an answer.

    SW-120 (spec ``agent_coordination.md`` §5.13.3 item 1). The answer is a
    prompt of the run's member, OR of the addressee of the question that it
    replies to. SW-121 (§5.13.8): :func:`answerer_sql` holds that text, and
    with the flag on an addressed question needs the stamp of the addressee.
    Who may answer is not here: the route keeps that rule
    (``agent_runs.answer_right``).

    ``changeable`` is the right of the taker to take the answer back
    (:func:`answer_changeable_sql` and :func:`answer_taker_sql`). ``taker``
    names that person. ``addressed`` says the question names a person. The
    row also gives ``by``, ``answered_as``, ``on_behalf_of`` and ``steers``.

    *addressee_only* is :data:`ADDRESSEE_ONLY_PARAM` by default, so the
    caller binds ``:addressee_only``.
    """
    taker = answer_taker_sql("p", "r", addressee_only)
    return (
        "SELECT DISTINCT ON (p.run_id) p.id, p.seq, p.run_id, p.in_reply_to,"
        f" ({answer_changeable_sql('r', 'p')} AND {taker} IS NOT NULL) AS changeable,"
        f" {taker} AS taker, {addressed_answer_sql('p')} AS addressed,"
        f" p.actor AS by, p.content ->> '{ANSWERED_AS_KEY}' AS answered_as,"
        f" p.content ->> '{ON_BEHALF_OF_KEY}' AS on_behalf_of,"
        f" {steers_sql('p', 'r')} AS steers"
        " FROM pm_agent_run_activities p"
        " JOIN pm_agent_runs r ON r.id = p.run_id AND r.task_id IS NOT NULL"
        " WHERE p.type = 'prompt' AND p.in_reply_to IS NOT NULL"
        f" AND {answerer_sql('p', 'r', addressee_only)}"
        f" AND {where}"
        " ORDER BY p.run_id, p.seq DESC"
    )


def agent_runs_enabled() -> bool:
    """The flag ``agent_runs_enabled`` (default OFF). The gateway side of the
    one reader, ``acb_auth.agent_oauth.runs_enabled``, which the edge reads
    too (EA-12b)."""
    from acb_auth import agent_oauth

    return agent_oauth.runs_enabled()


def agent_questions_allowed(organization_id: str | None) -> bool:
    """True when ``AGENT_QUESTIONS_ORGS`` holds the org, or holds ``*``.
    Default OFF (WS-55 EA-18a, ``external_agent_access.md`` §12.8).

    The one reader of the flag. The list, the write rule, the audience of
    ``agent_question`` and the ``waiting`` focus each ask here, so a flip moves
    all four together. The org comes from the session, a bound tenant or the
    run's row, never from request input (R5). It reads ``get_settings()`` on
    each call, so a flag reload applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agent_questions_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def answer_addressee_only(organization_id: str | None) -> bool:
    """True when ``AGENT_ANSWER_ADDRESSEE_ORGS`` holds the org, or holds ``*``,
    and :func:`agent_questions_allowed` holds it too. Default OFF (WS-MCP
    SW-121, ``agent_coordination.md`` §5.13.8, D249).

    The one reader of the flag. On, only the addressee answers an addressed
    question (``agent_runs.answer_right``), and :func:`answerer_sql` reads the
    stamp. The write rule of D-EA-14 runs under ``AGENT_QUESTIONS_ORGS``, so
    this flag acts only where that one acts. The org comes from the session or
    the run's row, never from request input (R5). It reads ``get_settings()``
    on each call, so a flag reload applies a change with no restart.
    """
    if not agent_questions_allowed(organization_id):
        return False
    org = str(organization_id or "").strip().lower()
    raw = str(getattr(get_settings(), "agent_answer_addressee_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def answer_stand_ins_on(organization_id: str | None) -> bool:
    """True when ``AGENT_ANSWER_STAND_INS_ORGS`` holds the org, or holds ``*``,
    and :func:`answer_addressee_only` holds it too. Default OFF (WS-MCP
    SW-121a, ``agent_coordination.md`` §5.13.8, D249).

    The one reader of the flag. On, the routes of ``answer_stand_ins.py``
    answer, and ``agent_runs.answer_right`` has its ``stand_in`` arm, with
    ``answer_own_run`` and ``answer_giver_only``. Off, the routes answer 404,
    and no record gives a right. The org comes from the session or the run's
    row, never from request input (R5). It reads ``get_settings()`` on each
    call, so a flag reload applies a change with no restart.
    """
    if not answer_addressee_only(organization_id):
        return False
    org = str(organization_id or "").strip().lower()
    raw = str(getattr(get_settings(), "agent_answer_stand_ins_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def app_lead_runs_allowed(organization_id: str | None) -> bool:
    """True when ``APP_LEAD_RUNS_ORGS`` holds the org, or holds ``*``.
    Default OFF (WS-MCP SW-48, ``agent_coordination.md`` §3.10.2).

    The one reader of the flag. ``agent_runs.may_end_run`` (Release and
    Resume) and Needs attention (``can_act``) each bind its answer as
    ``:lead_runs`` of ``agent_runs.person_may_end_sql``, so the route and the
    button move together. The org comes from the session, never from request
    input (R5). It reads ``get_settings()`` on each call, so a flag reload
    applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "app_lead_runs_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def agent_notices_allowed(organization_id: str | None) -> bool:
    """True when ``AGENT_NOTICES_ORGS`` holds the org, or holds ``*``.
    Default OFF (WS-MCP SW-64, ``agent_coordination.md`` §3.11.1).

    The one reader of the flag. Off, ``POST /projects/agent-runs/{id}/notices``
    and ``POST /projects/agent-notices`` (EOS-3) answer 404, and no answer carries ``notices`` or ``unread_notices``
    (``agent_notices.py``). The org comes from the session, never from request
    input (R5). It reads ``get_settings()`` on each call, so a flag reload
    applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agent_notices_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def held_by_of(hit: Any) -> dict[str, Any]:
    """The ``held_by`` of a task: who keeps it, through which client, since
    when, and whether the lease ended (EA-14a). ``stale`` here is the LEASE
    (hours). It is not the idle pill state of five minutes. SW-13c: a run
    whose connection is revoked or expired reads ``stale`` too, by the same
    rule as the gate (:func:`holder_free`)."""
    from acb_auth import agent_oauth

    return {
        "member": hit.member_email,
        "member_name": hit.member_name or hit.member_email,
        "client_via": hit.client_via,
        "client_name": agent_oauth.client_label(hit.client_via),
        "since": wire(hit.held_since),
        "last_activity_at": wire(hit.held_last),
        "stale": holder_free(hit.run_status, float(hit.idle_s),
                             getattr(hit, "connection_gone", False) is True),
    }


def waiting_of(state: Any, on: Any, until: Any) -> dict[str, Any] | None:
    """``{on, until}`` of a run that reads ``waiting`` (task 1045a), else
    ``None``. A wait whose time passed reads ``stale``, so it shows no wait.
    ONE rule for the task row and the runs wire (``agent_runs._runs_out``)."""
    if state != "waiting" or on is None or until is None:
        return None
    return {"on": on, "until": wire(until)}


#: SW-32 (task 1049). The longest step text on a card line, in characters.
PLAN_STEP_LINE_MAX = 80


def plan_summary_of(plan: Any) -> dict[str, Any] | None:
    """``{done, total, step}`` of a run plan, else ``None`` for no plan or an
    empty one (SW-32). ``done`` counts the closed steps, ``completed`` and
    ``canceled``, so a plan that lost a step can still reach "7 of 7".
    ``step`` is the first ``inProgress`` step, or ``None``. ONE rule for the
    card line. The text is the agent's own, so the client draws it as text."""
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except ValueError:
            return None
    if not isinstance(plan, list) or not plan:
        return None
    steps = [p for p in plan if isinstance(p, dict)]
    if not steps:
        return None
    current = next((p for p in steps if p.get("status") == "inProgress"), None)
    text_ = " ".join(str((current or {}).get("content") or "").split())
    return {
        "done": sum(1 for p in steps if p.get("status") in ("completed", "canceled")),
        "total": len(steps),
        "step": text_[:PLAN_STEP_LINE_MAX] or None,
    }


async def attach_agent_state(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fill each row's ``agent_state``, ``agent_client_via``,
    ``agent_member_email``, ``agent_note`` and ``agent_label`` (SW-7b, the
    display name of the agent's session), mutating and returning the list.

    ``queued``, ``working``, ``waiting``, ``awaiting``, ``answered``,
    ``stopping``, ``stale`` or ``failed``. ``None`` for a task with no open
    run. While the flag is off, every row gets ``None`` and no pill statement
    runs, so the task reads cost nothing until the owner turns the feature on.

    Task 1045a: ``agent_waiting`` is ``{on, until}`` while the state reads
    ``waiting`` (:func:`waiting_of`), so the card can say "waiting on CI".

    Task 1045d: ``agent_stranded`` is the open strand of the task's open run
    (:data:`OPEN_STRANDS_SQL`, :func:`stranded_of`), so the card can say
    "No word since HH:MM". It is ``None`` for a task with no open run, and for
    a run whose strand the sweep cleared or a new activity ended. One more
    batched query, only when an open run exists on the page.

    EA-13d and EA-13e ride the same call, because every route that hands a
    task row to the client already calls it, and the client merges the row
    over its own copy (a missing ``pr`` would erase the chip). So the call
    also fills ``pr`` (:func:`attach_pr_chip`) and ``agent_worked``
    (:func:`attach_agent_worked`), one batched query each.
    """
    for row in rows:
        row.update(agent_state=None, agent_client_via=None, agent_member_email=None,
                   agent_note=None, agent_label=None, agent_waiting=None,
                   agent_plan=None, held_by=None, agent_stranded=None)
    ids = [str(r["id"]) for r in rows if r.get("id")]
    if ids and agent_runs_enabled():
        found = (await db.execute(text(_AGENT_STATE_SQL), {"ids": ids})).fetchall()
        by_task = {str(r.task_id): r for r in found}
        for row in rows:
            hit = by_task.get(str(row["id"]))
            if hit is not None:
                note = " ".join(str(hit.note or "").split())
                row.update(agent_state=hit.state, agent_client_via=hit.client_via,
                           agent_member_email=hit.member_email,
                           agent_note=note[:AGENT_NOTE_MAX] or None,
                           agent_label=getattr(hit, "agent_label", None),
                           agent_waiting=waiting_of(
                               hit.state, getattr(hit, "waiting_on", None),
                               getattr(hit, "waiting_until", None)),
                           agent_plan=plan_summary_of(getattr(hit, "plan", None)))
                if hit.run_status in AGENT_RUN_OPEN_STATUSES:
                    row["held_by"] = held_by_of(hit)
        await _attach_stranded(db, rows, by_task)
        await _attach_paused(db, rows, by_task)
    await attach_pr_chip(db, rows)
    await attach_agent_worked(db, rows)
    return rows


# ── FORGE-W8: Ready on a board card (``metorite_forge.md`` §11.6a) ──────────


def agent_ready_allowed(organization_id: str | None) -> bool:
    """True when ``AGENT_READY_ORGS`` holds the org, or holds ``*``. Default
    OFF (FORGE-W8, task 6065).

    The one reader of the flag. :func:`attach_agent_ready` and the route
    ``POST /projects/agent-runs/{run_id}/seen`` each ask here, so a flip moves
    both. The org comes from the session, never from request input (R5). It
    reads ``get_settings()`` on each call, so a flag reload applies a change
    with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agent_ready_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


#: The key that :func:`attach_agent_ready` adds to a list row.
AGENT_READY_KEY = "agent_ready"

@functools.cache
def agent_ready_sql() -> str:
    """ONE statement for a page of task ids (``:ids``) and one viewer (``:me``).

    For each task it takes the NEWEST task run (by ``created_at`` then
    ``id``). A child run has no ``task_id`` (migration 475), so
    ``task_id IS NOT NULL`` leaves it out. It uses ``DISTINCT ON`` over the
    index ``pm_agent_runs_task``. It keeps that run only when all of these
    hold:

    * the run ended (``ended_at``) with the status ``completed``. So a failed
      newest run, an open newest run and a reopened run (``ended_at`` NULL)
      never read Ready;
    * no run of the task is open (:data:`_OPEN_LIST`, the open statuses of
      the pill). So Ready and the pill never disagree;
    * the viewer has no mark for the run that is as new as its end
      (``s.seen_at >= n.ended_at``). A mark hides the run only until it ends
      again, and a mark taken while the run was open hides nothing.

    The counts of files and links read the ONE window text of the card tiles
    (``agent_results.file_in_window_sql`` and ``link_in_window_sql``). Same
    window, no limit: a tile list stops at ``agent_results.MAX_RESULTS``, and
    a count does not. The org arm (:data:`BOUND_ORG_SQL`) is defence in depth
    beside FORCE RLS.

    Built on first use, because ``agent_results`` imports the attachments
    module, and that module imports ``core``.
    """
    from gateway.routes.projects.agent_results import (
        file_in_window_sql,
        link_in_window_sql,
    )

    files = file_in_window_sql("ta", "n.task_id", "n.member_email",
                               "n.created_at", "n.ended_at")
    links = link_in_window_sql("l", "n.task_id", "n.member_email", "n.client_via",
                               "n.created_at", "n.ended_at")
    return f"""
WITH newest AS (
  SELECT DISTINCT ON (r.task_id) r.task_id, r.id, r.status, r.created_at, r.ended_at,
         r.member_email, r.client_via, r.organization_id
    FROM pm_agent_runs r
   WHERE r.task_id = ANY(CAST(:ids AS uuid[]))
     AND r.task_id IS NOT NULL
     AND r.organization_id = {BOUND_ORG_SQL}
   ORDER BY r.task_id, r.created_at DESC, r.id DESC
)
SELECT n.task_id, n.id AS run_id, n.ended_at,
       (SELECT count(*) FROM pm_task_attachments ta
         WHERE {files}
           AND EXISTS (SELECT 1 FROM attachments a WHERE a.id = ta.attachment_id)) AS files,
       (SELECT count(*) FROM pm_task_refs l
         WHERE {links}) AS links
  FROM newest n
 WHERE n.status = 'completed'
   AND n.ended_at IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM pm_agent_runs o
                    WHERE o.task_id = n.task_id
                      AND o.task_id IS NOT NULL
                      AND o.organization_id = n.organization_id
                      AND o.status IN ({_OPEN_LIST}))
   AND NOT EXISTS (SELECT 1 FROM pm_agent_run_seen s
                    WHERE s.organization_id = n.organization_id
                      AND s.run_id = n.id
                      AND s.member_email = :me
                      AND s.seen_at >= n.ended_at)
"""


async def attach_agent_ready(db: Any, rows: list[dict[str, Any]], user: Any) -> list[dict[str, Any]]:
    """FORGE-W8. Give each row ``agent_ready``: ``{run_id, ended_at, files,
    links}`` when :func:`agent_ready_sql` finds its task Ready for the viewer,
    else ``None``. Mutates and returns *rows*.

    Off (:func:`agent_ready_allowed`), no row gets the key and no statement
    runs. On, ONE statement reads the whole page. Each row with the flag on
    gets the key, ``None`` included, because the client merges a row over its
    own copy, and a missing key would keep an old Ready on the card. The
    viewer is the address of the signed session, in lower case, never a value
    of the request (R5). The caller has already limited *rows* to the tasks
    that the viewer sees. Display data only: no gate reads it.
    """
    if not agent_ready_allowed(getattr(user, "organization_id", None)):
        return rows
    for row in rows:
        row[AGENT_READY_KEY] = None
    ids = [str(r["id"]) for r in rows if r.get("id")]
    me = str(getattr(user, "email", None) or "").strip().lower()
    if not ids or not me:
        return rows
    found = (await db.execute(text(agent_ready_sql()), {"ids": ids, "me": me})).fetchall()
    by_task = {str(f.task_id): f for f in found}
    for row in rows:
        hit = by_task.get(str(row.get("id")))
        if hit is not None:
            row[AGENT_READY_KEY] = {
                "run_id": str(hit.run_id),
                "ended_at": wire(hit.ended_at),
                "files": int(hit.files or 0),
                "links": int(hit.links or 0),
            }
    return rows


async def _attach_paused(db: Any, rows: list[dict[str, Any]], by_task: dict[str, Any]) -> None:
    """FLEET-4 (task 5084). While ``AGENT_LIMIT_ALERTS_ORGS`` holds the org,
    give each row ``paused_limit`` and ``paused_resets_at`` of the open run
    that the pill picked. Off, no row gets a key and no query runs. One query
    for the page, and none when the page has no open run. The viewer already
    sees each row and its pill. Display data only."""
    if not limit_pause.limits_on():
        return
    runs = [str(hit.run_id) for hit in by_task.values()
            if hit.run_status in AGENT_RUN_OPEN_STATUSES and getattr(hit, "run_id", None)]
    marks = await limit_pause.paused_marks(db, runs)
    for row in rows:
        hit = by_task.get(str(row["id"]))
        mark = marks.get(str(getattr(hit, "run_id", "")), (None, None))
        row["paused_limit"], row["paused_resets_at"] = mark


async def _attach_stranded(db: Any, rows: list[dict[str, Any]], by_task: dict[str, Any]) -> None:
    """Task 1045d. Fill ``agent_stranded`` from the open strand of each row's
    open run (the run that the pill picked). One query for the page, and none
    when the page has no open run."""
    runs = {str(hit.run_id): hit for hit in by_task.values()
            if hit.run_status in AGENT_RUN_OPEN_STATUSES and getattr(hit, "run_id", None)}
    if not runs:
        return
    strands = {str(f.run_id): f for f in (await db.execute(
        text(OPEN_STRANDS_SQL), {"ids": list(runs)})).fetchall()}
    for row in rows:
        hit = by_task.get(str(row["id"]))
        found = strands.get(str(getattr(hit, "run_id", ""))) if hit is not None else None
        if found is not None:
            row["agent_stranded"] = stranded_of(found, getattr(hit, "idle_s", None))


# ── WS-55 EA-13d: the PR chip (external_agent_access.md §12.2 item 2, EA3-48) ──

#: One query for the page. The partition picks ONE pull request for each task,
#: by EA3-48: an open or draft one first, the newest by ``pr_updated_at``. Else
#: the newest merged one, else the newest closed one. ``total`` counts every
#: pull request of the task whose state is read, so ``more`` is ``total - 1``.
#: A reference that GitHub has not been read for (``state`` NULL) has no word
#: for the chip, so it neither shows nor counts.
_PR_CHIP_SQL = """
SELECT x.task_id, x.ref, x.url, x.title, x.state, x.checks_state, x.checks_summary,
       x.merged_at, x.total
  FROM (
    SELECT r.task_id, r.ref, r.url, r.title, r.state, r.checks_state,
           r.checks_summary, r.merged_at,
           row_number() OVER (
             PARTITION BY r.task_id
             ORDER BY CASE r.state WHEN 'open' THEN 0 WHEN 'draft' THEN 0
                                   WHEN 'merged' THEN 1 ELSE 2 END,
                      COALESCE(r.pr_updated_at, r.updated_at) DESC,
                      r.created_at DESC, r.id DESC) AS rn,
           count(*) OVER (PARTITION BY r.task_id) AS total
      FROM pm_task_refs r
     WHERE r.task_id = ANY(CAST(:ids AS uuid[]))
       AND r.kind = 'pull_request' AND r.provider = 'github'
       AND r.state IN ('open', 'draft', 'merged', 'closed')
  ) x
 WHERE x.rn = 1
"""


def _checks_summary(value: Any) -> dict[str, int] | None:
    """The checks counts as a plain object of integers, or ``None``."""
    if isinstance(value, str):
        import json

        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, dict):
        return None
    return {str(k): int(v) for k, v in value.items()
            if isinstance(v, int) and not isinstance(v, bool)}


def _pr_chip(hit: Any) -> dict[str, Any]:
    repo, _, number = str(hit.ref).rpartition("#")
    merged = getattr(hit, "merged_at", None)
    return {
        "repo": repo,
        "number": int(number) if number.isdigit() else None,
        "state": hit.state,
        "checks_state": hit.checks_state,
        "checks_summary": _checks_summary(hit.checks_summary),
        "url": hit.url,
        # Beyond the shape of the spec: the hover shows the title (EA3-41),
        # and the strip's "merged this week" button reads the merge time.
        "title": hit.title,
        "merged_at": merged.isoformat() if merged is not None else None,
        "more": max(int(hit.total) - 1, 0),
    }


async def attach_pr_chip(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fill each row's ``pr``: ``{repo, number, state, checks_state,
    checks_summary, url, title, merged_at, more}``, or ``None`` for a task with
    no pull request reference. ONE query for the whole list, never one for each
    row (EA-13d, P5). The session is bound to the tenant, so a reference of
    another organization is out of reach under RLS (P3)."""
    for row in rows:
        row["pr"] = None
    ids = [str(r["id"]) for r in rows if r.get("id")]
    if not ids:
        return rows
    found = (await db.execute(text(_PR_CHIP_SQL), {"ids": ids})).fetchall()
    by_task = {str(r.task_id): r for r in found}
    for row in rows:
        hit = by_task.get(str(row["id"]))
        if hit is not None:
            row["pr"] = _pr_chip(hit)
    return rows


#: The states that read as "working" on the strip: the agent has the task, and
#: the run is live, answered or idle (EA3-43). ONE copy: the summary strip, the
#: analytics and :func:`agent_focus_clause` read it here. Task 1045a: a
#: ``waiting`` run still holds its task, so the strip counts it as working.
WORKING_STATES: tuple[str, ...] = ("working", "answered", "stale", "waiting")

#: The five foci of the agent strip, in the order it draws them. ``waiting`` is
#: "Waiting on me". The list filter ``agent_focus`` accepts exactly these.
AGENT_FOCI: tuple[str, ...] = ("queued", "working", "waiting", "review", "merged")

#: SW-5. The two hold filters of the board, on the same ``agent_focus``
#: parameter. ``held``: an open run keeps the task. ``free``: none does, by the
#: ``unheld`` rule. The strip has no button for them, so they stay out of
#: :data:`AGENT_FOCI`, which the summary counts.
HOLD_FOCI: tuple[str, ...] = ("held", "free")

#: The one named parameter of :func:`agent_focus_clause`: the lower-cased
#: address of the SESSION's member. The route binds it, never the request (R11).
AGENT_FOCUS_ME = "af_me"

#: The foci that read the agent run state, and so need the runs flag.
_RUN_FOCI = frozenset({"queued", "working", "waiting"})


def _state_exists(condition: str) -> str:
    """``EXISTS`` over the ONE pill row of the task ``t`` (:func:`agent_state_sql`)."""
    return (
        f"EXISTS (SELECT 1 FROM ({agent_state_sql('r.task_id = t.id')}) s"
        f" WHERE {condition})"
    )


def _pull_request_exists(condition: str) -> str:
    return (
        "EXISTS (SELECT 1 FROM pm_task_refs ar WHERE ar.task_id = t.id"
        " AND ar.kind = 'pull_request' AND ar.provider = 'github'"
        f" AND {condition})"
    )


def agent_focus_clause(focus: str, *, stand_in_role: bool = False) -> str:
    """The WHERE predicate of one agent-strip focus, over the task alias ``t``.

    ⚠️ **ONE text for the strip and the list.** ``agent_summary`` counts the
    tasks that this predicate keeps, and ``GET /projects/tasks?agent_focus=``
    filters by it, so a count and the rows behind it cannot disagree. Paging
    happens in SQL, so the filter has to be a WHERE clause too.

    * ``queued``: the pill state is ``queued``. ``working``: it is one of
      :data:`WORKING_STATES`. Both read :func:`agent_state_sql`, the text that
      fills the card pill.
    * ``waiting``: the "Waiting on me" rule of §12.1. The pill state is
      ``awaiting`` and the run is the caller's (``:af_me``, bound by the
      route), or the caller is assigned to the task. With
      ``AGENT_QUESTIONS_ORGS`` on for the bound tenant, it reads
      ``agent_runs.person_may_answer_sql`` instead, so "Waiting on me" and the
      list "For me" name the same people (§12.8, D-EA-14). The creator of the
      task then counts too, and so does the person that the open question
      names in ``for`` (AP-16, D239). It also reads ``agent_runs.listed_question_sql``
      over the task's one open run. So a closed task counts in neither, and a
      typed archive request counts for the run's member only, in both.
    * ``held`` and ``free`` (SW-5): the lease. ``free`` is :func:`unheld_clause`,
      the text of the ``unheld`` filter, and ``held`` is its negation. They read
      no pill state, so the runs flag does not change them.
    * ``review``: an open or draft GitHub pull request, and the task is not in
      a closing category. ``merged``: a pull request merged in the last 7 days.

    While ``agent_runs_enabled`` is off the three run foci keep nothing, as
    the cards show no pill. The two pull request foci do not read the flag.
    An unknown focus is a ``ValueError``: the route turns it into a 422.

    SW-121e (Q24d). ``waiting`` reads ``person_may_answer_sql`` under the
    ``agent_runs.ReaderRule`` of the bound tenant. *stand_in_role* is the
    answer of ``agent_runs.holds_stand_in_role`` for the caller's session.
    With ``AGENT_ANSWER_ADDRESSEE_ORGS`` off, the text is the one of ``main``.
    """
    if focus == "free":
        return unheld_clause()
    if focus == "held":
        return f"NOT ({unheld_clause()})"
    if focus not in AGENT_FOCI:
        raise ValueError(
            f"Unknown agent focus '{focus}'. One of: {list(AGENT_FOCI + HOLD_FOCI)}.")
    if focus in _RUN_FOCI and not agent_runs_enabled():
        return "false"
    if focus == "queued":
        return _state_exists("s.state = 'queued'")
    if focus == "working":
        working = ", ".join(f"'{s}'" for s in WORKING_STATES)
        return _state_exists(f"s.state IN ({working})")
    if focus == "waiting":
        if agent_questions_allowed(current_tenant()):
            # A lazy import: `agent_runs` imports this module.
            from gateway.routes.projects.agent_runs import (
                listed_question_sql,
                person_may_answer_sql,
                reader_rule,
            )

            # The pill row names its run `run_id`. A task has one open run at
            # most (`pm_agent_runs_one_open_per_task`), so the awaiting run of
            # the task is the run of the pill. AP-16 reads the run id for the
            # person that the open question is for.
            rule = reader_rule(current_tenant(),
                               stand_in_role="TRUE" if stand_in_role else "FALSE")
            return _state_exists(
                "s.state = 'awaiting' AND "
                f"{person_may_answer_sql('s', me=AGENT_FOCUS_ME, run_id='s.run_id', rule=rule)}"
                " AND EXISTS (SELECT 1 FROM pm_agent_runs qr"
                " WHERE qr.task_id = s.task_id AND qr.task_id IS NOT NULL"
                f" AND qr.status = 'awaiting'"
                f" AND {listed_question_sql('qr', me=AGENT_FOCUS_ME)})"
            )
        return _state_exists(
            "s.state = 'awaiting'"
            f" AND (lower(s.member_email) = :{AGENT_FOCUS_ME}"
            "  OR EXISTS (SELECT 1 FROM pm_task_assignees a"
            f"             WHERE a.task_id = s.task_id AND lower(a.assignee) = :{AGENT_FOCUS_ME}))"
        )
    if focus == "review":
        closed = ", ".join(f"'{c}'" for c in sorted(CLOSING_CATEGORIES))
        return (
            _pull_request_exists("ar.state IN ('open', 'draft')")
            + " AND EXISTS (SELECT 1 FROM pm_task_statuses ast"
            f" WHERE ast.id = t.status_id AND ast.category NOT IN ({closed}))"
        )
    return _pull_request_exists(
        "ar.state = 'merged' AND ar.merged_at >= now() - interval '7 days'"
    )


def agent_filter_clauses(
    agent_focus: str | None, agent_worked: bool, me: str, *, stand_in_role: bool = False,
) -> tuple[list[str], dict[str, Any]]:
    """The WHERE pieces and bind params of the two agent filters (task #986).

    ONE helper for ``GET /projects/tasks`` and the CSV export, so a file holds
    the rows that the board shows. An unknown focus is a **422** that lists the
    allowed values. *me* is the SESSION's member (``actor(user)``), never a
    name from the request (R11). Neither filter is in a saved view.
    *stand_in_role* is ``agent_runs.holds_stand_in_role`` of the same session
    (SW-121e).
    """
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if agent_focus is not None:
        if agent_focus not in AGENT_FOCI + HOLD_FOCI:
            raise HTTPException(
                status_code=422,
                detail=(f"Unknown agent focus '{agent_focus}'."
                        f" One of: {list(AGENT_FOCI + HOLD_FOCI)}."),
            )
        clauses.append(agent_focus_clause(agent_focus, stand_in_role=stand_in_role))
        params[AGENT_FOCUS_ME] = me.strip().lower()
    if agent_worked:
        from gateway.routes.projects.agent_worked import agent_worked_sql

        # "Now" is every row that exists, as `attach_agent_worked` reads it.
        clauses.append(agent_worked_sql("t.id", "'infinity'::timestamptz"))
    return clauses, params


#: The ``before`` of a read at this moment (see :func:`attach_agent_worked`).
_READ_HORIZON = datetime(9999, 1, 1, tzinfo=UTC)


async def attach_agent_worked(db: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fill each row's ``agent_worked`` through the ONE predicate of
    ``agent_worked.py`` (EA-13e, EA3-49), read now. One query for the list."""
    from gateway.routes.projects import agent_worked

    for row in rows:
        row["agent_worked"] = False
    ids = [str(r["id"]) for r in rows if r.get("id")]
    if not ids:
        return rows
    # "Now" is every row that exists: no row is created in the future, and a
    # client clock that runs ahead of the database's cannot hide a fresh run.
    worked = await agent_worked.worked_among(db, ids, _READ_HORIZON)
    for row in rows:
        row["agent_worked"] = str(row.get("id")) in worked
    return rows
