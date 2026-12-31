"""The one rule of the actor stamp of a request (D-PM-36, LOG-2).

``project_management_app.md`` §3.8a.4. A member acts through something: the
chat, an outside agent, a sandbox app or a dispatched run. The stamp says it.
``acb_auth.deps.get_current_user`` binds it for each request, and
``gateway.routes.projects.core.capture_actor_via`` binds it again for a router
whose tests replace the auth dependency. Both call :func:`actor_stamp`.

The stamp is a courtesy and never a right. It decides no actor. A request with
the header ``X-Actor-Via: dispatch:x`` gets an empty stamp, because only
``UserContext.run_agent`` may name the agent of a run.
"""
from __future__ import annotations

import re

from acb_common import get_logger

from acb_auth.agent_oauth import ACTOR_VIA_PATTERN
from acb_auth.roles import UserContext

_log = get_logger("acb_auth.actor_via")

#: H-444 gap 5 (D-PM-9, ``project_management_app.md`` §6.4). The via of a
#: call of a dispatched run: ``dispatch:<agent>``. Only :func:`actor_stamp`
#: makes it, from ``UserContext.run_agent``. A header cannot, because the agent
#: comes from the user and not from ``X-Actor-Via``.
#: ``projects.core.record_activity`` then puts the agent in ``created_by`` and
#: the member in ``meta.on_behalf_of``.
DISPATCH_VIA_PREFIX = "dispatch:"

#: The one shape of a dispatch via: the prefix and a name of
#: ``acb_common.settings.RUN_AGENT_PATTERN`` (64 characters at most). It is
#: wider than :data:`ACTOR_VIA_PATTERN` for this prefix only, because a
#: registry name of 64 characters must fit.
DISPATCH_VIA_PATTERN = re.compile(r"dispatch:[a-z0-9][a-z0-9._-]{0,63}")


def actor_stamp(user: UserContext, header: str | None) -> str:
    """The stamp of a request of *user*, or ``""``. *header* is the raw
    ``X-Actor-Via``. It NEVER refuses: a bad value is dropped.

    1. SBX-3a (``agent_sandbox.md`` §12.5 decision 5): a sandbox call has the
       stamp of its ticket, and the header moves nothing.
    2. H-444 gap 5: a dispatched run has ``dispatch:<agent>``, and the header
       moves nothing.
    3. Each other request has its header, in lower case and in the shape of
       :data:`ACTOR_VIA_PATTERN`. Branch 0 has already checked the ``mcp:``
       stamp of an outside agent against its connection row.
    """
    sandbox = getattr(user, "sandbox", None)
    if sandbox is not None:
        return sandbox.stamp if ACTOR_VIA_PATTERN.fullmatch(sandbox.stamp) else ""
    agent = getattr(user, "run_agent", None)
    if isinstance(agent, str) and agent:
        stamp = f"{DISPATCH_VIA_PREFIX}{agent}"
        if DISPATCH_VIA_PATTERN.fullmatch(stamp):
            return stamp
        _log.warning("projects.dispatch_via_refused", agent=agent[:80])
        return ""
    value = header.strip().lower() if isinstance(header, str) else ""
    if value.startswith(DISPATCH_VIA_PREFIX):
        # A forged header. It would move ``created_by`` to the agent.
        return ""
    return value if ACTOR_VIA_PATTERN.match(value) else ""
