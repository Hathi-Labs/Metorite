"""The capacity advisor: at most ONE suggestion for a project (SF-12, task 4321).

Spec: ``project-docs/specs/software_factory.md`` §6.2 (D237.5).

The module is pure, as ``planning.py`` is. It does no I/O, reads no clock,
calls no model and writes nothing. The caller fetches each source and passes
plain data. The advisor only suggests. It never starts, stops or assigns
anything (D-PC-13).

Rules, and why:

* **The first rule that fires wins.** The order is the order of §6.2.
* **``None`` means "no source".** The rule of that source never fires. An
  empty tuple means that the source exists and holds 0, so the floor stops it.
* **Every count has a floor of ``FLOOR_ITEMS``.** Less data than that is noise.
* **AMR-15 owns the constraint rule.** This module reads its result as
  ``CapacityScope.constraint`` and keeps no constraint rule of its own.
* **The function names no candidate person and decides no visibility.** The
  caller passes only the rows that the viewer can see.

``acb_auth`` imports ``acb_common``, so this module cannot import the box
states of ``acb_auth.agent_oauth``. It copies them as literals, and
``tests/unit/test_capacity_advice.py`` proves that the copies are equal.

**Room for N (MCAP-4, task 4491).** :func:`machine_room` gives the room of
ONE machine: N more agents, and the limit that binds
(``agent_coordination.md`` §3.12.19, "MCAP-4: room for N"). The read
``GET /agent-machines`` calls it once for each row, on the server. No client
copies the formula. N is the smallest of these limits:

* **RAM.** ``floor((free - reserve) / LANE_MB)``. ``free`` is
  ``mem_free_min_15m_mb``, else ``mem_free_mb``. The reserve is the larger of
  :data:`RESERVE_MIN_MB` and :data:`RESERVE_SHARE` of ``mem_total_mb``.
* **CPU.** ``floor((cpu_count * CPU_HEADROOM - busy) / CORES_PER_LANE)``.
  ``busy`` is ``load_1m``. A Windows box sends no ``load_1m``, so ``busy``
  is then ``cpu_pct / 100 * cpu_count``.
* **Disk.** 0 when ``disk_busy_pct`` is :data:`DISK_BUSY_PCT_MAX` or more.
* **Quota.** 0 when ``quota_state`` is ``near_limit`` or ``limited``.
* **Offline.** 0, with no other limit, because the values are unknown.

A limit with a null input does not count. With no input, N is ``None`` and
the limit is ``not_reported``. N is never below 0. On a tie, the first
limit in the order above wins. :data:`LANE_MB` and :data:`CORES_PER_LANE`
are ESTIMATES. A later measure replaces them.

Rule 4 names the idle machine with the largest N. A machine with no N
comes after each machine with an N. The rule of "idle" does not change.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from acb_common.brand import product_name

#: The least number of items for any rule to fire (§6.2).
FLOOR_ITEMS = 5

#: Rule 1: the station that must be the constraint. ``verify`` does not count.
REVIEW_STATION = "review"

#: Rule 3: one member must hold MORE than this share of the named waits.
APPROVAL_SHARE_MAX = 0.5

#: Rule 5: a first-pass rate below this share fires.
FIRST_PASS_RATE_MIN = 0.5

#: The copies of ``acb_auth.agent_oauth.BOX_*_STATES`` (SW-77a).
BOX_SIGN_IN_STATES: tuple[str, ...] = ("signed_in", "signed_out", "unknown")
BOX_ACCOUNT_STATES: tuple[str, ...] = ("ok", "rate_limited", "unknown")
BOX_QUOTA_STATES: tuple[str, ...] = ("ok", "near_limit", "limited", "unknown")

#: MCAP-4. The RAM of one lane that builds and runs unit tests, in MB. An
#: ESTIMATE (``docs/dev_capacity.md`` §3). A later measure replaces it.
LANE_MB = 2048

#: MCAP-4. The cores of one lane. An ESTIMATE. A later measure replaces it.
CORES_PER_LANE = 1

#: MCAP-4. The smallest RAM that a machine keeps free for itself, in MB.
RESERVE_MIN_MB = 2048

#: MCAP-4. The share of the total RAM that a machine keeps free, when it is
#: more than :data:`RESERVE_MIN_MB`.
RESERVE_SHARE = 0.1

#: MCAP-4. The share of the cores that lanes may use.
CPU_HEADROOM = 0.8

#: MCAP-4. A disk this busy, in percent, gives room for 0.
DISK_BUSY_PCT_MAX = 80

#: MCAP-4. The quota states that give room for 0 ("near" and "out").
ROOM_QUOTA_STATES: tuple[str, ...] = ("near_limit", "limited")

#: MCAP-4. The words of ``room_limit``, in the order that breaks a tie.
ROOM_LIMITS: tuple[str, ...] = ("ram", "cpu", "disk", "quota", "offline", "not_reported")

Verdict = Literal["approve", "changes", "block"]
AdviceKind = Literal[
    "add_reviewer", "quota_blocked", "route_approvals", "start_lane", "improve_briefs"
]
SubjectKind = Literal["project", "machine", "person"]


@dataclass(frozen=True)
class StationConstraint:
    """The result of the AMR-15 constraint rule: one station and its queue."""

    station: str
    waiting: int


@dataclass(frozen=True)
class Machine:
    """One machine record of SW-77b."""

    connection_id: str
    label: str
    offline: bool
    sign_in_state: str
    account_state: str
    quota_state: str
    sessions: int
    # MCAP-4. The capacity of the record (MCAP-1). ``None`` is "not sent".
    mem_free_mb: int | None = None
    mem_free_min_15m_mb: int | None = None
    mem_total_mb: int | None = None
    cpu_count: int | None = None
    load_1m: float | None = None
    cpu_pct: float | None = None
    disk_busy_pct: float | None = None


@dataclass(frozen=True)
class MachineRoom:
    """MCAP-4. Room for N more agents on one machine, and the limit that
    binds. ``room_for`` is ``None`` only with ``not_reported``."""

    room_for: int | None
    room_limit: str


@dataclass(frozen=True)
class PersonWaits:
    """The open waits that name one member (SW-117)."""

    member: str
    open_waits: int


@dataclass(frozen=True)
class FirstReview:
    """The round-1 verdict of one PR (SF-10)."""

    pr_ref: str
    verdict: Verdict


@dataclass(frozen=True)
class CapacityScope:
    """The sources of one project. Each source is optional."""

    project_id: str
    project_name: str
    constraint: StationConstraint | None = None
    machines: tuple[Machine, ...] | None = None
    ready_count: int | None = None
    person_waits: tuple[PersonWaits, ...] | None = None
    first_reviews: tuple[FirstReview, ...] | None = None


@dataclass(frozen=True)
class CapacityAdvice:
    """One suggestion, with its reason and its numbers."""

    rule: int
    kind: AdviceKind
    subject_kind: SubjectKind
    subject: str
    subject_label: str
    reason: str
    action: str
    numbers: Mapping[str, int | float]


def _ram_room(m: Machine) -> int | None:
    free = m.mem_free_min_15m_mb if m.mem_free_min_15m_mb is not None else m.mem_free_mb
    if free is None:
        return None
    total = m.mem_total_mb or 0
    reserve = max(RESERVE_MIN_MB, RESERVE_SHARE * total)
    return math.floor((free - reserve) / LANE_MB)


def _cpu_room(m: Machine) -> int | None:
    if m.cpu_count is None:
        return None
    if m.load_1m is not None:
        busy = m.load_1m
    elif m.cpu_pct is not None:
        busy = m.cpu_pct / 100 * m.cpu_count
    else:
        return None
    return math.floor((m.cpu_count * CPU_HEADROOM - busy) / CORES_PER_LANE)


def machine_room(m: Machine) -> MachineRoom:
    """MCAP-4. Room for N more agents on *m*, and the limit that binds.

    Pure. The read of the machine record calls it once for each row."""
    if m.offline:
        return MachineRoom(0, "offline")
    limits: list[tuple[int, str]] = []
    ram = _ram_room(m)
    if ram is not None:
        limits.append((ram, "ram"))
    cpu = _cpu_room(m)
    if cpu is not None:
        limits.append((cpu, "cpu"))
    if m.disk_busy_pct is not None and m.disk_busy_pct >= DISK_BUSY_PCT_MAX:
        limits.append((0, "disk"))
    if m.quota_state in ROOM_QUOTA_STATES:
        limits.append((0, "quota"))
    if not limits:
        return MachineRoom(None, "not_reported")
    # min() keeps the first of equal values, so the order above breaks a tie.
    n, limit = min(limits, key=lambda pair: pair[0])
    return MachineRoom(max(0, n), limit)


#: MCAP-4. The session count of a record that sent none (see :func:`machine_of`).
_UNKNOWN_SESSIONS = -1


def _opt_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _opt_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def machine_of(record: Mapping[str, Any]) -> Machine:
    """MCAP-4. A :class:`Machine` from one row of the machine read. A value
    out of its type reads ``None``, or the word ``unknown`` for a state."""
    label = record.get("host_label")
    sessions = _opt_int(record.get("sessions"))
    return Machine(
        connection_id=str(record.get("connection_id") or ""),
        label=label if isinstance(label, str) else str(record.get("connection_id") or ""),
        offline=record.get("offline") is True,
        sign_in_state=str(record.get("sign_in_state") or "unknown"),
        account_state=str(record.get("account_state") or "unknown"),
        quota_state=str(record.get("quota_state") or "unknown"),
        # An unknown count is never 0, so rule 4 never reads it as idle.
        sessions=_UNKNOWN_SESSIONS if sessions is None else sessions,
        mem_free_mb=_opt_int(record.get("mem_free_mb")),
        mem_free_min_15m_mb=_opt_int(record.get("mem_free_min_15m_mb")),
        mem_total_mb=_opt_int(record.get("mem_total_mb")),
        cpu_count=_opt_int(record.get("cpu_count")),
        load_1m=_opt_number(record.get("load_1m")),
        cpu_pct=_opt_number(record.get("cpu_pct")),
        disk_busy_pct=_opt_number(record.get("disk_busy_pct")),
    )


def _quota_blocked(m: Machine) -> bool:
    return not m.offline and (m.quota_state == "limited" or m.account_state == "rate_limited")


def _idle(m: Machine) -> bool:
    return (
        not m.offline
        and m.sign_in_state == "signed_in"
        and m.quota_state == "ok"
        and m.account_state != "rate_limited"
        and m.sessions == 0
    )


def ready_count_matters(machines: Iterable[Machine]) -> bool:
    """MCAP-4b. True when the ready count can fire a rule for *machines*: one
    machine is blocked by quota (rule 2) or idle (rule 4). Otherwise a caller
    need not compute the ready count, because no rule reads it."""
    return any(_quota_blocked(m) or _idle(m) for m in machines)


def _rule1(scope: CapacityScope) -> CapacityAdvice | None:
    c = scope.constraint
    if c is None or c.station != REVIEW_STATION or c.waiting < FLOOR_ITEMS:
        return None
    return CapacityAdvice(
        rule=1,
        kind="add_reviewer",
        subject_kind="project",
        subject=scope.project_id,
        subject_label=scope.project_name,
        reason=f"Review is the constraint of {scope.project_name}, with {c.waiting} items in its queue.",
        action="Add a reviewer lane, or name a second person who can review this project.",
        numbers={"waiting": c.waiting},
    )


def _rule2(scope: CapacityScope) -> CapacityAdvice | None:
    if scope.machines is None or scope.ready_count is None or scope.ready_count < FLOOR_ITEMS:
        return None
    blocked = sorted(
        (m for m in scope.machines if _quota_blocked(m)), key=lambda m: (m.label, m.connection_id)
    )
    if not blocked:
        return None
    m = blocked[0]
    return CapacityAdvice(
        rule=2,
        kind="quota_blocked",
        subject_kind="machine",
        subject=m.connection_id,
        subject_label=m.label,
        reason=f"The quota blocks the lane on {m.label}, and {scope.ready_count} ready tasks wait.",
        action="Add a machine on another account, or move the lane.",
        numbers={"ready": scope.ready_count},
    )


def _rule3(scope: CapacityScope) -> CapacityAdvice | None:
    if scope.person_waits is None:
        return None
    named = [w for w in scope.person_waits if w.member and w.open_waits > 0]
    total = sum(w.open_waits for w in named)
    if total < FLOOR_ITEMS:
        return None
    top = max(named, key=lambda w: (w.open_waits, w.member))
    share = top.open_waits / total
    if share <= APPROVAL_SHARE_MAX:
        return None
    return CapacityAdvice(
        rule=3,
        kind="route_approvals",
        subject_kind="person",
        subject=top.member,
        subject_label=top.member,
        reason=f"One person holds {top.open_waits} of the {total} open approvals of this project.",
        action="Route the approvals for this project to a second person.",
        numbers={"held": top.open_waits, "total": total, "share": share},
    )


def _room_order(m: Machine) -> tuple[bool, int, str, str]:
    """MCAP-4. The order of rule 4: the largest N, then the label, then the id."""
    n = machine_room(m).room_for
    return (n is None, -(n or 0), m.label, m.connection_id)


def _rule4(scope: CapacityScope) -> CapacityAdvice | None:
    if scope.machines is None or scope.ready_count is None or scope.ready_count < FLOOR_ITEMS:
        return None
    # MCAP-4: the largest N first. A machine with no N comes last.
    idle = sorted((m for m in scope.machines if _idle(m)), key=_room_order)
    if not idle:
        return None
    m = idle[0]
    numbers: dict[str, int | float] = {"ready": scope.ready_count, "sessions": m.sessions}
    room = machine_room(m).room_for
    if room is not None:
        numbers["room_for"] = room
    return CapacityAdvice(
        rule=4,
        kind="start_lane",
        subject_kind="machine",
        subject=m.connection_id,
        subject_label=m.label,
        reason=f"{scope.ready_count} ready tasks wait, and the machine {m.label} is idle.",
        action=(f"Start a lane on {m.label} from the member's harness, because "
                f"{product_name()} does not start it."),
        numbers=numbers,
    )


def _rule5(scope: CapacityScope) -> CapacityAdvice | None:
    if scope.first_reviews is None:
        return None
    reviewed = len({r.pr_ref for r in scope.first_reviews})
    if reviewed < FLOOR_ITEMS:
        return None
    approved = len({r.pr_ref for r in scope.first_reviews if r.verdict == "approve"})
    rate = approved / reviewed
    if rate >= FIRST_PASS_RATE_MIN:
        return None
    return CapacityAdvice(
        rule=5,
        kind="improve_briefs",
        subject_kind="project",
        subject=scope.project_id,
        subject_label=scope.project_name,
        reason=f"Only {approved} of {reviewed} pull requests passed the first review.",
        action="Improve the briefs before you add agents.",
        numbers={"reviewed": reviewed, "approved_first": approved, "rate": rate},
    )


#: The rules in the order of §6.2. The first rule that fires wins.
RULES = (_rule1, _rule2, _rule3, _rule4, _rule5)


def advise_capacity(scope: CapacityScope) -> CapacityAdvice | None:
    """Return the advice of the first rule that fires, or ``None``."""
    for rule in RULES:
        advice = rule(scope)
        if advice is not None:
            return advice
    return None
