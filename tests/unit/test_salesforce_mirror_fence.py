"""R7 fence: no read of the generic store returns a Salesforce row or field,
outside the mirror and its one reader (WS-MIR MIR-1b review F2, MIR-12a MS5,
``crm_connectors.md`` §4.7, §7.3 and §7.4 MR6).

A Zoho module can take the name ``SF_<Object>`` after the Salesforce mirror
wrote rows under it. So each reference to a store of the mirror names a
filter that leaves out Salesforce, at its own query level:

* ``crm_module_records``: ``{NOT_SALESFORCE}``, ``ext_source IS DISTINCT FROM
  'salesforce'``, ``ext_source <> 'salesforce'``, ``ext_source = 'zoho'``,
  ``ext_source = :src`` or ``ext_source = :ext_source``.
* ``crm_field_defs``: ``{NOT_SALESFORCE_FIELD}``, ``source IS DISTINCT FROM
  'salesforce'``, ``source <> 'salesforce'``, ``source`` of Zoho or Metorite,
  ``source = :src``, or an explicit native entity (``entity = 'deal'``).

A reference that names ``ext_source = 'salesforce'`` or ``source =
'salesforce'`` reads the copy. It fails unless :data:`SALESFORCE_READS` names
it. A bare ``'salesforce'`` is no filter.

**Which files (MS5).** The scan reads every ``.py`` file under ``apps/`` and
``packages/`` that names ``crm_module_records`` or ``crm_field_defs`` in any
case, or that names a table constant such as ``MODULE_TABLE`` (by import or
by name, review round 3). It has no closed list. The two named exceptions are
:data:`EXCEPTIONS`: the runner of the mirror and the reader of MIR-4. Each
other statement that the rule cannot prove is in :data:`CALLER_WHERE`,
:data:`ID_JOIN`, :data:`SALESFORCE_READS`, :data:`FIELD_NATIVE` or
:data:`TABLE_CONST_USES`, with its reason. Each entry matches exactly one
statement.

**How it reads a statement (review rounds 1 and 2).**

* A unit is a simple statement, or one head expression of a compound
  statement: the test of ``if`` and ``while``, the target and the iterator
  of ``for``, the items of ``with``, and the defaults, the decorators and
  the return note of a function. A body is its own statements, so no body
  is read twice.
* The SQL text of a unit is its string literals in order. Python joins
  adjacent literals. An f-string part shows as ``{name}``. A literal that
  is only a table name is a name, not SQL.
* The scan removes SQL comments, then folds case and white space.
* Each occurrence of a table name is a reference: plain, quoted
  (``"crm_module_records"``), with a schema (``public.crm_module_records``)
  or in a comma join. ``INSERT INTO`` and a column qualifier
  (``crm_field_defs.source``) are no reference.
* The filter must be at depth 0 of the query level of the reference: a
  filter inside a subquery ``(SELECT ...)`` or inside other parentheses
  does not count. An ``OR`` at depth 0 of that level voids each filter. A
  filter with an alias (``m.ext_source``) counts only for the alias of the
  mirror table.
* A constant whose value is a table name (``MODULE_TABLE``) that an
  f-string, ``+``, ``.format`` or ``%`` uses reads as that table. So the use
  needs a filter, or an entry of :data:`TABLE_CONST_USES`.

**The limit of the scan.** A table name that the code takes from a variable
at run time (``for table in RESET_TABLES: f"FROM {table}"``) is out of its
sight. The R8 suite ``test_salesforce_mirror_r8.py`` proves the behaviour of
each path of §4.8. This file needs no database.

**The reverse fence (MR6).** ``test_the_mir_4_reader_reads_only_salesforce_rows``
skips until ``crm_sync/salesforce_mirror_read.py`` exists. Then each
reference in that file must name ``ext_source = 'salesforce'`` or ``source =
'salesforce'`` at its own query level.

The mutation that breaks each test is named in its docstring.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "apps" / "services" / "gateway" / "gateway"

#: The trees that the scan reads (MS5).
SCAN_ROOTS = (ROOT / "apps", ROOT / "packages")

#: A file that names one of these joins the scan.
TABLES = ("crm_module_records", "crm_field_defs")

#: The reader of MIR-4 (``crm_connectors.md`` §7.4, not built yet).
MIR4_READER = GATEWAY / "crm_sync" / "salesforce_mirror_read.py"

#: The two named exceptions (MS5): the runner, the claim and the delete of
#: the mirror, and the reader of MIR-4. Each reads the copy on purpose.
EXCEPTIONS: frozenset[Path] = frozenset({
    GATEWAY / "crm_sync" / "salesforce_mirror.py",
    MIR4_READER,
})

#: A path segment that is never source.
_NOT_SOURCE = frozenset({".venv", "node_modules", "__pycache__", ".git"})

#: An optional alias before a column: ``m.``.
_Q = r"(?<![\w.])(?:(?P<q>[a-z_][a-z0-9_]*)\s*\.\s*)?"

#: ``table: (filters, the read of the copy)``, on the folded SQL text.
RULES: dict[str, tuple[tuple[str, ...], str]] = {
    "crm_module_records": ((
        r"\{not_salesforce\}",
        _Q + r"ext_source\s+is\s+distinct\s+from\s+'salesforce'",
        _Q + r"ext_source\s*<>\s*'salesforce'",
        _Q + r"ext_source\s*=\s*'zoho'",
        _Q + r"ext_source\s*=\s*:(?:src|ext_source)\b",
    ), _Q + r"ext_source\s*=\s*'salesforce'"),
    "crm_field_defs": ((
        r"\{not_salesforce_field\}",
        _Q + r"source\s+is\s+distinct\s+from\s+'salesforce'",
        _Q + r"source\s*<>\s*'salesforce'",
        _Q + r"source\s*=\s*'(?:zoho|metorite)'",
        _Q + r"source\s+in\s*\(\s*'(?:zoho|metorite)'(?:\s*,\s*'(?:zoho|metorite)')*\s*\)",
        _Q + r"source\s*=\s*:src\b",
        _Q + r"entity\s*=\s*'(?!module:)[a-z_]+'",
    ), _Q + r"source\s*=\s*'salesforce'"),
}

#: The words that end a table reference, so they are no alias.
_KEYWORDS = frozenset({
    "where", "on", "using", "join", "left", "right", "inner", "outer", "full", "cross",
    "natural", "lateral", "set", "order", "group", "limit", "offset", "having", "union",
    "returning", "values", "for", "window", "except", "intersect", "and", "or", "as",
    "fetch", "tablesample", "with", "only"})
#: ``(path under the gateway package, text in the statement)``: a statement
#: whose WHERE a caller builds, and where that WHERE gets its filter.
CALLER_WHERE: dict[tuple[str, str], str] = {
    ("routes/crm/modules.py", "select count(*) from crm_module_records{source}{query.where}"):
        "list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/modules.py", "select {_columns} from crm_module_records{source}{query.where}"):
        "list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/modules.py", "select count(*) from crm_module_records{source}{where_sql}"):
        "_find_rows: list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/modules.py", "select {_columns} from crm_module_records{source}{where_sql}"):
        "_find_rows: list_contract(..., extra_where=('module = :module', NOT_SALESFORCE, ...))",
    ("routes/crm/field_sql.py",
     "from crm_module_records{detoast_join} cross join lateral unnest("):
        "the caller passes module_where (NOT_SALESFORCE) or the list contract",
}

#: ``(path, text)``: a join that reaches a record by the id that another
#: table holds. The other table holds no id of a Salesforce row.
ID_JOIN: dict[tuple[str, str], str] = {
    ("routes/crm/note_search.py", "left join crm_module_records m on m.id = a.module_record_id"):
        "the id comes from crm_activities, and the mirror writes no crm_activities row",
}

#: ``(path, text)``: a statement outside the exceptions that reads the copy.
SALESFORCE_READS: dict[tuple[str, str], str] = {
    ("routes/crm/core.py", "_salesforce_count_sql = "):
        "the CRM start over counts the Salesforce rows that it deletes (§4.8). "
        "A count, no row value",
    ("mail_health.py", "_SF_ROWS = "):
        "the DIG-6d health check (task 5257, email_app_master_plan.md §24.2c) reads the "
        "mirror rows on purpose. It counts them by class, and only a row id reaches the "
        "log line. No row value reaches a task or the chat",
}

#: ``(path, text)``: a read of ``crm_field_defs`` whose entity the code binds
#: to a native entity (``lead``, ``contact``, ``company`` or ``deal``), or
#: whose rows a native key picks. A Salesforce field has the entity
#: ``module:SF_<Object>`` and no section, so none of these reach one.
FIELD_NATIVE: dict[tuple[str, str], str] = {
    ("routes/crm/convert_mapping.py", "_fields_sql = "):
        "_fields is called with 'lead' and TARGET_ENTITIES (contact, company, deal) only",
    ("routes/crm/core.py",
     "{'entity': field_entity_by_slug[entity.slug]}"):
        "the entity is FIELD_ENTITY_BY_SLUG of a core slug",
    ("routes/crm/export.py", "_custom_columns_sql = "):
        "custom_columns binds FIELD_ENTITY_BY_SLUG[entity.slug]",
    ("routes/crm/field_studio.py", "_lookup_defs_sql = "):
        "the caller binds ENTITY_BY_SLUG[slug]",
    ("routes/crm/field_studio.py", "_field_row_sql = "):
        "_field_row binds ENTITY_BY_SLUG[slug], and the edit binds checked_slug",
    ("routes/crm/field_studio.py", "_layout_rows_sql = "):
        "the order binds checked_slug(entity), a core entity or a 422",
    ("routes/crm/field_studio.py", "select max(position) from crm_field_defs"):
        "the entity is ENTITY_BY_SLUG[slug]",
    ("routes/crm/field_studio.py", "update crm_field_defs set {sets}"):
        "the edit binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set position = :p"):
        "the order binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set retired_at = now()"):
        "the retire binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set retired_at = null"):
        "the restore binds checked_slug(entity)",
    ("routes/crm/field_studio.py", "update crm_field_defs set section_id = null"):
        "by the id of a section that the statement before reads for checked_slug(entity). "
        "A Salesforce field has no section",
    ("routes/crm/field_studio.py", "select key from crm_field_defs where entity = :entity"):
        "the add binds checked_slug(entity)",
    ("routes/crm/fields.py",
     "from crm_field_defs where entity = :entity and not is_system order by position, key"):
        "the list binds ENTITY_BY_SLUG[slug]",
    ("routes/crm/fields.py", "_layout_fields_sql = "):
        "read_layout binds ENTITY_BY_SLUG[slug]",
    ("routes/crm/questions.py", "_identifier_fields_sql = "):
        "identifier_fields binds FIELD_ENTITY_BY_SLUG[COMPANY_ENTITY]",
}

#: ``(path, text)``: a statement that builds SQL from a table constant
#: (``MODULE_TABLE``), and where its filter comes from.
TABLE_CONST_USES: dict[tuple[str, str], str] = {
    ("routes/crm/aggregate.py",
     "from {module_table}{from_source(*sources)}{where_sql}{group_by_sql}"):
        "where_sql comes from module_where, which adds NOT_SALESFORCE",
    ("routes/crm/aggregate.py", "from {module_table}{source}{where.sql}{group_clause}"):
        "where comes from overlay_where, which calls module_where (NOT_SALESFORCE)",
}


# ── Reading a file ──────────────────────────────────────────────────────────


def _key(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def _naming_files(roots: tuple[Path, ...], exceptions: frozenset[Path]) -> list[Path]:
    """Each ``.py`` file under *roots* that names a table of :data:`TABLES`
    in any case, but the files of *exceptions*."""
    found: list[Path] = []
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            if _NOT_SOURCE.intersection(path.parts) or path in exceptions:
                continue
            text = path.read_text(encoding="utf-8").lower()
            if any(table in text for table in TABLES):
                found.append(path)
    return found


def reader_files(roots: tuple[Path, ...] = SCAN_ROOTS,
                 exceptions: frozenset[Path] = EXCEPTIONS,
                 consts: Mapping[str, str] | None = None) -> list[Path]:
    """Each ``.py`` file under *roots* that names a table of :data:`TABLES`
    in any case, or that names a table constant (review round 3: a file that
    imports ``MODULE_TABLE`` names no table). The files of *exceptions* stay
    out. *consts* defaults to the constants of the files that name a table."""
    naming = _naming_files(roots, frozenset())
    names = table_constants(naming) if consts is None else consts
    found = [p for p in naming if p not in exceptions]
    if names:
        word = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(names))) + r")\b")
        for root in roots:
            for path in sorted(root.rglob("*.py")):
                if _NOT_SOURCE.intersection(path.parts) or path in exceptions or path in found:
                    continue
                if word.search(path.read_text(encoding="utf-8")):
                    found.append(path)
    return sorted(found)


def fold(text: str) -> str:
    """*text* in lower case, with one space for each run of white space."""
    return re.sub(r"\s+", " ", text).lower()


def _name_only(value: str) -> str | None:
    """The table of a literal that is only a table name, else ``None``."""
    bare = re.sub(r'["\s]', "", value.lower()).removeprefix("public.")
    return bare if bare in TABLES else None


def _pieces(node: ast.AST, consts: Mapping[str, str]) -> Iterator[str]:
    """The string literals of *node*, in the order of the source. An f-string
    part shows as ``{name}``, with each sign of its expression made ``_``.
    A table constant that an f-string, ``+``, ``%`` or ``.format`` puts into
    the text shows as its table name, so the rule of a reference reads it."""
    if isinstance(node, ast.JoinedStr):
        out = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                out.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                if _is_const(value.value, consts):
                    out.append(_const_table(value.value, consts))
                else:
                    out.append("{" + re.sub(r"\W", "_", ast.unparse(value.value)) + "}")
        yield "".join(out)
        return
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str) and _name_only(node.value) is None:
            yield node.value
        return
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Mod):
        sides = [node.left, *(node.right.elts if isinstance(node.op, ast.Mod)
                              and isinstance(node.right, ast.Tuple) else [node.right])]
        for side in sides:
            if _is_const(side, consts):
                yield _const_table(side, consts)
            else:
                yield from _pieces(side, consts)
        return
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr == "format":
        yield from _pieces(node.func.value, consts)
        for arg in [*node.args, *(k.value for k in node.keywords)]:
            if _is_const(arg, consts):
                yield _const_table(arg, consts)
            else:
                yield from _pieces(arg, consts)
        return
    for child in ast.iter_child_nodes(node):
        yield from _pieces(child, consts)


_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)


def sql_text(nodes: list[ast.AST], consts: Mapping[str, str] | None = None) -> str:
    """The folded SQL text of *nodes*, with no SQL comment."""
    names = {} if consts is None else consts
    raw = "\n".join(p for node in nodes for p in _pieces(node, names))
    return fold(_COMMENTS.sub(" ", raw))


def code_text(nodes: list[ast.AST]) -> str:
    """The folded source of *nodes*, for the lists of reasoned entries."""
    raw = " ; ".join(ast.unparse(node) for node in nodes)
    for escaped, plain in (("\\n", " "), ("\\t", " "), ("\\'", "'"), ('\\"', '"')):
        raw = raw.replace(escaped, plain)
    return fold(raw)


def _heads(node: ast.stmt) -> list[ast.AST] | None:
    """The head expressions of a compound statement, or ``None`` for a
    simple statement. A body is never a head."""
    if isinstance(node, ast.If | ast.While):
        return [node.test]
    if isinstance(node, ast.For | ast.AsyncFor):
        return [node.target, node.iter]
    if isinstance(node, ast.With | ast.AsyncWith):
        return [part for item in node.items
                for part in (item.context_expr, item.optional_vars) if part is not None]
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        args = node.args
        return [*node.decorator_list, *args.defaults,
                *(d for d in args.kw_defaults if d is not None),
                *([node.returns] if node.returns is not None else [])]
    if isinstance(node, ast.ClassDef):
        return [*node.decorator_list, *node.bases, *(k.value for k in node.keywords)]
    if isinstance(node, ast.Try | ast.TryStar):
        return [h.type for h in node.handlers if h.type is not None]
    if isinstance(node, ast.Match):
        return [node.subject]
    return None


def units(tree: ast.AST) -> Iterator[tuple[int, list[ast.AST]]]:
    """``(line, nodes)`` of each unit of *tree* (the module docstring)."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.stmt):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # a docstring
        heads = _heads(node)
        if heads is None:
            yield node.lineno, [node]
        elif heads:
            yield node.lineno, heads


