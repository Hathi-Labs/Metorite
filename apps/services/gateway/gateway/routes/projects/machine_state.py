"""Projects · the state of a machine: down, resting or not in use (MCAP-6a, task 7136).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.19, MCAP-6.

**The rule: work decides, not the connection.** A silent machine that held live
work is ``down``. A silent machine with no live work is ``resting``. A machine
that a person set aside, or that is silent with no run for 14 days, is
``not_in_use``. Any other machine is ``active``.

:func:`machine_states` is the ONE function that gives the state. The map read
(``agent_summary``), ``GET /agent-machines`` (``box_health``) and the MCP tools
read it, and no client works out a state. :func:`decide` is its pure half: it
reads no database and no clock.

**Two sources of silence.**

* ``report``. The machine sent health reports up to its silence. It is silent
  after 10 minutes on a server and 30 minutes on a computer. One agent with
  live work makes it ``down``.
* ``runs``. No report covers the silence. The machine is silent when no agent
  on it did anything for 30 minutes. Two agents with live work make it ``down``,
  and a screen says "seems down", because nobody asked the machine.

**The clock is the clock of the agent** (``last_agent_activity_at``), never
``filters.run_life_at_sql``. A push, a CI event or an answer of a person moves
the clock of a run while the machine is off.

**An agent, not a run.** One agent may hold many runs. The newest run of an
agent decides for it. These do not count as live work: a run that waits on a
person (``awaiting``), a run that ended before the silence, and an agent that a
Claude limit stopped (``limit_pause.stopped_by_limit_sql``).

**A shared server.** Two members may run agents on one server under one name.
For a server, a sign of life of any member keeps the machine alive for all. For
a computer, only the signs of its own member count, because two people may both
name a laptop "Mac".

**Visibility (D12).** This module reads each run of the bound organization to
judge a machine, and it returns no run to a caller. The map counts only the
agents that its own ``seen`` text gives (:func:`map_rows`). ``GET
/agent-machines`` keeps the SW-77b rule: own machines, or ``data:org:read``.

**The mark** "Not in use" is a row of ``agent_machine_marks``, and this module
is its one writer. A mark older than the newest sign of life has no effect.

**Dark** behind ``AGENT_MACHINE_STATE_ORGS``
(``agent_oauth.machine_state_allowed``). Off, no caller reads anything here.

The name of a machine is untrusted display data. It grants nothing.

Fences: ``tests/unit/test_machine_state.py`` (the pure rule) and
``tests/unit/test_machine_state_r8.py`` (R8, two organizations).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from acb_auth import agent_oauth
from acb_common.db import current_tenant
from gateway.routes.projects.filters import AGENT_RUN_OPEN_STATUSES
from gateway.routes.projects.limit_pause import stopped_by_limit_sql
from sqlalchemy import text

ACTIVE, DOWN, RESTING, NOT_IN_USE = "active", "down", "resting", "not_in_use"
#: The states of a machine. The edge holds a pinned copy.
MACHINE_STATES: tuple[str, ...] = (ACTIVE, DOWN, RESTING, NOT_IN_USE)

SOURCE_REPORT, SOURCE_RUNS = "report", "runs"
#: What told Metorite about the silence. The edge holds a pinned copy.
MACHINE_STATE_SOURCES: tuple[str, ...] = (SOURCE_REPORT, SOURCE_RUNS)

#: No report for this long is silence, by the kind of the machine.
REPORT_SILENT = {True: timedelta(minutes=10), False: timedelta(minutes=30)}
#: No event of an agent for this long is silence, with no report.
RUNS_SILENT = timedelta(minutes=30)
#: Live work is a run with an event in this window before the silence.
LIVE_WINDOW = timedelta(hours=2)
#: With no report, this many agents must stop before a machine reads down.
MIN_SILENT_AGENTS = 2
#: A silent machine with no run for this long is not in use.
UNUSED_AFTER = timedelta(days=14)
#: A machine with no sign of life for this long is not listed at all.
FORGET_AFTER = timedelta(days=90)
#: The most machines that one answer lists.
STATES_MAX = 200

#: The keys of one machine on the wire, in this order. ``agents`` counts the
#: agents that stopped, and it is 0 for a machine that is not down.
MACHINE_STATE_KEYS: tuple[str, ...] = (
    "person", "host", "host_kind", "state", "source", "down_since", "silent_since",
    "agents", "last_run_at", "marked")

#: The fixed clock of a test, or ``None`` for the database clock.
_fixed_now: datetime | None = None

_OPEN = frozenset(AGENT_RUN_OPEN_STATUSES)


def states_on() -> bool:
    """True when ``AGENT_MACHINE_STATE_ORGS`` holds the bound tenant. The
    organization is the one of the session, never request input (R5)."""
    return bool(agent_oauth.machine_state_allowed(current_tenant()))


def host_key(value: Any) -> str:
    """The name of a machine after a trim and a case fold (§3.12.19 rule 4),
    or ``""``. ``lower(btrim(...))`` of the SQL is its twin."""
    return str(value or "").strip(" ").lower()


# ── The pure rule ───────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RunFact:
    """One run near the newest event of its machine."""

    id: str
    agent: str
    status: str
    agent_at: datetime
    waiting_until: datetime | None = None
    ended_at: datetime | None = None
    #: A report said, after the last event of the run, that a limit stopped it.
    limited: bool = False


@dataclass(frozen=True)
class MachineFacts:
    """What Metorite knows about one machine of one member."""

    person: str
    host: str | None
    kind: str | None = None
    server: bool = False
    #: The newest agent event of the member on this machine.
    run_at: datetime | None = None
    #: The newest agent event and report of ANY member. A server only.
    shared_at: datetime | None = None
    reported_at: datetime | None = None
    marked_at: datetime | None = None
    runs: tuple[RunFact, ...] = ()


@dataclass(frozen=True)
class MachineState:
    """The state of one machine. ``stopped`` maps an agent to its open runs.
    It stays in the server: a caller sends only a count of it."""

    person: str
    host: str | None
    kind: str | None
    state: str
    source: str | None = None
    silent_since: datetime | None = None
    last_run_at: datetime | None = None
    marked: bool = False
    stopped: dict[str, tuple[str, ...]] = field(default_factory=dict)


def _stopped(facts: MachineFacts, silent_since: datetime, now: datetime,
             ) -> tuple[dict[str, tuple[str, ...]], int]:
    """The agents with live work at *silent_since*, each with its open runs,
    and the count of the agents that are proof of an outage.

    An agent in a declared wait that still runs is no proof: it said that it
    would be quiet. An agent whose run somebody closed after the machine was
    already silent is proof, so a machine stays down while its work moves."""
    newest: dict[str, RunFact] = {}
    open_runs: dict[str, list[str]] = {}
    for run in facts.runs:
        if run.agent_at < silent_since - LIVE_WINDOW:
            continue
        held = newest.get(run.agent)
        if held is None or (run.agent_at, run.id) > (held.agent_at, held.id):
            newest[run.agent] = run
        if run.status in _OPEN and run.status != "awaiting":
            open_runs.setdefault(run.agent, []).append(run.id)
    live: dict[str, tuple[str, ...]] = {}
    proof = 0
    for agent, run in newest.items():
        if run.limited or run.status == "awaiting":
            continue
        is_open = run.status in _OPEN
        if not is_open and (run.ended_at is None
                            or run.ended_at < silent_since + RUNS_SILENT):
            continue
        if is_open:
            live[agent] = tuple(sorted(open_runs[agent]))
        if run.waiting_until is None or run.waiting_until <= now:
            proof += 1
    return live, proof


def decide(facts: MachineFacts, now: datetime) -> MachineState:
    """The state of one machine at *now*. Pure: no database and no clock."""
    def answer(state: str, **more: Any) -> MachineState:
        return MachineState(person=facts.person, host=facts.host, kind=facts.kind,
                            state=state, last_run_at=facts.run_at, **more)

    signs = [t for t in (facts.run_at, facts.reported_at,
                         facts.shared_at if facts.server else None) if t is not None]
    if not signs:
        return answer(RESTING)
    last = max(signs)
    if facts.marked_at is not None and facts.marked_at >= last:
        return answer(NOT_IN_USE, silent_since=last, marked=True)
    # A report covers the silence only when it went on until the silence. An
    # old report of a reporter that stopped says nothing about today.
    allowed = REPORT_SILENT[facts.server]
    by_report = facts.reported_at is not None and facts.reported_at >= last - allowed
    if now - last < (allowed if by_report else RUNS_SILENT):
        return answer(ACTIVE)
    source = SOURCE_REPORT if by_report else SOURCE_RUNS
    if facts.run_at is None or now - facts.run_at >= UNUSED_AFTER:
        return answer(NOT_IN_USE, source=source, silent_since=last)
    live, proof = _stopped(facts, last, now)
    if live and (by_report or proof >= MIN_SILENT_AGENTS):
        return answer(DOWN, source=source, silent_since=last, stopped=live)
    return answer(RESTING, source=source, silent_since=last)


# ── The read ────────────────────────────────────────────────────────────────

#: The runs of the bound organization near the newest event of their machine.
#: ``agent_key`` is the agent of a run: the connection with the label, else
#: with the session. It stays in the server. ``shared_at`` and ``is_server``
#: look at every member that used the same name. A run that no agent started
#: has no agent event, so it is not here.
_RUNS_SQL = """
WITH named AS (
    SELECT r.id, r.organization_id, r.member_email, r.agent_host, r.agent_label,
           lower(btrim(r.member_email)) AS person,
           lower(btrim(r.agent_host)) AS host_key, btrim(r.agent_host) AS host,
           r.agent_host_kind AS kind, r.status, r.waiting_until, r.ended_at,
           concat_ws('|', CAST(r.connection_id AS text),
                     COALESCE('l:' || r.agent_label,
                              'k:' || COALESCE(r.session_key, CAST(r.id AS text)))) AS agent_key,
           COALESCE(r.last_agent_activity_at, r.started_at) AS agent_at
      FROM pm_agent_runs r
     WHERE r.organization_id = CAST(:org AS uuid)
       AND r.task_id IS NOT NULL
       AND btrim(r.agent_host) <> ''
       AND COALESCE(r.last_agent_activity_at, r.started_at)
           >= CAST(:now AS timestamptz) - make_interval(secs => :forget_s)
), spans AS (
    SELECT named.*,
           max(agent_at) OVER (PARTITION BY person, host_key) AS run_at,
           max(agent_at) OVER (PARTITION BY host_key) AS shared_at,
           COALESCE(bool_or(kind = 'server') OVER (PARTITION BY host_key), false) AS is_server
      FROM named
)
SELECT r.id, r.person, r.host_key, r.host, r.kind, r.status, r.waiting_until, r.ended_at,
       r.agent_key, r.agent_at, r.run_at, r.shared_at, r.is_server,
       """ + stopped_by_limit_sql("r", "r.agent_at") + """ AS limited
  FROM spans r
 WHERE r.agent_at >= r.run_at - make_interval(secs => :live_s)
 ORDER BY r.person, r.host_key, r.agent_at DESC, r.id DESC
