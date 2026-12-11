"""TC-3a: each statement that opens a chat to another person is known (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §7.3 item 2. A chat that read a
team chat is never shared. The refusal is ``team_chat_mark.refuse_share``, and
``test_team_chats_guards_r8.py`` proves it on each door. This file finds the
doors, so a NEW door with no refusal is red.

**What it reads.** Each SQL statement of ``apps/``, ``packages/``, ``scripts/``
and the migrations that writes ``chat_session``, ``chat_session_participant``
or ``chat_message``. A statement is harmless only when this file can say so
from its text:

* an UPDATE that sets only the columns of :data:`HARMLESS`;
* an INSERT of a chat, or of a message, with plain values.

Each other one opens, or can open, a chat to another person. Examples: a write
of ``visibility`` or of the owner (``user_id``), a row of a person, a person's
row with another subject, a copy of messages, and a SET that the code builds.

**The pins are exact.** :data:`DOORS` and :data:`EXEMPT` hold each such
statement itself, by its digest and the start of its text. They hold no
function name that a second statement could hide behind. So a second statement
in a listed function is red, and so is an edit of a listed statement.

This file lists Python files with a glob, so it is a file of its own (the cap
of ``test_affected_tests.py`` counts the R8 files that do). It does not see a
statement whose table name comes from a variable.

Mutations, each red here (R7): take ``refuse_share`` out of one of the three
doors, or move it after the write; and each try of :data:`TRIES`.
"""

from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROOMS = "apps/services/gateway/gateway/routes/rooms.py"
CHAT = "apps/services/gateway/gateway/routes/chat.py"

#: A write of one of the three tables. ``\b`` after the name keeps
#: ``chat_session_agent`` and ``chat_session_member`` out.
_WRITE = re.compile(
    r'\b(insert\s+into|update(?:\s+only)?|merge\s+into(?:\s+only)?|copy)\s+'
    r'(?:"?public"?\s*\.\s*)?"?(chat_session_participant|chat_session|chat_message)"?'
    r'(?![\w"])', re.I)
_COMMENT = re.compile(r"/\*.*?\*/|--[^\n]*", re.S)

#: The columns that an UPDATE, or an ON CONFLICT, may set with no pin: none of
#: them lets another person read the chat. Any other column needs a pin.
HARMLESS = {
    "chat_session": {
        "title", "last_preview", "message_count", "member_summary", "workspace_path",
        "service_session_id", "archived_at", "updated_at", "continued_from", "channel",
        "agent_name", "floor_mode", "history_visibility", "team_chat_read_at",
    },
    "chat_session_participant": {"role"},
    "chat_message": {
        "content", "timestamp_ms", "tool_events", "progress_lines", "reasoning",
        "agent_state", "custom_events", "author_email", "author_kind", "authority",
        "run_member_email", "run_final_at", "member_typed", "superseded_at",
    },
}
#: The columns that an INSERT of a chat may name with no pin.
NEW_CHAT = HARMLESS["chat_session"] | {"id", "user_id"}


