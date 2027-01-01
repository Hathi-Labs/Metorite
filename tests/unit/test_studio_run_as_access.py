"""SHARE-4 — each writer that can end the access of a member ends the run-as
consent too (the fence of R7).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-4.md`` (task 6555). Code:
``gateway/routes/admin/_run_as.py``. The R8 half is
``test_studio_run_as_access_r8.py``.

The scan reads the syntax tree of the gateway and of each package. A function
that writes a status, a role, an override or a group membership must call
``end_lost_run_as`` before its first write and after its last one, or
:data:`EXEMPT` must name it with a reason. A new writer is in neither place, so
it fails here. A key holds the whole path, and a module constant is a writer of
its own.

SHARE-1d adds a second list. A writer that REMOVES a member or a group must also
take it out of each app role map, through one of :data:`DROPS`. A suspend, a
role edit and a group change must not. ``end_removed_member`` ends the consents
too, so it counts as the call before the first write.
"""

from __future__ import annotations

import ast
import re
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TREES = (ROOT / "apps" / "services" / "gateway" / "gateway", ROOT / "packages")
CALL = "end_lost_run_as"
DROPS = ("drop_app_roles", "end_removed_member", "purge_package_run_as")

_TABLES = ("user_role", "user_permission_override", "org_role_permission",
           "org_group_member", "org_role", "org_group")
_NAME = r"(?:ONLY\s+)?(?:\"?public\"?\.)?\"?"
#: A statement that can take access away, or give it.
_WRITES = re.compile(
    rf"(?:UPDATE|DELETE\s+FROM|INSERT\s+INTO|TRUNCATE(?:\s+TABLE)?)\s+{_NAME}(?:{'|'.join(_TABLES)})\b"
    rf"|UPDATE\s+{_NAME}app_user\b(?:(?!\bWHERE\b).)*?\bstatus\"?\s*="
    rf"|INSERT\s+INTO\s+{_NAME}app_user\b.*?\bDO\s+UPDATE\b.*?\bstatus\"?\s*="
    rf"|DELETE\s+FROM\s+{_NAME}app_user\b", re.I)
#: SHARE-1d. A statement that can remove a member or a group. A bind or a CASE
#: can hold ``removed``. A literal of another status cannot.
_REMOVES = re.compile(
    rf"UPDATE\s+{_NAME}app_user\b(?:(?!\bWHERE\b).)*?\bstatus\"?\s*="
    rf"(?!\s*'(?:active|invited|suspended)')"
    rf"|DELETE\s+FROM\s+{_NAME}(?:app_user|org_group)\b", re.I)
#: A write whose table is a value. The scan cannot read the table.
_DYNAMIC = re.compile(r"(?:UPDATE|DELETE\s+FROM|INSERT\s+INTO)\s+(?:ONLY\s+)?\{\}", re.I)

GW = "apps/services/gateway/gateway/"
ACCESS = "packages/acb_auth/acb_auth/access.py"
#: ``<path>::<function or constant>`` -> why this writer ends no access, or who
#: ends the consent for it.
EXEMPT = {
    GW + "routes/admin/_common.py::set_roles":
        "each caller calls it, see test_each_caller_of_set_roles",
    GW + "routes/admin/groups.py::create_group": "a new group has no member",
    GW + "routes/admin/groups.py::update_group": "it never writes the slug of a group",
    GW + "routes/admin/groups.py::delete_group": "it refuses a group that has a member",
    GW + "routes/admin/roles.py::create_role": "a new role has no holder",
    GW + "routes/admin/roles.py::delete_role": "it refuses a role that a member holds",
    GW + "routes/admin/_common.py::_PROVISION_MEMBER_SQL":
        "provision_member runs it between the two calls",
    ACCESS + "::_BOOTSTRAP_OWNER_SQL": "the first owner of the box: it only gives access",
    ACCESS + "::_PROMOTE_APP_USER_SQL": "invited to active only, and an invitation ended "
        "the consent before",
}
#: The one caller of ``set_roles`` that needs no call.
SET_ROLES_EXEMPT = {
    GW + "routes/operator.py::make_organization_owner":
        "it adds owner to the roles of before, and takes nothing away",
}
#: Where the table of a write is a value, in the files that own access.
DYNAMIC_EXEMPT = {
    GW + "routes/admin/members.py::delete_sql":
        "the purge: purge_package_run_as clears the name and the consent first",
    ACCESS + "::_BRIDGE_RBAC_SQL": "it writes the identity shadow column only",
}


