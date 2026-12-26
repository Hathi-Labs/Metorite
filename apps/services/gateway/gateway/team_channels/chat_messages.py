"""The messages of a team chat, as a reader sees them (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §4, §5 and §7.2.

:func:`read_page` gives one page of one group, :func:`search` gives the
messages that hold some words, and :func:`read_day` gives the messages of a
window of time in each group of a member (TC-9b).

Rules that must stay true:

* **Each read takes a ``ReadableChannel``.** Only
  ``chat_read.readable_channels`` makes one, so no read here can skip the one
  read rule (§4). No function takes a bare channel id.
* **The order is ``chat_read.NEWEST_FIRST``**, by ``sent_at`` and then by
  ``seq``. It is the order of ``idx_team_channel_messages_newest``, so a read
  needs no sort. An Android file holds minutes only, so many rows share one
  ``sent_at``. Each cursor is the pair ``(sent_at, seq)``, so a page is stable.
* **``seq`` never leaves this module.** It counts over every org, so it would
  tell one company how much the others write. A caller pages by the id of a
  message, and :func:`_find` looks its pair up.
* **The same message from two sources shows once** (§5), but for a file
  (§7.15.6 item 7): the same minute, kind
  and text. The row that came in first shows, so a link to it stays good. Two
  equal messages of ONE source are two messages, and both show.
* The search tests the words and the person OUTSIDE the ``LIMIT`` of each
  group. Inside it, a rare word walks the whole history.
* Each read runs in the caller's tenant session, and each statement names the
  bound org (R5). This module logs nothing.

Fence: ``tests/unit/test_team_chats_routes_r8.py``.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import text

from gateway.team_channels.chat_read import NEWEST_FIRST, ReadableChannel
from gateway.team_channels.store import _BOUND_ORG, clean_text

#: The rows of one page.
PAGE = 50
MAX_PAGE = 100
#: The most rows that one search gives.
SEARCH_ROWS = 50
#: The newest rows of each group that one search reads (D-TCH-7).
SEARCH_SCAN = 20_000
#: The LOCAL ``statement_timeout`` of a search, in milliseconds.
SEARCH_TIMEOUT_MS = 3_000
#: The longest text of one search.
MAX_QUERY = 200

#: A ``seq`` before each one. With a time, it is the place just before the
#: first message at that time.
_FIRST_SEQ = 0


@dataclass(frozen=True)
class ChatMessage:
    """One message. The ``repr`` hides the person and the text."""

    id: str
    channel_id: str
    sent_at: datetime
    kind: str
    edited: bool
    sender: str | None = field(default=None, repr=False)
    body: str = field(default="", repr=False)
    media_name: str | None = field(default=None, repr=False)
    #: What became of a voice note (``ingest.VOICE_STATES``), or None when
    #: nobody tried to read it (TC-8d).
    voice: str | None = None


@dataclass(frozen=True)
class Page:
    """One page, oldest first. ``has_older`` and ``has_newer`` say if the
    group holds a message before the first one and after the last one."""

    messages: tuple[ChatMessage, ...]
    has_older: bool
    has_newer: bool


@dataclass(frozen=True)
class Hole:
    """A time in which the record of the group may miss messages. A hole of
    one message has two equal times."""

    from_at: datetime
    to_at: datetime


@dataclass(frozen=True)
class Found:
    """What one search gives, newest first.

    ``read_back_to`` is None when the search read every message that its dates
    let in. Else it read every message AFTER that time, and it did not read
    all the messages at that time or before it. ``more`` is True when the
    search found more than :data:`SEARCH_ROWS` rows.
    """

    messages: tuple[ChatMessage, ...]
    read_back_to: datetime | None
    more: bool


#: The most rows that hold the words, of one search, before the doubles go.
_MATCHES = 200


@dataclass(frozen=True)
class _Cursor:
    """A place in the order of :data:`NEWEST_FIRST`."""

    sent_at: datetime
    seq: int


#: The columns of a message, and the minute that holds it.
_COLUMNS = """m.id, m.seq, m.channel_id, m.sent_at, m.kind, m.sender_label, m.sender_address,
         m.body, m.media_name, m.voice_state, m.edited, m.source, m.created_at, m.organization_id,
         date_trunc('minute', m.sent_at) AS minute"""


def _first(also: str = "") -> str:
    """The id of the same message of another source, when that one came in
    first (§5), or NULL. *also* is one more clause on that first row ``t``.

    A media message is never a double (§7.15.6 item 7). Two photos of one
    minute have an equal text, and a file belongs to its own message only.

    ``p`` is a row of a MATERIALIZED set. ``date_trunc`` is not leakproof, so a
    clause that calls it on a row could not be an index condition under row
    security (docs/rls_and_indexes.md). A column of the set can.
    """
    return f"""(
         SELECT t.id FROM team_channel_messages t
          WHERE t.organization_id = p.organization_id
            AND t.channel_id = p.channel_id
            AND t.sent_at >= p.minute
            AND t.sent_at < p.next_minute
            AND t.source <> p.source
            AND t.kind = p.kind
            AND p.kind <> 'media'
            AND t.body = p.body
            AND (t.created_at, t.source) < (p.created_at, p.source)
            {also}
          LIMIT 1)"""


#: The other way around, for the messages after a place. The index gives it
#: too, read backward.
_OLDEST_FIRST = "sent_at, seq"


def _walk_sql(where: str, order: str) -> str:
    """The rows of one group from a place in the order. ``first_id`` is set on
    a row that another source gave first."""
    return f"""
