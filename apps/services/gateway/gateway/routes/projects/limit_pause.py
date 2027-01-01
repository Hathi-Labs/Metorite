"""Projects · a run that waits on the Claude limit of its machine (LIMIT-1b).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.20, rules 4 to 8,
and the §3.7 amendment of 2026-12-01.

A box reports the limits that it ran out of in the body of
``report_box_health`` (``gateway/routes/box_health.py``, the one writer).
This module derives the paused state of a run from that record at read time.
It never writes ``pm_agent_run_strands`` or any other table, so a recovery
clears the state at the next report.

**The match (rule 5).** :func:`limit_match_sql` is the ONE server match of a
run to a limit: ``agent_host`` equals the host of the machine, and
``agent_label`` equals one of the lanes of the limit, each after a trim and a
case fold. It is the one statement that the label fence of §3.7 allows to
name ``agent_label`` in a where clause. Each caller adds the organization,
the member, the status and the time of the record. The match is display
data: it grants nothing, opens nothing and shows no row that the viewer
could not see. A lane that changes its label only loses the mark.

**The readers.** :func:`paused_limit_sql` gives the wire word of a run
(``usage_limit``, ``credits_out``, ``signed_out`` or NULL). FLEET-3 (task
5083) added ``signed_out``. The runs wire and the map read it
through :func:`paused_of`. The sweep of SW-10a skips a run that reads paused
(rule 8). The limit bell picks its tasks through :func:`limit_runs`.

**Dark (rule 9).** Each caller asks ``agent_oauth.limit_alerts_allowed``
first, with the organization of the session. Off, no caller runs this SQL.

Fence: ``tests/unit/test_agent_limit_alerts_r8.py`` (R8, two organizations).
"""

from __future__ import annotations

from typing import Any

from acb_auth import agent_oauth
from acb_common.db import current_tenant
from sqlalchemy import text


def limits_on() -> bool:
    """True when ``AGENT_LIMIT_ALERTS_ORGS`` holds the bound tenant. The
    organization is the one of the session, never request input (R5)."""
    return bool(agent_oauth.limit_alerts_allowed(current_tenant()))


#: The open statuses of a run that a limit can pause (rule 5).
OPEN_STATUSES_SQL = "('in_progress', 'awaiting')"


def limit_match_sql(run: str, lanes: str, host: str) -> str:
    """The ONE server match of rule 5 (§3.12.20) for the run alias *run*.

    *lanes* is a SQL expression of a JSON array of lane names, and *host* a
    SQL text expression of the host label of the machine. The run matches
    when its machine is that host and its label is one of those lanes, each
    side after a trim and a case fold. A NULL or an empty name on any side
    never matches, as ``hostLabelMatches`` of ``lib/agentTree.ts`` does.
    """
    return (
        f"btrim({run}.agent_host) <> ''"
        f" AND lower(btrim({run}.agent_host)) = lower(btrim({host}))"
        f" AND EXISTS (SELECT 1 FROM jsonb_array_elements_text({lanes}) AS lane(name)"
        f" WHERE btrim(lane.name) <> ''"
        f" AND lower(btrim(lane.name)) = lower(btrim({run}.agent_label)))"
    )


#: Rule 8 (§3.12.20). The sweep skips a paused run only while its limit is
#: young. The start of a limit is the earliest of the ``since`` of the box,
#: the ``seen_at`` of the server and now. So a bad or future ``since`` never
#: stretches the skip. With ``resets_at``, the limit is young until the later
#: of ``resets_at`` + 2 hours and the start + 24 hours. With no ``resets_at``,
#: until the start + 24 hours. Never past the start + 8 days. ``GREATEST``
#: and ``LEAST`` skip a NULL, so a missing time drops out.
SKIP_AFTER_RESET = "2 hours"
SKIP_FROM_START = "24 hours"
SKIP_MAX = "8 days"
_LIMIT_START_SQL = (
    "LEAST(CAST(m.lim ->> 'since' AS timestamptz),"
    " CAST(m.lim ->> 'seen_at' AS timestamptz), now())"
)
YOUNG_SQL = (
    f"now() < LEAST({_LIMIT_START_SQL} + interval '{SKIP_MAX}',"
    f" GREATEST({_LIMIT_START_SQL} + interval '{SKIP_FROM_START}',"
    f" CAST(m.lim ->> 'resets_at' AS timestamptz) + interval '{SKIP_AFTER_RESET}'))"
)


