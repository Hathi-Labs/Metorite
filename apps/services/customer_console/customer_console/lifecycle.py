"""The organization lifecycle — one state machine, read by every surface.

Spec: ``customer_console.md`` §4.1d · ``saas_operations_doctrine.md`` §2.1
· CP-2a.

    trial → active → past_due (grace: warnings, still working)
                   → suspended (login works · features locked · DATA RETAINED)
                   → cancelled (export window) → deleted

**Why this is a module and not an `if` in three places.** "Can this customer
sign in / use AI / add a seat" gets asked by the sign-in path, the Router, the
seat writer and the console. Four answers drift, and the one that drifts
permissively is the one that gives away product or money. So the state machine
is here, as data, and every surface reads it.

The distinction that matters most, and the one people get wrong:

    **`suspended` keeps LOGIN working while locking FEATURES.**

A suspended customer who cannot log in cannot pay you — they cannot see the
invoice, cannot update a card, cannot export. Locking them out converts a
recoverable billing problem into a churned account and a support ticket. The
same reasoning keeps sign-in open through `cancelled`: that is the export
window, and the export is the whole point of having one.

**Never delete customer data on non-payment without an export window.** It is a
trust matter, a DPDP matter, and the difference between a churned customer who
might come back and one who tells people not to buy from you.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "STATES",
    "OrgCapabilities",
    "TransitionRefused",
    "can_transition",
    "capabilities_of",
    "drop_unaccepted",
]


class TransitionRefused(Exception):
    """The requested lifecycle move is not on the graph."""


@dataclass(frozen=True)
class OrgCapabilities:
    """What an organization in a given state may do."""

    state: str
    #: Reach the product at all. TRUE for `suspended` — see the module note.
    can_sign_in: bool
    #: Spend AI credits. The first thing to go, because it is the thing that
    #: costs us money in real time.
    can_use_ai: bool
    #: Add seats or change entitlements.
    can_write_seats: bool
    #: Customer data still exists and is exportable.
    data_retained: bool
    #: Create an order, read your own orders, redeem a discount code (CP-9
    #: §9.3(5)). **True for every state except `deleted`**, and that breadth is
    #: the whole point: `can_use_ai` is the WRONG gate for paying, because it is
    #: false for exactly the `suspended` and `cancelled` customers who most need
    #: to pay — the same argument this module's own note makes about login.
    #:
    #: What it does NOT buy: capture never transitions `organization.status`
    #: (CP-9 done-when 16). A suspended org that pays is still suspended, and
    #: reinstatement stays an operator act through `POST /orgs/lifecycle` —
    #: letting an unattended webhook drive a state machine whose whole value is
    #: that a human is on every edge is how a replayed capture reinstates an
    #: account nobody decided to reinstate.
    #:
    #: ⚠️ **APPENDED LAST, and the next field must be too.** `STATES` below is
    #: built with KEYWORDS for this reason: when it was positional, a field
    #: inserted anywhere but last silently re-mapped every row's booleans —
    #: `suspended` would have become AI-enabled while every existing test kept
    #: passing. Keywords make that class of edit impossible rather than
    #: discouraged (CP-9 §9.3(5), repair-round nit 3). No default, for the same
    #: reason: a state row that forgets this field must fail to construct, not
    #: quietly inherit the permissive answer.
    can_pay: bool
    #: A deployment may BUILD this organization's workspace — the tenant row,
    #: its roles and its owner — when it has none yet (2026-09-15, the inbound
    #: Console bootstrap).
    #:
    #: ⚠️ **It is a synonym for no field above, and each near-miss is a real
    #: bug.** `can_write_seats` is False for `suspended`, and gating on it
    #: strands exactly the customer who most needs to get back in: `can_pay` is
    #: True for them, but the checkout lives INSIDE the tenant app, so a
    #: suspended customer with no workspace cannot reach the page that would
    #: un-suspend them. `can_sign_in` and `can_pay` are both True for
    #: `cancelled`, and gating on either hands a departed customer a brand-new
    #: EMPTY workspace with an active owner — there is nothing to export from an
    #: organization that never existed, and export is the only reason
    #: `cancelled` keeps its door open at all.
    #:
    #: So: TRUE while the customer is still served (`trial`, `active`,
    #: `past_due`, `suspended`), FALSE once they have left (`cancelled`,
    #: `deleted`).
    #:
    #: ⚠️ **APPENDED LAST, and the next field must be too** — `can_pay`'s note
    #: above carries the argument and it applies unchanged. No default, for the
    #: same reason.
    can_be_provisioned: bool


#: The states, and what each permits. Ordered as the lifecycle runs.
#:
#: **Keyword construction, deliberately** — see `OrgCapabilities.can_pay`. The
#: six rows below were positional until CP-9 added a fifth boolean; the cost of
#: getting that wrong is silent and permissive, which is the worst pair.
STATES: dict[str, OrgCapabilities] = {
    "trial": OrgCapabilities(
        state="trial", can_sign_in=True, can_use_ai=True,
        can_write_seats=True, data_retained=True, can_pay=True,
        can_be_provisioned=True,
    ),
    "active": OrgCapabilities(
        state="active", can_sign_in=True, can_use_ai=True,
        can_write_seats=True, data_retained=True, can_pay=True,
        can_be_provisioned=True,
    ),
    # Grace. Everything still works — a customer cut off at the first missed
    # payment does not pay, they churn. Warnings are the product surface here,
    # not restrictions.
    "past_due": OrgCapabilities(
        state="past_due", can_sign_in=True, can_use_ai=True,
        can_write_seats=True, data_retained=True, can_pay=True,
        can_be_provisioned=True,
    ),
    # Features locked, door open, data kept — and the checkout OPEN, which is
    # the state this whole distinction exists for.
    "suspended": OrgCapabilities(
        state="suspended", can_sign_in=True, can_use_ai=False,
        can_write_seats=False, data_retained=True, can_pay=True,
        can_be_provisioned=True,
    ),
    # The export window. Sign-in deliberately still works, or the export the
    # window exists for is impossible.
    "cancelled": OrgCapabilities(
        state="cancelled", can_sign_in=True, can_use_ai=False,
        can_write_seats=False, data_retained=True, can_pay=True,
        can_be_provisioned=False,
    ),
    # Terminal. Reached only from `cancelled`, i.e. only after a window.
    "deleted": OrgCapabilities(
        state="deleted", can_sign_in=False, can_use_ai=False,
        can_write_seats=False, data_retained=False, can_pay=False,
        can_be_provisioned=False,
    ),
}

#: The transition graph. Anything not listed is refused — a state machine with
#: an "or whatever the caller asked for" branch is not a state machine.
#:
#: Note what is deliberately absent: **nothing reaches `deleted` except
#: `cancelled`.** There is no path from `suspended` or `past_due` straight to
#: deletion, so no sequence of operator actions can destroy a customer's data
#: without passing through the export window first. That is the rule enforced
#: by construction rather than by remembering.
_TRANSITIONS: dict[str, frozenset[str]] = {
    "trial": frozenset({"active", "cancelled", "suspended"}),
    "active": frozenset({"past_due", "suspended", "cancelled"}),
    "past_due": frozenset({"active", "suspended", "cancelled"}),
    # Recoverable: a suspended customer who pays comes straight back.
    "suspended": frozenset({"active", "cancelled"}),
    # Reinstatement from cancelled is deliberate and allowed — a customer who
    # changes their mind inside the window should not need a new organization.
    "cancelled": frozenset({"active", "deleted"}),
    "deleted": frozenset(),
}


def capabilities_of(state: str) -> OrgCapabilities:
    """What this state permits. Unknown states fail CLOSED.

    An unrecognised value in the column — a hand-edit, a future state added to
    the schema but not here — must not read as "allowed". It reads as
    `deleted`: nothing permitted, loudly wrong, visibly broken.
    """
    return STATES.get(state, STATES["deleted"])


def can_transition(current: str, target: str) -> bool:
    return target in _TRANSITIONS.get(current, frozenset())


def assert_transition(current: str, target: str) -> None:
    """Raise :class:`TransitionRefused` unless the move is on the graph."""
    if not can_transition(current, target):
        raise TransitionRefused(
            f"{current!r} → {target!r} is not a permitted transition"
            + ("; deletion is reachable only from 'cancelled', after the export "
               "window" if target == "deleted" else "")
        )


def drop_unaccepted(
    orgs: list[dict[str, Any]], *, works_in: str | None = None
) -> list[dict[str, Any]]:
    """*orgs* without each invitation that the person never accepted (task 7052).

    An invitation is no membership until the person accepts it.

    Two rows go, and each one only beside a better row in an organization that
    can sign in:

    * An invitation that ENDED: ``removed`` or ``suspended`` with no
      ``joined_at``, which the first sign-in stamps. It goes beside a row that
      is ``active`` or ``invited``.
    * An ``invited`` row. It goes beside an ``active`` row only.

    *works_in* is the slug that the box sent for the person (task 7079). When it
    names an ``active`` or ``invited`` row that stays, each ``removed`` row goes too, also
    when the person joined there. 🔴 It chooses nothing: two better rows stay
    two. A ``suspended`` row of a joined person stays, because a pause is no end.

    🔴 **It never picks between two organizations that the person works in**, and
    never between two open invitations. Those still reach the 409. With no
    better row, nothing changes, so an invitee still resolves the organization
    that invited them.
    """
    better = {
        o["membership_status"] for o in orgs if capabilities_of(str(o["status"])).can_sign_in
    }

    named = (works_in or "").strip().lower()
    # The named row must STAY. A named invitation beside an `active` row goes, so
    # it confirms nothing.
    live = {"active"} if "active" in better else {"invited"}
    confirmed = bool(named) and any(
        str(o["slug"]).lower() == named
        and o["membership_status"] in live
        and capabilities_of(str(o["status"])).can_sign_in
        for o in orgs
    )

    def stays(o: dict[str, Any]) -> bool:
        if o["membership_status"] == "invited":
            return "active" not in better
        ended = o["joined_at"] is None or (confirmed and o["membership_status"] == "removed")
        if o["membership_status"] in ("removed", "suspended") and ended:
            return not better & {"active", "invited"}
        return True

    return [o for o in orgs if stays(o)]
