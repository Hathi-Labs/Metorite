"""The ticket of the gateway door: which acts need one, and what it binds.

Spec: ``project-docs/specs/operator_signin_and_record.md`` §4.3 (OPC-ID-6,
task 6975). **Policy only. No SQL.** The rows are in
:mod:`customer_console.store`, and the three routes are in ``main.py``.

Each act at the gateway door can name its person. So the Console makes a ticket
for a named session, and the box redeems it one time. A box never sends a name.
"""
from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from customer_console.operator_roles import ADMIN, EDITOR, rank

__all__ = ["ACTS", "TTL", "Act", "TicketInvalid", "act_for", "bound", "refusal"]

#: How long a ticket opens its act. The console app uses it at once.
TTL = timedelta(minutes=5)


@dataclass(frozen=True)
class Act:
    """What one act of the door demands, and what kind of thing it changes."""

    min_role: str
    target_kind: str = "org"
    #: True when the act also needs an elevation window, on a box that asks
    #: for windows (``operator_elevation.elevation_required``).
    elevated: bool = False


#: The writes of the door: ``OPERATOR_ACTS`` of ``gateway/routes/operator.py``
#: without its three reads. ``test_operator_ticket.py`` compares the two lists.
#: Each role is the role of the Console route that belongs to the same act.
ACTS: Mapping[str, Act] = {
    "purge": Act(ADMIN, elevated=True),
    "rename": Act(EDITOR),
    "form_close": Act(ADMIN, target_kind="form"),
    "member_add": Act(EDITOR, target_kind="member"),
    "member_remove": Act(EDITOR, target_kind="member"),
    "member_make_owner": Act(EDITOR, target_kind="member"),
    "organization_provision": Act(EDITOR),
}

#: ``member_remove`` deletes the data of a person in this mode, so it needs what
#: the purge of a company needs.
_REMOVE_AND_PURGE = Act(ADMIN, target_kind="member", elevated=True)

#: The acts whose value must say something: the new name, the reason, the mode.
_NEEDS_VALUE = frozenset({"rename", "form_close", "member_remove"})
#: The acts that have no value. A value there is an error of the caller.
_NO_VALUE = frozenset({"purge", "member_make_owner", "organization_provision"})


class TicketInvalid(Exception):
    """The ask names no act that a ticket can bind. Callers answer **422**."""


def bound(act: str, target: str, value: str) -> tuple[str, str]:
    """The target and the value as the ticket holds them.

    The ask and the redeem both call it, so one spelling of an address or of a
    form id cannot differ between them. The value stays exact.

    Raises :class:`TicketInvalid`.
    """
    rule = ACTS.get(act)
    if rule is None:
        raise TicketInvalid(f"unknown act {act!r}")
    if "\x00" in target or "\x00" in value:
        raise TicketInvalid("a NUL character is not text")
    target = target.strip()
    if rule.target_kind == "member":
        target = target.lower()
        if "@" not in target:
            raise TicketInvalid("this act needs the address of a member")
    elif rule.target_kind == "form":
        try:
            target = str(uuid.UUID(target))
        except ValueError:
            raise TicketInvalid("this act needs the id of a form") from None
    elif target:
        raise TicketInvalid("this act is on the customer itself, so it takes no target")
    if act in _NEEDS_VALUE and not value.strip():
        raise TicketInvalid("this act needs a value")
    if act in _NO_VALUE and value:
        raise TicketInvalid("this act takes no value")
    if act == "member_remove" and value not in ("remove", "purge"):
        raise TicketInvalid("the mode is 'remove' or 'purge'")
    return target, value


def act_for(act: str, value: str) -> Act:
    """The rule of *act*. The mode of a removal can raise it."""
    if act == "member_remove" and value != "remove":
        return _REMOVE_AND_PURGE
    return ACTS[act]


def refusal(
    ticket: Mapping[str, Any],
    *,
    organization_id: str | None,
    act: str,
    target: str,
    value: str,
    now: datetime,
) -> str | None:
    """Why this ticket does not open this request, or ``None``.

    The word goes to the box and to its log. The caller proved the secret of
    the ticket first, so the word tells nothing to a person who guesses.
    """
    if ticket["redeemed_at"] is not None:
        return "used"
    # The app closed it: it gave up on this box, or the act failed. A box that
    # comes late must not do an act that the record calls failed.
    if ticket["closed_at"] is not None:
        return "closed"
    if ticket["expires_at"] <= now:
        return "expired"
    if ticket["act"] != act:
        return "other_act"
    if organization_id is None or str(ticket["organization_id"]) != organization_id:
        return "other_customer"
    if ticket["target"] != target:
        return "other_target"
    if ticket["value"] != value:
        return "other_value"
    if ticket["kind"] == "breakglass":
        return None
    # 🔴 Read again now, and not from the ask: an admin can switch a person off,
    # or take a role away, in the five minutes between.
    if ticket["operator_status"] != "active":
        return "operator_not_active"
    # A reset or a reactivation took each way in from the person after the ask.
    started = ticket["operator_setup_opened_at"]
    if started is not None and ticket["created_at"] < started:
        return "before_reset"
    if rank(ticket["operator_role"]) < rank(act_for(act, value).min_role):
        return "role"
    return None
