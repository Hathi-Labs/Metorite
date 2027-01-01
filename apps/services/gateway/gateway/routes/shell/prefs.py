"""GET and PUT /shell/feed/prefs — My Day's feed preferences (WS-58 MD-2d).

Spec: ``project-docs/specs/my_day_feed.md`` §13.3 and §16 MD-2d. The column
is ``user_settings.my_day_prefs`` (migration 259). It holds these keys, and
any other key is a 422:

=================  ==========================================================
Key                Value
=================  ==========================================================
``mutes``          A list of feed kinds, 20 at most (§6.6). The feed reads it
                   for an org in ``MY_DAY_LEARN_ORGS`` (LOOP-4a,
                   ``state.learned``). A mute never changes the bell, and a
                   needs card goes to Later at worst. The reach loop, the
                   briefs and the chat brief read the same feed, so a muted
                   kind leaves them too. A muted needs card in Later is no
                   interrupt and is in no brief. LOOP-5 owns the rest.
``open_in_app``    A list of feed kinds, 20 at most (§11.2 rule 4). MD-8
                   reads it.
``corrections``    The member's lines for ``decide``, newest first: 10 at
                   most, 300 characters each, 1,500 in all (§10.5). MD-6b
                   reads it.
``rule_mutes``     A list of exception rule ids, one row of
                   ``reach.exceptions.RULES`` each (BR-5, ``core_brief.md``
                   §6). A muted rule matches nothing. Reach reads it through
                   :func:`muted_rules`. A mute never changes the feed.
``block_notify``   A boolean (BR-5 slice 2b-2, ``core_brief.md`` §9 Q8 "One
                   setting"). True marks every ``block_soon`` card with
                   ``notify_me``, so exception rule 3 may fire. Reach reads
                   it through :func:`block_notify`. It never changes the feed.
``setup``          The state of the Get started card (OB-1b, ``onboarding.md``
                   §7.2): ``{hidden_at, done_seen_at, skipped}``. The two
                   times are an ISO time with an offset, or null. ``skipped``
                   maps a step id of ``gateway.setup_status.REGISTRY`` to the
                   time of the skip, 20 entries at most. An unknown step id,
                   a time with no offset and an unknown field are a 422.
                   ``setup_status`` reads ``skipped``. The card reads all
                   three.
                   ``snoozed_until`` (SH-12a) maps a step id to the time that a
                   snooze ends. Only the one-item change writes it, and a
                   whole-key PUT of ``setup`` keeps it.
``calendar_offer_  The calendar offers that the member put off with "Later"
later``            (CE-10h, task 5908): a list of ``provider:address``, 20 at
                   most, lower case. The provider is ``google`` or
                   ``outlook``. The mail sidebar and the Calendar page hide
                   the one-line offer while each offer is in the list. The
                   mailbox menu and Calendar settings ignore it.
``team_digest_     A boolean (CH-TEAM-3a, ``whatsapp_assistant_channel.md``
line_off``         §19.3 CH-TEAM-3, Q-CHT-5). True leaves the member's own
                   line out of each team digest. The digest reads it through
                   :func:`digest_lines_off`. One truthy value under any
                   spelling of the address hides the line, so a write puts
                   the value under each spelling. A read error hides each
                   line. It never changes the feed.
=================  ==========================================================

**One key of the answer is not stored** (CH-TEAM-3c-1). The GET adds
``team_digest_open: true`` when the team standup can post in the org of the
session (:func:`team_digest_open`). My Profile draws the
``team_digest_line_off`` switch only then. In any other org the key is absent,
so the answer does not change. The PUT never takes it. In such an org the GET
also gives ``team_digest_line_off: true`` when the digest reads the line as off
under another spelling of the address.

A kind is a row of ``feed_rank.BASE``, the one table of the feed's kinds.
Each kind that a provider of ``needs.REGISTRY`` gives is in it, and so is
each MD-3 kind whose provider is dark or not built yet (WS-58 MD-3c,
``my_day_feed.md`` §5.9). The write is strict and the read is lenient, as
``routes/admin/me.py`` does for the shell layout: a kind that leaves the
table drops from the read.

**One key at a time.** The body is ``{key, value}``. The server merges that
one key into the column with ``jsonb_set``, and never replaces the column.
So a save of ``mutes`` keeps ``corrections``, and a layout save through
``PUT /auth/me/shell`` keeps both, because that write changes
``shell_prefs`` only.

**One item of ``setup`` at a time** (SH-12a, ``personalization.md`` §18.15 e).
The same PUT takes ``{key: "setup", change: {field, item, value}}``. ``field``
is ``hidden_at``, ``done_seen_at``, ``skipped`` or ``snoozed_until``. The last
two take an ``item``, a step id. A null ``value`` clears the mark, the skip or
the snooze. A snooze ends in the future, at most 366 days ahead. One statement
merges the change on the locked row, so two writes at the same time lose
nothing. A clear of a skip or a snooze also clears it under each other
spelling of the address, because ``setup_status`` reads each spelling. A
whole-key PUT of ``setup`` replaces its three fields and keeps
``snoozed_until``, so a stale browser tab wipes no snooze.

**A member with no settings row.** The PUT makes the row, and the new row
carries the calendar seed (``_seed_from_work_schedule``), exactly as
``me.py`` ``_write_shell`` does. ``/tasks/settings`` reads "no row" as
"seed from the People schedule" (D-PC-16), so the calendar opens on the
same hours after the first preference save.

The member comes from the session and the tenant from the bound session,
never from the body (R5, R11). The routes need no feature, as
``/auth/me/shell`` needs none. Fences: ``tests/unit/test_my_day_prefs.py``
and ``tests/unit/test_my_day_prefs_r8.py``.
"""

