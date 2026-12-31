"""The switch of the milestone experience of Projects (WS-39 EM-2,
``project_management_app.md`` §13.10).

``PROJECTS_PLAN_VIEW_ORGS`` is a comma list of organization ids. ``*`` opens
every org. Empty opens none. The default is OFF. :func:`plan_view_on` is THE
one reader. It reads the settings on each call, so a reload of the settings
(SIGHUP) takes effect with no restart.

The callers:

* ``gateway.routes.projects.flags.plan_view_allowed``: the routes and the word
  of the server.
* ``skill_projects``: ``inbox`` (the milestone axis of a view), ``milestones``
  (the plan tools), ``milestone_word`` (the word of the chat) and ``nav`` (the
  Plan view and the milestone axis of ``show_view``).
* ``acb_skills``: ``tool_packs`` (the rules and the words), ``egress`` (the pin
  of the wide tool) and ``ask_tools`` (the plan form of a card).
* ``apps/agents/agent-projects/agents.py``: the instructions.

The org is the caller's session org, or the bound tenant of the run. It is
never request input (R5). A fault reads as off. A flip on a box is gate
``enforcement-flip`` (EM-10). Fences:
``tests/unit/test_projects_milestone_chat_axis.py``,
``tests/unit/test_milestone_chat.py`` and
``tests/unit/test_projects_show_view.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)


def plan_view_on(organization_id: object = None) -> bool:
    """True when ``PROJECTS_PLAN_VIEW_ORGS`` holds the org, or holds ``*``.

    With no *organization_id*, it reads the bound tenant of the run. It fails
    closed: no org, an empty list and a fault each give False, also with
    ``*`` in the list."""
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "projects_plan_view_orgs", "") or "")
        listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
        if not listed:
            return False
        if organization_id is None:
            from acb_common.db import current_tenant

            organization_id = current_tenant()
        org = str(organization_id or "").strip().lower()
        return bool(org) and ("*" in listed or org in listed)
    except Exception:  # a fault never opens the milestone experience
        _log.warning("plan_view.flag_read_failed")
        return False
