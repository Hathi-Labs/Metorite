"""The approval store of the app door: the writes of an app run (MCP-P1b-1).

Spec: ``project-docs/specs/external_agent_access.md`` §19.5, AD-5, AD-13 and
AD-16 of §19.12, and row MCP-P1b-1 of §19.13.

An outside agent (the MCP door) or a Studio write asks the member to approve
ONE call. The request waits on an agent run that names an app and no task
(migration ``pm_agent_runs_app_subject``). The member decides on
``AppRequestCard`` in Integrations, AI agents. Then the caller spends the
request once, through ``acb_auth.app_requests.spend``, and runs the STORED
call.

* :func:`open_request` opens one app run and writes one elicitation that the
  SERVER types: ``content_metadata.request`` holds the source, the app, the
  op, the class, the exact call, its digest, its binding, the card and the
  expiry. The request id is the id of that elicitation. Nothing runs.
* :func:`decide` writes the member's answer. An approve moves the run to
  ``in_progress``. A decline closes it (``app_close``).
* :func:`read_request` and :func:`list_open` read the stored request of the
  member, never the call of another member.
* :func:`list_waiting` reads the live requests of ONE connection, with no
  call and no card, for the ``waiting`` key of ``list_apps`` (MCP-P1b-2).

**This module is the one writer of app runs.** ``routes/projects/agent_runs``
stays the one writer of task runs, and this module reuses its status machine
(``transition``, with the events ``app_ask`` and ``app_close``), its lock
(``_lock_run``), its clock (``_clock``) and its move (``_move_run``). It
forks none of them. :func:`_write_app_activity` is the app variant of
``_write_activity``: it writes no task comment and no bell, because
``pm_notifications.task_id`` is NOT NULL. The home of a request is the list.

**The rules (D2, D6 and D8 of the audit).**

* The org is the bound session's and the member is ``user.email``. Neither
  comes from request input (R5, R11). The class comes from the manifest or
  ``OBJECT_OP_CLASSES``, never from the caller. Class A and X are refused.
* A call over :data:`MAX_CALL_BYTES` of JSON gets 413 ``payload_too_large``,
  because the card shows all or nothing. A key that holds a word of
  :data:`SECRET_WORDS`, at any depth, gets 422 ``secret_in_payload``, and
  nothing is stored. It refuses, and drops nothing, because a dropped key
  changes what runs.
* The same idempotency key with the same call gives the first request. The
  same key with another call is 409.
* At most :data:`OPEN_CAP` live requests for each connection, or for each
  member and app of a Studio request (AD-13). The count reads the expiry,
  because no sweeper closes a request that expired.
* A request lives :data:`REQUEST_TTL`. Each read and each spend checks the
  expiry against the clock of the database.
* A held sandbox row (STU-CE-4d-1) is one request with a ``held`` link: the
  card id and the row id of ``gateway.sandbox_batch``. Its expiry is the
  deadline of the batch, which the caller gives, and never later than
  :data:`REQUEST_TTL`. All the rows of one card count as ONE unit of the
  cap, and one card holds at most :data:`MAX_HELD_ROWS` rows. The link holds
  two ids only. The org and the member still come from the caller (R5).

Fences: ``tests/unit/test_app_requests_r8.py`` (R8) and
``test_every_pm_agent_runs_query_names_its_subject`` in the same file.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from acb_auth import agent_oauth
from acb_auth import app_requests as store
from acb_common import get_logger, get_settings
from acb_common.brand import branded
from acb_common.studio_fields import FIELD_TYPES
from acb_skills.untrusted import is_invisible
from fastapi import HTTPException
from sqlalchemy import text

from gateway.routes.projects import agent_runs
from gateway.routes.projects.core import from_jsonb, wire

_log = get_logger("gateway.app_requests")


def requests_allowed(organization_id: str | None) -> bool:
    """True when ``APP_REQUESTS_ORGS`` holds the org, or holds ``*``. Default
    OFF. The ONE reader of the flag (fix round 1, review P2-1).

    It is the dark switch of the store, because ``AGENT_ACCESS_ENABLED`` is
    on in production. The org comes from the session, never from request
    input (R5). It reads the settings on each call, so a flag reload applies
    a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "app_requests_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed

#: A request lives this long (EA3-40 rule 5, §19.5 "The timeout").
REQUEST_TTL = agent_runs.ARCHIVE_REQUEST_TTL

#: The largest call that a card shows, in bytes of compact JSON (D8 rule 1).
MAX_CALL_BYTES = 32 * 1024

#: The most levels of lists and objects in the body of a call (task 6776).
#: The body itself is level 1. The card draws each level, and the checks below
#: call themselves for each one.
MAX_CALL_DEPTH = 20

#: The live requests of one connection, or of one member and app (AD-13).
OPEN_CAP = 20

#: The most requests that one list returns.
LIST_LIMIT = 50

#: The most rows of one held card (STU-CE-4d-1). It is
#: ``gateway.sandbox_batch.MAX_ROWS``. A test holds the two equal, because
#: an import of that module here would make a cycle when CE-4d-2 lands.
MAX_HELD_ROWS = 25

#: The app, the source and the client stamp of a held sandbox row (CE-4d
#: decision 4). The subject is the id of the package.
HELD_SOURCE = "studio"
HELD_APP = "studio"
HELD_VIA = "studio:module"

#: The two keys of the ``held`` link. Any other key is refused.
HELD_KEYS: frozenset[str] = frozenset({"card_id", "row_id"})

#: A key whose name holds one of these words never enters a request (D8 rule
#: 4). The same words as ``agent_edge.tools.SECRET_WORDS``. A test holds the
#: two lists equal.
SECRET_WORDS: tuple[str, ...] = ("token", "secret", "password", "credential", "api_key")

#: The largest integer that a browser's JSON parse keeps exactly (review P2-2).
#: Past it, the card would show a number other than the one that runs.
MAX_SAFE_INT = 2**53 - 1

#: The joiners that an emoji and Indic text need. ``is_invisible`` counts
#: them, because they draw no glyph of their own, but they change no word
#: that the card shows, so a request may hold them (re-review P2).
JOINERS: frozenset[str] = frozenset({"\u200c", "\u200d"})

#: The classes that wait for the member. A is a read and X is on no door.
ASKING_CLASSES: tuple[str, ...] = ("B", "C")

#: The text of the elicitation, fixed by the server. The agent sends no text.
REQUEST_BODY = (
    "The agent asks to make this change. Only the member of this request can "
    "approve or decline it."
)

#: The two options of every app request. The server fixes them.
OPTIONS: tuple[agent_runs.OptionIn, ...] = (
    agent_runs.OptionIn(id=store.APPROVE, label="Approve"),
    agent_runs.OptionIn(id=store.DECLINE, label="Decline"),
)

#: The class line of the card (§19.5, "The card").
CLASS_LINES: dict[str, str] = {
    "B": "You can undo this in {app}.",
    "C": "This is hard to undo.",
}

#: The stable codes of a refusal.
PAYLOAD_TOO_LARGE = "payload_too_large"
SECRET_IN_PAYLOAD = "secret_in_payload"
TOO_MANY_REQUESTS = "too_many_requests"
TOO_MANY_ROWS = "too_many_rows"
HELD_ROW_TAKEN = "held_row_taken"
CLASS_REFUSED = "class_refused"
KEY_REUSED = "idempotency_key_reused"
ALREADY_DECIDED = "already_decided"
REQUEST_EXPIRED = "request_expired"
BAD_ARGS = "bad_args"

