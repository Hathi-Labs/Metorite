"""Projects · one notice for each outage of a machine (MCAP-6c, task 7143).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.19, MCAP-6.

The person whose agents stopped gets ONE bell when their machine goes down, and
ONE more when it is back. No mail and no push: the kind is ``nudge``, which
``reach/interrupt_push.py`` never sends to a phone.

:func:`tell` is a step of the run sweep (``agent_run_sweep.run_org``, step 7).
The state comes from ``machine_state.machine_states``, the ONE function that
gives it. This module adds the memory only, a row of
``agent_machine_outages``, and it is the one writer of that table.

=============  ==============================================================
State          What happens to the outage of the machine
=============  ==============================================================
``down``       It opens, and the person gets the notice. An open one stays.
``active``     It ends, and the person gets the second notice.
``resting``    Nothing. Somebody released the runs, and the machine is still
               silent. So the person still hears when it is back.
``not_in_use`` It ends with no notice. Nobody waits for this machine.
=============  ==============================================================

**Who gets it.** Only the member of the machine, about their own agents. On a
shared server each member has an outage of their own. A notice points at a
task that the person can open, so ``notifications.notify`` checks it. When the
person can open none, no notice goes out, and the end is silent too.

**The same silence is the same outage.** A person can set a dead machine aside
and take it back. The outage then opens again with no second notice, because
no sign of life came between.

**A person who left** the organization opens no outage. So the sweep never
writes back the address that a purge took away.

**Two processes, one bell.** The insert returns a row only for the process
that opened the outage, and the update only for the one that ended it.

**Dark** behind ``AGENT_MACHINE_STATE_ORGS``. The caller checks it.

Fence: ``tests/unit/test_machine_outages_r8.py`` (R8, two organizations).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from acb_common import get_logger
from gateway.routes.projects import machine_state
from gateway.routes.projects.notifications import excerpt_of, notify
from sqlalchemy import text

_log = get_logger("gateway.machine_outages")

#: The bell kind. It says one thing once, and it sends no push.
OUTAGE_KIND = "nudge"
#: The most tasks that one notice tries, the newest first.
TASKS_MAX = 10

_KEY_SQL = ("organization_id = CAST(:org AS uuid)"
            " AND member_email = :person AND host_key = :key")

#: Open an outage. No row comes back while the last one is still open, or when
#: the person is no active member. ``told`` stays true for the same silence.
_OPEN_SQL = """
INSERT INTO agent_machine_outages AS o (member_email, host_key, down_since)
SELECT CAST(:person AS text), CAST(:key AS text), CAST(:since AS timestamptz)
 WHERE EXISTS (SELECT 1 FROM app_user u
                WHERE lower(u.email) = CAST(:person AS text) AND u.status = 'active'
                  AND u.organization_id = CAST(:org AS uuid))
ON CONFLICT (organization_id, member_email, host_key)
DO UPDATE SET down_since = EXCLUDED.down_since, ended_at = NULL,
              told = o.told AND o.down_since >= EXCLUDED.down_since
        WHERE o.ended_at IS NOT NULL
RETURNING o.told
"""

_TOLD_SQL = f"UPDATE agent_machine_outages SET told = true WHERE {_KEY_SQL}"

#: End an outage. No row comes back when none is open.
_END_SQL = (f"UPDATE agent_machine_outages SET ended_at = now() WHERE {_KEY_SQL}"
            " AND ended_at IS NULL RETURNING told")

_OPEN_KEYS_SQL = """
SELECT member_email, host_key FROM agent_machine_outages
 WHERE organization_id = CAST(:org AS uuid) AND ended_at IS NULL
"""

#: The tasks of the agents that stopped, the newest work first.
_STOPPED_TASKS_SQL = """
SELECT CAST(r.task_id AS text) AS task_id FROM pm_agent_runs r
 WHERE r.organization_id = CAST(:org AS uuid) AND r.task_id IS NOT NULL
   AND r.id = ANY(CAST(:ids AS uuid[]))
 ORDER BY COALESCE(r.last_agent_activity_at, r.started_at) DESC, r.id LIMIT :n
