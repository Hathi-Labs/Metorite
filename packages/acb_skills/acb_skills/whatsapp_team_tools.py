"""An admin invites the team to link WhatsApp, from the chat (WN-6, task 7157).

Spec: ``project-docs/specs/proactive_reach.md`` §20.7. Two tools do what the section
"WhatsApp for the team" of the Members tab does:

* :func:`whatsapp_team` reads who linked a phone (``GET /admin/whatsapp-team``).
* :func:`invite_to_whatsapp` invites some members or everyone, after ONE card
  (``POST /admin/whatsapp-team/invites``).

The rules are those of ``org_admin_tools``, and this module uses its helpers: the
gateway decides, a member without the right gets a refusal and no card, the names of
other people are data, and only ``approved`` sends. Three rules are of the invite:

* **An invite sends no message.** It is a row under Needs you, for 7 days. The member
  links the phone and says yes or no. No tool can do either of them for a member.
* **No phone number.** No argument takes one, and no answer holds one.
* **The card is the exact list.** "Everyone" becomes the addresses that the card
  counts, so a member who joins while the card is open gets no invite.

**Dark.** Only the orchestrator holds the tools, in its ``core_tools``, for an org on
``WHATSAPP_TEAM_INVITE_ORGS`` (:func:`team_tools_on`). Fence:
``tests/unit/test_whatsapp_team_tools.py``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common.paging import first_names, paged

from acb_skills import org_admin_tools as _oa
from acb_skills.tool_annotations import annotate

__all__ = ["WHATSAPP_TEAM_TOOLS", "invite_to_whatsapp", "team_tools_on", "whatsapp_team"]

#: The gateway routes. ``test_chat_parity.py`` reads them from this source.
TEAM_PATH = "/admin/whatsapp-team"
INVITES_PATH = "/admin/whatsapp-team/invites"

#: The most addresses of one invite, as the route has it.
MAX_EMAILS = 200
#: The most addresses that the card writes out. More of them show as a count.
MAX_NAMED = 10
MAX_ROWS = 50

OFF = "The WhatsApp invite is not on for your organization yet. Nothing changed."
LINK_CLOSED = ("Members of your organization cannot link WhatsApp yet, so nobody was invited. "
               "The page Notifications must be on, and so must the WhatsApp chat or the "
               "switch \"Send to the team\" of the company number.")
NO_TARGET = ("Say who to invite: send everyone true, or the email addresses of the members. "
             "Nothing changed.")
TWO_TARGETS = "Send everyone, or a list of addresses, and not both. Nothing changed."
BAD_EMAILS = (f"emails is a list of 1 to {MAX_EMAILS} addresses of members, as the Members tab "
              "shows them. Nothing changed.")
NO_RIGHT = ("You do not hold the right to invite members in your organization, so no card shows "
            "and nothing changed. Ask an admin who holds that right.")
NOBODY = ("Nobody is left to invite. Each of them linked WhatsApp already, or got an invite in "
          "the last {days} days. Nothing changed.")
NOTE = "The block holds the active members. Members wrote the names."


def team_tools_on(org: object) -> bool:
    """True when the orchestrator holds the two tools for *org*. The one reader of
    ``WHATSAPP_TEAM_INVITE_ORGS`` is ``whatsapp_channel.flags.team_invite_on``. The
    caller passes the bound tenant of the run. A fault gives False."""
    try:
        from gateway.routes.whatsapp_channel.flags import team_invite_on

        return team_invite_on(str(org or "").strip() or None)
    except Exception:
        return False


async def _team() -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """``(answer, None)`` of the route, or ``(None, refusal)``."""
    refused = await _right_refusal()
    if refused is not None:
        return None, refused
    reply = await _oa._get(TEAM_PATH)
    if reply.status == 404:
        return None, _oa._refusal(OFF, status=404)
    if not reply.ok:
        return None, _oa._fail(reply)
    data = reply.data
    if not isinstance(data, dict) or not isinstance(data.get("members"), list):
        return None, _oa._refusal(_oa._SHAPE)
    return data, None


async def _right_refusal() -> dict[str, Any] | None:
    refused = await _oa._right_refusal(_oa.INVITE_RIGHT)
    return _oa._refusal(NO_RIGHT, status=403) if refused and refused.get("status") == 403 else refused


def _recent(row: dict[str, Any], days: int) -> bool:
    try:
        at = datetime.fromisoformat(str(row.get("invited_at") or ""))
    except ValueError:
        return False
    return at > datetime.now(UTC) - timedelta(days=days)


def _state(row: dict[str, Any], days: int) -> str:
    if row.get("linked") is True:
        return "linked"
    return "invited, not linked yet" if _recent(row, days) else "not linked"


@annotate(read_only=True, idempotent=True, open_world=False)
async def whatsapp_team(offset: int = 0, limit: int = MAX_ROWS) -> dict[str, Any]:
    """List which members of your organization linked WhatsApp, and who got an invite. For an admin."""
    try:
        data, problem = await _team()
    except _oa._Refused as exc:
        return _oa._refusal(str(exc))
    if data is None:
        return problem or _oa._refusal(_oa._SHAPE)
    from acb_skills.untrusted import UntrustedFrame

    days = int(data.get("again_days") or 7)
    rows = [r for r in data["members"] if isinstance(r, dict) and isinstance(r.get("email"), str)]
    page = paged(rows, offset, limit, default=MAX_ROWS, maximum=MAX_ROWS, noun="members")
    frame = UntrustedFrame.new()
    block = "\n".join(json.dumps(
        {"email": r["email"], "name": _oa._name(r.get("display_name")),
         "whatsapp": _state(r, days)}, ensure_ascii=False) for r in page.items)
    return {"ok": True, "rows": frame.wrap("WHATSAPP TEAM", block or "(none)"),
            "members_total": page.total,
            "linked": sum(1 for r in rows if r.get("linked") is True), "page": page.line,
            "note": frame.note(NOTE),
            **({} if data.get("open") is True else {"invites": LINK_CLOSED})}


def _targets(data: dict[str, Any], wanted: list[str] | None) -> tuple[list[str], list[str], list[str]]:
    """``(to invite, not needed, unknown)`` of *wanted*, or of everyone with None."""
    days = int(data.get("again_days") or 7)
    rows = {str(r.get("email") or "").lower(): r for r in data["members"] if isinstance(r, dict)}
    names = sorted(rows) if wanted is None else wanted
    found = [e for e in names if e in rows]
    free = [e for e in found if _state(rows[e], days) == "not linked"]
    return free, [e for e in found if e not in free], [e for e in names if e not in rows]


def _emails(raw: Any) -> list[str] | None:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_EMAILS:
        return None
    found = [_oa._email_arg(e) for e in raw]
    return None if None in found else list(dict.fromkeys(e for e in found if e))


@annotate(read_only=False, idempotent=True, open_world=False)
async def invite_to_whatsapp(emails: list[str] | None = None,
                             everyone: bool = False) -> dict[str, Any]:
    """Invite members of your organization to link their own WhatsApp, after one card.

    Send everyone true, or the email addresses of some members. Each one gets a row
    under Needs you in the app, and no message goes out. A member links the phone and
    says yes or no themselves. For an admin.
    """
    if everyone is True and emails:
        return _oa._refusal(TWO_TARGETS)
    if everyone is not True and not emails:
        return _oa._refusal(NO_TARGET)
    wanted = None if everyone is True else _emails(emails)
    if everyone is not True and wanted is None:
        return _oa._refusal(BAD_EMAILS)
    try:
        data, problem = await _team()
        if data is None:
            return problem or _oa._refusal(_oa._SHAPE)
        if data.get("open") is not True:
            return _oa._refusal(LINK_CLOSED)
        go, not_needed, unknown = _targets(data, wanted)
        if unknown:
            return _oa._refusal(_oa._NOT_IN_ORG.format(email=unknown[0]), status=404)
        if not go:
            return _oa._refusal(NOBODY.format(days=int(data.get("again_days") or 7)))
        who = ", ".join(go) if len(go) <= MAX_NAMED else f"{len(go)} members"
        rows = [("who", f"Invite: {who}"),
                ("what", "Each one gets a row in the app, for 7 days. No message goes out, and "
                         "each one links their own phone.")]
        if not_needed:
            rows.append(("skip", f"Linked or invited already: {len(not_needed)}"))
        decision, _context = await _oa._decide(
            f"Invite {len(go)} {'member' if len(go) == 1 else 'members'} to WhatsApp?", who,
            "Approve to invite them. Reject to invite nobody.", rows)
        if decision != "approved":
            return _oa._not_done(decision)
        invited: list[str] = []
        for start in range(0, len(go), MAX_EMAILS):
            sent = await _oa._send("POST", INVITES_PATH,
                                   {"emails": go[start:start + MAX_EMAILS]}, act="invite")
            if not sent.ok:
                failed = _oa._fail(sent, decision=decision)
                return ({**failed, "error": f"{len(invited)} got an invite. The rest did not."}
                        if invited else failed)
            got = sent.data.get("invited") if isinstance(sent.data, dict) else None
            invited += [str(e) for e in got] if isinstance(got, list) else []
    except _oa._Refused as exc:
        return _oa._refusal(str(exc))
    named, more = first_names(invited, MAX_NAMED)
    return {"ok": True, "decision": decision, "invited": len(invited), "emails": named, "more": more,
            "note": "They see it under Needs you. No message went out."}


#: The tools of the invite, core tools of the orchestrator.
WHATSAPP_TEAM_TOOLS = (whatsapp_team, invite_to_whatsapp)
