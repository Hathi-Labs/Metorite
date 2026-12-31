"""STU-CAP-1 and STU-ISO-1 (tasks 7349, 7363): no code goes around the gate of a heavy check.

A manifest may take 1 MiB and the files of an app 5 MiB. Their checks are pure Python and
take up to some seconds. The gateway is ONE process, so a check on the event loop holds
each request of each tenant, and a check in a thread still slows each of them. The gates of
``acb_skills.studio_child`` send a large app to a child process. This fence reads the source
of the gateway and of the agent tools:

1. An ``async def`` never CALLS a heavy check, and never passes one to
   ``asyncio.to_thread``. It awaits the gate.
2. An ``async def`` that opens a session and calls a store function with a gate in it runs
   under ``checks_apart`` or ``studio_child.in_session``. Without it, a large app fails closed.

So a NEW route that does heavy work on an app goes through the seam, or this file is red.

The mutations: put ``await asyncio.to_thread(check_manifest, manifest)`` back in
``update_manifest``, or drop ``@checks_apart`` from ``_put_tree``, and a test goes red.
"""

from __future__ import annotations

import ast
import functools
import json
from collections.abc import Iterator
from pathlib import Path

from acb_skills import studio_child
from gateway.studio import packages_store

ROOT = Path(__file__).resolve().parents[2]
TREES = (ROOT / "apps/services/gateway/gateway", ROOT / "packages/acb_skills/acb_skills")
HEAVY = {"check_manifest", "check_draft_files", "check_files", "_check_publishable",
         "revision_diff", "join_checked", "join_folder", "_join_checked", "validate_manifest",
         "screen_import_problems",
         # STU-CAP-4: the count and the reasons of a refusal read the whole app too.
         "_files_size", "manifest_size", "_limit_problem", "_manifest_over", "_hidden_problems",
         "_too_many_files"}
#: The store functions that await a gate, by the source. The test below keeps it whole.
GATED = {"add_org_object", "check_rollback", "create_package", "ensure_system_package",
         "make_live", "merge_module_files", "persist_member_repair", "persist_repair",
         "persist_tool", "publish_version", "revert_to_revision", "rollback",
         "save_draft_files", "save_draft_tree", "update_manifest"}
#: An ``async def`` that calls a heavy check, and why no large app reaches it. Never add one
#: that reads a STORED manifest: such a manifest holds up to 1 MiB.
SMALL = {
    ("studio_tools.py", "studio_draft"): "the skeleton of a new app",
    ("studio_tools.py", "_checked"): "_too_big refuses over 24,000 characters first",
    ("studio_tools.py", "studio_outline"): "_too_big refuses over 24,000 characters first",
}
#: A caller of a gated store function with no replay, and why its check is always small.
SYSTEM = {("own_modules.py", "add_org_object"), ("prices.py", "ensure_system_package"),
          ("products.py", "ensure_system_package")}


def _name(node: ast.expr) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _heavy_calls(source: str) -> list[tuple[str, str, int]]:
    """Each heavy check that an ``async def`` calls, or gives to a thread. A lambda and a
    nested ``def`` of it count too, because a thread runs them."""
    found: list[tuple[str, str, int]] = []

    def walk(node: ast.AST, owner: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.AsyncFunctionDef):
                walk(child, child.name)
                continue
            if owner and isinstance(child, ast.Call):
                names = [_name(child.func)]
                if names[0] in ("to_thread", "run_in_executor", "partial"):
                    names += [_name(a) for a in child.args]
                gate = isinstance(child.func, ast.Attribute) and (
                    _name(child.func.value) == "studio_child")
                found.extend((owner, n, child.lineno) for n in names if n in HEAVY and not gate)
            walk(child, owner)

    walk(ast.parse(source), None)
    return found


@functools.cache
def _sources() -> tuple[tuple[Path, str], ...]:
    return tuple((p, p.read_text(encoding="utf-8")) for tree in TREES
                 for p in sorted(tree.rglob("*.py"))
                 # The mail routes have a ``check_draft_files`` of their own, for attachments.
                 if p.name != "studio_child.py" and "email" not in p.relative_to(tree).parts)


def test_no_async_function_goes_around_the_gate():
    found = {(p.name, owner): name for p, source in _sources()
             if any(h in source for h in HEAVY) for owner, name, _ in _heavy_calls(source)}
    assert found.keys() - SMALL.keys() == set(), found
    assert SMALL.keys() - found.keys() == set(), "drop the entry that no code needs"


