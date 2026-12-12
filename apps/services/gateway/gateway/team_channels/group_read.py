"""The read of the bound group of a team channel (FO-43b, task 5512).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.1b, "The read
of the bound group", and the FO-43b block of §19.3 (A3, A10).

:func:`bound_group_read` is the ONE answer to "what can the bound
``group:<slug>`` read". FO-43b uses it for limit (a) when a policy is saved.
CH-TEAM-1b reuses it in ``channel_read_scope``. No second copy of the read
may exist.

Rules that must stay true:

* It reads the org from the bound session, never from an argument (R5).
  An unbound session reads NULL, so it finds no group and returns None.
* It reads no member. So ``data:org:read`` of one member never widens the
  read of the group (done-when 8). ``unrestricted`` is always False.
* It never calls ``resolve_session_access`` or ``resolve_visibility``
  (D-CHT-2).
* It imports ``routes/crm/access.py`` and ``routes/projects/core.py`` inside
  the function. The two modules are leaves, but the ``__init__`` of their
  packages imports the admin routes, and those import this package.
* Projects: the rows that ``Visibility(unrestricted=False, email="",
  groups=(subject,))`` admits in the bound org.
* CRM: ``read_settings`` of ``routes/crm/access.py``. No row, or the mode
  ``admins``, is False. ``everyone`` is True. ``groups`` is True only when
  ``access_groups`` holds the subject.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

from gateway.team_channels.store import _BOUND_ORG

if TYPE_CHECKING:
    from gateway.routes.projects.core import Visibility

#: The prefix of a group subject (D12).
GROUP_PREFIX = "group:"

#: The org of the bound session, when it holds a group with the slug.
#: ``org_group`` has row security since migration 734. A role that bypasses
#: RLS reads every company, so the statement names the org.
_GROUP_ORG_SQL = f"""
SELECT organization_id::text AS organization_id
  FROM org_group
 WHERE organization_id = {_BOUND_ORG}
   AND slug = :slug
"""


@dataclass(frozen=True)
class GroupRead:
    """What one bound group can read: its projects and the CRM."""

    group_subject: str
    visibility: Visibility
    crm: bool


def group_slug(group_subject: str) -> str:
    """The slug of a folded ``group:<slug>`` subject, or ``""``."""
    if not group_subject.startswith(GROUP_PREFIX):
        return ""
    return group_subject[len(GROUP_PREFIX):]


def _crm_admits(row: Any, group_subject: str) -> bool:
    """The CRM access rule for one group, as ``require_crm_access`` applies it."""
    if row is None:
        return False
    access = getattr(row, "access", None) or "admins"
    if access == "everyone":
        return True
    if access == "groups":
        wanted = {str(g).strip().lower() for g in (row.access_groups or [])}
        return group_subject in wanted
    return False


async def bound_group_read(db: Any, group_subject: str) -> GroupRead | None:
    """The read of *group_subject* in the bound org, or None.

    *group_subject* is the folded ``group:<slug>`` of
    ``normalize_grant_subject``. None when the bound org holds no group with
    the slug.
    """
    # Inside the function: the packages `routes/crm` and `routes/projects`
    # import the admin routes, and those import this package.
    from gateway.routes.crm.access import read_settings
    from gateway.routes.projects.core import Visibility

    slug = group_slug(group_subject)
    if not slug:
        return None
    row = (await db.execute(text(_GROUP_ORG_SQL), {"slug": slug})).first()
    if row is None:
        return None
    org = str(row._mapping["organization_id"])
    visibility = Visibility(
        unrestricted=False, email="", groups=(group_subject,), organization_id=org,
    )
    settings = await read_settings(db, org)
    return GroupRead(
        group_subject=group_subject,
        visibility=visibility,
        crm=_crm_admits(settings, group_subject),
    )
