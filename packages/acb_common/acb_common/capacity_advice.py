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
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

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


def _rule4(scope: CapacityScope) -> CapacityAdvice | None:
    if scope.machines is None or scope.ready_count is None or scope.ready_count < FLOOR_ITEMS:
        return None
    idle = sorted((m for m in scope.machines if _idle(m)), key=lambda m: (m.label, m.connection_id))
    if not idle:
        return None
    m = idle[0]
    return CapacityAdvice(
        rule=4,
        kind="start_lane",
        subject_kind="machine",
        subject=m.connection_id,
        subject_label=m.label,
        reason=f"{scope.ready_count} ready tasks wait, and the machine {m.label} is idle.",
        action=(f"Start a lane on {m.label} from the member's harness, because "
                f"{product_name()} does not start it."),
        numbers={"ready": scope.ready_count, "sessions": m.sessions},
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
