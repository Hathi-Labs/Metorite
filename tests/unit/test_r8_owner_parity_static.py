"""AROH-1i (task 5058), fence 7: no R8 fixture builds a tenant schema around owner parity.

R7: this test fails when a new test file builds the tenant schema with
``apply_ladder`` or applies ``04_policies.sql`` and is covered by neither of the
two seams: the H3 template (``_clone_promoted_database`` or the ``promoted``
fixture, whose template build calls ``owner_parity`` once) or its own call to
``owner_parity``. No database is needed. The fence parses source files (``ast``), so a word in
a comment, a docstring or a string never counts as a build or as cover. An
import alias (``apply_ladder as apply_tenant_ladder``) still counts.
A file that also runs ``CREATE DATABASE`` and builds the schema there needs its
own ``owner_parity`` call: the template import does not cover that copy.

``_FROZEN`` lists the files that are not covered today. They build the ladder
in the shared ladder database or in a database of their own, and on a login that
RLS binds (Cloud SQL) they are a separate class of failure (slice 2c of task
5058). The list may only SHRINK: a covered file left on it fails the "stale"
test, so the author removes it in the same change. A new uncovered file fails
the "uncovered" test. Do not add a name to make this pass. Call
``owner_parity`` (after ``mark_scratch`` on a dedicated database), or use the
template.

``_BUILDS_ON_CLONE`` (slice 2d-3, task 5147) names a file that uses a build
name but builds no schema, and runs on a template clone (``module_clone``).
Each entry has a reason. The entry covers the file only while ``ladder`` is
its only build name and it uses ``module_clone``. A stale entry fails its own
test. ``_KEPT_ON_BASE`` names a file that stays on the shared base on purpose,
because it tests the ladder itself. Each entry has a reason, and it must stay
an uncovered builder.

``_SAFE_WITHOUT_PARITY`` lists the uncovered files that do not need parity
(slice 2e, task 5148): no path through them writes or reads a row of an RLS
table through the owner login with no tenant bound. They read SQL text only,
bind a tenant before each tenant row, or touch only tables with no RLS. Each
entry carries its reason. The list is checked for stale entries like
``_FROZEN``, and a file may not be on both lists.
"""
from __future__ import annotations

import ast
import functools
import re
from pathlib import Path
from typing import NamedTuple

_HERE = Path(__file__).resolve().parent
_SELF = Path(__file__).name

_H3 = "tests.unit.test_h3_rls_promotion_rehearsal"
_LADDER = "tests.unit._tenant_ladder"
_LADDER_LEAF = "_tenant_ladder"
#: The names whose use builds the tenant schema, when they come from _tenant_ladder.
_BUILD_NAMES = frozenset({"apply_ladder", "ladder", "INIT_SCHEMA"})
_POLICY_CATALOG = re.compile(r"\bpg_polic(?:y|ies)\b")
_CREATE_DB = re.compile(r"\bCREATE\s+DATABASE\b", re.IGNORECASE)
_SKIP = ("_tenant_ladder.py", _SELF, "test_r8_owner_parity.py")


class _Facts(NamedTuple):
    """What the fences need from one file. Only these flags are kept, never the
    tree, so a run holds one parsed file at a time."""

    builds: bool          # it builds the tenant schema
    covered: bool         # the template or an owner_parity call covers it
    reads_policies: bool  # code reads pg_policies or pg_policy
    leaves_out: bool      # code leaves the harness policy out
    lists_on_clone: bool  # uses module_clone, and ladder() is its only build name


