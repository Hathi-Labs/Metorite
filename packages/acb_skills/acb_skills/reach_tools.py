"""The pause of the nudges (NDG-6, task 7008) and the settings of a member for the
messages that Metorite starts (WN-3, task 7154), from the chat.

Spec: ``project-docs/specs/proactive_reach.md`` §19.4. :func:`pause_nudges` sends
the SAME routes that the chat header sends through its BFF (``GET`` and ``PUT
/reach/pause``), as the verified member of the run. It adds no rule of its own:
the route computes the end of the pause and holds the cap of 24 hours. It takes
no member and no org (R5).

The rules are those of ``home_tools``, and this module uses its helpers: a run with
no verified member and a shared room change nothing, and a card shows only where
``egress.write_must_show_card`` says so.

**The settings** (§20.4). :func:`reach_get_preferences` reads ``GET /reach/settings``,
and :func:`reach_set_preferences` sends the routes of the Settings pane: ``PUT
/reach/settings``, ``PUT /me/whatsapp-link/nudges`` and ``DELETE
/me/whatsapp-link/{id}``. Two rules are of the consent (§20.3):

* **Off goes at once.** "Stop sending me WhatsApp messages" shows no card, also in a
  held chat, because a stop can harm nobody.
* **On needs the member's own yes.** It ALWAYS shows one card, and the card holds the
  words of the yes. The removal of a phone shows one too.

The chat never makes a link code (owner answer 144a6c64). It names the page.

**Dark.** Only the orchestrator holds the tools, in its ``core_tools``: the pause for
an org on ``REACH_PAUSE_ORGS`` (:func:`pause_tool_on`), and the settings for an org on
``REACH_SETTINGS_ORGS`` (:func:`settings_tools_on`). Fences:
``tests/unit/test_reach_tools.py`` and ``tests/unit/test_reach_settings_tools.py``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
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


# ── The settings (WN-3) ─────────────────────────────────────────────────────

SETTINGS_PATH = "/reach/settings"
LINK_PATH = "/me/whatsapp-link"
NUDGES_PATH = "/me/whatsapp-link/nudges"
#: Where the member links a phone. ``show_in_app`` opens it. The page of the settings is
#: no nav pane, so ``show_in_app`` refuses it, and the answer of a tool links it.
LINK_PAGE = "/people/me"
SETTINGS_PAGE = "/settings/notifications"

#: Each group of kinds, as the pane names it (``notificationSettings.ts``).
GROUPS: dict[str, str] = {
    "email": "Email", "tasks": "Tasks", "calendar": "Calendar",
    "approvals": "Approvals and decisions", "agents": "Assistants", "crm": "CRM",
    "knowledge": "Knowledge", "connections": "Connections",
}
CHANNELS: dict[str, str] = {
    "whatsapp": "WhatsApp only", "app": "the app only", "both": "WhatsApp and the app",
    "none": "nowhere",
}
#: An app-only group stays in the brief (WN-11), so the card says it.
BRIEF_KEEPS = "The morning brief still names a group that comes in the app only."
MAX_LIMIT = 6
#: The names that ``use_default`` takes, and the key of the route for each.
DEFAULTS: dict[str, str] = {
    "channels": "channels", "daily_limit": "cap", "quiet_hours": "quiet",
    "brief": "brief", "brief_at": "brief_at", "hide_details": "hide",
}
_CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")

SETTINGS_OFF = ("The notification settings are not on for your organization yet. "
                "Nothing changed.")
NO_LINK = ("Your WhatsApp is not linked yet, so nothing changed. Only you can link a phone, "
           "in the app. Open My profile and tap Get my link.")
SETTINGS_MEMBER = (branded("Nothing changed. Metorite could not confirm who asked in this chat. "
                   "Open Settings, then Notifications, in the Metorite web app."))
SETTINGS_ROOM = "Nothing changed. A shared room cannot change your settings. Ask in your own chat."
NO_SETTING = "Name at least one setting to change. Nothing changed."
#: The words of the yes. Meta asks that they name the business and the messages (§20.3).
YES_WORDS = (branded("I agree that Metorite sends me WhatsApp messages about things that need "
             "me. I can send STOP at any time to end them."))
STOPPED = "WhatsApp messages are off. "
TURNED_ON = "WhatsApp messages are on. Send STOP at any time to end them. "
#: After a part of a change went through, no sentence may say that nothing changed.
PARTIAL = "The rest of the change may not be saved. Read the settings, then try the rest again."
PARTIAL_NO_LINK = ("WhatsApp is still off, because no phone is linked. Only the member can link "
                   "one, on My profile.")
CHANGED = "The settings changed while the card was open, so the card changed nothing. Ask again."
UNSURE = "The change may be saved. Read the settings before you try again."
NUDGES_OFF = "WhatsApp messages are off. They start only after you turn them on."


def settings_tools_on(org: object) -> bool:
    """True when the orchestrator holds the two settings tools for *org*. The one
    reader of ``REACH_SETTINGS_ORGS`` is ``gateway.reach.flags.settings_allowed``."""
    try:
        from gateway.reach.flags import settings_allowed

        return settings_allowed(str(org or "").strip() or None)
    except Exception:
        return False


class _Bad(Exception):
    """An argument that no route gets. The text goes back to the model."""


def _on_off(name: str, value: str, extra: tuple[str, ...] = ()) -> str | None:
    word = str(value or "").strip().lower()
    if not word:
        return None
    if word not in ("on", "off", *extra):
        raise _Bad(f"{name} must be one of: {', '.join(('on', 'off', *extra))}. Nothing changed.")
    return word


def _time_of(name: str, value: str) -> str | None:
    word = str(value or "").strip()
    if not word:
        return None
    if not _CLOCK.fullmatch(word):
        raise _Bad(f"{name} must be a 24-hour time such as 08:00. Nothing changed.")
    return word


def _names(value: str, allowed: Mapping[str, str], what: str) -> list[str]:
    found = [w.strip().lower() for w in str(value or "").split(",") if w.strip()]
    if any(w not in allowed for w in found):
        raise _Bad(f"{what} takes names from: {', '.join(allowed)}. Nothing changed.")
    return found


def _channels(only: str, channels_json: str, now: Mapping[str, Any]) -> dict[str, str]:
    """The groups to change. *only* keeps WhatsApp for its groups and takes it from
    each other group. The app stays as it is for each of them."""
    out: dict[str, str] = {}
    keep = _names(only, GROUPS, "only_on_whatsapp")
    if keep:
        for group in GROUPS:
            old = str(now.get(group) or "both")
            app = old in ("app", "both")
            new = ("both" if app else "whatsapp") if group in keep else ("app" if app else "none")
            if new != old:
                out[group] = new
    if str(channels_json or "").strip():
        try:
            given = json.loads(channels_json)
        except ValueError:
            given = None
        if not isinstance(given, dict) or not given or any(
                g not in GROUPS or c not in CHANNELS for g, c in given.items()):
            raise _Bad(f"channels_json must be a JSON object. Its keys are from: "
                       f"{', '.join(GROUPS)}. Its values are from: {', '.join(CHANNELS)}. "
                       "Nothing changed.")
        out.update(given)
    elif keep and not out:
        # Each group is that way already. The save of one is a no-op that answers.
        out[keep[0]] = str(now.get(keep[0]) or "both")
    return out


def _settings_words(data: Mapping[str, Any]) -> dict[str, Any]:
    """The settings that bind now, in the names of the tools."""
    now = data.get("effective") or {}
    wa = data.get("whatsapp") or {}
    quiet = now.get("quiet") or {}
    return {
        "whatsapp_linked": wa.get("linked") is True,
        "whatsapp_messages": "on" if wa.get("nudges") is True else "off",
        "channels": dict(now.get("channels") or {}),
        "daily_limit": now.get("cap"),
        "quiet_hours": f"{quiet.get('from')} to {quiet.get('to')}",
        "brief": "on" if now.get("brief") is True else "off",
        "brief_at": now.get("brief_at"),
        "hide_details": "on" if now.get("hide") is True else "off",
        "chosen_by_member": [name for name, key in DEFAULTS.items()
                             if (data.get("chosen") or {}).get(key) is not None],
    }


def _card_rows(body: Mapping[str, Any], act: str | None,
               phone: Mapping[str, Any] | None = None) -> list[tuple[str, str]]:
    """One line for each change, for the card."""
    rows = [("yes", YES_WORDS)] if act == "on" else []
    if act == "remove":
        hint = str((phone or {}).get("phone_hint") or "")
        which = f"your phone ending {hint}" if hint else "your linked phone"
        rows.append(("remove", f"Remove {which}. It gets no message after that."))
    if act == "off":
        rows.append(("off", "Turn WhatsApp messages off."))
    for key, value in body.items():
        if key == "channels" and isinstance(value, dict):
            rows += [(f"to_{g}", f"{GROUPS[g]}: "
                      + (CHANNELS[c] if c else "the default")) for g, c in value.items()]
            if "app" in value.values() and body.get("brief") is not False:
                rows.append(("brief_keeps", BRIEF_KEEPS))
        elif value is None:
            name = next(n for n, k in DEFAULTS.items() if k == key)
            rows.append((key, f"{name.replace('_', ' ').capitalize()}: the default"))
        elif key == "cap":
            rows.append((key, f"Daily limit: {value} on each channel"))
        elif key == "quiet":
            rows.append((key, f"Quiet hours: {value['from']} to {value['to']}"))
        elif key == "brief_at":
            rows.append((key, f"Morning brief at {value}"))
        else:
            name = "Morning brief" if key == "brief" else "Hide details on WhatsApp"
            rows.append((key, f"{name}: {'on' if value else 'off'}"))
    return rows


async def _read_settings(member: str) -> dict[str, Any]:
    """The answer of the route, or a refusal with ``ok`` false."""
    status, data = await home_tools._send("GET", SETTINGS_PATH, member)
    if status != 200 or not isinstance(data, dict):
        return home_tools._route_fail(status, data, "read")
    return data if data.get("available") is True else home_tools._fail(SETTINGS_OFF)


@annotate(read_only=True, idempotent=True, open_world=False)
async def reach_get_preferences() -> dict[str, Any]:
    """Read how Metorite may reach the member first: WhatsApp on or off, the channel
    of each group, the daily limit, quiet hours, the morning brief and hidden
    details. Use it before a change that depends on the settings of now."""
    member = home_tools._member()
    if not member:
        return home_tools._fail(SETTINGS_MEMBER)
    if not home_tools._solo_run():
        return home_tools._fail(SETTINGS_ROOM)
    data = await _read_settings(member)
    if data.get("ok") is False:
        return data
    words = _settings_words(data)
    return {"ok": True, "settings": words, "page": SETTINGS_PAGE,
            **({} if words["whatsapp_linked"] else {"link_page": LINK_PAGE})}


async def _my_phone(member: str) -> dict[str, Any]:
    """The linked phone that a removal takes, the current one first, or a refusal."""
    status, data = await home_tools._send("GET", LINK_PATH, member)
    links = data.get("links") if status == 200 and isinstance(data, dict) else None
    if links is None:
        return home_tools._route_fail(status, data, "read")
    mine = [r for r in links if isinstance(r, dict) and r.get("status") == "active"]
    mine.sort(key=lambda r: r.get("is_current") is not True)
    return mine[0] if mine else home_tools._fail(NO_LINK, open=LINK_PAGE)


def _save_fail(status: int, data: Any) -> dict[str, Any]:
    """The answer of a write that did not succeed. After a fault of the server nobody
    knows if the change is stored, so it never says "Nothing changed"."""
    if status == 0 or status >= 500:
        return home_tools._fail(UNSURE, status=status)
    return home_tools._route_fail(status, data, "save")


async def _change_whatsapp(member: str, act: str,
                           phone: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """Send the one route of *act*. None is a success. A removal takes *phone*, the
    one that the card named."""
    if act == "remove":
        gone = str((phone or {}).get("id") or "")
        status, data = await home_tools._send("DELETE", f"/me/whatsapp-link/{gone}", member)
        return None if status == 204 else _save_fail(status, data)
    status, data = await home_tools._send("PUT", NUDGES_PATH, member,
                                          body={"nudges": act == "on"})
    if status == 409:
        return home_tools._fail(NO_LINK, open=LINK_PAGE, status=status)
    if status != 200 or not isinstance(data, dict) or data.get("nudges") is not (act == "on"):
        return _save_fail(status, data)
    return None


def _body(daily_limit: int, quiet: tuple[str, str], brief: str, brief_at: str,
          hide_details: str, use_default: str, groups: bool) -> dict[str, Any]:
    """The body of ``PUT /reach/settings``, without the channels that *groups* names."""
    body: dict[str, Any] = {}
    start, end = _time_of("quiet_from", quiet[0]), _time_of("quiet_to", quiet[1])
    if (start is None) != (end is None) or (start is not None and start == end):
        raise _Bad("Quiet hours need two different times. Nothing changed.")
    if start is not None:
        body["quiet"] = {"from": start, "to": end}
    if daily_limit != -1:
        if isinstance(daily_limit, bool) or not 0 <= daily_limit <= MAX_LIMIT:
            raise _Bad(f"The daily limit is 0 to {MAX_LIMIT}. Nothing changed.")
        body["cap"] = daily_limit
    if (when := _time_of("brief_at", brief_at)) is not None:
        body["brief_at"] = when
    for name, value in (("brief", brief), ("hide_details", hide_details)):
        if (word := _on_off(name, value)) is not None:
            body[DEFAULTS[name]] = word == "on"
    for name in _names(use_default, DEFAULTS, "use_default"):
        key = DEFAULTS[name]
        if key in body or (key == "channels" and groups):
            raise _Bad(f"{name} has a value and use_default names it too. Nothing changed.")
        body[key] = dict.fromkeys(GROUPS) if key == "channels" else None
    return body


async def _card(member: str, body: Mapping[str, Any], act: str | None, done: str,
                phone: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Show the ONE card of the change. None is a yes, and else the refusal."""
    from acb_common.card_body import CardWontFit, card_body

    try:
        context = str(card_body(
            branded("Approve to change how Metorite may reach you. Reject to keep it as it is."),
            _card_rows(body, act, phone)))
    except CardWontFit:
        return home_tools._fail(done + home_tools.WONT_FIT)
    decision = await home_tools._decide(
        "Turn on WhatsApp messages?" if act == "on" else "Change your notification settings?",
        context, member)
    if decision == "approved":
        return None
    rest = "The other settings did not change." if done else "Nothing changed."
    return home_tools._fail(f"{done}{rest} The decision was {decision}.", decision=decision)


