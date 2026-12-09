"""FS-5a (task 5851): the one setup of a pgvector ANN read, and its source fence.

Under FORCE RLS the tenant policy runs AFTER the vector index scan, and so do
the other filters of a read. ``acb_common.vector_scan.set_iterative_scan``
turns on the iterative scan, so the scan reads on until the filtered LIMIT is
met. ``docs/rls_and_indexes.md`` holds the rule and the R8 measurement.

* The statement: one ``DO`` block, each setting LOCAL in its own exception
  block, with the measured numbers, and no session-level ``SET``.
* The source fence: each function under ``apps/`` and ``packages/`` that runs
  a statement with a pgvector distance operator calls the helper on the same
  session, in the same block, before that statement. Or it sits in
  :data:`NOT_ANN` with its reason.

The R8 twin is ``test_vector_scan_r8.py``.
"""

from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path
from typing import Any

import pytest
from acb_common import vector_scan

ROOT = Path(__file__).resolve().parents[2]
SCAN_ROOTS = ("apps", "packages")

#: The pgvector distance operators: cosine, L2, inner product and L1.
OPS = ("<=>", "<->", "<#>", "<+>")
HELPER = "set_iterative_scan"

#: The calls that send a statement: SQLAlchemy and asyncpg.
RUN_ATTRS = frozenset({
    "execute", "executemany", "exec_driver_sql", "scalar", "scalars", "stream",
    "stream_scalars", "fetch", "fetchrow", "fetchval"})

_GW = "apps/services/gateway/gateway"

#: Each ANN read of FS-5a. Each one calls the helper (the scan checks it).
ANN_READS = {
    (f"{_GW}/routes/email/transport/search.py", "semantic_messages"),
    (f"{_GW}/routes/email/automation/drafting.py", "_read_sent_fewshot"),
    (f"{_GW}/kb_index/query.py", "query"),
    (f"{_GW}/routes/crm/note_search.py", "search_notes"),
    (f"{_GW}/routes/projects/task_vectors.py", "nearest"),
}

#: A read with a distance operator that no vector index can serve, so the
#: helper changes nothing. Each entry needs its reason.
NOT_ANN: dict[tuple[str, str], str] = {
    (f"{_GW}/routes/email/transport/search.py", "search_messages"): (
        "The hybrid ORDER BY ranks a blend of the lexical rank and the cosine. "
        "No vector index serves that order, and the recall is lexical."),
    (f"{_GW}/routes/whatsapp/transport/messages.py", "search_messages"): (
        "The hybrid ORDER BY ranks a blend of the lexical rank and the cosine. "
        "No vector index serves that order, and the recall is lexical."),
    (f"{_GW}/routes/tasks/capability.py", "semantic_scores"): (
        "No ORDER BY and no LIMIT: it scores each active person, so no vector "
        "index serves it."),
}


# ── The statement ───────────────────────────────────────────────────────────


def test_the_numbers_are_the_measured_ones() -> None:
    """``docs/rls_and_indexes.md`` holds the R8 table behind each number."""
    assert vector_scan.IVFFLAT_PROBES == 10
    assert vector_scan.IVFFLAT_MAX_PROBES == 40
    assert vector_scan.HNSW_EF_SEARCH == 100
    assert vector_scan.HNSW_MAX_SCAN_TUPLES == 20000
    assert dict(vector_scan.SETTINGS) == {
        "ivfflat.iterative_scan": "relaxed_order",
        "ivfflat.probes": "10",
        "ivfflat.max_probes": "40",
        "hnsw.iterative_scan": "relaxed_order",
        "hnsw.ef_search": "100",
        "hnsw.max_scan_tuples": "20000",
    }


def test_each_setting_is_local_and_fails_alone() -> None:
    sql = vector_scan.SCAN_SQL
    assert sql.startswith("DO $vector_scan$ BEGIN ") and sql.endswith(" END $vector_scan$")
    for name, value in vector_scan.SETTINGS:
        block = (f"BEGIN PERFORM set_config('{name}', '{value}', true); "
                 "EXCEPTION WHEN OTHERS THEN NULL; END;")
        assert block in sql, name
    assert sql.count("EXCEPTION WHEN OTHERS THEN NULL") == len(vector_scan.SETTINGS)


