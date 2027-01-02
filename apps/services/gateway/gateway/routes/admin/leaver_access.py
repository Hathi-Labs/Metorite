"""The access by address that ends when a member leaves (task 7546).

A removal ends the roles, the teams and the project grants. These rows name the person
by address, so without this step an invitation of the same address gives the old access
back at once:

* a grant on a Knowledge space (``kb_space_grants``);
* the ownership of a space, which is ``manage`` on it (``kb_spaces.owner_email``). The
  ``me`` space of the person keeps its owner;
* the place as a reviewer of a page, which opens a draft (``kb_pages.reviewers``);
* a share of an artifact (``artifact_shares``).

A space with no owner still has a manager. The last owner of an organization never
leaves (``assert_owner_survives``), and an owner holds ``knowledge:manage``.

Fence: ``tests/unit/test_member_leaves_knowledge_r8.py``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

_ORG = "organization_id = CAST(:org AS uuid)"

_REVIEWER_SQL = (
    "UPDATE kb_pages SET reviewers = array_remove(reviewers, :who) "
    f"WHERE {_ORG} AND :who = ANY(reviewers)"
)

#: A grant that another request adds now holds a key share lock on its space. This lock
#: waits for it, and the next statement then sees that grant. The order is pages, then
#: spaces, then grants. ``spaces.replace_grants`` locks the space first too.
_LOCK_SPACES_SQL = (
    f"SELECT id FROM kb_spaces WHERE {_ORG} AND kind <> 'me' ORDER BY id FOR UPDATE"
)

_OWNER_SQL = (
    f"UPDATE kb_spaces SET owner_email = NULL WHERE {_ORG} AND kind <> 'me' "
    "AND lower(owner_email) = :who"
)

_SPACE_GRANTS_SQL = f"DELETE FROM kb_space_grants WHERE {_ORG} AND subject = :who"

_SHARES_SQL = f"DELETE FROM artifact_shares WHERE {_ORG} AND lower(subject) = 'user:' || :who"


async def end_access_by_address(db: Any, org_id: Any, email: str) -> dict[str, int]:
    """End the access of *email* in this organization only, in the caller's transaction.

    Answers the count of each kind, under the keys of the purge report."""
    who = {"org": str(org_id), "who": (email or "").strip().lower()}
    if not who["who"]:
        return {}
    counts: dict[str, int] = {}
    for key, sql in (("knowledge_reviews", _REVIEWER_SQL), (None, _LOCK_SPACES_SQL),
                     ("knowledge_spaces_owned", _OWNER_SQL),
                     ("knowledge_grants", _SPACE_GRANTS_SQL),
                     ("artifact_shares", _SHARES_SQL)):
        result: Any = await db.execute(text(sql), who)
        if key:
            counts[key] = int(getattr(result, "rowcount", 0) or 0)
    return counts
