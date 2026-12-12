"""Each SQL statement on ``org_group`` names the organization (task 6042).

A slug of ``org_group`` is unique only inside one organization. So a statement
that names no organization reads the groups of every company. Two did. The
share picker (``GET /chat/directory``) showed each member the group names of
every company, and the room page took the group name of another company for a
participant ``group:<slug>``.

Since migration 734 (task 6061b) the table has the tenant policy and FORCE row
level security. This fence still binds: a superuser or a role with BYPASSRLS
(a dev stack, a migration, a maintenance script) sees every row, and then the
statement is the only thing that holds one organization.

The rule, for each string in ``apps/`` and ``packages/`` that names the table:

* a read, an update or a delete compares ``organization_id`` of the GROUP. The
  ``organization_id`` of another table in the statement does not count;
* that test stands in a WHERE or an ON clause. A test in the select list, in
  ORDER BY or in a CASE keeps no row out;
* no ``OR`` stands beside that test at its bracket level, or at the level of
  any bracket round it, up to its own query. ``org AND a OR b`` and
  ``(org) OR b`` read every company through ``b``;
* no ``NOT`` stands before that test or before a bracket round it;
* the other side of the test is not the same column. ``g.organization_id =
  g.organization_id`` is true for each row;
* an insert writes ``organization_id``.

A statement that is safe for another reason goes in :data:`ALLOWED`, with the
reason. The key is the statement itself, so a change of the statement asks for
the reason again. Task 6061b closed the last three, so the map is empty.

The fence reads the source and needs no database. Its R8 halves are
``test_rooms_group_names_r8.py`` and ``test_org_group_rls_r8.py``.
"""

from __future__ import annotations

import ast
import functools
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_TREES = ("apps", "packages")

_PROJECTS_CORE = "apps/services/gateway/gateway/routes/projects/core.py"
_ADMIN_GROUPS = "apps/services/gateway/gateway/routes/admin/groups.py"
_ROOM_ROUTES = "apps/services/gateway/gateway/routes/rooms.py"

#: (file, statement) to the reason it may name no organization. Empty since
#: task 6061b: each statement names the organization of the group.
ALLOWED: dict[tuple[str, str], str] = {}

#: The table, and the alias after it. ``\b`` keeps ``org_group_member`` out.
_TABLE = re.compile(
    r"\borg_group\b(?!\s*\.)(?:\s+(?:AS\s+)?"
    r"(?!(?:WHERE|ON|SET|JOIN|LEFT|RIGHT|FULL|INNER|CROSS|NATURAL|USING|ORDER|GROUP|"
    r"HAVING|WINDOW|LIMIT|OFFSET|FETCH|FOR|UNION|EXCEPT|INTERSECT|RETURNING|VALUES|"
    r"DEFAULT|SELECT|AND|OR|AS)\b)([A-Za-z_]\w*))?",
    re.I,
)
_INSERT = re.compile(r"\bINSERT\s+INTO\s+$", re.I)
_OR = re.compile(r"\bOR\b", re.I)
_NOT_BEFORE = re.compile(r"\bNOT\s*$", re.I)
#: The clause words. The last one before a test says where the test stands.
_CLAUSE = re.compile(
    r"\b(SELECT|FROM|WHERE|ON|JOIN|USING|GROUP\s+BY|ORDER\s+BY|HAVING|LIMIT|OFFSET|"
    r"RETURNING|SET|VALUES|CASE|WHEN|THEN|ELSE|END|UNION|EXCEPT|INTERSECT|WINDOW)\b",
    re.I,
)
#: The two clauses where a test of the organization keeps rows out.
_FILTERS = {"WHERE", "ON"}
#: The left operand of ``x = column``, at the end of the text before ``=``.
_LEFT_OPERAND = re.compile(r"(?:[\w.:']+\s*(?:\(\))?|\(\))\s*$")


@dataclass(frozen=True)
class Statement:
    """One string of the source that names the table."""

    path: str
    line: int
    sql: str


def _flat(sql: str) -> str:
    """*sql* with no comment, and each run of white space as one space."""
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return " ".join(re.sub(r"--[^\n]*", " ", sql).split())


def _depth0(text: str) -> str:
    """*text* with the inside of each bracket left out. The brackets stay."""
    depth, kept = 0, []
    for ch in text:
        if ch == "(":
            if depth == 0:
                kept.append(ch)
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                kept.append(ch)
        elif depth == 0:
            kept.append(ch)
    return "".join(kept)


