"""Pick the unit tests a change can affect, for the fast inner loop.

    uv run python scripts/affected_tests.py            # list them
    uv run python scripts/affected_tests.py --run      # run them with pytest
    uv run python scripts/affected_tests.py --base origin/main --run

``--gate`` is the merge gate's selection: pr-check runs these tests, and the
full suite when the diff is FULL (specs/ci_velocity.md, D176). The plain list
and ``--run`` are for the inner loop, so that an agent, or a person, does not
run all 27,000 tests locally to check a 3-file change.

A test file is picked when it:

1. changed itself,
2. names a changed file by its path (many tests read docs, workflows, SQL),
3. imports a changed module (``import a.b``, ``from a import b``, an alias,
   or a dotted string such as ``patch("a.b.fn")``), or
4. imports a module that imports a changed module (one level, see HUB_LIMIT),
5. lists a folder of the changed file (``glob``, ``rglob``, ``iterdir``), or
6. scans the whole tree, when any Python file changed (tests/ and workbench/ too).

Imports are read with ``ast``, not a regex: a regex lost 38% of the real
import pairs to multi-line imports and ``as`` aliases (measured 2026-10-16).

A change to a file that every test depends on (``pyproject.toml``, a
``conftest.py``, ``uv.lock``) prints FULL, and ``--run`` then runs the whole
suite. Frontend files are not Python's business: the script prints the
``vitest related`` command for each Next app, which does the same job there.

``--gate`` is the PR tier's selection (CIV-2, docs/specs: ci_velocity.md). It
prints one JSON object, ``{"full": bool, "files": [...], "reasons": [...]}``,
for ``git diff BASE...HEAD``. It fails open: any error gives ``full: true``.
It uses the standard library only, because the CI ``changes`` job has plain
``python3`` and no ``uv``.

``--quick`` is the check before a push (task 2329). It does not run the picker. It
takes the changed test files and tests/red_fences.txt, the cheap files that turned
pr-check red lately (scripts/red_fences.py). A pass is not the gate.

``--r8`` prints the R8 files, one a line, without the process fences
(CIV-4b). deploy.yml's R8 gate runs them on each release. ``r8_files()`` is
the one rule for an R8 file, and ``--gate`` uses it for a migration change.

Fence: tests/unit/test_affected_tests.py and test_affected_tests_real_tree.py.
"""

from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path("tests/unit")
FULL_SUITE = {"pyproject.toml", "uv.lock", "tests/conftest.py", "tests/unit/conftest.py"}
# A module that more test files than this import (gateway.main, for one) is a
# hub. Expanding through it would pick most of the suite for any route change.
HUB_LIMIT = 40
# CIV-33c-1. A hub selects its importers. Only a module that this share of the
# test files import goes FULL, because the selection then costs about as much as
# the suite and the one-level expansion misses more. Measured 2026-11-13 on 1751
# test files: `gateway.routes.projects` has 291 importers (17%), `gateway.main` 67
# and `agent_edge.tools` 54. `acb_common.db` had 399 (23%) and the ceiling was 350.
# On 2026-11-14 (1804 test files) it has 414 and the ceiling is 360. It stays FULL
# by this ceiling and by its name in ACB_COMMON_SEAMS (CIV-33c-3). Its gateway
# re-export is named in GATE_FULL_NAMES. A 20% share keeps every hub that a
# feature slice changes selected, and keeps the DB seam FULL.
HUB_CEILING_SHARE = 0.20
FRONTEND_APPS = ("workbench/control_plane/", "workbench/operator_console/")
# CLAUDE.md section 6: these suites hang on a local run (WS-9, WS-21). CI runs
# them. A picked list and a full run both drop every entry (CIV-15).
LOCAL_HANGS = (
    "tests/unit/test_memory_integration.py",
    "tests/unit/test_calendar_entries_r8.py",
    "tests/unit/test_calendar_plan_decide.py",
    "tests/unit/test_calendar_task_source.py",
)
# Seconds. A test that runs longer fails with a stack trace (pytest-timeout).
TEST_TIMEOUT = 600


def changed_files(base: str, root: Path = ROOT) -> list[str]:
    def git(*args: str) -> list[str]:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True)
        return [line.strip() for line in out.stdout.splitlines() if line.strip()]

    merge_base = git("merge-base", base, "HEAD")[0]
    names = set(git("diff", "--name-only", merge_base))
    names |= set(git("ls-files", "--others", "--exclude-standard"))
    return sorted(n.replace("\\", "/") for n in names)


def module_name(path: str, root: Path = ROOT) -> str | None:
    """The dotted import name of a .py file, from its topmost package dir."""
    p = root / path
    if p.suffix != ".py":
        return None
    # The import root is the folder of the nearest pyproject.toml below the
    # repo root (apps/services/gateway, packages/acb_common). A folder with no
    # __init__.py inside a package (gateway/routes) is a namespace package. An
    # __init__ chain stops there and gives a short name that no test imports
    # (CIV-3 review, P0).
    anc = p.parent
    while anc != root and anc != anc.parent:
        if (anc / "pyproject.toml").is_file():
            rel = list(p.relative_to(anc).with_suffix("").parts)
            if rel and rel[-1] == "__init__":
                rel.pop()
            return ".".join(rel) if rel else None
        anc = anc.parent
    parts = [p.stem] if p.name != "__init__.py" else []
    d = p.parent
    while (d / "__init__.py").is_file():
        parts.insert(0, d.name)
        d = d.parent
    return ".".join(parts) if parts else None


def module_names(path: str, root: Path = ROOT) -> set[str]:
    """Every dotted name a test could import this file by.

    A file outside any pyproject root also has its repo-root-relative name:
    `evals/x/y.py` is `evals.x.y` when `evals` has no `__init__.py` (CIV-3
    review round 2, P1). The short name stays, so no match is lost.
    """
    names: set[str] = set()
    first = module_name(path, root)
    if first:
        names.add(first)
    p = root / path
    if p.suffix == ".py":
        anc = p.parent
        held = False
        while anc != root and anc != anc.parent:
            if (anc / "pyproject.toml").is_file():
                held = True
                break
            anc = anc.parent
        if not held:
            rel = list(Path(path).with_suffix("").parts)
            if rel and rel[-1] == "__init__":
                rel.pop()
            if rel:
                names.add(".".join(rel))
    return names


# `patch("gateway.routes.crm.fn")`, `import_module("x.y")` and the like.
_DOTTED_STRING = re.compile(r"""["']([A-Za-z_]\w*(?:\.\w+)+)["']""")
# Only for a file `ast` cannot parse. Statement by statement, so one import
# never swallows the next line.
_FALLBACK = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+([\w, ]+)|import\s+([\w., ]+))", re.M)


def _resolve(node: ast.ImportFrom, module: str | None, is_package: bool) -> str | None:
    if not node.level:
        return node.module
    if not module:
        return None
    base = module.split(".")
    if not is_package:
        base = base[:-1]
    base = base[: len(base) - (node.level - 1)] if node.level > 1 else base
    if not base:
        return node.module
    return ".".join(base + ([node.module] if node.module else []))


def imports(body: str, module: str | None = None, is_package: bool = False) -> set[str]:
    """Every dotted name a file imports or names, with all its prefixes.

    Importing ``a.b.c`` runs ``a/__init__.py`` and ``a/b/__init__.py`` too, so
    a change to either affects the importer. Hence the prefixes. ``module``
    lets a relative import (``from . import x``) resolve.

    CIV-3e (task 2205). The parse is the cost: one ``gate()`` parsed every source and test
    file twice (``select`` and the hub count each call ``_import_index``).
    The result is cached by the text of the file, so the second pass and every
    later ``gate()`` of the same process cost a dict lookup. A caller gets a
    copy, so it may change the set.
    """
    return set(_imports_cached(body, module, is_package))


#: Nodes with no child that a reader of ``_nodes`` wants. A context (``Load``)
#: and an operator (``Add``) are about a third of a tree.
_LEAVES = frozenset(
    {ast.Name, ast.Constant}
    | {
        kind
        for base in (ast.expr_context, ast.boolop, ast.operator, ast.unaryop, ast.cmpop)
        for kind in base.__subclasses__()
    }
)


def _nodes(tree: ast.AST) -> list[ast.AST]:
    """The nodes of ``ast.walk(tree)``, in the same order, without ``_LEAVES``.

    ``ast.walk`` was a third of the time of a ``gate()`` call (task 5747).
    """
    out = [tree]
    for node in out:  # the list grows while the loop reads it
        for value in node.__dict__.values():
            for one in value if value.__class__ is list else (value,):
                if isinstance(one, ast.AST) and one.__class__ not in _LEAVES:
                    out.append(one)
    return out


@functools.cache
def _imports_cached(body: str, module: str | None, is_package: bool) -> frozenset[str]:
    names: set[str] = set(_DOTTED_STRING.findall(body))
    try:
        # Silence SyntaxWarnings (invalid escapes) from files we only index.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(body)
    except (SyntaxError, ValueError):
        for m in _FALLBACK.finditer(body):
            if m.group(1):
                names.add(m.group(1))
                names |= {
                    f"{m.group(1)}.{n.split()[0]}" for n in m.group(2).split(",") if n.strip()
                }
            else:
                names |= {n.split()[0] for n in m.group(3).split(",") if n.strip()}
    else:
        aliases: dict[str, str] = {}  # local name -> dotted module it holds
        nodes = _nodes(tree)  # one walk, read twice below
        for node in nodes:
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
                aliases.update({a.asname: a.name for a in node.names if a.asname})
            elif isinstance(node, ast.ImportFrom):
                mod = _resolve(node, module, is_package)
                if mod:
                    names.add(mod)
                    names |= {f"{mod}.{a.name}" for a in node.names if a.name != "*"}
                    aliases.update(
                        {(a.asname or a.name): f"{mod}.{a.name}" for a in node.names if a.name != "*"}
                    )
        # CIV-18. `from gateway.routes import crm as pkg` then `pkg.router`
        # reads the attribute `gateway.routes.crm.router`. Record it, so the
        # router rule in select() sees a test that mounts a package this way.
        for node in nodes:
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id in aliases
            ):
                names.add(f"{aliases[node.value.id]}.{node.attr}")
    out: set[str] = set()
    for n in names:
        parts = n.split(".")
        out |= {".".join(parts[: i + 1]) for i in range(len(parts))}
    return frozenset(out)


def _texts(files: list[Path], root: Path) -> dict[str, str]:
    out = {}
    for f in files:
        try:
            out[f.relative_to(root).as_posix()] = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    return out


