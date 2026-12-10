"""The thread of an IMAP mail: the root of its conversation (task 5648).

Spec: ``project-docs/specs/email_app_master_plan.md`` §25, D-EM-76. The IMAP
parse gave each mail its OWN Message-ID as ``thread_id``, so a reply never
joined its parent (56,300 production mails made 56,210 threads). This module
holds the one rule, and ``persist.upsert_message`` and
``scripts/rethread_imap_mail.py`` both use it:

1. ``reference_ids`` reads ``References`` and then ``In-Reply-To``, in that
   order, with no duplicate. Each id stays ``<id>``, with its case, so it
   compares with a stored ``internet_message_id``.
2. ``key_for`` takes the thread of the first stored reference. With none, it
   takes the first reference, else the own id, normalised by ``thread_key``.
3. ``pull_late_replies`` moves the stored mails whose thread is the own id
   of a mail that arrived late into the thread of that mail.
4. ``carry_side_rows`` moves the status row, the AI draft and the
   assignment of a thread that has no mail left (§25.4).

Outlook and Gmail never set ``thread_refs``, so nothing here reaches them.
With ``EMAIL_IMAP_THREADING_ORGS`` empty, points 2 to 4 do not run.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import text

logger = logging.getLogger(__name__)

_ID = re.compile(r"<([^<>\s]+)>")

#: The most references that one mail keeps. A long thread repeats its root
#: first, so the first one and the newest ones stay.
MAX_REFS = 50

#: The tables whose rows follow a thread (§25.4), each with the column that
#: names its newest row. Each one keys on ``(account_id, thread_id)`` (with
#: ``organization_id`` for the assignments, which the tenant binds). When
#: two old threads join one new thread, the newest row moves (review P1).
SIDE_TABLES = {"email_thread_status": "last_message_at",
               "email_ai_drafts": "created_at",
               "email_thread_assignments": "assigned_at"}


def imap_threading_on(org: str | None = None) -> bool:
    """True when ``EMAIL_IMAP_THREADING_ORGS`` lists *org* (or ``*``).

    The one reader of the flag. *org* falls back to the bound tenant. A
    fault reads as off, so the ids of before stay."""
    try:
        import acb_common
        from acb_common.assistant_profile import _parse_orgs
        from acb_common.db import current_tenant

        raw = str(acb_common.get_settings().email_imap_threading_orgs or "")
        orgs = _parse_orgs(raw, star=True)
        if "*" in orgs:
            return True
        org = org or current_tenant()
        return bool(org) and str(org).strip().lower() in orgs
    except Exception:
        logger.warning("email.imap_threading_flag_unreadable", exc_info=True)
        return False


def own_ref(message_id: Any) -> str | None:
    """The Message-ID of a mail as ``<id>``, or None when it holds none."""
    value = re.sub(r"\s+", " ", str(message_id or ""))
    m = _ID.search(value)
    if m:
        return f"<{m.group(1)}>"
    bare = value.strip()
    if bare and "@" in bare and not re.search(r"[<>\s]", bare):
        return f"<{bare}>"
    return None


def reference_ids(references: Any, in_reply_to: Any) -> list[str]:
    """The ids of ``References`` and then ``In-Reply-To``, as ``<id>``.

    The order of the headers stays, so the root of the conversation comes
    first. A repeat is dropped. More than :data:`MAX_REFS` keeps the first
    one and the newest ones."""
    out: list[str] = []
    seen: set[str] = set()
    for value in (references, in_reply_to):
        for m in _ID.finditer(re.sub(r"\s+", " ", str(value or ""))):
            ref = f"<{m.group(1)}>"
            if ref not in seen:
                seen.add(ref)
                out.append(ref)
    if len(out) > MAX_REFS:
        out = out[:1] + out[-(MAX_REFS - 1):]
    return out


def thread_key(value: Any) -> str:
    """The normalised key of one id: no brackets, no white space, lower case."""
    return re.sub(r"\s+", "", str(value or "")).strip("<>").lower()


def own_key(own: str | None, refs: list[str]) -> str | None:
    """The key that rule 2 gives when no reference is stored."""
    if refs:
        return thread_key(refs[0])
    if own:
        return thread_key(own)
    return None


_LOOKUP = """SELECT thread_id FROM email_messages
 WHERE account_id = :aid
   AND internet_message_id = ANY(CAST(:refs AS text[]))
   AND thread_id IS NOT NULL
 ORDER BY array_position(CAST(:refs AS text[]), internet_message_id)
 LIMIT 1"""


async def key_for(db: Any, account_id: str, own: str | None,
                  refs: list[str], fallback: str | None) -> str | None:
    """The thread of a new IMAP mail (rule 2 of D-EM-76).

    The thread of the first stored reference wins. With none, the first
    reference, else the own id, gives the key. A mail with neither keeps
    *fallback*, the id of before."""
    if refs:
        row = (await db.execute(text(_LOOKUP), {
            "aid": account_id, "refs": list(refs)})).fetchone()
        if row is not None and row.thread_id:
            return str(row.thread_id)
    return own_key(own, refs) or fallback


async def carry_side_rows(db: Any, account_id: str, old: str, new: str) -> None:
    """Move the side rows of thread *old* to *new*, when no mail keeps *old*.

    A row moves when *new* has none, else it is deleted (§25.4). The kept
    status row names a ``last_message_id`` that is not the latest mail of
    the joined thread, so Reply Zero determines it again."""
    if old and new and old != new:
        await carry_many(db, account_id, {old: new})


async def carry_many(db: Any, account_id: str,
                     moves: dict[str, str]) -> list[str]:
    """:func:`carry_side_rows` for many threads, in a fixed count of
    statements. *moves* maps each old thread to its new one. For each table,
    the NEWEST row of the old threads of one new thread moves into it when
    the new thread has none. Each other row of an old thread with no mail
    left is deleted. A thread that still holds a mail keeps its rows.
    Returns each deleted row as ``{"table": ..., "row": ...}`` JSON, so the
    job can keep a copy (review P1)."""
    moves = {o: n for o, n in moves.items() if o and n and o != n}
    if not moves:
        return []
    olds = sorted(moves)
    news = [moves[o] for o in olds]
    deleted: list[str] = []
    for table, newest in SIDE_TABLES.items():
        await db.execute(text(
            f"UPDATE {table} t SET thread_id = v.new "
            "FROM (SELECT DISTINCT ON (u.new) u.old, u.new FROM unnest("
            "CAST(:olds AS text[]), CAST(:news AS text[])) AS u(old, new) "
            f" JOIN {table} y ON y.account_id = :aid AND y.thread_id = u.old "
            # Review P3: an old thread that still holds a mail keeps its
            # row, so it never wins the choice of the row that moves.
            " WHERE NOT EXISTS (SELECT 1 FROM email_messages m "
            "  WHERE m.account_id = :aid AND m.thread_id = u.old) "
            f" ORDER BY u.new, y.{newest} DESC NULLS LAST, u.old) v "
            "WHERE t.account_id = :aid AND t.thread_id = v.old "
            f"AND NOT EXISTS (SELECT 1 FROM {table} x "
            "  WHERE x.account_id = :aid AND x.thread_id = v.new)"),
            {"aid": account_id, "olds": olds, "news": news})
        rows = (await db.execute(text(
            f"DELETE FROM {table} t "
            "WHERE t.account_id = :aid "
            "AND t.thread_id = ANY(CAST(:olds AS text[])) "
            "AND NOT EXISTS (SELECT 1 FROM email_messages m "
            "  WHERE m.account_id = :aid AND m.thread_id = t.thread_id) "
            f"RETURNING json_build_object('table', '{table}', 'row', "
            "row_to_json(t))::text AS j"),
            {"aid": account_id, "olds": olds})).fetchall()
        deleted += [str(x.j) for x in rows]
    return deleted


async def remap_task_origins(db: Any, ids: list[str], keys: list[str]) -> None:
    """Point ``pm_tasks.origin.thread_id`` of each task made from a moved mail
    at its new thread (§25.4). ``origin.email_id`` is the row id of the mail."""
    if not ids:
        return
    await db.execute(text(
        "UPDATE pm_tasks t SET origin = jsonb_set(t.origin, '{thread_id}', "
        "to_jsonb(v.k)) "
        "FROM unnest(CAST(:ids AS text[]), CAST(:keys AS text[])) AS v(id, k) "
        "WHERE t.origin ? 'thread_id' AND t.origin->>'email_id' = v.id "
        "AND t.origin->>'thread_id' IS DISTINCT FROM v.k"),
        {"ids": list(ids), "keys": list(keys)})


async def pull_late_replies(db: Any, account_id: str, provider_id: str,
                            own: str | None) -> int:
    """Rule 3: the stored mails whose thread is the own id of this mail move
    into the thread that this mail has now. Returns the count moved."""
    if not own:
        return 0
    row = (await db.execute(text(
        "SELECT thread_id FROM email_messages WHERE account_id = :aid "
        "AND provider_message_id = :pid"),
        {"aid": account_id, "pid": provider_id})).fetchone()
    target = str(row.thread_id) if row is not None and row.thread_id else None
    if not target:
        return 0
    olds = sorted({thread_key(own), own} - {target})
    if not olds:
        return 0
    moved = (await db.execute(text(
        "UPDATE email_messages SET thread_id = :target, updated_at = now() "
        "WHERE account_id = :aid AND thread_id = ANY(CAST(:olds AS text[])) "
        "AND provider_message_id <> :pid RETURNING id"),
        {"aid": account_id, "target": target, "olds": olds,
         "pid": provider_id})).fetchall()
    if moved:
        await carry_many(db, account_id, {old: target for old in olds})
        await remap_task_origins(db, [str(m.id) for m in moved],
                                 [target] * len(moved))
    return len(moved)


# ── The re-thread of stored mail (§25.3) ────────────────────────────────────

_UNREAD = """SELECT provider_message_id, internet_message_id
  FROM email_messages
 WHERE account_id = :aid AND thread_refs IS NULL
   AND internet_message_id IS NOT NULL
 ORDER BY provider_message_id
 LIMIT :n"""


async def unread_batch(db: Any, account_id: str, n: int) -> list[tuple[str, str]]:
    """Up to *n* stored mails of the mailbox whose references are not read."""
    rows = (await db.execute(text(_UNREAD), {"aid": account_id, "n": n})).fetchall()
    return [(str(r.provider_message_id), str(r.internet_message_id)) for r in rows]


async def count_unread(db: Any, account_id: str) -> int:
    return int((await db.execute(text(
        "SELECT count(*) FROM email_messages WHERE account_id = :aid "
        "AND thread_refs IS NULL AND internet_message_id IS NOT NULL"),
        {"aid": account_id})).scalar_one())


async def store_refs(db: Any, account_id: str, batch: list[tuple[str, str]],
                     got: dict[str, tuple[str | None, list[str]]]) -> tuple[int, int]:
    """Write the references of each mail of *batch*. A mail whose answer is
    missing, or names another Message-ID (a new UIDVALIDITY), gets an empty
    array, so it keeps its own thread and the run moves on. Returns the
    count with at least one reference, and the count with no answer, which
    the job prints (review P2). Each id goes through ``storable``, so a byte
    that Postgres refuses never stops a batch (task 5528)."""
    from acb_common.pg_text import storable

    with_refs = missing = 0
    for pid, imid in batch:
        own, refs = got.get(pid, (None, []))
        if own is None or own != own_ref(imid):
            missing += 1
            refs = []
        refs = [x for x in (storable(r, replacement="") for r in refs) if x]
        with_refs += bool(refs)
        await db.execute(text(
            "UPDATE email_messages SET thread_refs = CAST(:refs AS text[]) "
            "WHERE account_id = :aid AND provider_message_id = :pid "
            "AND thread_refs IS NULL"),
            {"aid": account_id, "pid": pid, "refs": list(refs)})
    return with_refs, missing


_ALL_READ = """SELECT id, internet_message_id, thread_id, thread_refs, received_at
  FROM email_messages
 WHERE account_id = :aid AND thread_refs IS NOT NULL
   AND internet_message_id IS NOT NULL"""


def plan_threads(rows: list[Any]) -> dict[str, str]:
    """``{row id: thread key}`` for each row whose thread must change.

    Each mail joins each of its references (union-find). The key of a group
    is the key that rule 2 gives its oldest mail, the least
    ``(received_at, id)``. A row with no date sorts last."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    info = []
    for r in rows:
        own = own_ref(r.internet_message_id)
        if not own:
            continue
        refs = list(r.thread_refs or [])
        node = thread_key(own)
        find(node)
        for ref in refs:
            union(node, thread_key(ref))
        info.append((r, own, refs, node))
    oldest: dict[str, tuple[Any, str]] = {}
    for r, own, refs, node in info:
        root = find(node)
        sort = (r.received_at is None, r.received_at or 0, str(r.id))
        cur = oldest.get(root)
        if cur is None or sort < cur[0]:
            oldest[root] = (sort, own_key(own, refs) or node)
    changes: dict[str, str] = {}
    for r, _own, _refs, node in info:
        key = oldest[find(node)][1]
        if r.thread_id != key:
            changes[str(r.id)] = key
    return changes


