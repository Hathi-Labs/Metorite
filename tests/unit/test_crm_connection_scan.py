"""CIV-33d: the source-tree scans of ``test_crm_connection.py``.

These fences walk every Python file of ``apps`` and ``packages``, so
``affected_tests`` runs this file on every Python change. They live apart
from the large file so that file runs only when its own imports change.
The assertions are unchanged.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from tests.unit.test_crm_connection import _BLOB, _REPO, _STORE


def _names(roots: list[Path], needle: str, *, exempt: Path | None = None) -> list[str]:
    """Each python file that names *needle* as an identifier, attribute or string."""
    hits: list[str] = []
    for root in roots:
        for path in root.rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            if exempt is not None and path.resolve() == exempt.resolve():
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                text = None
                if isinstance(node, ast.Name):
                    text = node.id
                elif isinstance(node, ast.Attribute):
                    text = node.attr
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    text = node.value
                elif isinstance(node, ast.keyword):
                    text = node.arg
                if text and needle in text:
                    hits.append(path.resolve().as_posix())
                    break
    return hits
#: WS-LNK LNK-2: the ONE reader of the table outside the store. The door finds
#: a link credential before it knows the tenant, and the agent edge may not
#: import the gateway, so ``acb_auth.connector_pairing`` reads the row of the
#: credential itself. ``test_the_link_reader_only_reads_plain_columns`` pins
#: the widening: the file names the table in exactly ONE text, a SELECT of
#: ``provider``, ``status`` and the transport, by id AND the org of the
#: credential row. It names no blob column, no write verb and no row lock.
_LINK_READER = _REPO / "packages/acb_auth/acb_auth/connector_pairing.py"

#: The words that a read of the link row may never hold.
_LINK_READER_FORBIDDEN = re.compile(
    r"\b(UPDATE|INSERT|DELETE|MERGE|TRUNCATE|ALTER|DROP|CREATE|COPY|GRANT|"
    r"credentials_encrypted|FOR\s+(NO\s+KEY\s+)?UPDATE|FOR\s+(KEY\s+)?SHARE)\b",
    re.IGNORECASE,
)


def _string_texts(tree: ast.AST) -> list[str]:
    """Every string value that the source builds: a constant, an f-string
    (each placeholder as ``{}``, a constant one as its value), and a ``+``
    of such parts. A part of a larger text counts inside that text only."""

    def _text(node: ast.AST) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            parts: list[str] = []
            for value in node.values:
                if isinstance(value, ast.Constant):
                    parts.append(str(value.value))
                elif (isinstance(value, ast.FormattedValue)
                      and isinstance(value.value, ast.Constant)):
                    parts.append(str(value.value.value))
                else:
                    parts.append("{}")
            return "".join(parts)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = _text(node.left), _text(node.right)
            if left is not None and right is not None:
                return left + right
        return None

    inner: set[int] = set()
    texts: list[str] = []
    for node in ast.walk(tree):
        if id(node) in inner:
            continue
        text = _text(node)
        if text is None:
            continue
        texts.append(text)
        for child in ast.walk(node):
            if child is not node:
                inner.add(id(child))
    return texts


def _link_reader_problems(src: str) -> list[str]:
    """What breaks the widening in *src*: a name of the table outside one
    plain SELECT. An empty list means the source keeps it."""
    tree = ast.parse(src)
    problems: list[str] = []
    for node in ast.walk(tree):
        name = (node.id if isinstance(node, ast.Name)
                else node.attr if isinstance(node, ast.Attribute)
                else node.arg if isinstance(node, ast.keyword) else None)
        if name and _BLOB in name:
            problems.append(f"an identifier names the table: {name}")
    statements = [t for t in _string_texts(tree) if _BLOB in t.lower()]
    if len(statements) != 1:
        problems.append(f"{len(statements)} texts name the table, not 1")
    for text_ in statements:
        flat = " ".join(text_.split())
        if not flat.startswith("SELECT provider, status, provider_meta ->> 'transport'"):
            problems.append(f"not the plain SELECT: {flat[:80]}")
        if (f"FROM {_BLOB} WHERE id = CAST(:connection_id AS uuid) "
                "AND organization_id = CAST(:org AS uuid)") not in flat:
            problems.append("the read is not by id AND org")
        if _LINK_READER_FORBIDDEN.search(flat):
            problems.append(f"a forbidden word: {flat[:80]}")
    return problems


def test_only_the_store_names_the_connections_table() -> None:
    assert _STORE.exists()
    readers = _names([_REPO / "apps", _REPO / "packages"], _BLOB, exempt=_STORE)
    # LNK-2: the one other reader is pinned by its own test below. It must
    # still be found, or its exemption hides nothing and the pin is vacuous.
    assert _LINK_READER.resolve().as_posix() in readers
    readers = [r for r in readers if r != _LINK_READER.resolve().as_posix()]
    assert readers == [], f"Only connections/store.py may name the connections table: {readers}"
    assert _names([_STORE.parent], _BLOB) == [_STORE.resolve().as_posix()], (
        "the fence is vacuous if the store no longer names the table"
    )


def test_the_table_fence_sees_a_second_reader(tmp_path: Path) -> None:
    for i, source in enumerate((
        f"def f(r):\n    return r.{_BLOB}\n",
        f"SQL = 'SELECT {_BLOB} FROM t'\n",
        f"def g(**kw):\n    return h({_BLOB}=1)\n",
    )):
        plant = tmp_path / f"second{i}.py"
        plant.write_text(source, encoding="utf-8")
        assert _names([tmp_path], _BLOB) != [], source
        plant.unlink()


def test_the_link_reader_only_reads_plain_columns() -> None:
    """LNK-2: the one other reader keeps one plain read of the table."""
    assert _link_reader_problems(_LINK_READER.read_text(encoding="utf-8")) == []


_T = "integration" + "_connections"


@pytest.mark.parametrize("plant", [
    f'X = "UPDATE {_T} SET status = \'connected\' WHERE id = :id"',
    f'X = "INSERT INTO {_T} (id) VALUES (:id)"',
    f'X = "DELETE FROM {_T} WHERE id = :id"',
    f'X = "SELECT credentials_encrypted FROM {_T} WHERE id = :id"',
    f'X = "SELECT provider FROM {_T} WHERE id = :id FOR UPDATE"',
    'X = "UPDATE integration" + "_connections SET status = :s"',
    'X = f"UPDATE {\'integration\'}_connections SET status = :s"',
    'T = "x"\nX = f"INSERT INTO {T} " + "' + _T + ' (id) VALUES (1)"',
    f'X = "SELECT provider FROM {_T} WHERE id = :id"',
    f'{_T} = 1',
])
def test_the_link_reader_fence_sees_a_planted_second_use(plant: str) -> None:
    src = _LINK_READER.read_text(encoding="utf-8") + "\n" + plant + "\n"
    assert _link_reader_problems(src), plant


def _attr_readers(names: set[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for root in (_REPO / "apps", _REPO / "packages"):
        for path in root.rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            seen: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in names:
                    seen.add(node.attr)
                elif isinstance(node, ast.Constant) and node.value in names:
                    # getattr(settings, "crm_zoho_client_id") also counts.
                    seen.add(node.value)
            for name in seen:
                out.setdefault(name, []).append(path.resolve().as_posix())
    return out


#: Task 574: OPTIONAL in secret_check.py names the secret with a reason and
#: reads no value. Pin: test_secret_startup_check.py
#: test_the_check_reads_no_optional_secret.
_NAMES_ONLY = {(_REPO / "packages/acb_auth/acb_auth/secret_check.py").resolve().as_posix()}


def test_one_module_reads_the_zoho_client_settings() -> None:
    reader = (_REPO / "apps/services/gateway/gateway/routes/crm/connection.py").resolve().as_posix()
    found = _attr_readers({"crm_zoho_client_id", "crm_zoho_client_secret"})
    for name, files in found.items():
        assert [f for f in files if f not in _NAMES_ONLY] == [reader], (name, files)
    assert set(found) == {"crm_zoho_client_id", "crm_zoho_client_secret"}
