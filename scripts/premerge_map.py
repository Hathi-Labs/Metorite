"""Take the tests out of a merge check that run no changed code (CIV-33g, task 6878).

scripts/premerge_select.py runs the tests that BOTH sides of a merge can affect. Main's side is
often "every test", and then the check runs every test that the import graph reaches from the
pull request. Many of them only import a changed module and run nothing of it.

``narrow`` takes the pick of the gate for one side and keeps a test when the run map of CIV-33g
says that it matters too:

- it ran a function of a changed module. A constant, a class body and a decorator run in an
  import only, and the recorder does not see that. So when such a line changed
  (``runs_on_import``), a test that ran a function of an importer stays as well.
- it names a changed module, or it is a scanner that the change reaches, or a SAFETY fence.
- the map cannot tell: the test is not in it, or it started a child process.
- the gate picks it for the other changed files: a migration, a data file, a new module.

It only takes tests out, so a check is never longer than before. A side that is FULL stays FULL.
A wrong map costs little: pr-check tested the pull request, and main's batch runs every test.

Fence: tests/unit/test_premerge_map.py.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected_tests as at
from ran_map import load  # noqa: F401  (premerge_select reads the map through this module)


def _outside(node: ast.Module | ast.ClassDef) -> list[tuple[str | None, str]]:
    """(the name that a plain new statement binds, text) of each statement. The signatures and
    the bodies of the functions and the docstrings are cut out. No name: a new statement of that kind counts."""
    out = []
    for st in node.body:
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant):
            continue
        binds = None
        if isinstance(st, ast.Import | ast.ImportFrom):
            whence = [getattr(st, "module", None), getattr(st, "level", None)]
            out += sorted((a.asname or a.name, repr([whence, a.name, a.asname])) for a in st.names)
            continue
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            binds = st.targets[0].id
        elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
            binds = st.target.id
        elif isinstance(st, ast.FunctionDef | ast.AsyncFunctionDef):
            # Who calls the function ran it, so its signature needs no importer.
            st.body, st.args, st.returns = [], ast.arguments([], [], None, [], [], None, []), None
            binds = None if st.decorator_list else st.name
        elif isinstance(st, ast.ClassDef):
            binds = None if st.decorator_list else st.name
            st = ast.Tuple([ast.Constant(st.name), *st.bases, *(k.value for k in st.keywords), *st.decorator_list,
                            ast.Constant(repr(_outside(st)))], ast.Load())
        out.append((binds, ast.dump(st)))
    return out


def runs_on_import(base: str, head: str) -> bool:
    """Whether the change reaches code that an import runs and that an importer can see: a constant,
    a class body, a decorator, or a name that is gone. A new plain name does not
    count, because no other module can use it yet. A second binding of an old name does."""
    try:
        old, new = (_outside(ast.parse(text.lstrip("\ufeff"))) for text in (base, head))
    except SyntaxError:
        return True
    names = {binds for binds, _ in old if binds}
    rest = iter(new)

    def is_new(binds: str | None) -> bool:
        return binds is not None and binds not in names

    for _, text in old:
        for binds, now in rest:
            if now == text:
                break
            if not is_new(binds):
                return True
        else:
            return True
    return any(not is_new(binds) for binds, _ in rest)


def importers(paths: list[str], sources: dict[str, str], root: Path) -> set[str]:
    """The source files that import one of these modules, one step up."""
    names = {m for p in paths for m in at.module_names(p, root)}
    leaves = {n.rsplit(".", 1)[-1] for n in names}
    return {
        s for s, body in sources.items()
        if s.endswith(".py") and s not in paths and any(lf in body for lf in leaves)
        and names & at.imports(body, at.module_name(s, root), s.endswith("__init__.py"))
    }


def narrow(
    picked: set[str], files: list[str], ran: dict[str, set[str]], child: set[str],
    refs: tuple[str, str], root: Path = at.ROOT,
) -> set[str]:
    """``picked`` without the tests that the changes of ``files`` cannot reach. ``refs``: the
    commit before and after these changes."""
    known = set().union(*ran.values())
    # The caller adds the readers of the fence list by name, as for `_reach_uncached`.
    mapped = [f for f in files if f in known]
    rest = [f for f in files if f not in known and f != at.FENCES_JSON]
    if not mapped:
        return picked
    tests = at._texts(sorted((root / at.TESTS).glob("test_*.py")), root)
    keep = (picked - set(ran)) | child | set(at._safety_fences(root))
    if rest:
        verdict = at.gate(rest, root)
        if verdict["full"]:
            return picked
        keep |= set(verdict["files"])
    wide = [f for f in mapped if runs_on_import(*(at._show_or_empty(ref, f, root) for ref in refs))]
    code = set(mapped)
    if wide:
        # `scripts/` too: a script can import a changed one.
        sources = at._texts([*at._source_files(root), *sorted((root / "scripts").glob("*.py"))], root)
        code |= importers(wide, sources, root)
    keep |= {t for t in tests if ran.get(t, set()) & code}
    scanners = at.scanning_tests(tests)
    keep |= scanners - at.scanners_not_reached(scanners, files, root)
    keep |= {t for t, body in tests.items() if any(f in body or Path(f).name in body for f in mapped)}
    return picked & keep
