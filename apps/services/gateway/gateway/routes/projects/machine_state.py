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

**The close of a run is no sign of life.** An orchestrator on another machine
releases the runs of a dead machine, and that act must not revive it. The last
event before the close counts. ⚠️ A note from another machine on a run that
stays open does count, because no row says which machine sent it.

**A shared server.** Two members may run agents on one server under one name.
The members whose own runs call it a server share its signs of life and its
proof. For a computer, only the signs of its own member count, because two
people may both name a laptop "Mac".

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
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from acb_auth import agent_oauth
from acb_common import get_logger
from acb_common.db import current_tenant
from gateway.routes.projects.agent_runs import _not_before_reopen_sql
from gateway.routes.projects.filters import AGENT_RUN_OPEN_STATUSES
from gateway.routes.projects.limit_pause import stopped_by_limit_sql
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

_log = get_logger("gateway.machine_state")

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
#: The note that comes with the close of a run is this near to it.
CLOSE_MARGIN = timedelta(minutes=2)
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
    or ``""``. Only for two names that both come through here. The database
    folds some letters in another way, so a key of a row is always its own
    ``lower(btrim(...))``."""
    return str(value or "").strip(" ").lower()


def _newest(*times: datetime | None) -> datetime | None:
    found = [t for t in times if t is not None]
    return max(found) if found else None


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
    #: A closed run with no label. Its session is gone, so no agent owns it.
    nameless: bool = False
    #: A closed run whose agent waited for the answer of a person at the close.
    asked: bool = False


@dataclass(frozen=True)
class MachineFacts:
    """What Metorite knows about one machine of one member."""

    person: str
    host: str | None
    kind: str | None = None
    server: bool = False
    #: The newest agent event of the member on this machine.
    run_at: datetime | None = None
    #: The newest agent event and report of each member whose own runs call
    #: this name a server. A server only.
    shared_at: datetime | None = None
    reported_at: datetime | None = None
    marked_at: datetime | None = None
    runs: tuple[RunFact, ...] = ()
    #: The runs of the other members on the same server. A server only.
    others: tuple[RunFact, ...] = ()
    #: The name after the fold of the database.
    key: str = ""


@dataclass(frozen=True)
class MachineState:
    """The state of one machine. ``stopped`` holds the open runs of the agents
    that stopped. It stays in the server: a caller sends only a count of it.

    ``silent_since`` can be the time of an event of another member of a shared
    server. ``own_since`` is the newest sign of the member of the machine, for
    a reader who may not see the others."""

    person: str
    host: str | None
    kind: str | None
    state: str
    source: str | None = None
    silent_since: datetime | None = None
    own_since: datetime | None = None
    last_run_at: datetime | None = None
    marked: bool = False
    stopped: tuple[RunFact, ...] = ()
    key: str = ""

    @property
    def agents(self) -> int:
        """The count of the agents that stopped."""
        return len({run.agent for run in self.stopped})


def _stopped(runs: Iterable[RunFact], silent_since: datetime, now: datetime,
             ) -> tuple[tuple[RunFact, ...], int]:
    """The open runs of the agents with live work at *silent_since*, and the
    count of the agents that are proof of an outage.

    An agent in a declared wait that still runs is no proof: it said that it
    would be quiet. An agent whose run somebody closed after the machine was
    already silent is proof, so a machine stays down while its work moves."""
    newest: dict[str, RunFact] = {}
    open_runs: dict[str, list[RunFact]] = {}
    for run in runs:
        if run.nameless or run.agent_at < silent_since - LIVE_WINDOW:
            continue
        # A real end of work, not a clean-up after the silence.
        if run.status not in _OPEN and (run.ended_at is None
                                        or run.ended_at < silent_since + RUNS_SILENT):
            continue
        held = newest.get(run.agent)
        if held is None or (run.agent_at, run.id) > (held.agent_at, held.id):
            newest[run.agent] = run
        if run.status in _OPEN and run.status != "awaiting":
            open_runs.setdefault(run.agent, []).append(run)
    live: list[RunFact] = []
    proof = 0
    for agent, run in newest.items():
        if run.limited or run.asked or run.status == "awaiting":
            continue
        # The newest run may be one that a clean-up closed. The others count.
        live.extend(open_runs.get(agent, ()))
        if run.waiting_until is None or run.waiting_until <= now:
            proof += 1
    return tuple(live), proof


def decide(facts: MachineFacts, now: datetime) -> MachineState:
    """The state of one machine at *now*. Pure: no database and no clock."""
    def answer(state: str, **more: Any) -> MachineState:
        return MachineState(
            person=facts.person, host=facts.host, kind=facts.kind, state=state, key=facts.key,
            last_run_at=facts.run_at, own_since=_newest(facts.run_at, facts.reported_at), **more)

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
    live, proof = _stopped(facts.runs, last, now)
    # The members of one server share the proof, as they share its signs.
    proof += _stopped(facts.others, last, now)[1] if facts.server else 0
    if live and (by_report or proof >= MIN_SILENT_AGENTS):
        return answer(DOWN, source=source, silent_since=last, stopped=live)
    return answer(RESTING, source=source, silent_since=last)


# ── The read ────────────────────────────────────────────────────────────────

_OPEN_SQL = "(" + ", ".join(f"'{word}'" for word in AGENT_RUN_OPEN_STATUSES) + ")"

#: The last event of a run that is CLOSED, before its close. An agent may
#: release or finish a run of its member from any machine, and that act moves
#: ``last_agent_activity_at``. So a close is no sign of life of the machine of
#: the run. ``CLOSE_MARGIN`` drops the note that comes with a close too.
_BEFORE_CLOSE_SQL = """
           COALESCE((SELECT a.created_at FROM pm_agent_run_activities a
                      WHERE a.run_id = r.id AND a.actor_via IS NOT NULL AND a.type <> 'prompt'
                        AND a.created_at < r.ended_at - make_interval(secs => :margin_s)
                      ORDER BY a.seq DESC LIMIT 1), r.started_at, r.created_at)"""

#: The declared wait of a run. A close clears it, so a CLOSED run reads the wait
#: of its last own event before the close. An agent that said "I wait on CI" is
#: then no proof of an outage, also after somebody closed its run.
_WAIT_SQL = """
       CASE WHEN r.status IN """ + _OPEN_SQL + """ THEN r.waiting_until ELSE (
           SELECT a.created_at + make_interval(
                      mins => CAST(a.content #>> '{waiting,until_minutes}' AS integer))
             FROM pm_agent_run_activities a
            WHERE a.run_id = r.id AND a.actor_via IS NOT NULL AND a.type <> 'prompt'
              AND a.created_at < r.ended_at - make_interval(secs => :margin_s)
            ORDER BY a.seq DESC LIMIT 1) END AS waiting_until"""

#: True for a CLOSED run whose agent still waited for a person at the close: a
#: question of its own with no answer, as ``agent_runs.open_question_sql`` finds
#: it. A thought after the question changes nothing, because the run stays in
#: ``awaiting``. An answer that comes with the close, inside the margin, gave
#: the agent no time to go on, so it does not count as one.
_ASKED_SQL = """
       (r.status NOT IN """ + _OPEN_SQL + """ AND EXISTS (
           SELECT 1 FROM pm_agent_run_activities a
            WHERE a.run_id = r.id AND a.type = 'elicitation' AND a.actor_via IS NOT NULL
              AND a.created_at < r.ended_at - make_interval(secs => :margin_s)
              AND NOT EXISTS (
                  SELECT 1 FROM pm_agent_run_activities p
                   WHERE p.run_id = a.run_id AND p.in_reply_to = a.id
                     AND p.created_at < r.ended_at - make_interval(secs => :margin_s))
              """ + _not_before_reopen_sql("a") + """)) AS asked"""

#: The runs of the bound organization near the newest event of their machine.
#: ``slim`` gives each run its clock, ``machines`` the newest clock of each
#: member and name, and the last step reads the runs of the last hours only.
#: The close of a run is corrected only where it can matter: no open run of the
#: same name is newer, and the machine is not unused yet.
#:
#: ``agent_key`` is the agent of a run: the member with the label, else with the
#: connection and the session. It stays in the server. A close writes the
#: connection of the agent that closed, so the key of a label holds none. A
#: close also clears the session, so a closed run with no label has no agent,
#: and ``nameless`` says so.
#:
#: ``is_server`` is the word of the member's OWN runs, and ``shared_at`` holds
#: the signs of the members whose own machine of that name is a server. So
#: nobody turns the computer of another member into a server.
_RUNS_SQL = """
WITH opened AS (
    SELECT host_key, min(at) AS at
      FROM (SELECT lower(btrim(r.member_email)) AS person, lower(btrim(r.agent_host)) AS host_key,
                   max(COALESCE(r.last_agent_activity_at, r.started_at)) AS at
              FROM pm_agent_runs r
             WHERE r.organization_id = CAST(:org AS uuid) AND r.task_id IS NOT NULL
               AND r.status IN """ + _OPEN_SQL + """ AND btrim(r.agent_host) <> ''
             GROUP BY 1, 2) o
     GROUP BY host_key
), slim AS MATERIALIZED (
    SELECT r.id, lower(btrim(r.member_email)) AS person,
           lower(btrim(r.agent_host)) AS host_key, r.agent_host_kind AS kind,
           CASE WHEN r.status NOT IN """ + _OPEN_SQL + """ AND r.ended_at IS NOT NULL
                 AND COALESCE(r.last_agent_activity_at, r.started_at)
                     > COALESCE(o.at, '-infinity')
                 AND COALESCE(r.last_agent_activity_at, r.started_at)
                     >= CAST(:now AS timestamptz) - make_interval(secs => :unused_s)
                THEN """ + _BEFORE_CLOSE_SQL + """
                ELSE COALESCE(r.last_agent_activity_at, r.started_at) END AS agent_at
      FROM pm_agent_runs r
      LEFT JOIN opened o ON o.host_key = lower(btrim(r.agent_host))
     WHERE r.organization_id = CAST(:org AS uuid)
       AND r.task_id IS NOT NULL
       AND btrim(r.agent_host) <> ''
       AND COALESCE(r.last_agent_activity_at, r.started_at)
           >= CAST(:now AS timestamptz) - make_interval(secs => :forget_s)
), machines AS (
    SELECT person, host_key, max(agent_at) AS run_at,
           COALESCE(bool_or(kind = 'server'), false) AS is_server
      FROM slim GROUP BY person, host_key
), shared AS (
    SELECT host_key, max(run_at) AS shared_at FROM machines WHERE is_server GROUP BY host_key
)
SELECT r.id, m.person, m.host_key, btrim(r.agent_host) AS host, s.kind, r.status,""" + _WAIT_SQL + """,""" + _ASKED_SQL + """,
       r.ended_at, s.agent_at, m.run_at, m.is_server,
       CASE WHEN m.is_server THEN shared.shared_at END AS shared_at,
       concat_ws('|', m.person, COALESCE(
           'l:' || r.agent_label,
           concat_ws('|', 'k:' || CAST(r.connection_id AS text),
                     COALESCE(r.session_key, CAST(r.id AS text))))) AS agent_key,
       (r.status NOT IN """ + _OPEN_SQL + """ AND r.agent_label IS NULL
        AND r.session_key IS NULL) AS nameless,
       """ + stopped_by_limit_sql("r", "s.agent_at") + """ AS limited
  FROM slim s
  JOIN machines m ON m.person = s.person AND m.host_key = s.host_key
  JOIN pm_agent_runs r ON r.id = s.id AND r.organization_id = CAST(:org AS uuid)
                      AND r.task_id IS NOT NULL
  LEFT JOIN shared ON shared.host_key = m.host_key
 WHERE s.agent_at >= m.run_at - make_interval(secs => :live_s)
 ORDER BY m.person, m.host_key, s.agent_at DESC, r.id DESC
"""

_MARKS_SQL = """
SELECT member_email AS person, host_key, not_in_use_at
  FROM agent_machine_marks
 WHERE organization_id = CAST(:org AS uuid)
"""

_NOW_SQL = "SELECT COALESCE(CAST(:now AS timestamptz), now()) AS now"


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
            waiting_until=r.waiting_until, ended_at=r.ended_at, limited=bool(r.limited),
            nameless=bool(r.nameless), asked=bool(r.asked)))
    for r in reports:
        label = agent_oauth.host_shown(r.host_label)
        key = r.host_key if label else ""
        m = slot(r.person, key or f"\x00{r.connection_id}", label if key else None)
        m["reported_at"] = _newest(m["reported_at"], r.reported_at)
        if key and m["server"]:
            shared_report[key] = max(shared_report.get(key, r.reported_at), r.reported_at)
    on_server: dict[str, list[tuple[str, RunFact]]] = {}
    for (person, key), m in by.items():
        if m["server"]:
            on_server.setdefault(key, []).extend((person, run) for run in m["runs"])
    marked = {(m.person, m.host_key): m.not_in_use_at for m in marks}
    return [
        MachineFacts(
            person=person, host=m["host"], kind="server" if m["server"] else m["kind"],
            server=m["server"], run_at=m["run_at"],
            shared_at=_newest(m["shared_at"], shared_report.get(key)),
            reported_at=m["reported_at"], marked_at=marked.get((person, key)),
            runs=tuple(m["runs"]), key=key,
            others=tuple(run for who, run in on_server.get(key, []) if who != person)
            if m["server"] else ())
        for (person, key), m in by.items()
        if m["reported_at"] is not None or m["kinds"] != {"cloud"}
    ]


async def machine_states(db: Any, *, org: str) -> list[MachineState]:
    """The state of each machine of the bound organization *org*. The caller
    checked the flag (:func:`states_on`), and it decides which rows a viewer
    may see. It reads, and it writes nothing."""
    # Not at the top: `box_health` imports this module.
    from gateway.routes.box_health import machine_reports

    # The planner compiles this read for longer than it runs. The setting
    # holds until the end of the transaction, and it changes no result.
    await db.execute(text("SET LOCAL jit = off"))
    now = (await db.execute(text(_NOW_SQL), {"now": _fixed_now})).scalar_one()
    runs = (await db.execute(text(_RUNS_SQL), {
        "org": org, "now": now, "forget_s": int(FORGET_AFTER.total_seconds()),
        "live_s": int(LIVE_WINDOW.total_seconds()),
        "unused_s": int(UNUSED_AFTER.total_seconds()),
        "margin_s": int(CLOSE_MARGIN.total_seconds())})).fetchall()
    reports = await machine_reports(db, org=org, since=now - FORGET_AFTER)
    marks = (await db.execute(text(_MARKS_SQL), {"org": org})).fetchall()
    return [decide(facts, now) for facts in gather(runs, reports, marks)]


async def states_if_on(db: Any, *, org: str) -> list[MachineState] | None:
    """:func:`machine_states`, or ``None`` while the flag does not hold the
    org. A fault of the database gives ``None`` too, in its own savepoint, so
    the read of the caller goes on with no states."""
    if not states_on():
        return None
    try:
        async with db.begin_nested():
            return await machine_states(db, org=org)
    except SQLAlchemyError as exc:
        _log.warning("machine_state.read_failed", error=type(exc).__name__)
        return None


# ── The wire ────────────────────────────────────────────────────────────────

_ORDER = {state: i for i, state in enumerate((DOWN, ACTIVE, RESTING, NOT_IN_USE))}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def state_out(m: MachineState, *, everyone: bool) -> dict[str, Any]:
    """One machine on the wire (:data:`MACHINE_STATE_KEYS`). Without
    *everyone* (``data:org:read``) the times are the member's own signs only,
    so the event of a colleague on a shared server does not leave."""
    since = None
    if m.silent_since is not None:
        since = m.silent_since if everyone else m.own_since
    return _wire(m, since, m.agents, m.last_run_at)


def write_out(m: MachineState, *, may_read: bool) -> dict[str, Any]:
    """The answer of ``POST /agent-machines/in-use``. Without *may_read*, the
    caller may change the machine and may not read it: the answer then holds no
    time, no count and no source."""
    row = state_out(m, everyone=may_read)
    hidden = {"source": None, "down_since": None, "silent_since": None, "agents": 0,
              "last_run_at": None}
    return row if may_read else {**row, **hidden}


def _wire(m: MachineState, since: datetime | None, agents: int,
          last_run_at: datetime | None) -> dict[str, Any]:
    return {
        "person": m.person, "host": m.host, "host_kind": m.kind, "state": m.state,
        "source": m.source,
        "down_since": _iso(since) if m.state == DOWN else None,
        "silent_since": _iso(since),
        "agents": agents if m.state == DOWN else 0,
        "last_run_at": _iso(last_run_at), "marked": m.marked,
    }


def _sorted(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Down first, then active, resting and not in use, each by its name."""
    rows.sort(key=lambda r: (_ORDER[r["state"]], str(r["host"] or "").lower(), r["person"]))
    return rows[:STATES_MAX]


def list_rows(states: Sequence[MachineState], *, member: str, everyone: bool,
              ) -> list[dict[str, Any]]:
    """The rows of ``GET /agent-machines``: the machines of *member*, or each
    one for a holder of ``data:org:read`` (*everyone*, the SW-77b rule)."""
    return _sorted([state_out(m, everyone=everyone) for m in states
                    if everyone or (member and m.person == member)])


def stopped_runs(states: Sequence[MachineState]) -> list[str]:
    """The open runs of the machines that are down, for the ``seen`` check."""
    return sorted({run.id for m in states if m.state == DOWN for run in m.stopped})


def map_rows(states: Sequence[MachineState], *, seen: Collection[str],
             nodes: Collection[tuple[str, str]], everyone: bool) -> list[dict[str, Any]]:
    """The rows of one map answer.

    *seen* holds the stopped runs that the viewer may see in the scope of the
    map, and *nodes* the member and the machine of each listed session. A
    machine that is down shows only with one such run, and it counts those
    agents only. So a project map shows no outage of a machine that did not
    work on it. Any other state shows only for a machine of a listed session.

    The map sends no ``last_run_at``, and a time only for a machine that is
    down. Without *everyone* (the admin level), that time is the newest event
    of the stopped runs that the viewer sees, never a private one (D12)."""
    wanted = {(person, host_key(host)) for person, host in nodes}
    rows = []
    for m in states:
        if m.state == DOWN:
            mine = [run for run in m.stopped if run.id in seen]
            if mine:
                since = m.silent_since if everyone else max(run.agent_at for run in mine)
                rows.append(_wire(m, since, len({run.agent for run in mine}), None))
        elif m.host is not None and (m.person, host_key(m.host)) in wanted:
            rows.append(_wire(m, None, 0, None))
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
    # PostgreSQL holds no NUL, so no machine has such a name.
    if "\x00" in host:
        return None
    # The database folds the name, as it does for the runs and the reports.
    key = (await db.execute(text("SELECT lower(btrim(CAST(:h AS text)))"), {"h": host})).scalar_one()

    async def find() -> MachineState | None:
        for m in await machine_states(db, org=org):
            if m.host is not None and m.person == person and m.key == key:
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
    "state_out",
    "states_if_on",
    "states_on",
    "stopped_runs",
]