def table_constants(paths: list[Path]) -> dict[str, str]:
    """Each name that an assignment of *paths* binds to a table name, with
    that table."""
    names: dict[str, str] = {}
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            targets: list[ast.expr] = []
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                targets, value = [node.target], node.value
            else:
                continue
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                table = _name_only(value.value)
                if table is not None:
                    names.update({t.id: table for t in targets if isinstance(t, ast.Name)})
    return names


def _is_const(node: ast.AST, consts: Mapping[str, str]) -> bool:
    return (isinstance(node, ast.Name) and node.id in consts) or (
        isinstance(node, ast.Attribute) and node.attr in consts)


def _const_table(node: ast.AST, consts: Mapping[str, str]) -> str:
    name = node.id if isinstance(node, ast.Name) else node.attr  # type: ignore[attr-defined]
    return consts[name]


def builds_with_constant(nodes: list[ast.AST], consts: Mapping[str, str]) -> bool:
    """True when *nodes* put a table constant into SQL: an f-string part,
    ``+``, ``%`` or ``.format``."""
    for root in nodes:
        for node in ast.walk(root):
            if isinstance(node, ast.FormattedValue) and _is_const(node.value, consts):
                return True
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Mod) and (
                    _is_const(node.left, consts) or _is_const(node.right, consts)
                    or any(_is_const(e, consts) for e in getattr(node.right, "elts", []))):
                return True
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "format" and (
                    any(_is_const(a, consts) for a in node.args)
                    or any(_is_const(k.value, consts) for k in node.keywords)):
                return True
    return False


