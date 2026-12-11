"""TC-3a: each function that opens a chat to another person refuses (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §7.3 item 2. A chat that read a
team chat is never shared. The refusal is ``team_chat_mark.refuse_share``, and
``test_team_chats_guards_r8.py`` proves it on each door. This file finds the
doors by name, so a NEW function that opens a chat is red.

A door is a function of ``apps/`` or ``packages/`` whose text holds one of
these: an insert into ``chat_session_participant``; a new ``chat_session`` with
its ``visibility``; or an ``UPDATE chat_session`` that sets ``visibility``,
``user_id``, or columns that the code puts in (``SET {}``).

⚠️ It is a reminder and not a proof. A person can fool it: with an alias or a
schema in the SQL, with a SET that another function builds, with an ON
CONFLICT, or with a second statement in a listed function. The reviewer of a
change to the people of a chat reads the SQL.

It lists Python files with a glob, so it is a file of its own (the cap of
``test_affected_tests.py`` counts the R8 files that do). Mutations, each red
here (R7): take ``refuse_share`` out of one of the three doors; move it after
the write; add an insert into ``chat_session_participant`` to another function.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROOMS = "apps/services/gateway/gateway/routes/rooms.py"
CHAT = "apps/services/gateway/gateway/routes/chat.py"
EXECUTOR = "apps/services/orchestrator/orchestrator/executor.py"

#: Each door. It calls ``refuse_share`` before its first write.
DOORS = {(ROOMS, "_add_participant"), (ROOMS, "_set_visibility"), (ROOMS, "_update_room")}
#: A function that looks like a door and opens nothing, and why.
NOT_A_DOOR = {
    (CHAT, "_ensure_session_rows"): "the owner row of the member who made the chat",
    (CHAT, "_patch_session"): "the title, the preview, the count and the archive",
    # The old SQL took the owner in its ON CONFLICT, which the finder missed.
    # A row of the owner `system` is no member's. It opens to its own runner.
    (EXECUTOR, "_store_session_id"): "a `system` row goes to the member who runs it",
    (EXECUTOR, "_write"): "the body of _store_session_id",
}

_OPENS = re.compile(
    r"insert into chat_session_participant\b"
    r"|insert into chat_session \([^)]*\bvisibility\b"
    r"|update chat_session (?:as )?(?:\w )?set "
    r"(?:\{\}|(?:(?! where ).)*?(?:\b(?:visibility|user_id) *=|, \{\}))", re.I)


def _opens(sql: str) -> bool:
    return bool(_OPENS.search(" ".join(sql.split())))


def _text(node: ast.AST) -> str:
    """The text of a string node, with each f-string value as ``{}``."""
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "{}"
                       for v in node.values)
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _doors_of(source: str) -> dict[str, tuple[int, int | None]]:
    """Each function of *source* that opens a chat: the line of its first such
    statement, and the line of its first ``refuse_share`` call, or None."""
    found: dict[str, tuple[int, int | None]] = {}
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        writes = [n.lineno for n in ast.walk(fn) if _opens(_text(n))]
        refuses = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Name) and n.func.id == "refuse_share"]
        if writes:
            found[fn.name] = (min(writes), min(refuses, default=None))
    return found


def _all() -> dict[tuple[str, str], tuple[int, int | None]]:
    out: dict[tuple[str, str], tuple[int, int | None]] = {}
    for top in ("apps", "packages"):
        for path in sorted((ROOT / top).rglob("*.py")):
            source = path.read_text(encoding="utf-8-sig", errors="replace")
            if "chat_session" in source:
                rel = path.relative_to(ROOT).as_posix()
                out.update({(rel, name): v for name, v in _doors_of(source).items()})
    return out


def test_each_door_refuses_before_it_writes() -> None:
    """A new name here: call ``team_chat_mark.refuse_share(s, session_id)``
    FIRST in the transaction, and add it to :data:`DOORS`. If it opens nothing,
    say why in :data:`NOT_A_DOOR`."""
    found = _all()
    assert set(found) == DOORS | set(NOT_A_DOOR)
    for door in sorted(DOORS):
        write, refuse = found[door]
        assert refuse is not None, f"{door} does not call refuse_share"
        assert refuse < write, f"{door} writes before it calls refuse_share"


def test_the_finder_sees_each_kind_of_door() -> None:
    """Non-vacuity."""
    for sql in (
        "INSERT INTO chat_session_participant (session_id) VALUES (:s)",
        "INSERT INTO chat_session (id, user_id, visibility) VALUES (:a, :b, 'org')",
        "UPDATE chat_session SET visibility = :v WHERE id = :s",
        "UPDATE chat_session s SET title = :t,\n  visibility = 'org' WHERE s.id = :s",
        "UPDATE chat_session SET user_id = :u WHERE id = :s",
        "UPDATE chat_session SET {}, updated_at = now() WHERE id = :s",
    ):
        assert _opens(sql), sql
    for sql in (
        "SELECT subject FROM chat_session_participant",
        "UPDATE chat_session_participant SET role = :r",
        "UPDATE chat_session SET title = :t WHERE visibility = 'private' AND user_id = :u",
        "UPDATE chat_session AS s SET member_summary = {} WHERE s.id = :s",
        "UPDATE chat_session SET history_visibility = 'full' WHERE id = :s",
        "INSERT INTO chat_session (id, user_id) VALUES (:a, :b)",
    ):
        assert not _opens(sql), sql
