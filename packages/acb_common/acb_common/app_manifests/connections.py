"""The door table of the API connections for the sandbox door (SBX-2d, task 3993).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.2, the slice SBX-2d, and
``project-docs/specs/api_connections.md`` §2.3.

**One row.** The code of a user tool reads an API connection only through
``POST /connections/api/{name}/read``, as the member. The row sets
``sandbox=True`` and ``sandbox_post_read=True`` (``Route``). The door admits
the pair only while it is in the hand-held set
``app_manifests.SANDBOX_POST_READ_PAIRS``, and only for an org that both
``SANDBOX_DOOR_ORGS`` and ``SANDBOX_DOOR_API_ORGS`` hold.

**Not in this table.** ``POST /connections/api/{name}/write`` (no write),
and ``GET /connections/api/{name}/ops`` and ``.../ops/{op}`` (decision 5).
Deny by default (decision 11): a pair with no row is off the door.

**The scope.** The app id is ``connections``, so the read scope is
``connections:read``. ``APP_ID_PATTERN`` holds letters only, so the name
``connections_door:read`` of decision 2 cannot be an app scope. A capability
names no single connection. The member grant ``integrations:use:api-<name>``
still decides each call (decision 2).

**Dark.** :data:`CONNECTIONS_DOOR` is not in ``app_manifests.APPS``, so the
MCP door serves none of its ops. Fence:
``tests/unit/test_sandbox_routes_coverage.py``.
"""

from __future__ import annotations

from acb_common.app_manifests.base import App, Route

#: Why the MCP door does not serve the one row.
_OFF_DOOR = (
    "The sandbox door reads this route for a user tool (SBX-2d). The MCP door "
    "has no API connection app yet."
)

#: Why no chat tool of the manifest names the row. The chat reads an API
#: connection through ``read_for`` directly (API-4), not through this route.
_PLANNED = "API-4: the chat tools call read_for directly, not this route."

CONNECTIONS_DOOR = App(
    id="connections",
    name="API connections",
    reach="The class A reads of the API connections that the member may use.",
    pane="/integrations",
    feature="integrations",
    router="gateway.routes.api_connections",
    routes=(
        Route("POST", "/connections/api/{name}/read", "", "A", planned=_PLANNED,
              off_door=_OFF_DOOR, sandbox=True, sandbox_post_read=True),
    ),
)

__all__ = ["CONNECTIONS_DOOR"]