def _quoted(word: str) -> str:
    """A closed word of ``agent_oauth`` as a SQL literal. The words are
    constants of the code, never request input."""
    assert word.replace("_", "").isalnum(), word
    return f"'{word}'"


_PAUSE_WORDS = agent_oauth.BOX_LIMIT_PAUSE_WORDS
#: FLEET-3. The wire word of the kind of ``m.lim``: one ``WHEN`` for each
#: kind, and no ``ELSE``.
_WORD_SQL = (
    "CASE m.lim ->> 'kind' "
    + " ".join(f"WHEN {_quoted(k)} THEN {_quoted(w)}" for k, w in _PAUSE_WORDS.items())
    + " END"
)
#: FLEET-3. The closed kinds, so an unknown kind never matches.
_KINDS_SQL = "(" + ", ".join(_quoted(k) for k in _PAUSE_WORDS) + ")"
#: FLEET-3. The rank of a kind by ``BOX_LIMIT_PAUSE_ORDER``: lower wins.
_RANK_SQL = (
    "CASE m.lim ->> 'kind' "
    + " ".join(
        f"WHEN {_quoted(k)} THEN {agent_oauth.BOX_LIMIT_PAUSE_ORDER.index(w)}"
        for k, w in _PAUSE_WORDS.items()
    )
    + " END"
)


def paused_limit_sql(run: str = "r", *, young: bool = False) -> str:
    """A scalar subquery: the wire word of the newest fresh limit of the
    member's machines that matches the open run *run*, else NULL. The
    organization and the member of the record are those of the run, and the
    record is at most ``BOX_LIMIT_FRESH_S`` old (rule 6). When more than
    one kind matches, the order of ``BOX_LIMIT_PAUSE_ORDER`` decides:
    ``credits_out``, then ``signed_out``, then ``usage_limit``. Each kind has
    its own ``WHEN``, and a kind outside the closed list never matches
    (FLEET-3), so it never reads as ``usage_limit``.

    With *young* (the sweep only), a limit counts only while
    :data:`YOUNG_SQL` holds. So a stranded run that a limit stopped for
    good gets the ``agent_quiet`` nudge again. The display never passes it."""
    return f"(SELECT {_WORD_SQL}{_newest_limit_sql(run, young=young)})"


def _newest_limit_sql(run: str, *, young: bool = False) -> str:
    """The ``FROM`` to ``LIMIT 1`` of :func:`paused_limit_sql`: the one limit
    item ``m.lim`` that holds the open run *run*."""
    match = limit_match_sql(run, "m.lim -> 'lanes'", "h.host_label")
    return (
        "  FROM agent_box_health h"
        "  CROSS JOIN LATERAL jsonb_array_elements(h.limits) AS m(lim)"
        f" WHERE h.organization_id = {run}.organization_id"
        f"   AND h.member_email = lower(btrim({run}.member_email))"
        f"   AND {run}.status IN {OPEN_STATUSES_SQL}"
        f"   AND m.lim ->> 'kind' IN {_KINDS_SQL}"
        "   AND h.limits_at >= now()"
        f"       - make_interval(secs => {int(agent_oauth.BOX_LIMIT_FRESH_S)})"
        f"   AND {match}"
        + (f"   AND {YOUNG_SQL}" if young else "")
        + f"  ORDER BY {_RANK_SQL}, h.limits_at DESC NULLS LAST"
        "  LIMIT 1"
    )


def stopped_by_limit_sql(run: str, at: str) -> str:
    """MCAP-6a (§3.12.19). True in SQL when the machine of the run *run* said,
    after *at* (the last event of its agent), that a Claude limit stopped it:
    a limit names the lane of the run (:func:`limit_match_sql`, the ONE
    match). Such a run is not live work.

    ⚠️ It does not read ``quota_state``. A reporter sends ``limited`` when ONE
    lane is at its limit, and that must not hide the outage of the others. The
    list itself must be as new as *at*, because a report with no list keeps the
    old one. There is no other age limit: a machine that is off sends no new
    list, and the last one still says why its agents stopped."""
    match = limit_match_sql(run, "m.lim -> 'lanes'", "h.host_label")
    return (
        "EXISTS (SELECT 1 FROM agent_box_health h"
        f" WHERE h.organization_id = {run}.organization_id"
        f"   AND h.member_email = lower(btrim({run}.member_email))"
        f"   AND lower(btrim(h.host_label)) = lower(btrim({run}.agent_host))"
        f"   AND h.limits_at >= {at}"
        "   AND EXISTS (SELECT 1 FROM jsonb_array_elements("
        "                   COALESCE(h.limits, CAST('[]' AS jsonb))) AS m(lim)"
        f"               WHERE m.lim ->> 'kind' IN {_KINDS_SQL} AND {match}))"
    )