WITH raw AS MATERIALIZED (
  SELECT {_COLUMNS}
    FROM team_channel_messages m
   WHERE m.organization_id = {_BOUND_ORG}
     AND m.channel_id = CAST(:cid AS uuid)
     AND {where}
   ORDER BY {order}
   LIMIT CAST(:n AS integer)
), p AS MATERIALIZED (
  SELECT raw.*, raw.minute + interval '1 minute' AS next_minute FROM raw
)
SELECT p.*, {_first()} AS first_id
  FROM p
 ORDER BY {order}
"""


_OLDER_SQL = _walk_sql(
    "m.sent_at <= :at AND (m.sent_at < :at OR m.seq < CAST(:seq AS bigint))",
    NEWEST_FIRST)
_NEWER_SQL = _walk_sql(
    "m.sent_at >= :at AND (m.sent_at > :at OR m.seq > CAST(:seq AS bigint))",
    _OLDEST_FIRST)
_NEWEST_SQL = _walk_sql("true", NEWEST_FIRST)
_ONE_SQL = _walk_sql("m.id = CAST(:id AS uuid)", NEWEST_FIRST)
_PLACE_SQL = f"""
SELECT m.sent_at, m.seq
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.id = CAST(:id AS uuid)
   AND m.channel_id = ANY (CAST(:ids AS uuid[]))
"""


def _holds(row: str) -> str:
    """The clause: the row holds each word, and it is of the person."""
    return f"""({row}.body || ' ' || COALESCE({row}.media_name, '')) ILIKE ALL (CAST(:words AS text[]))
     AND (CAST(:sender AS text) IS NULL
          OR COALESCE({row}.sender_label, '+' || {row}.sender_address, '')
             ILIKE CAST(:sender AS text))"""


#: FILES-3a (§7.15.7): what a search for files asks of a message. ``any`` is a
#: message with a row in ``team_channel_files``, with its bytes or with the
#: reason that there are none. A kind is known only from the bytes.
FILE_ANY = "any"


def _has_file(row: str, kind: bool) -> str:
    """The clause: the row has a file, and with *kind* a file of ``:file_kind``.
    Only a media message can have one, and that test costs no read."""
    return f"""AND {row}.kind = 'media' AND EXISTS (
         SELECT 1 FROM team_channel_files f
          WHERE f.organization_id = {_BOUND_ORG}
            AND f.channel_id = {row}.channel_id
            AND f.message_id = {row}.id
            {"AND f.kind = :file_kind" if kind else ""})"""


def _dates(row: str, after: bool, before: bool) -> str:
    return (f"{f'AND {row}.sent_at >= :after' if after else ''}"
            f" {f'AND {row}.sent_at < :before' if before else ''}")


def _scan_sql(*, columns: str, after: bool, before: bool, place: bool, limit: str) -> str:
    """The newest rows of one group ``g`` through the index, in the dates, and
    with *place* only the rows after a place in the order."""
    beyond = ("AND m.sent_at <= :at AND (m.sent_at < :at OR m.seq < CAST(:seq AS bigint))"
              if place else "")
    return f"""
    SELECT {columns}
      FROM team_channel_messages m
     WHERE m.organization_id = {_BOUND_ORG}
       AND m.channel_id = g.id
       {_dates("m", after, before)}
       {beyond}
     ORDER BY {NEWEST_FIRST}
     {limit}"""


def found_sql(*, after: bool = False, before: bool = False, place: bool = False,
              files: str | None = None) -> str:
    """The statement that finds the messages. The words and the person are
    OUTSIDE the limit of each group.

    A message of two sources shows once. The row that another source gave first
    shows, when that one holds the words and the person too. That does not
    depend on the page, so a message is never on two pages.
    """
    scan = _scan_sql(columns=_COLUMNS, after=after, before=before, place=place,
                     limit="LIMIT CAST(:scan AS integer)")
    first = _first(f"AND {_holds('t')} {_dates('t', after, before)}")
    return f"""