from __future__ import annotations

import contextlib
import json
import logging
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from fastapi import Body, Depends, HTTPException
from gateway.db import tenant_session as _tenant_session
from gateway.routes.shell import cache, feed_rank
from gateway.routes.shell import feed as _feed  # noqa: F401  (registers the feed kinds)
from gateway.routes.shell.search import router
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

logger = logging.getLogger(__name__)

#: The keys of ``my_day_prefs``: three of §16 MD-2d, and ``hide_push_details``
#: (WS-66 RE-9a), a boolean.
PREF_KEYS: tuple[str, ...] = ("mutes", "open_in_app", "corrections", "hide_push_details",
                              "push_prompt", "rule_mutes", "block_notify", "setup",
                              "calendar_offer_later", "team_digest_line_off")
#: The longest list of kinds that ``mutes`` and ``open_in_app`` take.
MAX_KINDS = 46
#: The most lines that ``corrections`` takes.
MAX_CORRECTIONS = 10
#: The longest correction line.
CORRECTION_MAX = 300
#: The most characters of all the corrections together (§10.5).
CORRECTIONS_CLIP = 1_500


def feed_kinds() -> frozenset[str]:
    """Every kind of the feed: the rows of ``feed_rank.BASE`` (§4.4, §5.9).
    A registered provider gives only these kinds, so a member may mute a
    kind before its provider is listed in ``MY_DAY_PROVIDERS``. 20 kinds
    after MD-3, 21 after WS-53 CRM-Q28 added ``digest_ready``, 22 after
    WS-53 CRM-Q32-4 added ``crm_open_questions``, 23 after WS-61 KB-9a
    added ``kb_gap``, 25 after WS-61 KB-9b added ``doc_needs_review``
    and ``doc_shared_with_me``, 26 after KB-9b slice 2 added
    ``source_sync_failed``, and 29 after WS-66 RM-2 added the three
    reminder kinds, 30 after WS-ALN ALN-2b added ``decision``, and 31 after
    WS-55 EA-18c added ``agent_questions``, 32 after AO-2 added
    ``provider_alert``, 33 after WS-STU I8b-1b added ``connection_ask``,
    34 after IDLE-6d added ``idle_work``, 35 after STU-E9c-1 added
    ``timer_soon``, 36 after WS-STU I10a-2b added ``connection_broken``,
    37 after CRM-FORMS S8 added ``form_record``, 38 after LCJ-5 added
    ``connection_attention``, and 39 after PW-1 added ``followup_offer``,
    40 after CRM-M7 item 3 added ``deals_waiting``, 41 after CSY-12
    added ``server_down``, 42 after ORG-USAGE-4a added ``usage_week``,
    43 after BRAIN-11 added ``record_late``, 44 after WN-5 added
    ``email_notify``, 45 after NDG-2 added ``agent_ask_expired``, and 46 after
    WN-6 added ``whatsapp_invite``, which is ``MAX_KINDS``
    (§5.9 item 10.6: a ticket that adds a kind raises the cap)."""
    return frozenset(feed_rank.BASE)


def _unique(values: list[str]) -> list[str]:
    seen: list[str] = []
    for v in values:
        if v not in seen:
            seen.append(v)
    return seen