"""

#: The tasks of the newest runs of one member on one machine.
_MACHINE_TASKS_SQL = """
SELECT CAST(r.task_id AS text) AS task_id FROM pm_agent_runs r
 WHERE r.organization_id = CAST(:org AS uuid) AND r.task_id IS NOT NULL
   AND lower(btrim(r.member_email)) = :person AND lower(btrim(r.agent_host)) = :key
 ORDER BY COALESCE(r.last_agent_activity_at, r.started_at) DESC, r.id LIMIT :n
"""


def down_text(host: str, source: str | None, since: datetime, agents: int) -> str:
    """The words of the first notice. "Seems" when no report confirms it."""
    verb = "seems down" if source == machine_state.SOURCE_RUNS else "is down"
    stopped = "1 agent stopped" if agents == 1 else f"{agents} agents stopped"
    return (f"{host} {verb} since {since.day} {since.strftime('%b %H:%M')} UTC. {stopped}. "
            "Open the Agents map to move the work.")


def back_text(host: str) -> str:
    """The words of the second notice."""
    return f"{host} is back. Check the agents that stopped there."


async def _bell(db: Any, *, person: str, tasks: list[str], words: str, actor: str) -> bool:
    """One bell for *person*, on the first of *tasks* that they can open."""
    for task_id in tasks:
        sent = await notify(db, recipients=[person], kind=OUTAGE_KIND, task_id=task_id,
                            actor_id=actor, excerpt=excerpt_of(words))
        if sent["notified"]:
            return True
    return False


async def _went_down(db: Any, m: machine_state.MachineState, *, org: str, actor: str) -> bool:
    where = {"org": org, "person": m.person, "key": m.key}
    opened = (await db.execute(text(_OPEN_SQL), {**where, "since": m.silent_since})).fetchone()
    if opened is None or opened.told:
        return False
    rows = (await db.execute(text(_STOPPED_TASKS_SQL), {
        "org": org, "ids": [run.id for run in m.stopped], "n": TASKS_MAX})).fetchall()
    # The times are the member's own: a colleague on a shared server stays out (D12).
    told = await _bell(
        db, person=m.person, tasks=[r.task_id for r in rows], actor=actor,
        words=down_text(str(m.host), m.source, m.own_since or m.silent_since, m.agents))
    if told:
        await db.execute(text(_TOLD_SQL), where)
    return told


async def _ended(db: Any, m: machine_state.MachineState, *, org: str, actor: str) -> bool:
    where = {"org": org, "person": m.person, "key": m.key}
    row = (await db.execute(text(_END_SQL), where)).fetchone()
    if row is None or not row.told or m.state != machine_state.ACTIVE:
        return False
    rows = (await db.execute(text(_MACHINE_TASKS_SQL), {**where, "n": TASKS_MAX})).fetchall()
    return await _bell(db, person=m.person, tasks=[r.task_id for r in rows],
                       words=back_text(str(m.host)), actor=actor)


async def tell(db: Any, *, org: str, actor: str) -> tuple[int, int, int]:
    """Send the notices of the bound organization *org*. Returns how many went
    out for a machine that is down and for one that is back, and how many
    machines failed. Each machine has a savepoint of its own."""
    async with db.begin_nested():
        states = await machine_state.machine_states(db, org=org)
    open_now = {(r.member_email, r.host_key) for r in
                (await db.execute(text(_OPEN_KEYS_SQL), {"org": org})).fetchall()}
    down = back = failed = 0
    # A machine that left the list, such as after a rename, ends with no notice.
    for person, key in open_now - {(m.person, m.key) for m in states}:
        await db.execute(text(_END_SQL), {"org": org, "person": person, "key": key})
    for m in states:
        is_open = (m.person, m.key) in open_now
        if m.host is None or m.state == machine_state.RESTING:
            continue
        if is_open == (m.state == machine_state.DOWN):
            continue  # The outage is known, or there is none.
        try:
            async with db.begin_nested():
                if m.state == machine_state.DOWN:
                    down += int(await _went_down(db, m, org=org, actor=actor))
                else:
                    back += int(await _ended(db, m, org=org, actor=actor))
        except Exception as exc:  # one machine must not hide the others
            failed += 1
            _log.warning("machine_outages.machine_failed", error=type(exc).__name__)
    return down, back, failed


__all__ = ["OUTAGE_KIND", "TASKS_MAX", "back_text", "down_text", "tell"]