def _callers(source: str) -> Iterator[tuple[str, str, bool]]:
    """Each call ``<store>.<gated>(...)`` as ``(function, gated, covered)``. A function is
    covered by its decorator, and a call inside ``in_session(...)`` by that."""

    def walk(node: ast.AST, owner: ast.AsyncFunctionDef | None,
             inside: bool = False) -> Iterator[tuple[str, str, bool]]:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.AsyncFunctionDef):
                yield from walk(child, child)
                continue
            if (owner and isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                    and child.func.attr in GATED
                    and _name(child.func.value) in ("store", "packages_store")):
                covered = (any(_name(d) in ("checks_apart", "apart") for d in owner.decorator_list)
                           or inside)
                yield owner.name, child.func.attr, covered
            yield from walk(child, owner, inside or (
                isinstance(child, ast.Call) and _name(child.func) == "in_session"))

    yield from walk(ast.parse(source), None)


def test_each_owner_of_a_session_runs_its_large_checks_outside_it():
    calls = [(p.name, *c) for p, source in _sources() if any(g in source for g in GATED)
             for c in _callers(source)]
    bare = {(file, gated) for file, _, gated, covered in calls if not covered}
    # Each of the last two gets the session of its caller, which is covered.
    given = {("packages.py", "create_package"), ("backups.py", "check_rollback")}
    assert bare == SYSTEM | given, calls
    assert {gated for _, _, gated, _ in calls} == GATED, "each writer has a caller here"


def test_each_caller_of_the_one_create_is_covered():
    """``_create_checked`` gets the session of its caller, so its caller is covered."""
    path = TREES[0] / "routes/studio/packages.py"
    callers = [n for n in ast.parse(path.read_text(encoding="utf-8")).body
               if isinstance(n, ast.AsyncFunctionDef) and any(
                   isinstance(c, ast.Call) and _name(c.func) == "_create_checked"
                   for c in ast.walk(n))]
    assert len(callers) == 3
    for fn in callers:
        assert "checks_apart" in [_name(d) for d in fn.decorator_list], fn.name


def test_the_list_of_the_gated_writers_is_whole():
    source = Path(packages_store.__file__).read_text(encoding="utf-8")
    tops = {n.name: n for n in ast.parse(source).body if isinstance(n, ast.AsyncFunctionDef)}
    gated = {name for name, fn in tops.items() if any(
        isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
        and _name(c.func.value) == "studio_child" for c in ast.walk(fn))}
    while True:
        more = {name for name, fn in tops.items() if name not in gated and any(
            isinstance(c, ast.Call) and _name(c.func) in gated for c in ast.walk(fn))}
        if not more:
            break
        gated |= more
    assert {n for n in gated if not n.startswith("_")} == GATED


def test_the_manifest_of_a_system_package_is_small():
    """So the CRM routes of :data:`SYSTEM` need no replay. The objects of an org go
    through ``_merged_text``, which checks the size only."""
    for doc in packages_store.SYSTEM_MANIFESTS.values():
        assert not studio_child.needs_child(2 * len(json.dumps(doc).encode()))


def test_the_reader_sees_a_direct_call_and_a_thread_and_takes_a_gate():
    direct = "async def save(m):\n    return store.check_manifest(m)\n"
    thread = "async def save(m):\n    return await asyncio.to_thread(store.check_manifest, m)\n"
    hidden = "async def save(m):\n    return await asyncio.to_thread(lambda: check_manifest(m))\n"
    gate = "async def save(m):\n    return await studio_child.manifest(m)\n"
    for bad in (direct, thread, hidden):
        assert _heavy_calls(bad) == [("save", "check_manifest", 2)]
    assert _heavy_calls(gate) == []
    bare = "async def put():\n    async with s() as db:\n        await store.update_manifest(db)\n"
    assert list(_callers(bare)) == [("put", "update_manifest", False)]
    assert list(_callers("@checks_apart\n" + bare)) == [("put", "update_manifest", True)]
    held = ("async def put():\n    await studio_child.in_session(\n"
            "        org, lambda db: store.update_manifest(db))\n")
    assert list(_callers(held)) == [("put", "update_manifest", True)]