WITH raw AS MATERIALIZED (
  SELECT n.*
    FROM unnest(CAST(:ids AS uuid[])) AS g (id)
   CROSS JOIN LATERAL ({scan}) n
   WHERE {_holds("n")}
     {_has_file("n", files != FILE_ANY) if files else ""}
   ORDER BY {NEWEST_FIRST}
   LIMIT CAST(:matches AS integer)
), p AS MATERIALIZED (
  SELECT raw.*, raw.minute + interval '1 minute' AS next_minute FROM raw
)
SELECT p.*, (SELECT count(*) FROM raw) AS matched
  FROM p
 WHERE {first} IS NULL
 ORDER BY {NEWEST_FIRST}
 LIMIT CAST(:n AS integer)
"""


def read_back_sql(*, after: bool = False, before: bool = False, place: bool = False) -> str:
    """The time of the newest message that the search left out, over all the
    groups, or NULL. It reads the index only."""
    scan = _scan_sql(columns="m.sent_at", after=after, before=before, place=place,
                     limit="OFFSET CAST(:scan AS integer) LIMIT 1")
    return f"""
SELECT max(n.sent_at)
  FROM unnest(CAST(:ids AS uuid[])) AS g (id)
 CROSS JOIN LATERAL ({scan}) n
"""


#: ``SET LOCAL``: it ends with the transaction of the read.
_TIMEOUT_SQL = "SELECT set_config('statement_timeout', :ms, true)"


def _message(row: Any) -> ChatMessage:
    m = row._mapping
    address = m["sender_address"]
    return ChatMessage(
        id=str(m["id"]), channel_id=str(m["channel_id"]), sent_at=m["sent_at"],
        kind=m["kind"], edited=bool(m["edited"]),
        sender=m["sender_label"] or (f"+{address}" if address else None),
        body=m["body"], media_name=m["media_name"], voice=m["voice_state"],
    )


async def _walk(db: Any, sql: str, channel_id: str, cursor: _Cursor | None,
                want: int) -> tuple[list[ChatMessage], bool]:
    """At most *want* messages that show, from *cursor* on, and whether there
    is one more. A row that another source gave first does not show, so the
    walk reads on until it has enough."""
    out: list[ChatMessage] = []
    size = want + 1
    while True:
        params: dict[str, Any] = {"cid": channel_id, "n": size}
        if cursor is not None:
            params.update(at=cursor.sent_at, seq=cursor.seq)
        rows = (await db.execute(text(sql), params)).all()
        out.extend(_message(r) for r in rows if r._mapping["first_id"] is None)
        if len(out) > want or len(rows) < size:
            return out[:want], len(out) > want
        last = rows[-1]._mapping
        cursor = _Cursor(last["sent_at"], int(last["seq"]))
        if sql is _NEWEST_SQL:
            sql = _OLDER_SQL


#: The most lines of one page, one for each minute. A lost key fails each
#: message of a person for a while, and a minute shows those as one hole.
MAX_HOLES = 200

#: The open holes that touch one page. *edge* is the message that the caller
#: paged from, so a hole between two pages is on one of them. A hole older
#: than the period of the group goes with its messages.
_HOLES_SQL = f"""
SELECT min(g.from_at) AS from_at, max(g.to_at) AS to_at
  FROM team_channel_gaps g
 WHERE g.organization_id = {_BOUND_ORG}
   AND g.channel_id = CAST(:cid AS uuid)
   AND g.closed_at IS NULL
   AND (CAST(:keep AS integer) IS NULL
        OR g.to_at >= now() - make_interval(days => CAST(:keep AS integer)))
   AND (CAST(:low AS timestamptz) IS NULL OR g.to_at >= CAST(:low AS timestamptz))
   AND (CAST(:high AS timestamptz) IS NULL OR g.from_at <= CAST(:high AS timestamptz))
 GROUP BY date_trunc('minute', g.from_at)
 ORDER BY min(g.from_at) DESC NULLS LAST
 LIMIT {MAX_HOLES}
