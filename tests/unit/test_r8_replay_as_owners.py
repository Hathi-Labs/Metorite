"""AROH-1i 2c-e (task 5226): a replay of migration text runs each function
statement as the owner of that function.

Migration 550 gives the cross-tenant lookups to ``acb_definer``. Cloud SQL's
``postgres`` holds that role WITH INHERIT FALSE, SET TRUE, so it is not their
owner, and PG16 refuses an old ``CREATE OR REPLACE FUNCTION`` on them: "must
be owner of function". CI runs as a superuser and never sees it. The seam is
``tests.unit.r8_roles.replay_as_owners``.

Two parts, both hermetic (no database):

* The rewriter: ``as_owners`` puts ``SET ROLE <owner>`` and ``RESET ROLE``
  round each function statement whose owner the login does not inherit, and
  returns the text unchanged when it inherits every owner (a superuser).
* The fence (R7): a test file that replays a file of a lookup of 550 runs the
  text through ``replay_as_owners``. A call of ``execute``,
  ``exec_driver_sql`` or ``_exec_file`` on migration text in such a file
  fails here. A file replays a lookup file when it calls
  ``definer_mig.reapply`` (the replay puts an old guard back, so 550 must run
  again), or imports a migration finder from a file that does.

Mutation (run 2026-12-05): put back ``cur.execute(body)`` in the ``world``
fixture of ``test_failure_store_r8.py``, and
``test_each_replay_of_a_lookup_file_goes_through_the_owner`` fails.
"""
from __future__ import annotations

import ast
import functools
import re
from pathlib import Path
from typing import Any

import pytest

from tests.unit.r8_roles import as_owners, split_statements

_HERE = Path(__file__).resolve().parent
_SELF = Path(__file__).name

#: The calls that run SQL text as the login.
_RUNNERS = frozenset({"execute", "exec_driver_sql", "_exec_file"})
#: A callee whose name says that it gives migration text or a migration path.
_FINDER = re.compile(r"migration", re.IGNORECASE)
#: Finders of 550 and the later lookup files. Those files run their own
#: ``SET ROLE acb_definer``, so they need no owner switch.
_OWN_ROLE_FINDER = re.compile(r"definer|later_migrations", re.IGNORECASE)

#: Files that replay a lookup file as the login and are not yet on the seam.
#: Each one fails on a login that does not inherit acb_definer. Do not add a
#: file here. The list only gets shorter.
_NOT_YET: dict[str, str] = {
    "test_tool_failure_tasks_r8.py":
        "replays the failure_org_band file through the finder of "
        "test_failure_store_r8.py. Not in the task 5226 census, so it needs its "
        "own proof on aroh-sql-test",
    "test_notes_live_wanted_r8.py":
        "replays the notes_meeting_org file. Not in the task 5226 census, so it "
        "needs its own proof on aroh-sql-test",
    "test_wac_bot_link_r8.py":
        "replays a WhatsApp link file. Not in the task 5226 census, so it needs "
        "its own proof on aroh-sql-test",
    "test_whatsapp_webhook_under_rls.py":
        "replays the wa_account_for_phone_number_id file. Not in the task 5226 "
        "census, so it needs its own proof on aroh-sql-test",
}


# ── The rewriter ─────────────────────────────────────────────────────────────


class _Rows:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def all(self) -> list[tuple[Any, ...]]:
        return self._rows


class _Conn:
    """The owner query of ``as_owners`` answers from a fixed table:
    ``(schema, name, owner, owner may CREATE, login may SET ROLE)`` for each
    function whose owner the login does not inherit."""

    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows = rows
        self.asked: list[list[str]] = []

    def execute(self, _sql: Any, params: dict[str, Any]) -> _Rows:
        self.asked.append(params["names"])
        return _Rows([r for r in self.rows if r[1] in params["names"]])


_FILE = """\
-- a CREATE OR REPLACE FUNCTION in a comment; is not a statement
BEGIN;
CREATE TABLE IF NOT EXISTS t (id int);
CREATE OR REPLACE FUNCTION public.look(p text) RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $fn$
BEGIN
    RETURN 1; -- a ; in the body
END
$fn$;
COMMENT ON FUNCTION public.look(text) IS 'it; reads';
CREATE OR REPLACE FUNCTION public.mine() RETURNS int LANGUAGE sql AS $$ SELECT 1 $$;
REVOKE ALL ON FUNCTION public.look(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.look(text) TO acb_app;
COMMIT;
"""