"""

_MARKS_SQL = """
SELECT member_email AS person, host_key, not_in_use_at
  FROM agent_machine_marks
 WHERE organization_id = CAST(:org AS uuid)
"""

_NOW_SQL = "SELECT COALESCE(CAST(:now AS timestamptz), now()) AS now"


def _newest(*times: datetime | None) -> datetime | None:
    found = [t for t in times if t is not None]
    return max(found) if found else None


def gather(runs: Iterable[Any], reports: Iterable[Any], marks: Iterable[Any],
           ) -> list[MachineFacts]:
    """The facts of each machine, from the rows of the three reads. Pure.

    A machine is a member and a name. A report with no name is a machine of
    its own that no run can match. A name that holds a box token is dropped
    (BOX-ON-3), and so is a machine that only cloud sandboxes named: a sandbox
    that ends is not a machine that went down."""
    by: dict[tuple[str, str], dict[str, Any]] = {}
    shared_report: dict[str, datetime] = {}

    def slot(person: str, key: str, host: str | None) -> dict[str, Any]:
        return by.setdefault((person, key), {
            "host": host, "kind": None, "server": False, "run_at": None, "shared_at": None,
            "reported_at": None, "runs": [], "kinds": set()})

    for r in runs:
        if agent_oauth.host_shown(r.host) is None:
            continue
        m = slot(r.person, r.host_key, r.host)
        m["run_at"], m["shared_at"] = r.run_at, r.shared_at
        m["server"] = bool(r.is_server)
        m["kind"] = m["kind"] or r.kind
        m["kinds"].add(r.kind)
        m["runs"].append(RunFact(
            id=str(r.id), agent=str(r.agent_key), status=str(r.status), agent_at=r.agent_at,
            waiting_until=r.waiting_until, ended_at=r.ended_at, limited=bool(r.limited)))
    for r in reports:
        label = agent_oauth.host_shown(r.host_label)
        key = host_key(label)
        m = slot(host_key(r.member_email), key or f"\x00{r.connection_id}", label if key else None)
        m["reported_at"] = _newest(m["reported_at"], r.reported_at)
        if key:
            shared_report[key] = max(shared_report.get(key, r.reported_at), r.reported_at)
    marked = {(m.person, m.host_key): m.not_in_use_at for m in marks}
    return [
        MachineFacts(
            person=person, host=m["host"], kind="server" if m["server"] else m["kind"],
            server=m["server"], run_at=m["run_at"],
            shared_at=_newest(m["shared_at"], shared_report.get(key)),
            reported_at=m["reported_at"], marked_at=marked.get((person, key)),
            runs=tuple(m["runs"]))
        for (person, key), m in by.items()
        if m["reported_at"] is not None or m["kinds"] != {"cloud"}
    ]


async def machine_states(db: Any, *, org: str) -> list[MachineState]:
    """The state of each machine of the bound organization *org*. The caller
    checked the flag (:func:`states_on`), and it decides which rows a viewer
    may see. It reads, and it writes nothing."""
    # Not at the top: `box_health` imports this module.
    from gateway.routes.box_health import machine_reports

    now = (await db.execute(text(_NOW_SQL), {"now": _fixed_now})).scalar_one()
    runs = (await db.execute(text(_RUNS_SQL), {
        "org": org, "now": now, "forget_s": int(FORGET_AFTER.total_seconds()),
        "live_s": int(LIVE_WINDOW.total_seconds())})).fetchall()
    reports = await machine_reports(db, org=org, since=now - FORGET_AFTER)
    marks = (await db.execute(text(_MARKS_SQL), {"org": org})).fetchall()
    return [decide(facts, now) for facts in gather(runs, reports, marks)]


# ── The wire ────────────────────────────────────────────────────────────────

_ORDER = {state: i for i, state in enumerate((DOWN, ACTIVE, RESTING, NOT_IN_USE))}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def state_out(m: MachineState, agents: int) -> dict[str, Any]:
    """One machine on the wire (:data:`MACHINE_STATE_KEYS`)."""
    return {
        "person": m.person, "host": m.host, "host_kind": m.kind, "state": m.state,
        "source": m.source,
        "down_since": _iso(m.silent_since) if m.state == DOWN else None,
        "silent_since": _iso(m.silent_since),
        "agents": agents if m.state == DOWN else 0,
        "last_run_at": _iso(m.last_run_at), "marked": m.marked,
    }


def _sorted(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Down first, then active, resting and not in use, each by its name."""
    rows.sort(key=lambda r: (_ORDER[r["state"]], str(r["host"] or "").lower(), r["person"]))
    return rows[:STATES_MAX]