def _kinds(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("the value is a list of kinds")
    if len(value) > MAX_KINDS:
        raise ValueError(f"at most {MAX_KINDS} kinds")
    kinds = feed_kinds()
    unknown = sorted({v for v in value if v not in kinds})
    if unknown:
        raise ValueError(f"unknown kind: {', '.join(unknown)[:200]}")
    return _unique(value)


def _corrections(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("the value is a list of lines")
    if len(value) > MAX_CORRECTIONS:
        raise ValueError(f"at most {MAX_CORRECTIONS} lines")
    lines = [v.strip() for v in value]
    for line in lines:
        if not line:
            raise ValueError("a line is empty")
        if len(line) > CORRECTION_MAX:
            raise ValueError(f"a line is longer than {CORRECTION_MAX} characters")
        # A line goes into a `decide` prompt. Postgres stores no NUL, and
        # jsonb refuses a lone surrogate (a JS `slice()` through an emoji).
        if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in line):
            raise ValueError("a line holds a control character or a lone surrogate")
    if sum(len(line) for line in lines) > CORRECTIONS_CLIP:
        raise ValueError(f"the lines hold more than {CORRECTIONS_CLIP} characters")
    return lines


def _flag(value: Any) -> bool:
    # A strict bool: `1`, "true" and null are refused, so the stored value
    # is never a string that reads as true by accident (WS-66 RE-9a).
    if not isinstance(value, bool):
        raise ValueError("the value is true or false")
    return value


#: The time fields of ``push_prompt`` (OB-8, ``calendar_events_reminders.md``
#: section 10.4 item 5).
PUSH_PROMPT_TIMES = ("snoozed_until", "last_shown_at", "denied_seen_at")
#: How far ahead ``snoozed_until`` may reach.
PUSH_PROMPT_MAX_SNOOZE = timedelta(days=366)


def _prompt_time(value: Any) -> datetime | None:
    """A time with an offset, or None when the value is not one."""
    if not isinstance(value, str) or len(value) > 64:
        return None
    # `fromisoformat` takes ANY character between the date and the time, a NUL
    # too, and jsonb refuses a NUL. So a client gets a 422 and not a 503.
    if not value.isprintable():
        return None
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo is not None and when.utcoffset() is not None else None


def _push_prompt(value: Any) -> dict[str, Any]:
    """The state of the chat's push sheet: an object. An unknown field
    drops. A time with no offset is refused, and so is a ``snoozed_until``
    more than 366 days ahead. ``never`` is a strict boolean."""
    if not isinstance(value, dict):
        raise ValueError("the value is an object")
    out: dict[str, Any] = {}
    for key in PUSH_PROMPT_TIMES:
        if key not in value or value[key] is None:
            continue
        when = _prompt_time(value[key])
        if when is None:
            raise ValueError(f"{key} is a time with an offset")
        if key == "snoozed_until" and when > datetime.now(UTC) + PUSH_PROMPT_MAX_SNOOZE:
            raise ValueError("snoozed_until is more than 366 days ahead")
        out[key] = value[key].strip()
    if "never" in value:
        out["never"] = _flag(value["never"])
    return out


#: The most skip marks that ``setup`` takes. The registry is smaller, so the
#: cap only stops a body that is all padding.
SETUP_MAX_SKIPPED = 20


def setup_step_ids() -> frozenset[str]:
    """The ids of the setup steps of a member: the ``start`` rows of
    ``setup_status.REGISTRY``. A company row has its own store (SH-12)."""
    from gateway.setup_status import START, rows_of

    return frozenset(s.id for s in rows_of(START))


def _setup_time(key: str, value: Any) -> str | None:
    """A time with an offset as the member sent it, or None for null."""
    if value is None:
        return None
    if _prompt_time(value) is None:
        raise ValueError(f"{key} is a time with an offset, or null")
    return value.strip()


def _setup(value: Any) -> dict[str, Any]:
    """The Get started card's state (OB-1b). Strict: an unknown field, an
    unknown step id, a time with no offset and too many marks are refused."""
    if not isinstance(value, dict):
        raise ValueError("the value is an object")
    unknown = sorted(k for k in value if k not in ("hidden_at", "done_seen_at", "skipped"))
    if unknown:
        raise ValueError(f"unknown field: {', '.join(map(str, unknown))[:200]}")
    out: dict[str, Any] = {
        "hidden_at": _setup_time("hidden_at", value.get("hidden_at")),
        "done_seen_at": _setup_time("done_seen_at", value.get("done_seen_at")),
    }
    skipped = value.get("skipped", {})
    if skipped is None:
        skipped = {}
    if not isinstance(skipped, dict):
        raise ValueError("skipped is a map of step id to time")
    if len(skipped) > SETUP_MAX_SKIPPED:
        raise ValueError(f"at most {SETUP_MAX_SKIPPED} skipped steps")
    ids = setup_step_ids()
    marks: dict[str, str] = {}
    for step, when in skipped.items():
        if step not in ids:
            raise ValueError(f"unknown step: {str(step)[:80]}")
        stamp = _setup_time("skipped", when)
        if stamp is None:
            raise ValueError("a skipped step holds a time")
        marks[step] = stamp
    out["skipped"] = marks
    return out


def rule_ids() -> frozenset[str]:
    """The ids of the exception rules: the rows of ``exceptions.RULES``."""
    from gateway.reach import exceptions

    return frozenset(r.id for r in exceptions.RULES)


def _rule_mutes(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("the value is a list of rule ids")
    ids = rule_ids()
    if len(value) > len(ids):
        raise ValueError(f"at most {len(ids)} rules")
    unknown = sorted({v for v in value if v not in ids})
    if unknown:
        raise ValueError(f"unknown rule: {', '.join(unknown)[:200]}")
    return _unique(value)


#: The most offers that ``calendar_offer_later`` holds (CE-10h).
OFFER_LATER_MAX = 20
#: The providers of a calendar offer (``calendarConnections.PROVIDERS``).
OFFER_PROVIDERS = ("google", "outlook")


def _offer_key(v: Any) -> str | None:
    """``provider:address`` in lower case, or None when it is not one."""
    if not isinstance(v, str) or len(v) > 340:
        return None
    provider, sep, address = v.strip().lower().partition(":")
    if not sep or provider not in OFFER_PROVIDERS:
        return None
    if address.count("@") != 1 or any(c.isspace() or unicodedata.category(c) == "Cc" for c in address):
        return None
    local, _, domain = address.partition("@")
    return f"{provider}:{address}" if local and domain else None


def _offer_later(value: Any) -> list[str]:
    """The offers put off with "Later" (CE-10h): strict on write."""
    if not isinstance(value, list):
        raise ValueError("the value is a list of provider:address")
    if len(value) > OFFER_LATER_MAX:
        raise ValueError(f"at most {OFFER_LATER_MAX} offers")
    out: list[str] = []
    for v in value:
        key = _offer_key(v)
        if key is None:
            raise ValueError("each offer is provider:address, with google or outlook")
        out.append(key)
    return _unique(out)


_CLEAN = {"mutes": _kinds, "open_in_app": _kinds, "corrections": _corrections,
          "hide_push_details": _flag, "push_prompt": _push_prompt,
          "rule_mutes": _rule_mutes, "block_notify": _flag, "setup": _setup,
          "calendar_offer_later": _offer_later, "team_digest_line_off": _flag}


class PrefPut(BaseModel):
    """What ``PUT /shell/feed/prefs`` accepts: one key and its whole value."""

    model_config = ConfigDict(extra="forbid")

    key: Literal["mutes", "open_in_app", "corrections", "hide_push_details", "push_prompt",
                 "rule_mutes", "block_notify", "setup", "calendar_offer_later",
                 "team_digest_line_off"]
    value: Any

    @model_validator(mode="after")
    def _value(self) -> PrefPut:
        self.value = _CLEAN[self.key](self.value)
        return self


#: The fields of ``setup`` that one change may write. The first two are one mark
#: each. The last two are a map with one entry for each step.
SETUP_MARKS = ("hidden_at", "done_seen_at")
SETUP_ITEM_FIELDS = ("skipped", "snoozed_until")


class SetupChange(BaseModel):
    """One change of one field of ``setup`` (SH-12a)."""

    model_config = ConfigDict(extra="forbid")

    field: Literal["hidden_at", "done_seen_at", "skipped", "snoozed_until"]
    item: str | None = None
    #: A time with an offset, or null to clear. It has no default, so a body
    #: that forgets it never clears a mark.
    value: Any

    @model_validator(mode="after")
    def _check(self) -> SetupChange:
        # No input in a message: a lone surrogate in it cannot be encoded.
        if self.field in SETUP_ITEM_FIELDS:
            if self.item not in setup_step_ids():
                raise ValueError("item is a step id")
        elif self.item is not None:
            raise ValueError("this field takes no item")
        self.value = _setup_time(self.field, self.value)
        if self.field == "snoozed_until" and self.value is not None:
            now = datetime.now(UTC)
            when = _prompt_time(self.value)
            if not now < when <= now + PUSH_PROMPT_MAX_SNOOZE:
                raise ValueError("snoozed_until is in the future, at most 366 days ahead")
        return self


class SetupChangePut(BaseModel):
    """The other body of ``PUT /shell/feed/prefs``: one change of ``setup``."""

    model_config = ConfigDict(extra="forbid")

    key: Literal["setup"]
    change: SetupChange


def stored_prefs(raw: Any) -> dict[str, Any]:
    """A stored value, as the routes answer it. A key that is absent stays
    absent. Lenient on purpose: a kind that left the registry, or a value of
    the wrong shape, drops from the answer rather than fail the read."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    kinds = feed_kinds()
    for key in ("mutes", "open_in_app"):
        v = raw.get(key)
        if isinstance(v, list):
            out[key] = _unique([x for x in v if isinstance(x, str) and x in kinds])[:MAX_KINDS]
    v = raw.get("corrections")
    if isinstance(v, list):
        out["corrections"] = [x for x in v if isinstance(x, str)][:MAX_CORRECTIONS]
    v = raw.get("rule_mutes")
    if isinstance(v, list):
        ids = rule_ids()
        out["rule_mutes"] = _unique([x for x in v if isinstance(x, str) and x in ids])
    for key in ("hide_push_details", "block_notify", "team_digest_line_off"):
        if isinstance(raw.get(key), bool):
            out[key] = raw[key]
    if isinstance(raw.get("push_prompt"), dict):
        # A stored object that fails the check drops from the answer, as a
        # stale kind does. The member sees the sheet again.
        with contextlib.suppress(ValueError):
            out["push_prompt"] = _push_prompt(raw["push_prompt"])
    v = raw.get("calendar_offer_later")
    if isinstance(v, list):
        out["calendar_offer_later"] = _unique(
            [k for k in (_offer_key(x) for x in v) if k])[:OFFER_LATER_MAX]
    if isinstance(raw.get("setup"), dict):
        # Same rule: a stored object that fails the check drops, and the card
        # shows again. An unknown step id in a stored mark drops alone.
        ids = setup_step_ids()
        stored = raw["setup"]
        # The read drops a field that it does not know, so a later slice may add
        # one and an older gateway still shows the known fields. The write stays strict.
        clean = {k: stored[k] for k in ("hidden_at", "done_seen_at") if k in stored}
        if isinstance(stored.get("skipped"), dict):
            clean["skipped"] = {k: v for k, v in stored["skipped"].items() if k in ids}
        with contextlib.suppress(ValueError):
            out["setup"] = _setup(clean)
            snoozed = _stored_snoozes(stored.get("snoozed_until"), ids)
            if snoozed:
                out["setup"]["snoozed_until"] = snoozed
    return out


def _stored_snoozes(raw: Any, ids: frozenset[str]) -> dict[str, str]:
    """The stored snoozes of known steps that read as a time. A past time
    stays, because the reader of the snooze decides."""
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if k in ids and _prompt_time(v) is not None}


def _member(user: UserContext) -> str:
    """The session's address, the key that ``/tasks/settings`` writes under."""
    return getattr(user, "email", None) or ""


#: The row of this member in the BOUND tenant. The tenant predicate is beside
#: RLS, not instead of it, as in ``me.py``.
_READ_SQL = (
    "SELECT my_day_prefs FROM user_settings "
    "WHERE organization_id = {org} AND user_id = :uid"
)

#: A new row holds the one key. ``CAST`` and not ``::``, because SQLAlchemy
#: misreads a bind name next to ``::`` (``test_sql_bindparam_jsonb_cast.py``).
_NEW_PREFS = "jsonb_build_object(CAST(:pkey AS text), CAST(:pval AS jsonb))"

#: An existing row merges the one key, and keeps every other key. A stored
#: value that is not an object (NULL, or a stray scalar) counts as empty.
_MERGE_PREFS = (
    "jsonb_set(CASE WHEN jsonb_typeof(user_settings.my_day_prefs) = 'object' "
    "THEN user_settings.my_day_prefs ELSE CAST('{}' AS jsonb) END, "
    "ARRAY[CAST(:pkey AS text)], CAST(:pval AS jsonb), true)"
)


#: ``value`` when it is an object, and an empty object when it is not.
def _object(value: str) -> str:
    return (f"CASE WHEN jsonb_typeof({value}) = 'object' "
            f"THEN {value} ELSE CAST('{{}}' AS jsonb) END")


_STORED = "user_settings.my_day_prefs"
_STORED_SETUP = _object(f"{_STORED}->'setup'")

#: A whole-key PUT of ``setup`` replaces ``hidden_at``, ``done_seen_at`` and
#: ``skipped``: ``_setup`` fills the ones that the body does not send. It keeps
#: ``snoozed_until`` and each later field, which an old browser tab never
#: sends (SH-12a).
_MERGE_SETUP_PREFS = (
    f"jsonb_set({_object(_STORED)}, ARRAY[CAST(:pkey AS text)], "
    f"({_STORED_SETUP}) || CAST(:pval AS jsonb), true)"
)


def _setup_change_sql(change: SetupChange) -> tuple[str, str]:
    """The value of a new row, and the merge into an existing row, for one
    change. The merge reads the locked row, so no write is lost.

    ⚠️ Each level is built with ``||``: ``jsonb_set`` changes nothing when a
    parent key of its path is absent. ⚠️ A clear of a mark is the JSON
    ``null``, never a SQL NULL, which would empty the column."""
    field = "CAST(:field AS text)"
    value = "CAST(:val AS jsonb)"
    if change.field in SETUP_MARKS:
        new_field, merged_field = value, value
    else:
        old_map = _object(f"{_STORED}->'setup'->{field}")
        item = "CAST(:item AS text)"
        if change.value is None:
            new_field = "CAST('{}' AS jsonb)"
            merged_field = f"({old_map}) - {item}"
        else:
            new_field = f"jsonb_build_object({item}, {value})"
            merged_field = f"({old_map}) || {new_field}"
    new_row = f"jsonb_build_object('setup', jsonb_build_object({field}, {new_field}))"
    merge = (f"({_object(_STORED)}) || jsonb_build_object('setup', "
             f"({_STORED_SETUP}) || jsonb_build_object({field}, {merged_field}))")
    return new_row, merge


#: The rows of every spelling of the address, locked in ONE order, before a
#: write that touches more than one of them. Without it, two writes from two
#: spellings each lock the row of the other first, and Postgres stops one of
#: them with a deadlock (SH-12a). A write of one row takes one lock, so it needs
#: no order.
_LOCK_SPELLINGS_SQL = (
    "SELECT user_id FROM user_settings "
    "WHERE organization_id = {org} AND lower(user_id) = lower(:uid) "
    "ORDER BY user_id FOR UPDATE"
)


#: A skip cleared, or a snooze set or cleared, under every OTHER spelling of the address, in the
#: BOUND tenant. ``setup_status`` reads each spelling, so a mark left under one
#: would keep the step skipped or snoozed. The latest snooze of the spellings
#: wins there, so a new, shorter snooze also clears the others.
_CLEAR_OTHER_SPELLINGS_SQL = (
    "UPDATE user_settings SET my_day_prefs = my_day_prefs "
    "#- ARRAY['setup', CAST(:field AS text), CAST(:item AS text)], updated_at = now() "
    "WHERE organization_id = {org} AND lower(user_id) = lower(:uid) "
    "AND user_id <> :uid "
    "AND my_day_prefs->'setup'->CAST(:field AS text)->CAST(:item AS text) IS NOT NULL"
)


#: The hide switch over EVERY spelling of the member's address, in the BOUND
#: tenant (WS-66 RE-9b, repair round 1). A row keys on the spelling of the
#: session that wrote it (``Ravi.K@acme.com``), and the reminder loop knows
#: only the lower case that ``reminders.member_email`` holds. One JSON
#: ``true`` under any spelling hides, so the read fails closed. ⚠️ Do not read
#: ONE row: a lower-case row with no key would outvote the ``true`` and put
#: the title on the lock screen. ``->`` gives NULL on a value that is not an
#: object, and ``bool_or`` skips a NULL. The shape is EA-6i's
#: ``routes/admin/agent_access_switch._READ_SQL``.
_HIDE_ANY_CASE_SQL = (
    "SELECT COALESCE(bool_or("
    "my_day_prefs -> 'hide_push_details' = CAST('true' AS jsonb)), false) "
    "FROM user_settings "
    "WHERE organization_id = {org} AND lower(user_id) = lower(:uid)"
)


#: A switch WRITTEN under every OTHER spelling of the address (task 1209).
#: The read of the switch fails closed on any ``true``, so a stale ``true``
#: under another spelling kept the switch on after the member turned it off.
#: The key is the bind ``:okey``, one of :data:`_ALL_SPELLINGS_KEYS`. The own
#: row is written by ``_write``. The shape is EA-6i's ``_SET_ALL_SQL``.
#: ``_LOCK_SPELLINGS_SQL`` runs first, so two PUTs of two spellings wait on each
#: other in one order.
_SET_OTHER_SPELLINGS_SQL = (
    "UPDATE user_settings SET my_day_prefs = jsonb_set("
    "CASE WHEN jsonb_typeof(my_day_prefs) = 'object' "
    "THEN my_day_prefs ELSE CAST('{{}}' AS jsonb) END, "
    "ARRAY[CAST(:okey AS text)], CAST(:pval AS jsonb), true), updated_at = now() "
    "WHERE organization_id = {org} AND lower(user_id) = lower(:uid) "
    "AND user_id <> :uid"
)

#: The keys whose read takes the union of every spelling, so a write puts the
#: value under each spelling (task 1209). ``hide_push_details`` reads through
#: :func:`hide_push_details` (RE-9b), and ``team_digest_line_off`` through
#: :func:`digest_lines_off` (CH-TEAM-3a).
_ALL_SPELLINGS_KEYS = frozenset({"hide_push_details", "team_digest_line_off"})


async def hide_push_details(db: Any, member: str) -> bool:
    """True when *member* turned on "Hide details on the lock screen"
    (``hide_push_details``, RE-9a) under ANY spelling of the address. Read on
    *db*, a session that the caller bound to the tenant, for the send step of
    a reminder push (RE-9b). No row, or no ``true``, is False."""
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    return bool((await db.execute(text(_HIDE_ANY_CASE_SQL.format(org=_BOUND_ORG)),
                                  {"uid": member})).scalar())


#: The rule ids that the member muted, over EVERY spelling of the address in
#: the BOUND tenant (BR-5). The union is right: a mute under any spelling
#: holds. ``jsonb_typeof`` guards the expansion, because
#: ``jsonb_array_elements_text`` raises on a value that is not an array, and
#: SQL does not promise the order of the guard and the call, so the CASE
#: keeps the call inside the guard.
_MUTED_ANY_CASE_SQL = (
    "SELECT DISTINCT rule_id FROM user_settings, "
    "LATERAL jsonb_array_elements_text("
    "CASE WHEN jsonb_typeof(my_day_prefs -> 'rule_mutes') = 'array' "
    "THEN my_day_prefs -> 'rule_mutes' ELSE CAST('[]' AS jsonb) END) AS rule_id "
    "WHERE organization_id = {org} AND lower(user_id) = lower(:uid)"
)


async def muted_rules(db: Any, member: str) -> frozenset[str]:
    """The exception rules that *member* muted (``rule_mutes``), under ANY
    spelling of the address. Read on *db*, a session that the caller bound to
    the tenant. An id that is not a rule now drops. No row is the empty set.
    A read error raises: the caller logs it and counts no mutes."""
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    rows = (await db.execute(text(_MUTED_ANY_CASE_SQL.format(org=_BOUND_ORG)),
                             {"uid": member})).all()
    return frozenset(str(r[0]) for r in rows) & rule_ids()


#: The ``block_notify`` switch over EVERY spelling of the address in the
#: BOUND tenant (BR-5 slice 2b-2). It FAILS CLOSED, unlike
#: ``_HIDE_ANY_CASE_SQL``: ``true`` here SENDS an interrupt, so a union of
#: ``true`` would keep the switch on after the member turned it off under
#: another spelling. ``bool_and`` runs over the rows that hold the key only.
#: The switch is on when each such row holds JSON ``true``. One row with any
#: other value turns it off. No row with the key is off.
_BLOCK_NOTIFY_ANY_CASE_SQL = (
    "SELECT COALESCE(bool_and("
    "my_day_prefs -> 'block_notify' = CAST('true' AS jsonb)) "
    "FILTER (WHERE my_day_prefs -> 'block_notify' IS NOT NULL), false) "
    "FROM user_settings "
    "WHERE organization_id = {org} AND lower(user_id) = lower(:uid)"
)


async def block_notify(db: Any, member: str) -> bool:
    """True when *member* asked to be told before each block starts
    (``block_notify``). Each spelling of the address that holds the key must
    hold ``true``, so one ``false`` under any spelling is off. Read on *db*, a
    session that the caller bound to the tenant. A read error raises: the
    caller logs it and counts the setting as off."""
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    return bool((await db.execute(text(_BLOCK_NOTIFY_ANY_CASE_SQL.format(org=_BOUND_ORG)),
                                  {"uid": member})).scalar())


#: The spellings of a true value that :func:`digest_line_off` reads as true.
_TRUE_WORDS = frozenset({"true", "1", "yes", "on", "y", "t"})


def digest_line_off(raw: Any) -> bool:
    """True when the stored column *raw* turns the member's digest line off
    (``team_digest_line_off``, CH-TEAM-3a).

    It fails closed for privacy: each truthy spelling hides the line. That is
    ``True``, a number that is not 0, and a word of :data:`_TRUE_WORDS` in any
    case. The write takes a strict boolean (:func:`_flag`), but a value that a
    hand-run statement wrote is read the same way. A column that is not an
    object, or has no key, keeps the line.
    """
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except ValueError:
            return False
    if not isinstance(raw, dict):
        return False
    value = raw.get("team_digest_line_off")
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in _TRUE_WORDS
    return False


#: The column under EVERY spelling of each address, in the BOUND tenant
#: (CH-TEAM-3a). The union is right, as for ``_HIDE_ANY_CASE_SQL``: one
#: truthy value under any spelling hides the line. The test is Python
#: (:func:`digest_line_off`), so a string ``"true"`` hides too.
_DIGEST_PREFS_SQL = (
    "SELECT lower(user_id) AS member, my_day_prefs FROM user_settings "
    "WHERE organization_id = {org} AND lower(user_id) = ANY(CAST(:uids AS text[]))"
)


async def digest_lines_off(db: Any, members: list[str]) -> frozenset[str]:
    """The addresses among *members*, in lower case, that turned their digest
    line off, under ANY spelling. Read on *db*, a session that the caller
    bound to the tenant, in one statement. A read error raises. The digest
    then shows no line (``team_channels/digest.py``)."""
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    wanted = sorted({str(m).strip().lower() for m in members if str(m or "").strip()})
    if not wanted:
        return frozenset()
    rows = (await db.execute(text(_DIGEST_PREFS_SQL.format(org=_BOUND_ORG)),
                             {"uids": wanted})).all()
    return frozenset(str(r[0]) for r in rows if digest_line_off(r[1])) & frozenset(wanted)


def team_digest_open(organization_id: str | None) -> bool:
    """True when a team standup can post in the org (CH-TEAM-3c-1).

    The one reader is the gate of the step ``channel.post``
    (``channel_post.org_allowed``), so the switch on My Profile and the digest
    open together. The org comes from the session. A fault gives False.
    """
    try:
        from gateway.routes.workflows.channel_post import org_allowed

        return org_allowed(organization_id)
    except Exception as exc:
        logger.warning("shell.prefs.digest_gate_failed", extra={"error": type(exc).__name__})
        return False


async def _read(db: Any, uid: str) -> Any:
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    return (await db.execute(text(_READ_SQL.format(org=_BOUND_ORG)), {"uid": uid})).first()


async def _write(db: Any, uid: str, key: str, value: Any) -> Any:
    """Merge one key, and return the stored column after the write."""
    params: dict[str, Any] = {"pkey": key, "pval": json.dumps(value)}
    if key in _ALL_SPELLINGS_KEYS:
        from gateway.routes.tasks.settings import _BOUND_ORG as _org
        from sqlalchemy import text

        await db.execute(text(_LOCK_SPELLINGS_SQL.format(org=_org)), {"uid": uid})
        await db.execute(
            text(_SET_OTHER_SPELLINGS_SQL.format(org=_org)),
            {"uid": uid, "okey": key, "pval": params["pval"]})
    merge = _MERGE_SETUP_PREFS if key == "setup" else _MERGE_PREFS
    return await _upsert(db, uid, _NEW_PREFS, merge, params)


async def _write_setup_change(db: Any, uid: str, change: SetupChange) -> Any:
    """Merge one change of ``setup``, and return the stored column after it."""
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    params: dict[str, Any] = {"field": change.field, "val": json.dumps(change.value)}
    if change.field in SETUP_ITEM_FIELDS:
        params["item"] = change.item
        if change.value is None or change.field == "snoozed_until":
            await db.execute(text(_LOCK_SPELLINGS_SQL.format(org=_BOUND_ORG)), {"uid": uid})
            await db.execute(
                text(_CLEAR_OTHER_SPELLINGS_SQL.format(org=_BOUND_ORG)),
                {"uid": uid, "field": change.field, "item": change.item})
    new_row, merge = _setup_change_sql(change)
    return await _upsert(db, uid, new_row, merge, params)


async def _upsert(db: Any, uid: str, new_row: str, merge: str,
                  params: dict[str, Any]) -> Any:
    """The one write of ``my_day_prefs``: ``new_row`` for a member with no
    settings row, and ``merge`` on an existing row, in one statement."""
    from gateway.routes.tasks.settings import _seed_from_work_schedule, upsert_settings_sql
    from sqlalchemy import text

    seed: dict[str, Any] = {}
    if await _read(db, uid) is None:
        seed = await _seed_from_work_schedule(db, uid)
    cols = ["my_day_prefs", *seed]

    def _ph(k: str) -> str:
        return new_row if k == "my_day_prefs" else f":{k}"

    sql = upsert_settings_sql(cols, _ph, update=["my_day_prefs"],
                              merge={"my_day_prefs": merge})
    row = (await db.execute(text(f"{sql} RETURNING my_day_prefs"),
                            {"uid": uid, **params, **seed})).first()
    return row[0] if row is not None else None


@router.get("/feed/prefs", summary="My Day's feed preferences (MD-2d)")
async def get_feed_prefs(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The stored preferences. A key the member never set is absent.

    A failed read answers 503, never an empty object, so a database fault
    never reads as "no mutes".

    ``team_digest_open`` is not a stored key. It is here, and true, only when
    :func:`team_digest_open` opens the org of the session.
    """
    uid = _member(user)
    if not uid:
        raise HTTPException(status_code=401, detail="Authentication required")
    standup = team_digest_open(getattr(user, "organization_id", None))
    try:
        async with _tenant_session() as db:
            row = await _read(db, uid)
            # The digest takes each spelling of the address, so the switch does.
            off = standup and uid.strip().lower() in await digest_lines_off(db, [uid])
    except Exception as exc:
        logger.warning("shell.prefs.read_failed", extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    out = stored_prefs(row[0]) if row is not None else {}
    if standup:
        out["team_digest_open"] = True
    if off:
        out["team_digest_line_off"] = True
    return out


@router.put("/feed/prefs", summary="Save one of My Day's feed preferences (MD-2d)")
async def put_feed_prefs(
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save one key, or one change of ``setup``. The other keys of the column
    do not change."""
    uid = _member(user)
    if not uid:
        raise HTTPException(status_code=401, detail="Authentication required")
    one_change = isinstance(body, dict) and "change" in body
    try:
        put = (SetupChangePut if one_change else PrefPut).model_validate(body)
    except ValidationError as exc:
        # No input in the detail: it would echo the member's own text back,
        # and a lone surrogate in it cannot be encoded, so the 422 became a 500.
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_url=False, include_context=False,
                              include_input=False),
        ) from exc
    try:
        async with _tenant_session() as db:
            stored = (await _write_setup_change(db, uid, put.change) if one_change
                      else await _write(db, uid, put.key, put.value))
    except Exception as exc:
        logger.warning("shell.prefs.write_failed", extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    # After the commit: the member's version moves, so the next feed read
    # misses (MD-5a, ``my_day_feed.md`` §8.4 item 1).
    await cache.bump_member(user.organization_id, uid)
    return stored_prefs(stored)
