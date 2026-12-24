"""FS-4 (task 5831): no migration adds a GIN index on ``email_messages`` again
without a note.

Under FORCE ROW LEVEL SECURITY the app role gets no index condition from
``to_tsvector``, ``||``, ``->>`` or ``@@``, because they are not LEAKPROOF
(``docs/rls_and_indexes.md``). The search reads the stored column
``COALESCE(em.fts, <the expression>)`` of migration 314, and that is not the
indexed expression either. So the two GIN expression indexes of migrations 17
and 72 served no read, and each new mail paid to update them. Production on
2026-12-09: 194 MB and one scan, and 32 MB and no scan. The migration
``*_email_messages_drop_fts_gin.sql`` drops them.

The rule: a numbered migration that creates a GIN index on ``email_messages``
carries a comment line ``-- rls-index-ok: <reason>``. The reason names the read
that uses the index and the role that runs it. A GIN index on a column, such as
``fts``, is in the rule too: ``@@`` is not LEAKPROOF, so the app role cannot
use it either (migration 314 says so).

The frozen pair: 17 and 72 build the two indexes, and they stay as they are. A
fresh ladder builds both, and the drop file removes them after. Do not edit 17
or 72: a changed checksum makes the runner apply the file again.

Hermetic: it reads files only. Each R8 suite that replays the ladder runs the
drop on a real Postgres, in a transaction and so with no CONCURRENTLY. Only
``scripts/apply_migrations.sh`` runs the statement as it is written.

⚠️ **Advisory, not fenced (R7):** an index that ``EXECUTE format(...)`` builds
from pieces, such as a table name in a variable, is out of reach of a text
scan. One ``rls-index-ok`` line also covers each GIN index of its file, and a
``--`` inside a string literal cuts the rest of that line from the scan.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_LADDER = _ROOT / "infra" / "postgres"

#: The drop file, found by NAME: the number changes when a merge renumbers it (R1).
_DROP_GLOB = "[0-9]*_email_messages_drop_fts_gin.sql"

#: (file, index) for each GIN index on email_messages that the drop file
#: removes. History: NEVER add a pair here. Write the note instead.
_FROZEN = frozenset({
    ("17_email_accounts.sql", "idx_email_messages_fts"),
    ("72_email_search_fts.sql", "idx_email_messages_fts_body"),
})

_STATEMENT = re.compile(r"\bCREATE\s+(?:UNIQUE\s+)?INDEX\b[^;]*;", re.I | re.S)
_ON_EMAIL_MESSAGES_GIN = re.compile(
    r"\bON\s+(?:ONLY\s+)?(?:public\.)?\"?email_messages\"?\s+USING\s+gin\b", re.I)
_INDEX_NAME = re.compile(
    r"\bINDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)\"?\s+ON\b", re.I)
_NOTE = re.compile(r"^\s*--\s*rls-index-ok:\s*(.*)$", re.MULTILINE)  # a comment line only


def _strip_comments(sql: str) -> str:
    """Drop ``/* */`` blocks and ``--`` line comments."""
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)


def gin_indexes_on_email_messages(sql: str) -> list[str]:
    """The name of each GIN index on ``email_messages`` that *sql* creates."""
    names = []
    for m in _STATEMENT.finditer(_strip_comments(sql)):
        stmt = m.group(0)
        if _ON_EMAIL_MESSAGES_GIN.search(stmt):
            name = _INDEX_NAME.search(stmt)
            names.append(name.group(1) if name else "<no name>")
    return names


def note_reason(sql: str) -> str | None:
    """The reason of the ``-- rls-index-ok:`` note, or None with no note."""
    m = _NOTE.search(sql)
    return m.group(1).strip() if m else None


def _numbered() -> list[Path]:
    return sorted(_LADDER.glob("[0-9]*_*.sql"), key=lambda p: int(p.name.split("_")[0]))


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _found() -> set[tuple[str, str]]:
    return {(p.name, name) for p in _numbered()
            for name in gin_indexes_on_email_messages(_read(p))}


def _drop_file() -> Path:
    found = sorted(_LADDER.glob(_DROP_GLOB))
    assert len(found) == 1, f"expected one {_DROP_GLOB}, found {found}"
    return found[0]


# ── The scanner itself ──────────────────────────────────────────────────────


@pytest.mark.parametrize("sql", [
    # the form of 17
    "CREATE INDEX IF NOT EXISTS idx_a ON email_messages USING GIN(\n"
    "  to_tsvector('english', coalesce(subject, '')));",
    "create index concurrently if not exists idx_b on public.email_messages "
    "using gin (to_tsvector('english', body_text));",
    "CREATE INDEX idx_c ON ONLY \"email_messages\" USING gin (fts);",
    "CREATE INDEX idx_d ON email_messages USING gin (from_address jsonb_path_ops);",
])
def test_the_scanner_finds_a_gin_index_on_email_messages(sql: str) -> None:
    assert len(gin_indexes_on_email_messages(sql)) == 1, sql


@pytest.mark.parametrize("sql", [
    "CREATE INDEX idx_e ON email_messages (account_id, received_at DESC);",
    "CREATE INDEX idx_f ON email_messages USING btree (account_id);",
    "CREATE INDEX idx_g ON email_messages_archive USING gin (fts);",
    "CREATE INDEX idx_h ON kb_chunks USING gin (tsv);",
    "-- CREATE INDEX idx_i ON email_messages USING gin (fts);\nSELECT 1;",
    "/* CREATE INDEX idx_j ON email_messages USING gin (fts); */ SELECT 1;",
    "DROP INDEX CONCURRENTLY IF EXISTS idx_email_messages_fts;",
])
def test_the_scanner_skips_what_is_not_a_gin_index_on_email_messages(sql: str) -> None:
    assert gin_indexes_on_email_messages(sql) == [], sql


def test_the_scanner_reads_the_index_name() -> None:
    sql = ("CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_k\n"
           "    ON email_messages USING gin (fts);")
    assert gin_indexes_on_email_messages(sql) == ["idx_k"]


def test_a_note_inside_a_string_does_not_count() -> None:
    assert note_reason("SELECT '-- rls-index-ok: the owner reads it as admin';") is None
    assert note_reason("-- rls-index-ok: the owner reads it as admin\n") == (
        "the owner reads it as admin")


# ── The ladder ──────────────────────────────────────────────────────────────


def test_no_migration_adds_a_gin_index_on_email_messages_without_a_note() -> None:
    """A new GIN index on email_messages carries ``-- rls-index-ok: <reason>``."""
    bad = sorted(
        f"{name} in {path.name}" for path in _numbered()
        for name in gin_indexes_on_email_messages(_read(path))
        if (path.name, name) not in _FROZEN and note_reason(_read(path)) is None)
    assert bad == [], (
        "a GIN index on email_messages serves no read of the app role under FORCE "
        "RLS (docs/rls_and_indexes.md), and each new mail pays to update it. Drop "
        "it, or add the line '-- rls-index-ok: <the read and its role>': " + str(bad))


def test_each_note_gives_a_reason() -> None:
    bare = [p.name for p in _numbered()
            if (why := note_reason(_read(p))) is not None and len(why.split()) < 4]
    assert bare == [], f"give each rls-index-ok note a reason of a few words: {bare}"


def test_the_frozen_pairs_are_still_in_the_ladder() -> None:
    """The frozen list names only what is there. A pair that is gone is stale."""
    found = _found()
    assert found >= _FROZEN, sorted(_FROZEN - found)


#: The sha256 of each frozen file, with LF line ends, as the runner reads it on
#: the box. NEVER change a value here: change the schema in a new migration.
_FROZEN_SHA256 = {
    "17_email_accounts.sql":
        "a7bbaf2393f7e74a980193efc91c9c23e1b6c889dacf3d135f32cd8e89e77751",
    "72_email_search_fts.sql":
        "1b0c4d22ef9f9e0af1f532cc3b55ef47d194b4fd0976d8d558dcfb0f0261c34e",
}


def test_the_frozen_files_are_not_edited() -> None:
    """An edit makes the runner apply the file again (``apply_migrations.sh``,
    the ``changed`` state). That builds the dropped GIN index again, with no
    CONCURRENTLY, and the drop file does not run a second time."""
    assert set(_FROZEN_SHA256) == {name for name, _ in _FROZEN}
    for name, want in _FROZEN_SHA256.items():
        data = (_LADDER / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(data).hexdigest() == want, (
            f"{name} changed. The deploy would apply it again and build the GIN "
            "index of FS-4 again. Put your change in a new migration."
        )


def test_the_drop_file_drops_each_frozen_index_concurrently() -> None:
    path = _drop_file()
    sql = _read(path)
    statements = [" ".join(s.split()) + ";" for s in _strip_comments(sql).split(";")
                  if s.strip()]
    assert statements == [
        "SET lock_timeout = '10min';",
        "DROP INDEX CONCURRENTLY IF EXISTS idx_email_messages_fts_body;",
        "DROP INDEX CONCURRENTLY IF EXISTS idx_email_messages_fts;",
        "RESET lock_timeout;",
    ], statements
    # CONCURRENTLY cannot run inside a transaction block. The runner pipes the
    # file to psql with no single transaction, so the file opens none.
    assert not re.search(r"\b(BEGIN|COMMIT|START\s+TRANSACTION)\b",
                         _strip_comments(sql), re.I)
    dropped = set(re.findall(r"DROP INDEX CONCURRENTLY IF EXISTS (\w+);", " ".join(statements)))
    assert dropped == {name for _, name in _FROZEN}


def test_the_drop_file_runs_after_the_files_that_build_the_indexes() -> None:
    number = int(_drop_file().name.split("_")[0])
    builders = [int(f.split("_")[0]) for f, _ in _FROZEN]
    # 314 adds email_messages.fts, the column that the search reads.
    stored = next(_LADDER.glob("[0-9]*_email_messages_fts_column.sql"))
    assert number > max([*builders, int(stored.name.split("_")[0])])
