"""``/auth/me/assistant-profile`` — the member's assistant profile (WS-63 PZ-1).

Spec: ``project-docs/specs/personalization.md`` §4. The column is
``user_settings.assistant_profile`` (migration 294). It holds what the member
told the assistant to keep, in this shape (§4.2)::

    {"v": 1, "learning": true,
     "address": {"name", "formality", "greeting"},
     "style":   {"length", "language", "languages", "notes"},
     "aliases": [{"id", "alias", "email"}],
     "facts":   [{"id", "text", "kind", "source", "at"}]}

=========================  ===============================================
Route                      Does
=========================  ===============================================
``GET``                    The profile, or the empty profile
``PUT``                    Body ``{key, value}``, ``key`` is ``learning``,
                           ``address``, ``style`` or ``apps``. Merges that
                           one key
``POST .../facts``         Add one fact. The server sets ``id``,
                           ``source`` (``settings``) and ``at``
``PATCH .../facts/{id}``   Change the text or the kind
``DELETE .../facts/{id}``  Forget one fact
``.../aliases[/{id}]``     The same three for aliases
``DELETE``                 Forget everything. The member's words go, and
                           the app settings (``apps``) stay
``GET .../address``        ``{"name"}``, the form of address of §5.2 (PZ-4)
``GET .../export``         The whole profile as a download, JSON or text
                           (PZ-9). Read-only, and only the member's own
=========================  ===============================================

**Languages (PZ-52).** ``style.languages`` is an ordered list of at most 6
BCP 47 tags. ``style.language`` stays and always holds the first tag, so an
old client that sends only ``language`` still works and reads a list of one.
``acb_common.assistant_profile._clean_style`` is the one check.

**The shape follows** ``routes/shell/prefs.py``. The write is strict and the
read is lenient: a stored key or item of the wrong shape drops from the
answer. A PUT merges ONE key with ``jsonb_set`` and never replaces the
column, so a layout save (``PUT /auth/me/shell``) and a My Day save keep the
profile, and the profile keeps them.

**A fact or an alias changes in ONE statement.** The add appends inside the
upsert, and an edit or a delete rebuilds the list with ``jsonb_agg`` inside
the ``UPDATE``. The row lock of that statement serialises two writes of one
member, so a concurrent add loses nothing. No route reads the list in one
statement and writes it in a second.

**The caps** (§4.2). Each cap is a 422 that names the cap. The count caps and
the 6,000-character budget of the whole profile are checked on the stored
value that the write returns, inside the same transaction. A write that
breaks one raises, and ``tenant_session`` rolls it back.

**Aliases.** The address must be a person or a member of the bound org,
who has not left (PZ-5). ``assistant_profile_people.email_in_org`` is the one
check, in the same session as the write. An address outside the org is a
422, :data:`OUTSIDE_ORG`. The check needs no feature, because the member
typed the address and the answer is only yes or no.

**The app settings** (``apps``, ``personalization.md`` §12.6). A PUT of
``apps`` takes ``{<app>: {<key>: <value>}}`` for ONE app that
``acb_common.assistant_profile.APP_PREFERENCES`` declares, and merges those
keys into ``apps.<app>``. ``clean_app_prefs`` is the strict check: a bool
key takes a bool, and a time takes ``HH:MM`` from 00:00 to 23:59. The GET
answers ``apps``, the preferences of each declared app over its defaults.
They are settings, not the member's words, so forget-all keeps them, the
6,000-character budget leaves them out, and a chat write cannot set them.
The brief's ``enabled``, ``brief_time`` and ``closeout_time`` are the first
(WS-BRIEF BR-2a-1).

**A member with no settings row.** The first write makes the row with the
calendar seed (``_seed_from_work_schedule``), exactly as ``prefs.py`` does.

**A write from the chat** (PZ-6a, §5.5). The four profile tools of
``acb_skills.profile_tools`` send ``X-Profile-Via: chat`` or ``whatsapp``.
The header can only restrict or label, and never widen. With it, a write
refuses with 409 ``learning_off`` when the stored ``learning`` is false, a
PUT of ``learning`` itself is a 422, and a new fact takes the header as its
``source``. Without it, a write is a Settings write and ignores ``learning``.
Any other value of the header is a 422. The web relay does not forward it.

**A concern** (PZ-54, ``personalization.md`` §20.1). The kind ``concern``
is what the member worries about, or asks Metorite to watch. Only the
offer card of the web chat writes one: ``X-Profile-Via: chat`` and
``X-Profile-Offer: 1``, while ``ASSISTANT_PROFILE_CONCERNS_ORGS`` names the
session's org (``concerns_for``). The relay builds its own headers, so a
browser cannot send either one. A Settings write, a WhatsApp write and a
PATCH are a 422. A PATCH never makes a concern. Only the member's own text
edit in Settings changes a stored concern ("What I watch", PZ-55): no
``X-Profile-Via``, no agent, sandbox or run in the session, and the text only.
A chat PATCH never changes one, and an undo never brings one back. A DELETE and Forget all remove one. Off, a concern is a 422
as before PZ-54, byte for byte. Only the member's own GET and export show a
concern. The block drops it (``without_concerns``). Fences:
``tests/unit/test_assistant_profile.py`` and
``tests/unit/test_assistant_profile_concern_r8.py`` (R8).

**A delete from the chat** (PAR-14, ``chat_parity.md`` §6.2). Forget all,
the interview reset, the reset of one area and the two summary deletes take
``X-Profile-Via`` only through :func:`_chat_delete`. The call must be
``X-Profile-Via: chat`` with ``X-Profile-Offer: 1``, the yes of the ONE card
of ``profile_tools.profile_delete``, while
``ASSISTANT_PROFILE_CHAT_DELETES_ORGS`` names the session's org
(``chat_deletes_for``). Any other chat call of the five routes is a 422, as
before PAR-14. No other route reads the yes for a delete.

The member comes from the session and the tenant from the bound session,
never from the body (R5, R11). Each body forbids an extra field. The routes
need no feature, as ``/auth/me/shell`` needs none. The routes take no flag.
The per-turn block of PZ-2 reads the profile behind
``ASSISTANT_PROFILE_ENABLED``. The shape, the caps and the lenient read are
``acb_common.assistant_profile``, the one parser. Fences:
``tests/unit/test_assistant_profile.py`` and
``tests/unit/test_assistant_profile_r8.py`` (R8).
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from acb_auth import UserContext, get_current_user

# The shape, the caps and the lenient read live in ONE parser, which the
# executor's per-turn block reads too (WS-63 PZ-2). This module keeps the
# models, the write SQL and the routes.
from acb_common import celebrations
from acb_common.assistant_profile import (  # noqa: F401 — re-exported names
    ALIAS_MAX,
    ALIASES_MAX,
    APP_PREFERENCES,
    APP_ROW_SQL_TEMPLATE,
    AREAS,
    CONCERN,
    EMAIL_MAX,
    FACT_KINDS,
    FACT_MAX,
    FACT_SOURCES,
    FACTS_MAX,
    FORMALITY,
    GREETING,
    INTERVIEW_STATES,
    LANGUAGE_MAX,
    LAST_CHANGE,
    LENGTH,
    NAME_MAX,
    NO_ANSWER,
    NO_ANSWER_TEXT,
    NOTE_MAX,
    NOTES_MAX,
    PLAIN_FACT_KINDS,
    PROFILE_MAX,
    PROFILE_VERSION,
    PUT_KEYS,
    UNDO_WINDOW_S,
    _as_dict,
    _choice,
    _clean_address,
    _clean_style,
    _email,
    _lenient,
    _object,
    _stored_alias,
    _stored_fact,
    _stored_keys,
    _text,
    apply_interview_mark,
    area_has_answer,
    chat_deletes_for,
    clean_app_prefs,
    concerns_for,
    empty_profile,
    mark_changed,
    may_ask,
    profile_size,
    put_areas,
    stored_app_prefs,
    stored_profile,
)
from fastapi import Body, Depends, Header, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from gateway.assistant_summaries import (
    clear_for_member,
    clear_one_for_member,
    list_for_member,
)
from gateway.db import tenant_session as _tenant_session
from gateway.routes.admin.me import me_router
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

logger = logging.getLogger(__name__)

#: The most chat summaries that Settings lists (the store caps at the same 50).
SUMMARIES_MAX = 50

#: The kinds of a plain fact (``PLAIN_FACT_KINDS``). A concern is not one of
#: them: :class:`ConcernIn` takes it, from the offer card only (PZ-54).
FactKind = Literal["about", "routine", "preference", "work", "relationship"]
#: The areas of the interview (PZ-26). ``AREAS`` is the one table.
AreaId = Literal["name", "language", "role", "goals", "good_day", "decisions", "detail",
                 "rhythm", "channels", "energy", "peeves", "people"]
InterviewState = Literal["asked", "answered", "skipped", "never"]


# ── Strict cleaning (the write) ────────────────────────────────────────────


def _clean_learning(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("learning is true or false")
    return value


_CLEAN = {"learning": _clean_learning, "address": _clean_address, "style": _clean_style,
          "apps": clean_app_prefs, "celebrations": celebrations.clean_celebrations}

#: The keys that only Settings writes: a chat write of one is a 422.
SETTINGS_ONLY_KEYS = frozenset({"learning", "apps"})

#: The one preference of ``apps`` that a chat write may set (VLANG-1, task
#: 4553): ``apps.chat.voice_language``. The member says "set my voice language
#: to Hindi", and ``profile_set`` writes it. Every other key of ``apps`` stays
#: a Settings act, and so does a write of more than this one key.
CHAT_APP_KEYS = frozenset({("chat", "voice_language")})


def _chat_may_set_apps(value: Any) -> bool:
    """True when *value* (``{<app>: {<key>: ...}}``) holds ONLY keys of
    :data:`CHAT_APP_KEYS`. :func:`clean_app_prefs` already checked its shape."""
    if not isinstance(value, dict) or len(value) != 1:
        return False
    ((app, prefs),) = value.items()
    return isinstance(prefs, dict) and bool(prefs) and all(
        (app, key) in CHAT_APP_KEYS for key in prefs)


class ProfilePut(BaseModel):
    """What ``PUT /auth/me/assistant-profile`` accepts: one key, its value."""

    model_config = ConfigDict(extra="forbid")

    key: Literal["learning", "address", "style", "apps", "celebrations"]
    value: Any

    @model_validator(mode="after")
    def _value(self) -> ProfilePut:
        self.value = _CLEAN[self.key](self.value)
        return self


class FactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    kind: FactKind
    #: The interview area that this fact answers (PZ-26, §14.3).
    area: AreaId | None = None

    @field_validator("text", mode="before")
    @classmethod
    def _t(cls, v: Any) -> str:
        return _text(v, FACT_MAX, "a fact")


class ConcernIn(BaseModel):
    """A concern of the offer card (PZ-54, ``personalization.md`` §20.1).

    Only :func:`add_fact` reads it, and only through :func:`_concern_body`.
    A concern answers no interview area, so the body has no ``area``."""

    model_config = ConfigDict(extra="forbid")

    text: str
    kind: Literal["concern"]

    @field_validator("text", mode="before")
    @classmethod
    def _t(cls, v: Any) -> str:
        return _text(v, FACT_MAX, "a fact")


class InterviewMark(BaseModel):
    """What ``POST .../interview/{area}`` accepts (PZ-26)."""

    model_config = ConfigDict(extra="forbid")

    state: InterviewState


class InterviewStart(BaseModel):
    """What ``POST .../interview`` accepts (PZ-26). ``sitting`` is true when
    the member starts a sitting, and absent for a "no thanks". ``stop`` is
    true when the member says stop asking (PZ-32 repair). It writes
    ``stopped_at``. A body cannot hold both."""

    model_config = ConfigDict(extra="forbid")

    sitting: bool = False
    stop: bool = False


class FactPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    kind: FactKind | None = None
    #: The interview area that the changed fact now answers. A replace in
    #: the interview sends it, so the area can be marked ``answered``.
    area: AreaId | None = None

    @field_validator("text", mode="before")
    @classmethod
    def _t(cls, v: Any) -> str:
        return _text(v, FACT_MAX, "a fact")

    @model_validator(mode="after")
    def _some(self) -> FactPatch:
        if not self.model_fields_set or any(
                getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("a change names the text or the kind")
        return self


class AliasIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alias: str
    email: str

    @field_validator("alias", mode="before")
    @classmethod
    def _a(cls, v: Any) -> str:
        return _text(v, ALIAS_MAX, "an alias")

    @field_validator("email", mode="before")
    @classmethod
    def _e(cls, v: Any) -> str:
        return _email(v)


class AliasPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alias: str | None = None
    email: str | None = None

    @field_validator("alias", mode="before")
    @classmethod
    def _a(cls, v: Any) -> str:
        return _text(v, ALIAS_MAX, "an alias")

    @field_validator("email", mode="before")
    @classmethod
    def _e(cls, v: Any) -> str:
        return _email(v)

    @model_validator(mode="after")
    def _some(self) -> AliasPatch:
        if not self.model_fields_set or any(
                getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("a change names the alias or the email")
        return self


# ── SQL ────────────────────────────────────────────────────────────────────
#
# Every statement names the bound tenant beside RLS, not instead of it, as
# ``me.py`` does. ``CAST`` and never ``::`` beside a bind name, because
# SQLAlchemy misreads it (``test_sql_bindparam_jsonb_cast.py``). ``{org}``
# is the only placeholder, and ``_sql`` fills it with ``_BOUND_ORG``.

_READ_SQL = (
    "SELECT assistant_profile FROM user_settings "
    "WHERE organization_id = {org} AND user_id = :uid"
)

#: The stored column as an object. NULL, or a stray scalar, counts as empty.
_BASE = (
    "CASE WHEN jsonb_typeof(user_settings.assistant_profile) = 'object' "
    "THEN user_settings.assistant_profile ELSE CAST('{}' AS jsonb) END"
)
#: The base with the version set.
_VERSIONED = f"jsonb_set({_BASE}, ARRAY['v'], CAST('1' AS jsonb), true)"

#: PUT, a new row: the version and the one key.
_NEW_KEY = "jsonb_build_object('v', 1, CAST(:pkey AS text), CAST(:pval AS jsonb))"
#: PUT, an existing row: merge the one key, keep every other key.
_MERGE_KEY = f"jsonb_set({_VERSIONED}, ARRAY[CAST(:pkey AS text)], CAST(:pval AS jsonb), true)"

#: PUT of ``apps``, a new row: the version and the one app (``:pval`` is
#: ``{<app>: {...}}``, as ``clean_app_prefs`` gives it).
_NEW_APP = "jsonb_build_object('v', 1, 'apps', CAST(:pval AS jsonb))"
#: The stored object at ``apps`` and at ``apps.<:app>``. Not an object counts
#: as empty.
_APPS = (
    "CASE WHEN jsonb_typeof(user_settings.assistant_profile -> 'apps') = 'object' "
    "THEN user_settings.assistant_profile -> 'apps' ELSE CAST('{}' AS jsonb) END"
)
_APP = (
    "CASE WHEN jsonb_typeof(user_settings.assistant_profile -> 'apps' -> "
    "CAST(:app AS text)) = 'object' THEN user_settings.assistant_profile -> 'apps' -> "
    "CAST(:app AS text) ELSE CAST('{}' AS jsonb) END"
)
#: PUT of ``apps``, an existing row: merge the keys of the one app, keep
#: every other key of it, every other app, and every other key of the column.
_MERGE_APP = (
    f"jsonb_set({_VERSIONED}, ARRAY['apps'], ({_APPS}) || jsonb_build_object("
    f"CAST(:app AS text), ({_APP}) || (CAST(:pval AS jsonb) -> CAST(:app AS text))), true)"
)

#: The stored list ``:lkey`` (``facts`` or ``aliases``). Not an array counts
#: as empty, so ``jsonb_array_elements`` never sees an object.
_LIST = (
    "CASE WHEN jsonb_typeof(user_settings.assistant_profile -> CAST(:lkey AS text)) "
    "= 'array' THEN user_settings.assistant_profile -> CAST(:lkey AS text) "
    "ELSE CAST('[]' AS jsonb) END"
)

#: POST, a new row: the version and a list of one item.
_NEW_ITEM = (
    "jsonb_build_object('v', 1, CAST(:lkey AS text), "
    "jsonb_build_array(CAST(:item AS jsonb)))"
)
#: POST, an existing row: append the item to the list, in the one statement.
_APPEND_ITEM = (
    f"jsonb_set({_VERSIONED}, ARRAY[CAST(:lkey AS text)], "
    f"({_LIST}) || jsonb_build_array(CAST(:item AS jsonb)), true)"
)

#: The row of this member holds an item ``:iid`` in the list ``:lkey``.
_HAS_ITEM = (
    "organization_id = {org} AND user_id = :uid AND EXISTS ("
    f"SELECT 1 FROM jsonb_array_elements({_LIST}) AS x(e) "
    "WHERE x.e ->> 'id' = CAST(:iid AS text))"
)

#: PATCH: rebuild the list in order, with the one item merged.
_PATCH_ITEM_EXPR = (
    "jsonb_set("
    "user_settings.assistant_profile, ARRAY[CAST(:lkey AS text)], ("
    "SELECT jsonb_agg(CASE WHEN t.e ->> 'id' = CAST(:iid AS text) "
    "THEN t.e || CAST(:patch AS jsonb) ELSE t.e END ORDER BY t.n) "
    f"FROM jsonb_array_elements({_LIST}) WITH ORDINALITY AS t(e, n)), true)"
)

#: DELETE one: rebuild the list in order, without the one item.
_DELETE_ITEM_EXPR = (
    "jsonb_set("
    "user_settings.assistant_profile, ARRAY[CAST(:lkey AS text)], COALESCE(("
    "SELECT jsonb_agg(t.e ORDER BY t.n) "
    f"FROM jsonb_array_elements({_LIST}) WITH ORDINALITY AS t(e, n) "
    "WHERE t.e ->> 'id' IS DISTINCT FROM CAST(:iid AS text)), "
    "CAST('[]' AS jsonb)), true)"
)


def _item_update(expr: str) -> str:
    return (f"UPDATE user_settings SET assistant_profile = {expr}, updated_at = now() "
            f"WHERE {_HAS_ITEM} RETURNING assistant_profile")


_PATCH_ITEM_SQL = _item_update(_PATCH_ITEM_EXPR)
_DELETE_ITEM_SQL = _item_update(_DELETE_ITEM_EXPR)

#: A PATCH never changes a concern (PZ-54): only the offer card writes one.
#: The guard sits in the one ``UPDATE``, so no read comes before the write.
_NOT_A_CONCERN = (
    " AND NOT EXISTS ("
    f"SELECT 1 FROM jsonb_array_elements({_LIST}) AS c(e) "
    "WHERE c.e ->> 'id' = CAST(:iid AS text) "
    f"AND c.e ->> 'kind' = '{CONCERN}')"
)


def _fact_update(expr: str) -> str:
    """:func:`_item_update` for a fact, with :data:`_NOT_A_CONCERN`."""
    return _item_update(expr).replace(" RETURNING assistant_profile",
                                      f"{_NOT_A_CONCERN} RETURNING assistant_profile", 1)


_PATCH_FACT_SQL = _fact_update(_PATCH_ITEM_EXPR)

#: The one PATCH that may change a concern (PZ-55, §20.1 item 4): the text
#: of a fact, from "What I watch" in Settings, by the member. Only
#: :func:`_member_edits_text` picks it. The guard in the ``UPDATE`` lets the
#: patch hold the text only, so the kind of a concern never changes here.
#: Every chat PATCH keeps :data:`_NOT_A_CONCERN` (:data:`_PATCH_FACT_CHAT_SQL`).
_PATCH_FACT_TEXT_SQL = _item_update(_PATCH_ITEM_EXPR).replace(
    " RETURNING assistant_profile",
    " AND (CAST(:patch AS jsonb) - 'text') = CAST('{}' AS jsonb)"
    " RETURNING assistant_profile", 1)

# ── The last chat change (PZ-6a fix round 1) ───────────────────────────────
#
# A write with ``X-Profile-Via`` records ONE ``last_change`` in the column,
# in the SAME statement as the change, so a spoken "undo that" can restore
# it (``POST .../undo``). ``:last`` holds the op and the time. The SQL adds
# the prior value from the row as it was before the statement. A Settings
# write records nothing. The lenient read, the block and the caps ignore
# the key (``acb_common.assistant_profile.LAST_CHANGE``).

#: The base of the record: ``{op, at, key|list, id, after}``.
_LAST = "CAST(:last AS jsonb)"
#: PUT, a new row: no prior value.
_PUT_LAST_NEW = f"{_LAST} || jsonb_build_object('prior', CAST('{{}}' AS jsonb))"
#: PUT, an existing row: the prior value of the one key.
_PUT_LAST_MERGE = (
    f"{_LAST} || jsonb_build_object('prior', COALESCE("
    "user_settings.assistant_profile -> CAST(:pkey AS text), CAST('{}' AS jsonb)))"
)


#: The record of a chat PUT of ``apps`` (VLANG-1): the base, and the prior
#: value of ``apps.<:app>.<:pref>`` (null when it was not set).
_APPS_LAST_NEW = f"{_LAST} || jsonb_build_object('prior', CAST('null' AS jsonb))"
_APPS_LAST_MERGE = (
    f"{_LAST} || jsonb_build_object('prior', "
    "user_settings.assistant_profile -> 'apps' -> CAST(:app AS text) -> CAST(:pref AS text))"
)

def _item_last(after: bool) -> str:
    """The record of a PATCH (*after*) or a DELETE: the item as it was, and
    for a PATCH the item as it becomes."""
    extra = ", 'after', x.e || CAST(:patch AS jsonb)" if after else ""
    return (
        f"{_LAST} || COALESCE((SELECT jsonb_build_object('prior', x.e{extra}) "
        f"FROM jsonb_array_elements({_LIST}) AS x(e) "
        "WHERE x.e ->> 'id' = CAST(:iid AS text) LIMIT 1), CAST('{}' AS jsonb))"
    )


def _with_last(expr: str, last: str) -> str:
    """*expr* with the record *last* under :data:`LAST_CHANGE`."""
    return f"jsonb_set({expr}, ARRAY['{LAST_CHANGE}'], {last}, true)"


_PATCH_ITEM_CHAT_SQL = _item_update(_with_last(_PATCH_ITEM_EXPR, _item_last(True)))
_PATCH_FACT_CHAT_SQL = _fact_update(_with_last(_PATCH_ITEM_EXPR, _item_last(True)))
_DELETE_ITEM_CHAT_SQL = _item_update(_with_last(_DELETE_ITEM_EXPR, _item_last(False)))

#: A chat write on an existing row writes only while ``learning`` is not
#: false. The row lock of :func:`_learning_gate` covers a row that exists.
#: This covers the row that a Settings write makes between the gate and
#: the upsert, so a chat write never lands while the switch is off.
_LEARNING_NOT_OFF = (
    "(user_settings.assistant_profile -> 'learning') "
    "IS DISTINCT FROM CAST('false' AS jsonb)"
)

#: The undo: the whole column, under the row lock of ``_READ_LOCKED_SQL``.
_UNDO_WRITE_SQL = (
    "UPDATE user_settings SET assistant_profile = CAST(:p AS jsonb), "
    "updated_at = now() WHERE organization_id = {org} AND user_id = :uid"
)

#: DELETE all: the member's words go. The app settings (``apps``) stay,
#: because they are settings and not words: a forget must never turn an
#: opt-out of the brief back on. With no ``apps`` the column becomes NULL.
#: The row and its other columns stay.
_FORGET_SQL = (
    "UPDATE user_settings SET assistant_profile = CASE WHEN "
    "jsonb_typeof(assistant_profile -> 'apps') = 'object' "
    "THEN jsonb_build_object('v', 1, 'apps', assistant_profile -> 'apps') ELSE NULL END, "
    "updated_at = now() WHERE organization_id = {org} AND user_id = :uid"
)


def _sql(template: str) -> Any:
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    return text(template.replace("{org}", _BOUND_ORG))


async def _read(db: Any, uid: str) -> Any:
    return (await db.execute(_sql(_READ_SQL), {"uid": uid})).first()


async def _app_row(db: Any, uid: str, app: str) -> tuple[str | None, Any]:
    """The ``user_id`` and the stored ``apps.<app>`` of the row that the
    planner reads (``APP_ROW_SQL_TEMPLATE``, any case), or ``(None, None)``
    when the member has no row. The GET and the PUT of ``apps`` take this
    row, so the member sees and sets the value that the brief reads."""
    row = (await db.execute(_sql(APP_ROW_SQL_TEMPLATE), {"m": uid, "app": app})).first()
    return (None, None) if row is None else (str(row[0]), row[1])


async def _apps(db: Any, uid: str) -> dict[str, dict[str, Any]]:
    """The preferences of every declared app, each from its own row by the
    row rule, over the declared defaults."""
    out: dict[str, dict[str, Any]] = {}
    for app in APP_PREFERENCES:
        out[app] = stored_app_prefs((await _app_row(db, uid, app))[1], app)
    return out


async def _upsert(db: Any, uid: str, new: str, merge: str, params: dict[str, Any],
                  where: str = "") -> Any:
    """One write of the column, in one statement: ``new`` for a new row,
    ``merge`` for an existing row. Returns the stored column after it.
    *where* guards the update of an existing row. When it stops the update,
    this returns None."""
    from gateway.routes.tasks.settings import _seed_from_work_schedule, upsert_settings_sql
    from sqlalchemy import text

    params = {"uid": uid, **params}
    seed: dict[str, Any] = {}
    # The read decides the seed only. It never carries a value into the
    # write, so two writes cannot write each other over.
    if await _read(db, uid) is None:
        seed = await _seed_from_work_schedule(db, uid)
    params.update(seed)
    cols = ["assistant_profile", *seed]

    def _ph(k: str) -> str:
        return new if k == "assistant_profile" else f":{k}"

    sql = upsert_settings_sql(cols, _ph, update=["assistant_profile"],
                              merge={"assistant_profile": merge})
    guard = f" WHERE {where}" if where else ""
    row = (await db.execute(text(f"{sql}{guard} RETURNING assistant_profile"),
                            params)).first()
    return _as_dict(row[0]) if row is not None else None


def _refuse(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


#: The values of ``X-Profile-Via``, the channel of a chat write (PZ-6a).
VIA_VALUES: tuple[str, ...] = ("chat", "whatsapp")

#: The header that ``profile_tools`` sends with a concern, only after the
#: member's yes on the offer card (PZ-54). Its one value is
#: :data:`OFFER_YES`. ``profile_delete`` sends it too, only after the yes on
#: its delete card (PAR-14, :func:`_chat_delete`). The web relay builds its
#: own headers and forwards no header of the browser, so only the chat tool
#: can send it.
OFFER_HEADER = "X-Profile-Offer"
OFFER_YES = "1"
#: The 422 of a concern that does not come from the offer card (PZ-54).
CONCERN_OFFER_ONLY = "a concern is kept only from the offer card in the chat"

#: The 409 detail of a chat write while the member's switch is off (§7.3).
LEARNING_OFF = "learning_off"

#: The row of this member, locked, so a concurrent switch waits (PZ-6a).
_READ_LOCKED_SQL = _READ_SQL + " FOR UPDATE"

#: Drop ``last_change`` from the session's own row. A chat write of ``apps``
#: lands in the row that the brief reads, which can be a case variant of the
#: session's row. The undo reads the session's row, so it must not find an
#: older change there (VLANG-1).
_CLEAR_LAST_SQL = (
    "UPDATE user_settings SET assistant_profile = assistant_profile - '" + LAST_CHANGE + "' "
    "WHERE organization_id = {org} AND user_id = :uid AND assistant_profile -> '" + LAST_CHANGE + "' IS NOT NULL"
)


def _via(value: str | None) -> str | None:
    """The channel of a chat write, or ``None`` for a Settings write. The
    header can only restrict or label, so an unknown value is a 422 and
    never a Settings write."""
    # FastAPI gives a string or None. A direct call (a test) that passes no
    # header gets the ``Header`` default object, which is no header.
    if not isinstance(value, str):
        return None
    if value not in VIA_VALUES:
        raise _refuse(f"X-Profile-Via is one of {', '.join(VIA_VALUES)}")
    return value


async def _learning_gate(db: Any, uid: str, via: str | None) -> None:
    """Refuse a chat write while the member's switch is off (§7.3, D-PZ-2).
    A Settings write (*via* ``None``) passes, because the member acts there.

    A member with no settings row has the default, ``learning`` true, so a
    chat write passes, and its upsert makes the row. The lock takes no row
    then. So the upsert of a chat write carries :data:`_LEARNING_NOT_OFF`:
    when a Settings write made the row with the switch off in between, the
    upsert changes nothing, and the write is a 409 too."""
    if via is None:
        return
    row = (await db.execute(_sql(_READ_LOCKED_SQL), {"uid": uid})).first()
    if stored_profile(row[0] if row is not None else None)["learning"] is False:
        raise HTTPException(status_code=409, detail=LEARNING_OFF)


def _check_caps(stored: Any) -> None:
    """The caps that only the stored value can show. Raise inside the
    session, so ``tenant_session`` rolls the write back."""
    if not isinstance(stored, dict):
        return
    for key, cap in (("facts", FACTS_MAX), ("aliases", ALIASES_MAX)):
        items = stored.get(key)
        if isinstance(items, list) and len(items) > cap:
            raise _refuse(f"at most {cap} {key}")
    # The record of the last change, the interview state and the app
    # settings are not the member's words, so they stay out of the budget
    # (PZ-26, BR-2a-1): a mark or a setting must never fail on a full profile.
    if profile_size({k: v for k, v in stored.items()
                     if k not in (LAST_CHANGE, "interview", "apps")}) > PROFILE_MAX:
        raise _refuse(f"profile exceeds {PROFILE_MAX} characters")


#: The 422 of a chat write that asks to forget the whole profile.
FORGET_ALL_IN_SETTINGS = "forget everything in Settings, not from the chat"
#: The 422 of a summary delete from the chat (PZ-35).
SUMMARIES_IN_SETTINGS = "delete chat summaries in Settings, not from the chat"


def _chat_delete(user: UserContext, via: str | None, card: Any, refusal: str) -> None:
    """Refuse a chat call of one of the five delete routes, unless the member
    said yes on the card (PAR-14).

    A Settings call (*via* ``None``) passes. A chat call passes only as
    ``chat``, with :data:`OFFER_HEADER` at :data:`OFFER_YES`, the yes that
    ``profile_tools.profile_delete`` sends after its ONE card, while
    ``chat_deletes_for`` names the org of the server-side ``UserContext``
    (R5). A WhatsApp call and a chat call with no yes are a 422 with
    *refusal*, as before PAR-14. The relay builds its own headers, so a
    browser cannot send the yes."""
    if via is None:
        return
    if (via == "chat" and _offer_yes(card)
            and chat_deletes_for(getattr(user, "organization_id", None))):
        return
    raise _refuse(refusal)


def _last(record: dict[str, Any]) -> str:
    """The ``:last`` bind of a chat write: the record and its time."""
    return json.dumps({**record, "at": int(time.time())})


#: The answers of :func:`undo_last_change` that refuse.
UNDO_NOTHING = "nothing_to_undo"
UNDO_TOO_OLD = "too_old"
UNDO_CHANGED = "changed_since"
#: An undo that would bring a concern back (PZ-54). Only the offer card
#: writes a concern, so an undo never does.
UNDO_CONCERN = "concern_offer_only"


def _is_concern(item: Any) -> bool:
    return isinstance(item, dict) and item.get("kind") == CONCERN


def _item_index(items: list[Any], item_id: Any) -> int:
    for n, one in enumerate(items):
        if isinstance(one, dict) and one.get("id") == item_id:
            return n
    return -1


def _reopen(out: dict[str, Any], area: Any) -> None:
    """Open *area* again in *out* when it is ``answered``. A skip or a never
    stays."""
    marks = out.get("interview")
    entry = marks.get("areas", {}).get(area) if isinstance(marks, dict) \
        and isinstance(marks.get("areas"), dict) else None
    if isinstance(entry, dict) and entry.get("state") == "answered":
        out["interview"] = {**marks, "areas": {k: v for k, v in marks["areas"].items()
                                               if k != area}}


def _restores_concern(raw: Any) -> bool:
    """True when the last chat change of *raw* removed or changed a concern,
    so its undo would write that concern again (PZ-54)."""
    base = _as_dict(raw)
    last = base.get(LAST_CHANGE) if isinstance(base, dict) else None
    return (isinstance(last, dict) and last.get("op") in ("delete", "patch")
            and _is_concern(last.get("prior")))


def undo_last_change(raw: Any, now: float) -> tuple[dict[str, Any] | None, str]:
    """The stored column with its last chat change undone, or ``(None, why)``.

    An undo that would write a concern again refuses with
    :data:`UNDO_CONCERN` (PZ-54): only the offer card writes a concern.
    Else :func:`_undo_change` gives the answer."""
    if _restores_concern(raw):
        return None, UNDO_CONCERN
    return _undo_change(raw, now)


def _undo_apps_change(out: dict[str, Any], last: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """VLANG-1: undo a chat write of one app preference. It undoes only while
    the value is still the one that the chat wrote. *out* has no
    ``last_change`` already."""
    app, pref = last.get("app"), last.get("pref")
    if (app, pref) not in CHAT_APP_KEYS:
        return None, UNDO_NOTHING
    apps = out.get("apps") if isinstance(out.get("apps"), dict) else {}
    chat = apps.get(app) if isinstance(apps.get(app), dict) else {}
    if chat.get(pref) != last.get("after"):
        return None, UNDO_CHANGED
    chat = {k: v for k, v in chat.items() if k != pref}
    if isinstance(last.get("prior"), str):
        chat[pref] = last["prior"]
    out["apps"] = {**apps, app: chat}
    return out, ""


def _undo_put_change(out: dict[str, Any], last: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Undo a chat ``put``: an app preference (VLANG-1), or the whole object
    of the address, the style or the celebrations. *out* has no
    ``last_change`` already."""
    key = last.get("key")
    if key == "apps":
        return _undo_apps_change(out, last)
    if key not in ("address", "style", "celebrations") or out.get(key) != last.get("after"):
        return None, UNDO_CHANGED
    prior = last.get("prior")
    out[key] = prior if isinstance(prior, dict) else {}
    # A chat change of the address or the style answers `name`,
    # `language` or `detail` (fix of 2026-10-27, PZ-32). Its undo opens
    # each area that it answered again (`put_areas`, the one rule).
    for area in sorted(put_areas(last)):
        _reopen(out, area)
    return out, ""