#: FLEET-4. The reset time of ``m.lim``, for a ``subscription`` limit whose
#: reset is still to come. Else NULL, so no surface promises a past time.
_RESETS_SQL = (
    "CASE WHEN m.lim ->> 'kind' = 'subscription'"
    "  AND CAST(m.lim ->> 'resets_at' AS timestamptz) > now()"
    " THEN m.lim ->> 'resets_at' END"
)

#: The wire word and the reset time of each task run of ``:ids`` that reads
#: paused, in the bound org. Both come from the same limit item.
_PAUSED_RUNS_SQL = (
    "SELECT r.id, p.paused, p.resets_at"
    "  FROM pm_agent_runs r"
    f" CROSS JOIN LATERAL (SELECT {_WORD_SQL} AS paused, {_RESETS_SQL} AS resets_at"
    f"{_newest_limit_sql('r')}) p"
    " WHERE r.id = ANY(CAST(:ids AS uuid[])) AND r.task_id IS NOT NULL"
)


async def paused_marks(db: Any, run_ids: list[str]) -> dict[str, tuple[str, str | None]]:
    """``{run_id: (word, resets_at)}`` for each run of *run_ids* that reads
    paused. One query for the list. The caller checked the flag and that the
    viewer may see each run."""
    if not run_ids:
        return {}
    rows = (await db.execute(text(_PAUSED_RUNS_SQL), {"ids": run_ids})).fetchall()
    return {
        str(r.id): (str(r.paused), str(r.resets_at) if r.resets_at else None)
        for r in rows
        if r.paused is not None
    }


async def paused_of(db: Any, run_ids: list[str]) -> dict[str, str]:
    """``{run_id: word}`` of :func:`paused_marks`, for the map."""
    return {run: mark[0] for run, mark in (await paused_marks(db, run_ids)).items()}


#: The task runs of one member that match one limit of one machine, newest
#: first. ``:recent`` adds the runs that ended in the last 24 hours, for the
#: "back" bell of a recovery (§3.12.20, LIMIT-1b).
_LIMIT_RUNS_SQL = (
    "SELECT r.id, r.task_id"
    "  FROM pm_agent_runs r"
    " WHERE r.organization_id = CAST(:org AS uuid)"
    "   AND lower(btrim(r.member_email)) = :member"
    "   AND r.task_id IS NOT NULL"
    f"   AND (r.status IN {OPEN_STATUSES_SQL}"
    "        OR (CAST(:recent AS boolean)"
    "            AND r.ended_at >= now() - interval '24 hours'))"
    f"   AND {limit_match_sql('r', 'CAST(:lanes AS jsonb)', 'CAST(:host AS text)')}"
    " ORDER BY r.created_at DESC, r.id DESC"
    " LIMIT :n"
)

#: The most runs that one bell looks at.
LIMIT_RUNS_MAX = 50


async def limit_runs(
    db: Any,
    *,
    org: str,
    member: str,
    host: str | None,
    lanes_json: str,
    recent: bool,
) -> list[str]:
    """The task ids of the runs that match one limit, newest run first, with
    no repeat. *org* and *member* come from the session and the connection
    row, never from request input (R5). No host means no match."""
    if not host:
        return []
    rows = (
        await db.execute(
            text(_LIMIT_RUNS_SQL),
            {
                "org": org,
                "member": member,
                "host": host,
                "lanes": lanes_json,
                "recent": recent,
                "n": LIMIT_RUNS_MAX,
            },
        )
    ).fetchall()
    seen: list[str] = []
    for row in rows:
        task = str(row.task_id)
        if task not in seen:
            seen.append(task)
    return seen


__all__ = [
    "LIMIT_RUNS_MAX",
    "YOUNG_SQL",
    "limit_match_sql",
    "limit_runs",
    "limits_on",
    "paused_limit_sql",
    "paused_marks",
    "paused_of",
    "stopped_by_limit_sql",
]