def _partial(done: str, failed: dict[str, Any]) -> dict[str, Any]:
    """*failed* as it is, or with what went through before it."""
    if not done:
        return failed
    rest = PARTIAL_NO_LINK if failed.get("status") == 409 else PARTIAL
    return {**failed, "message": done + rest}


def _channels_now(data: Mapping[str, Any]) -> dict[str, Any]:
    return dict((data.get("effective") or {}).get("channels") or {})


async def _apply(member: str, body: Mapping[str, Any], act: str | None,
                 before: Mapping[str, Any] | None, done: str,
                 phone: Mapping[str, Any] | None) -> dict[str, Any]:
    """Send a checked change. *before* holds the channels that a change of groups was
    made from, and *done* says that a stop went already."""
    groups = before is not None
    if act is not None or (body and await home_tools._must_ask()):
        refused = await _card(member, body, act, done, phone)
        if refused is not None:
            return refused
        if groups:
            # The card can wait for long, and the member can move a switch on the page.
            again = await _read_settings(member)
            if again.get("ok") is False:
                return _partial(done, again)
            if _channels_now(again) != before:
                return home_tools._fail(done + CHANGED)
    if body:
        status, data = await home_tools._send("PUT", SETTINGS_PATH, member, body=body)
        if status != 200 or not isinstance(data, dict):
            return _partial(done, _save_fail(status, data))
        done += "The settings are saved. "
    if act is not None:
        failed = await _change_whatsapp(member, act, phone)
        if failed is not None:
            return _partial(done, failed)
        done += TURNED_ON if act == "on" else "The phone is removed. "
    _log.info("reach_tools.settings", keys=sorted(body), whatsapp=act or "")
    after = await _read_settings(member)
    if after.get("ok") is False:  # a stop works also when the settings are off
        return {"ok": True, "message": done.strip()}
    words = _settings_words(after)
    if groups and act is None and words["whatsapp_messages"] == "off" and STOPPED not in done:
        done += NUDGES_OFF
    return {"ok": True, "message": done.strip(), "settings": words, "page": SETTINGS_PAGE}


