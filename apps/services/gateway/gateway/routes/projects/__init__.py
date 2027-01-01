"""Projects route package — the gateway `/projects` API (native project management).

Spec: ``project-docs/specs/project_management_app.md`` (WS-27a builds §3 + §4).

Same layout as ``routes/crm``, ``routes/tasks`` and ``routes/notes``: ``core`` is
the leaf and the feature modules register their routes on the shared ``router``
as an import side effect.

**Import order is not load-bearing**, for the same reason it is not in
``routes/crm``: every path in this package is a literal (``/projects/tasks/{id}``,
``/projects/nodes/{id}``), never a ``/projects/{kind}/{id}`` template, so no route
can shadow another and alphabetising this list can never change which handler
answers a request.

⚠️ That immunity is a property of the PATHS, not a licence — it holds only while
every new route keeps its literal segment ahead of any ``{id}``. WS-27ae's feed
is ``/projects/delta/tasks`` rather than the more natural
``/projects/tasks/delta`` for exactly this reason: the latter would be matched by
``/projects/tasks/{task_id}`` and the answer would depend on this list's order.
``test_projects_delta.py`` asserts the mounted path, so a later rename back to
the colliding shape fails rather than 404ing at runtime.

⚠️ A feature module left out of this list mounts **nothing**, while every test
that calls its route function directly still passes. That trap is documented in
``department_centers.md`` C1 and it is why ``tests/unit/test_projects_routes.py``
asserts the mounted path set rather than only calling the functions.

⚠️ **There is no ``sync.py``, no ``import_clickup.py`` and no ``import_tasks.py``,
and their absence is a DECISION rather than a backlog.** **D52** (2026-08-24,
board WS-39 S1) retired ClickUp outright: Metorite is the project-management
system of record, so there is no external system to sync with or to call. WS-27c
is cancelled, not deferred. Do not add a connector, a token or a sync here.

**D80** (2026-09-26, board WS-41) amends D52.2 on exactly two conditions, and
``imports.py`` with the ``importer/`` package is what it allows: a one-shot
import from an UPLOADED EXPORT FILE. (1) It opens no network connection —
``tests/unit/test_import_no_network.py``. (2) It writes through the helpers the
routes here use, so ``pm_tasks`` keeps one write path. Spec:
``project-docs/specs/project_import.md``.
"""

from gateway.routes.projects import analytics as _analytics  # noqa: F401
from gateway.routes.projects import analytics_capacity as _analytics_capacity  # noqa: F401
from gateway.routes.projects import analytics_conflicts as _analytics_conflicts  # noqa: F401
from gateway.routes.projects import analytics_dataset as _analytics_dataset  # noqa: F401
from gateway.routes.projects import analytics_rebalance as _analytics_rebalance  # noqa: F401
from gateway.routes.projects import activities as _activities  # noqa: F401
from gateway.routes.projects import agent_runs as _agent_runs  # noqa: F401
from gateway.routes.projects import agent_run_starts as _agent_run_starts  # noqa: F401
from gateway.routes.projects import agent_notices as _agent_notices  # noqa: F401
from gateway.routes.projects import agent_questions as _agent_questions  # noqa: F401
from gateway.routes.projects import agent_reach as _agent_reach  # noqa: F401
from gateway.routes.projects import agent_review as _agent_review  # noqa: F401
from gateway.routes.projects import agent_summary as _agent_summary  # noqa: F401
from gateway.routes.projects import answer_stand_ins as _answer_stand_ins  # noqa: F401
from gateway.routes.projects import assignees as _assignees  # noqa: F401
from gateway.routes.projects import authorities as _authorities  # noqa: F401
from gateway.routes.projects import admin as _admin  # noqa: F401
from gateway.routes.projects import attachments as _attachments  # noqa: F401
from gateway.routes.projects import batch as _batch  # noqa: F401
from gateway.routes.projects import bulk as _bulk  # noqa: F401
from gateway.routes.projects import calendar as _calendar  # noqa: F401
from gateway.routes.projects import candidates as _candidates  # noqa: F401
from gateway.routes.projects import change_log as _change_log  # noqa: F401
from gateway.routes.projects import checks as _checks  # noqa: F401
from gateway.routes.projects import claim_scope as _claim_scope  # noqa: F401
from gateway.routes.projects import claim_gate as _claim_gate  # noqa: F401
from gateway.routes.projects import custom_fields as _custom_fields  # noqa: F401
from gateway.routes.projects import cycles as _cycles  # noqa: F401
from gateway.routes.projects import decisions as _decisions  # noqa: F401
from gateway.routes.projects import delta as _delta  # noqa: F401
from gateway.routes.projects import epic_contract as _epic_contract  # noqa: F401
from gateway.routes.projects import export as _export  # noqa: F401
from gateway.routes.projects import focus_sessions as _focus_sessions  # noqa: F401
from gateway.routes.projects import github_repo as _github_repo  # noqa: F401
from gateway.routes.projects import guess as _guess  # noqa: F401
from gateway.routes.projects import imports as _imports  # noqa: F401
from gateway.routes.projects import intake as _intake  # noqa: F401
from gateway.routes.projects import me as _me  # noqa: F401
from gateway.routes.projects import members as _members  # noqa: F401
from gateway.routes.projects import merge as _merge  # noqa: F401
from gateway.routes.projects import mine as _mine  # noqa: F401
from gateway.routes.projects import move as _move  # noqa: F401
from gateway.routes.projects import needs_attention as _needs_attention  # noqa: F401
from gateway.routes.projects import notifications as _notifications  # noqa: F401
from gateway.routes.projects import package_fields as _package_fields  # noqa: F401
from gateway.routes.projects import personal as _personal  # noqa: F401
from gateway.routes.projects import plan_analysis as _plan_analysis  # noqa: F401
from gateway.routes.projects import plan_apply as _plan_apply  # noqa: F401
from gateway.routes.projects import plan_order as _plan_order  # noqa: F401
from gateway.routes.projects import plan_preview as _plan_preview  # noqa: F401
from gateway.routes.projects import planning as _planning  # noqa: F401
from gateway.routes.projects import project_history as _project_history  # noqa: F401
from gateway.routes.projects import recurrence as _recurrence  # noqa: F401
from gateway.routes.projects import refs as _refs  # noqa: F401
from gateway.routes.projects import reminders as _reminders  # noqa: F401
from gateway.routes.projects import sequences as _sequences  # noqa: F401
from gateway.routes.projects import reports as _reports  # noqa: F401
from gateway.routes.projects import relations as _relations  # noqa: F401
from gateway.routes.projects import scope as _scope  # noqa: F401
from gateway.routes.projects import search as _search  # noqa: F401
from gateway.routes.projects import spreadsheet as _spreadsheet  # noqa: F401
from gateway.routes.projects import tags as _tags  # noqa: F401
from gateway.routes.projects import tasks as _tasks  # noqa: F401
from gateway.routes.projects import teams as _teams  # noqa: F401
from gateway.routes.projects import templates as _templates  # noqa: F401
from gateway.routes.projects import tree as _tree  # noqa: F401
from gateway.routes.projects import updates as _updates  # noqa: F401
from gateway.routes.projects import views as _views  # noqa: F401
from gateway.routes.projects import vocabulary as _vocabulary  # noqa: F401
from gateway.routes.projects import watchers as _watchers  # noqa: F401
from gateway.routes.projects.core import router

__all__ = ["router"]
