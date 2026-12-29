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
