"""The member rows that a nudge needs in a database test (task 7531).

Reach adds a row only for a member of the org (``outbox.STILL_HERE``). One address is
in ONE org (``app_user_email_lower_key``), so a test of two orgs has two members.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text


def drop_members(p: Any, *emails: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM app_user WHERE lower(email) = ANY(:e)"),
                  {"e": [e.lower() for e in emails]})


def add_members(p: Any, members: dict[str, Any]) -> None:
    """One active member for each address of *members*, in the org of its value."""
    drop_members(p, *members)
    with p.admin_engine.begin() as c:
        for email, org in members.items():
            c.execute(text("INSERT INTO app_user (organization_id, email, status) "
                           "VALUES (CAST(:o AS uuid), :e, 'active')"),
                      {"o": str(org), "e": email})


def move_member(p: Any, email: str, org: Any) -> None:
    """The member belongs to *org* now, and keeps the rest of the row."""
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE app_user SET organization_id = CAST(:o AS uuid) "
                       "WHERE lower(email) = :e"), {"o": str(org), "e": email.lower()})
