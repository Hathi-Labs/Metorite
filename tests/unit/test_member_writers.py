"""SGN-4c (task 6946): each writer of a member has a name and a reason here.

Spec: ``project-docs/specs/signin_and_joining.md`` §1 (non-goal 7: "no second
member writer") and §4.4. A member is a row of ``app_user`` on the tenant plane
and a row of ``org_membership`` on both planes. A join by domain adds one CALLER
of ``provision_member``, and no writer.

This is a source check with no database. It reads the SQL of each string of the
Python code, each ``.sql`` file and each shell script. It cannot see a table name
that code builds at run time, such as the DELETE of the purge list in
``members.py``.

⚠️ A new entry here is a decision, not a repair. A new way to become a member
must meet the seat gate (§4.5), and an admin, an owner rule or an operator must
stand behind it. Fence for R7.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TREES = ("apps", "packages", "scripts", "skills", "infra", "deploy")
SKIP = {"node_modules", ".venv", "__pycache__", "generated", "tests"}

_WRITE = re.compile(
    r'\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|MERGE\s+INTO|COPY)\s+(?:ONLY\s+)?(?:"?public"?\.)?'
    r'"?(app_user|org_membership)\b', re.I)

GATEWAY = "apps/services/gateway/gateway/routes/"
CONSOLE = "apps/services/customer_console/customer_console/"
MIGRATIONS = "infra/postgres/"

#: Who calls ``provision_member``, the one tenant writer of a person who joins.
CALLERS = {
    GATEWAY + "admin/members.py": "an admin invites",
    GATEWAY + "admin/access_requests.py": "an admin approves a request",
    GATEWAY + "operator.py": "an operator adds a member (SGN-9 stops it)",
    GATEWAY + "signin_join.py": "a person joins by a domain that the owner opened (SGN-4c)",
}

#: ``file -> {"VERB table": how many statements}``. INSERT makes a member, and
#: UPDATE or DELETE changes one. A second statement in a known file is a new
#: writer too, so the number is part of the entry.
WRITERS: dict[str, dict[str, int]] = {
    # The tenant plane. `_common.py` holds the upsert of an invite and the
    # INSERT of a join, and `provision_member` runs both.
    GATEWAY + "admin/_common.py": {"INSERT app_user": 2},
    # The status, the name, the removal and the legacy role.
    GATEWAY + "admin/members.py": {"UPDATE app_user": 4},
    # The stamp of the last visit. It never writes a status.
    GATEWAY + "admin/me.py": {"UPDATE app_user": 1},
    # The stamp of an invite to link WhatsApp (WN-6): when, and by which admin. It changes
    # active members only, and it writes no status, no role and no seat. The second one
    # (task 7484) clears the address of a purged admin from those stamps, and no more.
    GATEWAY + "whatsapp_channel/team.py": {"UPDATE app_user": 2},
    # The first owner of a box, the promotion at a sign-in (D50.3), and the
    # identity mirror with its status, its touch and its purge.
    "packages/acb_auth/acb_auth/access.py": {
        "INSERT app_user": 1, "UPDATE app_user": 1,
        "INSERT org_membership": 1, "UPDATE org_membership": 2, "DELETE org_membership": 1},
    # The cache stamp of a Console answer: forget, and touch.
    "packages/acb_auth/acb_auth/console_resolve.py": {"UPDATE org_membership": 2},
    # The Console plane: the founder, the invite and the join, then the status
    # and the role. The fifth UPDATE lowers a removed person to `member`, just
    # before an admin invites that person again (task 7134).
    CONSOLE + "main.py": {"INSERT org_membership": 1},
    CONSOLE + "store.py": {"INSERT org_membership": 1, "UPDATE org_membership": 5},
    "scripts/aroh_console_ai_arm.py": {"INSERT org_membership": 1, "DELETE org_membership": 1},
    # The founder of a new company, in three versions of one SQL function.
    MIGRATIONS + "179_org_provisioning.sql": {"INSERT app_user": 1},
    MIGRATIONS + "180_org_provisioning_create_only_guard.sql": {"INSERT app_user": 1},
    MIGRATIONS + "201_provision_org_owner_tenancy.sql": {"INSERT app_user": 1},
    # One-time copies of rows that existed.
    MIGRATIONS + "130_org_access_control.sql": {"UPDATE app_user": 1},
    MIGRATIONS + "159_control_plane.sql": {"INSERT org_membership": 1},
    MIGRATIONS + "182_identity_membership_catchup.sql": {"INSERT org_membership": 1},
    MIGRATIONS + "183_org_membership_status_reconcile.sql": {"UPDATE org_membership": 1},
    # Seeds of a local or a demo database.
    "scripts/demo_seed/aroh_mfg/run.py": {
        "INSERT app_user": 1, "INSERT org_membership": 2, "UPDATE app_user": 2},
    "scripts/demo_seed/seed_demo.py": {
        "INSERT app_user": 2, "INSERT org_membership": 2, "UPDATE app_user": 2},
    "scripts/seed_projects_local.sql": {
        "INSERT app_user": 1, "INSERT org_membership": 1, "DELETE app_user": 1},
}


def _strings(node: ast.AST) -> Iterator[str]:
    """Each string of the code, with its parts joined. A docstring is no code."""

    def flat(part: ast.AST) -> str | None:
        if isinstance(part, ast.Constant):
            return part.value if isinstance(part.value, str) else None
        if isinstance(part, ast.JoinedStr):
            return "".join(flat(v) or " ? " for v in part.values)
        if isinstance(part, ast.BinOp) and isinstance(part.op, ast.Add):
            left, right = flat(part.left), flat(part.right)
            return None if left is None and right is None else (left or " ? ") + (right or " ? ")
        return None

    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant):
            continue
        found = flat(child)
        if found is None:
            yield from _strings(child)
        else:
            yield found


def _writes(*bodies: str) -> dict[str, int]:
    return dict(Counter(
        f"{verb.split()[0].upper()} {table.lower()}"
        for body in bodies for verb, table in _WRITE.findall(body)))


def _files(root: Path) -> Iterator[Path]:
    for top in TREES:
        for path in (root / top).rglob("*"):
            if path.suffix in (".py", ".sql", ".sh") and not SKIP.intersection(
                    path.relative_to(root).parts):
                yield path


def _uncommented(body: str, suffix: str) -> str:
    mark = "--" if suffix == ".sql" else "#"
    return "\n".join(line.split(mark, 1)[0] for line in body.splitlines())


def scan(root: Path) -> tuple[dict[str, dict[str, int]], set[str]]:
    """``(the writers, the callers of provision_member)`` of a tree."""
    writers: dict[str, dict[str, int]] = {}
    callers: set[str] = set()
    for path in _files(root):
        body = path.read_text(encoding="utf-8-sig", errors="ignore")
        if not re.search(r"app_user|org_membership|provision_member", body):
            continue
        name = path.relative_to(root).as_posix()
        if path.suffix == ".py":
            tree = ast.parse(body)
            found = _writes(*_strings(tree))
            # A call, a reference such as ``partial(provision_member, ...)``, and an
            # import under another name each count.
            if any("provision_member" in (getattr(n, "id", ""), getattr(n, "attr", ""),
                                          getattr(n, "name", "") if isinstance(n, ast.alias) else "")
                   for n in ast.walk(tree)):
                callers.add(name)
        else:
            found = _writes(_uncommented(body, path.suffix))
        if found:
            writers[name] = found
    return writers, callers


def test_each_writer_of_a_member_is_named() -> None:
    writers, callers = scan(ROOT)
    assert writers == WRITERS
    assert callers == set(CALLERS)


@pytest.mark.parametrize(("name", "body"), [
    ("apps/x/new.py", 'SQL = "INSERT INTO app_user (email) VALUES (:e)"'),
    ("packages/x/new.py", 'SQL = ("insert into "\n       "org_membership (user_id) VALUES (1)")'),
    ("packages/x/new.py", 'SQL = "UPDATE " + "app_user SET status = \'active\'"'),
    ("scripts/new.py", 'SQL = f"UPDATE public.app_user SET status = \'{word}\'"'),
    ("skills/x/new.py", 'SQL = """\n  DELETE FROM ONLY org_membership"""'),
    ("infra/postgres/999_new.sql", 'INSERT INTO\n  public."app_user" (email) VALUES (1);'),
    ("deploy/new.sh", 'psql -c "UPDATE app_user SET status = 1"'),
])
def test_a_planted_writer_is_found(tmp_path: Path, name: str, body: str) -> None:
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    path.write_text(body, encoding="utf-8")
    assert list(scan(tmp_path)[0]) == [name]


@pytest.mark.parametrize("body", [
    "await provision_member(db, org)", "partial(provision_member, db)", "_common.provision_member(db)",
    "from gateway.routes.admin._common import provision_member as make"])
def test_a_planted_caller_is_found(tmp_path: Path, body: str) -> None:
    path = tmp_path / "apps/x/new.py"
    path.parent.mkdir(parents=True)
    path.write_text(f"async def f():\n    {body}\n", encoding="utf-8")
    assert scan(tmp_path)[1] == {"apps/x/new.py"}


def test_a_second_statement_in_a_known_file_is_found(tmp_path: Path) -> None:
    path = tmp_path / GATEWAY / "admin/_common.py"
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(f'S{i} = "INSERT INTO app_user VALUES ({i})"' for i in range(3)),
                    encoding="utf-8")
    assert scan(tmp_path)[0] != {GATEWAY + "admin/_common.py": WRITERS[GATEWAY + "admin/_common.py"]}


def test_a_comment_and_a_docstring_are_no_writer(tmp_path: Path) -> None:
    for name, body in {"apps/a.py": '"""INSERT INTO app_user."""\n# UPDATE app_user\n',
                       "infra/a.sql": "-- UPDATE app_user SET x\n",
                       "deploy/a.sh": "# UPDATE app_user\n"}.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(body, encoding="utf-8")
    assert scan(tmp_path) == ({}, set())
