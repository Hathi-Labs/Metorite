"""Each SQL statement on ``org_group`` names the organization (task 6042).

``org_group`` holds no row level security: it is on the ``EXEMPT`` list of
``scripts/gen_tenant_migration.py``. A slug is unique only inside one
organization. So a statement that names no organization reads the groups of
every company. Two did. The share picker (``GET /chat/directory``) showed each
member the group names of every company, and the room page took the group name
of another company for a participant ``group:<slug>``.

The rule, for each string in ``apps/`` and ``packages/`` that names the table:

* a read, an update or a delete compares ``organization_id`` of the GROUP. The
  ``organization_id`` of another table in the statement does not count;
* no ``OR`` stands beside that test at the same bracket level, because ``org
  AND a OR b`` reads every company through ``b``;
* an insert writes ``organization_id``.

A statement that is safe for another reason goes in :data:`ALLOWED`, with the
reason. The key is the statement itself, so a change of the statement asks for
the reason again.

The fence reads the source and needs no database. Its R8 half is
``test_rooms_group_names_r8.py``.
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

#: (file, statement) to the reason it may name no organization.
ALLOWED: dict[tuple[str, str], str] = {
    (_PROJECTS_CORE,
     "SELECT 'group:' || g.slug AS subject FROM org_group g "
     "JOIN org_group_member m ON m.group_id = g.id "
     "JOIN app_user au ON au.id = m.user_id "
     "WHERE lower(au.email) = :email AND au.status = 'active'"):
        "The groups of ONE member. It reaches a group only through a row of "
        "org_group_member, which has FORCE row level security, as app_user has.",
    (_ADMIN_GROUPS,
     "UPDATE org_group SET display_name = COALESCE(:name, display_name), "
     "description = COALESCE(:desc, description), updated_at = now() "
     "WHERE id = CAST(:gid AS uuid)"):
        "update_group takes the id from _get_group(db, org_id, slug) in the same "
        "transaction, and that read names the organization.",
    (_ADMIN_GROUPS, "DELETE FROM org_group WHERE id = CAST(:gid AS uuid)"):
        "delete_group takes the id from _get_group(db, org_id, slug) in the same "
        "transaction, and that read names the organization.",
}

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


def _level(sql: str, at: int) -> str:
    """The text at the bracket level of *at*, with each deeper bracket left out."""
    def walk(text: str, opens: str, closes: str) -> str:
        depth, kept = 0, []
        for ch in text:
            if ch == opens:
                depth += 1
            elif ch == closes:
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0:
                kept.append(ch)
        return "".join(kept)

    before = walk(sql[:at][::-1], ")", "(")[::-1]
    return before + walk(sql[at:], "(", ")")


def _tests_of_the_org(sql: str, alias: str) -> int:
    """How many tests of ``organization_id`` of the group *alias* stand in *sql*."""
    # `SET organization_id = ...` writes the column and bounds no row.
    sql = re.sub(r"\bSET\b.*?(?=\bWHERE\b|\bFROM\b|$)", " ", sql, flags=re.I)
    if alias:
        column = rf"\b{alias}\.organization_id\b"
        test = rf"{column}\s*=|(?<![<>!])=\s*{column}"
    else:
        test = (r"(?<![\w.])(?:org_group\.)?organization_id\s*="
                r"|(?<![<>!])=\s*org_group\.organization_id\b")
    return sum(
        1 for m in re.finditer(test, sql, re.I) if not _OR.search(_level(sql, m.start()))
    )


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
        "org_group has no row level security, so a statement on it must test "
        "organization_id of the group, with no OR beside the test. These do not:\n"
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
    assert per_file.count(_ROOM_ROUTES) == 2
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