_APP = re.compile(r"[a-z]{1,32}")
_OP = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_SUBJECT = re.compile(r"[A-Za-z0-9_.:-]{0,64}")
_VIA = re.compile(r"(mcp|studio):[a-z0-9:_.-]{1,60}")
#: The ids of ``gateway.sandbox_batch``: ``uuid4().hex`` for a card, and
#: ``row-<index>`` for a row. A test holds them equal to that module.
_HELD_CARD = re.compile(r"[0-9a-f]{32}")
_HELD_ROW = re.compile(r"row-[0-9]{1,2}")
_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def _refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, "message": message})


@dataclass(frozen=True)
class Opened:
    """A request that :func:`open_request` opened or found again."""

    request_id: str
    run_id: str
    state: str
    expires_at: str
    created: bool


@dataclass(frozen=True)
class Decided:
    """The member's answer to one request."""

    request_id: str
    run_id: str
    decision: str
    state: str
    created: bool


# ── The checks of a call (D8) ───────────────────────────────────────────────


def _too_deep(value: Any) -> bool:
    """True when *value* nests more than :data:`MAX_CALL_DEPTH` levels of lists
    and objects (task 6776). It is a loop, never a call to itself, and it stops
    at the limit. So it runs before each check that calls itself, and before
    the size, because ``json.dumps`` calls itself too."""
    level = [value]
    for _ in range(MAX_CALL_DEPTH + 1):
        level = [item for item in level if isinstance(item, (Mapping, list, tuple))]
        if not level:
            return False
        level = [inner for item in level
                 for inner in (item.values() if isinstance(item, Mapping) else item)]
    return True


def _holds_secret_key(value: Any) -> bool:
    """True when a key of *value*, at any depth, holds a word of
    :data:`SECRET_WORDS`."""
    if isinstance(value, Mapping):
        for name, inner in value.items():
            if any(word in str(name).lower() for word in SECRET_WORDS):
                return True
            if _holds_secret_key(inner):
                return True
        return False
    if isinstance(value, (list, tuple)):
        return any(_holds_secret_key(inner) for inner in value)
    return False


