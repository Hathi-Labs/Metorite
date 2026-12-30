"""The closed keys of Aroh Usage: which modules and which acts we count.

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.1 and §4.2. Slice
USG-1 (task 7034).

This is a COPY. The Console does not import tenant code, so it cannot read
``packages/acb_common``. ``tests/unit/test_operator_usage_people.py`` compares
``MODULE_KEYS`` with the shell manifests, and
``tests/unit/test_usage_days_door.py`` compares the two copies.
"""

from __future__ import annotations

__all__ = [
    "ACT_KEYS", "APP_ID_KEYS", "APP_SLUG_PREFIX", "AUTOMATIC_AGENT", "CUSTOM_APP",
    "HEALTH_KEYS", "MODULE_KEYS", "PEOPLE_KINDS", "PERSON_FEATURES", "ROLE_LABELS",
]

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

#: The agent names of our own automatic work, as a Postgres and Python regex.
#: Two shapes, from ``acb_common._log``: ``AUTOMATION_AGENT_RE`` (one dot, two
#: lower-case words, such as ``email.rule_match``), and the backstop
#: ``<module>.automation`` of a module with a hyphen in its id. A member's agent
#: of the first shape reports ``agent:<name>``, so it is not here.
AUTOMATIC_AGENT = (
    r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"
    r"|^(?:" + "|".join(sorted(k for k in MODULE_KEYS - {CUSTOM_APP} if "-" in k))
    + r")\.automation$"
)

#: The names of that shape that a signed-in person causes. Each has one caller,
#: behind the session of the member, and no job reaches it. No agent tool reaches
#: it, with one exception: the email assistant calls ``email.compose_assist``. A
#: chat with that assistant already counts its owner, so no new person appears.
#: ``test_a_person_feature_is_still_the_act_of_a_signed_in_person`` is the fence.
#:
#: 🔴 **A person started the AI** when the module is ``app:<slug>``, or when the
#: agent is one of these, or when it is set and is no ``AUTOMATIC_AGENT``.
#: ``member_proven`` alone does not say it: ``job_member_scope`` proves the owner
#: of a mail rule and of a brief too.
#:
#: ⚠️ **The count is an estimate**, from the code on 2026-12-28. These count the
#: owner as a person: the agent node of a workflow (``workflows/service.py``), a
#: task that a member gives to an agent (``projects/agent_dispatch.py``), and a
#: specialist that a mail draft or the meeting copilot asks. These buttons do not
#: count, because an agent or a job can cause the same name:
#: ``email.draft``, ``integrations.discover`` and more.
PERSON_FEATURES = frozenset({
    "chat.direct", "chat.voice", "crm.value_groups", "email.compose_assist",
    "projects.rules_propose",
})

#: The acts of a person that a table already records.
ACT_KEYS = frozenset({
    "app_made", "app_published", "app_shared", "person_invited",
    "tool_connected", "assistant_connected", "workflow_made", "workflow_run",
})

#: The keys whose row can carry the id of an app (§4.3).
APP_ID_KEYS = frozenset({CUSTOM_APP, "app_made", "app_published", "app_shared"})

#: The role labels of a person (§4.3). Until USG-4, each row holds ``unknown``.
ROLE_LABELS = frozenset({"owner", "head", "manager", "member", "unknown"})

#: The kinds of the health totals and their keys (§4.4, USG-6). ``error`` holds the
#: values of ``failure_events.surface``. The box has a copy when it counts.
#:
#: ⚠️ A lead, a deal, a contact and a company are not here. No column names who made
#: one, so nobody can say that five people are behind the count.
HEALTH_KEYS: dict[str, frozenset[str]] = {
    "answer": frozenset({"ok", "failed"}),
    "error": frozenset({
        "chat", "whatsapp", "projects_assistant", "automation", "mcp_edge", "studio", "app", "other"}),
    "vote": frozenset({"up", "down"}),
    "input": frozenset({"typed", "whatsapp"}),
    "record": frozenset({"task", "crm_activity", "app_record"}),
}

#: The kinds that count acts of people. The other two measure the product.
PEOPLE_KINDS = frozenset({"vote", "input", "record"})