def _split(text: str) -> list[str]:
    """*text* at each comma that is in no bracket."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth += (ch in "([") - (ch in ")]")
        if ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    return [*parts, text[start:]]


def _set_columns(text: str) -> set[str] | None:
    """The columns that the SET list at the start of *text* writes, or None
    when the text cannot say. The list ends at a WHERE, a FROM or a RETURNING
    that is in no bracket."""
    depth = 0
    for m in re.finditer(r"[(\[]|[)\]]|\b(?:where|from|returning)\b", text, re.I):
        depth += (m.group() in "([") - (m.group() in ")]")
        if depth == 0 and m.group().isalpha():
            text = text[:m.start()]
            break
    names = [re.match(r'\s*"?([a-z_]\w*)"?\s*=', item, re.I) for item in _split(text)]
    return {m.group(1).lower() for m in names if m} if all(names) else None


def _reads_a_table(text: str) -> bool:
    """True when a FROM that is in no bracket comes before the first WHERE or
    ON CONFLICT of *text*."""
    depth = 0
    for m in re.finditer(r"[(\[]|[)\]]|\b(?:from|where|on\s+conflict)\b", text, re.I):
        depth += (m.group() in "([") - (m.group() in ")]")
        if depth == 0 and m.group()[0].isalpha():
            return m.group().lower() == "from"
    return False


def _opens(verb: str, table: str, rest: str) -> bool:
    """True when the statement can let another person read a chat. *rest* is its
    text after the name of the table."""
    table = table.lower()
    if verb.lower().split()[0] in ("merge", "copy"):
        return True
    if verb.lower().startswith("update"):
        m = re.match(r"\s*(?:(?:as\s+)?(?!set\b)\w+\s+)?set\b", rest, re.I)
        columns = _set_columns(rest[m.end():]) if m else None
        return columns is None or not columns <= HARMLESS[table]
    if table == "chat_session_participant":
        return True
    # A copy of rows is an INSERT with a SELECT that reads a table. The save of
    # a message is a SELECT of bound values, with a WHERE and no FROM.
    head = re.match(r"\s*(?:as\s+\w+\s*)?\(([^()]*)\)\s*(values|select)\b", rest, re.I)
    if not head:
        return True
    if head.group(2).lower() == "select" and (
            table == "chat_session" or _reads_a_table(rest[head.end():])):
        return True
    if table == "chat_session":
        columns = {c.strip().strip('"').lower() for c in head.group(1).split(",")}
        if not columns <= NEW_CHAT:
            return True
    again = re.search(r"\bdo\s+update\s+set\b", rest, re.I)
    columns = _set_columns(rest[again.end():]) if again else set()
    return columns is None or not columns <= HARMLESS[table]


#: A piece of a SET list that the code builds: one assignment, and no more.
_PIECE = re.compile(
    r'(?:\w+\.)?"?(?:visibility|user_id|subject|session_id)"?\s*=\s*[^=<>]*', re.I)


def _openings(text: str) -> list[str]:
    """Each statement of *text* that can open a chat, on one line. A piece of a
    SET list counts too, such as ``visibility = :v``: the code can put it into
    the ``{}`` of a known statement."""
    flat = " ".join(_COMMENT.sub(" ", text).split())
    found = list(_WRITE.finditer(flat))
    if not found and _PIECE.fullmatch(flat) and not re.search(r"\b(?:and|or)\b", flat, re.I):
        return [flat]
    out = []
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(flat)
        # A statement inside another one (a CTE) reads to the end of the text.
        body = flat[m.end():end]
        semi = body.find(";")
        body = body[:semi] if semi >= 0 else body
        if _opens(m.group(1), m.group(2), body):
            out.append((flat[m.start():m.end()] + body).strip())
    return out


def _pin(statement: str) -> str:
    """The exact name of a statement: its digest, and the start of its text."""
    digest = hashlib.sha256(statement.encode()).hexdigest()[:12]
    return f"{digest} {statement[:60].strip()}"


# ── The known statements ────────────────────────────────────────────────────

#: Each door: the file, the function, and the statement. The function calls
#: ``refuse_share`` before it.
DOORS: dict[tuple[str, str], list[str]] = {
    (ROOMS, "_add_participant"): [
        "5854786c0433 INSERT INTO chat_session_participant (session_id, subject, r",
        "fa0f85bfc293 INSERT INTO chat_session_participant (session_id, subject, r",
    ],
    (ROOMS, "_set_visibility"): [
        "11de7ca214f1 UPDATE chat_session SET visibility = :v, updated_at = now()",
    ],
    (ROOMS, "_update_room"): [
        "5213986d8911 UPDATE chat_session SET {}, updated_at = now() WHERE id = :s",
    ],
}

#: Each statement that looks like a door and opens nothing, by its file, with
#: the reason. One entry is one statement.
EXEMPT: dict[str, dict[str, str]] = {
    CHAT: {
        "6d43785ffd3b INSERT INTO chat_session_participant (session_id, subject, r":
            "the owner row of the member who made the chat, while nobody is in it",
        "94c6c345ca60 UPDATE chat_session s SET {} WHERE s.id = :id AND {}{}":
            "the title, the preview, the count and the archive (`_patch_session`)",
    },
    "apps/services/orchestrator/orchestrator/executor.py": {
        "45fc2f15920d INSERT INTO chat_session (id, user_id, agent_name, service_s":
            "a chat whose owner reads 'system' takes the member of its own run",
    },
    "scripts/demo_seed/seed_demo.py": {
        "fa1f627971e2 INSERT INTO chat_session (id, user_id, agent_name, title, la":
            "the chats of the demo company, each one private",
    },
    "infra/postgres/138_groups_and_session_participants.sql": {
        "0395bde74fe3 INSERT INTO chat_session_participant (session_id, subject, r":
            "the owner row of each chat from before the table",
        "a1a4ac3cdaae INSERT INTO chat_session_participant (session_id, subject, r":
            "the first owner of the org, for each chat that names no member, from before the table",
    },
    "infra/postgres/221_chat_session_creator_owner_backfill.sql": {
        "0395bde74fe3 INSERT INTO chat_session_participant (session_id, subject, r":
            "the owner row of each chat that had nobody",
        "d3871c02ae0b INSERT INTO chat_session_participant (session_id, subject, r":
            "the owner row of each chat that had nobody",
    },
}


# ── The source ──────────────────────────────────────────────────────────────


def _text(node: ast.AST) -> str | None:
    """The text of a string node. Each value that the code puts in reads as
    ``{}``: in an f-string, and beside a ``+``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "{}"
                       for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _text(node.left), _text(node.right)
        if left is not None or right is not None:
            return (left or "{}") + (right or "{}")
    return None


