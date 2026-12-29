"""DIG-3 (Metorite task 5254, incident 5248): a DESC sort on a nullable time
column says NULLS LAST.

Postgres sorts NULL as larger than each value, so ``ORDER BY x DESC`` puts a
NULL ``x`` FIRST. Empty Outlook rows had a NULL ``received_at``, and they took
the top of each mail folder. This fence reads each SQL string of the gateway
(``apps/services/gateway/gateway/**/*.py``) and flags each sort term
``[alias.]<col> DESC`` that says neither ``NULLS LAST`` nor ``NULLS FIRST``,
where ``<col>`` is a name in ``nullable_time_columns.txt``.

* The column list comes from the migrated schema
  (``scripts/gen_nullable_time_columns.py``). The R8 test at the end checks
  that the committed list equals the live schema.
* It reads the strings of the code, not its comments or docstrings. So an
  ``order_sql`` fragment with no ``ORDER BY`` in it is read too.
* The ratchet: ``order_nulls_last_baseline.txt`` holds the hits that were
  there before this fence, one ``path<TAB>clause`` line each. A hit that is
  not in the baseline fails. A baseline line that matches no hit fails too,
  so the baseline can only shrink. Repair a read, then delete its line.
* An explicit ``NULLS FIRST`` is a choice, and the fence takes it.

R7: put ``em.received_at DESC`` back in ``list_messages`` and
``test_no_new_desc_sort_without_nulls_last`` fails. Delete a baseline line
and the same test fails. Repair a baseline read and keep its line, and
``test_the_baseline_only_shrinks`` fails.

Run (the R8 test SKIPS with no ``TENANT_LADDER_DATABASE_URL``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_order_nulls_last.py -v -rs
"""
from __future__ import annotations

import ast
import importlib.util
import re
from collections import Counter
from functools import cache
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_HERE = Path(__file__).resolve().parent
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_COLUMNS = _HERE / "nullable_time_columns.txt"
_BASELINE = _HERE / "order_nulls_last_baseline.txt"

#: A sort term ``[alias.]col DESC`` with no explicit NULLS order after it. The
#: look-behind keeps the match on the whole ``alias.col``. ``{p}col`` (a
#: format slot in front of the column) still matches on ``col``.
_TERM = re.compile(
    r"(?<![\w.])((?:\w+\.)?(\w+))\s+DESC\b(?!\s+NULLS\s+(?:LAST|FIRST)\b)",
    re.IGNORECASE,
)
_ORDER_BY = re.compile(r"\bORDER\s+BY\b", re.IGNORECASE)
#: An ORDER BY further back than this is not the clause of the term.
_CLAUSE_SPAN = 400