def test_no_session_level_set() -> None:
    """``set_config(..., true)`` is LOCAL. A bare SET would outlive the read."""
    assert not re.search(r"\bSET\s", vector_scan.SCAN_SQL, re.IGNORECASE)
    assert ", false)" not in vector_scan.SCAN_SQL


@pytest.mark.parametrize("pair", [
    ("ivfflat.probes'; DROP TABLE x; --", "1"),
    ("ivfflat.probes", "1'); DROP TABLE x; --"),
    ("probes", "1"),
    ("ivfflat.probes", ""),
])
def test_a_name_or_value_that_is_not_a_plain_word_raises(pair: tuple[str, str]) -> None:
    with pytest.raises(ValueError):
        vector_scan.scan_sql((pair,))


class _Db:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        assert params is None, "a DO block takes no bind"
        self.sql.append(str(stmt))
        return object()  # the helper reads no result


def test_the_helper_sends_one_statement_and_reads_nothing() -> None:
    db = _Db()
    asyncio.run(vector_scan.set_iterative_scan(db))
    assert db.sql == [vector_scan.SCAN_SQL]


def test_statement_ms_adds_a_local_statement_timeout() -> None:
    db = _Db()
    asyncio.run(vector_scan.set_iterative_scan(db, statement_ms=1500))
    assert len(db.sql) == 1
    assert "set_config('statement_timeout', '1500', true)" in db.sql[0]
    for name, value in vector_scan.SETTINGS:
        assert f"set_config('{name}', '{value}', true)" in db.sql[0]
    with pytest.raises(ValueError):
        asyncio.run(vector_scan.set_iterative_scan(_Db(), statement_ms=0))


# ── The source fence ────────────────────────────────────────────────────────


def _docstrings(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                out.add(id(first.value))
    return out


def _has_op(node: ast.AST, docs: set[int]) -> bool:
    return any(
        isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
        and any(op in n.value for op in OPS)
        for n in ast.walk(node))


def _names(node: ast.AST) -> set[str]:
    """Each name that *node* reads: ``x`` and the ``x`` of ``self.x`` or ``m.x``."""
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}


def _units(tree: ast.Module) -> list[tuple[str, ast.AST]]:
    """Each top-level function and each method of a top-level class. A nested
    function is part of the unit around it."""
    out: list[tuple[str, ast.AST]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, node))
        elif isinstance(node, ast.ClassDef):
            out.extend((f"{node.name}.{m.name}", m) for m in node.body
                       if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)))
    return out


def _parents(unit: ast.AST) -> dict[int, ast.AST]:
    return {id(child): node for node in ast.walk(unit) for child in ast.iter_child_nodes(node)}


