"""May this organization spend on speech-to-text now? The ONE gate (task 6836).

``LiteLLMSTT`` and ``AssemblyAISTT`` call the vendor directly, so the Console
never saw the call and never refused it. A suspended, cancelled or deleted
organization still spent the platform's money. Each caller asks this gate BEFORE
it downloads or sends any audio.

The Console owns the rule (``capabilities_of(state).can_use_ai``), and the gate
asks its door ``POST /v1/ai/allowed``. ⚠️ The gate meters nothing. The move of
these calls to the metered door is a billing change, and the owner decides it
(``projects_ai_chat.md`` §31.8).

⚠️ Do not read ``organization.registry_capabilities`` for this. Sign-in writes
it, so it is stale for a background job (``customer_console.md`` §6A.10c).

Fence: ``tests/unit/test_stt_lifecycle_gate.py``.
"""
from __future__ import annotations

from enum import StrEnum

from acb_common import get_logger

_log = get_logger("acb_stt.gate")


class SttAccess(StrEnum):
    """OPEN: spend. CLOSED: the Console said that the organization is closed.
    UNKNOWN: no usable answer. A caller that is not live audio does not spend on
    UNKNOWN, and it never tells the member that the organization is closed."""

    OPEN = "open"
    CLOSED = "closed"
    UNKNOWN = "unknown"


async def stt_access() -> SttAccess:
    """Ask for the member of the run context. Never raises, and has no cache.

    The caller binds the member first (``acb_common.job_member_scope``), because
    under the per-box deployment key the Console finds the organization from the
    member. A box with no Console wiring is OPEN only on a dev box
    (``acb_llm.routed.direct_arm_allowed``), as for a direct model call."""
    from acb_auth import console_resolve
    from acb_llm import routed, run_errors

    if not console_resolve.router_is_wired():
        return SttAccess.OPEN if routed.direct_arm_allowed() else _note("unwired")
    who = routed.run_attribution()
    try:
        status, body = await console_resolve.ai_allowed_on_console(
            member=who["member"], member_proven=who["member_proven"],
            agent=who["agent"], module_slug=who["module_slug"],
        )
    except Exception as exc:
        return _note(type(exc).__name__)
    if status == 200 and body.get("use_ai") is True:
        return SttAccess.OPEN
    if run_errors.org_is_closed(status, body):
        _log.info("stt.gate_refused", access=SttAccess.CLOSED.value)
        return SttAccess.CLOSED
    return _note(f"http_{status}")


def _note(reason: str) -> SttAccess:
    """UNKNOWN, with its reason in the log. The reason holds no body text."""
    _log.warning("stt.gate_refused", access=SttAccess.UNKNOWN.value, reason=reason)
    return SttAccess.UNKNOWN