# ── The query level of a reference ─────────────────────────────────────────


def _subqueries(text: str) -> list[tuple[int, int]]:
    """The spans of each ``( SELECT ... )`` group of *text*, inside the parens."""
    opened: list[int] = []
    spans: list[tuple[int, int]] = []
    for i, ch in enumerate(text):
        if ch == "(":
            opened.append(i)
        elif ch == ")" and opened:
            start = opened.pop()
            if re.match(r"\s*select\b", text[start + 1:i]):
                spans.append((start + 1, i))
    return spans


def query_level(text: str, at: int) -> str:
    """The text of the query level that holds the position *at*: the
    smallest subquery around it, or the whole text, with each subquery
    inside that level blanked out."""
    spans = _subqueries(text)
    around = [s for s in spans if s[0] <= at < s[1]]
    low, high = min(around, key=lambda s: s[1] - s[0]) if around else (0, len(text))
    chars = list(text[low:high])
    for start, end in spans:
        if low <= start and end <= high and (start, end) != (low, high):
            chars[start - low:end - low] = " " * (end - start)
    return "".join(chars)


def _depths(text: str) -> list[int]:
    depth, out = 0, []
    for ch in text:
        if ch == ")":
            depth = max(depth - 1, 0)
        out.append(depth)
        if ch == "(":
            depth += 1
    return out


