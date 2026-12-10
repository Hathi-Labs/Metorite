"""TC-3a: each door that opens a chat to another person asks the mark (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §7.3 item 2. A chat that read a
team chat is never shared. The refusal is ``team_chat_mark.refuse_share``, and
``test_team_chats_guards_r8.py`` proves it on each door. This file finds the
doors, so a NEW door with no refusal is red.

A door is a statement that can add a person to a chat: an insert into
``chat_session_participant``, or a write of ``chat_session.visibility``. An
UPDATE of ``chat_session`` with a SET that the code builds counts too, because
no reader of the source can say what it sets.

This file lists Python files with a glob, so it is a file of its own (the cap
of ``test_affected_tests.py`` counts the R8 files that do).

Mutations, each red here (R7): take ``refuse_share`` out of one of the three
doors; move it after the write; add an insert into
``chat_session_participant`` to another function.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROOMS = "apps/services/gateway/gateway/routes/rooms.py"
CHAT = "apps/services/gateway/gateway/routes/chat.py"

#: Each door. It calls ``refuse_share`` before its first write.
DOORS = {(ROOMS, "_add_participant"), (ROOMS, "_set_visibility"), (ROOMS, "_update_room")}

#: A statement that looks like a door and opens nothing, and why.
NOT_A_DOOR = {
    (CHAT, "_ensure_session_rows"): "the owner row of the member who made the chat",
    (CHAT, "_patch_session"): "the title, the preview, the count and the archive",
}

_UPDATE = re.compile(r"UPDATE chat_session (?:AS )?(?:[a-z] )?SET (.*?)(?: WHERE |$)", re.I)
_INSERT = re.compile(r"INSERT INTO chat_session \(([^)]*)\)", re.I)


def _opens(sql: str) -> bool:
    """True when *sql* can let another person read a chat."""
    flat = " ".join(sql.split())
    if re.search(r"INSERT INTO chat_session_participant\b", flat, re.I):
        return True
    sets = [m.group(1) for m in _UPDATE.finditer(flat)]
    # A column that the code names (``SET {}``, or ``{} =``) can be any column.
    if any(re.search(r"^ *\{|\{\} *=", s) or re.search(r"(?<!history_)\bvisibility\b", s)
           for s in sets):
        return True
    return any(re.search(r"(?<!history_)\bvisibility\b", m.group(1))
               for m in _INSERT.finditer(flat))


def _text(node: ast.AST) -> str | None:
    """The text of a string node, with each f-string value as ``{}``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "{}"
                       for v in node.values)
    return None


def _doors_of(source: str) -> dict[str, tuple[int, int | None]]:
    """Each function of *source* that opens a chat: the line of its first such
    statement, and the line of its first ``refuse_share`` call, or None."""
    tree = ast.parse(source)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            and n.body and isinstance(n.body[0], ast.Expr)}
    found: dict[str, tuple[int, int | None]] = {}

    def visit(node: ast.AST, name: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = name
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                inner = child.name
            text = None if id(child) in docs else _text(child)
            if text is not None and _opens(text):
                line = min(child.lineno, found.get(inner, (child.lineno, None))[0])
                found[inner] = (line, None)
            visit(child, inner)

    visit(tree, "<module>")
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef) and fn.name in found:
            calls = [c.lineno for c in ast.walk(fn) if isinstance(c, ast.Call)
                     and isinstance(c.func, ast.Name) and c.func.id == "refuse_share"]
            found[fn.name] = (found[fn.name][0], min(calls) if calls else None)
    return found


def _all() -> dict[tuple[str, str], tuple[int, int | None]]:
    out: dict[tuple[str, str], tuple[int, int | None]] = {}
    for top in ("apps", "packages"):
        for path in sorted((ROOT / top).rglob("*.py")):
            source = path.read_text(encoding="utf-8-sig", errors="replace")
            if "chat_session" not in source:
                continue
            rel = path.relative_to(ROOT).as_posix()
            out.update({(rel, name): v for name, v in _doors_of(source).items()})
    return out


def test_each_door_is_known() -> None:
    """A new name here: call ``team_chat_mark.refuse_share(s, session_id)``
    FIRST in the transaction, and add it to :data:`DOORS`. If it opens nothing,
    say why in :data:`NOT_A_DOOR`."""
    assert set(_all()) == DOORS | set(NOT_A_DOOR)


def test_each_door_refuses_before_it_writes() -> None:
    found = _all()
    for door in sorted(DOORS):
        write, refuse = found[door]
        assert refuse is not None, f"{door} does not call refuse_share"
        assert refuse < write, f"{door} writes before it calls refuse_share"


def test_the_finder_sees_each_kind_of_door() -> None:
    """Non-vacuity."""
    for sql in (
        "INSERT INTO chat_session_participant (session_id) VALUES (:s)",
        "UPDATE chat_session SET visibility = :v WHERE id = :s",
        "UPDATE chat_session s SET title = :t,\n  visibility = 'org' WHERE s.id = :s",
        "UPDATE chat_session SET {}, updated_at = now() WHERE id = :s",
        "INSERT INTO chat_session (id, user_id, visibility) VALUES (:a, :b, 'org')",
    ):
        assert _opens(sql), sql
    for sql in (
        "SELECT subject FROM chat_session_participant",
        "DELETE FROM chat_session_participant WHERE session_id = :s",
        "UPDATE chat_session_participant SET role = :r",
        "UPDATE chat_session SET title = :t WHERE visibility = 'private'",
        "UPDATE chat_session AS s SET member_summary = {} WHERE s.id = :s",
        "UPDATE chat_session SET history_visibility = 'full' WHERE id = :s",
        "INSERT INTO chat_session (id, user_id) VALUES (:a, :b)",
    ):
        assert not _opens(sql), sql
    source = (
        "def late(s):\n    s.execute('UPDATE chat_session SET visibility = 1 WHERE 1=1')\n"
        "    refuse_share(s, 'x')\n"
        "def bare(s):\n    s.execute('INSERT INTO chat_session_participant (a) VALUES (1)')\n"
    )
    assert _doors_of(source) == {"late": (2, 3), "bare": (5, None)}