def _python(source: str) -> list[tuple[str, int, str]]:
    """``(function, line, statement)`` of each opening statement of *source*. A
    docstring is no statement."""
    tree = ast.parse(source)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            and n.body and isinstance(n.body[0], ast.Expr)}
    found: list[tuple[str, int, str]] = []

    def visit(node: ast.AST, name: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = (child.name if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef)
                     else name)
            text = None if id(child) in docs else _text(child)
            if text is not None:
                found.extend((inner, child.lineno, s) for s in _openings(text))
                # A `+` of strings is read whole. What stands inside it, such
                # as a call, can hold a statement of its own.
                for part in ast.walk(child):
                    if isinstance(part, ast.Call):
                        visit(part, inner)
                continue
            visit(child, inner)

    visit(tree, "<module>")
    return found


def _refusals(source: str) -> dict[str, int]:
    """The line of the first ``refuse_share`` call of each function."""
    out: dict[str, int] = {}
    for fn in ast.walk(ast.parse(source)):
        if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            calls = [c.lineno for c in ast.walk(fn) if isinstance(c, ast.Call)
                     and isinstance(c.func, ast.Name) and c.func.id == "refuse_share"]
            if calls:
                out[fn.name] = min(calls)
    return out


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


@pytest.fixture(scope="module")
def found() -> list[tuple[str, str, int, str]]:
    """``(file, function, line, pin)`` of each opening statement."""
    out: list[tuple[str, str, int, str]] = []
    for top in ("apps", "packages", "scripts", "infra/postgres"):
        for path in sorted((ROOT / top).rglob("*")):
            if path.suffix not in (".py", ".sql", ".sh") or "node_modules" in path.parts:
                continue
            # The generated files hold the schema, and the backfill of the tenant.
            if "generated" in path.name or path.parent.name == "generated":
                continue
            source = _read(path)
            if "chat_session" not in source and "chat_message" not in source:
                continue
            rel = path.relative_to(ROOT).as_posix()
            rows = (_python(source) if path.suffix == ".py"
                    else [("<sql>", 0, s) for s in _openings(source)])
            # A piece counts only beside a statement whose SET the code builds.
            if not any(re.search(r"\bset \{", s, re.I) for _fn, _line, s in rows):
                rows = [r for r in rows if _WRITE.search(r[2])]
            out.extend((rel, fn, line, _pin(s)) for fn, line, s in rows)
    return out


def test_each_statement_is_known(found) -> None:
    """A new row here: call ``team_chat_mark.refuse_share(s, session_id)``
    FIRST in its transaction, and add it to :data:`DOORS`. If it opens nothing,
    add it to :data:`EXEMPT` and say why."""
    known = [(rel, fn, pin) for (rel, fn), pins in DOORS.items() for pin in pins]
    seen = [(rel, fn, pin) for rel, fn, _line, pin in found if (rel, fn) in DOORS]
    assert sorted(seen) == sorted(known)
    exempt = [(rel, pin) for rel, pins in EXEMPT.items() for pin in pins]
    rest = [(rel, pin) for rel, fn, _line, pin in found if (rel, fn) not in DOORS]
    assert sorted(rest) == sorted(exempt)


def test_each_door_refuses_before_it_writes(found) -> None:
    refusals = _refusals(_read(ROOT / ROOMS))
    for rel, fn in DOORS:
        line = min(line for r, f, line, _pin in found if (r, f) == (rel, fn))
        assert fn in refusals, f"{fn} does not call refuse_share"
        assert refusals[fn] < line, f"{fn} writes before it calls refuse_share"


# ── The finder ──────────────────────────────────────────────────────────────