def references(text: str, table: str) -> Iterator[tuple[int, str | None]]:
    """``(position, alias)`` of each reference to *table* in the SQL *text*:
    plain, quoted, with a schema, or in a comma join. ``INSERT INTO`` and a
    column qualifier are no reference."""
    pattern = rf'(?<![\w"])(?:"?[a-z_][a-z0-9_]*"?\s*\.\s*)?"?{table}"?(?![\w"])'
    for found in re.finditer(pattern, text):
        after = text[found.end():]
        if re.match(r"\s*\.", after):
            continue  # crm_field_defs.source: a column, not a table
        if re.search(r"\binto\s*$", text[:found.start()]):
            continue
        alias = re.match(r"\s+(?:as\s+)?([a-z_][a-z0-9_]*)", after)
        name = alias.group(1) if alias and alias.group(1) not in _KEYWORDS else None
        yield found.start(), name


def _at_level(level: str, patterns: tuple[str, ...], table: str, alias: str | None) -> bool:
    """True when *level* holds a match of *patterns* at depth 0, for the
    mirror table, and no ``OR`` at depth 0."""
    depth = _depths(level)
    if any(depth[m.start()] == 0 for m in re.finditer(r"\bor\b", level)):
        return False
    for pattern in patterns:
        for m in re.finditer(pattern, level):
            if depth[m.start()] != 0:
                continue
            qualifier = m.groupdict().get("q")
            if qualifier is None or qualifier in (alias, table):
                return True
    return False


