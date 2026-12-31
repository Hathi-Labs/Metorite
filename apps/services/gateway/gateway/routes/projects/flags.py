"""The switches of Projects: the focus-session log (WS-MDC CC-5a), the task
vectors (WS-SF SF-1, :func:`task_vectors_allowed`), the similar-tasks
route (WS-SF SF-2, :func:`similar_tasks_allowed`), the plain flow of a
capture (WS-64 PF-2, :func:`plain_flow_allowed`), the plan door
(WS-39 EM-2, :func:`plan_view_allowed`), the members of a project
(WS-64 PJM-1, :func:`project_members_allowed`) and the stored triage
verdict (WS-SF SF-3b, :func:`triage_verdict_allowed`), and its route
(SF-4d).

Spec: ``project-docs/specs/my_day_command_centre.md`` §9.3.

``FOCUS_LOG_ORGS`` is a comma list of organization ids. ``*`` opens every org.
Empty opens none. The default is OFF. The reader runs on each call, so a
reload of the settings (SIGHUP, ``docs/flag_reload.md``) takes effect with no
restart. :func:`focus_log_allowed` is the one reader of the flag. A flip on a
box is gate ``enforcement-flip``.
"""

from __future__ import annotations

import functools

from acb_common import get_settings
from acb_common.plan_view_flag import plan_view_on


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def focus_log_orgs() -> frozenset[str]:
    """The organization ids in ``FOCUS_LOG_ORGS``. ``*`` stays in the set, and
    :func:`focus_log_allowed` reads it as every org."""
    return _parse_orgs(str(getattr(get_settings(), "focus_log_orgs", "") or ""))


def focus_log_allowed(organization_id: str | None) -> bool:
    """True when ``FOCUS_LOG_ORGS`` holds the org, or holds ``*``. Default OFF.
    The org comes from the session, never from request input (R5)."""
    if not organization_id:
        return False
    listed = focus_log_orgs()
    return "*" in listed or str(organization_id).strip().lower() in listed


def task_vectors_allowed(organization_id: str | None) -> bool:
    """True when ``TASK_VECTORS_ORGS`` holds the org, or holds ``*``. Default
    OFF (WS-SF SF-1, ``software_factory.md`` §3.1). The one reader of the
    flag. Off, ``task_vectors`` enqueues no job, sends no SQL and makes no
    embed call. The org comes from the session, never from request input (R5).
    A flip on a box is gate ``enforcement-flip``."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "task_vectors_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def similar_tasks_allowed(organization_id: str | None) -> bool:
    """True when ``SIMILAR_TASKS_ORGS`` holds the org, or holds ``*``. Default
    OFF (WS-SF SF-2, ``software_factory.md`` §3.2). The one reader of the
    flag. Off, ``GET /projects/search/similar`` answers 404 with no SQL and no
    embed call. The flag gates the route, not ``similar.find_similar_tasks``.
    The org comes from the session, never from request input (R5). A flip on a
    box is gate ``enforcement-flip``."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "similar_tasks_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def plain_flow_allowed(organization_id: str | None) -> bool:
    """True when ``PLAIN_FLOW_ORGS`` holds the org, or holds ``*``. Default OFF
    (WS-64 PF-2, ``one_projects_app.md`` §9f.5). The one reader of the flag.
    Off, ``POST /projects/my/guess`` answers 404 with no SQL, and the screens
    read that 404 as off. The org comes from the session, never from request
    input (R5). A flip on a box is gate ``enforcement-flip``."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "plain_flow_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def plan_view_allowed(organization_id: str | None) -> bool:
    """True when ``PROJECTS_PLAN_VIEW_ORGS`` holds the org, or holds ``*``.
    Default OFF (WS-39 EM-2, ``project_management_app.md`` §13.10.5). The flag
    has one reader, :func:`acb_common.plan_view_flag.plan_view_on`, which the
    chat tools call too. Off, the three routes of ``plan_apply.py`` answer 404
    with no SQL. EM-6: it also sets the word of ``core.type_label``, and a
    milestone carries its state only while it is on. The org comes from the
    session, never from request input (R5). A flip on a box is gate
    ``enforcement-flip`` (EM-10). EM-5: the read is
    ``acb_common.plan_view_flag.plan_view_on``, so the chat reads the same one."""
    # With no org, the reader would take the bound tenant. A route never does.
    return bool(organization_id) and plan_view_on(organization_id)


def project_members_allowed(organization_id: str | None) -> bool:
    """True when ``PROJECT_MEMBERS_ORGS`` holds the org, or holds ``*``.
    Default OFF (WS-64 PJM-1, ``one_projects_app.md`` §9g, D-OP-18). The one
    reader of the flag. Off, each route gives its answer of before, and a
    stored role on a grant changes nothing. ``authority.members_on`` asks it
    for a caller. The org comes from the session, never from request input
    (R5). A flip on a box is gate ``enforcement-flip``."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "project_members_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed


def triage_verdict_allowed(organization_id: str | None) -> bool:
    """True when ``TRIAGE_VERDICT_ORGS`` holds the org, or holds ``*``.
    Default OFF (WS-SF SF-3b, ``software_factory.md`` §3.3b). The one reader
    of the flag. Off, ``align.trigger.enqueue_triage`` sends no SQL and
    enqueues no job, and the job makes no model call. Off, the route
    ``GET /projects/intake/verdicts`` (SF-4d, task 4649) answers
    ``{"rows": []}`` with no session and no SQL. The org comes from the
    session, never from request input (R5). A flip is OWNER-ONLY, because the
    job spends credits."""
    if not organization_id:
        return False
    listed = _parse_orgs(str(getattr(get_settings(), "triage_verdict_orgs", "") or ""))
    return "*" in listed or str(organization_id).strip().lower() in listed