def _undo_change(raw: Any, now: float) -> tuple[dict[str, Any] | None, str]:
    """The stored column with its last chat change undone, or ``(None, why)``.

    Pure. It applies :data:`LAST_CHANGE` only while it is younger than
    :data:`UNDO_WINDOW_S` and the change is still in place: a later
    Settings edit, or the card's own Undo, makes it :data:`UNDO_CHANGED`.
    The record leaves the column with the undo, so a second undo finds
    nothing. A PUT gets its prior whole object back. An added item goes,
    only while it equals the item that the chat wrote.
    A removed item comes back as it was. A changed item gets its prior form.
    """
    base = _as_dict(raw)
    if not isinstance(base, dict) or not isinstance(base.get(LAST_CHANGE), dict):
        return None, UNDO_NOTHING
    out = dict(base)
    last = out.pop(LAST_CHANGE)
    at = last.get("at")
    if not isinstance(at, (int, float)) or not 0 <= now - at <= UNDO_WINDOW_S:
        return None, UNDO_TOO_OLD
    op = last.get("op")
    if op == "put":
        return _undo_put_change(out, last)
    lkey = last.get("list")
    if lkey not in ("facts", "aliases"):
        return None, UNDO_NOTHING
    items = list(out.get(lkey)) if isinstance(out.get(lkey), list) else []
    if op == "post":
        # The added item goes only while it is exactly as the chat wrote it.
        # A fact edited in Settings since then stays (PZ-6a fix round 2).
        n = _item_index(items, last.get("id"))
        if n < 0 or not isinstance(last.get("after"), dict) or items[n] != last["after"]:
            return None, UNDO_CHANGED
        gone = items.pop(n)
        # PZ-26: an area that this fact answered opens again, so the
        # interview asks it once more. A skip or a never stays.
        _reopen(out, gone.get("area") if isinstance(gone, dict) else None)
    elif op == "delete":
        prior = last.get("prior")
        if not isinstance(prior, dict) or _item_index(items, prior.get("id")) >= 0:
            return None, UNDO_CHANGED
        items.append(prior)
    elif op == "patch":
        prior = last.get("prior")
        n = _item_index(items, last.get("id"))
        if not isinstance(prior, dict) or n < 0 or items[n] != last.get("after"):
            return None, UNDO_CHANGED
        # A replace that gave the fact an area answered that area. The prior
        # form does not answer it, so it opens again (fix of 2026-10-27).
        area = items[n].get("area") if isinstance(items[n], dict) else None
        if area and prior.get("area") != area:
            _reopen(out, area)
        items[n] = prior
    else:
        return None, UNDO_NOTHING
    if lkey == "aliases" and op in ("post", "patch"):
        # A chat alias is the answer of `people` (fix of 2026-10-27). Its
        # undo opens the area again.
        _reopen(out, "people")
    out[lkey] = items
    return out, ""