def _text(node: ast.AST) -> str | None:
    """The text of a string, with ``{}`` for each value of an f-string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return " ".join(node.value.split())
    if isinstance(node, ast.JoinedStr):
        return " ".join("".join(
            str(v.value) if isinstance(v, ast.Constant) else "{}" for v in node.values).split())
    return None


def _called(node: ast.AST) -> str:
    if not isinstance(node, ast.Call):
        return ""
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def _docstrings(module: ast.AST) -> set[int]:
    """The ids of the strings that are statements: no code reads them."""
    return {id(n.value) for n in ast.walk(module) if isinstance(n, ast.Expr)}


class _Scan:
    """The writers of one source. *writes* and *calls* hold line numbers."""

    def __init__(self, path: str, source: str) -> None:
        self.writes: dict[str, list[int]] = {}
        self.dynamic: set[str] = set()
        self.calls: dict[str, list[int]] = {}
        self.removes: set[str] = set()
        self.drops: set[str] = set()
        self.set_roles: dict[str, list[int]] = {}
        module = ast.parse(source)
        skip = _docstrings(module)

        def visit(node: ast.AST, owner: str) -> None:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                owner = f"{path}::{node.name}"
            elif owner == "" and isinstance(node, ast.Assign | ast.AnnAssign):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                owner = f"{path}::{getattr(target, 'id', '<module>')}"
            said = None if id(node) in skip else _text(node)
            key = owner or f"{path}::<module>"
            if said is not None:
                if _WRITES.search(said):
                    self.writes.setdefault(key, []).append(node.lineno)
                if _REMOVES.search(said):
                    self.removes.add(key)
                if _DYNAMIC.search(said):
                    self.dynamic.add(key)
                if isinstance(node, ast.JoinedStr):
                    return
            name = _called(node)
            if key.endswith(f"::{name}"):
                name = ""  # the helper that calls the store function of its name
            if name in (CALL, "end_removed_member"):
                self.calls.setdefault(key, []).append(node.lineno)
            if name in DROPS:
                self.drops.add(key)
            if name == "set_roles":
                self.set_roles.setdefault(key, []).append(node.lineno)
            for child in ast.iter_child_nodes(node):
                visit(child, owner)

        visit(module, "")

    def holds(self, key: str, lines: list[int]) -> bool:
        """True when a call comes before the first and after the last line."""
        calls = self.calls.get(key, [])
        return bool(calls) and min(calls) < min(lines) and max(calls) > max(lines)

    def missing(self) -> list[str]:
        return sorted(
            [k for k, at in self.writes.items() if k not in EXEMPT and not self.holds(k, at)]
            + [k for k, at in self.set_roles.items()
               if k not in SET_ROLES_EXEMPT and not self.holds(k, at)])


@lru_cache(maxsize=1)
def _scans() -> dict[str, _Scan]:
    found = {}
    for tree in TREES:
        for path in sorted(tree.rglob("*.py")):
            if "tests" in path.parts:
                continue
            source = path.read_text(encoding="utf-8-sig")
            if not any(w in source for w in (*_TABLES, "app_user", "set_roles", "delete_sql")):
                continue
            name = path.relative_to(ROOT).as_posix()
            found[name] = _Scan(name, source)
    return found


def test_each_writer_of_access_ends_the_run_as_consent():
    missing = sorted(k for s in _scans().values() for k in s.missing())
    assert not missing, (
        f"{missing} write the access of a member without _run_as.{CALL} before the first "
        "write and after the last one, in the same transaction. Add the two calls, or an "
        "EXEMPT reason.")


def test_the_scan_finds_the_writers_that_call_it():
    """A scan that finds nothing passes, so name what it must find."""
    held = {k.removeprefix(GW + "routes/admin/") for s in _scans().values() for k in s.calls}
    assert held == {
        "members.py::update_member", "members.py::remove_member_rows",
        "members.py::set_member_roles", "members.py::set_member_overrides",
        "members.py::_end_own_rights", "members.py::_return_as_member",
        "groups.py::add_group_member", "groups.py::remove_group_member",
        "roles.py::update_role", "_common.py::provision_member",
        # A take-back asks for the lock here, before it reads the member row. The
        # write itself is in ``remove_member_rows`` (SGN-4c).
        GW + "routes/signin_join.py::_take_back"}


def test_each_writer_of_a_removal_drops_the_app_roles():
    """SHARE-1d. Drop one call, or add a writer of ``removed`` with none, and
    this test names it. The purge deletes through a value, so it is a name."""
    removes = {k for s in _scans().values() for k in s.removes}
    drops = {k for s in _scans().values() for k in s.drops}
    admin = GW + "routes/admin/"
    assert removes == {admin + "members.py::update_member",
                       admin + "members.py::remove_member_rows",
                       admin + "groups.py::delete_group"}
    # The unshare removes a person from one install (``package_host/promotion.py``).
    assert drops == removes | {admin + "members.py::purge_member_rows",
                               GW + "package_host/promotion.py::unshare_person"}, (
        f"each writer that removes a member, a group or a share calls one of {DROPS}, and no other")


def test_a_save_of_a_map_checks_the_people_after_the_org_lock():
    source = (ROOT / GW / "package_host/store.py").read_text(encoding="utf-8")
    calls = {getattr(n, "name", ""): {_called(c): c.lineno for c in ast.walk(n) if _called(c)}
             for n in ast.parse(source).body}
    # SHARE-1c-3a: the refusals of a save stand in one function, for the check too.
    assert calls["set_role_map"]["_lock_org"] < calls["set_role_map"]["_passed_map"]
    assert "_check_map_people" in calls["_passed_map"]
    # A role that bypasses RLS reads every org, so the statement names the org.
    from gateway.package_host import store

    assert store._BOUND_ORG in store._MEMBERS_SQL and store._BOUND_ORG in store._TAKE_OUT_SQL


@pytest.mark.parametrize("statement", [
    "UPDATE app_user SET status = 'removed' WHERE id = :u",
    "UPDATE public.app_user SET updated_at = now(), status = :status WHERE id = :u",
    "DELETE FROM app_user WHERE id = :u",
    "DELETE FROM org_group WHERE id = :g",
])
def test_a_new_writer_of_a_removal_is_seen(statement: str):
    source = f"async def leave(db):\n    await db.execute({statement!r})\n"
    assert _Scan(GW + "routes/x.py", source).removes


def test_a_suspend_and_a_group_leave_are_no_removal():
    for statement in ("UPDATE app_user SET status = 'suspended' WHERE id = :u",
                      "UPDATE app_user SET name = :n WHERE status = 'removed'",
                      "DELETE FROM org_group_member WHERE user_id = :u"):
        source = f"async def leave(db):\n    await db.execute({statement!r})\n"
        assert not _Scan(GW + "routes/x.py", source).removes


def test_each_exemption_still_names_a_writer():
    scans = _scans().values()
    assert set(EXEMPT) <= {k for s in scans for k in s.writes}
    assert set(SET_ROLES_EXEMPT) <= {k for s in scans for k in s.set_roles}


def test_no_other_admin_write_hides_its_table():
    """The scan cannot read a table that is a value. The purge is the one such
    write in the files that own access."""
    found = {k for name, s in _scans().items() for k in s.dynamic
             if name.startswith((GW + "routes/admin/", GW + "routes/operator.py",
                                 "packages/acb_auth/"))}
    assert found == set(DYNAMIC_EXEMPT)


@pytest.mark.parametrize("statement", [
    "UPDATE app_user SET updated_at = now(), status = 'suspended' WHERE id = :u",
    "UPDATE app_user AS u SET status = 'suspended'",
    "UPDATE public.app_user SET status = 'suspended'",
    "DELETE FROM public.user_role WHERE user_id = :u",
    "DELETE FROM org_group_member WHERE user_id = :u",
    "TRUNCATE user_permission_override",
])
@pytest.mark.parametrize("shape", [
    "async def leave(db):\n    await db.execute({s!r})\n",
    "_SQL = {s!r}\n",
    "async def leave(db):\n    # end_lost_run_as(db) runs elsewhere\n    await db.execute({s!r})\n",
    "async def leave(db):\n    await db.execute({s!r})\n    await _run_as.end_lost_run_as(db)\n",
])
def test_a_new_writer_fails_the_fence(statement: str, shape: str):
    """The shapes that the first version of this fence let through. The last
    shape has the call after the write only."""
    for path in (GW + "routes/crm/access.py", GW + "routes/operator.py"):
        assert _Scan(path, shape.format(s=statement)).missing()


def test_a_new_caller_of_set_roles_fails_the_fence():
    source = "async def demote(db):\n    await set_roles(db, 'u', [], 'op')\n"
    assert _Scan(GW + "routes/operator.py", source).missing()


def test_a_read_and_a_name_change_pass_the_fence():
    source = ("async def look(db):\n    await db.execute(\"SELECT status FROM app_user\")\n"
              "    await db.execute(\"UPDATE app_user SET name = :n WHERE status = 'active'\")\n")
    assert not _Scan(GW + "routes/x.py", source).missing()