# ── The rule ────────────────────────────────────────────────────────────────


def _listed(table: dict[tuple[str, str], str], key: str, text: str) -> bool:
    return any(name == key and fold(want) in text for (name, want) in table)


def _bad(key: str, sql: str, code: str, table: str) -> bool:
    """True when one reference to *table* in *sql* has no filter."""
    filters, reads = RULES[table]
    for at, alias in references(sql, table):
        level = query_level(sql, at)
        if _at_level(level, (reads,), table, alias) or re.search(reads, level):
            if not _listed(SALESFORCE_READS, key, code):
                return True
            continue
        if _at_level(level, filters, table, alias):
            continue
        if table == "crm_module_records" and (
                _listed(CALLER_WHERE, key, code) or _listed(ID_JOIN, key, code)):
            continue
        if _listed(TABLE_CONST_USES, key, code):
            continue
        if table == "crm_field_defs" and _listed(FIELD_NATIVE, key, code):
            continue
        return True
    return False


_CONSTS: dict[str, str] | None = None


def _constants() -> dict[str, str]:
    """The table constants of the repository."""
    global _CONSTS
    if _CONSTS is None:
        _CONSTS = table_constants(_naming_files(SCAN_ROOTS, frozenset()))
    return _CONSTS


def unfiltered(path: Path, base: Path = GATEWAY,
               consts: Mapping[str, str] | None = None) -> list[str]:
    """Each unit of *path* with a reference to a store of the mirror that
    names no filter at its level, that reads the copy with no entry of
    :data:`SALESFORCE_READS`, or that builds SQL from a table constant with
    no entry of :data:`TABLE_CONST_USES`."""
    key = _key(path, base)
    names = _constants() if consts is None else consts
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for line, nodes in units(tree):
        sql, code = sql_text(nodes, names), code_text(nodes)
        if any(_bad(key, sql, code, table) for table in TABLES):
            found.append(f"{key}:{line}")
    return found


def reader_problems(path: Path, base: Path = GATEWAY) -> list[str]:
    """The reverse rule of MR6: each unit of the MIR-4 reader whose reference
    to a store of the mirror does not name the Salesforce source at its own
    level, or that builds SQL from a table constant."""
    key = _key(path, base)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = table_constants([path]) | _constants()
    found: list[str] = []
    for line, nodes in units(tree):
        sql = sql_text(nodes, names)
        bad = builds_with_constant(nodes, names)
        for table in TABLES:
            reads = RULES[table][1]
            for at, alias in references(sql, table):
                if not _at_level(query_level(sql, at), (reads,), table, alias):
                    bad = True
        if bad:
            found.append(f"{key}:{line}")
    return found


# ── The tests ───────────────────────────────────────────────────────────────

FILES = reader_files()


