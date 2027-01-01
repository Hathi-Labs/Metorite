"""Which playbook topics an organization sees (FLEET-10a, task 5091).

``playbook_orgs`` opens the playbook. A topic of :data:`GATED` needs a second
flag too. Each door of the edge that serves a topic reads through here: the
resources, the tool ``read_playbook`` and the playbook prompts. To a refused
organization a gated topic does not exist, and the index does not name it.

CONN-1 (task 7421): one PART of the topic ``studio-app`` needs a flag too, the
part "Read from a connected server". The topic stays, and the part is absent
while ``connection_reads_on`` refuses the organization. CONN-3 (task 7440): the
part "Read from an API connection" needs ``api_reads_on``.

The caller checks ``playbook_orgs`` for the door itself. The organization comes
from the token row, never from request input.

Fence: ``tests/unit/test_mcp_edge_prompts.py`` ``TestTheFleetGate`` and
``tests/unit/test_mcp_edge_resources.py``.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from acb_auth import agent_oauth
from acb_common.studio_flags import api_reads_on, connection_reads_on
from acb_playbook import Topic, load_all
from acb_playbook.kit_zip import STUDIO_APP_TOPIC, with_zip_push

#: ``{slug: the reader of its second flag}``.
GATED: dict[str, Callable[[object], bool]] = {
    "fleet": agent_oauth.fleet_playbook_allowed,
    # FLEET-18 (task 5102): the recipes of each topology for each harness.
    "fleet/recipes": agent_oauth.fleet_playbook_allowed,
    # FORGE-2 (task 5953): the Foreman, and the text of it in set_up_agent_team.
    "foreman": agent_oauth.forge_playbook_allowed,
}


def is_open(slug: str, organization_id: object) -> bool:
    """True when no second flag refuses *slug* to the organization."""
    reader = GATED.get(slug)
    return reader is None or reader(organization_id)


def topics(organization_id: object) -> list[Topic]:
    """Every topic that the organization sees. The index loses the line of each
    topic that it does not see. STU-CAP-2 slice B1: the topic ``studio-app``
    names the zip push and the zip pull only for ``studio_large_push_allowed``."""
    found = load_all(connections=connection_reads_on(organization_id),
                     apis=api_reads_on(organization_id))
    hidden = {t.slug for t in found if not is_open(t.slug, organization_id)}
    marks = tuple(f"- `{slug}`" for slug in hidden)
    out = []
    for t in found:
        if t.slug in hidden:
            continue
        if t.slug == "index" and marks:
            body = "\n".join(line for line in t.body.split("\n") if not line.startswith(marks))
            t = replace(t, body=body)
        if t.slug == STUDIO_APP_TOPIC and agent_oauth.studio_large_push_allowed(organization_id):
            t = replace(t, body=with_zip_push(t.body))
        out.append(t)
    return out


def topic(slug: str, organization_id: object) -> Topic | None:
    return next((t for t in topics(organization_id) if t.slug == slug), None)


__all__ = ["GATED", "is_open", "topic", "topics"]
