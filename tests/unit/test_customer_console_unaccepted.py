"""``lifecycle.drop_unaccepted`` as a table (task 7052). No database.

The doors are in ``test_customer_console_member_write.py`` and
``test_customer_console_aroh_app.py``, on a real Postgres (R8).
"""
from __future__ import annotations

import pytest
from customer_console.lifecycle import drop_unaccepted

JOINED = "2026-12-01T00:00:00+00:00"


def _row(name: str, membership: str, joined: bool, org: str = "active") -> dict:
    return {"slug": name, "status": org, "membership_status": membership,
            "joined_at": JOINED if joined else None}


ACTIVE = ("active", True)
INVITED = ("invited", False)
REINVITED = ("invited", True)  # it joined before, left, and did not come back
WITHDRAWN = ("removed", False)
LEFT = ("removed", True)
PAUSED = ("suspended", True)


@pytest.mark.parametrize(("a", "b", "stay"), [
    (ACTIVE, INVITED, "a"),
    (ACTIVE, REINVITED, "a"),
    (ACTIVE, WITHDRAWN, "a"),
    (ACTIVE, ("suspended", False), "a"),
    (INVITED, WITHDRAWN, "a"),
    # The person joined both, so nobody picks.
    (ACTIVE, ACTIVE, "ab"),
    (ACTIVE, ("active", False), "ab"),
    (ACTIVE, LEFT, "ab"),
    (ACTIVE, PAUSED, "ab"),
    # No better row, so nothing changes.
    (INVITED, INVITED, "ab"),
    (LEFT, INVITED, "ab"),
    (LEFT, WITHDRAWN, "ab"),
    (WITHDRAWN, WITHDRAWN, "ab"),
])
def test_the_rule(a, b, stay):
    rows = [_row("a", *a), _row("b", *b)]
    assert "".join(r["slug"] for r in drop_unaccepted(rows)) == stay
    assert "".join(sorted(r["slug"] for r in drop_unaccepted(rows[::-1]))) == stay


@pytest.mark.parametrize(("a", "b", "stay"), [
    (ACTIVE, LEFT, "a"),
    (INVITED, LEFT, "a"),
    (REINVITED, LEFT, "a"),
    # A pause is no end, and two better rows are still two.
    (ACTIVE, PAUSED, "ab"),
    (INVITED, PAUSED, "ab"),
    (ACTIVE, ACTIVE, "ab"),
    (INVITED, INVITED, "ab"),
    # No better row, so nothing changes.
    (LEFT, LEFT, "ab"),
    (LEFT, WITHDRAWN, "ab"),
    (LEFT, PAUSED, "ab"),
])
def test_the_rule_when_the_box_names_the_better_row(a, b, stay):
    """Task 7079, with the flag on. The box names the row *a*."""
    rows = [_row("a", *a), _row("b", *b)]
    for order in (rows, rows[::-1]):
        got = drop_unaccepted(order, works_in="A ")
        assert "".join(sorted(r["slug"] for r in got)) == stay


def test_a_removed_row_yields_to_no_deleted_org():
    rows = [_row("a", *ACTIVE, "deleted"), _row("b", *LEFT)]
    assert len(drop_unaccepted(rows, works_in="a")) == 2


@pytest.mark.parametrize("named", [None, "", " ", "b", "c", "somewhere-else"])
@pytest.mark.parametrize("a", [ACTIVE, INVITED])
def test_a_removed_row_stays_when_the_box_does_not_confirm(a, named):
    """No name, the name of the old organization, and an unknown name."""
    rows = [_row("a", *a), _row("b", *LEFT)]
    assert len(drop_unaccepted(rows, works_in=named)) == 2


def test_the_name_chooses_nothing_between_two_better_rows():
    rows = [_row("a", *ACTIVE), _row("b", *ACTIVE), _row("c", *LEFT)]
    assert [r["slug"] for r in drop_unaccepted(rows, works_in="a")] == ["a", "b"]


@pytest.mark.parametrize("org", ["trial", "active", "suspended", "cancelled"])
def test_an_org_that_can_sign_in_hides_an_invitation(org):
    assert len(drop_unaccepted([_row("a", *ACTIVE, org), _row("b", *INVITED)])) == 1


@pytest.mark.parametrize("b", [INVITED, WITHDRAWN])
def test_a_deleted_org_hides_nothing(b):
    assert len(drop_unaccepted([_row("a", *ACTIVE, "deleted"), _row("b", *b)])) == 2


@pytest.mark.parametrize("only", [ACTIVE, INVITED, WITHDRAWN, LEFT])
def test_a_single_row_always_stays(only):
    assert len(drop_unaccepted([_row("a", *only)])) == 1
    assert drop_unaccepted([]) == []


@pytest.mark.parametrize("order", [0, 1, 2])
@pytest.mark.parametrize(("named", "stay"), [
    (None, ["a", "c"]), ("a", ["a", "c"]), ("b", ["a", "c"]), ("c", ["c"]),
])
def test_a_name_that_does_not_stay_confirms_nothing(named, stay, order):
    """*b* is an open invitation beside the active *c*, so *b* goes. Its name
    must not remove *a* too, because *c* would then win with no name of its own."""
    rows = [_row("a", *LEFT), _row("b", *INVITED), _row("c", *ACTIVE)]
    rows = rows[order:] + rows[:order]
    assert sorted(r["slug"] for r in drop_unaccepted(rows, works_in=named)) == stay


def test_the_name_of_a_deleted_org_confirms_nothing():
    rows = [_row("a", *LEFT), _row("b", *ACTIVE, "deleted"), _row("c", *ACTIVE)]
    assert [r["slug"] for r in drop_unaccepted(rows, works_in="b")] == ["a", "b", "c"]