@pytest.mark.parametrize("path", FILES, ids=lambda p: _key(p, ROOT))
def test_each_read_of_the_generic_store_leaves_out_salesforce(path: Path) -> None:
    """Mutation: drop the Salesforce filter from a statement of any file."""
    assert unfiltered(path) == [], (
        "add NOT_SALESFORCE (records) or source IS DISTINCT FROM 'salesforce' (fields) "
        "to the statement (crm_connectors.md §4.7)")


def test_the_scan_reads_more_than_the_old_closed_list() -> None:
    """The 11 files of the closed list of MIR-1b are still in the scan, and
    so is each other reader. Mutation: a closed list again."""
    names = {_key(p, GATEWAY) for p in FILES}
    old = {f"routes/crm/{n}" for n in (
        "modules.py", "field_sql.py", "catalogue.py", "aggregate.py", "fields.py",
        "questions.py", "suggestions.py", "mapping_plans.py", "sync.py", "export.py")}
    assert old | {"crm_sync/fill.py"} <= names
    assert {"crm_sync/engine.py", "routes/crm/core.py", "routes/crm/note_search.py",
            "routes/crm/cutover.py", "routes/crm/settings.py", "routes/crm/field_studio.py",
            "routes/crm/views.py", "routes/crm/convert_mapping.py"} <= names
    for path in EXCEPTIONS:
        assert path not in FILES
    assert _constants().get("MODULE_TABLE") == "crm_module_records"


def test_the_exceptions_are_the_runner_and_the_reader_of_mir_4() -> None:
    assert {_key(p, GATEWAY) for p in EXCEPTIONS} == {
        "crm_sync/salesforce_mirror.py", "crm_sync/salesforce_mirror_read.py"}
    assert (GATEWAY / "crm_sync" / "salesforce_mirror.py").is_file()


def _plant(tmp_path: Path, body: str, name: str = "plant.py") -> Path:
    path = tmp_path / "apps" / "services" / "new_reader" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def _lines(path: Path, base: Path, consts: Mapping[str, str] | None = None) -> list[int]:
    return sorted(int(f.rsplit(":", 1)[1]) for f in unfiltered(path, base, consts or {}))


def test_a_planted_file_fails_the_scan(tmp_path: Path) -> None:
    """MS5: a new file anywhere under ``apps/`` or ``packages/`` joins the
    scan, also when it names the table in upper case only. Mutations: a
    closed list, a discovery that does not fold case, or a bare
    ``'salesforce'`` as a filter (line 6, review F4)."""
    plant = _plant(tmp_path,
        '_SQL = "SELECT id FROM crm_module_records WHERE module = :module"\n'
        '_OK = f"SELECT id FROM crm_module_records WHERE {NOT_SALESFORCE}"\n'
        '_JOIN = "SELECT a.id FROM crm_activities a JOIN crm_module_records m ON m.id = a.x"\n'
        '_SF = "SELECT id FROM crm_module_records WHERE ext_source = \'salesforce\'"\n'
        '_ZOHO = "UPDATE crm_module_records SET name = :n WHERE ext_source = \'zoho\'"\n'
        '_BARE = "SELECT id FROM crm_module_records WHERE name = \'salesforce\'"\n')
    fields_only = tmp_path / "packages" / "pkg" / "defs.py"
    fields_only.parent.mkdir(parents=True)
    fields_only.write_text(
        '_SQL = "SELECT key FROM crm_field_defs"\n'
        '_OK = "SELECT key FROM crm_field_defs WHERE source IS DISTINCT FROM \'salesforce\'"\n'
        '_NATIVE = "SELECT key FROM crm_field_defs WHERE entity = \'deal\'"\n',
        encoding="utf-8")
    upper = tmp_path / "packages" / "pkg" / "upper.py"
    upper.write_text('_SQL = "SELECT ID FROM CRM_MODULE_RECORDS WHERE MODULE = :M"\n',
                     encoding="utf-8")
    quiet = tmp_path / "apps" / "other.py"
    quiet.write_text('_SQL = "SELECT 1"\n', encoding="utf-8")
    skipped = tmp_path / "apps" / "allowed.py"
    skipped.write_text('_SQL = "SELECT id FROM crm_module_records"\n', encoding="utf-8")

    importer = tmp_path / "apps" / "importer.py"
    importer.write_text('from gateway.routes.crm.aggregate import MODULE_TABLE\n'
                        '_SQL = f"SELECT id FROM {MODULE_TABLE} WHERE module = :m"\n',
                        encoding="utf-8")
    found = reader_files((tmp_path / "apps", tmp_path / "packages"), frozenset({skipped}),
                         consts=_constants())
    # Review round 3: a file that imports a table constant joins the scan.
    assert found == sorted([plant, fields_only, upper, importer])
    assert _lines(importer, tmp_path, _constants()) == [2]
    assert _lines(plant, tmp_path) == [1, 3, 4, 6]
    assert _lines(fields_only, tmp_path) == [1]
    assert _lines(upper, tmp_path) == [1]


