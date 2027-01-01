"""Org administration routes (prefix ``/admin``) plus ``/auth/me``.

Members, groups, roles, and per-user access overrides for the multi-user
organization model. Spec: ``project-docs/specs/org_access_control.md``
(+ ``department_centers.md`` §3 Phase B for groups).

Layout mirrors ``routes/apps/``: ``_common`` is the leaf (DB, org lookup,
invariants) and the feature modules import from it, never from each other.
"""

# Importing the modules attaches their routes to the shared `router`.
from gateway.routes.admin import access_requests as _access_requests  # noqa: F401

# `agent_access_switch` attaches `/auth/me/agent-access` to `me_router`
# (WS-55 EA-6h).
from gateway.routes.admin import agent_access_switch as _agent_access_switch  # noqa: F401

# `agent_work_log` attaches `/admin/agent-work-log` (SRV-5a, metorite_forge.md
# §23.5 F). Dark behind `FORGE_LOG_ORGS`.
from gateway.routes.admin import agent_work_log as _agent_work_log  # noqa: F401

# `assistant_profile` attaches `/auth/me/assistant-profile` to `me_router`
# (WS-63 PZ-1).
from gateway.routes.admin import assistant_profile as _assistant_profile  # noqa: F401

# `assistant_profile_people` attaches `/auth/me/assistant-profile/resolve-person`
# to `me_router` (WS-63 PZ-5).
from gateway.routes.admin import (  # noqa: F401
    assistant_profile_people as _assistant_profile_people,
)

# `chat_decisions` attaches `/auth/me/chat-decisions` to `me_router` (HRD-12b).
from gateway.routes.admin import chat_decisions as _chat_decisions  # noqa: F401

# `domain_join` attaches `/admin/organization/domain-join` (SGN-3,
# signin_and_joining.md §4.2). Dark behind `DOMAIN_JOIN_ORGS`.
from gateway.routes.admin import domain_join as _domain_join  # noqa: F401
from gateway.routes.admin import groups as _groups  # noqa: F401

# `integration_access` attaches `/admin/integration-access` (ACC-1,
# integrations_console.md §3.9.4). Dark behind `INTEGRATION_ACCESS_ORGS`.
from gateway.routes.admin import integration_access as _integration_access  # noqa: F401
from gateway.routes.admin import members as _members  # noqa: F401

# `my_integrations` attaches `/auth/me/integrations` to `me_router` (ACC-3,
# integrations_console.md §3.9.4). Dark behind `INTEGRATION_ACCESS_ORGS`.
from gateway.routes.admin import my_integrations as _my_integrations  # noqa: F401
from gateway.routes.admin import organization as _organization  # noqa: F401
from gateway.routes.admin import roles as _roles  # noqa: F401

# `team_channel_policy` attaches `/admin/team-channels/{channel_id}/policy`
# (FO-43b, whatsapp_assistant_channel.md §19.3). Dark behind
# `TEAM_CHANNELS_ORGS`.
from gateway.routes.admin import team_channel_policy as _team_channel_policy  # noqa: F401

# `team_channel_posts` attaches `/admin/team-channel-posts/pause` (CH-TEAM-2b,
# whatsapp_assistant_channel.md §19.3). Dark behind `TEAM_CHANNELS_ORGS`.
from gateway.routes.admin import team_channel_posts as _team_channel_posts  # noqa: F401

# `usage` attaches `/admin/usage/members` (ORG-USAGE-1, launch_surface.md §12).
# Dark behind `MEMBER_USAGE_ORGS`.
from gateway.routes.admin import usage as _usage  # noqa: F401

# `whatsapp_team` attaches `/admin/whatsapp-team` (WN-6, proactive_reach.md
# §20.7). Dark behind `WHATSAPP_TEAM_INVITE_ORGS`.
from gateway.routes.admin import whatsapp_team as _whatsapp_team  # noqa: F401
from gateway.routes.admin._common import router
from gateway.routes.admin.me import me_router

__all__ = ["me_router", "router"]