def list_rows(states: Sequence[MachineState], *, member: str, everyone: bool,
              ) -> list[dict[str, Any]]:
    """The rows of ``GET /agent-machines``: the machines of *member*, or each
    one for a holder of ``data:org:read`` (*everyone*, the SW-77b rule)."""
    return _sorted([state_out(m, len(m.stopped)) for m in states
                    if everyone or (member and m.person == member)])


def stopped_runs(states: Sequence[MachineState]) -> list[str]:
    """The open runs of the machines that are down, for the ``seen`` check."""
    return sorted({run for m in states if m.state == DOWN
                   for runs in m.stopped.values() for run in runs})


def map_rows(states: Sequence[MachineState], *, seen: Collection[str],
             nodes: Collection[tuple[str, str]]) -> list[dict[str, Any]]:
    """The rows of one map answer.

    *seen* holds the stopped runs that the viewer may see in the scope of the
    map, and *nodes* the member and the machine of each listed session. A
    machine that is down shows only with one such run, and it counts those
    agents only. So a project map shows no outage of a machine that did not
    work on it. Any other state shows only for a machine of a listed session."""
    wanted = {(person, host_key(host)) for person, host in nodes}
    rows = []
    for m in states:
        if m.state == DOWN:
            agents = sum(1 for runs in m.stopped.values() if any(r in seen for r in runs))
            if agents:
                rows.append(state_out(m, agents))
        elif m.host is not None and (m.person, host_key(m.host)) in wanted:
            # The times of a machine of another person say more than the map
            # does, so a machine that is not down sends none (D12).
            rows.append({**state_out(m, 0), "silent_since": None, "last_run_at": None})
    return _sorted(rows)


