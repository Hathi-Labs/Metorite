"""The closed keys of Aroh Usage: which modules and which acts we count.

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.1 and §4.2. Slice
USG-1 (task 7034).

This is a COPY. The Console does not import tenant code, so it cannot read
``packages/acb_common``. ``tests/unit/test_operator_usage_people.py`` compares
``MODULE_KEYS`` with the shell manifests. USG-3 compares the two copies.
"""

from __future__ import annotations

__all__ = ["ACT_KEYS", "APP_SLUG_PREFIX", "AUTOMATIC_AGENT", "CUSTOM_APP", "MODULE_KEYS"]

#: The key of every app that a customer made. The name of the app never shows.
CUSTOM_APP = "custom-app"

#: ``usage_event.module_slug`` holds ``app:<slug>`` for such an app, and the
#: slug is the customer's own text.
APP_SLUG_PREFIX = "app:"

#: The agent names of our own automatic work, as a Postgres and Python regex.
#: Two shapes, from ``acb_common._log``: ``AUTOMATION_AGENT_RE`` (one dot, two
#: lower-case words, such as ``email.rule_match``), and the backstop
#: ``<module>.automation`` of ``attributed_agent``. A member's agent of such a
#: name reports ``agent:<name>``, so it is not here.
#:
#: 🔴 **A person started the AI** when the module is ``app:<slug>``, or when the
#: agent is set and does not match. ``member_proven`` alone does not say it:
#: ``job_member_scope`` proves the owner of a mail rule and of a brief too.
#:
#: ⚠️ **Known limits, from the code on 2026-12-28.** Automatic work that reports a
#: chat name counts its owner as a person, and no column tells it apart: the agent
#: node of a workflow (``workflows/service.py``, ``_agent_runner``), and a
#: specialist that a mail draft or the meeting copilot asks (``drafting.py``
#: ``_run_consult``, ``copilot_context.py``). A person who uses an AI button, the
#: direct chat mode or the voice button reports an automatic name, so that act
#: does not count.
AUTOMATIC_AGENT = (
    r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"
    r"|^(?!agent:).*\.automation$"
)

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