def _enclosing(sql: str, at: int) -> tuple[int, int]:
    """``(lo, hi)``: the inside of the nearest bracket round *at*, or the
    whole statement."""
    depth, lo = 0, 0
    for i in range(at - 1, -1, -1):
        if sql[i] == ")":
            depth += 1
        elif sql[i] == "(":
            if depth == 0:
                lo = i + 1
                break
            depth -= 1
    else:
        return 0, len(sql)
    depth = 0
    for i in range(at, len(sql)):
        if sql[i] == "(":
            depth += 1
        elif sql[i] == ")":
            if depth == 0:
                return lo, i
            depth -= 1
    return lo, len(sql)


def _filters(sql: str, start: int, *, reversed_form: bool) -> bool:
    """True when the test that starts at *start* keeps the rows of other
    organizations out of its query.

    The walk goes out one bracket at a time, up to the query of the test. At
    each level it refuses an ``OR``, and a ``NOT`` just before the test or
    its bracket. The last clause word before the test must be WHERE or ON.
    """
    at = start
    lo, hi = _enclosing(sql, at)
    while True:
        level = _depth0(sql[lo:hi])
        if _OR.search(level):
            return False
        before = _depth0(sql[lo:at])
        if reversed_form and at == start:
            before = _LEFT_OPERAND.sub("", before)
        if _NOT_BEFORE.search(before):
            return False
        clauses = _CLAUSE.findall(before)
        if clauses:
            return " ".join(clauses[-1].upper().split()) in _FILTERS
        if (lo, hi) == (0, len(sql)) or re.match(r"\s*(?:SELECT|WITH)\b", sql[lo:hi], re.I):
            return False  # a query with no clause word before the test
        at = lo - 1  # the bracket round this level
        lo, hi = _enclosing(sql, at)


def _tests_of_the_org(sql: str, alias: str) -> int:
    """How many tests of ``organization_id`` of the group *alias* in *sql*
    keep the rows of other organizations out."""
    # `SET organization_id = ...` writes the column and bounds no row.
    sql = re.sub(r"\bSET\b.*?(?=\bWHERE\b|\bFROM\b|$)", " ", sql, flags=re.I)
    if alias:
        column = rf"\b{alias}\.organization_id\b"
    else:
        column = r"(?<![\w.])(?:org_group\.)?organization_id\b"
    forward = re.compile(rf"{column}\s*=(?!\s*{column})", re.I)
    backward = re.compile(rf"(?<![<>!])=\s*{column}", re.I)
    same_before = re.compile(rf"{column}\s*$", re.I)
    found = [m.start() for m in forward.finditer(sql)
             if _filters(sql, m.start(), reversed_form=False)]
    found += [m.start() for m in backward.finditer(sql)
              if not same_before.search(sql[:m.start()])
              and _filters(sql, m.start(), reversed_form=True)]
    return len(found)


def names_the_org(sql: str) -> bool:
    """True when each use of ``org_group`` in *sql* is held to one organization."""
    sql = _flat(sql)
    wanted: dict[str, int] = {}
    for use in _TABLE.finditer(sql):
        if _INSERT.search(sql[:use.start()]):
            columns = re.match(r"\s*\(([^)]*)\)", sql[use.start() + len("org_group"):])
            if columns is None or not re.search(r"\borganization_id\b", columns.group(1), re.I):
                return False
            continue
        alias = use.group(1) or ""
        wanted[alias] = wanted.get(alias, 0) + 1
    return all(_tests_of_the_org(sql, alias) >= uses for alias, uses in wanted.items())


