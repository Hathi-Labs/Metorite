"""The switch of the outcome and the checks of a milestone (WS-39 SP-8a and
EM-5, ``project_management_app.md`` §13.3).

``EPIC_CONTRACT_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none. The default is OFF. :func:`epic_contracts_on` is THE one
reader. It reads the settings on each call, so a reload of the settings (SIGHUP)
takes effect with no restart.

Callers: ``gateway.routes.projects.epic_contract.epic_contracts_allowed`` (the
routes and the plan door), ``skill_projects.milestones`` (the plan card) and
``acb_skills.tool_packs`` (the rules of a milestone). The skills cannot import
the gateway, so the reader is here.

``PROJECTS_PLAN_VIEW_ORGS`` goes on together with this flag. With the plan flag
alone, the card takes no outcome and no check, because the plan door refuses
them. The org is never request input (R5). A fault reads as off. A flip on a box
is gate ``enforcement-flip``. Fences: ``tests/unit/test_milestone_chat.py`` and
``tests/unit/test_epic_contract_r8.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)


def epic_contracts_on(organization_id: object = None) -> bool:
    """True when ``EPIC_CONTRACT_ORGS`` holds the org, or holds ``*``.

    With no *organization_id*, it reads the bound tenant of the run. It fails
    closed: no org, an empty list and a fault each give False."""
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "epic_contract_orgs", "") or "")
        listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
        if not listed:
            return False
        if organization_id is None:
            from acb_common.db import current_tenant

            organization_id = current_tenant()
        org = str(organization_id or "").strip().lower()
        return bool(org) and ("*" in listed or org in listed)
    except Exception:  # a fault never opens the contract
        _log.warning("epic_contract.flag_read_failed")
        return False
