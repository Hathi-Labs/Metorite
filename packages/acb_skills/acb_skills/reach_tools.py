"""The pause of the nudges, from the chat (NDG-6, task 7008).

Spec: ``project-docs/specs/proactive_reach.md`` §19.4. :func:`pause_nudges` sends
the SAME routes that the chat header sends through its BFF (``GET`` and ``PUT
/reach/pause``), as the verified member of the run. It adds no rule of its own:
the route computes the end of the pause and holds the cap of 24 hours. It takes
no member and no org (R5).

The rules are those of ``home_tools``, and this module uses its helpers: a run with
no verified member and a shared room change nothing, and a card shows only where
``egress.write_must_show_card`` says so.

**Dark.** Only the orchestrator holds the tool, in its ``core_tools``, for an org
on ``REACH_PAUSE_ORGS`` (:func:`pause_tool_on`). Fence:
``tests/unit/test_reach_tools.py``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded

from acb_skills import home_tools
from acb_skills.tool_annotations import annotate

_log = get_logger("acb_skills.reach_tools")

PATH = "/reach/pause"
RESUME = "resume"
STATUS = "status"
#: Each length of the route, and its words.
LENGTHS: dict[str, str] = {
    "30m": "for 30 minutes", "1h": "for 1 hour", "2h": "for 2 hours",
    "tomorrow": "until 09:00 tomorrow",
}
CHOICES = (*LENGTHS, RESUME, STATUS)

NO_MEMBER = (branded("Nothing changed. Metorite could not confirm who asked in this chat. "
             "Pause from the chat header in the Metorite web app."))
SHARED_ROOM = ("Nothing changed. A shared room cannot pause your nudges. Ask in your own "
               "chat.")
BAD_LENGTH = f"The length must be one of: {', '.join(CHOICES)}. Nothing changed."
OFF = "The pause is not on for your organization yet. Nothing changed."
STILL_COME = "Your own reminders and the alerts that you asked for still come."


def pause_tool_on(org: object) -> bool:
    """True when the orchestrator holds :func:`pause_nudges` for *org*. The one
    reader of ``REACH_PAUSE_ORGS`` is ``gateway.reach.flags.pause_allowed``. The
    caller passes the bound tenant of the run. A fault gives False."""
    try:
        from gateway.reach.flags import pause_allowed

        return pause_allowed(str(org or "").strip() or None)
    except Exception:
        return False


def _clock(value: Any) -> str:
    """The end of a pause in words. The route gives the zone of the member."""
    try:
        end = datetime.fromisoformat(str(value))
    except ValueError:
        return "the time you chose"
    return f"{end:%H:%M} on {end:%A} {end.day} {end:%B}"


def _state(data: dict[str, Any]) -> dict[str, Any]:
    """The answer. With no pause it never says "nudges are on": the member may have
    given no yes to WhatsApp, or sent STOP (WN-1)."""
    until = data.get("paused_until")
    message = (f"Nudges are paused until {_clock(until)}. {STILL_COME}" if until
               else "No pause runs.")
    return {"ok": True, "paused_until": until, "message": message}


@annotate(read_only=False, idempotent=True, open_world=False)
async def pause_nudges(length: str) -> dict[str, Any]:
    """Pause the member's own nudges: the pushes and the WhatsApp messages that
    Metorite sends first. Use it for "do not disturb me", "pause my
    notifications" or "resume".

    length is one of: 30m, 1h, 2h, tomorrow (until 09:00 tomorrow), resume (end
    the pause now) or status (only read it). The member's own reminders still
    come. After the pause, one message says what waits.
    """
    choice = str(length or "").strip().lower()
    if choice not in CHOICES:
        return home_tools._fail(BAD_LENGTH)
    member = home_tools._member()
    if not member:
        return home_tools._fail(NO_MEMBER)
    if not home_tools._solo_run():
        return home_tools._fail(SHARED_ROOM)
    status, data = await home_tools._send("GET", PATH, member)
    if status != 200 or not isinstance(data, dict):
        return home_tools._route_fail(status, data, "read")
    if data.get("available") is not True:
        return home_tools._fail(OFF)
    if choice == STATUS:
        return _state(data)
    if await home_tools._must_ask():
        from acb_common.card_body import card_body

        act = ("Resume the nudges now" if choice == RESUME
               else f"Pause the nudges {LENGTHS[choice]}")
        context = str(card_body(branded("Approve to change when Metorite may reach you. Reject to "
                                        "keep it as it is."),
                                [("act", f"{act}. {STILL_COME}")]))
        decision = await home_tools._decide("Change the pause of your nudges?", context, member)
        if decision != "approved":
            return home_tools._fail(f"The pause did not change. The decision was {decision}.",
                                    decision=decision)
    status, data = await home_tools._send(
        "PUT", PATH, member, body={"length": None if choice == RESUME else choice})
    if status == 404:
        return home_tools._fail(OFF, status=status)
    if status != 200 or not isinstance(data, dict):
        return home_tools._route_fail(status, data, "save")
    _log.info("reach_tools.pause", length=choice)
    return _state(data)


#: The tools of Reach in the chat, core tools of the orchestrator.
REACH_TOOLS = (pause_nudges,)

__all__ = ["REACH_TOOLS", "pause_nudges"]