def _text(node: ast.AST) -> str | None:
    """The text of a string expression, or None. A value that is not a
    literal shows as ``{its source}``."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(
            str(part.value) if isinstance(part, ast.Constant)
            else "{" + ast.unparse(part.value) + "}"  # type: ignore[attr-defined]
            for part in node.values
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _text(node.left), _text(node.right)
        if left is None and right is None:
            return None
        return "".join(
            "{" + ast.unparse(side) + "}" if text is None else text
            for side, text in ((node.left, left), (node.right, right))
        )
    return None


def _strings(node: ast.AST) -> list[tuple[int, str]]:
    """Each whole string under *node*, and no docstring."""
    out: list[tuple[int, str]] = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant):
            continue  # a docstring, or a bare string that nothing reads
        text = _text(child)
        if text is None:
            out += _strings(child)
        else:
            out.append((child.lineno, text))  # type: ignore[attr-defined]
    return out


@functools.cache
def statements(root: Path = _ROOT) -> tuple[Statement, ...]:
    """Each string of the source trees that names the table."""
    found: list[Statement] = []
    for tree in _TREES:
        for path in sorted((root / tree).rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            if not re.search(r"\borg_group\b", source):
                continue
            found += [
                Statement(path.relative_to(root).as_posix(), line, text)
                for line, text in _strings(ast.parse(source))
                if re.search(r"\borg_group\b", text)
            ]
    return tuple(found)


def test_each_statement_on_org_group_names_the_organization() -> None:
    open_ones = [
        s for s in statements()
        if not names_the_org(s.sql) and (s.path, _flat(s.sql)) not in ALLOWED
    ]
    assert not open_ones, (
        "A statement on org_group must test organization_id of the group in a "
        "WHERE or an ON, with no OR beside it and no NOT before it. A role that "
        "bypasses row level security sees every company. These do not:\n"
        + "\n".join(f"  {s.path}:{s.line}  {_flat(s.sql)}" for s in open_ones)
    )


def test_each_exemption_still_matches_a_statement() -> None:
    """An exemption of a statement that is gone, or that now names the
    organization, is a hole that waits for the next author."""
    live = {(s.path, _flat(s.sql)) for s in statements() if not names_the_org(s.sql)}
    assert not (set(ALLOWED) - live)
    assert all(reason.strip() for reason in ALLOWED.values())


def test_the_scan_finds_the_statements() -> None:
    """A scan that finds nothing passes each test above."""
    found = statements()
    assert len(found) >= 20, [f"{s.path}:{s.line}" for s in found]
    per_file = [s.path for s in found]
    assert per_file.count(_ROOM_ROUTES) >= 2
    # One f-string and one plain literal, so both forms are read.
    assert "apps/services/gateway/gateway/team_channels/policy.py" in per_file
    assert "packages/acb_auth/acb_auth/access.py" in per_file


@pytest.mark.parametrize("sql", [
    "SELECT slug FROM org_group WHERE organization_id = CAST(:org AS uuid)",
    "SELECT 1 FROM org_group WHERE organization_id = {_BOUND_ORG} AND slug = :slug",
    "SELECT g.slug FROM org_group AS g WHERE :org = g.organization_id",
    "SELECT g.slug FROM org_group g JOIN app_user u ON true "
    "WHERE g.organization_id = u.organization_id",
    "SELECT g.slug FROM org_group g WHERE g.organization_id = :org "
    "AND (g.slug LIKE :q OR g.display_name LIKE :q)",
    "SELECT 1 FROM p LEFT JOIN org_group g ON g.slug = p.s AND g.organization_id = :org "
    "WHERE p.id = :id",
    "INSERT INTO org_group (organization_id, slug) VALUES (:org, :slug)",
    "SELECT 1 FROM org_group_member WHERE group_id = :gid",
    # Task 6061b: a bracket with no OR, a subquery beside an OR of its outer
    # query, a call round the value, and the two writes of the admin route.
    "SELECT g.slug FROM org_group g WHERE (g.organization_id = :org AND g.slug = :s)",
    "SELECT 1 FROM t WHERE t.x IN (SELECT g.id FROM org_group g "
    "WHERE g.organization_id = CAST(:org AS uuid)) OR t.y",
    "SELECT g.slug FROM org_group g WHERE CAST(:org AS uuid) = g.organization_id",
    "UPDATE org_group SET display_name = :n "
    "WHERE id = CAST(:gid AS uuid) AND organization_id = CAST(:org AS uuid)",
    "DELETE FROM org_group WHERE id = CAST(:gid AS uuid) AND organization_id = CAST(:org AS uuid)",
    "SELECT 'group:' || g.slug FROM org_group g JOIN org_group_member m ON m.group_id = g.id "
    "JOIN app_user au ON au.id = m.user_id WHERE lower(au.email) = :email "
    "AND au.status = 'active' AND g.organization_id = au.organization_id",
])
def test_a_statement_that_names_the_organization_passes(sql: str) -> None:
    assert names_the_org(sql)


@pytest.mark.parametrize("sql", [
    # The two statements of the defect.
    "SELECT g.slug, g.display_name FROM org_group g "
    "WHERE lower(g.slug) LIKE :q OR lower(g.display_name) LIKE :q ORDER BY g.display_name",
    "SELECT p.subject FROM chat_session_participant p "
    "LEFT JOIN org_group g ON ('group:' || g.slug) = p.subject WHERE p.session_id = :sid",
    # The half fix: the OR opens the read again.
    "SELECT g.slug FROM org_group g WHERE g.organization_id = :org "
    "AND g.slug LIKE :q OR g.display_name LIKE :q",
    # The organization of another table, a column that is only selected, and a comment.
    "SELECT g.slug FROM org_group g JOIN app_user u ON true WHERE u.organization_id = :org",
    "SELECT organization_id, slug FROM org_group",
    "SELECT slug FROM org_group -- WHERE organization_id = :org",
    # A test that keeps the other companies.
    "SELECT g.slug FROM org_group g WHERE g.organization_id <> :org",
    "SELECT g.slug FROM org_group g WHERE :org != g.organization_id",
    # One of two reads, a write of the column, an insert with no organization.
    "SELECT a.slug FROM org_group a, org_group b WHERE a.organization_id = :org",
    "SELECT g.slug FROM org_group g WHERE g.organization_id = :org "
    "UNION SELECT g.slug FROM org_group g",
    "UPDATE org_group SET organization_id = :org WHERE id = :gid",
    "DELETE FROM org_group WHERE id = :gid",
    "INSERT INTO org_group (slug) VALUES (:slug)",
    # A table name that a caller puts into a statement.
    "org_group",
    # Task 6061b, shape 1: an OR outside the bracket round the test.
    "SELECT g.slug FROM org_group g WHERE (g.organization_id = :org) OR true",
    "SELECT g.slug FROM org_group g WHERE (g.organization_id = :org AND g.slug = :s) "
    "OR g.slug = :t",
    "SELECT g.slug FROM org_group g WHERE ((g.organization_id = :org)) OR g.slug = :t",
    # Shape 2: a NOT before the test, or before a bracket round it.
    "SELECT g.slug FROM org_group g WHERE NOT g.organization_id = :org",
    "SELECT g.slug FROM org_group g WHERE NOT (g.organization_id = :org)",
    "SELECT g.slug FROM org_group g WHERE NOT (g.slug = :s AND g.organization_id = :org)",
    "SELECT g.slug FROM org_group g WHERE NOT :org = g.organization_id",
    # Shape 3: a test that is not in a WHERE or an ON keeps no row out.
    "SELECT g.organization_id = :org AS mine, g.slug FROM org_group g",
    "SELECT g.slug FROM org_group g ORDER BY g.organization_id = :org DESC",
    "SELECT CASE WHEN g.organization_id = :org THEN g.slug END FROM org_group g",
    "SELECT g.slug FROM org_group g WHERE CASE WHEN g.organization_id = :org "
    "THEN true ELSE true END",
    # Shape 4: the column against itself is true for each row.
    "SELECT g.slug FROM org_group g WHERE g.organization_id = g.organization_id",
    "SELECT slug FROM org_group WHERE organization_id = organization_id",
    "SELECT slug FROM org_group WHERE org_group.organization_id = organization_id",
])
def test_a_statement_that_names_no_organization_fails(sql: str) -> None:
    assert not names_the_org(sql)


def test_the_scan_reads_each_form_of_a_string(tmp_path: Path) -> None:
    """Joined literals, an f-string and ``+`` are each one statement. A
    docstring is none."""
    (tmp_path / "packages").mkdir()
    code = tmp_path / "apps" / "x.py"
    code.parent.mkdir()
    code.write_text(
        '"""Prose: FROM org_group."""\n'
        'A = ("SELECT 1 FROM org_group "\n     "WHERE organization_id = :org")\n'
        'B = f"SELECT 1 FROM org_group WHERE organization_id = {ORG}"\n'
        'C = "SELECT 1 FROM org_group " + WHERE + " AND organization_id = :org"\n'
        "def f():\n"
        '    """Prose: FROM org_group."""\n'
        '    return run(text(f"SELECT {COLS} FROM org_group g"))\n',
        encoding="utf-8",
    )
    found = statements(tmp_path)
    assert [s.line for s in found] == [2, 4, 5, 8]
    assert [names_the_org(s.sql) for s in found] == [True, True, True, False]