"""


async def read_holes(
    db: Any, channel: ReadableChannel, page: Page, *,
    before: str | None = None, after: str | None = None,
) -> tuple[Hole, ...]:
    """The open holes of the time that *page* covers, oldest first (TC-8a,
    §7.11 item 6). Give the *before* or the *after* of the page.

    The caller holds a :class:`ReadableChannel`, so only a reader gets them. A
    hole has two times and nothing else."""
    first = page.messages[0].sent_at if page.messages else None
    last = page.messages[-1].sent_at if page.messages else None
    edge = None
    if before or after:
        row = await _find(db, channel.id, before or after or "")
        edge = None if row is None else row._mapping["sent_at"]
    low = edge if after else first if page.has_older else None
    high = edge if before else last if page.has_newer else None
    rows = (await db.execute(text(_HOLES_SQL), {
        "cid": channel.id, "keep": channel.keep_days, "low": low, "high": high})).all()
    return tuple(Hole(r.from_at, r.to_at) for r in reversed(rows))


def _message_uuid(value: str) -> str | None:
    try:
        return str(uuid.UUID(value))
    except ValueError:
        return None


async def _find(db: Any, channel_id: str, message_id: str) -> Any | None:
    """The row of one message of the group. A message of another group, or of
    another org, gives None, as an unknown id does."""
    mid = _message_uuid(message_id)
    if mid is None:
        return None
    return (await db.execute(text(_ONE_SQL), {"cid": channel_id, "id": mid, "n": 1})).first()


async def _place_of(
    db: Any, channels: Sequence[ReadableChannel], message_id: str,
) -> _Cursor | None:
    """The place of one message of any of the groups, or None as in
    :func:`_find`."""
    mid = _message_uuid(message_id)
    if mid is None:
        return None
    row = (await db.execute(
        text(_PLACE_SQL), {"id": mid, "ids": [c.id for c in channels]})).first()
    return None if row is None else _Cursor(row._mapping["sent_at"], int(row._mapping["seq"]))


async def read_page(
    db: Any,
    channel: ReadableChannel,
    *,
    around: str | None = None,
    before: str | None = None,
    after: str | None = None,
    at: datetime | None = None,
    limit: int = PAGE,
) -> Page | None:
    """One page of the group, oldest first.

    Give at most one of *around*, *before* and *after* (a message id) and *at*
    (a time). With none, the page holds the newest messages. None when the
    group holds no message with the id.
    """
    cid = channel.id
    anchor = around or before or after
    row = None
    if anchor is not None:
        row = await _find(db, cid, anchor)
        if row is None:
            return None
    if row is None and at is None:
        older, more = await _walk(db, _NEWEST_SQL, cid, None, limit)
        return Page(tuple(reversed(older)), more, False)

    place = (_Cursor(row._mapping["sent_at"], int(row._mapping["seq"])) if row is not None
             else _Cursor(at, _FIRST_SEQ))
    if before is not None:
        older, more = await _walk(db, _OLDER_SQL, cid, place, limit)
        return Page(tuple(reversed(older)), more, True)
    if after is not None:
        newer, more = await _walk(db, _NEWER_SQL, cid, place, limit)
        return Page(tuple(newer), True, more)
    middle = [_message(row)] if row is not None and row._mapping["first_id"] is None else []
    back = limit // 2
    older, has_older = await _walk(db, _OLDER_SQL, cid, place, back)
    newer, has_newer = await _walk(
        db, _NEWER_SQL, cid, place, limit - back - len(middle))
    return Page((*reversed(older), *middle, *newer), has_older, has_newer)


def like(words: str) -> str:
    """*words* as the pattern of a ``LIKE``, with each special mark escaped."""
    safe = words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{safe}%"


async def search(
    db: Any,
    channels: Sequence[ReadableChannel],
    *,
    q: str = "",
    sender: str = "",
    after: datetime | None = None,
    before: datetime | None = None,
    before_id: str | None = None,
    files: str | None = None,
) -> Found | None:
    """The messages of *channels* that hold each word of *q*, newest first.

    *files* keeps only a message with a file: :data:`FILE_ANY`, or one kind of
    ``files.KINDS``. A message with a file is never a double (:func:`_first`).

    ``before_id`` is the last message of the page before, and the search goes
    on after it. Many messages share one time, so a time cannot say where a
    page ends. None when no group of *channels* holds that message.

    It reads the newest :data:`SEARCH_SCAN` messages of each group from there,
    under a LOCAL time limit of :data:`SEARCH_TIMEOUT_MS` for each statement.
    The database then cancels the statement (SQLSTATE 57014), and the caller
    answers for it.
    """
    place = await _place_of(db, channels, before_id) if before_id is not None else None
    if before_id is not None and place is None:
        return None
    if not channels:
        return Found((), None, False)
    words = list(dict.fromkeys(clean_text(q, MAX_QUERY).split()))
    person = clean_text(sender, MAX_QUERY).strip()
    shape = {"after": after is not None, "before": before is not None,
             "place": place is not None}
    base: dict[str, Any] = {"ids": [c.id for c in channels], "scan": SEARCH_SCAN}
    if after is not None:
        base["after"] = after
    if before is not None:
        base["before"] = before
    if place is not None:
        base.update(at=place.sent_at, seq=place.seq)
    kind = {"file_kind": files} if files and files != FILE_ANY else {}
    await db.execute(text(_TIMEOUT_SQL), {"ms": str(SEARCH_TIMEOUT_MS)})
    rows = (await db.execute(text(found_sql(**shape, files=files)), {
        **base, **kind, "matches": _MATCHES, "n": SEARCH_ROWS + 1,
        "words": [like(w) for w in words] or ["%"], "sender": like(person) if person else None,
    })).all()
    back = (await db.execute(text(read_back_sql(**shape)), base)).scalar_one()
    more = len(rows) > SEARCH_ROWS or (bool(rows) and rows[0]._mapping["matched"] >= _MATCHES)
    return Found(tuple(_message(r) for r in rows[:SEARCH_ROWS]), back, more)


# ── The day of the groups (TC-9b, task 6321, §7.13.2) ──────────────────────

#: The kinds that a day counts and shows. A notice of the group and a deleted
#: message say nothing of the work.
_DAY_KINDS = "m.kind IN ('text', 'media', 'voice')"
#: The newest rows of each group that one day reads. A day of a group holds
#: far fewer. The count of a group past it says "at least" this number.
DAY_SCAN = 5_000


def _day_sql(select: str) -> str:
    """The rows of the window in each group ``g`` that show (§5: a message of
    two sources shows once), newest first through the index, then *select*
    over them as ``p``."""
    return f"""