def _columns() -> frozenset[str]:
    text = _COLUMNS.read_text(encoding="utf-8")
    return frozenset(
        line.strip().lower() for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#"))


def _docstring_ids(tree: ast.AST) -> set[int]:
    """The ids of each docstring and each bare string statement."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            out.add(id(node.value))
    return out


def _strings(tree: ast.AST) -> list[str]:
    """Each string of the code, an f-string with ``{}`` for each slot."""
    skip = _docstring_ids(tree)
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = []
            for value in node.values:
                skip.add(id(value))
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    parts.append(value.value)
                else:
                    parts.append("{}")
            out.append("".join(parts))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and id(node) not in skip:
            out.append(node.value)
    return out


def _clause(s: str, start: int, end: int) -> str:
    """The text from the ORDER BY of the term to the term, on one line."""
    head = 0
    for m in _ORDER_BY.finditer(s, 0, start):
        head = m.start()
    if not _ORDER_BY.match(s, head) or start - head > _CLAUSE_SPAN:
        head = start
    return " ".join(s[head:end].split())


@cache
def _hits(columns: frozenset[str]) -> Counter[str]:
    """Each ``path<TAB>clause`` hit of the gateway, counted."""
    found: Counter[str] = Counter()
    for path in sorted(_GATEWAY.rglob("*.py")):
        rel = path.relative_to(_ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        for s in _strings(tree):
            for m in _TERM.finditer(s):
                if m.group(2).lower() in columns:
                    found[f"{rel}\t{_clause(s, m.start(), m.end())}"] += 1
    return found


def _baseline() -> Counter[str]:
    lines = _BASELINE.read_text(encoding="utf-8").splitlines()
    return Counter(line for line in lines if line and not line.startswith("#"))


# ── The scanner itself ───────────────────────────────────────────────────────


class TestTheScanner:
    def _scan(self, src: str) -> list[str]:
        cols = frozenset({"received_at"})
        return [
            _clause(s, m.start(), m.end())
            for s in _strings(ast.parse(src))
            for m in _TERM.finditer(s)
            if m.group(2).lower() in cols
        ]

    def test_it_flags_a_plain_desc(self):
        assert self._scan('q = "SELECT 1 ORDER BY em.received_at DESC, em.id DESC"') == [
            "ORDER BY em.received_at DESC"]

    def test_it_takes_an_explicit_nulls_order(self):
        assert self._scan('q = "ORDER BY received_at DESC NULLS LAST"') == []
        assert self._scan('q = "ORDER BY received_at desc nulls first"') == []

    def test_it_reads_a_fragment_and_an_f_string(self):
        assert self._scan('o = "em.received_at DESC"') == ["em.received_at DESC"]
        assert self._scan('q = f"ORDER BY {k}, em.received_at DESC"') == [
            "ORDER BY {}, em.received_at DESC"]
        assert self._scan('o = "{p}received_at DESC"') == ["received_at DESC"]

    def test_it_skips_other_columns_asc_and_docstrings(self):
        assert self._scan('q = "ORDER BY created_at DESC, received_at ASC"') == []
        assert self._scan('def f():\n    """ORDER BY received_at DESC"""\n') == []
        assert self._scan('# ORDER BY received_at DESC\nx = 1\n') == []


# ── The ratchet ──────────────────────────────────────────────────────────────


class TestTheRatchet:
    def test_the_column_list_names_received_at(self):
        assert "received_at" in _columns()

    def test_no_new_desc_sort_without_nulls_last(self):
        new = _hits(_columns()) - _baseline()
        assert not new, (
            "A DESC sort on a nullable time column puts NULL first. Write "
            "`<col> DESC NULLS LAST` (DIG-3). New hits:\n"
            + "\n".join(sorted(new.elements())))

    def test_the_baseline_only_shrinks(self):
        stale = _baseline() - _hits(_columns())
        assert not stale, (
            "These baseline lines match no read now. Delete them from "
            "tests/unit/order_nulls_last_baseline.txt:\n"
            + "\n".join(sorted(stale.elements())))

    def test_the_mail_list_reads_are_not_in_the_baseline(self):
        """The reads that DIG-3 repaired never go back to the baseline."""
        repaired = {
            "apps/services/gateway/gateway/routes/email/transport/messages.py",
            "apps/services/gateway/gateway/routes/email/transport/search.py",
            "apps/services/gateway/gateway/routes/email/transport/contacts.py",
        }
        held = [k for k in _baseline() if k.split("\t", 1)[0] in repaired]
        assert not held, held


# ── R8: the column list equals the live schema ───────────────────────────────


def _gen_module():
    spec = importlib.util.spec_from_file_location(
        "gen_nullable_time_columns", _ROOT / "scripts" / "gen_nullable_time_columns.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


try:
    from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
        _DB_GATE,
        promoted,
    )
except ImportError:  # pragma: no cover - no sqlalchemy in this run
    _DB_GATE = pytest.mark.skip(reason="sqlalchemy is not installed")


@_DB_GATE
def test_the_column_list_equals_the_live_schema(promoted):
    """The migrated catalog of the R8 fixture gives the committed file."""
    from sqlalchemy import text

    gen = _gen_module()
    with promoted.admin_engine.connect() as c:
        names = [r[0] for r in c.execute(text(gen.SQL))]
    assert names, "the schema has no nullable time column"
    assert gen.render(names) == _COLUMNS.read_text(encoding="utf-8"), (
        "tests/unit/nullable_time_columns.txt is stale. Run "
        "`uv run python scripts/gen_nullable_time_columns.py <scratch dsn>`.")
