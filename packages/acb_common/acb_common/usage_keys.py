"""The closed lists of the usage record (USG-2, task 7035, epic 7032).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §3 and §4. The record
holds keys from these lists, ids, counts and minutes. It holds no tenant text:
no URL, no title, no search text and no name of an app.

``MODULE_KEYS`` is the ids of ``acb_common/app_manifests/shell/*.json``, plus
``custom-app``. The Customer Console does not import tenant code, so it holds
its own copy in ``customer_console/usage_keys.py`` (USG-1). The browser maps a
path to a key in ``workbench/control_plane/src/lib/shell/usageKey.ts``.

This module holds data only, and it imports nothing.

Fence: ``tests/unit/test_usage_closed_keys.py``.
"""
from __future__ import annotations

__all__ = ["ACT_KEYS", "APP_ID_KEYS", "CUSTOM_APP", "MODULE_KEYS", "ROLE_LABELS"]

#: The module of a custom app. It is the one module that can carry an app id.
CUSTOM_APP = "custom-app"

#: The modules (§4.1). A new shell manifest adds its id here.
MODULE_KEYS: frozenset[str] = frozenset({
    "agents", "appearance", "approvals", "artifacts", "calendar", "chat",
    "company-map", "crm", CUSTOM_APP, "dashboard", "email", "home",
    "integrations", "knowledge", "memory", "notes", "observability",
    "organization", "people", "projects", "studio", "tasks", "team-chats",
    "waiting", "whatsapp", "workflows",
})

#: The acts that the daily totals count, each from a table that exists (§4.2).
ACT_KEYS: frozenset[str] = frozenset({
    "app_made", "app_published", "app_shared", "assistant_connected",
    "person_invited", "tool_connected", "workflow_made", "workflow_run",
})

#: The keys whose totals row can carry an app id (§4.3).
APP_ID_KEYS: frozenset[str] = frozenset({
    CUSTOM_APP, "app_made", "app_published", "app_shared",
})

#: The role labels of a totals row (§4.3). USG-4 writes them. Before it, each
#: row holds ``unknown``.
ROLE_LABELS: frozenset[str] = frozenset({
    "owner", "head", "manager", "member", "unknown",
})