def _unshowable(value: Any) -> bool:
    """True when *value*, at any depth, holds a value that the card cannot
    show exactly, or that Postgres cannot store (review P2-2 and P3-2):

    * an integer past :data:`MAX_SAFE_INT` either way, which a browser
      parses to another number;
    * a number that is not finite (NaN, Infinity), which is no JSON;
    * a float with an exponent in its JSON text, or a negative zero
      (MCP-P1b-2 review P2). JSONB stores a number as ``numeric``, so
      ``1e+16`` reads back as ``10000000000000000`` and ``-0.0`` as
      ``0.0``. The body bytes then change, and each send of the approved
      call gets ``approval_mismatch``;
    * a text, or a key, that holds U+0000 or half of a surrogate pair, which
      JSONB refuses and UTF-8 cannot write (BRAIN-8c);
    * a text, or a key, that holds a character with no glyph (re-review
      P2): a bidi control, the tag block, U+200B, U+2060, U+FEFF, U+00AD
      and each other format character. The card would draw it as nothing,
      so a short title could hide words, or the stored text could differ
      from the text that the member approved. Show all or refuse. The ONE
      rule is ``acb_skills.untrusted.is_invisible``, less :data:`JOINERS`.
    """
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return abs(value) > MAX_SAFE_INT
    if isinstance(value, float):
        return (not math.isfinite(value) or "e" in repr(value)
                or (value == 0 and math.copysign(1.0, value) < 0))
    if isinstance(value, str):
        return any(ch == "\x00" or "\ud800" <= ch <= "\udfff"
                   or (is_invisible(ch) and ch not in JOINERS) for ch in value)
    if isinstance(value, Mapping):
        return any(_unshowable(str(k)) or _unshowable(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_unshowable(v) for v in value)
    return False


def check_shown(call: Mapping[str, Any]) -> None:
    """Refuse a call that the card cannot show exactly (:func:`_unshowable`)."""
    # Before each check that calls itself (task 6776).
    if _too_deep(call.get("body")):
        raise _refuse(422, BAD_ARGS,
                      f"The change has too many levels of lists and objects. The card shows "
                      f"at most {MAX_CALL_DEPTH} levels.")
    if _unshowable(call):
        raise _refuse(422, BAD_ARGS,
                      "The change holds a value that the card cannot show exactly: a whole "
                      "number past 2^53 - 1, a number that is not finite, U+0000, half of a "
                      "surrogate pair, or a character with no glyph.")


#: STU-FILE Q3. The most file entries of one card.
MAX_CARD_FILES = 200
_CARD_FILE_FIELD = re.compile(r"[a-z][a-z0-9_]{0,47}", re.ASCII)
#: STU-FILE Q3 (D8 rule 1). The change of one file on a card. ``add`` holds
#: the name of the staged upload, and ``remove`` may hold the name of the file
#: that the record holds. No entry holds an id.
CARD_FILE_CHANGES = frozenset({"add", "keep", "remove", "unknown"})


def _clean_files(files: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """STU-FILE Q3. The files of a card as ``{"field", "change"}``, with the
    ``name`` of an ``add``, and nothing else: no id. A file of a line of the
    save (C13, review P2-2) also holds ``list``, the key of the lines field, and
    ``line``, its place from 1. The caller reads them from the staged rows and
    the record, so a bad shape is a fault of the server, never of the agent."""
    out: list[dict[str, Any]] = []
    for f in files or ():
        field, change, name = f.get("field"), f.get("change"), f.get("name")
        if (not isinstance(field, str) or not _CARD_FILE_FIELD.fullmatch(field)
                or change not in CARD_FILE_CHANGES):
            raise ValueError("a file of a card is a field key and a change")
        if change == "add" and (not isinstance(name, str) or not 0 < len(name) <= 255):
            raise ValueError("an added file of a card has a name")
        if change in ("add", "remove") and isinstance(name, str) and 0 < len(name) <= 255:
            entry: dict[str, Any] = {"field": field, "change": change, "name": name}
        else:
            entry = {"field": field, "change": change}
        lines, place = f.get("list"), f.get("line")
        if lines is not None or place is not None:
            if (not isinstance(lines, str) or not _CARD_FILE_FIELD.fullmatch(lines)
                    or isinstance(place, bool) or not isinstance(place, int) or place < 1):
                raise ValueError("a file of a line names its list and its place")
            entry |= {"list": lines, "line": place}
        out.append(entry)
    if len(out) > MAX_CARD_FILES:
        raise ValueError(f"a card names at most {MAX_CARD_FILES} files")
    return out


def is_field_key(value: Any) -> bool:
    """True when *value* is a field key that a card may name."""
    return isinstance(value, str) and _CARD_FILE_FIELD.fullmatch(value) is not None


def _clean_place(raw: Mapping[str, Any]) -> dict[str, Any]:
    """The place of one field of a Studio write: its key, and for a field of a
    line the key of the lines field (``list``) with the place from 1 (``line``)."""
    field, lines, place = raw.get("field"), raw.get("list"), raw.get("line")
    if not isinstance(field, str) or not _CARD_FILE_FIELD.fullmatch(field):
        raise ValueError("a field of a card has a field key")
    if lines is None and place is None:
        return {"field": field}
    if (not isinstance(lines, str) or not _CARD_FILE_FIELD.fullmatch(lines)
            or isinstance(place, bool) or not isinstance(place, int) or place < 1):
        raise ValueError("a field of a line names its list and its place")
    return {"field": field, "list": lines, "line": place}


def _clean_type(raw: Mapping[str, Any]) -> dict[str, Any]:
    """One entry of ``card.fields.types``: the field, its type, its list for a
    field of a line, and the bounds of a rating."""
    field, kind, lines = raw.get("field"), raw.get("type"), raw.get("list")
    if (not isinstance(field, str) or not _CARD_FILE_FIELD.fullmatch(field)
            or kind not in FIELD_TYPES
            or (lines is not None
                and not (isinstance(lines, str) and _CARD_FILE_FIELD.fullmatch(lines)))):
        raise ValueError("a type of a card names a field and a field type")
    out: dict[str, Any] = {"field": field, "type": kind}
    if lines is not None:
        out["list"] = lines
    for bound in ("min", "max"):
        if raw.get(bound) is not None:
            out[bound] = int(raw[bound])
    return out


def clean_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Task 6775. What the server knows of the fields of a Studio write:

    * ``types``: the type of each field, one entry for each field of the record
      and of each lines field, from the stored object and never from the caller;
    * ``names``: for a relation, the name of each linked record in the order of
      the value, or None for one that the member may not read. It holds no id;
    * ``blanks``: each field whose blank text the store reads as no change.

    The server builds it, so a bad shape is a fault of the server. It is in no
    digest: the digest covers the call. The spend compares the ``types``. They are in
    the order of their keys, so a field that only moves is no other type."""
    names = [{**_clean_place(n), "names": [card_record_name(one) for one in n["names"]]}
             for n in fields.get("names") or ()]
    blanks = [_clean_place(b) for b in fields.get("blanks") or ()]
    types = sorted((_clean_type(t) for t in fields.get("types") or ()),
                   key=lambda t: (t.get("list") or "", t["field"]))
    return {"types": types,
            **({"names": names} if names else {}),
            **({"blanks": blanks} if blanks else {})}


#: BRAIN-8c. The most characters of a text of a record on a card: the name of
#: the record and an old value. A longer one shows its start, and the entry says
#: so (``cut``). A NEW value is never cut: ``open_request`` refuses a call that
#: is too large.
MAX_CARD_NAME = 300
MAX_CARD_OLD = 2000
#: A change names at most this many fields.
MAX_CARD_ROWS = 40
CARD_CHANGE_KINDS = frozenset({"update", "create"})
#: The levels of a parent of a project (``projects.core.node_level``).
CARD_LEVELS = frozenset({"space", "folder", "project", "subproject"})
MAX_CARD_UNIT = 8
_CARD_LABEL = re.compile(r"[A-Za-z][A-Za-z ()%]{0,47}", re.ASCII)


def _record_text(value: Any, limit: int) -> tuple[Any, bool]:
    """A value of a record as the card may draw it, and True when it was cut.
    The record holds it, so the store cannot refuse it as it refuses a new
    value. A character with no glyph becomes U+FFFD, so it hides no word."""
    if not isinstance(value, str):
        return (value if value is None or isinstance(value, (bool, int, float))
                else None), False
    shown = "".join("\ufffd" if is_invisible(ch) and ch not in JOINERS else ch for ch in value)
    return shown[:limit], len(shown) > limit


def _card_label(value: Any) -> str:
    if not isinstance(value, str) or not _CARD_LABEL.fullmatch(value):
        raise ValueError("a label of a card is the server's")
    return value


def _place_name(value: Any) -> dict[str, Any]:
    """A name of a record on ONE line, so it cannot draw a line that looks like
    a row of the card. ``cut`` says that the name was longer."""
    shown, cut = _record_text(value, MAX_CARD_NAME)
    name = " ".join(str(shown or "").split()) or "No name"
    return {"name": name, "cut": True} if cut else {"name": name}


#: BRAIN-8c. The most characters of the name of a Studio app on a card. The owner
#: of the app writes it, so a long one could hold a sentence of its own.
MAX_CARD_APP = 60


def card_app_name(value: Any) -> str:
    """The name of a Studio app for a card: one line, no character that a member
    cannot see, and at most :data:`MAX_CARD_APP` characters. ``""`` for none."""
    if not isinstance(value, str) or not value.strip():
        return ""
    name = _place_name(value)["name"]
    return name if len(name) <= MAX_CARD_APP else name[:MAX_CARD_APP - 1].rstrip() + "…"


def card_record_name(value: Any) -> str | None:
    """Task 6775. The name of a linked record for a card: one line, with no
    character that a member cannot see, cut with "…" at :data:`MAX_CARD_NAME`.
    None for a record with no name to show."""
    if not isinstance(value, str) or not value.strip():
        return None
    place = _place_name(value)
    return place["name"] + ("…" if place.get("cut") else "")


def clean_change(change: Mapping[str, Any]) -> dict[str, Any]:
    """BRAIN-8c. The change of a core write as the card draws it: its kind, the
    ``place`` (the label of the server and the name that the record holds), and
    one row for each field: ``key``, ``label``, ``new`` and, for an update,
    ``old``. An amount also has its currency (``unit``, ``old_unit``). A place may
    have its ``path`` (the level and the name of each parent, from the top), the
    mark ``hidden`` for a parent that the member may not see, the mark ``more`` for
    a path that is cut, and its ``facts``.
    ``notes`` are sentences of the server. The server builds it from reads as the member, so a bad shape is a
    fault of the server. It is in no digest: the digest covers the call."""
    place = change.get("place")
    rows = change.get("rows")
    if change.get("kind") not in CARD_CHANGE_KINDS or not isinstance(place, Mapping) \
            or not isinstance(rows, Sequence) or not 0 < len(rows) <= MAX_CARD_ROWS:
        raise ValueError("a change of a card has a kind, a place and its rows")
    where: dict[str, Any] = {"label": _card_label(place.get("label")),
                             **_place_name(place.get("name"))}
    if place.get("path"):
        where["path"] = [{**_place_name(p["name"]),
                          "level": p["level"] if p.get("level") in CARD_LEVELS else "project"}
                         for p in place["path"]]
    for mark in ("hidden", "more"):
        if place.get(mark):
            where[mark] = True
    if place.get("facts"):
        where["facts"] = [{"label": _card_label(f["label"]), "value": _place_name(f["value"])["name"]}
                          for f in place["facts"]]
    out: list[dict[str, Any]] = []
    for row in rows:
        new = row.get("new")
        if not isinstance(new, (str, int, float, bool)):
            raise ValueError("a row of a change has a plain new value")
        entry: dict[str, Any] = {"key": str(row["key"])[:64],
                                 "label": _card_label(row.get("label")), "new": new}
        if change["kind"] == "update":
            entry["old"], cut = _record_text(row.get("old"), MAX_CARD_OLD)
            if cut:
                entry["old_cut"] = True
        for unit in ("unit", "old_unit"):
            if row.get(unit):
                entry[unit] = _place_name(row[unit])["name"][:MAX_CARD_UNIT]
        out.append(entry)
    notes = [str(n) for n in change.get("notes") or ()]
    return {"kind": change["kind"], "place": where, "rows": out,
            **({"notes": notes} if notes else {})}


def _clean_call(call: Mapping[str, Any]) -> dict[str, Any]:
    """The call as the request stores it: the method, the template, the path,
    the sorted query pairs, the body and ``if_match``. A call of another
    shape is a server error, because only the server builds a call."""
    method = str(call.get("method") or "").upper()
    if method not in _METHODS:
        raise ValueError("an app request is a write")
    query = sorted((str(k), str(v)) for k, v in (call.get("query") or ()))
    if_match = call.get("if_match")
    return {
        "method": method,
        "template": str(call["template"]),
        "path": str(call["path"]),
        "query": [list(pair) for pair in query],
        "body": call.get("body"),
        "if_match": str(if_match) if if_match is not None else None,
    }


def _call_bytes(call: Mapping[str, Any]) -> int:
    return len(json.dumps(call, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8"))


def _key_digest(binding: str, key: str) -> str:
    """The ``idempotency_key`` of an app run: a hash of the binding and the
    key, so it never meets the key of a task run of the same member."""
    return hashlib.sha256(f"app_request\n{binding}\n{key}".encode()).hexdigest()


# ── The reads ───────────────────────────────────────────────────────────────

#: One request of one member: its elicitation, its run, its decision and
#: whether it is live. Each read of this module goes through it.
_REQUEST_SELECT = (
    "SELECT e.id AS request_id, e.run_id, e.content_metadata, e.created_at,"
    "       r.app, r.status, r.client_via, r.connection_id, r.member_email,"
    "       (CAST(e.content_metadata->'request'->>'expires_at' AS timestamptz)"
    "          > clock_timestamp()) AS live,"
    "       d.decision, d.created_at AS decided_at,"
    "       EXISTS (SELECT 1 FROM pm_agent_run_activities u"
    "                WHERE u.run_id = e.run_id AND u.type = 'action'"
    "                  AND u.content->>'action' = 'app_request_refused') AS unrun,"
    f"       {store.UNSURE_WHEN.format(run='e.run_id')} AS unsure"
    "  FROM pm_agent_run_activities e"
    "  JOIN pm_agent_runs r ON r.id = e.run_id"
    "  LEFT JOIN LATERAL ("
    "    SELECT p.content->'selected'->>0 AS decision, p.created_at"
    "      FROM pm_agent_run_activities p"
    "     WHERE p.run_id = e.run_id AND p.type = 'prompt' AND p.in_reply_to = e.id"
    "     ORDER BY p.seq LIMIT 1"
    "  ) d ON TRUE"
    " WHERE e.type = 'elicitation' AND r.app IS NOT NULL"
    "   AND e.content_metadata->'request'->>'kind' = 'app_write'"
    "   AND r.organization_id = CAST(:org AS uuid)"
    "   AND r.member_email = :me"
)


def _state(row: Any) -> str:
    """``awaiting``, ``approved``, ``declined``, ``done``, ``refused``,
    ``unknown`` or ``expired``. ``refused`` (task 5937) is an approved request
    that closed because its write was refused: nothing was saved, so it is never
    ``done``. ``unknown`` (BRAIN-8c) is a core write that was sent, and no answer
    of the app is on record."""
    if row.decision == store.DECLINE:
        return "declined"
    if row.decision == store.APPROVE and row.status == "completed":
        if getattr(row, "unrun", False):
            return "refused"
        return "unknown" if getattr(row, "unsure", False) else "done"
    if not row.live:
        return "expired"
    return "approved" if row.decision == store.APPROVE else "awaiting"


def _request_out(row: Any) -> dict[str, Any]:
    """The wire shape of one request: the server's frame and the stored call.
    The call holds text that the agent wrote, and the card marks it so."""
    request = (from_jsonb(row.content_metadata) or {}).get("request") or {}
    return {
        "request_id": str(row.request_id),
        "run_id": str(row.run_id),
        "state": _state(row),
        "decision": row.decision,
        "source": request.get("source"),
        "app": row.app,
        "subject": request.get("subject") or None,
        "op": request.get("op"),
        "class": request.get("cls"),
        "client_via": row.client_via,
        "card": request.get("card") or {},
        "call": request.get("call") or {},
        "expires_at": request.get("expires_at"),
        "created_at": wire(row.created_at),
        "decided_at": wire(row.decided_at),
    }


async def read_request(
    db: Any, *, org: str, member: str, request_id: str, binding: str | None = None,
) -> dict[str, Any] | None:
    """One request of *member*, or ``None``.

    With a *binding*, the request must be of that binding's connection too:
    an agent reads only the requests of its own connection (AD-16). A
    request of another member, of another org or of another connection is
    ``None``, and the caller answers 404.
    """
    rid = _uuid_or_none(request_id)
    if rid is None:
        return None
    sql = f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"
    params: dict[str, Any] = {"org": org, "me": _member(member), "rid": rid}
    if binding is not None:
        sql += " AND r.connection_id IS NOT DISTINCT FROM CAST(:conn AS uuid)"
        params["conn"] = store.binding_connection(binding)
    row = (await db.execute(text(sql), params)).fetchone()
    return _request_out(row) if row is not None else None


@dataclass(frozen=True)
class OpenList:
    """The requests that wait for a member: the newest rows, and how many
    live requests the page leaves out (fix round 1, a noted item)."""

    rows: list[dict[str, Any]]
    more: int


#: The open requests of one member, each row with the count of all of them.
#: The window count runs before the LIMIT, so it counts the rows left out.
_OPEN_SELECT = _REQUEST_SELECT.replace("SELECT ", "SELECT count(*) OVER () AS waiting, ", 1)


async def list_open(db: Any, *, org: str, member: str) -> OpenList:
    """The requests that wait for *member*: no decision yet and live, newest
    first, at most :data:`LIST_LIMIT`. ``more`` counts the live ones that the
    page leaves out, so the list can say so."""
    rows = (await db.execute(text(
        f"{_OPEN_SELECT} AND r.status = 'awaiting' AND d.decision IS NULL"
        "   AND CAST(e.content_metadata->'request'->>'expires_at' AS timestamptz)"
        "       > clock_timestamp()"
        " ORDER BY e.created_at DESC, e.id DESC LIMIT :limit"
    ), {"org": org, "me": _member(member), "limit": LIST_LIMIT})).fetchall()
    total = int(rows[0].waiting) if rows else 0
    return OpenList(rows=[_request_out(row) for row in rows],
                    more=max(total - len(rows), 0))


#: The live requests of ONE connection of the member that wait or are
#: approved and not spent (MCP-P1b-2, ``list_apps.waiting``). The index
#: ``pm_agent_runs_app_open_connection`` serves the status and the connection.
_WAITING_SQL = (
    f"{_REQUEST_SELECT}"
    "   AND r.connection_id = CAST(:conn AS uuid)"
    "   AND r.status IN ('awaiting', 'in_progress')"
    "   AND CAST(e.content_metadata->'request'->>'expires_at' AS timestamptz)"
    "       > clock_timestamp()"
    " ORDER BY e.created_at DESC, e.id DESC LIMIT :limit"
)


async def list_waiting(db: Any, *, org: str, member: str,
                       connection_id: str) -> list[dict[str, Any]]:
    """The live requests of the connection *connection_id* of *member*,
    newest first, at most :data:`OPEN_CAP` (MCP-P1b-2, §19.4).

    Each row holds the app, the request id, the op, the state (``awaiting``
    or ``approved``) and the expiry. It holds no call and no card, because
    ``list_apps`` names the requests only. The org is the bound session's
    and the member is ``user.email``. A request of another connection never
    shows (AD-16).
    """
    conn = _uuid_or_none(connection_id)
    if conn is None:
        return []
    rows = (await db.execute(text(_WAITING_SQL), {
        "org": org, "me": _member(member), "conn": conn, "limit": OPEN_CAP,
    })).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        request = (from_jsonb(row.content_metadata) or {}).get("request") or {}
        out.append({"app": row.app, "request_id": str(row.request_id),
                    "op": request.get("op"), "state": _state(row),
                    "expires_at": request.get("expires_at")})
    return out


# ── The one write of an activity on an app run ──────────────────────────────


async def _write_app_activity(
    db: Any,
    run: Any,
    *,
    kind: str,
    event: str,
    actor: str,
    via: str | None,
    body: str | None,
    key: str | None = None,
    options: tuple[agent_runs.OptionIn, ...] | None = None,
    request: dict[str, Any] | None = None,
    selected: str | None = None,
    in_reply_to: str | None = None,
    own: str | None = None,
) -> Any:
    """Write one activity on a LOCKED app run, in the caller's transaction,
    and move the run by the status machine of ``agent_runs``.

    Task 5053. *own* is the connection of the AGENT that opens the request,
    and the move binds it (the live arm of task 5019). So a revoke that
    commits after the insert moves no run, and the ask answers the 401 of
    branch 0. A member's decision is a person's move, and passes ``None``.

    The app variant of ``agent_runs._write_activity``: no task comment, no
    bell and no cap of ephemeral rows. A prompt is a person's word, so a run
    with no person present gets 403 here too (AUTO-7a).
    """
    run_id = str(run.id)
    agent_runs._refuse_a_marked_prompt(kind, run_id)
    new_status = agent_runs.transition(run.status, event)
    content: dict[str, Any] = {"body": body}
    content_metadata: dict[str, Any] | None = None
    signal: str | None = None
    signal_meta: dict[str, Any] | None = None
    if kind == "elicitation":
        signal = "select"
        signal_meta = {"options": [o.model_dump(exclude_none=True) for o in options or ()],
                       "allow_multiple": False}
        content_metadata = {"request": dict(request or {})}
    elif kind == "prompt":
        signal = "continue"
        labels = {o.id: o.label for o in OPTIONS}
        content.update({"signal": signal, "selected": [selected],
                        "labels": [labels.get(selected or "", selected)]})
        content_metadata = {"question_id": in_reply_to}
    ts = await agent_runs._clock(db)
    made = (await db.execute(text(
        "INSERT INTO pm_agent_run_activities "
        "(run_id, task_id, app, type, content, content_metadata, ephemeral, signal, "
        " signal_metadata, actor, actor_via, in_reply_to, idempotency_key) "
        "VALUES (CAST(:rid AS uuid), NULL, :app, :type, CAST(:content AS jsonb), "
        "        CAST(:cmeta AS jsonb), false, :signal, CAST(:smeta AS jsonb), "
        "        :actor, :via, CAST(:reply AS uuid), :key) "
        "ON CONFLICT DO NOTHING RETURNING *"
    ), {
        "rid": run_id, "app": run.app, "type": kind,
        "content": json.dumps(content, ensure_ascii=False),
        "cmeta": json.dumps(content_metadata, ensure_ascii=False)
        if content_metadata is not None else None,
        "signal": signal,
        "smeta": json.dumps(signal_meta) if signal_meta is not None else None,
        "actor": actor, "via": via, "reply": in_reply_to, "key": key,
    })).fetchone()
    if made is None:
        raise HTTPException(status_code=409, detail="Send the request again.")
    await agent_runs._move_run(db, run, new_status, ts=ts, user=None, via=None, own=own)
    return made


# ── Open (D2.B) ─────────────────────────────────────────────────────────────


def _member(member: str) -> str:
    return str(member or "").strip().lower()


def _uuid_or_none(value: object) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError):
        return None


#: The live requests under one cap: of one connection, or, for a Studio
#: request, of one member and app with no connection (AD-13, D6). The expiry
#: is part of the count, because no sweeper closes an expired run.
#: STU-CE-4d-1: all the live rows of one held card count as ONE unit. A
#: request with no ``held`` link counts by its own id, so its count is the
#: count of rows, as before.
_CAP_SQL = (
    "SELECT count(DISTINCT COALESCE("
    "         'held:' || (e.content_metadata->'request'->'held'->>'card_id'),"
    "         CAST(e.id AS text)))"
    "  FROM pm_agent_runs r"
    "  JOIN pm_agent_run_activities e ON e.run_id = r.id AND e.type = 'elicitation'"
    " WHERE r.app IS NOT NULL AND r.organization_id = CAST(:org AS uuid)"
    "   AND r.member_email = :me"
    "   AND r.status IN ('awaiting', 'in_progress')"
    "   AND CAST(e.content_metadata->'request'->>'expires_at' AS timestamptz)"
    "       > clock_timestamp()"
    "   AND ((CAST(:conn AS uuid) IS NOT NULL AND r.connection_id = CAST(:conn AS uuid))"
    "        OR (CAST(:conn AS uuid) IS NULL AND r.connection_id IS NULL AND r.app = :app))"
)

#: The rows of one held card of one member (STU-CE-4d-1): all of them, in
#: any state, the live open ones, and the ones of one row id in any state. A held row expires inside
#: :data:`REQUEST_TTL`, so the read looks back :data:`OPEN_WINDOW_SECONDS`
#: only, on the index ``pm_agent_runs_app_member``.
_HELD_CARD_SQL = (
    "SELECT count(*) AS held_rows,"
    "       count(*) FILTER (WHERE r.status IN ('awaiting', 'in_progress')"
    "         AND CAST(e.content_metadata->'request'->>'expires_at' AS timestamptz)"
    "             > clock_timestamp()) AS open_rows,"
    "       count(*) FILTER (WHERE"
    "         e.content_metadata->'request'->'held'->>'row_id' = :row) AS same_rows"
    "  FROM pm_agent_runs r"
    "  JOIN pm_agent_run_activities e ON e.run_id = r.id AND e.type = 'elicitation'"
    " WHERE r.app IS NOT NULL AND r.organization_id = CAST(:org AS uuid)"
    "   AND r.member_email = :me AND r.app = :app AND r.connection_id IS NULL"
    "   AND r.created_at > now() - make_interval(secs => :window)"
    "   AND e.content_metadata->'request'->'held'->>'card_id' = :card"
)

#: The first request of one idempotency key, by the hash of its binding.
_REPLAY_SQL = (
    "SELECT r.id AS run_id, e.id AS request_id, e.content_metadata"
    "  FROM pm_agent_runs r"
    "  JOIN pm_agent_run_activities e ON e.run_id = r.id AND e.type = 'elicitation'"
    " WHERE r.app IS NOT NULL AND r.organization_id = CAST(:org AS uuid)"
    "   AND r.member_email = :me AND r.idempotency_key = :key"
    " ORDER BY e.seq LIMIT 1"
)

#: Task 5005: the live arm of ``agent_runs.OWN_CONNECTION_LIVE_SQL``. ``:own``
#: is the connection of an MCP request, so a revoke that commits after the
#: check of :func:`open_request` still opens no run. A Studio request binds
#: NULL, and the arm holds. The org arm names the org of the request, as
#: each statement of this module does. A SELECT gives no column type to its
#: binds, so each value has its own CAST.
_INSERT_APP_RUN_SQL = (
    "INSERT INTO pm_agent_runs "
    "(task_id, app, member_email, connection_id, client_via, status, started_by, "
    " started_at, last_activity_at, last_agent_activity_at, idempotency_key) "
    "SELECT CAST(NULL AS uuid), CAST(:app AS text), CAST(:me AS text), "
    "       CAST(:cid AS uuid), CAST(:via AS text), 'created', CAST(:via AS text), "
    "       CAST(:ts AS timestamptz), CAST(:ts AS timestamptz), "
    "       CAST(:ts AS timestamptz), CAST(:key AS text) "
    f"{agent_runs.OWN_CONNECTION_LIVE_SQL}"
    "  AND own_conn.organization_id = CAST(:org AS uuid) "
    "ON CONFLICT DO NOTHING RETURNING id"
)


async def _lock_scope(db: Any, org_id: str, scope: str) -> None:
    """The lock of one cap: of one connection, or of one member and app of a
    Studio request. It holds to the end of the caller's transaction."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                     {"k": f"app_request:{org_id}:{scope}"})


#: How far back a live request can have opened: the life of a request, and
#: one hour more for the clock of the run row.
OPEN_WINDOW_SECONDS = int(REQUEST_TTL.total_seconds()) + 3600

#: The newest OPEN Studio request of one exact change (STU-B2c-2a, fix round
#: 2): awaiting, or approved and not spent, and live. A live request opened
#: inside :data:`OPEN_WINDOW_SECONDS`, so the read looks back that far only.
#: The index ``pm_agent_runs_app_member`` (organization_id, member_email,
#: created_at DESC) WHERE app IS NOT NULL serves it as a bounded range scan.
#: The window reads ``now()``, because the volatile ``clock_timestamp()``
#: cannot bound an index. The hour of :data:`OPEN_WINDOW_SECONDS` covers the
#: gap.
_OPEN_OF_CHANGE_SQL = (
    f"{_REQUEST_SELECT}"
    "   AND r.app = :app AND r.connection_id IS NULL"
    "   AND r.status IN ('awaiting', 'in_progress')"
    "   AND r.created_at > now() - make_interval(secs => :window)"
    "   AND e.content_metadata->'request'->>'binding' = :binding"
    "   AND e.content_metadata->'request'->>'digest' = :digest"
    "   AND CAST(e.content_metadata->'request'->>'expires_at' AS timestamptz)"
    "       > clock_timestamp()"
    " ORDER BY r.created_at DESC, e.id DESC LIMIT 1"
)


async def open_studio_request(
    db: Any, *, org: str, member: str, app: str, binding: str, digest: str,
    types: Sequence[Mapping[str, Any]] | None = None,
) -> Opened | None:
    """The open Studio request of one exact change, or ``None`` (STU-B2c-2a).

    It takes the lock of :func:`open_request` for this member and app FIRST,
    then reads once. So a second ask of the same change waits for the first
    one to commit, and then finds its request. A closed request (spent,
    declined or expired) is never the answer, so the caller opens a new one.
    One lock and one read, whatever the history of the change.

    Task 6775: with *types*, a card that holds other field types is no answer.
    Its units are of an older object, and its spend is refused. So the caller
    opens a new card. A card with no types (older than this task) still answers.
    """
    me = _member(member)
    org_id = _uuid_or_none(org)
    if org_id is None or not me:
        return None
    await _lock_scope(db, org_id, f"{me}:{app}")
    row = (await db.execute(text(_OPEN_OF_CHANGE_SQL), {
        "org": org_id, "me": me, "app": app, "binding": binding, "digest": digest,
        "window": OPEN_WINDOW_SECONDS,
    })).fetchone()
    if row is None:
        return None
    request = (from_jsonb(row.content_metadata) or {}).get("request") or {}
    shown = card_types(request.get("card"))
    if types is not None and shown is not None and shown != list(types):
        return None
    return Opened(request_id=str(row.request_id), run_id=str(row.run_id), state=_state(row),
                  expires_at=str(request.get("expires_at")), created=False)


def card_types(card: Any) -> list[Any] | None:
    """Task 6775. The field types that a stored card shows, or None for a card
    that holds none: an older card, or a card of another kind."""
    fields = card.get("fields") if isinstance(card, Mapping) else None
    types = fields.get("types") if isinstance(fields, Mapping) else None
    return types if isinstance(types, list) else None


async def _replay(db: Any, org: str, me: str, key_hash: str, *, app: str, op: str,
                  digest: str) -> Opened | None:
    """The first request of this key, or ``None``. Another call under the
    same key is 409."""
    found = (await db.execute(text(_REPLAY_SQL),
                              {"org": org, "me": me, "key": key_hash})).fetchone()
    if found is None:
        return None
    request = (from_jsonb(found.content_metadata) or {}).get("request") or {}
    if (request.get("digest"), request.get("app"), request.get("op")) != (digest, app, op):
        raise _refuse(409, KEY_REUSED,
                      "This idempotency_key asked for another change. Send a new key.")
    # The first request in its state now (verifier P3-8): a replay after an
    # approve, a decline or the expiry says so.
    now = (await db.execute(text(f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"),
                            {"org": org, "me": me, "rid": str(found.request_id)})).fetchone()
    return Opened(request_id=str(found.request_id), run_id=str(found.run_id),
                  state=_state(now) if now is not None else "awaiting",
                  expires_at=str(request.get("expires_at")), created=False)


def _clean_held(
    held: Mapping[str, Any] | None, *, source: str, app: str, subject: str, via: str,
    expires_at: datetime | None,
) -> dict[str, str] | None:
    """The ``held`` link as the request stores it, or ``None`` (STU-CE-4d-1).

    The link holds the card id and the row id of ``gateway.sandbox_batch``,
    each in its exact shape, and no other key and no free text. A held row
    is a Studio request of the module: source and app ``studio``, the stamp
    ``studio:module``, the package id as its subject, and a deadline. The
    server builds the link, so a bad one is a server error.
    """
    if held is None:
        return None
    if not isinstance(held, Mapping) or set(held) != HELD_KEYS:
        raise ValueError("the held link holds a card id and a row id, and no other key")
    card, row = held["card_id"], held["row_id"]
    if not (isinstance(card, str) and _HELD_CARD.fullmatch(card)
            and isinstance(row, str) and _HELD_ROW.fullmatch(row)):
        raise ValueError("the held link has a bad card id or row id")
    if (source, app, via) != (HELD_SOURCE, HELD_APP, HELD_VIA) or _uuid_or_none(subject) != subject:
        raise ValueError("a held row is a Studio request of the module, on one package")
    if expires_at is None:
        raise ValueError("a held row expires at the deadline of its batch")
    return {"card_id": card, "row_id": row}


def _expiry(ts: datetime, expires_at: datetime | None) -> datetime:
    """The expiry of a new request: *ts* plus :data:`REQUEST_TTL`, or the
    caller's deadline (STU-CE-4d-1).

    A deadline later than :data:`REQUEST_TTL` is refused, never clamped,
    because only a server bug makes one. A deadline at *ts* or before it is
    409 ``request_expired``, because the batch closed while the row opened.
    *ts* is the clock of the database.
    """
    if expires_at is None:
        return ts + REQUEST_TTL
    if not isinstance(expires_at, datetime) or expires_at.utcoffset() is None:
        raise ValueError("the deadline is a datetime with a time zone")
    if expires_at > ts + REQUEST_TTL:
        raise ValueError("the deadline is later than REQUEST_TTL")
    if expires_at <= ts:
        raise _refuse(409, REQUEST_EXPIRED,
                      "The time to approve this change is over. Ask again.")
    return expires_at.astimezone(ts.tzinfo)


async def _check_cap(db: Any, *, org_id: str, me: str, conn: str | None, app: str,
                     held: Mapping[str, str] | None) -> None:
    """429 when a new request would pass the cap (AD-13, D6), under the lock
    of :func:`_lock_scope`.

    A request with no ``held`` link adds one unit. A held row adds no unit
    when its card has a live open row already. A card that holds
    :data:`MAX_HELD_ROWS` rows, in any state, takes no more (STU-CE-4d-1).

    A held row whose card already has a request for its row id, in any
    state, is 409 :data:`HELD_ROW_TAKEN`. The settle of CE-4d-2 maps each
    request to one held row, so a second request could tick one write
    twice. The advisory lock of :func:`_lock_scope` serialises the opens of
    one member. So a second open reads after the first one commits.
    """
    live = int((await db.execute(text(_CAP_SQL),
                                 {"org": org_id, "me": me, "conn": conn, "app": app}))
               .scalar() or 0)
    if held is not None:
        card = (await db.execute(text(_HELD_CARD_SQL), {
            "org": org_id, "me": me, "app": app, "card": held["card_id"],
            "row": held["row_id"], "window": OPEN_WINDOW_SECONDS,
        })).one()
        if int(card.same_rows) > 0:
            raise _refuse(409, HELD_ROW_TAKEN,
                          "This row of the card already has a request. Send no second one.")
        if int(card.held_rows) >= MAX_HELD_ROWS:
            raise _refuse(429, TOO_MANY_ROWS,
                          "This card holds the most rows that it can. Ask in a new run.")
        if int(card.open_rows) > 0:
            return
    if live >= OPEN_CAP:
        raise _refuse(429, TOO_MANY_REQUESTS,
                      "Too many changes wait for the member. Wait for an answer first.")


async def open_request(
    db: Any,
    *,
    org: str,
    member: str,
    source: str,
    app: str,
    subject: str,
    op: str,
    cls: str,
    call: Mapping[str, Any],
    idempotency_key: str,
    connection_id: str | None,
    via: str,
    title: str = "",
    app_name: str = "",
    expires_at: datetime | None = None,
    held: Mapping[str, Any] | None = None,
    files: Sequence[Mapping[str, Any]] | None = None,
    fields: Mapping[str, Any] | None = None,
    change: Mapping[str, Any] | None = None,
    undo_in: str = "",
    class_line: str = "",
) -> Opened:
    """Open one app request that waits for *member*, in the caller's tenant
    transaction. Nothing runs.

    *org* is the org of the bound session and *member* is ``user.email``.
    *cls* comes from the manifest or ``OBJECT_OP_CLASSES``. *call* is the
    exact call that the spend gives back. *connection_id* is set for
    ``mcp`` and ``None`` for ``studio``. *title* and *app_name* are the
    server's words for the card, from the manifest.

    STU-CE-4d-1: *expires_at* is the deadline of a sandbox batch, and
    *held* links the request to one row of a held card. A caller that
    passes neither gets the request of before, with the expiry of
    :data:`REQUEST_TTL` and one unit of the cap.

    STU-FILE Q3 (slice 9, task 5777): *files* are the files of a Studio write,
    one ``{"field", "change", "name"?, "list"?, "line"?}`` for each file
    (``invoke._ask_files``).
    They go in ``request.card.files``, only when there is one, so the card of
    each other request stays the same. The card shows each name as a value
    under the mark of the agent, and no id. The digest covers the call and the
    binding only.

    Task 6775: *fields* is what the server knows of the fields of a Studio write
    (:func:`clean_fields`): the types, the names of the linked records and the
    blanks that change nothing. It goes in ``request.card.fields``.

    BRAIN-8c: *change* is the change of a core write (:func:`clean_change`),
    with names in place of ids. It goes in ``request.card.change``. *undo_in* is
    the server's name of the app that holds the record, for the class line.

    BRAIN-3 and BRAIN-8c: *class_line* takes the place of the line of
    :data:`CLASS_LINES`, for a change that its class describes wrongly. It is a
    server constant, never a text of the caller. The class of the request stays *cls*.
    """
    me = _member(member)
    org_id = _uuid_or_none(org)
    if source not in store.SOURCES or org_id is None or not me:
        raise ValueError("an app request needs a source, the org and the member")
    if cls not in ASKING_CLASSES:
        raise _refuse(422, CLASS_REFUSED,
                      "Only a change of class B or C waits for the member.")
    if not _APP.fullmatch(app) or not _OP.fullmatch(op) or not _SUBJECT.fullmatch(subject):
        raise ValueError("the app, the op or the subject has a bad shape")
    if not _VIA.fullmatch(via) or not via.startswith(f"{source}:"):
        raise ValueError("the stamp of the client does not match the source")
    held_link = _clean_held(held, source=source, app=app, subject=subject, via=via,
                            expires_at=expires_at)
    conn = _uuid_or_none(connection_id) if connection_id is not None else None
    if (source == "mcp") != (conn is not None):
        raise ValueError("an MCP request names its connection, and a Studio request none")
    bound = (await db.execute(text("SELECT current_setting('app.tenant_id', true)"))).scalar()
    if str(bound or "") != org_id:
        raise ValueError("the org is not the org of the bound session")

    card_files = _clean_files(files)
    card_fields = clean_fields(fields) if fields is not None else None
    card_change = clean_change(change) if change is not None else None
    stored = _clean_call(call)
    check_shown(stored)
    if _holds_secret_key(stored["body"]) or any(
            any(word in k.lower() for word in SECRET_WORDS) for k, _ in stored["query"]):
        raise _refuse(422, SECRET_IN_PAYLOAD,
                      branded("The change holds a key that names a secret. Metorite refuses it."))
    if _call_bytes(stored) > MAX_CALL_BYTES:
        raise _refuse(413, PAYLOAD_TOO_LARGE,
                      "The change is too large for the card to show. Make it smaller.")

    binding = (store.mcp_binding(conn) if conn is not None
               else store.studio_binding(me, app, subject))
    digest = store.call_digest(stored, binding)
    key_hash = _key_digest(binding, idempotency_key)

    # One writer at a time under one cap, so the count and the replay hold.
    await _lock_scope(db, org_id, conn if conn is not None else f"{me}:{app}")
    # Task 5005: a dead connection gets the 401 of branch 0, before a replay
    # or the 429 of the cap. A Studio request has no connection, and passes.
    await agent_runs._refuse_dead_connection(db, conn)
    replay = await _replay(db, org_id, me, key_hash, app=app, op=op, digest=digest)
    if replay is not None:
        return replay
    await _check_cap(db, org_id=org_id, me=me, conn=conn, app=app, held=held_link)

    ts = await agent_runs._clock(db)
    expires = _expiry(ts, expires_at).isoformat()
    made = (await db.execute(text(_INSERT_APP_RUN_SQL), {
        "app": app, "me": me, "cid": conn, "via": via, "ts": ts, "key": key_hash,
        "own": conn, "org": org_id,
    })).fetchone()
    if made is None:  # the key index decided a race that the lock missed
        # Task 5005: or the connection died after the check, and the live
        # arm wrote no row. That is the 401, not a replay.
        await agent_runs._refuse_dead_connection(db, conn)
        replay = await _replay(db, org_id, me, key_hash, app=app, op=op, digest=digest)
        if replay is None:
            raise HTTPException(status_code=409, detail="Send the request again.")
        return replay
    run = await agent_runs._lock_run(db, str(made.id), app=True)
    name = app_name or app
    request = {
        "kind": store.REQUEST_KIND,
        "source": source,
        "app": app,
        "subject": subject,
        "op": op,
        "cls": cls,
        "call": stored,
        "digest": digest,
        "binding": binding,
        "card": {
            "app_name": name,
            "title": title or op,
            "class_line": class_line or CLASS_LINES[cls].format(app=undo_in or name),
            "client": agent_oauth.client_label(via) if source == "mcp" else "Studio",
            **({"files": card_files} if card_files else {}),
            **({"fields": card_fields} if card_fields is not None else {}),
            **({"change": card_change} if card_change is not None else {}),
        },
        "expires_at": expires,
    }
    if held_link is not None:
        request["held"] = held_link
    asked = await _write_app_activity(
        db, run, kind="elicitation", event="app_ask", actor=me, via=via,
        body=REQUEST_BODY, options=OPTIONS, request=request, own=conn,
    )
    _log.info("app_requests.opened", app=app, op=op, cls=cls, source=source,
              request_id=str(asked.id))
    return Opened(request_id=str(asked.id), run_id=str(made.id), state="awaiting",
                  expires_at=expires, created=True)


# ── Decide ──────────────────────────────────────────────────────────────────


async def decide(
    db: Any,
    *,
    org: str,
    member: str,
    request_id: str,
    decision: str,
    idempotency_key: str,
) -> Decided:
    """The member's answer to one request, in the caller's transaction.

    Only the member of the run decides. The caller checks that the session
    is a member's, with no ``UserContext.agent``. A request of another
    member, or of another org, is 404. A second decision is 409. An approve
    after the expiry is 409, and a decline after the expiry still closes the
    run. The same key again gives the first answer.
    """
    if decision not in (store.APPROVE, store.DECLINE):
        raise ValueError("a decision is approve or decline")
    me = _member(member)
    rid = _uuid_or_none(request_id)
    found = None
    if rid is not None:
        found = (await db.execute(
            text(f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"),
            {"org": org, "me": me, "rid": rid},
        )).fetchone()
    if found is None:
        raise HTTPException(status_code=404, detail="Request not found")
    run_id = str(found.run_id)
    run = await agent_runs._lock_run(db, run_id, app=True)
    again = await agent_runs._existing_activity(db, run_id, idempotency_key)
    if again is not None:
        content = from_jsonb(again.content) or {}
        if (again.type != "prompt" or str(again.in_reply_to) != rid
                or (content.get("selected") or [None])[0] != decision):
            raise HTTPException(status_code=409, detail=agent_runs._KEY_USED)
        now = (await db.execute(text(f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"),
                                {"org": org, "me": me, "rid": rid})).fetchone()
        return Decided(request_id=rid, run_id=run_id, decision=decision,
                       state=_state(now), created=False)
    # Read again under the lock: a decision that won the race is seen now.
    locked = (await db.execute(text(f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"),
                               {"org": org, "me": me, "rid": rid})).fetchone()
    if locked.decision is not None or run.status != "awaiting":
        raise _refuse(409, ALREADY_DECIDED, "This request already has an answer.")
    if decision == store.APPROVE and not locked.live:
        raise _refuse(409, REQUEST_EXPIRED,
                      "This request expired. Decline it to close it, and ask again.")
    await _write_app_activity(
        db, run, kind="prompt",
        event="member_prompt" if decision == store.APPROVE else "app_close",
        actor=me, via=None, body=None, key=idempotency_key, selected=decision,
        in_reply_to=rid,
    )
    now = (await db.execute(text(f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"),
                            {"org": org, "me": me, "rid": rid})).fetchone()
    _log.info("app_requests.decided", request_id=rid, decision=decision)
    return Decided(request_id=rid, run_id=run_id, decision=decision,
                   state=_state(now), created=True)


# ── Close an approved request that cannot run (task 5937) ───────────────────

#: The ``action`` of the activity that records why an approved request closed.
UNRUN_ACTION = "app_request_refused"


async def close_unrun(db: Any, *, org: str, member: str, request_id: str, code: str) -> bool:
    """Close an approved request whose write a rule refused, in the caller's
    transaction (task 5937).

    A refusal that a second try cannot change (422, 404, 409) must not leave
    the request approved. An approved request is the open request of its
    change, so each ask of the same change would draw it again with no
    Approve. The close moves the run ``in_progress`` to ``completed`` with the
    event of a decline, and records *code*. The next ask of the change finds
    no open request and opens a new card. Only the request of *member* in
    *org* closes, and only while it is approved and not spent. It returns
    True when this call closed it.
    """
    me = _member(member)
    rid = _uuid_or_none(request_id)
    if rid is None or not me:
        return False
    found = (await db.execute(
        text(f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"),
        {"org": org, "me": me, "rid": rid})).fetchone()
    if found is None:
        return False
    run = await agent_runs._lock_run(db, str(found.run_id), app=True)
    if run.status != "in_progress":
        return False
    ts = await agent_runs._clock(db)
    await agent_runs._move_run(db, run, agent_runs.transition(run.status, "app_close"),
                               ts=ts, user=None, via=None)
    await db.execute(text(store._SPEND_ACTIVITY_SQL), {
        "run": str(found.run_id), "app": str(run.app),
        "content": json.dumps({"body": None, "action": UNRUN_ACTION,
                               "parameters": {"request_id": rid, "code": str(code)[:64]}},
                              ensure_ascii=False),
        "member": me, "via": str(run.client_via or "studio")})
    return True


# ── A write that leaves after its spend (BRAIN-8c) ──────────────────────────


async def _note(db: Any, *, org: str, member: str, request_id: str, action: str,
                code: str | None = None) -> bool:
    """Write one ``action`` activity on the run of a SPENT request of *member*.
    False when the member has no such request, or when it is not spent."""
    me, rid = _member(member), _uuid_or_none(request_id)
    if rid is None or not me:
        return False
    found = (await db.execute(
        text(f"{_REQUEST_SELECT} AND e.id = CAST(:rid AS uuid)"),
        {"org": org, "me": me, "rid": rid})).fetchone()
    if found is None or found.status != "completed" or found.decision != store.APPROVE:
        return False
    parameters = {"request_id": rid, **({"code": str(code)[:64]} if code else {})}
    await db.execute(text(store._SPEND_ACTIVITY_SQL), {
        "run": str(found.run_id), "app": str(found.app),
        "content": json.dumps({"body": None, "action": action, "parameters": parameters},
                              ensure_ascii=False),
        "member": me, "via": str(found.client_via or "studio")})
    return True


async def mark_sending(db: Any, *, org: str, member: str, request_id: str) -> None:
    """Say, in the transaction of the spend, that the write of this request
    leaves after the commit. Until :func:`settle_sent` runs, the state is
    ``unknown``. So a crash of the gateway between the two never reads as
    ``done``. It raises when the request is not the spent one."""
    if not await _note(db, org=org, member=member, request_id=request_id,
                       action=store.SENDING_ACTION):
        raise ValueError("only a spent request sends a write")


async def settle_sent(db: Any, *, org: str, member: str, request_id: str,
                      ran: bool, code: str | None = None) -> bool:
    """Record the answer of the app to the write of a spent request: it *ran*,
    or the app refused it with *code* (the state is then ``refused``). A caller
    with no answer calls nothing, so the state stays ``unknown``."""
    return await _note(db, org=org, member=member, request_id=request_id,
                       action=store.DONE_ACTION if ran else UNRUN_ACTION, code=code)


__all__ = [
    "ASKING_CLASSES",
    "CLASS_LINES",
    "HELD_APP",
    "HELD_KEYS",
    "HELD_SOURCE",
    "HELD_VIA",
    "JOINERS",
    "LIST_LIMIT",
    "MAX_CALL_BYTES",
    "MAX_HELD_ROWS",
    "MAX_SAFE_INT",
    "OPEN_CAP",
    "OPEN_WINDOW_SECONDS",
    "OPTIONS",
    "REQUEST_BODY",
    "REQUEST_TTL",
    "SECRET_WORDS",
    "Decided",
    "OpenList",
    "Opened",
    "clean_change",
    "close_unrun",
    "decide",
    "list_open",
    "list_waiting",
    "mark_sending",
    "open_request",
    "open_studio_request",
    "read_request",
    "settle_sent",
]
