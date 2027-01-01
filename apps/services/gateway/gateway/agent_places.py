"""The names of the places where an agent can start (FORGE-W3, task 5992).

Spec: ``project-docs/specs/metorite_forge.md`` §11.4.

``GET /agent-access/connections`` gives each row a ``place``. This module is
the ONE function that makes it, so the dialog, the agent block and the chat
print the same name and none of them makes a name of its own.

**Ready (FORGE-READY, §21).** With *ready*, each place also says if an agent
can start there now. The rule and the words are those of
``agent_place_ready.py``, and this module makes neither.

**Pure.** It reads no database and no clock. The caller passes the rows, the
uses of each editor sign-in (from ``pm_agent_runs``) and *now*, so a test is
exact. ``fence: tests/unit/test_agent_place.py``.

**A name is display data.** It is the claim of an agent, so no route may pick
a connection, a run or a machine by it. A start names ``connection_id`` only.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from acb_auth.agent_oauth import BOX_RUNNER

from gateway import agent_place_ready as rule

#: The longest ``place.name``.
NAME_MAX = 60

#: A box token that called in this window starts a run right away.
NOW_WINDOW = timedelta(minutes=3)

#: An editor sign-in with no use for this long is not offered. The server
#: stamps the use of a box at most once a minute (``_TOUCH_BOX_SQL``), so the
#: stamp lags the last call by less than 60 seconds. :data:`NOW_WINDOW` is
#: three times that lag.
EDITOR_IDLE = timedelta(days=14)

#: The runs of an editor sign-in count for its name in this window.
RUN_WINDOW = timedelta(days=30)

#: The scope that a start needs. A read-only agent cannot move a run.
WRITE_SCOPE = "projects:write"

#: FORGE-8c. A Foreman with no sync for this long gives its machine back to the
#: box token of the agents, when that token was used since. A start order that
#: old reads ``cancelled`` (``agent_run_starts.ORDER_TTL_HOURS``).
FOREMAN_GONE = timedelta(hours=24)

#: Task 7328. A run with agent activity in this window is a session that works
#: now. The task card calls a run idle after the same 5 minutes.
LIVE_WINDOW = timedelta(minutes=5)

NOW, WHEN_OPEN, OFFLINE = "now", "when_open", "offline"

#: CLD-3a (§19.1). The state of a place where the member sends the prompt.
HAND_OFF = "hand_off"

#: FORGE-READY (§21.5). The state of a place where no agent can start now.
NOT_READY = "not_ready"

#: CLD-3a (§19.4). The name and the detail of a cloud place with no
#: connection, by the kind of its record.
_CLOUD_PLACES = {
    "claude_cloud": ("Claude cloud", "Your Claude plan, opens on claude.ai"),
}
_RANK = {NOW: 0, WHEN_OPEN: 1, OFFLINE: 2}

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_KINDS = {"server": "Server", "computer": "Computer", "cloud": "Cloud"}

#: CLD-1 (§19.1). The group and the kind of a place, from the machine kind
#: that the runs claim. No claim reads as a computer. A claim changes only the
#: group on the screen. It opens nothing (D140.2).
_GROUPS = {"server": ("machines", "server"), "cloud": ("cloud", "claude_cloud")}
_DEFAULT_GROUP = ("computers", "computer")

#: CLD-1 (§19.1). The state of a place, from when a start there begins.
_STATES = {NOW: "ready", WHEN_OPEN: "waits", OFFLINE: "asleep"}
_SPACE = re.compile(r"\s+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f​-‏‪-‮⁦-⁩﻿]")
_SUFFIX = re.compile(r"\s*\([^)]*\)\s*$")


class ConnectionLike(Protocol):
    """The fields of ``agent_tokens.ConnectionRow`` that a place reads."""

    id: str
    client_name: str
    credential: str
    scopes: Sequence[str]
    created_at: datetime
    last_used_at: datetime | None


@dataclass(frozen=True)
class RunUse:
    """The runs of one connection that name one machine, in the run window.

    *host* and *kind* are ``None`` for runs that named none. *newest* is the
    newest activity of those runs.
    """

    host: str | None
    kind: str | None
    newest: datetime
    #: Task 7328: the sessions of those runs that work now.
    live: int = 0


@dataclass(frozen=True)
class SeatUse:
    """FORGE-8c. A machine that runs the Foreman, by its runner connection.

    *seen* is the last sync of the Foreman, by the clock of the server.
    *agents* are the box connections that claimed a start order of this seat:
    the agent tokens of the same machine (spec §4.2). *projects* are the
    projects that have a folder on the machine (FORGE-8f). *agent_left* says why
    no agent can start there: ``signed_out`` or ``agent_missing``, else ``None``.
    """

    seen: datetime
    agents: frozenset[str] = frozenset()
    projects: tuple[str, ...] = ()
    agent_left: str | None = None
    #: FORGE-READY. True when the last sync is 3 minutes old by the clock of
    #: the DATABASE, and the CLIs of the report. No fact reads as not ready.
    silent: bool = True
    clis: tuple[dict[str, Any], ...] | None = None


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _plain(value: Any) -> str:
    """One line of display text: no control, no format character, one space."""
    return _SPACE.sub(" ", _CONTROL.sub("", _SPACE.sub(" ", str(value or "")))).strip()


def _cut(text: str, cap: int, keep: int = 0) -> str:
    """*text* cut to *cap* characters, at a word when one fits after the first
    *keep* characters. A cut that would leave only those is a hard cut."""
    if len(text) <= cap:
        return text
    head = text[:cap]
    if text[cap] != " " and " " in head and head.rindex(" ") > keep:
        head = head[: head.rindex(" ")]
    return head.rstrip(" ,.:;-") or text[:cap]


#: The longest session name that a read makes from a task.
SESSION_NAME_MAX = 40


def session_name(label: Any, number: Any, title: Any) -> str | None:
    """The name of a session, worked out ON THE READ (spec §11.4).

    The label that the agent gave its session, else ``#5990 Fix the invoice
    total`` of its task, cut at a word to :data:`SESSION_NAME_MAX`. ``None``
    when there is neither. It is NEVER stored: the claim gate reads the label
    as a key (``claim_gate.py``), so a stored name would change that gate. No
    SQL key, gate, route or lane reads this text. The title is untrusted
    display text, as the label is.
    """
    own = _plain(label)
    if own:
        return own
    head = f"#{number}" if isinstance(number, int) and not isinstance(number, bool) else ""
    named = _plain(f"{head} {_plain(title)}")
    return _cut(named, SESSION_NAME_MAX, len(head)) or None


def day_text(moment: datetime, *, year: bool = False) -> str:
    """``8 Dec``, or ``21 Nov 2026`` with *year*. Not locale or platform bound."""
    moment = _utc(moment)
    base = f"{moment.day} {_MONTHS[moment.month - 1]}"
    return f"{base} {moment.year}" if year else base


def computers_of(uses: Sequence[RunUse]) -> list[dict[str, Any]]:
    """Task 7328. The computers of one sign-in, newest first, from its runs.

    One entry for each machine name, by lower-case text, and one with ``name``
    None for the runs that named none. A name is the claim of an agent: a
    screen prints it, and no route picks anything by it.
    """
    found: dict[str | None, dict[str, Any]] = {}
    for use in sorted(uses, key=lambda u: _utc(u.newest), reverse=True):
        host = _plain(use.host) or None
        entry = found.setdefault(host.lower() if host else None, {
            "name": host, "last_used_at": _utc(use.newest).isoformat(), "sessions": 0})
        entry["sessions"] += use.live
    return list(found.values())


def agent_name_of(client_name: str) -> str:
    """The agent of a sign-in: its claimed name without a ``(host)`` suffix."""
    cleaned = _plain(client_name)
    return _plain(_SUFFIX.sub("", cleaned)) or cleaned


def _editor_name(agent: str, hosts: set[str], signed_in: datetime) -> str:
    if len(hosts) == 1:
        host = next(iter(hosts))
        room = NAME_MAX - len(" on ") - len(host)
        if room >= 3:
            return f"{_cut(agent, room)} on {host}"
        return _cut(f"{agent} on {host}", NAME_MAX)
    tail = f", signed in {day_text(signed_in, year=True)}"
    return f"{_cut(agent, NAME_MAX - len(tail))}{tail}"


def _hosts_of(uses: Sequence[RunUse]) -> tuple[set[str], str | None]:
    """The distinct machine names of *uses* (one by lower-case text), and the
    kind of the newest run that gave one."""
    hosts: dict[str, str] = {}
    kind: str | None = None
    newest: datetime | None = None
    for use in uses:
        host = _plain(use.host)
        if not host:
            continue
        hosts.setdefault(host.lower(), host)
        if use.kind in _KINDS and (newest is None or _utc(use.newest) > newest):
            kind, newest = use.kind, _utc(use.newest)
    return set(hosts.values()), kind


def _claimed_kind(uses: Sequence[RunUse]) -> str | None:
    """The kind of the newest run that claims one, with or without a host.

    CLD-1 takes the group from it (§19.1). ``host`` and ``host_kind`` are
    separate fields of a claim, so a run can name a kind alone.
    """
    claimed = [(_utc(u.newest), u.kind) for u in uses if u.kind in _KINDS]
    return max(claimed)[1] if claimed else None


def _detail(kind: str | None, agent: str | None) -> str | None:
    parts = [p for p in (_KINDS.get(kind or ""), agent) if p]
    return ", ".join(parts) or None


def _grouped_fields(starts: str, kind: str | None) -> dict[str, Any]:
    """CLD-1: the four fields that ``FORGE_PLACES_ORGS`` adds to a place.

    ``price`` is None until a paid cloud place exists (§19.2).
    """
    group, place_kind = _GROUPS.get(kind or "", _DEFAULT_GROUP)
    return {"group": group, "kind": place_kind, "state": _STATES[starts], "price": None}


def _starts_text(starts: str, last_use: datetime | None, *, grouped: bool = False) -> str:
    if starts == NOW:
        return "Starts right away"
    if starts == WHEN_OPEN:
        return "Waits until you open it"
    if last_use is None:
        return "Asleep" if grouped else "Not connected yet"
    words = "Asleep" if grouped else "Not connected"
    return f"{words} since {day_text(last_use)}"


def _one_row_per_machine(
    drafts: Sequence[dict[str, Any]], seats: Mapping[str, SeatUse], now: datetime,
) -> None:
    """FORGE-8c. A machine with a Foreman has two box tokens (spec §4.2), and
    the member sees one row. Only a start at the seat writes a start order, so
    the row of the seat stays and the row of the agent token goes.

    Two box tokens are of one machine when the member gave them one name, or
    when the agent token claimed a start order of the seat. ⚠️ Never pair by
    ``host_label``: the machine sends it, so one machine could hide another.

    A Foreman that is silent for :data:`FOREMAN_GONE` is gone. Then its seat
    goes when the agent token was used :data:`FOREMAN_GONE` after the last
    sync, or when a newer seat of the same machine took the token. The two
    stamps of a machine that goes off lie about a minute apart, in any order,
    so a later stamp alone proves nothing.

    A row that goes gets ``same_as``, the row that stands for its machine. A
    claim moves a run from the seat to the agent token, so a reader of the runs
    needs it. A token that two live machines share gets none.

    FORGE-READY. A token that stands for a gone Foreman gets ``_gone``, the last
    sync of that Foreman. A token whose machine has another row gets
    ``_covered``. The list and the press read both (§21.5).
    """
    boxes = [d for d in drafts if d["box"] and d["offer"] and not d["seat"]]
    taken: dict[str, set[str]] = {}
    for seat in sorted((d for d in drafts if d["seat"]), key=lambda d: d["_use"], reverse=True):
        twins = [d for d in boxes if d["id"] in seats[seat["id"]].agents
                 or d["name"].lower() == seat["name"].lower()]
        stands = {seat["id"]}
        if now - seat["_use"] > FOREMAN_GONE:
            newer = {i for d in twins for i in taken.get(d["id"], ())}
            used = {d["id"] for d in twins if d["_use"] - seat["_use"] > FOREMAN_GONE}
            if newer or used:
                stands = newer or used
                seat["offer"] = False
                for d in twins:
                    if not newer and d["id"] in used:
                        d["_gone"] = max(d["_gone"] or seat["_use"], seat["_use"])
                taken[seat["id"]] = stands
                twins = [d for d in twins if d["id"] not in stands]
        # Another token of a machine whose row is known goes too: one row.
        for d in twins:
            d["offer"], d["_covered"] = False, True
            taken.setdefault(d["id"], set()).update(stands)
    # Task 7417. A token that was never used is no row, so the loop above skips it.
    # Its machine has the row of the seat with the same name.
    names = {d["name"].lower() for d in drafts if d["seat"]}
    for d in drafts:
        if d["box"] and not d["seat"] and not d["offer"] and d["name"].lower() in names:
            d["_covered"] = True
    for d in drafts:
        if len(stands := taken.get(d["id"], set())) == 1:
            d["same_as"] = next(iter(stands))


def _left_of(
    draft: Mapping[str, Any], seat: SeatUse | None, target: rule.Target, checked: bool,
) -> dict[str, str | None] | None:
    """FORGE-READY (§21.5). Why no agent can start at *draft* now, or ``None``.
    A token that stands for a gone Foreman reads as that machine. The token of a
    machine that has another row is no place of its own. With *checked* false,
    nobody knows if a box with no seat runs a Foreman."""
    gone = draft["_gone"]
    alone = draft["box"] and gone is None and not draft["_covered"]
    machine = rule.Machine(
        starts=alone or gone is not None, foreman=gone is not None, silent=True,
    ) if seat is None else rule.Machine(
        silent=seat.silent, clis=seat.clis, projects=seat.projects)
    verdict = rule.place_ready(machine, target.projects, target.wanted)
    code = rule.ARCHIVED if target.archived else (
        rule.NOT_CHECKED if seat is None and alone and not checked else verdict.code)
    if code is None:
        return None
    since = gone if seat is None else seat.seen
    return rule.words(code, draft["name"], cli=verdict.about,
                      since=day_text(since) if since else None, other=verdict.other)


def _ready_fields(draft: Mapping[str, Any], grouped: bool) -> dict[str, Any]:
    """FORGE-READY (§21.5 and §21.6). What *ready* changes in a place."""
    left = draft["_left"]
    out: dict[str, Any] = {"ready": left is None}
    if left is None:
        out["starts_text"], state = _starts_text(NOW, None), _STATES[NOW]
    else:
        out.update(starts_text=left["text"], left=left)
        state = _STATES[OFFLINE] if left["code"] == rule.OFFLINE else NOT_READY
    return {**out, "state": state} if grouped else out


def make_places(
    rows: Sequence[ConnectionLike],
    uses: Mapping[str, Sequence[RunUse]],
    now: datetime,
    *,
    grouped: bool = False,
    seats: Mapping[str, SeatUse] | None = None,
    ready: rule.Target | None = None,
    checked: bool = True,
) -> dict[str, dict[str, Any]]:
    """The ``place`` of each row, by connection id (spec §11.4).

    *uses* holds, for each connection id, the runs of the last
    :data:`RUN_WINDOW` grouped by machine. A connection with no entry has no
    run. *now* is the clock, a parameter so a test is exact. With *grouped*
    (CLD-1, ``FORGE_PLACES_ORGS``) each place also has ``group``, ``kind``,
    ``state`` and ``price``, and a silent box reads "Asleep since".

    *seats* (FORGE-8c, ``FORGE_ORGS``) holds the runner connections whose
    machine reported a Foreman. Such a row is offered, and it starts now only
    while the Foreman syncs. The health reporter can use the same token, so
    the stamp of the connection proves no Foreman. With no *seats*, each place
    is as before.

    *ready* (FORGE-READY, ``FORGE_READY_ORGS``) is the work that a start is
    for. Each place then has ``ready`` and, when that is false, ``left``. The
    words of ``starts_text`` and ``state`` follow it (§21.5). *checked* is false
    when a read of the machines failed. Only *ready* reads it.
    """
    now = _utc(now)
    drafts: list[dict[str, Any]] = []
    seats = seats or {}
    for row in rows:
        is_box = row.credential == "box"
        runs = list(uses.get(row.id, ()))
        created = _utc(row.created_at)
        stamped = _utc(row.last_used_at) if row.last_used_at else None
        newest_run = max((_utc(u.newest) for u in runs), default=None)
        writes = WRITE_SCOPE in (row.scopes or ())
        seat = seats.get(row.id) if is_box and BOX_RUNNER in (row.scopes or ()) else None
        if is_box:
            last_use = _utc(seat.seen) if seat else stamped
            starts = NOW if last_use and now - last_use <= NOW_WINDOW else OFFLINE
            name = _cut(_plain(row.client_name), NAME_MAX) or "Box"
            offer = seat is not None or (writes and stamped is not None)
            # A box says `server` on each run (`agent_runs._box_place`).
            kind = group_kind = "server"
            detail = _detail(kind, None)
        else:
            # The stamp of an editor is its last token refresh, so its
            # newest run counts as a use too.
            last_use = max([m for m in (stamped or created, newest_run) if m])
            starts = WHEN_OPEN
            agent = agent_name_of(row.client_name) or "Agent"
            hosts, kind = _hosts_of(runs)
            name = _editor_name(agent, hosts, created)
            offer = writes and now - last_use <= EDITOR_IDLE
            detail = _detail(kind, agent)
            group_kind = _claimed_kind(runs)
        drafts.append({
            "id": row.id, "name": name, "detail": detail, "starts": starts,
            "starts_text": _starts_text(starts, last_use, grouped=grouped),
            "offer": offer, "_kind": group_kind,
            "_use": last_use or created, "_created": created,
            "anonymous": (not is_box) and len(hosts) != 1,
            "box": is_box, "seat": seat is not None, "same_as": None,
            "_projects": list(seat.projects) if seat else None,
            "_agent_left": seat.agent_left if seat else None,
            "_gone": None, "_covered": False, "_left": None,
        })
    _one_row_per_machine(drafts, seats, now)
    if ready is not None:
        for d in drafts:
            d["_left"] = _left_of(d, seats[d["id"]] if d["seat"] else None, ready, checked)
    # Two rows with one name: only the newer one is offered. FORGE-READY: a
    # ready one goes before a newer one that is not. Off, no row has `_left`.
    seen: dict[str, dict[str, Any]] = {}
    for d in sorted(drafts, key=lambda d: (d["_left"] is None, d["_use"], d["_created"], d["id"]),
                    reverse=True):
        if not d["offer"]:
            continue
        key = d["name"].lower()
        if key in seen:
            d["offer"] = False
        else:
            seen[key] = d
    # An editor sign-in that names no machine is a row that differs from the
    # others by a date only. It stays out when any other row is offered.
    anonymous = [d for d in drafts if d["offer"] and d["anonymous"]]
    if anonymous and len(anonymous) < sum(1 for d in drafts if d["offer"]):
        for d in anonymous:
            d["offer"] = False
    drafts.sort(key=lambda d: (not d["offer"], _RANK[d["starts"]],
                               -d["_use"].timestamp(), d["id"]))
    return {
        d["id"]: {
            "name": d["name"], "detail": d["detail"], "starts": d["starts"],
            "starts_text": d["starts_text"], "offer": d["offer"], "order": i,
            **({"same_as": d["same_as"]} if d["same_as"] else {}),
            **({"projects": d["_projects"]} if d["_projects"] is not None else {}),
            **({"agent_left": d["_agent_left"]} if d["_agent_left"] else {}),
            **(_grouped_fields(d["starts"], d["_kind"]) if grouped else {}),
            **(_ready_fields(d, grouped) if ready is not None else {}),
        }
        for i, d in enumerate(drafts)
    }


def make_cloud_place(place_id: str, kind: str) -> dict[str, Any] | None:
    """The row of one cloud place (CLD-3a, spec §19.1), or ``None`` for a kind
    that no slice draws yet.

    A cloud place has no connection, so it is a row of its own and never a
    ``place`` of :func:`make_places`. ``starts`` is ``when_open``, so the chat
    never picks it by itself (§11.5 C5).
    """
    words = _CLOUD_PLACES.get(kind)
    if words is None:
        return None
    name, detail = words
    return {
        "cloud_place_id": place_id, "name": name, "detail": detail,
        "group": "cloud", "kind": kind, "state": HAND_OFF,
        "starts": WHEN_OPEN, "starts_text": "You press send", "price": None,
    }