def _docstrings(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                out.add(id(body[0].value))
    return out


@functools.cache
def _facts(path: Path) -> _Facts:
    """Code, not prose: comments never reach the tree, and docstrings are left out."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))  # BOM is not code
    docs = _docstrings(tree)
    from_h3: dict[str, str] = {}
    from_ladder: dict[str, str] = {}
    ladder_modules: set[str] = set()  # local names bound to the _tenant_ladder module
    used: set[str] = set()            # names read or called
    attrs: set[tuple[str, str]] = set()  # (module alias, attribute) pairs
    strings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            pairs = {a.name: a.asname or a.name for a in node.names}
            if mod == _H3:
                from_h3.update(pairs)
            elif mod == _LADDER or (node.level and mod == _LADDER_LEAF):
                from_ladder.update(pairs)
            elif mod in ("tests.unit", "") and _LADDER_LEAF in pairs:
                ladder_modules.add(pairs[_LADDER_LEAF])
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name == _LADDER and a.asname:
                    ladder_modules.add(a.asname)
        elif isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
            if isinstance(node.value, ast.Name):
                attrs.add((node.value.id, node.attr))
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and id(node) not in docs):
            strings.append(node.value)
    built = any(n in _BUILD_NAMES and local in used for n, local in from_ladder.items())
    built = built or any(m in ladder_modules and a in _BUILD_NAMES for m, a in attrs)
    policies_text = any("04_policies" in t for t in strings)
    builds = built or policies_text
    # The build names that the file really uses. ladder() alone only lists files.
    names = {n for n, local in from_ladder.items() if n in _BUILD_NAMES and local in used}
    names |= {a for m, a in attrs if m in ladder_modules and a in _BUILD_NAMES}
    lists_on_clone = names == {"ladder"} and not policies_text and "module_clone" in used
    parity_call = "owner_parity" in used
    template = "promoted" in from_h3 or (
        "_clone_promoted_database" in from_h3 and from_h3["_clone_promoted_database"] in used)
    # A file that also makes a database of its own (CREATE DATABASE) and builds
    # the schema in it is not covered by the template: that copy needs its own
    # owner_parity call (after mark_scratch).
    # create_scratch_db (from _tenant_ladder) is a CREATE DATABASE too.
    scratch = ("create_scratch_db" in from_ladder and from_ladder["create_scratch_db"] in used) or any(
        m in ladder_modules and a == "create_scratch_db" for m, a in attrs)
    own_db = builds and (scratch or any(_CREATE_DB.search(t) for t in strings))
    covered = parity_call or (template and not own_db)
    reads = any(_POLICY_CATALOG.search(t) for t in strings)
    leaves_out = (any("r8_owner_parity" in t for t in strings)
                  or "product_policies" in used or "HARNESS_POLICY" in used)
    return _Facts(builds, covered, reads, leaves_out, lists_on_clone)


def _files() -> list[Path]:
    return [p for p in sorted(_HERE.glob("*.py")) if p.name not in _SKIP]


def _scan() -> tuple[set[str], set[str]]:
    """(the files that build a tenant schema, the ones of those that are not covered)."""
    builders = {p.name for p in _files() if _facts(p).builds}
    uncovered = {
        p.name for p in _files()
        if _facts(p).builds and not _facts(p).covered
        and not (p.name in _BUILDS_ON_CLONE and _facts(p).lists_on_clone)}
    return builders, uncovered


#: Files that name a build helper but build no schema, and that run on a clone
#: of the H3 template (``module_clone``). Each entry needs a reason. A file here
#: counts as covered only while ``ladder`` is its only build name and it uses
#: ``module_clone``. A later ``apply_ladder`` call makes it uncovered again.
_BUILDS_ON_CLONE = {
    "test_org_provisioning.py": (
        "It calls ladder() to list the migration files and builds no schema. "
        "Its R8 half runs on a clone of the H3 template."),
}

#: Files that stay on the shared ladder base on purpose (slice 2d-3, task 5147).
#: Each one tests the ladder itself, so the promoted template cannot hold it.
#: Each one writes or reads an RLS table with no tenant. It passes on Cloud SQL
#: only because the base never applies 04_policies. An entry must stay an
#: uncovered builder, or its stale test fails.
_KEPT_ON_BASE = {
    "test_app_user_upserts.py": (
        "It replays the ladder to prove replay safety. Migration 130 seeds "
        "org_role_permission with no organization, so a replay on the template fails."),
    "test_billing_purchase_capability.py": (
        "It replays the ladder to prove replay safety. Migration 130 seeds "
        "org_role_permission with no organization, so a replay on the template fails."),
    "test_people_from_membership.py": (
        "It tests the no-column arm of migration 206. On the template, "
        "people.organization_id always exists, so that arm cannot run."),
}

#: Frozen. May only shrink.
_FROZEN = frozenset({
    "test_dev_up_prod_r8.py",
})


#: Uncovered files that need no parity, each with its reason (slice 2e, task
#: 5148). A file goes here only when no path writes or reads a row of an RLS
#: table through the owner login with no tenant bound. Do not add a file that
#: seeds or reads tenant rows unbound: it fails on Cloud SQL. Use the template.
_SAFE_WITHOUT_PARITY: dict[str, str] = {
    "test_credential_tenant_threading.py":
        "seeds through provision_organization, which binds; provider_keys and model_config have no RLS",
    "test_deployment_resolve_cache.py":
        "touches only organization, user_identity and org_membership, which have no RLS",
    "test_dev_up.py":
        "reads and runs the dev_up shell script, with no database connection",
    "test_gtd_backfill.py":
        "reads SQL text and the catalog only, after a ladder replay",
    "test_integrations_env_hardening.py":
        "touches only provider_keys and organization, which have no RLS",
    "test_migration_backfill_binds_tenant.py": "reads migration SQL text only, with no database connection",
    "test_memory_tenant_guard.py":
        "counts and inserts organization rows only, which have no RLS",
    "test_operator_door.py":
        "inserts, reads and deletes organization rows only, which have no RLS",
    "test_organization_domain_source.py":
        "reads the text of 04_policies.sql and of the migrations only, with no database connection",
    "test_projects_delta.py":
        "uses a fake database plus SQL and source text only",
    "test_provider_key_r8.py":
        "seeds through provision_organization, which binds; provider_keys has no RLS",
    "test_r8_shared_base_replay.py":
        "calls the ladder helpers on a fake connection, with no database",
    "test_signup_reconciler.py":
        "touches organization, org_membership and user_identity only, through the binding provisioner",
    "test_studio_autonumber.py":
        "reads migration SQL text only, with no database connection",
    # STU-LOGO (task 5588): it reads the text of generated/04_policies.sql to find FORCE RLS on the logo table.
    "test_studio_logo.py":
        "reads the text of 04_policies.sql only, with no database connection",
    "test_tenant_coverage.py":
        "reads the catalog (pg_class, pg_policies, pg_roles) and SQL text only",
    "test_tenant_policy_nullif.py":
        "reads SQL text only, with no database connection",
}


def test_each_file_that_builds_the_tenant_schema_is_covered_or_listed() -> None:
    builders, uncovered = _scan()
    assert builders, "the scan found no file: the fence reads nothing"
    new = sorted(uncovered - _FROZEN - set(_SAFE_WITHOUT_PARITY) - set(_KEPT_ON_BASE))
    assert new == [], (
        "these files build the tenant schema with no owner parity: use the H3 "
        f"template, or call owner_parity (after mark_scratch): {new}")


def test_the_frozen_list_has_no_stale_entry() -> None:
    _, uncovered = _scan()
    stale = sorted(_FROZEN - uncovered)
    assert stale == [], f"remove these from _FROZEN, they are covered or gone: {stale}"


def test_the_safe_list_has_no_stale_entry_and_a_reason_for_each() -> None:
    _, uncovered = _scan()
    safe = set(_SAFE_WITHOUT_PARITY)
    stale = sorted(safe - uncovered)
    assert stale == [], (
        f"remove these from _SAFE_WITHOUT_PARITY, they are covered or gone: {stale}")
    both = sorted(safe & _FROZEN)
    assert both == [], f"a file is on _FROZEN and _SAFE_WITHOUT_PARITY: {both}"
    bare = sorted(n for n, why in _SAFE_WITHOUT_PARITY.items() if len(why.split()) < 4)
    assert bare == [], f"give each safe file a reason of a few words: {bare}"


def test_the_template_build_calls_owner_parity() -> None:
    """The template path covers a file only while ``_build_template`` calls the seam."""
    text = (_HERE / "test_h3_rls_promotion_rehearsal.py").read_text(encoding="utf-8")
    build = text.split("def _build_template", 1)[1].split("\n@pytest.fixture", 1)[0]
    assert "owner_parity(" in build


#: Files that read pg_policies or pg_policy but cannot count the harness
#: policy: the query names its policy, reads a table with no RLS, filters on a
#: qual the harness policy lacks, or drops parity first. Checked by hand in 2b.
_POLICY_READERS_EXEMPT = frozenset({
    "test_definer_lookups.py",
    "test_definer_lookups_r8.py",
    "test_dev_up_prod_r8.py",
    "test_h3_rls_promotion_rehearsal.py",
    "test_tenant_policy_empty_setting_r8.py",
})


def test_each_policy_reader_leaves_out_the_harness_policy() -> None:
    """Code that reads the policy catalog leaves out the harness policy, by the
    literal in its SQL, by product_policies() or by HARNESS_POLICY. A comment does
    not count. CI cannot see a miss (a superuser login makes no harness policy),
    so this fence does."""
    readers = {p.name for p in _files() if _facts(p).reads_policies}
    missing = sorted(p.name for p in _files()
                     if _facts(p).reads_policies and not _facts(p).leaves_out
                     and p.name not in _POLICY_READERS_EXEMPT)
    assert readers, "the scan found no policy reader: the fence reads nothing"
    assert missing == [], f"these files count the harness policy: {missing}"
    assert sorted(_POLICY_READERS_EXEMPT - readers) == [], "a stale exempt entry"


def test_the_literal_in_the_sweep_is_the_harness_policy() -> None:
    """The R5 sweep writes the literal ``'r8_owner_parity'``: it must stay the name."""
    from tests.unit._tenant_ladder import HARNESS_POLICY
    assert HARNESS_POLICY == "r8_owner_parity"



_LADDER_IMPORT = "from tests.unit._tenant_ladder import apply_ladder, create_scratch_db, owner_parity\n"
_ALIAS_FROM = "from tests.unit import _tenant_ladder as tl\n"
_ALIAS_IMPORT = "import tests.unit._tenant_ladder as tl\n"
_TEMPLATE_IMPORT = (
    "from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database\n")


def test_a_database_of_its_own_needs_its_own_parity_call(tmp_path: Path) -> None:
    """Mutation check of the cover rule. A file that makes a database (a CREATE
    DATABASE literal or create_scratch_db, by name or through a module alias)
    and builds the ladder in it is caught when it does not call owner_parity,
    also beside the template import."""
    names = _LADDER_IMPORT + _TEMPLATE_IMPORT
    cases = {
        # name: (source, covered)
        "literal_no_parity": (names + (
            "def f(c, conn):\n"
            "    c.execute('CREATE DATABASE x')\n"
            "    apply_ladder(conn)\n"), False),
        "helper_no_parity": (names + (
            "def f(c, conn):\n"
            "    create_scratch_db(c, 'x')\n"
            "    apply_ladder(conn)\n"), False),
        "helper_and_template_no_parity": (names + (
            "def f(c, conn):\n"
            "    _clone_promoted_database()\n"
            "    create_scratch_db(c, 'x')\n"
            "    apply_ladder(conn)\n"), False),
        "literal_and_template_no_parity": (names + (
            "def f(c, conn):\n"
            "    _clone_promoted_database()\n"
            "    c.execute('CREATE DATABASE x')\n"
            "    apply_ladder(conn)\n"), False),
        "helper_with_parity": (names + (
            "def f(c, conn):\n"
            "    create_scratch_db(c, 'x')\n"
            "    apply_ladder(conn)\n"
            "    owner_parity(conn)\n"), True),
        "template_alone": (names + (
            "def f(conn):\n"
            "    _clone_promoted_database()\n"
            "    apply_ladder(conn)\n"), True),
        "from_alias_helper_and_template_no_parity": (_ALIAS_FROM + _TEMPLATE_IMPORT + (
            "def f(c, conn):\n"
            "    _clone_promoted_database()\n"
            "    tl.create_scratch_db(c, 'x')\n"
            "    tl.apply_ladder(conn)\n"), False),
        "import_alias_helper_and_template_no_parity": (_ALIAS_IMPORT + _TEMPLATE_IMPORT + (
            "def f(c, conn):\n"
            "    _clone_promoted_database()\n"
            "    tl.create_scratch_db(c, 'x')\n"
            "    tl.apply_ladder(conn)\n"), False),
        "mixed_alias_helper_and_template_no_parity": (
            _ALIAS_FROM + "from tests.unit._tenant_ladder import apply_ladder\n"
            + _TEMPLATE_IMPORT + (
                "def f(c, conn):\n"
                "    _clone_promoted_database()\n"
                "    tl.create_scratch_db(c, 'x')\n"
                "    apply_ladder(conn)\n"), False),
        "import_alias_helper_with_parity": (_ALIAS_IMPORT + _TEMPLATE_IMPORT + (
            "def f(c, conn):\n"
            "    _clone_promoted_database()\n"
            "    tl.create_scratch_db(c, 'x')\n"
            "    tl.apply_ladder(conn)\n"
            "    tl.owner_parity(conn)\n"), True),
    }
    for name, (source, covered) in cases.items():
        path = tmp_path / f"test_{name}.py"
        path.write_text(source, encoding="utf-8")
        facts = _facts(path)
        assert facts.builds, name
        assert facts.covered is covered, name


def test_the_builds_on_clone_list_has_no_stale_entry() -> None:
    """Each entry names a file that still names a build helper and still uses
    ``module_clone``, and it is not also frozen."""
    builders = {p.name for p in _files() if _facts(p).builds}
    clones = {p.name for p in _files() if _facts(p).lists_on_clone}
    assert sorted(set(_BUILDS_ON_CLONE) - (builders & clones)) == []
    assert sorted(set(_BUILDS_ON_CLONE) & _FROZEN) == []
    assert all(_BUILDS_ON_CLONE.values()), "each entry needs a reason"


def test_the_kept_on_base_list_has_no_stale_entry() -> None:
    """Each entry is still an uncovered builder, has a reason, and is not frozen."""
    _, uncovered = _scan()
    assert sorted(set(_KEPT_ON_BASE) - uncovered) == []
    assert sorted(set(_KEPT_ON_BASE) & _FROZEN) == []
    assert sorted(set(_KEPT_ON_BASE) & set(_SAFE_WITHOUT_PARITY)) == []
    assert all(_KEPT_ON_BASE.values()), "each entry needs a reason"


def test_a_clone_file_that_calls_apply_ladder_is_not_exempt(tmp_path: Path) -> None:
    """Mutation check of _BUILDS_ON_CLONE. Listing files with ladder() on a clone
    is exempt. A real build (apply_ladder, INIT_SCHEMA or 04_policies) is not."""
    head = ("from tests.unit._tenant_ladder import ladder, apply_ladder, INIT_SCHEMA\n"
            "from tests.unit._projects_clone import module_clone\n"
            "_c = module_clone('x')\n")
    cases = {
        "lists_only": ("def f():\n    return ladder()\n", True),
        "lists_and_builds": ("def f(conn):\n    ladder()\n    apply_ladder(conn)\n", False),
        "lists_and_schema": ("def f():\n    ladder()\n    return INIT_SCHEMA\n", False),
        "lists_and_policies": ("def f():\n    ladder()\n    return '04_policies.sql'\n", False),
    }
    for name, (body, exempt) in cases.items():
        path = tmp_path / f"test_{name}.py"
        path.write_text(head + body, encoding="utf-8")
        assert _facts(path).lists_on_clone is exempt, name
    path = tmp_path / "test_no_clone.py"
    path.write_text("from tests.unit._tenant_ladder import ladder\n"
                    "def f():\n    return ladder()\n", encoding="utf-8")
    assert _facts(path).lists_on_clone is False