def _block(node: ast.AST, parents: dict[int, ast.AST]) -> int:
    """The nearest ``with`` block or function around *node*: the transaction
    that a statement runs in."""
    cur = parents.get(id(node))
    while cur is not None and not isinstance(
            cur, (ast.With, ast.AsyncWith, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        cur = parents.get(id(cur))
    return id(cur)


def _is_helper(call: ast.Call) -> bool:
    f = call.func
    return (isinstance(f, ast.Name) and f.id == HELPER) or (
        isinstance(f, ast.Attribute) and f.attr == HELPER)


def _op_strings(node: ast.AST, docs: set[int]) -> list[ast.Constant]:
    return [n for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
            and any(op in n.value for op in OPS)]


def _holders(tree: ast.Module, docs: set[int]) -> dict[str, ast.AST]:
    """Each module or class constant whose value holds an operator."""
    out: dict[str, ast.AST] = {}
    scopes = [tree.body] + [n.body for n in tree.body if isinstance(n, ast.ClassDef)]
    for body in scopes:
        for node in body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None \
                    and _has_op(node.value, docs):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                out |= {t.id: node for t in targets if isinstance(t, ast.Name)}
    return out


def _runs(unit: ast.AST, vector: set[str], docs: set[int]) -> list[ast.Call]:
    """The calls of *unit* that send a statement with a distance operator."""
    local: set[str] = set()
    for _ in range(3):  # a local that holds the SQL, or a part of it
        for node in ast.walk(unit):
            if isinstance(node, ast.Assign) and (
                    _has_op(node.value, docs) or _names(node.value) & (vector | local)):
                local |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    return [n for n in ast.walk(unit) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr in RUN_ATTRS
            and any(_has_op(a, docs) or _names(a) & (vector | local)
                    for a in [*n.args, *[k.value for k in n.keywords]])]


def _unhelped(unit: ast.AST, runs: list[ast.Call]) -> list[ast.Call]:
    """Each run with no helper call before it, on its session, in its block."""
    parents = _parents(unit)
    helpers = [n for n in ast.walk(unit) if isinstance(n, ast.Call) and _is_helper(n)]
    return [
        run for run in runs if not any(
            (h.lineno, h.col_offset) < (run.lineno, run.col_offset)
            and h.args and ast.unparse(h.args[0]) == ast.unparse(run.func.value)
            and _block(h, parents) == _block(run, parents)
            for h in helpers)]


def scan_module(source: str, path: str, not_ann: dict[tuple[str, str], str]
                ) -> tuple[list[str], set[tuple[str, str]], set[tuple[str, str]]]:
    """``(violations, readers with the helper, exempt readers)`` of one file.

    A unit is a top-level function or a method. A reader is a unit that sends
    a statement (:data:`RUN_ATTRS`) with an argument that holds a distance
    operator: a string, a local that holds one, or a constant or a unit of this
    file that holds one (by name, or as ``self.X``). Each string with an
    operator must sit in a reader, or in a constant or a unit that a reader
    names. Known gap: the scan follows names inside one file only."""
    tree = ast.parse(source)
    docs = _docstrings(tree)
    units = _units(tree)
    holders = _holders(tree, docs)
    builders = {name.split(".")[-1] for name, unit in units if _has_op(unit, docs)}
    bad: list[str] = []
    helped: set[tuple[str, str]] = set()
    exempt: set[tuple[str, str]] = set()
    readers: set[str] = set()
    referenced: set[str] = set()
    for name, unit in units:
        vector = (set(holders) | builders) - {name.split(".")[-1]}
        runs = _runs(unit, vector, docs)
        if not runs:
            continue
        readers.add(name)
        referenced |= _names(unit) & vector
        if (path, name) in not_ann:
            exempt.add((path, name))
            continue
        unhelped = _unhelped(unit, runs)
        bad += [
            f"{path}:{run.lineno} {name} runs a pgvector distance statement with no "
            f"{HELPER}(<the same session>) before it in the same block. Call "
            "acb_common.vector_scan.set_iterative_scan, or add the read to NOT_ANN "
            "with the reason that no vector index serves it."
            for run in unhelped]
        if not unhelped:
            helped.add((path, name))
    # Each string with an operator: in a reader, or in a constant or a unit
    # that a reader names. Else the scan cannot see where it runs.
    covered = {id(c) for name, unit in units
               if name in readers or name.split(".")[-1] in referenced
               for c in _op_strings(unit, docs)}
    covered |= {id(c) for const, node in holders.items() if const in referenced
                for c in _op_strings(node, docs)}
    bad += [f"{path}:{c.lineno} holds a pgvector distance SQL that no reader of this "
            f"file runs (a reader calls one of {sorted(RUN_ATTRS)}). Run it in this "
            "file, after the helper, or name its reader here."
            for c in _op_strings(tree, docs) if id(c) not in covered]
    return bad, helped, exempt


def _sources() -> list[tuple[str, str]]:
    out = []
    for root in SCAN_ROOTS:
        for p in sorted((ROOT / root).rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if "/tests/" in rel or p.name.startswith("test_") or "node_modules" in rel:
                continue
            text = p.read_text(encoding="utf-8")
            if any(op in text for op in OPS):
                out.append((rel, text))
    return out


def test_every_ann_read_calls_the_helper_first() -> None:
    bad: list[str] = []
    helped: set[tuple[str, str]] = set()
    exempt: set[tuple[str, str]] = set()
    for rel, text in _sources():
        b, h, e = scan_module(text, rel, NOT_ANN)
        bad += b
        helped |= h
        exempt |= e
    assert not bad, "\n".join(bad)
    missing = ANN_READS - helped
    assert not missing, f"an FS-5a read lost the helper: {sorted(missing)}"
    stale = set(NOT_ANN) - exempt
    assert not stale, f"a NOT_ANN entry names no pgvector read now: {sorted(stale)}"
    assert all(reason.strip() for reason in NOT_ANN.values())


# ── The fence fails when it should ──────────────────────────────────────────

_ANN = '"SELECT id FROM t ORDER BY t.embedding <=> CAST(:v AS vector) LIMIT 5"'


def _bad(source: str, not_ann: dict | None = None) -> list[str]:
    return scan_module(source, "x.py", not_ann or {})[0]


def test_a_read_with_no_helper_fails() -> None:
    src = f"async def f(db):\n    return await db.execute(text({_ANN}))\n"
    assert _bad(src)


def test_a_read_with_the_helper_first_passes() -> None:
    src = (f"async def f(db):\n    await set_iterative_scan(db)\n"
           f"    return await db.execute(text({_ANN}))\n")
    assert _bad(src) == []
    src2 = src.replace("set_iterative_scan(db)", "vector_scan.set_iterative_scan(db)")
    assert _bad(src2) == []


def test_the_helper_after_the_read_fails() -> None:
    src = (f"async def f(db):\n    rows = await db.execute(text({_ANN}))\n"
           "    await set_iterative_scan(db)\n    return rows\n")
    assert _bad(src)


def test_the_helper_on_another_session_or_block_fails() -> None:
    other = (f"async def f(db, other):\n    await set_iterative_scan(other)\n"
             f"    return await db.execute(text({_ANN}))\n")
    assert _bad(other)
    block = ("async def f():\n    async with s() as db:\n        await set_iterative_scan(db)\n"
             f"    async with s() as db:\n        return await db.execute(text({_ANN}))\n")
    assert _bad(block)


def test_a_constant_or_a_builder_is_followed() -> None:
    const = (f"SQL = ({_ANN})\n\nasync def f(db):\n"
             "    return await db.execute(text(SQL))\n")
    assert _bad(const)
    builder = (f"def build():\n    return {_ANN}\n\nasync def f(db):\n"
               "    sql = build()\n    return await db.execute(text(sql))\n")
    assert _bad(builder)
    assert _bad(builder.replace("    sql = build()", "    await set_iterative_scan(db)\n"
                                "    sql = build()")) == []


def test_a_builder_that_no_reader_of_its_file_runs_fails() -> None:
    assert _bad(f"def build():\n    return {_ANN}\n")


def test_a_method_with_a_class_constant_and_another_verb_fails() -> None:
    src = (f"class Store:\n    SQL = {_ANN}\n\n    async def near(self, db):\n"
           "        return (await db.scalars(text(self.SQL))).all()\n")
    assert _bad(src)
    assert _bad(src.replace("        return (await db.scalars",
                            "        await set_iterative_scan(db)\n"
                            "        return (await db.scalars")) == []


def test_a_string_that_runs_through_an_unknown_call_fails() -> None:
    src = f"async def f(conn):\n    return await conn.fetch_all({_ANN})\n"
    assert _bad(src)


def test_an_exempt_read_passes_and_a_docstring_is_no_read() -> None:
    src = f"async def f(db):\n    return await db.execute(text({_ANN}))\n"
    assert _bad(src, {("x.py", "f"): "a blend"}) == []
    doc = ('async def f(db):\n    """row <-> model, <=> in prose."""\n'
           '    return await db.execute(text("SELECT 1"))\n')
    assert _bad(doc) == []