#: Each way to open a chat that a reviewer tried, and more.
TRIES = (
    "UPDATE chat_session SET visibility = :v WHERE id = :s",
    "UPDATE chat_session cs SET visibility = 'org' WHERE cs.id = :s",
    "UPDATE chat_session AS s\n   SET title = :t,\n       visibility = 'org'",
    "UPDATE public.chat_session SET visibility = 'org'",
    'UPDATE "public"."chat_session" SET visibility = \'org\'',
    "update only chat_session set visibility = 'org'",
    "UPDATE /* x */ chat_session -- y\n SET visibility = 'org'",
    "UPDATE chat_session SET (title, visibility) = (:a, :b)",
    "UPDATE chat_session SET {}, updated_at = now() WHERE id = :s",
    "UPDATE chat_session SET title = :t, {} = :v",
    "UPDATE chat_session SET user_id = :u WHERE id = :s",
    "UPDATE chat_session SET organization_id = :o",
    "UPDATE chat_session SET title = (SELECT visibility FROM x WHERE y), visibility = 'org'",
    "UPDATE chat_session ",
    "INSERT INTO chat_session (id, user_id, visibility) VALUES (:a, :b, 'org')",
    "INSERT INTO chat_session (id, user_id) VALUES (:a, :b) "
    "ON CONFLICT (id) DO UPDATE SET visibility = 'org'",
    "INSERT INTO chat_session (id, user_id) VALUES (:a, :b) "
    "ON CONFLICT (id) DO UPDATE SET user_id = EXCLUDED.user_id",
    "INSERT INTO chat_session (id, user_id) SELECT :a, :b",
    "INSERT INTO chat_session VALUES (:a, :b)",
    "INSERT INTO chat_session_participant (session_id, subject) VALUES (:s, :u)",
    "INSERT INTO public.chat_session_participant (session_id) VALUES (:s)",
    "WITH a AS (SELECT 1) INSERT INTO chat_session_participant SELECT * FROM a",
    "UPDATE chat_session_participant SET subject = :u WHERE session_id = :s",
    "UPDATE chat_session_participant p SET role = 'owner', subject = 'org'",
    "UPDATE chat_session_participant SET session_id = :s",
    "MERGE INTO chat_session_participant AS t USING x ON (a = b)",
    "COPY chat_session_participant FROM STDIN",
    "INSERT INTO chat_message (id, session_id, content) "
    "SELECT id || 'x', :new, content FROM chat_message WHERE session_id = :old",
    "INSERT INTO chat_message SELECT * FROM chat_message",
    "INSERT INTO chat_message (id, session_id) SELECT (SELECT 1 FROM x), m.s FROM chat_message m",
    "UPDATE chat_message SET session_id = :new WHERE session_id = :old",
    # A piece that the code puts into the SET of a known statement.
    "visibility = :v", "visibility = 'org'", "s.visibility = COALESCE(:v, 'org')",
    "user_id = :u", "subject = :x",
)
QUIET = (
    "title = :title", "archived_at = NULL", "s.user_id = :uid AND s.id = :id",
    "visibility", "history_visibility = :h", "visibility == 'org'",
    "SELECT subject FROM chat_session_participant",
    "DELETE FROM chat_session_participant WHERE session_id = :s",
    "UPDATE chat_session_participant SET role = :r WHERE subject = :s",
    "UPDATE chat_session SET title = :t WHERE visibility = 'private' AND user_id = :u",
    "UPDATE chat_session AS s SET member_summary = {} WHERE s.id = :s",
    "UPDATE chat_session SET history_visibility = 'full' WHERE id = :s",
    "UPDATE chat_session SET title = 'set visibility = org', updated_at = now()",
    "INSERT INTO chat_session (id, user_id) VALUES (:a, :b) ON CONFLICT (id) DO NOTHING",
    "INSERT INTO chat_session (id, user_id) VALUES (:a, :b) "
    "ON CONFLICT (id) DO UPDATE SET title = COALESCE(EXCLUDED.title, 'a, b')",
    "INSERT INTO chat_session_agent (session_id) VALUES (:s)",
    "UPDATE chat_session_member SET pinned_at = now()",
    "INSERT INTO chat_message (id, session_id, content) VALUES (:a, :b, :c) "
    "ON CONFLICT (session_id, id) DO UPDATE SET content = EXCLUDED.content",
    "UPDATE chat_message SET run_final_at = now() WHERE session_id = :s",
    "INSERT INTO chat_message (id, session_id) SELECT CAST(:a AS text), CAST(:b AS text) "
    "WHERE EXISTS (SELECT 1 FROM chat_message WHERE id = :a)",
)


@pytest.mark.parametrize("sql", TRIES)
def test_the_finder_sees_a_statement_that_opens_a_chat(sql: str) -> None:
    assert _openings(sql), sql


@pytest.mark.parametrize("sql", QUIET)
def test_the_finder_leaves_a_statement_that_opens_nothing(sql: str) -> None:
    assert _openings(sql) == [], sql


def test_a_second_statement_is_another_pin() -> None:
    """A second statement in a listed function, a changed one, and a statement
    that the code builds with a ``+``."""
    first = "INSERT INTO chat_session_participant (a) VALUES (1)"
    two = f"def f(s):\n    s.execute({first!r})\n    s.execute({(first + ' ')!r} + 'x')\n"
    rows = _python(two)
    assert [fn for fn, _line, _s in rows] == ["f", "f"]
    assert len({_pin(s) for _fn, _line, s in rows}) == 2
    assert _pin(first) != _pin(first.replace("1", "2"))
    assert _python("def f(x):\n    return 'UPDATE chat_session ' + x + ' WHERE 1=1'\n")
    assert _python('def f():\n    """UPDATE chat_session SET visibility"""\n') == []
    inside = "def f(s):\n    return 'a' + g('UPDATE chat_session SET visibility = 1')\n"
    assert len(_python(inside)) == 1