@annotate(read_only=False, idempotent=True, open_world=False)
async def reach_set_preferences(
    whatsapp: str = "", only_on_whatsapp: str = "", channels_json: str = "",
    daily_limit: int = -1, quiet_from: str = "", quiet_to: str = "", brief: str = "",
    brief_at: str = "", hide_details: str = "", use_default: str = "",
) -> dict[str, Any]:
    """Change how Metorite may reach the member first. Send only what the member asked.

    whatsapp: off stops the WhatsApp messages at once. on asks the member on a card.
    remove takes the linked phone away. A phone is linked only by the member, on My
    profile. only_on_whatsapp: the groups that keep WhatsApp, and each other group
    loses it, such as "email,approvals". The groups are email, tasks, calendar,
    approvals, agents, crm, knowledge and connections. channels_json: one channel for
    each named group, such as {"crm": "none"}, with whatsapp, app, both or none. The morning brief on
    WhatsApp still names a group on app. Only none, or brief off, keeps it out.
    daily_limit: 0 to 6 interruptions a day. quiet_from and quiet_to: such as 21:00
    and 08:00. brief: on or off. brief_at: the time of the morning brief, such as
    08:00. hide_details: on or off, for the text on WhatsApp. use_default: settings to
    give back to the default, from channels, daily_limit, quiet_hours, brief, brief_at
    and hide_details. The member's own reminders always come.
    """
    member = home_tools._member()
    if not member:
        return home_tools._fail(SETTINGS_MEMBER)
    if not home_tools._solo_run():
        return home_tools._fail(SETTINGS_ROOM)
    groups = bool(str(only_on_whatsapp or "").strip() or str(channels_json or "").strip())
    now: dict[str, Any] = {}
    done = ""
    try:
        act = _on_off("whatsapp", whatsapp, ("remove",))
        body = _body(daily_limit, (quiet_from, quiet_to), brief, brief_at, hide_details,
                     use_default, groups)
        if not body and not groups and act is None:
            raise _Bad(NO_SETTING)
        if groups:
            _channels(only_on_whatsapp, channels_json, {})  # a bad name stops all of it
        if act == "off":  # §20.3: a stop waits for no read and no card
            failed = await _change_whatsapp(member, "off")
            if failed is not None:
                return failed
            act, done = None, STOPPED
        if body or groups or act is not None:
            now = await _read_settings(member)
            if now.get("ok") is False:
                return _partial(done, now)
        if groups:
            body["channels"] = _channels(only_on_whatsapp, channels_json, _channels_now(now))
    except _Bad as exc:
        return home_tools._fail(str(exc))
    if act == "on" and (now.get("whatsapp") or {}).get("linked") is not True:
        return home_tools._fail(NO_LINK, open=LINK_PAGE)
    phone = await _my_phone(member) if act == "remove" else None
    if phone is not None and phone.get("ok") is False:
        return phone
    return await _apply(member, body, act, _channels_now(now) if groups else None, done, phone)


#: The tools of Reach in the chat, core tools of the orchestrator.
REACH_TOOLS = (pause_nudges,)
SETTINGS_TOOLS = (reach_get_preferences, reach_set_preferences)

__all__ = ["REACH_TOOLS", "SETTINGS_TOOLS", "pause_nudges", "reach_get_preferences",
           "reach_set_preferences"]
