"""SGN-3 (task 6616): one module names the table of the domain claims.

Spec: ``project-docs/specs/signin_and_joining.md`` §4.2. Any session reads
``organization_domain``, so RLS does not scope a SELECT of it. A second reader
that forgets its ``organization_id`` predicate would read the claims of each
company. So only ``acb_auth/access.py`` names the table, and this file fails
when another product file does.

The generator of the tenant policies names it too, in ``OPEN_READ``. That entry
is the security review of the class. Hermetic: it reads files only.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from tests.unit.test_tenant_coverage import _generator

ROOT = Path(__file__).resolve().parents[2]
LADDER = ROOT / "infra" / "postgres"
NAME = re.compile(r"\borganization_domain\b")
TABLE = "organization_domain"

#: The one reader and writer, and the generator of the policies.
ALLOWED = {"packages/acb_auth/acb_auth/access.py", "scripts/gen_tenant_migration.py"}
#: The schema itself, its snapshot, the tests and the documents.
SCHEMA = re.compile(r"(infra/postgres/|tests/|project-docs/|docs/)|.*\.md$")


def _migration() -> str:
    [path] = [p for p in LADDER.glob("[0-9]*_*.sql")
              if f"CREATE TABLE IF NOT EXISTS {TABLE} " in p.read_text(encoding="utf-8")]
    return path.read_text(encoding="utf-8")


def _code(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _naming(files: dict[str, str]) -> set[str]:
    return {name for name, body in files.items() if NAME.search(body)}


def test_only_the_access_module_names_the_table() -> None:
    listed = subprocess.run(
        ["git", "grep", "-lwI", "--untracked", TABLE], cwd=ROOT,
        capture_output=True, text=True, encoding="utf-8", check=False).stdout.split()
    naming = _naming({f: (ROOT / f).read_text(encoding="utf-8")
                      for f in listed if not SCHEMA.match(f)})
    assert naming >= ALLOWED, "the search found nothing, so this fence proves nothing"
    assert naming == ALLOWED, (
        f"{sorted(naming - ALLOWED)} names {TABLE}. Any session reads that table, so a second "
        "reader can leak the claims of each company. Add a function to acb_auth/access.py."
    )


def test_the_search_can_fail() -> None:
    assert _naming({"a.py": f'"SELECT 1 FROM {TABLE}"', "b.py": "test_organization_domain_r8"}) == {"a.py"}


def test_the_migration_adds_one_table_and_writes_no_row() -> None:
    """R6, and non-goal 2 of the spec: no company that exists gets a claim."""
    code = _code(_migration())
    assert re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", code) == [TABLE]
    assert not re.search(r"\b(INSERT\s+INTO|COPY|MERGE\s+INTO)\b", code, re.I)
    assert not re.search(r"\b(UPDATE|DELETE\s+FROM)\s+\w+\s+(SET|WHERE)\b", code, re.I)
    assert not re.search(r"\bDROP\s+(TABLE|COLUMN)\b", code, re.I)
    assert "SECURITY DEFINER" not in code, "D264: another one needs an owner decision"
    assert re.search(r"organization_id\s+UUID NOT NULL REFERENCES organization \(id\) "
                     r"ON DELETE CASCADE", code)


def test_the_table_holds_no_address_of_a_person() -> None:
    body = _code(_migration()).split(f"CREATE TABLE IF NOT EXISTS {TABLE} (", 1)[1].split("\n);", 1)[0]
    columns = re.findall(r"^    ([a-z_]+)\s+(?:UUID|TEXT|TIMESTAMPTZ)", body, re.M)
    assert columns == ["organization_id", "domain", "join_mode", "proof", "set_at"]


def test_the_grants_are_the_shape_of_582() -> None:
    sql = _migration()
    assert f"REVOKE ALL ON TABLE {TABLE} FROM PUBLIC;" in sql
    assert "ARRAY['anon', 'authenticated', 'service_role']" in sql
    assert f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {TABLE} TO acb_app;" in sql


def test_the_table_is_the_one_open_read_table_and_never_exempt() -> None:
    """The class is a review, so it grows on purpose only. An OPEN_READ table is
    scoped: it is in the generated phases, with the tenant policy of each table."""
    gen = _generator()
    assert set(gen.OPEN_READ) == {TABLE}, "a new open-read table needs its own security review"
    assert gen.OPEN_READ[TABLE].strip()
    assert TABLE in gen.discover_tables()
    assert not set(gen.OPEN_READ) & (set(gen.EXEMPT) | set(gen.HOMONYM_BLOCKED))


def test_both_policies_agree_in_the_migration_and_in_the_generated_phase() -> None:
    """The ladder and ``generated/04`` build one shape. The open policy is for
    SELECT alone: ``FOR ALL`` there would open each write."""
    gen = _generator()
    generated = (LADDER / "generated" / "04_policies.sql").read_text(encoding="utf-8")
    rhs = gen.TENANT_PREDICATE_RHS
    for sql in (_code(_migration()), _code(generated), _code(gen.gen_policies([TABLE]))):
        flat = " ".join(sql.split())
        policies = re.findall(rf"CREATE POLICY (\w+) ON {TABLE} ([^;]*);", flat)
        assert sorted(policies) == [
            (f"{TABLE}_open_read", "FOR SELECT USING (true)"),
            (f"{TABLE}_tenant_isolation",
             f"USING (organization_id = {rhs}) WITH CHECK (organization_id = {rhs})"),
        ]
        assert f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY" in flat


def test_a_plain_tenant_table_gets_no_open_policy() -> None:
    assert "_open_read" not in _generator().gen_policies(["some_table"])