#: Each form escaped an earlier scan (review rounds 1 and 2). Each must fail.
PLANTED_FORMS = {
    # Round 1.
    "lower_case": '_SQL = "select id from crm_module_records where module = :m"\n',
    "split_literal": '_SQL = ("SELECT id FROM " "crm_module_records WHERE module = :m")\n',
    "double_space": '_SQL = "SELECT id FROM  crm_module_records WHERE module = :m"\n',
    "new_line": '_SQL = """SELECT id FROM\n    crm_module_records WHERE module = :m"""\n',
    "filter_only_in_a_subquery": (
        '_SQL = ("SELECT id FROM crm_module_records WHERE module = :m AND id NOT IN "\n'
        '        "(SELECT id FROM crm_module_records WHERE ext_source <> \'salesforce\')")\n'),
    "filter_only_outside_a_subquery": (
        '_SQL = ("SELECT count(*) FROM crm_activities WHERE ext_source <> \'salesforce\' "\n'
        '        "AND x IN (SELECT id FROM crm_module_records WHERE module = :m)")\n'),
    "fields_of_each_module": (
        '_SQL = "SELECT key, label FROM crm_field_defs WHERE entity LIKE \'module:%\'"\n'),
    "fields_of_a_bound_entity": '_SQL = "SELECT key FROM crm_field_defs WHERE entity = :e"\n',
    "fields_of_a_module_literal": (
        '_SQL = "SELECT key FROM crm_field_defs WHERE entity = \'module:SF_Account\'"\n'),
    "fields_of_salesforce": (
        '_SQL = "SELECT key FROM crm_field_defs WHERE source = \'salesforce\'"\n'),
    # Round 2.
    "for_head": (
        'for row in (await db.execute(text("SELECT id FROM crm_module_records '
        'WHERE module = :m"))).all():\n    pass\n'),
    "if_head": 'if await db.scalar(text("SELECT 1 FROM crm_module_records")):\n    pass\n',
    "with_head": 'with open_query("SELECT id FROM crm_module_records") as q:\n    pass\n',
    "default_argument": (
        'def read(sql="SELECT id FROM crm_module_records WHERE module = :m"):\n    pass\n'),
    "quoted_table": '_SQL = \'SELECT id FROM "crm_module_records" WHERE module = :m\'\n',
    "schema_table": '_SQL = "SELECT id FROM public.crm_module_records WHERE module = :m"\n',
    "comma_join": '_SQL = "SELECT a.id FROM crm_activities a, crm_module_records m WHERE m.x = 1"\n',
    "comma_join_other_alias": (
        '_SQL = ("SELECT a.id FROM crm_activities a, crm_module_records m "\n'
        '        "WHERE a.ext_source <> \'salesforce\'")\n'),
    "using_other_alias": (
        '_SQL = ("SELECT id FROM crm_activities a JOIN crm_module_records USING (id) "\n'
        '        "WHERE a.ext_source <> \'salesforce\'")\n'),
    "or_true": (
        '_SQL = "SELECT id FROM crm_module_records WHERE ext_source <> \'salesforce\' OR true"\n'),
    "filter_in_parentheses_with_or": (
        '_SQL = ("SELECT id FROM crm_module_records WHERE module = :m AND "\n'
        '        "(ext_source <> \'salesforce\' OR true)")\n'),
    "filter_in_a_line_comment": (
        '_SQL = f"SELECT id FROM crm_module_records WHERE module = :m -- {NOT_SALESFORCE}"\n'),
    "filter_in_a_block_comment": (
        '_SQL = ("SELECT id FROM crm_module_records WHERE module = :m "\n'
        '        "/* AND ext_source <> \'salesforce\' */")\n'),
    "native_or_bound_entity": (
        '_SQL = "SELECT key FROM crm_field_defs WHERE entity = \'deal\' OR entity = :e"\n'),
    # A table constant reads as its table, so it needs a filter (round 3).
    "constant_in_an_f_string": (
        'T = "crm_module_records"\n'
        '_SQL = f"SELECT id FROM {T} WHERE module = :m"\n'),
    "constant_with_plus": (
        'T = "crm_module_records"\n'
        '_SQL = "SELECT id FROM " + T + " WHERE module = :m"\n'),
    "constant_with_format": (
        'T = "crm_module_records"\n'
        '_SQL = "SELECT id FROM {} WHERE module = :m".format(T)\n'),
    "constant_with_percent": (
        'T = "crm_module_records"\n'
        '_SQL = "SELECT id FROM %s WHERE module = :m" % (T,)\n'),
    "constant_by_import": (
        'from gateway.routes.crm.aggregate import MODULE_TABLE\n'
        '_SQL = f"SELECT id FROM {MODULE_TABLE} WHERE module = :m"\n'),
    "constant_by_module_attribute": (
        'from gateway.routes.crm import aggregate\n'
        '_SQL = f"SELECT id FROM {aggregate.MODULE_TABLE} WHERE module = :m"\n'),
}