WITH raw AS MATERIALIZED (
  SELECT n.*
    FROM unnest(CAST(:ids AS uuid[])) AS g (id)
   CROSS JOIN LATERAL (
       SELECT {_COLUMNS}
         FROM team_channel_messages m
        WHERE m.organization_id = {_BOUND_ORG}
          AND m.channel_id = g.id
          AND m.sent_at >= :start
          AND m.sent_at < :end
          AND {_DAY_KINDS}
        ORDER BY {NEWEST_FIRST}
        LIMIT {DAY_SCAN}) n
), p AS MATERIALIZED (
  SELECT raw.*, raw.minute + interval '1 minute' AS next_minute FROM raw
), shown AS MATERIALIZED (
  SELECT p.* FROM p WHERE {_first()} IS NULL
)
{select}
"""


_DAY_COUNT_SQL = _day_sql("""
SELECT shown.channel_id::text AS channel_id, count(*) AS n,
       count(DISTINCT COALESCE(shown.sender_label, '+' || shown.sender_address)) AS people,
       max(shown.sent_at) AS newest
  FROM shown
 GROUP BY shown.channel_id
""")

_DAY_ROWS_SQL = _day_sql("""
SELECT *
  FROM (SELECT shown.*,
               row_number() OVER (PARTITION BY shown.channel_id
                                  ORDER BY shown.sent_at DESC NULLS LAST, shown.seq DESC) AS place
          FROM shown) r
 WHERE r.place <= CAST(:most AS integer)
 ORDER BY r.channel_id, r.sent_at, r.seq