# ── The mark ────────────────────────────────────────────────────────────────

_MARK_SQL = """
INSERT INTO agent_machine_marks (member_email, host_key, not_in_use_at)
VALUES (:person, :key, COALESCE(CAST(:now AS timestamptz), now()))
ON CONFLICT (organization_id, member_email, host_key)
DO UPDATE SET not_in_use_at = EXCLUDED.not_in_use_at
"""

_UNMARK_SQL = """
DELETE FROM agent_machine_marks
 WHERE organization_id = CAST(:org AS uuid)
   AND member_email = :person AND host_key = :key
"""


async def set_in_use(db: Any, *, org: str, person: str, host: str, in_use: bool,
                     ) -> MachineState | None:
    """Set one machine of *person* aside, or take it back. The state after
    the write, or ``None`` for a machine that the organization does not have.
    A machine that is active does not change: the caller refuses it."""
    key = host_key(host)

    async def find() -> MachineState | None:
        for m in await machine_states(db, org=org):
            if m.host is not None and m.person == person and host_key(m.host) == key:
                return m
        return None

    held = await find() if key else None
    if held is None or (held.state == ACTIVE and not in_use):
        return held
    await db.execute(text(_UNMARK_SQL if in_use else _MARK_SQL), (
        {"org": org, "person": person, "key": key} if in_use
        else {"person": person, "key": key, "now": _fixed_now}))
    return await find()


__all__ = [
    "ACTIVE",
    "DOWN",
    "MACHINE_STATES",
    "MACHINE_STATE_KEYS",
    "MACHINE_STATE_SOURCES",
    "NOT_IN_USE",
    "RESTING",
    "MachineFacts",
    "MachineState",
    "RunFact",
    "decide",
    "gather",
    "list_rows",
    "machine_states",
    "map_rows",
    "set_in_use",
    "states_on",
    "stopped_runs",
]