def test_a_superuser_gets_the_text_unchanged() -> None:
    conn = _Conn([])
    assert as_owners(conn, _FILE) == _FILE
    assert conn.asked == [["look", "mine"]]


def test_the_statements_split_at_the_top_level_only() -> None:
    spans = split_statements(_FILE)
    assert [_FILE[e - 1] for _, e in spans] == [";"] * 8
    assert "RETURN 1; -- a ; in the body" in _FILE[spans[2][0]:spans[2][1]]
    assert "'it; reads'" in _FILE[spans[3][0]:spans[3][1]]


def test_only_the_statements_on_a_foreign_function_switch_role() -> None:
    conn = _Conn([("public", "look", "acb_definer", False, True)])
    out = as_owners(conn, _FILE)
    # CREATE, COMMENT, REVOKE and GRANT on the function of acb_definer. A
    # GRANT run as the login would add the login as a second grantor (5247).
    assert out.count('SET ROLE "acb_definer";') == 4
    assert out.count("RESET ROLE;") == 4
    # Only the CREATE needs CREATE on the schema, and it is taken back.
    assert out.count('GRANT CREATE ON SCHEMA "public" TO "acb_definer";') == 1
    assert out.count('REVOKE CREATE ON SCHEMA "public" FROM "acb_definer";') == 1
    create = out.index("CREATE OR REPLACE FUNCTION public.look")
    comment = out.index("COMMENT ON FUNCTION public.look")
    assert out.rindex('SET ROLE "acb_definer"', 0, create) > out.index("CREATE TABLE")
    assert out.index("RESET ROLE", create) < comment < out.index("RESET ROLE", comment)
    # The table and the function of the login stay as the login.
    mine = out.index("CREATE OR REPLACE FUNCTION public.mine")
    revoke = out.index("REVOKE ALL ON FUNCTION public.look")
    grant = out.index("GRANT EXECUTE ON FUNCTION public.look")
    assert out.rindex("RESET ROLE", 0, mine) > comment
    assert "SET ROLE" not in out[mine:out.rindex('SET ROLE "acb_definer"', 0, revoke)]
    assert out.rindex('SET ROLE "acb_definer"', 0, grant) > revoke
    assert out.index("RESET ROLE", grant) < out.index("COMMIT")
    # Nothing of the file is lost: take the additions out and get the file back.
    back = re.sub(r'(GRANT CREATE ON SCHEMA|SET ROLE|REVOKE CREATE ON SCHEMA)[^;]*"acb_definer";\n?'
                  r"|\nRESET ROLE;", "", out)
    assert back.replace("\n\n", "\n") == _FILE.replace("\n\n", "\n")


def test_an_owner_that_may_create_needs_no_grant() -> None:
    out = as_owners(_Conn([("public", "look", "acb_definer", True, True)]), _FILE)
    assert "GRANT CREATE" not in out and out.count('SET ROLE "acb_definer";') == 4


def test_a_text_under_its_own_set_role_is_not_changed() -> None:
    sql = ("SET ROLE acb_definer;\n"
           "CREATE OR REPLACE FUNCTION public.look(p text) RETURNS int "
           "LANGUAGE sql AS $$ SELECT 1 $$;\nRESET ROLE;\n")
    assert as_owners(_Conn([("public", "look", "acb_definer", False, True)]), sql) == sql


def test_an_owner_the_login_may_not_set_is_left_to_fail() -> None:
    assert as_owners(_Conn([("public", "look", "other", False, False)]), _FILE) == _FILE


# ── The fence ────────────────────────────────────────────────────────────────


def _callee(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _is_text(node: ast.AST, names: set[str]) -> bool:
    """True when *node* gives migration text: a migration finder is called,
    ``read_text`` is called, or a name bound to such a value is read. The text
    of 550 or of a later lookup file runs its own ``SET ROLE``, so it is not."""
    if any(isinstance(sub, ast.Call) and _OWN_ROLE_FINDER.search(_callee(sub.func))
           for sub in ast.walk(node)):
        return False
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            name = _callee(sub.func)
            if name == "read_text":
                return True
            if _FINDER.search(name):
                return True
        if isinstance(sub, ast.Name) and sub.id in names:
            return True
    return False


def unwrapped_replays(source: str) -> list[int]:
    """The line of each call that runs migration text as the login."""
    tree = ast.parse(source)
    hits: list[int] = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        names: set[str] = set()
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign) and _is_text(node.value, set()):
                names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        for node in ast.walk(fn):
            if not (isinstance(node, ast.Call) and _callee(node.func) in _RUNNERS):
                continue
            arg = node.args[1 if _callee(node.func) == "_exec_file" else 0] \
                if len(node.args) > (1 if _callee(node.func) == "_exec_file" else 0) else None
            if arg is not None and _is_text(arg, names):
                hits.append(node.lineno)
    return sorted(set(hits))