""")


@dataclass(frozen=True)
class Day:
    """The window of one group. ``messages`` are the newest ones, oldest
    first, and empty when the caller asked for none."""

    count: int
    people: int
    newest: datetime | None
    messages: tuple[ChatMessage, ...] = ()


async def read_day(
    db: Any,
    channels: Sequence[ReadableChannel],
    start: datetime,
    end: datetime,
    *,
    messages: bool = False,
    most: int = MAX_PAGE,
) -> dict[str, Day]:
    """The messages of *channels* from *start* up to *end*, for each group by
    its id. A group with no message in the window gets an empty :class:`Day`.
    With *messages*, each one holds its newest *most* messages."""
    if not channels:
        return {}
    base = {"ids": [c.id for c in channels], "start": start, "end": end}
    counts = {m["channel_id"]: m for m in (
        r._mapping for r in (await db.execute(text(_DAY_COUNT_SQL), base)).all())}
    rows: dict[str, list[ChatMessage]] = {}
    if messages and counts:
        for row in (await db.execute(text(_DAY_ROWS_SQL), {**base, "most": most})).all():
            found = _message(row)
            rows.setdefault(found.channel_id, []).append(found)
    out: dict[str, Day] = {}
    for c in channels:
        m = counts.get(c.id)
        out[c.id] = Day(0, 0, None) if m is None else Day(
            int(m["n"]), int(m["people"]), m["newest"], tuple(rows.get(c.id, ())))
    return out


# ── The senders of one group (TC-L3) ────────────────────────────────────────

#: The most senders that one answer gives.
MAX_SENDERS = 500


@dataclass(frozen=True)
class Sender:
    """One person who wrote in a group, and how many messages the store holds
    of that person. ``label`` is the name that the source shows, or the phone
    when it shows none. ``address`` is the phone with a ``+``, or None. The
    ``repr`` hides both."""

    count: int
    label: str = field(repr=False)
    address: str | None = field(default=None, repr=False)


_SENDERS_SQL = f"""
SELECT m.sender_label, m.sender_address, count(*) AS n
  FROM team_channel_messages m
 WHERE m.organization_id = {_BOUND_ORG}
   AND m.channel_id = CAST(:cid AS uuid)
   AND m.kind <> 'system'
   AND (m.sender_label IS NOT NULL OR m.sender_address IS NOT NULL)
 GROUP BY m.sender_label, m.sender_address
 ORDER BY n DESC, m.sender_label NULLS LAST, m.sender_address NULLS LAST
 LIMIT {MAX_SENDERS}
"""


async def senders(db: Any, channel: ReadableChannel) -> tuple[Sender, ...]:
    """The people who wrote in *channel*, most messages first, with no notice
    of the group. One label with two phones is two rows (§5.1)."""
    rows = (await db.execute(text(_SENDERS_SQL), {"cid": channel.id})).all()
    out: list[Sender] = []
    for row in rows:
        m = row._mapping
        address = f"+{m['sender_address']}" if m["sender_address"] else None
        out.append(Sender(int(m["n"]), m["sender_label"] or address or "", address))
    return tuple(out)