async def join_threads(db: Any, account_id: str, *, apply: bool,
                       keep: Any = None) -> dict[str, Any]:
    """Plan, and with *apply* write, the threads of the stored mail of one
    mailbox. A second run with no new mail changes nothing.

    The dry run writes the join in a savepoint and rolls it back: it keeps
    nothing, but it takes the row locks of the mailbox for a few seconds.
    With *apply*, *keep* gets the deleted side rows BEFORE the caller
    commits (review P2), so a failed write of the copy rolls the join
    back."""
    rows = (await db.execute(text(_ALL_READ), {"aid": account_id})).fetchall()
    changes = plan_threads(rows)
    old_of = {str(r.id): r.thread_id for r in rows}
    out: dict[str, Any] = {
        "mails": len(rows), "moved": len(changes),
        "threads_before": len({r.thread_id for r in rows}),
        "threads_after": len({changes.get(str(r.id), r.thread_id) for r in rows}),
        "side_rows_deleted": 0}
    if not changes:
        return out
    if not apply:
        # The dry run writes the join in a savepoint and rolls it back, so
        # it counts the side rows that a run would delete (review P1).
        nested = await db.begin_nested()
        try:
            deleted = await _write_join(db, account_id, changes, old_of)
        finally:
            await nested.rollback()
        out["side_rows_deleted"] = len(deleted)
        return out
    deleted = await _write_join(db, account_id, changes, old_of)
    out["side_rows_deleted"] = len(deleted)
    if keep is not None:
        keep(deleted)
    return out


async def _write_join(db: Any, account_id: str, changes: dict[str, str],
                      old_of: dict[str, Any]) -> list[str]:
    ids = sorted(changes)
    await db.execute(text(
        "UPDATE email_messages m SET thread_id = v.k, updated_at = now() "
        "FROM unnest(CAST(:ids AS uuid[]), CAST(:keys AS text[])) AS v(id, k) "
        "WHERE m.id = v.id AND m.account_id = :aid"),
        {"aid": account_id, "ids": ids, "keys": [changes[i] for i in ids]})
    moves: dict[str, str] = {}
    for rid in ids:
        old = old_of.get(rid)
        if old:
            moves.setdefault(old, changes[rid])
    deleted = await carry_many(db, account_id, moves)
    await remap_task_origins(db, ids, [changes[i] for i in ids])
    return deleted
