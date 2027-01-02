"""The access by address that ends when a member leaves (task 7546).

A removal ends the roles and the project grants. These rows name the person by address,
so without this step an invitation of the same address gives the old access back at once:

* a grant on a Knowledge space (``kb_space_grants``);
* the ownership of a space, which is ``manage`` on it (``kb_spaces.owner_email``). The
  ``me`` space of the person keeps its owner;
* the place as a reviewer of a page, which opens a draft (``kb_pages.reviewers``);
* a share of an artifact (``artifact_shares``). No code reads a share yet.

A space with no owner still has a manager. The last owner of an organization never
leaves (``assert_owner_survives``), and an owner holds ``knowledge:manage``.

No screen gives these rows back, so the audit trail names each space that the person
owned or had a grant on (``org.member_access_ended``).

What this does NOT end:

* A draft that the person wrote. The author reads it, also after a return.
* A grant on a space to the whole company or to a team. A person who comes back reads a
  company space like each member. A removal ends their teams only with
  ``MEMBER_RETURN_MIRROR_ENABLED`` (task 7138). Without it, a return gives the team back,
  and with it each space of the team.
* The rows of an address that has no member row. A manager can grant an address before
  its invitation, and this cannot tell that grant from an old one. So a person whom an
  older version purged keeps the old rows, and a list of grants that a manager read
  before the purge and saves after it writes the address again (task 7567).
* The rows of a person whom an older version removed, and who is ``invited`` again or is
  an owner again already. The same reason holds.

Fence: ``tests/unit/test_member_leaves_knowledge_r8.py``.
"""

from __future__ import annotations

from typing import Any

from gateway.routes.admin._common import write_admin_change
from sqlalchemy import text

_ORG = "organization_id = CAST(:org AS uuid)"

_REVIEWER_SQL = (
    "UPDATE kb_pages SET reviewers = array_remove(reviewers, :who) "
    f"WHERE {_ORG} AND :who = ANY(reviewers) RETURNING CAST(id AS text) AS id"
)

#: ``spaces.replace_grants`` holds the space while it saves the grants. This lock waits
#: for it, and the next statement then sees the new grant. It lets a new page and a move
#: of a page go on, because their key share lock does not conflict with it. A stronger
#: lock here gives a deadlock with ``pages.move_page``.
_LOCK_SPACES_SQL = (
    f"SELECT id FROM kb_spaces WHERE {_ORG} AND kind <> 'me' ORDER BY id FOR NO KEY UPDATE"
)

_OWNER_SQL = (
    f"UPDATE kb_spaces SET owner_email = NULL WHERE {_ORG} AND kind <> 'me' "
    "AND lower(owner_email) = :who RETURNING CAST(id AS text) AS id"
)

_SPACE_GRANTS_SQL = (
    f"DELETE FROM kb_space_grants WHERE {_ORG} AND subject = :who "
    "RETURNING CAST(space_id AS text) || ':' || level AS id"
)

_SHARES_SQL = (
    f"DELETE FROM artifact_shares WHERE {_ORG} AND lower(subject) = 'user:' || :who "
    "RETURNING CAST(artifact_id AS text) AS id"
)


async def end_access_by_address(
    db: Any, org_id: Any, email: str, *, actor_email: str | None,
) -> dict[str, int]:
    """End the access of *email* in this organization only, in the caller's transaction.

    Answers the count of each kind, under the keys of the purge report."""
    who = {"org": str(org_id), "who": (email or "").strip().lower()}
    if not who["who"]:
        return {}
    ended: dict[str, list[str]] = {}
    for key, sql in (("knowledge_reviews", _REVIEWER_SQL), (None, _LOCK_SPACES_SQL),
                     ("knowledge_spaces_owned", _OWNER_SQL),
                     ("knowledge_grants", _SPACE_GRANTS_SQL),
                     ("artifact_shares", _SHARES_SQL)):
        result: Any = await db.execute(text(sql), who)
        if key:
            ended[key] = sorted(str(r[0]) for r in result.fetchall())
    if any(ended.values()):
        # In the transaction: this entry is the only trace of the spaces.
        await write_admin_change(db, actor_email, "org.member_access_ended",
                                 f"user:{who['who']}", **ended)
    return {key: len(ids) for key, ids in ended.items()}