_FROM = re.compile(r"^from\s+tests\.unit\.(\w+)\s+import\s+(\([^)]*\)|[^\n]+)", re.M)


def _imports(source: str) -> list[tuple[str, str]]:
    """``(module, name)`` for each name that *source* imports from a test module."""
    return [(mod, item.strip().split(" ")[0]) for mod, names in _FROM.findall(source)
            for item in re.sub(r"#[^\n]*", "", names).strip("()").split(",") if item.strip()]


@functools.cache
def _replays_a_lookup_file() -> frozenset[str]:
    """The test files that replay a file of a lookup of 550."""
    files = {p.name: p.read_text(encoding="utf-8-sig") for p in sorted(_HERE.glob("test_*.py"))
             if p.name != _SELF}
    scoped = {name for name, src in files.items()
              if "definer_mig.reapply(" in src}
    grew = True
    while grew:  # a file that imports a migration finder from a scoped file
        grew = False
        for name, src in files.items():
            if name not in scoped and any(
                    f"{mod}.py" in scoped and _FINDER.search(item)
                    for mod, item in _imports(src)):
                scoped.add(name)
                grew = True
    return frozenset(scoped)


def test_the_fence_sees_an_unwrapped_replay() -> None:
    bad = ("def f(p):\n    body = _migration().replace('a', 'b')\n"
           "    with p.begin() as c, c.connection.dbapi_connection.cursor() as cur:\n"
           "        cur.execute(body)\n"
           "def g(c):\n    _exec_file(c, str(_sources_migration()))\n"
           "def h(c):\n    c.exec_driver_sql(path.read_text(encoding='utf-8'))\n")
    assert unwrapped_replays(bad) == [4, 6, 8]
    good = ("def f(p):\n    body = _migration()\n    with p.begin() as c:\n"
            "        replay_as_owners(c, body)\n"
            "def g(c, cur):\n    cur.execute(definer_migration().read_text())\n"
            "    cur.execute(block.group(0))\n")
    assert unwrapped_replays(good) == []
    assert unwrapped_replays(good.replace("definer_migration()", "p")) == [6]


def test_the_fence_finds_the_files_of_the_seam() -> None:
    scoped = _replays_a_lookup_file()
    for name in ("test_failure_store_r8.py", "test_failure_no_tenant_text.py",
                 "test_github_migration_r8.py", "test_kc_sources_r8.py"):
        assert name in scoped, f"the fence does not see {name}"


def test_each_replay_of_a_lookup_file_goes_through_the_owner() -> None:
    bad = {}
    for name in sorted(_replays_a_lookup_file() - set(_NOT_YET)):
        lines = unwrapped_replays((_HERE / name).read_text(encoding="utf-8-sig"))
        if lines:
            bad[name] = lines
    assert not bad, (
        "These calls run migration text that replaces a lookup of acb_definer "
        "as the login. On Cloud SQL the login does not inherit acb_definer, so "
        "PG16 refuses with 'must be owner of function'. Run the text with "
        f"tests.unit.r8_roles.replay_as_owners: {bad}")


@pytest.mark.parametrize("name", sorted(_NOT_YET))
def test_a_file_not_yet_on_the_seam_still_needs_it(name: str) -> None:
    path = _HERE / name
    assert path.exists(), f"{name} is gone: take it out of _NOT_YET"
    assert unwrapped_replays(path.read_text(encoding="utf-8-sig")), (
        f"{name} is on the seam now: take it out of _NOT_YET")


#: The names in _NOT_YET when the fence came (task 5226). The list may only
#: shrink, so a new name fails here.
_NOT_YET_AT_THE_FENCE = frozenset({
    "test_tool_failure_tasks_r8.py",
    "test_notes_live_wanted_r8.py",
    "test_wac_bot_link_r8.py",
    "test_whatsapp_webhook_under_rls.py",
})


def test_the_not_yet_list_only_shrinks() -> None:
    grown = set(_NOT_YET) - _NOT_YET_AT_THE_FENCE
    assert not grown, (
        f"{sorted(grown)} joined _NOT_YET. Put the replay on "
        "r8_roles.replay_as_owners instead")