def _import_index(
    changed_mods: set[str], sources: dict[str, str], tests: dict[str, str], root: Path
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Map dotted name -> importing source modules, and -> importing tests.

    Parse only files that spell a needed module's last name. Every import of
    `a.b.leaf` (absolute, relative, aliased or a dotted string) spells
    "leaf", so this loses nothing. Parsing all ~4,000 files took 26 s.
    """

    def leaf(dotted: str) -> str:
        return dotted.rsplit(".", 1)[-1]

    leaves = {leaf(m) for m in changed_mods}
    src_users: dict[str, set[str]] = {}
    parsed: set[str] = set()
    # CIV-18. Parse in rounds. Each round adds the leaves of the modules that
    # import the last round's modules, so the importers of a changed module
    # are known several levels up (a route module reaches its package through
    # a sibling). The rounds stop when no new module appears, or after 6.
    for _ in range(6):
        grew = False
        for s, body in sources.items():
            if s in parsed or not any(lf in body for lf in leaves):
                continue
            mod = module_name(s, root)
            parsed.add(s)
            if not mod:
                continue
            for n in imports(body, mod, s.endswith("__init__.py")):
                src_users.setdefault(n, set()).add(mod)
            grew = True
        # Climb only inside the packages that enclose a changed module.
        pkgs = {".".join(m.split(".")[:i]) for m in changed_mods for i in range(2, len(m.split(".")))}
        reach = set(changed_mods)
        for _r in range(6):
            more = {
                u
                for m in reach
                for u in src_users.get(m, ())
                if any(u == p or u.startswith(p + ".") for p in pkgs)
            }
            if more <= reach:
                break
            reach |= more
        new_leaves = {leaf(m) for m in reach} - leaves
        if not grew or not new_leaves:
            break
        leaves |= new_leaves
    upstream = set().union(*(src_users.get(m, set()) for m in changed_mods))
    leaves |= {leaf(m) for m in upstream}
    test_users: dict[str, set[str]] = {}
    for t, body in tests.items():
        for n in imports(body) if any(lf in body for lf in leaves) else ():
            test_users.setdefault(n, set()).add(t)
    return src_users, test_users


def _composed_path_readers(path: str, tests: dict[str, str]) -> set[str]:
    """Tests that build the path from parts, as in ``DIR / "guarded.py"``.

    The full path and a short basename are not in such a test. It holds the
    QUOTED basename and a folder of the path. The folder is the parent in a
    path context (``"app"``, ``/app/``) or the grandparent as plain text.
    A false hit costs only time (CIV-3 review round 3, P1).
    """
    p = Path(path)
    name = p.name
    if p.suffix != ".py" or len(p.parts) < 3:
        return set()
    parent, grand = p.parent.name, p.parent.parent.name
    quoted = (f'"{name}"', f"'{name}'")
    ctx = re.compile(rf"""["'/]{re.escape(parent)}["'/]""")
    # A name written as part of a path, as in "google_drive/auth.py" (round 4).
    slashed = re.compile(rf"""["'/]{re.escape(name)}["']""")
    return {
        t
        for t, body in tests.items()
        if (any(q in body for q in quoted) or slashed.search(body))
        and (ctx.search(body) or grand in body)
    }


# Every way a unit test lists files it never names (CIV-3 round 5, owner option A).
# A test with one reads the source tree, so any Python change selects it.
_SCAN_IDIOM = re.compile(
    r"\.r?glob\(|\bi?glob\(|\.iterdir\(|\bos\.walk\(|(?<!ast)(?<!os)\.walk\(\s*\)"
    r"|\blistdir\(|\bscandir\(|\bls-files\b|\bls-tree\b|\bgit\W+grep\b|\bfnmatch"
    r"|\biter_modules\(|\bwalk_packages\(|\bimportlib\.resources\b"
    r"""|["'](?:grep|rg)["']\s*[,\]]"""
)
# Each idiom above holds one of these words. The search for a word is about 100
# times faster than the pattern, and most tests hold none (task 5747).
_SCAN_WORDS = (
    "glob(", ".iterdir(", "walk(", "listdir(", "scandir(", "ls-files", "ls-tree", "grep", "fnmatch",
    "iter_modules(", "walk_packages(", "importlib", '"rg"', "'rg'", "\"rg'", "'rg\"",
)
# CIV-3d (task 2196, 2026-11-07). The idioms above, except a glob. A glob whose
# pattern is a LITERAL that ends in a data extension cannot list a Python
# file, so a Python change cannot change what it finds. 122 of the 363 scanners
# (80 of them R8 files) only glob `*.sql` and the like: the scanner set cost
# 2,780 s of the 5,062 s suite on every Python PR, and now costs 866 s. A pattern that is not a literal, or ends in
# `.py`, `*` or anything else, still counts. A file that does not parse counts.
# An f-string counts as its last part (task 7314): `f"{n}_*.sql"` lists no Python.
# A test that lists a folder of its own data calls tests/unit/_data_folder.py.
_SCAN_NON_GLOB = re.compile(
    r"\.iterdir\(|\bos\.walk\(|(?<!ast)(?<!os)\.walk\(\s*\)"
    r"|\blistdir\(|\bscandir\(|\bls-files\b|\bls-tree\b|\bgit\W+grep\b|\bfnmatch"
    r"|\biter_modules\(|\bwalk_packages\(|\bimportlib\.resources\b"
    r"""|["'](?:grep|rg)["']\s*[,\]]"""
)
_SCAN_GLOB_CALL = re.compile(r"\.r?glob\(|\bi?glob\(")
_DATA_GLOB = re.compile(r"\.(?:sql|json|md|ts|tsx|js|mjs|cjs|css|ya?ml|toml|txt|sh|html|csv|lock|conf|ini"
    r"|service|timer|zip|xlsx|tmp)$")


@functools.cache
def _is_scanner(body: str) -> bool:
    """True when the test may list Python files. Fails to True.

    Cached by the text of the test (CIV-3e): ``scanning_tests`` ran the AST
    check of every glob user on every ``gate()`` call."""
    if _SCAN_NON_GLOB.search(body):
        return True
    if not _SCAN_GLOB_CALL.search(body):
        return False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(body)
    except (SyntaxError, ValueError):
        return True
    for node in _nodes(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
        if name not in ("glob", "rglob", "iglob"):
            continue
        arg = node.args[0] if node.args else None
        if isinstance(arg, ast.JoinedStr) and arg.values:
            arg = arg.values[-1]
        literal = isinstance(arg, ast.Constant) and isinstance(arg.value, str)
        if not (literal and _DATA_GLOB.search(arg.value)):
            return True
    return False


@functools.cache
def _has_scan_idiom(body: str) -> bool:
    """``_SCAN_IDIOM`` on one test text.

    Cached by the text (CIV-33d, task 3074): each ``gate()`` call searched every
    test file again, 6.4 s of 8.8 s on the real tree."""
    return any(word in body for word in _SCAN_WORDS) and _SCAN_IDIOM.search(body) is not None


def scanning_tests(tests: dict[str, str]) -> set[str]:
    """Every test that lists files by a scan idiom (CIV-3 round 5).

    No text rule can say which file such a test reads. A change to any Python
    file selects all of them. A docs-only change selects none.
    A false hit costs only time. Helpers under tests/unit/_*.py scan only SQL,
    TypeScript and JSON, and ``_data_folder.py`` refuses the repository. So an
    import of one does not make a test a scanner.
    """
    return {t for t, body in tests.items() if _has_scan_idiom(body) and _is_scanner(body)}


# CIV-33f (task 6838, 2026-12-25). What each scanner read when scripts/scan_map.py ran it alone.
# On that day a change of ONE test file selected 551 scanners, 86 minutes of recorded tests.
SCAN_MAP = "tests/scan_map.json"


def scan_map(root: Path = ROOT) -> dict[str, dict]:
    """``tests/scan_map.json``. A file that is gone or does not parse is an empty map."""
    try:
        data = json.loads((root / SCAN_MAP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def scan_signature(sources: list[str], root: Path = ROOT) -> str:
    """One hash over the test, each repo file that did its listing, and each helper it names."""
    h = hashlib.sha256()
    for s in sources:
        # splitlines: a checkout with CRLF gives the same hash.
        body = "\n".join((root / s).read_text(encoding="utf-8", errors="replace").splitlines())
        h.update(f"{s}\0{body}\0".encode())
    return h.hexdigest()[:16]


def scan_entry_counts(entry: object, root: Path = ROOT) -> bool:
    """True when the entry has the known shape and none of its sources changed since."""
    try:
        lists = [entry[k] for k in ("scan", "files", "loads", "sources")]  # type: ignore[index]
        if not all(isinstance(v, list) and all(isinstance(s, str) for s in v) for v in lists):
            return False
        return bool(lists[3]) and scan_signature(lists[3], root) == entry["sig"]  # type: ignore[index]
    except (KeyError, TypeError, OSError):
        return False


def scan_hits(entry: dict, changed: list[str]) -> bool:
    """True when a changed file is one that the test read, or is below a folder that it listed,
    or is a Python file in the folder of a module that it loaded. ``files`` also holds each path
    that the test looked for and did not find. That can be a folder."""
    return any(
        c in entry["files"]
        or any(c.startswith(f"{f}/") for f in entry["files"])
        or (c.endswith(".py") and os.path.dirname(c) in entry["loads"])
        or any(d == "." or c.startswith(f"{d}/") for d in entry["scan"])
        for c in changed
    )


def scanners_not_reached(scanners: set[str], changed: list[str], root: Path = ROOT) -> set[str]:
    """The scanners that the pull request tier can leave out for this change.

    It fails open. A scanner with no entry, with an entry of another shape, or with a
    source that changed since the measurement always runs. A change to the map itself, or to the
    code that makes it, leaves out nothing. So does a deleted file: Python reports no event when
    a test asks if a file exists. Main's own batch runs every test, so a wrong entry shows there."""
    if {SCAN_MAP, "scripts/scan_map.py", "scripts/scan_map_plugin.py"} & set(changed):
        return set()
    if not all((root / c).exists() for c in changed):
        return set()
    entries = scan_map(root)
    return {
        t for t in scanners
        if t in entries and t not in changed
        and scan_entry_counts(entries[t], root) and not scan_hits(entries[t], changed)
    }


# CIV-34 (task 4885, 2026-12-02). The scanners above follow a Python change
# only. A test that walks `workbench/` for `.ts` files did not run for a
# TypeScript-only diff, and main went red twice that way (TOUCH_OUT, task 3559,
# and KIT_FRAME_SHOTS, PR 3409, both in test_integrations_env_hardening.py). A
# changed file with one of these suffixes now selects each test that uses a scan
# idiom and holds a quoted literal of the suffix: ".ts", "*.ts", "**/*.spec.ts".
# `.sql` stays out: 207 tests glob it to build a schema, and a migration has its
# own rules. `.md` stays out: a docs diff selects no scanner (a fence below).
SCANNED_SUFFIXES = ("ts", "tsx", "js", "mjs", "cjs", "sh", "yml", "yaml", "json", "css", "toml", "html")
_SUFFIX_LITERAL = {
    s: re.compile(r"""["'](?:[^"'\s]*\*[^"'\s/]*)?\.""" + s + r"""["']""") for s in SCANNED_SUFFIXES
}


def suffix_scanning_tests(changed: list[str], tests: dict[str, str]) -> set[str]:
    """The scan-idiom tests that name the suffix of a changed file (CIV-34).

    A false hit costs only time: about 18 tests for a `.ts` change."""
    suffixes = {Path(c).suffix[1:] for c in changed} & set(SCANNED_SUFFIXES)
    if not suffixes:
        return set()
    pats = [_SUFFIX_LITERAL[s] for s in sorted(suffixes)]
    return {
        t
        for t, body in tests.items()
        if _has_scan_idiom(body) and any(p.search(body) for p in pats)
    }


def _package_router_tests(
    dotted: str, src_users: dict[str, set[str]], test_users: dict[str, set[str]]
) -> set[str]:
    """Tests that mount the router of a package that reaches ``dotted``.

    CIV-18 (task 1991). A package registers its route modules as an import
    side effect, and a route module may reach the package only through a
    sibling (``projects/due_day`` is imported by ``projects/mine``, and
    ``mine`` by the package ``__init__``). So follow the importers of
    ``dotted`` upward, inside each enclosing package, to a fixed point. When
    the walk reaches the package itself, a test that imports ``<pkg>.router``
    mounts the changed code. The walk stays inside the package, so it ends.
    """
    out: set[str] = set()
    parts = dotted.split(".")
    for i in range(len(parts) - 1, 0, -1):
        pkg = ".".join(parts[:i])
        seen, todo = {dotted}, [dotted]
        while todo:
            for user in src_users.get(todo.pop(), ()):
                if user not in seen and (user == pkg or user.startswith(pkg + ".")):
                    seen.add(user)
                    todo.append(user)
        if pkg in seen:
            # `core` is where the packages define the router; some tests mount it
            # from there (review P2).
            out |= test_users.get(f"{pkg}.router", set())
            out |= test_users.get(f"{pkg}.core.router", set())
    return out


def _source_files(root: Path) -> list[Path]:
    """The Python files that can sit between a changed module and a test.

    apps/ and packages/ hold the product code. CIV-3c (task 1720): a test
    helper ``tests/unit/_*.py`` is a source too, because it can import a test
    module (``_agent_board_r8`` imports ``test_agent_runs_r8``) and 14 suites
    import the helper. Without that edge, a change to the first selected none
    of the 13.

    CIV-33c-3 fix round 2: evals/ is a source too. 27 test files import an
    evals module, and 39 evals modules import product code, so an evals module
    can sit between a changed module and a test (`test_routing_eval.py`
    imports `evals.routing.harness`, which builds the orchestrator agent).
    """
    files = [
        p
        for top in ("apps", "packages", "evals")
        for p in (root / top).rglob("*.py")
        if "node_modules" not in p.parts and ".venv" not in p.parts
    ]
    files += sorted((root / TESTS).glob("_*.py"))
    return files


def select(
    changed: list[str], root: Path = ROOT, scanners: bool = True
) -> tuple[list[str], list[str], list[str]]:
    """Return (test files, reasons for a full run, frontend files).

    ``scanners=False`` leaves out the tests that only a scan idiom picks. The
    gate adds them itself, and does not close over their imports."""
    tests = _texts(sorted((root / TESTS).glob("test_*.py")), root)
    sources = _texts(_source_files(root), root)
    full = sorted(c for c in changed if c in FULL_SUITE)
    frontend = [c for c in changed if c.startswith(FRONTEND_APPS)]
    picked: set[str] = {c for c in changed if c in tests}

    changed_mods = {m for c in changed for m in module_names(c, root)}
    src_users, test_users = _import_index(changed_mods, sources, tests, root)

    if scanners and any(c.endswith(".py") for c in changed):
        picked |= scanning_tests(tests)
    if scanners:
        picked |= suffix_scanning_tests(changed, tests)

    for path in changed:
        if path.startswith(FRONTEND_APPS) and not path.endswith(".md"):
            continue
        needles = [path]
        name = Path(path).name
        # A basename is a fair needle only when it is distinctive.
        if len(name) >= 12 and name not in {"__init__.py", "package.json", "README.md"}:
            needles.append(name)
        picked |= {t for t, body in tests.items() if any(n in body for n in needles)}
        picked |= _composed_path_readers(path, tests)

        for dotted in module_names(path, root):
            picked |= test_users.get(dotted, set())
            # One level up: source modules that import the changed module.
            for upstream in src_users.get(dotted, set()) - {dotted}:
                users = test_users.get(upstream, set())
                # A test helper (`tests.unit._x`) has no hub limit (CIV-3c
                # review): it exists to be imported by many suites, and the
                # limit dropped 17 of the 52 suites behind `_customer_console_
                # ladder` when `store.py` changed. Six helpers are over it.
                if len(users) <= HUB_LIMIT or upstream.startswith("tests.unit._"):
                    picked |= users
                # CIV-18. A test that imports an aggregating package's
                # `router` mounts every route module the package registers,
                # whatever the package's size. `gateway.routes.projects` has
                # 259 test importers (a hub), but only 35 import its router,
                # and the R8 suites are among them. Without this, a change to
                # `projects/personal.py` skipped `test_personal_privacy_r8.py`.
                picked |= test_users.get(f"{upstream}.router", set())
            picked |= _package_router_tests(dotted, src_users, test_users)

    if any(c.startswith("infra/postgres/") and c.endswith(".sql") for c in changed):
        picked.add("tests/unit/test_migration_prefixes.py")
    return sorted(picked), full, frontend


# ── --gate: the PR tier (CIV-2) ────────────────────────────────────────────
# A change to one of these can affect any test, so the PR runs the full suite.
GATE_FULL_NAMES = {
    "pyproject.toml",
    "uv.lock",
    "scripts/affected_tests.py",
    "scripts/fences.py",
    "scripts/ci_unit_guard.py",
    "scripts/ci_local.sh",
    # A re-export of the DB seam (acb_common.db). 620 test files reach it.
    "apps/services/gateway/gateway/db.py",
    # CIV-33c-3. The dependencies and the import root of acb_common. The
    # acb_common prefix made it FULL, and it stays FULL.
    "packages/acb_common/pyproject.toml",
}
# CIV-33c-2. A workflow (or a composite action) can change how every test runs,
# so it stays FULL. Any other file under .github/ (ISSUE_TEMPLATE, CODEOWNERS,
# dependabot.yml) runs no test, so it is no longer FULL. `.github/prompts` and
# `.github/skills` feed the root agents.py, and no test imports it today.
# CIV-33c-3. `packages/acb_common/` is no longer a prefix here (see ACB_COMMON).
GATE_FULL_PREFIXES = (
    ".github/workflows/",
    ".github/actions/",
    "scripts/ci_pc/",
)
# Task 5471. These suites hold a hash of the system text of a whole chat turn, and
# one of them a hash of its tool list. Any file at these paths can write a part of
# that text, and the tests reach it through `_tool_injection`, a hub. So the import graph lost
# them: a docstring edit passed the pull request and turned main red.
# They run about 16 seconds together (.test_durations, 2026-12-26).
CHAT_TEXT_PATHS = (
    "packages/acb_skills/acb_skills/",
    "apps/skills/",
    "apps/agents/",
    "apps/services/orchestrator/orchestrator/",
    "packages/acb_llm/acb_llm/voice.py",  # the voice of the persona
)
CHAT_TEXT_GOLDENS = (
    "tests/unit/test_specialists_retired.py",
    "tests/unit/test_tool_search_off.py",
)


def chat_text_goldens(changed: list[str]) -> set[str]:
    """The golden suites of the chat text, when a file of CHAT_TEXT_PATHS changed."""
    return set(CHAT_TEXT_GOLDENS) if any(c.startswith(CHAT_TEXT_PATHS) for c in changed) else set()


# CIV-33c-2. The R8 guard lists (`r8` key) and the fence tiers live here. A diff
# that edits this file selects the test files it ADDS to a list, plus the
# guard's own tests, and does not go FULL (see `fence_change`).
FENCES_JSON = "tests/fences.json"
FENCE_GUARD_TESTS = (
    "tests/unit/test_ci_unit_guard.py",
    "tests/unit/test_fence_lists.py",
    "tests/unit/test_deploy_pipeline.py",
    "tests/unit/test_green_pointer.py",
)
# CIV-33c-1. A diff that only adds flags to these files, edits a comment or edits
# a list of flag names selects the tests that name each flag, and does not go FULL (see `_flag_additions`).
FLAG_FILES = (
    "packages/acb_common/acb_common/settings.py",
    # CIV-33 slice 3 (PR 2380): every `*_orgs` and `*_modes` field lives here now.
    "packages/acb_common/acb_common/flag_registry.py",
    "packages/acb_common/acb_common/env_guard.py",
)
# CIV-33c-3. The prefix `packages/acb_common/` was FULL from CIV-2, for "the DB
# seam and the shared settings". 57 of 300 main commits changed a file there.
# Now a change there goes through the import graph and the hub ceiling, as any
# module does. These rules keep FULL what tests reach in another way:
# - FLAG_FILES and ACB_COMMON_SEAMS, by name (`_full_reason`).
# - A module that a conftest.py runs before each test (`conftest_reasons`).
# - A file that the diff deletes or renames (`deleted_reasons`).
# - A data file selects the Python files that read it (`data_readers`).
# - Fix rounds 1 and 2: each test that imports the module, at any depth and
#   inside a function too, or loads such a file by its path (`load_rules`).
#   Over the hub ceiling, FULL.
ACB_COMMON = "packages/acb_common/"
# A seam that a test reaches through other code, so its own test importers
# undercount what a change can break. Fence: test_affected_tests.py checks that
# each acb_common file with a connection site, a session of the DB seam or an
# `app.tenant_id` binding is here, and that each file here holds one.
ACB_COMMON_SEAMS = frozenset({
    # Every import of an acb_common module runs the package.
    "packages/acb_common/acb_common/__init__.py",
    # The DB seam: the one engine, `get_db`, and the RLS binding
    # `set_config('app.tenant_id', ...)`. The hub ceiling sends it FULL too.
    "packages/acb_common/acb_common/db.py",
    # The libpq DSN parser of each psycopg connection site.
    "packages/acb_common/acb_common/dsn.py",
    # A psycopg connection site that binds `app.tenant_id` itself.
    "packages/acb_common/acb_common/org_settings.py",
    # The Redis prefix wrapper. Each tenant key starts `cc:<org>:`.
    "packages/acb_common/acb_common/tenant_redis.py",
    # A Redis client of its own (a follow-up of MT-1e), for the activity stream.
    "packages/acb_common/acb_common/activity.py",
    # Tenancy: where the data of an org lives, the act that makes an org, and
    # the key check that keeps the files of one org from another.
    "packages/acb_common/acb_common/placement.py",
    "packages/acb_common/acb_common/provisioning.py",
    "packages/acb_common/acb_common/object_store.py",
    # The failure store writer (TOF-2b): a session of the DB seam for each org.
    "packages/acb_common/acb_common/failure_log.py",
})
# A name in a PLATFORM_ENV_* literal of env_guard.py.
_GUARD_FLAG = re.compile(r"[A-Z][A-Z0-9_]*")
GATE_DB_MARK = "_DB_GATE"
# An R8 suite is a test file that builds a real database from a ladder, or
# names a database URL variable. 109 of 339 ladder suites carry no _DB_GATE.
CONSOLE_R8_MARKS = ("_customer_console_ladder", "CUSTOMER_CONSOLE_DATABASE_URL")
R8_MARKS = (
    GATE_DB_MARK,
    "_tenant_ladder",
    "TENANT_LADDER_DATABASE_URL",
    *CONSOLE_R8_MARKS,
)


# ── --r8: the R8 files (CIV-2 and CIV-4b) ──────────────────────────────────
# A test file that names one of these variables, or imports a test helper
# that names one, skips when the variable is unset. CI sets both.
R8_VARS = ("CUSTOMER_CONSOLE_DATABASE_URL", "TENANT_LADDER_DATABASE_URL")
# Task 1856. The same rule for the suites that need a real Redis.
# tests/conftest.py fills the ones of its R8_REDIS_VARS from R8_REDIS_URL.
R8_REDIS_VARS = (
    "AGENT_WRITES_REDIS_URL",
    "DOOR_R8_REDIS_URL",
    "GITHUB_R8_REDIS_URL",
    "HELD_R8_REDIS_URL",
    "LINK_R8_REDIS_URL",
    "SEND_ONCE_REDIS_URL",
    "TENANT_KEYS_REDIS_URL",
)


def r8_files(root: Path = ROOT) -> list[str]:
    """The unit test files that need a real database or a real Redis (R8).

    A file is an R8 file when its text holds ``_DB_GATE``, names an R8
    variable, or names a ``tests/unit/_*.py`` helper that names one. So is a
    file that takes its skip from another test file (``_imported_gate_users``).

    Measured 2026-11-05 on a deploy.yml run with no database: 454 files
    skipped because an R8 variable was unset. ``_DB_GATE`` alone found 348
    of them. This rule found all 454. The helper today is ``_tenant_ladder``,
    which holds the gate for about 290 files that name no variable.
    """
    shared = _texts(sorted((root / TESTS).glob("_*.py")), root)
    helpers = [
        Path(p).stem for p, body in shared.items() if any(v in body for v in (*R8_VARS, *R8_REDIS_VARS))
    ]
    marks = [re.escape(GATE_DB_MARK), *(re.escape(v) for v in (*R8_VARS, *R8_REDIS_VARS))]
    marks += [rf"(?<!\w){re.escape(h)}(?!\w)" for h in helpers]
    found = re.compile("|".join(marks))
    tests = _texts(sorted((root / TESTS).glob("test_*.py")), root)
    # `in` is far faster than the pattern on a whole file, so it goes first (task 6924).
    words = (GATE_DB_MARK, *R8_VARS, *R8_REDIS_VARS, *helpers)
    picked = {t for t, body in tests.items() if any(w in body for w in words) and found.search(body)}
    return sorted(picked | _imported_gate_users(tests, shared, picked, found))


# An import statement starts a line, or it follows a `;` or a `:`.
_IMPORT_STARTS = re.compile(r"(?:^|[;:])\s*(?=(?:from|import)\b)", re.M)


def _imported_words(body: str) -> set[str]:
    """Each word that can name a test file in an import of *body*, and maybe some more.

    It reads from each start to the end of the statement: the line, its continued lines, and
    the lines up to a `)` when a bracket is open. A start inside a text gives needless words,
    and it hides no import, because the next start is read for itself."""
    body = body.lstrip(chr(0xFEFF))  # A byte order mark is no space, so it would hide the first line.
    out: set[str] = set()
    for m in _IMPORT_STARTS.finditer(body):
        opened, at = False, m.end()
        while at < len(body):
            end = body.find("\n", at)
            line = body[at : end if end >= 0 else len(body)]
            at += len(line) + 1
            out.update(w for w in re.findall(r"\w+", line) if w.startswith(("test_", "_")))
            code = line.split("#", 1)[0]
            if "(" in code or ")" in code:
                opened = code.rfind("(") > code.rfind(")")
            if not opened and not code.rstrip().endswith("\\"):
                break
    return out


_SKIPS = re.compile(r"\bskip(?:if)?\(|\bmark\.skip")
# A name of a test file: (path, name).
_Name = tuple[str, str]


def _statements(body: list[ast.stmt]) -> list[ast.stmt]:
    """The statements of a module, with the ones inside a top-level if or try."""
    out: list[ast.stmt] = []
    for node in body:
        out.append(node)
        for part in ("body", "orelse", "finalbody") if isinstance(node, (ast.If, ast.Try)) else ():
            out += _statements(getattr(node, part, []))
        for handler in getattr(node, "handlers", []):
            out += _statements(handler.body)
    return out


class _Names:
    """What one test file or test helper defines and imports."""

    def __init__(self, body: str) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            try:
                self.tree = ast.parse(body.lstrip(chr(0xFEFF)))
            except (SyntaxError, ValueError):
                self.tree = ast.Module(body=[], type_ignores=[])
        self.lines = body.split("\n")  # Not splitlines(): ast counts the real newlines only.
        self.defs: dict[str, list[ast.stmt]] = {}  # Two when an if or a try defines it twice.
        self.names: dict[str, _Name] = {}  # Local name -> the name in the other file.
        self.modules: dict[str, str] = {}  # Local name -> the path of a whole module.
        for node in _statements(self.tree.body):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name):
                        self.defs.setdefault(t.id, []).append(node)
            elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                self.defs.setdefault(node.name, []).append(node)
            elif isinstance(node, ast.Import):
                self.modules |= {
                    a.asname: _test_path(a.name.rsplit(".", 1)[1])
                    for a in node.names
                    if a.asname and a.name.startswith("tests.unit.")
                }
            elif isinstance(node, ast.ImportFrom):
                full = node.module or ""
                if node.level:
                    full = "tests.unit" + (f".{full}" if full else "")
                if full == "tests.unit":
                    self.modules |= {a.asname or a.name: _test_path(a.name) for a in node.names}
                elif full.startswith("tests.unit."):
                    path = _test_path(full.rsplit(".", 1)[1])
                    self.names |= {a.asname or a.name: (path, a.name) for a in node.names}

    def text(self, name: str) -> str:
        out: list[str] = []
        for node in self.defs.get(name, []):
            first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
            out += self.lines[first - 1 : node.end_lineno]
        return "\n".join(out)

    def uses(self, node: ast.AST) -> tuple[set[str], set[_Name]]:
        """The local names, and the names of other files, that *node* uses. A
        fixture is a parameter, or a text (``usefixtures("world")``)."""
        local: set[str] = set()
        other: set[_Name] = set()
        for x in ast.walk(node):
            if isinstance(x, ast.Name):
                local.add(x.id)
            elif isinstance(x, ast.arg):
                local.add(x.arg)
            elif isinstance(x, ast.Constant) and isinstance(x.value, str):
                local.add(x.value)
            elif isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id in self.modules:
                other.add((self.modules[x.value.id], x.attr))
        return local, other | {self.names[n] for n in local if n in self.names}


def _test_path(module: str) -> str:
    return f"{TESTS.as_posix()}/{module}.py"


class _Gates:
    """Finds the names of the test files that skip for an R8 reason."""

    def __init__(
        self, tests: dict[str, str], shared: dict[str, str], picked: set[str], found: re.Pattern[str]
    ) -> None:
        self.texts = texts = {**shared, **tests}
        self.found = found
        self.files: dict[str, _Names] = {}
        self.read: dict[_Name, tuple[bool, bool, set[_Name]]] = {}
        self.gate: dict[_Name, bool] = {}
        # A file that names no R8 mark, and names no file that can hold a gate, holds none.
        # Nobody parses it, because a parse of each test file is slow.
        self.may_hold = {p for p, body in texts.items() if p in picked or (p not in tests and found.search(body))}
        near_of = {
            p: {_test_path(m) for m in re.findall(r"\btest_\w+|(?<=[. ])_\w+", body)} & texts.keys() - {p}
            for p, body in texts.items()
            if p not in self.may_hold and ("tests.unit" in body or "from ." in body)
        }
        while more := {p for p, near in near_of.items() if p not in self.may_hold and near & self.may_hold}:
            self.may_hold |= more

    def names_of(self, path: str) -> _Names:
        if path not in self.files:
            self.files[path] = _Names(self.texts[path])
        return self.files[path]

    def _read(self, key: _Name) -> tuple[bool, bool, set[_Name]]:
        """(its text names an R8 mark, its text skips, the names that it uses)."""
        if key not in self.read:
            path, name = key
            self.read[key] = (False, False, set())
            mod = self.names_of(path) if path in self.may_hold else None
            if mod and name in mod.defs:
                text = mod.text(name)
                below: set[_Name] = set()
                for node in mod.defs[name]:
                    local, other = mod.uses(node)
                    below |= other | {(path, n) for n in local if n in mod.defs}
                self.read[key] = (bool(self.found.search(text)), bool(_SKIPS.search(text)), below)
            elif mod and name in mod.names:
                self.read[key] = (False, False, {mod.names[name]})
        return self.read[key]

    def below(self, key: _Name) -> set[_Name]:
        """*key* and each name that it reaches, over any number of files."""
        seen, todo = {key}, [key]
        while todo:
            more = self._read(todo.pop())[2] - seen
            seen |= more
            todo += more
        return seen

    def is_gate(self, key: _Name) -> bool:
        """True when *key* reaches a name that skips, and that name reaches an R8 mark."""
        if key not in self.gate:
            self.gate[key] = any(
                self._read(k)[1] and any(self._read(m)[0] for m in self.below(k)) for k in self.below(key))
        return self.gate[key]

    def used_by(self, path: str) -> bool:
        """True when the file takes a gate from another file.

        A mark, a test and an ``autouse`` fixture act when the file imports
        them. Any other name acts only when the file uses it."""
        if path not in self.may_hold or not self._may_import_a_gate(self.texts[path]):
            return False
        mod = self.names_of(path)
        for alias, there in mod.modules.items():
            attrs = set(re.findall(rf"\b{re.escape(alias)}\.(\w+)", self.texts[path]))
            if any(self.is_gate((there, attr)) for attr in attrs):
                return True
        gates = {name: key for name, key in mod.names.items() if self.is_gate(key)}
        if any(self._acts_alone(name, key) for name, key in gates.items()):
            return True
        return bool(gates) and bool(gates.keys() & mod.uses(mod.tree)[0])

    def _may_import_a_gate(self, body: str) -> bool:
        """False only when no import of *body* can bring a gate (task 6924).

        A parse of each of 600 files took 9 s. The file must import from a file that can hold
        a gate, and it must spell the name of that gate anywhere in its text."""
        near = {_test_path(w) for w in _imported_words(body)} & self.may_hold
        words = set(re.findall(r"\w+", body)) if near else set()
        for p in near:
            mod = self.names_of(p)
            if any(self.is_gate((p, n)) for n in words & (mod.defs.keys() | mod.names.keys())):
                return True
        return False

    def _acts_alone(self, name: str, key: _Name) -> bool:
        if name == "pytestmark" or name.startswith(("test_", "Test")):
            return True
        return key[0] in self.may_hold and "autouse=True" in self.names_of(key[0]).text(key[1])


def _imported_gate_users(
    tests: dict[str, str], shared: dict[str, str], picked: set[str], found: re.Pattern[str]
) -> set[str]:
    """The test files that skip through a gate of ANOTHER test file (task 6892).

    ``from tests.unit.test_x import pytestmark`` skips the whole file, and the
    file names no R8 mark. On 2026-12-26 one such file was not in the list, so
    each batch of main was red until a docstring named the variable.

    A gate is a name that skips for an R8 reason: a ``skipif`` mark, a function
    that calls ``pytest.skip``, or a class or a fixture that uses one of these.
    A name that only holds text or a helper is no gate, so an import of it adds
    nothing to the release. This follows an import over any number of files, and
    through the ``tests/unit/_*.py`` helpers (*shared*). It reads no star import
    and no ``import tests.unit.test_x`` without ``as``: the tree has none, and
    ``ci_unit_guard.py r8-covered`` reports a skip that this misses."""
    gates = _Gates(tests, shared, picked, found)
    return {t for t in tests if t not in picked and gates.used_by(t)}


def r8_gate_files(root: Path = ROOT) -> list[str]:
    """The R8 files that deploy.yml's R8 gate runs: no PROCESS fence.

    A process fence is advisory, so it must not hold a release. pytest's
    ``--ignore`` does not drop a file that is named on the command line
    (pytest 9.1, measured 2026-11-05), so the list leaves them out.
    """
    import fences  # scripts/fences.py, standard library only

    data = fences.load() if root == ROOT else json.loads(
        (root / "tests" / "fences.json").read_text(encoding="utf-8")
    )
    process = set(data["python"]["process"])
    return [p for p in r8_files(root) if p not in process]


def gate_changed_files(base: str, root: Path = ROOT) -> list[str]:
    """The files of ``git diff BASE...HEAD``. CI has no untracked files.

    ``--no-renames``: a rename then lists the old path too, so the tests that
    import the old module are still selected."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", f"{base}...HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted(n.strip().replace("\\", "/") for n in out.stdout.splitlines() if n.strip())


def _git_text(args: list[str], root: Path) -> str:
    out = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True,
        encoding="utf-8", errors="replace",
    )
    return out.stdout


def gate_diff(base: str, root: Path = ROOT, head: str = "HEAD") -> str:
    """The zero-context diff of the two flag files, for `_flag_additions`."""
    return _git_text(
        ["diff", "-U0", "--no-renames", f"{base}...{head}", "--", *FLAG_FILES], root
    )


def _show_or_empty(ref: str, path: str, root: Path) -> str:
    """The text of `path` at `ref`, or "" when it is not there. An empty
    text does not parse, so `fence_change` then goes FULL."""
    try:
        return _git_text(["show", f"{ref}:{path}"], root)
    except subprocess.CalledProcessError:
        return ""


def gate_flag_texts(base: str, root: Path = ROOT, head: str = "HEAD") -> dict[str, tuple[str, str]]:
    """Map each flag file, and tests/fences.json, to (text at the merge base,
    text at head)."""
    mb = _git_text(["merge-base", base, head], root).strip()
    # `_show_or_empty`: a branch whose merge base predates flag_registry.py (PR 2380)
    # has no such file there, and `git show` would raise. The diff then shows the
    # registry as a "new file", and `_flag_additions` refuses an empty text, so the verdict is FULL.
    out = {f: (_show_or_empty(mb, f, root), _show_or_empty(head, f, root)) for f in FLAG_FILES}
    out[FENCES_JSON] = (_show_or_empty(mb, FENCES_JSON, root), _show_or_empty(head, FENCES_JSON, root))
    return out


def _fence_entries(text: str) -> set[tuple[str, str]]:
    """Each string of each list in tests/fences.json, as (key path, string).

    The `_comment` keys are skipped. Any other shape (a scalar, a list of
    non-strings, a top level that is no object) raises ValueError, and the
    caller goes FULL."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("the top level is no object")
    out: set[tuple[str, str]] = set()

    def walk(node: object, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k != "_comment":
                    walk(v, f"{path}/{k}")
        elif isinstance(node, list) and all(isinstance(s, str) for s in node):
            out.update((path, s) for s in node)
        else:
            raise ValueError(f"{path} is neither an object nor a list of strings")

    walk(data, "")
    return out


def fence_change(changed: list[str], texts: dict | None) -> tuple[list[str], set[str]]:
    """(FULL reasons, test files to select) for an edit of tests/fences.json.

    A parsed edit selects each Python path that it adds to or removes from a list, and the
    guard's own tests (FENCE_GUARD_TESTS). Fail closed: a file that does not
    parse, a shape that this rule cannot read, or no base text gives a reason."""
    if FENCES_JSON not in changed:
        return [], set()
    try:
        base, head = (texts or {})[FENCES_JSON]
        before, after = _fence_entries(base), _fence_entries(head)
    except (KeyError, TypeError, ValueError) as exc:
        return [f"{FENCES_JSON}: cannot read the change ({exc!r})"], set()
    # A removal selects the file too. It is still on disk, and the release R8
    # gate would fail on a suite that left a list but still runs there. A file
    # that is gone drops out later, and the guard's tests stay.
    moved = {s for _, s in after ^ before if s.endswith(".py")}
    return [], moved | set(FENCE_GUARD_TESTS)


_LITERAL_OPS = (ast.Add, ast.Sub, ast.Mult, ast.USub, ast.UAdd)
# An annotation of a plain field: `str`, `int | None`, `Literal["a", "b"]`. No call.
_TYPE_NODES = (
    ast.Name, ast.Attribute, ast.Subscript, ast.Constant, ast.Tuple, ast.List,
    ast.BinOp, ast.BitOr, ast.Load,
)


def _literal(node: ast.expr | None) -> bool:
    """True for a constant, a signed number, constant arithmetic (``2 * 1024``),
    or a list, tuple, set or dict of these. Such a value runs no code."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp):
        return isinstance(node.op, _LITERAL_OPS) and _literal(node.operand)
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, _LITERAL_OPS) and _literal(node.left) and _literal(node.right)
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        return all(_literal(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(_literal(k) for k in node.keys) and all(_literal(v) for v in node.values)
    return False


def _plain_field(st: ast.AnnAssign) -> bool:
    """True when a new field runs no code (CIV-33c-1 review round 2, P3).

    The default is a literal, or ``Field(...)`` with literal arguments only.
    ``Settings()`` fails for a field with no default when its variable is
    unset. The annotation is a plain type, with no call in it."""
    v = st.value
    if v is None or not all(isinstance(n, _TYPE_NODES) for n in ast.walk(st.annotation)):
        return False
    if isinstance(v, ast.Call):
        return (
            isinstance(v.func, ast.Name)
            and v.func.id == "Field"
            and all(_literal(a) for a in v.args)
            and all(k.arg is not None and _literal(k.value) for k in v.keywords)
        )
    return _literal(v)


# The lists of flag names in flag_registry.py. Each is one string of names (task 4086).
_FLAG_LISTS = ("OWNER_ONLY_FLAGS", "NO_WILDCARD_FLAGS", "WILDCARD_OFF_UNDER_SIGNUP")


def _changed_lines(diff: str) -> dict[str, tuple[list[int], list[int]]]:
    """File -> (line numbers removed from the base, line numbers added in the head)."""
    out: dict[str, tuple[list[int], list[int]]] = {}
    current = ""
    for line in diff.splitlines():
        if line.startswith("diff --git"):
            current = line.rsplit(" b/", 1)[-1]
            out.setdefault(current, ([], []))
        elif m := re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line):
            for side, no, count in zip(out[current], m.group(1, 3), m.group(2, 4), strict=True):
                side += range(int(no), int(no) + int(count or 1))
    return out


def _flag_classes(tree: ast.Module) -> list[ast.ClassDef]:
    # `FlagRegistry` holds the per-org flags that `Settings` extends (PR 2380).
    return [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name in ("Settings", "FlagRegistry")]


def _fields(tree: ast.Module) -> list[ast.AnnAssign]:
    return [
        st for c in _flag_classes(tree) for st in c.body
        if isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name)
    ]


def _cut_settings(base: ast.Module, head: ast.Module) -> list[str] | None:
    """Cut from both trees what a flag change may differ in, and return the names of it:
    each NEW plain field of the head, and each name in or out of a list of _FLAG_LISTS."""
    old = {st.target.id for st in _fields(base)}
    fresh = [st for st in _fields(head) if st.target.id not in old]
    names = [st.target.id for st in fresh]
    if len(set(names)) < len(names) or "model_config" in names or not all(map(_plain_field, fresh)):
        return None
    for c in _flag_classes(head):
        c.body = [st for st in c.body if st not in fresh]
    lists: list[dict[str, set[str]]] = []
    for tree in (base, head):
        found: dict[str, set[str]] = {}
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") in _FLAG_LISTS:
                texts = [n for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
                if len(texts) != 1:
                    return None
                found[node.target.id] = set(texts[0].value.split())
                texts[0].value = ""
        lists.append(found)
    for name in lists[0].keys() & lists[1].keys():
        names += lists[0][name] ^ lists[1][name]
    return names


def _cut_guard(base: ast.Module, head: ast.Module) -> list[str] | None:
    """As `_cut_settings`, for each new name in a PLATFORM_ENV_* literal."""

    def literals(tree: ast.Module) -> list[ast.Set | ast.Tuple | ast.List]:
        return [
            sub
            for node in tree.body
            if isinstance(node, ast.AnnAssign | ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id.startswith("PLATFORM_ENV_")
                for t in (node.targets if isinstance(node, ast.Assign) else [node.target])
            )
            for sub in ast.walk(node)
            if isinstance(sub, ast.Set | ast.Tuple | ast.List)
        ]

    old = {e.value for s in literals(base) for e in s.elts if isinstance(e, ast.Constant)}
    names: list[str] = []
    for s in literals(head):
        fresh = [
            e for e in s.elts
            if isinstance(e, ast.Constant) and isinstance(e.value, str)
            and e.value not in old and _GUARD_FLAG.fullmatch(e.value)
        ]
        names += [e.value for e in fresh]
        s.elts = [e for e in s.elts if e not in fresh]
    return names


def _beside(lines: list[int], tree: ast.Module, guard: bool) -> set[str]:
    """The flag that each changed line belongs to: the first one that ends on the line or
    after it. A comment block of flag_registry.py sits above its field."""
    if guard:
        ends = [(n.end_lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant)
                and isinstance(n.value, str) and _GUARD_FLAG.fullmatch(n.value)]
    else:
        ends = [(st.end_lineno, st.target.id) for st in _fields(tree)]
    ends.sort()
    return {name for no in lines for name in [next((n for end, n in ends if end >= no), None)] if name}


def _flag_additions(
    changed: list[str], diff: str | None, texts: dict[str, tuple[str, str]] | None = None
) -> tuple[list[str], list[str]] | None:
    """(the flags that changed, the flags with a changed comment) of a flag-only change of
    FLAG_FILES, or None when the change is anything else.

    The base and the head of each changed flag file must have the same syntax tree, but for:
    - a NEW plain field of ``class Settings`` or ``class FlagRegistry`` (`_plain_field`),
    - a name in or out of a list of `_FLAG_LISTS`,
    - a new name in a PLATFORM_ENV_* literal of env_guard.py.
    Another mode of a file goes FULL. A comment or a line break is not in the tree. It counts for the flag that it stands beside, because a
    test can read the comment of a flag. No code does. A text that does not parse raises, and the gate goes
    FULL. Another changed file does not matter here: it has its own rules (task 3073).
    """
    touched = [c for c in changed if c in FLAG_FILES]
    if not diff or not touched or not texts or re.search(r"^old mode ", diff, re.MULTILINE):
        return None
    lines = _changed_lines(diff)
    flags: set[str] = set()
    notes: set[str] = set()
    for path in touched:
        if path not in texts or path not in lines or not all(texts[path]):
            return None
        guard = path.endswith("env_guard.py")
        base, head = (ast.parse(x) for x in texts[path])
        beside = _beside(lines[path][0], base, guard) | _beside(lines[path][1], head, guard)
        names = (_cut_guard if guard else _cut_settings)(base, head)
        if names is None or ast.dump(base) != ast.dump(head):
            return None
        flags |= set(names)
        notes |= beside
    return sorted(flags), sorted(notes - flags)


def _flag_tests(needles: list[str], tests: dict[str, str]) -> set[str]:
    """Tests that name an added flag, plus the settings and env_guard tests."""
    picked: set[str] = set()
    for t, body in tests.items():
        stem = t.rsplit("/", 1)[-1]
        named = any(n in body or n.lower() in body or n.upper() in body for n in needles)
        # `model_fields`: a test that walks every Settings field.
        by_name = "settings" in stem or "env_guard" in stem or "flag_registry" in stem
        if by_name or any(w in body for w in ("env_guard", "flag_registry", "model_fields")) or named:
            picked.add(t)
    return picked


def _full_reason(path: str) -> str | None:
    name = path.rsplit("/", 1)[-1]
    if name == "conftest.py":
        return f"{path}: a conftest.py can change every test"
    if path.startswith("tests/") and name.startswith("_"):
        return f"{path}: a shared test helper"
    if path in GATE_FULL_NAMES or path.startswith(GATE_FULL_PREFIXES):
        return f"{path}: shared config, CI or the DB seam"
    if path in FLAG_FILES:
        return f"{path}: the shared settings, FULL unless the diff only adds a flag"
    if path in ACB_COMMON_SEAMS:
        return f"{path}: an acb_common seam (the DB, tenancy, RLS or the Redis prefix)"
    return None


def _safety_fences(root: Path) -> list[str]:
    import fences  # scripts/fences.py, standard library only

    data = fences.load() if root == ROOT else json.loads(
        (root / "tests" / "fences.json").read_text(encoding="utf-8")
    )
    return [p for p in data["python"]["safety"] if (root / p).is_file()]


_APP_ENTRY = re.compile(r"^\s*\w+ = FastAPI\(", re.MULTILINE)


def _forward_closure(entry: str, modmap: dict[str, tuple[str, bool]]) -> set[str]:
    """Every source module that `entry` imports, directly or not."""
    seen = {entry}
    todo = [entry]
    while todo:
        m = todo.pop()
        body, is_pkg = modmap[m]
        for n in imports(body, m, is_pkg):
            parts = n.split(".")
            for i in range(1, len(parts) + 1):
                d = ".".join(parts[:i])
                if d in modmap and d not in seen:
                    seen.add(d)
                    todo.append(d)
    return seen


def app_entry_tests(
    mods: set[str], sources: dict[str, str], tests: dict[str, str], root: Path
) -> set[str]:
    """Tests that import an app entry module (one with a FastAPI app) that reaches a
    changed module. They drive the real app, so a change below it can break them,
    however many levels it sits down. `select` expands one level only.

    Review round 2. A test helper that builds an app (``_crm_app.crm_app()``) is an
    entry too. A test can import an entry by its leaf (``from gateway import main``),
    so the match reads the imports of the test, not its text."""
    modmap: dict[str, tuple[str, bool]] = {}
    entries: dict[str, set[str]] = {}  # entry -> each name a test can import it by
    for path, body in sources.items():
        name = module_name(path, root)
        if not name:
            continue
        modmap[name] = (body, path.endswith("__init__.py"))
        if _APP_ENTRY.search(body):
            entries[name] = {name, *module_names(path, root)}
    hit = {n for e, names in entries.items() if mods & _forward_closure(e, modmap) for n in names}
    leaves = {n.rsplit(".", 1)[-1] for n in hit}
    # Every import of `a.b.leaf` spells "leaf", so the text test drops no importer.
    return {
        t for t, body in tests.items() if any(lf in body for lf in leaves) and imports(body) & hit
    }


# `from test_x import y` or `import _helper`, after a test puts tests/unit on sys.path.
_BARE_IMPORT = re.compile(r"^\s*(?:from|import)\s+(?:test_|_\w)", re.MULTILINE)


def close_over_test_imports(
    picked: set[str], tests: dict[str, str], helpers: dict[str, str] | None = None
) -> set[str]:
    """Add each test file that imports a picked test file, until nothing new joins.

    A test module that holds fixtures is imported by other tests, and those by more.
    Review round 2. A test helper (``tests/unit/_x.py``) can sit between two tests,
    so the walk passes through it, and only test files come out. A test can put
    tests/unit on sys.path and import another by its bare stem (``from test_x
    import y``), so the stem is a name too."""
    helpers = helpers or {}
    files = {**helpers, **tests}
    by_name: dict[str, str] = {}
    for f in files:
        by_name[".".join(Path(f).with_suffix("").parts)] = f
        by_name[Path(f).stem] = f
    users: dict[str, set[str]] = {}
    for f, body in files.items():
        if "tests.unit" not in body and not _BARE_IMPORT.search(body):
            continue
        for n in imports(body):
            u = by_name.get(n)
            if u and u != f:
                users.setdefault(u, set()).add(f)
    out = set(picked)
    todo = list(picked)
    while todo:
        for u in users.get(todo.pop(), ()):
            if u not in out:
                out.add(u)
                todo.append(u)
    return out - set(helpers)


def static_reasons(changed: list[str], needles: tuple[list[str], list[str]] | None) -> list[str]:
    """The FULL reasons that need no import index. A flag-only diff has no reason
    for the FLAG_FILES."""
    return [
        r
        for c in changed
        if needles is None or c not in FLAG_FILES
        if (r := _full_reason(c))
    ]


def hub_reasons(mods: set[str], test_users: dict[str, set[str]], n_tests: int) -> list[str]:
    """A module that more than HUB_CEILING_SHARE of the test files import goes FULL.

    The ceiling is never below HUB_LIMIT. Below that line a module is no hub,
    as on main. Without the floor, a small tree (a test fixture repo) has a
    ceiling of 0, and every changed module goes FULL. The CIV-32 repair test
    found it (PR 2205). On the real tree the ceiling is 360 (1804 test files,
    2026-11-14)."""
    ceiling = max(HUB_LIMIT, int(n_tests * HUB_CEILING_SHARE))
    return [
        f"{m}: {len(test_users.get(m, set()))} test files import it, more than {ceiling} "
        f"({HUB_CEILING_SHARE:.0%} of the test files)"
        for m in sorted(mods)
        if len(test_users.get(m, set())) > ceiling
    ]


def _load_imports(body: str, module: str | None, is_package: bool) -> set[str]:
    """The names that a module imports when it loads, with all their prefixes.

    An import inside a def runs only when the function runs, so it does not
    count. A class body, and an ``if`` or a ``try`` at the top, run at load, so
    they count. A file that does not parse gives every name that `imports` finds.
    Cached by the text of the file, as `imports` is.
    """
    return set(_load_imports_cached(body, module, is_package))


@functools.cache
def _load_imports_cached(body: str, module: str | None, is_package: bool) -> frozenset[str]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(body.lstrip(chr(0xFEFF)))
    except (SyntaxError, ValueError):
        return frozenset(imports(body, module, is_package))
    names: set[str] = set()
    todo = list(ast.iter_child_nodes(tree))
    while todo:
        node = todo.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mod = _resolve(node, module, is_package)
            if mod:
                names.add(mod)
                names |= {f"{mod}.{a.name}" for a in node.names if a.name != "*"}
        todo.extend(ast.iter_child_nodes(node))
    out: set[str] = set()
    for n in names:
        parts = n.split(".")
        out |= {".".join(parts[: i + 1]) for i in range(len(parts))}
    return frozenset(out)


@functools.cache
def _tokens(body: str) -> frozenset[str]:
    """Each word of a file. An import of ``a.b.leaf`` in any form holds the word
    ``leaf``, so a file without it cannot import the module."""
    return frozenset(re.findall(r"\w+", body))


class LoadGraph:
    """The imports of each source module, inside functions too (CIV-33c-3 fix
    rounds 1 and 2).

    Fix round 2 counts an import inside a function. A function that runs during
    a test imports its module then. `test_routing_eval.py` builds the
    orchestrator agent, and `orchestrator/agents.py` imports `guide_tools`
    inside functions. So a change to `guide_flags` broke 11 of its tests, and
    the load-time walk of fix round 1 did not reach them (the verifier,
    2026-11-14). An import is what `imports` reads, a quoted dotted name too.

    The walk also reads ``scripts/``. 19 test files load a script by its path
    (`path_load_tests`), and some scripts import acb_common or the gateway
    (``gen_shell_manifests.py``, ``backfill_studio_num_f8.py``).

    A file is parsed only when it holds the last name of a module that the walk
    needs, and only once."""

    def __init__(self, sources: dict[str, str], root: Path) -> None:
        scripts = sorted(p for p in (root / "scripts").rglob("*.py") if "node_modules" not in p.parts)
        self.sources = {**_texts(scripts, root), **sources}
        self.names: dict[str, tuple[str | None, set[str]]] = {}
        for path in self.sources:
            every = module_names(path, root)
            if every:
                self.names[path] = (module_name(path, root), every)
        self.loads: dict[str, frozenset[str]] = {}

    def reach_paths(self, mods: set[str]) -> tuple[set[str], set[str]]:
        """(``mods`` and each module that imports one of them, at any depth,
        the files of those modules)."""
        reach = set(mods)
        paths = {p for p, (_, every) in self.names.items() if every & reach}
        done: set[str] = set()
        while True:
            leaves = {m.rsplit(".", 1)[-1] for m in reach} - done
            if not leaves:
                return reach, paths
            done |= leaves
            for path, body in self.sources.items():
                if path in self.names and path not in self.loads and leaves & _tokens(body):
                    first = self.names[path][0]
                    self.loads[path] = _imports_cached(body, first, path.endswith("__init__.py"))
            grew = True
            while grew:
                grew = False
                for path, loads in self.loads.items():
                    if path not in paths and loads & reach:
                        paths.add(path)
                        reach |= self.names[path][1]
                        grew = True

    def reach(self, mods: set[str]) -> set[str]:
        return self.reach_paths(mods)[0]

    @staticmethod
    def tests_of(reach: set[str], tests: dict[str, str]) -> set[str]:
        """The test files that import a module of ``reach``, in any function too."""
        leaves = {m.rsplit(".", 1)[-1] for m in reach}
        return {t for t, body in tests.items() if leaves & _tokens(body) and imports(body) & reach}


# A test that loads a source file by its path, with no import (fix round 2).
_PATH_LOAD = re.compile(r"spec_from_file_location|SourceFileLoader|\brun_path\(|\bload_source\(")
_QUOTED_PY = re.compile(r"""["'](?:[^"'\n]*/)?([\w.-]+\.py)["']""")


def path_load_tests(paths: set[str], tests: dict[str, str]) -> set[str]:
    """The test files that load a file of ``paths`` by its path (fix round 2).

    ``spec_from_file_location`` loads ``apps/agents/<agent>/agents.py`` in 79
    test files, and no import names the file. Such a test is a loader when it
    names the path, or quotes the file name with a folder of the path, as
    `_composed_path_readers` reads it. A path that a helper builds, or that a
    glob finds, is not read here. A glob makes the test a scanner, and a
    scanner runs for each Python change."""
    by_name: dict[str, list[str]] = {}
    for p in paths:
        by_name.setdefault(p.rsplit("/", 1)[-1], []).append(p)
    out: set[str] = set()
    for t, body in tests.items():
        if not _PATH_LOAD.search(body):
            continue
        for name in set(_QUOTED_PY.findall(body)) & by_name.keys():
            if any(p in body or _composed_path_readers(p, {t: body}) for p in by_name[name]):
                out.add(t)
                break
    return out


def load_rules(
    mods: set[str], sources: dict[str, str], tests: dict[str, str], root: Path,
    graph: LoadGraph | None = None,
) -> tuple[list[str], set[str]]:
    """(FULL reasons, test files) for the changed acb_common modules (CIV-33c-3
    fix rounds 1 and 2).

    The one-level expansion of `select` missed a test that loads a module
    three or four imports up. A change to `tool_refusals.REFUSED` broke 7
    tests of `test_projects_grant_tools.py`, through `skill_projects` (the
    verifier, 2026-11-14). So each module of ``mods`` selects every test that
    imports it, at any depth, inside a function too (`LoadGraph`). A test
    that loads a file of that reach by its path joins too (`path_load_tests`).
    When more test files load the module than the hub ceiling, it goes FULL.

    An app (a module with a FastAPI app) that imports the module, in its
    lifespan too, is in the reach, so the tests that import the app join.

    The rule covers acb_common only."""
    common = sorted(m for m in mods if m == "acb_common" or m.startswith("acb_common."))
    if not common:
        return [], set()
    graph = graph or LoadGraph(sources, root)
    ceiling = max(HUB_LIMIT, int(len(tests) * HUB_CEILING_SHARE))
    reasons: list[str] = []
    picked: set[str] = set()
    for m in common:
        reach, paths = graph.reach_paths({m})
        loaders = graph.tests_of(reach, tests) | path_load_tests(paths, tests)
        if len(loaders) > ceiling:
            reasons.append(
                f"{m}: {len(loaders)} test files load it, more than {ceiling} "
                f"({HUB_CEILING_SHARE:.0%} of the test files)"
            )
        picked |= loaders
    return reasons, picked


_PLUGIN_FLAG = re.compile(r"""(?:^|[\s"'])-p\s+([A-Za-z_][\w.]*)""", re.M)
_PYTEST11 = re.compile(r"^\[project\.entry-points\.pytest11\]\s*$(.*?)(?=^\[|\Z)", re.M | re.S)


def _plugin_names(root: Path) -> set[str]:
    """The modules that pytest loads as a plugin: a ``-p NAME`` option in a
    pyproject.toml, and a ``pytest11`` entry point of a package. None is in the
    tree today (2026-11-14). The rule keeps a new one from going unseen."""
    names: set[str] = set()
    tomls = [root / "pyproject.toml", *sorted(root.glob("packages/*/pyproject.toml"))]
    tomls += sorted(root.glob("apps/*/*/pyproject.toml"))
    for p in tomls:
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        names |= set(_PLUGIN_FLAG.findall(text))
        for section in _PYTEST11.findall(text):
            names |= set(re.findall(r"""=\s*["']([A-Za-z_][\w.]*)""", section))
    return names


def _is_sys_modules(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "modules"
        and isinstance(node.value, ast.Name)
        and node.value.id == "sys"
    )


def _conftest_names(body: str) -> set[str]:
    """The names that a conftest.py imports, as `imports` reads them, less each
    name that it only looks up in ``sys.modules``.

    ``sys.modules.get("acb_skills.loader")`` loads nothing. It reads a module
    that a test loaded already. `imports` reads the quoted name as an import,
    and the walk then went through the loader to `acb_common.db` (fix round 1).
    Each other quoted name still counts, as a ``pytest_plugins`` entry does."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(body.lstrip(chr(0xFEFF)))
    except (SyntaxError, ValueError):
        return imports(body)
    looked_up: dict[str, int] = {}
    for node in ast.walk(tree):
        key = None
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and _is_sys_modules(node.func.value)
            and node.args
        ):
            key = node.args[0]
        elif isinstance(node, ast.Subscript) and _is_sys_modules(node.value):
            key = node.slice
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            looked_up[key.value] = looked_up.get(key.value, 0) + 1
    for name, n in looked_up.items():
        quoted = (f'"{name}"', f"'{name}'")
        # Only when each quoted copy of the name is a lookup.
        if sum(body.count(q) for q in quoted) == n:
            body = body.replace(quoted[0], '""').replace(quoted[1], "''")
    return imports(body)


def conftest_reach(sources: dict[str, str], root: Path) -> set[str]:
    """The source modules that a conftest.py loads for each unit test (CIV-33c-3).

    The walk starts at each name that a conftest.py imports, inside a fixture
    too, because an autouse fixture runs for each test (`_conftest_names`). A
    test helper that a conftest imports adds each name that it imports, because
    the fixture calls it. From there the walk follows the imports that run when
    a module loads. It does not follow an import inside a function. On
    2026-11-14 the walk reached 56 modules, and 13 of them were in acb_common.
    With the imports inside functions, it reached 772, and 512 of them were in
    the gateway. A pytest plugin (`_plugin_names`) is a start too. No test
    imports it.
    """
    modmap: dict[str, tuple[str, bool, str]] = {}
    for path, body in sources.items():
        for name in module_names(path, root):
            modmap[name] = (body, path.endswith("__init__.py"), path)
    confs = [root / "conftest.py", root / "tests" / "conftest.py"]
    confs += sorted((root / TESTS).rglob("conftest.py"))
    start = {n for n in _plugin_names(root) if n in modmap}
    for c in confs:
        if c.is_file():
            body = c.read_text(encoding="utf-8", errors="replace")
            start |= {n for n in _conftest_names(body) if n in modmap}
    helpers = [m for m in sorted(start) if modmap[m][2].startswith("tests/")]
    while helpers:
        m = helpers.pop()
        body, is_pkg, _ = modmap[m]
        for n in imports(body, m, is_pkg):
            if n in modmap and n not in start:
                start.add(n)
                if modmap[n][2].startswith("tests/"):
                    helpers.append(n)
    seen, todo = set(start), sorted(start)
    while todo:
        m = todo.pop()
        body, is_pkg, _ = modmap[m]
        for n in _load_imports(body, m, is_pkg):
            if n in modmap and n not in seen:
                seen.add(n)
                todo.append(n)
    return seen


def conftest_reasons(mods: set[str], sources: dict[str, str], root: Path) -> list[str]:
    """An acb_common module that a conftest.py loads goes FULL (CIV-33c-3).

    Each test runs it, whatever the test imports, so its importers undercount
    what a change can break. The rule covers acb_common only. The prefix of
    acb_common was FULL before, and other modules keep the rules of main."""
    common = sorted(m for m in mods if m == "acb_common" or m.startswith("acb_common."))
    if not common:
        return []
    reach = conftest_reach(sources, root)
    return [f"{m}: a conftest.py loads it for each test" for m in common if m in reach]


def deleted_reasons(changed: list[str], exists) -> list[str]:
    """A file of acb_common that the diff deletes goes FULL (CIV-33c-3).

    The gate reads the head tree, so the importers of a deleted module may be
    gone from it, and so may its tests. ``--no-renames`` lists the old path of a
    rename, so a rename goes FULL too. ``exists(path)`` says if a path is in
    the head tree."""
    return [
        f"{c}: the diff deletes or renames a file of acb_common"
        for c in changed
        if c.startswith(ACB_COMMON) and not exists(c)
    ]


def data_files(changed: list[str]) -> list[str]:
    """The changed files of acb_common that are not Python and not FULL by name."""
    return [
        c
        for c in changed
        if c.startswith(ACB_COMMON) and not c.endswith(".py") and c not in GATE_FULL_NAMES
    ]


def data_readers(data: list[str], sources: dict[str, str]) -> set[str]:
    """The Python files that read a changed data file of acb_common (CIV-33c-3).

    A module reads its data by a path in a string, so no import names the file.
    A reader names the file (``with_name("connector_list.json")``), or quotes
    its folder (``Path(__file__).parent / "shell"``). The `__init__.py` of a
    sub-package that names neither reads its own files (``studio_templates``).
    A reader of the file name can sit outside acb_common. A test helper is not a
    reader: the tests that name the path of the file are selected by that rule.
    A file that no source reads selects only those tests."""
    package = ACB_COMMON + "acb_common"
    code = {f: b for f, b in sources.items() if f.endswith(".py") and not f.startswith("tests/")}
    out: set[str] = set()
    for path in data:
        parent, _, name = path.rpartition("/")
        folder = parent.rsplit("/", 1)[-1]
        found = {f for f, body in code.items() if name in body}
        if parent != package:
            quoted = (f'"{folder}"', f"'{folder}'")
            found |= {
                f
                for f, body in code.items()
                if f.startswith(ACB_COMMON) and any(q in body for q in quoted)
            }
            init = f"{parent}/__init__.py"
            if not found and init in code:
                found.add(init)
        out |= found
    return out


def _gate(
    changed: list[str], root: Path, diff: str | None = None, texts: dict | None = None
) -> dict:
    needles = _flag_additions(changed, diff, texts)
    reasons = static_reasons(changed, needles)
    fence_reasons, fence_tests = fence_change(changed, texts)
    reasons += fence_reasons
    reasons += deleted_reasons(changed, lambda c: (root / c).is_file())
    tests = _texts(sorted((root / TESTS).glob("test_*.py")), root)
    # The floor: each SAFETY fence, and each scanner for a Python change. A
    # Python file in a Next app skips `select`, but a scanner still reads it.
    # Review round 2, P1: the floor is not a seed of the closure over test
    # imports. With the floor as a seed, that closure picked 784 of 1751 files
    # for a change that two tests import.
    floor = set(_safety_fences(root))
    if any(c.endswith(".py") for c in changed):
        scanners = scanning_tests(tests)
        floor |= scanners - scanners_not_reached(scanners, changed, root)
    floor |= suffix_scanning_tests(changed, tests)
    floor |= chat_text_goldens(changed)
    picked: set[str] = set(fence_tests)
    if needles is not None:
        # The flag files stay out of `select`: their 150 importers are not
        # affected by a new flag. The tests that name a flag are.
        picked |= _flag_tests([*needles[0], *needles[1]], tests)

    py = [
        c
        for c in changed
        if c.endswith(".py")
        and not c.startswith(FRONTEND_APPS)
        and not (needles is not None and c in FLAG_FILES)
    ]
    sources = None
    # CIV-33c-3. A data file of acb_common changes what its reader does, so the
    # reader joins the changed set, with the FULL names of a changed file.
    data = data_files(changed)
    if data:
        sources = _texts(_source_files(root), root)
        readers = sorted(data_readers(data, sources) - set(py))
        reasons += static_reasons(readers, needles)
        py += readers
    # The changed modules, before the readers of a flag join. The conftest rule
    # reads these only, as the static rules do.
    own = {m for c in py for m in module_names(c, root)}
    if needles and needles[0]:
        # The code that reads an added flag joins the changed set, so that
        # `select` covers it, even when it reads the flag with `getattr`.
        sources = _texts(_source_files(root), root)
        lows = [n.lower() for n in needles[0]]
        py += sorted(
            f
            for f, body in sources.items()
            if f.endswith(".py")
            and f not in FLAG_FILES
            and not f.startswith(("tests/", *FRONTEND_APPS))
            and f not in py
            and any(n in body.lower() for n in lows)
        )
    # tests/fences.json is read by `fence_change`. The generic text match below
    # would select every suite that names the file (the R8 self-checks).
    other = [c for c in changed if c not in py and c != FENCES_JSON]
    if py or data:
        # A data file adds the tests that name it by its path or its name.
        picked |= set(select(py + data, root, scanners=False)[0])
    if py:
        # A hub (more than HUB_LIMIT importers) selects its importers, and
        # `select` has done so. It goes FULL only above HUB_CEILING_SHARE.
        sources = sources or _texts(_source_files(root), root)
        mods = {m for c in py for m in module_names(c, root)}
        _, test_users = _import_index(mods, sources, tests, root)
        reasons += hub_reasons(mods, test_users, len(tests))
        loaded = conftest_reasons(own, sources, root)
        reasons += loaded
        # Fix round 1. The load-time rule, for each changed acb_common module
        # that is not FULL by name or by a conftest. A FULL module needs no pick.
        named = {m for c in py if c in ACB_COMMON_SEAMS or c in FLAG_FILES for m in module_names(c, root)}
        rest = own - named - {r.split(":", 1)[0] for r in loaded}
        load_full, load_picked = load_rules(rest, sources, tests, root)
        reasons += load_full
        picked |= load_picked
        # The app-entry rule replaces a FULL run of main's rules: a hub, or a
        # flag diff. Elsewhere main's rules select already, and the rule added
        # about 1,000 s to each such diff (24 main commits, 2026-11-13).
        if (needles and needles[0]) or any(len(test_users.get(m, ())) > HUB_LIMIT for m in mods):
            picked |= app_entry_tests(mods, sources, tests, root)
    # A file that is not Python: tests that name its path. No import tracing.
    for path in other:
        picked |= {t for t, body in tests.items() if path in body}
    if any(c.startswith("infra/postgres/") for c in changed):
        # The release gate's R8 list (CIV-4b), and CIV-3's marks: a suite
        # that names a ladder helper counts too. The union keeps both.
        picked |= set(r8_files(root))
        picked |= {t for t, body in tests.items() if any(m in body for m in R8_MARKS)}
        picked.add("tests/unit/test_migration_prefixes.py")
    if any(c.startswith("infra/customer_console/") for c in changed):
        picked |= {
            t
            for t, body in tests.items()
            if t.rsplit("/", 1)[-1].startswith("test_customer_console_")
            or any(m in body for m in CONSOLE_R8_MARKS)
        }
    helpers = _texts(sorted((root / TESTS).glob("_*.py")), root)
    picked = close_over_test_imports(picked, tests, helpers) | floor
    files = sorted(p for p in picked if (root / p).is_file())
    return {"full": bool(reasons), "files": files, "reasons": reasons}


def gate(
    changed: list[str], root: Path = ROOT, diff: str | None = None, texts: dict | None = None
) -> dict:
    """The PR tier's selection. Any error inside the selector gives full.

    ``diff`` is the zero-context diff of FLAG_FILES, and ``texts`` holds the base and
    head text of each. Without both, there is no flag rule."""
    try:
        return _gate(changed, root, diff, texts)
    except Exception as exc:  # fail open on purpose
        return {"full": True, "files": [], "reasons": [f"selector error: {exc!r}"]}


# A Windows command line holds at most 32,767 characters. CreateProcess fails
# with WinError 206 above it. Stay far below, for the cmd.exe 8,191 case too.
CMD_LIMIT = 7000


def frontend_commands(frontend: list[str], limit: int = CMD_LIMIT) -> list[str]:
    """`vitest related` commands per Next app, each under ``limit`` characters.

    vitest has no argsfile, so a long file list splits into chunks. Each chunk
    runs on its own, and `related` is a union, so the chunks lose nothing."""
    out = []
    for app in FRONTEND_APPS:
        rel = [f[len(app) :] for f in frontend if f.startswith(app)]
        # The web app needs over 4 GB in one `tsc` (task 6684), so it has its own script.
        check = "node scripts/typecheck.mjs" if app == "workbench/control_plane/" else "npx tsc --noEmit"
        head = f"cd {app.rstrip('/')} && {check} && npx vitest related --run"
        chunk: list[str] = []
        size = len(head)
        for f in rel:
            if chunk and size + len(f) + 1 > limit:
                out.append(" ".join([head, *chunk]))
                chunk, size = [], len(head)
            chunk.append(f)
            size += len(f) + 1
        if chunk:
            out.append(" ".join([head, *chunk]))
    return out


def pytest_command(target: list[str], extra: list[str], args_file: Path) -> list[str]:
    """The pytest command. The selection goes in ``args_file``, one argument a
    line (pytest >= 8.2 reads ``@file``), so argv stays short at any size."""
    args_file.write_text("\n".join(target) + "\n", encoding="utf-8")
    return [sys.executable, "-m", "pytest", f"@{args_file}", *extra]


def local_selection(changed: list[str], base: str) -> tuple[list[str], list[str], list[str]]:
    """(test files, FULL reasons, frontend files) from the SAME picker as CI.

    CI runs ``gate`` on ``git diff BASE...HEAD``. Locally the changed set also
    holds uncommitted and untracked files, and the flag and fences.json rules
    read the diff of BASE...HEAD, as CI does. The frontend list is the changed
    files under a Next app, as ``select`` finds them."""
    frontend = [c for c in changed if c.startswith(FRONTEND_APPS)]
    try:
        out = gate(changed, diff=gate_diff(base), texts=gate_flag_texts(base))
    except Exception as exc:  # fail open, as CI does
        out = {"full": True, "files": [], "reasons": [f"selector error: {exc!r}"]}
    return out["files"], (out["reasons"] or ["gate: full"]) if out["full"] else [], frontend


def drop_local_hangs(picked: list[str]) -> list[str]:
    """Remove the known local hangers from a picked list, and print each one."""
    kept = []
    for t in picked:
        if t.replace("\\", "/") in LOCAL_HANGS:
            print(f"skipped (known local hang, CI runs it): {t}")
        else:
            kept.append(t)
    return kept


QUICK_WORKERS = 4


def file_durations(root: Path = ROOT) -> dict[str, float]:
    """Seconds for each test file, summed from .test_durations (CIV-33b keeps it fresh)."""
    out: dict[str, float] = {}
    for node, seconds in json.loads((root / ".test_durations").read_text(encoding="utf-8")).items():
        name = node.split("::", 1)[0]
        out[name] = out.get(name, 0.0) + seconds
    return out


def quick_selection(changed: list[str], root: Path = ROOT) -> list[str]:
    """The changed tests/unit files and the files of tests/red_fences.txt."""
    import red_fences  # scripts/red_fences.py, standard library only

    own = {c for c in changed if c.startswith(TESTS.as_posix()) and Path(c).name.startswith("test_")}
    listed = set(red_fences.read_list(root / "tests" / "red_fences.txt"))
    return sorted(p for p in own | listed if p.endswith(".py") and (root / p).is_file())


def quick_plan(changed: list[str], extra: list[str]) -> tuple[list[str], list[str]]:
    """(files, pytest arguments) for --quick."""
    # pyproject.toml sets -ra, so pytest itself names each skip and its reason.
    print("quick: a skipped test is no check. Read the SKIPPED lines at the end for a missing database or Redis.")
    if not any(a.startswith("--dist") for a in extra):
        extra = ["--dist", "loadfile", *extra]  # one file on one worker, as in pr-check
    if not any(a.startswith(("-n", "--numprocesses")) for a in extra):
        extra = ["-n", str(QUICK_WORKERS), *extra]
    return quick_selection(changed), extra


def parse(ap: argparse.ArgumentParser, argv: list[str] | None) -> tuple[argparse.Namespace, list[str]]:
    args, extra = ap.parse_known_args(argv)
    if args.quick and args.files:
        # A loose value replaces the git diff, and then the changed tests do not run.
        ap.error(
            f"--quick reads the git diff and takes no file: {' '.join(args.files)}. "
            "Give a pytest option in one word, with no `--` before it: -n2, -x."
        )
    return args, extra


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--run", action="store_true", help="run pytest on the selection")
    ap.add_argument(
        "--dry-run", action="store_true", help="with --run: write the argsfile, print the command, run nothing"
    )
    ap.add_argument("--gate", action="store_true", help="print the PR tier selection as JSON")
    ap.add_argument(
        "--r8", action="store_true", help="print the R8 files of the release gate, one a line"
    )
    ap.add_argument(
        "--quick", action="store_true", help="the changed tests and the fences that went red lately"
    )
    ap.add_argument("files", nargs="*", help="changed files (default: the diff against --base)")
    args, extra = parse(ap, argv)

    if args.r8:
        # No fail-open here. deploy.yml stops on an error or an empty list,
        # because pytest with no path runs the whole tree.
        print("\n".join(r8_gate_files()))
        return 0

    if args.gate:
        try:
            changed = [f.replace("\\", "/") for f in args.files] or gate_changed_files(args.base)
            diff = texts = None
            if not args.files:
                diff, texts = gate_diff(args.base), gate_flag_texts(args.base)
            out = gate(changed, diff=diff, texts=texts)
        except Exception as exc:  # fail open on purpose
            out = {"full": True, "files": [], "reasons": [f"selector error: {exc!r}"]}
        print(json.dumps(out))
        return 0

    changed = [f.replace("\\", "/") for f in args.files] or changed_files(args.base)
    # The same picker as pr-check (`--gate`), so local green means CI green.
    # Explicit file arguments have no BASE diff, so they keep the old selector.
    if args.quick:
        picked, extra = quick_plan(changed, extra)
        full, frontend = [], [c for c in changed if c.startswith(FRONTEND_APPS)]
    elif args.files:
        picked, full, frontend = select(changed)
    else:
        picked, full, frontend = local_selection(changed, args.base)

    print(f"{len(changed)} changed files -> {len(picked)} test files")
    for t in picked:
        print(f"  {t}")
    for cmd in frontend_commands(frontend):
        print(f"frontend: {cmd}")
    if full:
        print(f"FULL: {', '.join(full)} changed, so every test can be affected")

    if not args.run:
        return 0
    if full:
        target = [str(TESTS), *(f"--ignore={h}" for h in LOCAL_HANGS)]
    else:
        target = drop_local_hangs(picked)
    if not target:
        print("nothing to run")
        return 0
    timeout = [] if any(a.startswith("--timeout") for a in extra) else [f"--timeout={TEST_TIMEOUT}"]
    with tempfile.TemporaryDirectory() as tmp:
        cmd = pytest_command([*target, "-q", *timeout], extra, Path(tmp) / "pytest_args.txt")
        print(f"pytest command line: {len(' '.join(cmd))} characters, {len(target)} arguments in the argsfile")
        if args.dry_run:
            return 0
        return subprocess.call(cmd, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