@pytest.mark.parametrize("form", sorted(PLANTED_FORMS))
def test_each_planted_form_fails_the_scan(tmp_path: Path, form: str) -> None:
    """Each form escaped an earlier scan. Mutations: no case or white space
    fold, no heads of a compound statement, no quoted or schema name, no
    alias check, no depth or ``OR`` check, no comment strip, no constant
    check."""
    body = PLANTED_FORMS[form]
    plant = _plant(tmp_path, body)
    consts = table_constants([plant]) | _constants()
    found = unfiltered(plant, tmp_path, consts)
    assert len(found) == 1, (form, found)


def test_a_filter_at_the_level_of_its_read_passes(tmp_path: Path) -> None:
    """The rule still passes a correct statement, an insert and a name list."""
    plant = _plant(tmp_path,
        '_SQL = ("SELECT id FROM crm_module_records WHERE ext_source <> \'salesforce\' AND id IN "\n'
        '        "(SELECT id FROM crm_module_records WHERE ext_source = \'zoho\')")\n'
        '_F = "SELECT key FROM crm_field_defs WHERE source IN (\'zoho\', \'metorite\')"\n'
        '_A = ("SELECT m.id FROM crm_activities a JOIN crm_module_records m ON m.id = a.x "\n'
        '      "WHERE m.ext_source IS DISTINCT FROM \'salesforce\' AND (a.x = 1 OR a.y = 2)")\n'
        '_I = "INSERT INTO crm_module_records (id) VALUES (:id)"\n'
        '_U = ("INSERT INTO crm_field_defs (key) VALUES (:k) ON CONFLICT (key) DO UPDATE "\n'
        '      "SET label = :l WHERE crm_field_defs.source = \'zoho\'")\n'
        'guard(db, "crm_field_defs")\n'
        'TABLES = ("crm_module_records", "crm_field_defs")\n'
        'T = "crm_module_records"\n'
        '_C = f"SELECT id FROM {T} WHERE ext_source <> \'salesforce\'"\n'
        '_P = "SELECT id FROM " + T + " WHERE ext_source = \'zoho\'"\n'
        'same = table == T\n')
    assert unfiltered(plant, tmp_path, table_constants([plant])) == []


def test_each_listed_statement_names_exactly_one_statement() -> None:
    """Each entry of a list still names its statement, and only that one."""
    for table in (CALLER_WHERE, ID_JOIN, SALESFORCE_READS, FIELD_NATIVE, TABLE_CONST_USES):
        for (name, want) in table:
            path = GATEWAY / name
            assert path in FILES, name
            tree = ast.parse(path.read_text(encoding="utf-8"))
            hits = [line for line, nodes in units(tree) if fold(want) in code_text(nodes)]
            assert len(hits) == 1, (name, want, hits)


# ── The reverse fence of MR6 (MIR-4) ────────────────────────────────────────


@pytest.mark.skipif(not MIR4_READER.is_file(), reason="MIR-4 has not built the reader yet")
def test_the_mir_4_reader_reads_only_salesforce_rows() -> None:
    """MR6: each statement of the MIR-4 reader that names a store of the
    mirror names ``ext_source = 'salesforce'`` or ``source = 'salesforce'``
    at its own query level, and builds no SQL from a table constant."""
    assert reader_problems(MIR4_READER) == []


def test_the_reverse_rule_finds_a_reader_of_another_source(tmp_path: Path) -> None:
    """The rule of the reverse fence works now, before MIR-4 builds the
    reader. Mutation: let ``reader_problems`` accept any filter."""
    plant = _plant(tmp_path,
        '_OK = "SELECT id FROM crm_module_records r WHERE r.ext_source = \'salesforce\'"\n'
        '_F = "SELECT key FROM crm_field_defs WHERE source = \'salesforce\' AND entity = :e"\n'
        '_ZOHO = "SELECT id FROM crm_module_records WHERE ext_source = \'zoho\'"\n'
        '_NONE = "SELECT key FROM crm_field_defs WHERE entity = :e"\n'
        '_SUB = ("SELECT id FROM crm_module_records WHERE module = :m AND id IN "\n'
        '        "(SELECT id FROM crm_module_records WHERE ext_source = \'salesforce\')")\n'
        '_OR = "SELECT id FROM crm_module_records WHERE ext_source = \'salesforce\' OR true"\n',
        name="salesforce_mirror_read.py")
    assert [int(f.rsplit(":", 1)[1]) for f in reader_problems(plant, tmp_path)] == [3, 4, 5, 7]