# ── The routes ─────────────────────────────────────────────────────────────


def _member(user: UserContext) -> str:
    """The session's address, the key that ``/tasks/settings`` writes under."""
    uid = getattr(user, "email", None) or ""
    if not uid:
        raise HTTPException(status_code=401, detail="Authentication required")
    return uid


def _validate(model: type[BaseModel], body: Any) -> Any:
    try:
        return model.model_validate(body)
    except ValidationError as exc:
        # No input in the detail: it would echo the member's own text back,
        # and a lone surrogate in it cannot be encoded, so the 422 became a 500.
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_url=False, include_context=False,
                              include_input=False),
        ) from exc


async def _write(uid: str, op: str, fn: Any) -> Any:
    """Run ``fn(db)`` in one tenant session. A 4xx passes through, and any
    other fault is a 503 with no detail.

    Every write route goes through here. After the session commits, the
    write moves the member's change count (``mark_changed``), so the
    executor's cached block of this member is read again on the next turn
    (PZ-2, ``personalization.md`` §5.1). A 4xx or a 503 moves nothing.
    """
    try:
        async with _tenant_session() as db:
            result = await fn(db)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("auth.assistant_profile.%s_failed", op,
                       extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    mark_changed(uid)
    await _bump_my_day(uid)
    return result


async def _bump_my_day(uid: str) -> None:
    """After a committed write, drop the member's cached My Day answer, so a
    concern added, edited or forgotten moves the order at once (PZ-57 review
    P1). Only for an org of ``ASSISTANT_PROFILE_CONCERNS_ORGS``: off, the
    write does what it did before. The org is the tenant that the write's
    session bound, never request input. It never raises."""
    from acb_common.db import current_tenant

    org = current_tenant()
    if not org or not concerns_for(org):
        return
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member_safe(org, uid)


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


def _item(stored: Any, key: str, item_id: str) -> dict[str, Any]:
    """The item *item_id* of a committed write, as the read shows it.

    The write has committed when this runs, so it never answers an error. An
    item that the lenient read drops answers as stored (PZ-1 verify, finding
    2: a 503 here reported a committed change as a failure).
    """
    for one in stored_profile(stored).get(key, []):
        if one["id"] == item_id:
            return dict(one)
    raw = _as_dict(stored)
    items = raw.get(key) if isinstance(raw, dict) else None
    for one in items if isinstance(items, list) else []:
        if isinstance(one, dict) and one.get("id") == item_id:
            return dict(one)
    return {"id": item_id}


@me_router.get("/me/assistant-profile", summary="The caller's assistant profile (PZ-1)")
async def get_assistant_profile(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The stored profile, or the empty profile when the member set nothing.

    A failed read answers 503, never the empty profile, so a database fault
    never reads as "the member set nothing".

    PZ-25 (§14.2): the answer adds ``enabled``, which is
    ``enabled_for`` of the org of the server-side ``UserContext``. The web
    app shows the page, the account row and the My Day name only when it is
    true. The key is not part of the stored shape, and no write takes it.
    """
    from acb_common.assistant_profile import chat_summary_for, enabled_for

    uid = _member(user)
    try:
        async with _tenant_session() as db:
            row = await _read(db, uid)
            # The app settings, each over its declared defaults, from the
            # row that the brief reads (BR-2a-1, the row rule).
            apps = await _apps(db, uid)
    except Exception as exc:
        logger.warning("auth.assistant_profile.read_failed",
                       extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    raw = row[0] if row is not None else None
    out: dict[str, Any] = stored_profile(raw)
    out["enabled"] = enabled_for(getattr(user, "organization_id", None))
    # PZ-35: Settings shows "Recent chats" only with the summary flag on.
    # Like ``enabled``, the key is not part of the stored shape.
    out["summaries_enabled"] = chat_summary_for(getattr(user, "organization_id", None))
    out["apps"] = apps
    # PZ-55: Settings shows "What I watch" only with the concerns on. With
    # them off the answer has no such key, so its shape is as it was.
    if concerns_for(getattr(user, "organization_id", None)):
        out["concerns_enabled"] = True
    # PZ-43: Settings shows "Celebrations" only with the flag on. It holds
    # the list that the picker offers, and no festival while the list is empty.
    # With the flag off the answer has no such key, so its shape is as it was.
    if celebrations.celebrations_for(getattr(user, "organization_id", None)):
        out["celebrations_enabled"] = True
        out["festival_catalogue"] = celebrations.catalogue()
    return out


@me_router.get("/me/assistant-profile/address",
               summary="The name the assistant calls the caller (PZ-4)")
async def get_assistant_profile_address(
    user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """``{"name": ...}``, the form of address of §5.2, or ``""`` for no name.

    The same order as the executor's block (``resolve_address_name``): the
    stored ``address.name``, then ``people.preferred_name``, then the first
    word of ``app_user.display_name``. My Day greets with it. The member
    comes from the session and the org from the bound session (R5). A
    failed read answers 503, never a name that may be wrong.

    PZ-25 (§14.2): with the profile off for the caller's org, the answer is
    ``""`` and the route reads nothing.
    """
    from acb_common.assistant_profile import (
        ADDRESS_SQL_TEMPLATE,
        enabled_for,
        resolve_address_name,
    )

    if not enabled_for(getattr(user, "organization_id", None)):
        return {"name": ""}
    uid = _member(user)
    try:
        async with _tenant_session() as db:
            row = await _read(db, uid)
            names = (await db.execute(_sql(ADDRESS_SQL_TEMPLATE), {"m": uid})).first()
    except Exception as exc:
        logger.warning("auth.assistant_profile.address_failed",
                       extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    stored = stored_profile(row[0] if row is not None else None)
    preferred, _zone, display = names[:3] if names else (None, None, None)
    return {"name": resolve_address_name(stored["address"].get("name"), preferred, display)}


@me_router.get("/me/assistant-profile/block",
               summary="The text the assistant reads about the caller (PZ-20a)")
async def get_assistant_profile_block(
    user: UserContext = Depends(get_current_user),
) -> JSONResponse:
    """``{"enabled": bool, "text": str}``: "Read as text" of Settings.

    ``text`` is ``member_block``, the call that the executor makes to build
    the block of a turn. The member reads the same bytes that the model
    reads. The per-turn lines stay out of it: the due line of the interview,
    the part of the day, the date, the name and the number system. An empty
    profile with no name gives ``""``.

    With the profile off for the org (PZ-25), the answer is
    ``{"enabled": false, "text": ""}`` and the route reads nothing. The
    member comes from the session and the org from the bound session (R5).
    The route takes no address, query or body. A failed read answers 503,
    never an empty text. Each answer, the 503 too, carries
    ``Cache-Control: no-store``. The read is the executor's ``READ_SQL``.
    """
    from acb_common.assistant_profile import (
        ADDRESS_SQL_TEMPLATE,
        READ_SQL_TEMPLATE,
        enabled_for,
        member_block,
    )

    headers = {"Cache-Control": "no-store"}
    if not enabled_for(getattr(user, "organization_id", None)):
        return JSONResponse({"enabled": False, "text": ""}, headers=headers)
    uid = _member(user)
    try:
        async with _tenant_session() as db:
            # The executor's own statements, so the view and the model read
            # the same row (any case of the address, the row with a profile first).
            row = (await db.execute(_sql(READ_SQL_TEMPLATE), {"m": uid})).first()
            names = (await db.execute(_sql(ADDRESS_SQL_TEMPLATE), {"m": uid})).first()
    except Exception as exc:
        logger.warning("auth.assistant_profile.block_failed",
                       extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable",
                            headers=headers) from exc
    preferred, _zone, display = names[:3] if names else (None, None, None)
    text = member_block(row[0] if row is not None else None, preferred, display,
                        getattr(user, "organization_id", None))
    return JSONResponse({"enabled": True, "text": text}, headers=headers)


def _summary_json(one: Any) -> dict[str, Any]:
    """One chat summary as the routes show it."""
    return {
        "id": one.session_id,
        "title": one.title,
        "date": one.updated_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if one.updated_at else None,
        "text": one.text,
        "follow_ups": list(one.follow_ups),
    }


def _summaries_text(shown: list[dict[str, Any]]) -> str:
    """The short block of the text export. Empty with no summary."""
    if not shown:
        return ""
    lines = ["", "", "Recent chats"]
    for one in shown:
        head = " - ".join(p for p in ((one["date"] or "")[:10], one["title"]) if p)
        lines.append(f"- {head}: {one['text']}" if one["text"] else f"- {head}")
        lines += [f"    Next: {f}" for f in one["follow_ups"]]
    return "\n".join(lines)


#: The file names of the two exports (PZ-9).
EXPORT_FILES: dict[str, tuple[str, str]] = {
    "json": ("assistant-profile.json", "application/json"),
    "text": ("assistant-profile.txt", "text/plain; charset=utf-8"),
}


@me_router.get("/me/assistant-profile/export",
               summary="Download the caller's assistant profile (PZ-9)")
async def export_assistant_profile(
    user: UserContext = Depends(get_current_user),
    format: Literal["json", "text"] = Query(default="json"),
) -> Response:
    """The member's own profile as a file (``personalization.md`` §13.3 item 7).

    JSON is ``{exported_at, member, profile, text}``. ``profile`` is the
    answer of the GET, with each fact's source and date. ``text`` is
    ``render_export``. ``?format=text`` gives the text alone. Each answer is
    an attachment, with ``Cache-Control: no-store``.

    The route reads, and writes nothing. The member comes from the session
    and the org from the bound session (R5), so the route takes no address
    and can name no other member. The switch does not stop it: ``learning``
    stops new writes, and the member may always read their own words. A
    member with no profile gets the empty profile, never a 404. A failed
    read answers 503, never the empty profile.
    """
    from acb_common.assistant_profile import EXPORT_EMPTY, render_export

    uid = _member(user)
    try:
        async with _tenant_session() as db:
            row = await _read(db, uid)
            listed = await list_for_member(db, uid, SUMMARIES_MAX + 1)
    except Exception as exc:
        logger.warning("auth.assistant_profile.export_failed",
                       extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    raw = row[0] if row is not None else None
    text = render_export(raw)
    shown = [_summary_json(one) for one in listed[:SUMMARIES_MAX]]
    if shown and text == EXPORT_EMPTY:
        # A member with no profile but with summaries: the empty line would
        # say "keeps nothing" and then list summaries.
        text = ""
    name, media = EXPORT_FILES[format]
    if format == "text":
        content = (text + _summaries_text(shown)).lstrip("\n") + "\n"
    else:
        content = json.dumps({
            "exported_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "member": uid,
            "profile": stored_profile(raw),
            "summaries": shown,
            "more": len(listed) > SUMMARIES_MAX,
            "text": text,
        }, ensure_ascii=False, indent=2) + "\n"
    return Response(content=content, media_type=media, headers={
        "Cache-Control": "no-store",
        "Content-Disposition": f'attachment; filename="{name}"',
    })


@me_router.put("/me/assistant-profile", summary="Save one key of the assistant profile (PZ-1)")
async def put_assistant_profile(
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> dict[str, Any]:
    """Save one key. Every other key of the column stays. A chat write
    cannot set ``learning`` or ``apps``, which only the member sets in
    Settings. The one exception is ``apps.chat.voice_language``
    (:data:`CHAT_APP_KEYS`). A PUT of ``apps`` merges the keys of its one app into the
    row that the brief reads (the row rule, ``APP_ROW_SQL_TEMPLATE``), and
    its answer carries ``apps`` as the GET does."""
    uid = _member(user)
    via = _via(x_profile_via)
    put = _validate(ProfilePut, body)
    if (put.key == "celebrations" and not celebrations.is_clear(put.value)
            and not celebrations.celebrations_for(getattr(user, "organization_id", None))):
        # PZ-43: off for this org, so the member cannot SET it. A write that
        # only clears stays open, so a saved value can still be deleted (§7).
        raise _refuse("celebrations are not on for your organization")
    if via is not None and put.key in SETTINGS_ONLY_KEYS and not (
            put.key == "apps" and _chat_may_set_apps(put.value)):
        raise _refuse(f"{put.key} is set in Settings, not from the chat")
    params = {"pkey": put.key, "pval": json.dumps(put.value)}
    new, merge, where = _NEW_KEY, _MERGE_KEY, ""
    if put.key == "apps":
        (params["app"],) = put.value
        new, merge = _NEW_APP, _MERGE_APP
    if via is not None:
        where = _LEARNING_NOT_OFF
        if put.key == "apps":
            # A chat write of ``apps`` (the voice language) records its own
            # undo: the key and its prior value. "Undo that" then restores it
            # and never reverts an earlier change of the profile.
            ((_app, _prefs),) = put.value.items()
            ((_pref, _after),) = _prefs.items()
            params["pref"] = _pref
            params["last"] = _last({"op": "put", "key": "apps", "app": _app,
                                    "pref": _pref, "after": _after})
            new = _with_last(_NEW_APP, _APPS_LAST_NEW)
            merge = _with_last(_MERGE_APP, _APPS_LAST_MERGE)
        else:
            params["last"] = _last({"op": "put", "key": put.key, "after": put.value})
            new = _with_last(_NEW_KEY, _PUT_LAST_NEW)
            merge = _with_last(_MERGE_KEY, _PUT_LAST_MERGE)

    async def _run(db: Any) -> Any:
        if put.key == "apps" and via is not None:
            # It can take two spelling rows: the gate locks the row of the session,
            # and the write goes to the row of the brief. One order (task 7541).
            from gateway.routes.shell.prefs import _LOCK_SPELLINGS_SQL

            await db.execute(_sql(_LOCK_SPELLINGS_SQL), {"uid": uid})
        await _learning_gate(db, uid, via)
        row_uid = uid
        if put.key == "apps":
            # The row that the brief reads, in any case. A member with no
            # row gets a new row under the session's address.
            row_uid = (await _app_row(db, uid, params["app"]))[0] or uid
        stored = await _upsert(db, row_uid, new, merge, params, where)
        if stored is None:
            raise HTTPException(status_code=409, detail=LEARNING_OFF)
        if put.key == "apps" and via is not None and row_uid != uid:
            await db.execute(_sql(_CLEAR_LAST_SQL), {"uid": uid})
        _check_caps(stored)
        if put.key != "apps":
            return stored, None
        if row_uid != uid:
            row = await _read(db, uid)
            stored = _as_dict(row[0]) if row is not None else None
        return stored, await _apps(db, uid)

    stored, apps = await _write(uid, "write", _run)
    out = stored_profile(stored)
    if apps is not None:
        out["apps"] = apps
    return out


@me_router.delete("/me/assistant-profile", status_code=204, response_class=Response,
                  summary="Forget the whole assistant profile (PZ-1)")
async def delete_assistant_profile(
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
    x_profile_offer: str | None = Header(default=None),
) -> Response:
    """The member's words go: the column becomes NULL, or keeps only
    ``apps``, the app settings. The settings row and its other columns stay.
    A chat call is a 422 unless the member said yes on the card
    (:func:`_chat_delete`, PAR-14)."""
    uid = _member(user)
    _chat_delete(user, _via(x_profile_via), x_profile_offer, FORGET_ALL_IN_SETTINGS)

    async def _run(db: Any) -> None:
        await db.execute(_sql(_FORGET_SQL), {"uid": uid})
        # PZ-35: Forget clears the chat summaries too, in the same
        # transaction. A summary that was off stays off, and ``apps`` stays.
        await clear_for_member(db, uid)

    await _write(uid, "forget", _run)
    return Response(status_code=204)


# ── Recent chats (PZ-35, ``personalization.md`` §15.5) ──────────────────────
#
# The member lists, deletes and deletes all of the summaries of their own solo
# chats. The member comes from the session and the org from the bound session
# (R5). No route takes a member in the path, the query or the body.


@me_router.get("/me/assistant-profile/summaries",
               summary="The caller's chat summaries (PZ-35)")
async def list_chat_summaries(
    user: UserContext = Depends(get_current_user),
) -> JSONResponse:
    """``{"summaries": [...], "more": bool}``, newest first, at most 50. A
    failed read answers 503, never an empty list."""
    uid = _member(user)
    try:
        async with _tenant_session() as db:
            listed = await list_for_member(db, uid, SUMMARIES_MAX + 1)
    except Exception as exc:
        logger.warning("auth.assistant_profile.summaries_failed",
                       extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail="unavailable") from exc
    return JSONResponse(
        {"summaries": [_summary_json(one) for one in listed[:SUMMARIES_MAX]],
         "more": len(listed) > SUMMARIES_MAX},
        headers={"Cache-Control": "no-store"})


@me_router.delete("/me/assistant-profile/summaries/{session_id}", status_code=204,
                  response_class=Response,
                  summary="Delete the summary of one chat (PZ-35)")
async def delete_chat_summary(
    session_id: str,
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
    x_profile_offer: str | None = Header(default=None),
) -> Response:
    """The summary goes, and a new one may come after a new message (owner
    decision of 2026-11-02). A chat of another member answers 404 and stays
    as it was. A chat call is a 422 unless the member said yes on the card
    (:func:`_chat_delete`, PAR-14)."""
    uid = _member(user)
    _chat_delete(user, _via(x_profile_via), x_profile_offer, SUMMARIES_IN_SETTINGS)

    async def _run(db: Any) -> None:
        if not await clear_one_for_member(db, session_id, uid):
            raise HTTPException(status_code=404, detail="Not found")

    await _write(uid, "summary_delete", _run)
    return Response(status_code=204)


@me_router.delete("/me/assistant-profile/summaries", status_code=204,
                  response_class=Response,
                  summary="Delete every chat summary of the caller (PZ-35)")
async def delete_chat_summaries(
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
    x_profile_offer: str | None = Header(default=None),
) -> Response:
    """Delete all: each summary goes, as Delete does for one. A chat call is
    a 422 unless the member said yes on the card (:func:`_chat_delete`)."""
    uid = _member(user)
    _chat_delete(user, _via(x_profile_via), x_profile_offer, SUMMARIES_IN_SETTINGS)

    async def _run(db: Any) -> None:
        await clear_for_member(db, uid)

    await _write(uid, "summary_delete_all", _run)
    return Response(status_code=204)


#: The 422 of an alias whose address is not in the org (PZ-5).
OUTSIDE_ORG = "that address is not a member or a person of this organization"


async def _in_org(db: Any, email: str | None) -> None:
    """Refuse an alias address that is not in the bound org. ``None`` is a
    patch that keeps the address, so it passes."""
    if email is None:
        return
    from gateway.routes.admin.assistant_profile_people import email_in_org

    if not await email_in_org(db, email):
        raise _refuse(OUTSIDE_ORG)


async def _add(uid: str, key: str, item: dict[str, Any],
               via: str | None = None) -> dict[str, Any]:
    params = {"lkey": key, "item": json.dumps(item)}
    new, merge, where = _NEW_ITEM, _APPEND_ITEM, ""
    if via is not None:
        # The item as written, so an undo can see a later Settings edit
        # (PZ-6a fix round 2).
        params["last"] = _last({"op": "post", "list": key, "id": item["id"],
                                "after": item})
        new, merge = _with_last(_NEW_ITEM, _LAST), _with_last(_APPEND_ITEM, _LAST)
        where = _LEARNING_NOT_OFF

    async def _run(db: Any) -> Any:
        await _learning_gate(db, uid, via)
        if key == "aliases":
            await _in_org(db, item["email"])
        stored = await _upsert(db, uid, new, merge, params, where)
        if stored is None:
            raise HTTPException(status_code=409, detail=LEARNING_OFF)
        _check_caps(stored)
        return stored

    return _item(await _write(uid, "add", _run), key, item["id"])


async def _patch(uid: str, key: str, item_id: str, patch: dict[str, Any],
                 via: str | None = None, member_text: bool = False) -> dict[str, Any]:
    params = {"uid": uid, "lkey": key, "iid": item_id, "patch": json.dumps(patch)}
    fact = key == "facts"
    sql = _PATCH_FACT_SQL if fact else _PATCH_ITEM_SQL
    if fact and member_text and via is None:
        # PZ-55: the member edits the text in Settings. A concern may change.
        sql = _PATCH_FACT_TEXT_SQL
    if via is not None:
        params["last"] = _last({"op": "patch", "list": key, "id": item_id})
        sql = _PATCH_FACT_CHAT_SQL if fact else _PATCH_ITEM_CHAT_SQL

    async def _run(db: Any) -> Any:
        await _learning_gate(db, uid, via)
        if key == "aliases":
            await _in_org(db, patch.get("email"))
        row = (await db.execute(_sql(sql), params)).first()
        if row is None:
            if fact and await _holds_concern(db, uid, item_id):
                raise _refuse(CONCERN_OFFER_ONLY)
            raise HTTPException(status_code=404, detail="Not found")
        stored = _as_dict(row[0])
        _check_caps(stored)
        return stored

    return _item(await _write(uid, "edit", _run), key, item_id)


async def _holds_concern(db: Any, uid: str, item_id: str) -> bool:
    """True when the member's fact *item_id* is a concern. Only a PATCH that
    changed no row asks, so the answer can name why (PZ-54)."""
    row = await _read(db, uid)
    raw = _as_dict(row[0]) if row is not None else None
    items = raw.get("facts") if isinstance(raw, dict) else None
    return any(_is_concern(f) and f.get("id") == item_id
               for f in (items if isinstance(items, list) else []))


def _member_edits_text(user: UserContext, via: str | None, patch: dict[str, Any]) -> bool:
    """True when a fact PATCH is the member's own text edit in Settings, the
    one write that may change a concern (PZ-55, §20.1 item 4).

    All must hold. The org of the session has the concerns on
    (:func:`concerns_for`). The call has no ``X-Profile-Via``, so it is not
    the chat tool. The session is the member's own: no outside agent, no
    sandbox run and no dispatched run (``UserContext`` fields that only the
    server sets, R5). And the patch holds the text only. A chat call and a
    model call keep :data:`_NOT_A_CONCERN`."""
    return (via is None and set(patch) == {"text"}
            and getattr(user, "agent", None) is None
            and getattr(user, "sandbox", None) is None
            and getattr(user, "run_agent", None) is None
            and concerns_for(getattr(user, "organization_id", None)))


def _offer_yes(value: Any) -> bool:
    """True when the chat tool says the member said yes on the offer card.
    A direct call (a test) that passes no header gets the ``Header`` default
    object, which is no header."""
    return isinstance(value, str) and value == OFFER_YES


def _concern_body(body: Any, org: Any, via: str | None, offer: Any) -> ConcernIn | None:
    """The concern of *body*, or ``None`` when *body* is not a concern of an
    org that has the concerns on (PZ-54, §20.1 item 2).

    With ``ASSISTANT_PROFILE_CONCERNS_ORGS`` off for the org, a concern goes
    to :class:`FactIn`, which refuses it as before PZ-54, byte for byte. On,
    only the web chat tool after the offer card may write it: ``X-Profile-Via``
    is ``chat`` and :data:`OFFER_HEADER` says yes. A Settings write, a
    WhatsApp write and a chat save with no card are a 422. The org is the
    session's, never the body's (R5)."""
    if not (isinstance(body, dict) and body.get("kind") == CONCERN and concerns_for(org)):
        return None
    if via != "chat" or not _offer_yes(offer):
        raise _refuse(CONCERN_OFFER_ONLY)
    return _validate(ConcernIn, body)


async def _remove(uid: str, key: str, item_id: str, via: str | None = None) -> Response:
    params = {"uid": uid, "lkey": key, "iid": item_id}
    sql = _DELETE_ITEM_SQL
    if via is not None:
        params["last"] = _last({"op": "delete", "list": key, "id": item_id})
        sql = _DELETE_ITEM_CHAT_SQL

    async def _run(db: Any) -> None:
        await _learning_gate(db, uid, via)
        row = (await db.execute(_sql(sql), params)).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Not found")

    await _write(uid, "delete", _run)
    return Response(status_code=204)


@me_router.post("/me/assistant-profile/facts", status_code=201,
                summary="Add one fact to the assistant profile (PZ-1)")
async def add_fact(
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
    x_profile_offer: str | None = Header(default=None),
) -> dict[str, Any]:
    """Add one fact. The server sets ``id``, ``source`` and ``at``. The
    source is the chat channel of ``X-Profile-Via``, else ``settings``. A
    concern comes only from the offer card (:func:`_concern_body`, PZ-54)."""
    uid = _member(user)
    via = _via(x_profile_via)
    concern = _concern_body(body, getattr(user, "organization_id", None), via,
                            x_profile_offer)
    fact = concern if concern is not None else _validate(FactIn, body)
    item = {"id": _new_id("f"), "text": fact.text, "kind": fact.kind,
            "source": via or "settings",
            "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if getattr(fact, "area", None) is not None:
        item["area"] = fact.area
    return await _add(uid, "facts", item, via)


@me_router.patch("/me/assistant-profile/facts/{fact_id}",
                 summary="Change one fact of the assistant profile (PZ-1)")
async def edit_fact(
    fact_id: str,
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> dict[str, Any]:
    """Change the text, the kind or the area. 404 when the member has no
    such fact. A change that names an area is an interview answer, so the
    server sets ``at`` again: the interview reads its time (fix of
    2026-10-27). The client never sends ``at``. A PATCH never writes a
    concern (PZ-54): only the offer card writes it. Only the member's own
    text edit in Settings changes one (:func:`_member_edits_text`, PZ-55)."""
    uid = _member(user)
    via = _via(x_profile_via)
    if (isinstance(body, dict) and body.get("kind") == CONCERN
            and concerns_for(getattr(user, "organization_id", None))):
        # Off, :class:`FactPatch` refuses the kind as before PZ-54.
        raise _refuse(CONCERN_OFFER_ONLY)
    patch = _validate(FactPatch, body).model_dump(exclude_unset=True)
    member_text = _member_edits_text(user, via, patch)
    if "area" in patch:
        patch["at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return await _patch(uid, "facts", fact_id, patch, via, member_text)


@me_router.delete("/me/assistant-profile/facts/{fact_id}", status_code=204,
                  response_class=Response,
                  summary="Forget one fact of the assistant profile (PZ-1)")
async def delete_fact(
    fact_id: str,
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> Response:
    """Forget one fact. 404 when the member has no such fact."""
    uid = _member(user)
    return await _remove(uid, "facts", fact_id, _via(x_profile_via))


@me_router.post("/me/assistant-profile/aliases", status_code=201,
                summary="Add one alias to the assistant profile (PZ-1)")
async def add_alias(
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> dict[str, Any]:
    """Add one alias. 422 when the address is not a person or a member of
    the org (PZ-5)."""
    uid = _member(user)
    via = _via(x_profile_via)
    alias = _validate(AliasIn, body)
    return await _add(uid, "aliases",
                      {"id": _new_id("a"), "alias": alias.alias, "email": alias.email},
                      via)


@me_router.patch("/me/assistant-profile/aliases/{alias_id}",
                 summary="Change one alias of the assistant profile (PZ-1)")
async def edit_alias(
    alias_id: str,
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> dict[str, Any]:
    """Change the alias or the email. A new email gets the check of the add.
    404 when the member has no such alias."""
    uid = _member(user)
    via = _via(x_profile_via)
    patch = _validate(AliasPatch, body)
    return await _patch(uid, "aliases", alias_id, patch.model_dump(exclude_unset=True), via)


@me_router.delete("/me/assistant-profile/aliases/{alias_id}", status_code=204,
                  response_class=Response,
                  summary="Forget one alias of the assistant profile (PZ-1)")
async def delete_alias(
    alias_id: str,
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> Response:
    """Forget one alias. 404 when the member has no such alias."""
    uid = _member(user)
    return await _remove(uid, "aliases", alias_id, _via(x_profile_via))


@me_router.post("/me/assistant-profile/undo",
                summary="Undo the last chat change of the assistant profile (PZ-6a)")
async def undo_assistant_profile(
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> dict[str, Any]:
    """Undo the member's last chat change, from :data:`LAST_CHANGE`.

    Only a chat write (``X-Profile-Via``) records a change, so only a chat
    call undoes one. The web card undoes with its own inverse call. 404
    with :data:`UNDO_NOTHING`, :data:`UNDO_TOO_OLD` or
    :data:`UNDO_CHANGED` when nothing can be undone. The read and the write
    run under ONE row lock, so a concurrent write waits. It ignores
    ``learning``: an undo puts the member's profile back, and learns
    nothing new.
    """
    uid = _member(user)
    if _via(x_profile_via) is None:
        raise _refuse("an undo of a chat change comes from the chat")

    async def _run(db: Any) -> dict[str, Any]:
        row = (await db.execute(_sql(_READ_LOCKED_SQL), {"uid": uid})).first()
        raw = _as_dict(row[0]) if row is not None else None
        last = raw.get(LAST_CHANGE) if isinstance(raw, dict) else None
        out, why = undo_last_change(raw, time.time())
        if out is None:
            raise HTTPException(status_code=404, detail=why)
        _check_caps(out)
        await db.execute(_sql(_UNDO_WRITE_SQL), {"uid": uid, "p": json.dumps(out)})
        return {k: last[k] for k in ("op", "key", "list") if k in last}

    return {"undone": await _write(uid, "undo", _run)}


# ── The interview (PZ-26, personalization.md §14.3 and §14.4) ──────────────
#
# The state of the interview is the optional key ``interview`` of the column:
# ``{started_at, last_asked_at, areas: {<area>: {state, at}}}``. The server
# sets every time. A mark is not a change of the member's words, so it writes
# no ``last_change`` and it does not count in the budget of the profile. The
# routes take no flag, like their siblings: the org switch (PZ-25) governs
# the block, the tools and the web app, and the write routes never read it.

#: The 422 of a reset from the chat. The member resets in Settings.
INTERVIEW_RESET_IN_SETTINGS = "reset the interview in Settings, not from the chat"

#: The 422 of a chat mark ``asked`` with no sitting and no question due.
NO_SITTING = "no sitting is under way and no question is due"

#: DELETE the whole interview: only the one key goes, and the facts stay.
_INTERVIEW_CLEAR_SQL = (
    "UPDATE user_settings SET assistant_profile = assistant_profile - 'interview', "
    "updated_at = now() WHERE organization_id = {org} AND user_id = :uid "
    "AND jsonb_typeof(assistant_profile) = 'object'"
)


def _area(area: str) -> str:
    if area not in AREAS:
        raise _refuse(f"the area is one of {', '.join(AREAS)}")
    return area


def _now() -> datetime:
    return datetime.now(UTC)


async def _interview_write(uid: str, via: str | None, build: Any,
                           check: Any = None) -> dict[str, Any]:
    """Change ``interview`` in one transaction. ``build(current)`` gives the
    new value, and the row lock makes two marks of one member wait.
    ``check(profile, last_change)`` reads the whole stored profile and the
    raw last chat change under the same lock, and may refuse before anything
    is written."""
    params_where = _LEARNING_NOT_OFF if via is not None else ""

    async def _run(db: Any) -> Any:
        await _learning_gate(db, uid, via)
        row = (await db.execute(_sql(_READ_LOCKED_SQL), {"uid": uid})).first()
        raw = _as_dict(row[0]) if row is not None else None
        profile = stored_profile(raw)
        if check is not None:
            check(profile, raw.get(LAST_CHANGE) if isinstance(raw, dict) else None)
        current = profile.get("interview")
        new = build(current)
        stored = await _upsert(
            db, uid, _NEW_KEY, _MERGE_KEY,
            {"pkey": "interview", "pval": json.dumps(new)}, params_where)
        if stored is None:
            raise HTTPException(status_code=409, detail=LEARNING_OFF)
        _check_caps(stored)
        return stored

    stored = await _write(uid, "interview", _run)
    return stored_profile(stored).get("interview") or {}


@me_router.post("/me/assistant-profile/interview",
                summary="Start the assistant interview (PZ-26)")
async def start_assistant_interview(
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> dict[str, Any]:
    """Set ``started_at`` once. It marks no area, so no question is due
    until a sitting asks one. "No thanks" to the offer calls it with no body.
    Body ``{"sitting": true}`` also sets ``sitting_at``: the member starts a
    sitting, and for two hours the chat may mark an area ``asked``.

    Body ``{"stop": true}`` is "stop asking" (PZ-32 repair, P1-1). In one
    transaction it sets ``stopped_at`` and marks ``never`` each area that is
    not answered (``stop_interview``). No area opens again, a new area of a
    later release included, until a reset in Settings."""
    from acb_common.assistant_profile import start_interview, stop_interview

    uid = _member(user)
    via = _via(x_profile_via)
    # No body is a "no thanks". A direct call gets the `Body` default object,
    # which is no body either.
    raw = body if isinstance(body, (dict, list, str, int, float, bool)) else {}
    start = _validate(InterviewStart, raw)
    if start.sitting and start.stop:
        raise _refuse("give sitting or stop, not both")
    if start.stop:
        return await _interview_write(uid, via, lambda cur: stop_interview(cur, _now()))
    return await _interview_write(
        uid, via, lambda cur: start_interview(cur, _now(), start.sitting))


@me_router.post("/me/assistant-profile/interview/{area}",
                summary="Mark one interview area (PZ-26)")
async def mark_assistant_interview(
    area: str,
    body: Any = Body(default=None),
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
) -> dict[str, Any]:
    """Body ``{"state": asked|answered|skipped|never}``. The server sets the
    time. ``asked`` also sets ``last_asked_at``, and the first mark sets
    ``started_at``. A chat mark is a 409 while ``learning`` is off.

    A chat mark ``answered`` needs a FRESH saved answer for the area
    (``area_has_answer``): one no older than the area's entry, the start,
    the sitting and the last reset. Without one it is a 422 with the detail
    ``{"reason": "no_answer", "message": ...}``, so a refused save never
    closes an area (incident 2026-10-27). Settings is not limited."""
    uid = _member(user)
    via = _via(x_profile_via)
    _area(area)
    mark = _validate(InterviewMark, body)

    def _check(profile: dict[str, Any], last_change: Any) -> None:
        if (via is not None and mark.state == "answered"
                and not area_has_answer(profile, area, last_change)):
            raise HTTPException(status_code=422,
                                detail={"reason": NO_ANSWER, "message": NO_ANSWER_TEXT})

    def _build(cur: Any) -> dict[str, Any]:
        now = _now()
        # A chat mark `asked` needs a sitting or a due question (§14.4). A
        # member who declined has neither. Settings is not limited.
        if via is not None and mark.state == "asked" and not may_ask(cur, now):
            raise _refuse(NO_SITTING)
        # A chat `asked` never takes an `answered` area back: only a reset
        # in Settings opens it (second review, 2026-10-27).
        entry = ((cur or {}).get("areas") or {}).get(area) or {}
        if via is not None and mark.state == "asked" and entry.get("state") == "answered":
            return dict(cur)
        return apply_interview_mark(cur, area, mark.state, now)

    return await _interview_write(uid, via, _build, _check)


@me_router.delete("/me/assistant-profile/interview/{area}", status_code=204,
                  response_class=Response,
                  summary="Reset one interview area (PZ-26)")
async def reset_assistant_interview_area(
    area: str,
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
    x_profile_offer: str | None = Header(default=None),
) -> Response:
    """The area is open again. The facts stay. A chat call is a 422 unless
    the member said yes on the card (:func:`_chat_delete`, PAR-14).
    ``reset_at`` records the time, so a fact from before the reset never
    answers the area again. A reset ends a stop, and only this area opens
    (``reset_interview_area``, PZ-32 repair)."""
    from acb_common.assistant_profile import reset_interview_area

    uid = _member(user)
    _chat_delete(user, _via(x_profile_via), x_profile_offer, INTERVIEW_RESET_IN_SETTINGS)
    _area(area)
    await _interview_write(uid, None, lambda cur: reset_interview_area(cur, area, _now()))
    return Response(status_code=204)


@me_router.delete("/me/assistant-profile/interview", status_code=204,
                  response_class=Response,
                  summary="Reset the whole interview (PZ-26)")
async def reset_assistant_interview(
    user: UserContext = Depends(get_current_user),
    x_profile_via: str | None = Header(default=None),
    x_profile_offer: str | None = Header(default=None),
) -> Response:
    """The key ``interview`` goes, so the offer can come again. The facts
    stay. A chat call is a 422 unless the member said yes on the card
    (:func:`_chat_delete`, PAR-14)."""
    uid = _member(user)
    _chat_delete(user, _via(x_profile_via), x_profile_offer, INTERVIEW_RESET_IN_SETTINGS)

    async def _run(db: Any) -> None:
        await db.execute(_sql(_INTERVIEW_CLEAR_SQL), {"uid": uid})

    await _write(uid, "interview_reset", _run)
    return Response(status_code=204)
