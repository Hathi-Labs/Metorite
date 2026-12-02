"""The org list of the workflow stop (STU-J3c-1, ``ai_studio_rows/J3c.md``).

This module is the ONE reader of ``WORKFLOW_STOP_ORGS``. It copies the shape
of :mod:`gateway.routes.workflows.unattended`.

* ``WORKFLOW_STOP_ORGS`` is a comma list of organization ids. Empty, the
  default, lists no org. ``*`` is not a wildcard, so a ``*`` entry lists
  nothing.

**What it gates.** For a listed org, a disable stops a run that is running:
the engine starts no new node (``NodeServices.is_stopped``), and
``service.resume_run`` refuses a paused run of a disabled workflow. For an
org that is not listed, a disable leaves a running run alone, as before.

**What it gates too (STU-J3c-2).** For a listed org, the owner of a workflow
and a holder of ``studio:publish`` may disable and enable it
(``publish._check_stop_right``). A holder of ``studio:publish`` may pause and
resume an ``org`` skill of another member (``PATCH /studio/skills/{id}/state``).
Each real move writes one ``app_audit`` row. For an org that is not listed,
only ``workflows:publish`` stops a workflow, only the owner moves a skill, and
no move writes an audit row, as before.

Each call reads :func:`acb_common.get_settings`, so a SIGHUP reload applies a
change (``gateway.flag_reload.RELOADABLE``). Do not keep the value at import.
The org is the org of the run row, never request input (R5, R11).

Fences: ``tests/unit/test_workflows_engine.py``,
``tests/unit/test_workflow_stop_r8.py``, ``tests/unit/test_flag_reload.py``,
``tests/unit/test_workflows_lifecycle_rls_r8.py`` (section 10) and
``tests/unit/test_studio_skills_routes_r8.py`` (section J3c-2).
"""

from __future__ import annotations

import functools

from acb_common import get_settings


@functools.lru_cache(maxsize=16)
def _parse(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def stop_orgs() -> frozenset[str]:
    """The organization ids where a disable stops a running run. ``*`` is not a wildcard."""
    raw = str(getattr(get_settings(), "workflow_stop_orgs", "") or "")
    return frozenset(o for o in _parse(raw) if o != "*")


def stop_on(organization_id: str | None) -> bool:
    """True when the org is on the list. Default OFF, and no org answers False."""
    if not organization_id:
        return False
    return str(organization_id).strip().lower() in stop_orgs()
