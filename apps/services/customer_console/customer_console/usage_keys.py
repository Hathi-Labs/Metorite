"""The closed keys of Aroh Usage: which modules and which acts we count.

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.1 and §4.2. Slice
USG-1 (task 7034).

This is a COPY. The Console does not import tenant code, so it cannot read
``packages/acb_common``. ``tests/unit/test_operator_usage_people.py`` compares
``MODULE_KEYS`` with the shell manifests. USG-3 compares the two copies.
"""

from __future__ import annotations

__all__ = ["ACT_KEYS", "APP_SLUG_PREFIX", "CUSTOM_APP", "MODULE_KEYS"]

#: The key of every app that a customer made. The name of the app never shows.
CUSTOM_APP = "custom-app"

#: ``usage_event.module_slug`` holds ``app:<slug>`` for such an app, and the
#: slug is the customer's own text.
APP_SLUG_PREFIX = "app:"

#: The ids of the shell manifests, and ``CUSTOM_APP``.
MODULE_KEYS = frozenset({
    "agents", "appearance", "approvals", "artifacts", "calendar", "chat",
    "company-map", "crm", "dashboard", "email", "home", "integrations",
    "knowledge", "memory", "notes", "observability", "organization", "people",
    "projects", "studio", "tasks", "team-chats", "waiting", "whatsapp",
    "workflows", CUSTOM_APP,
})

#: The acts of a person that a table already records.
ACT_KEYS = frozenset({
    "app_made", "app_published", "app_shared", "person_invited",
    "tool_connected", "assistant_connected", "workflow_made", "workflow_run",
})
