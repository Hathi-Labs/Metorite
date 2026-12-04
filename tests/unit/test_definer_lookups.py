"""Hermetic fence of migration 550, the acb_definer lookups (AROH-1c, task 4416).

It reads the ladder as text, so it runs with no database. The R8 half is
``tests/unit/test_definer_lookups_r8.py``.

What it holds:

1. Every SECURITY DEFINER function of the ladder whose guard reads
   ``rolbypassrls`` (a lookup that must see every tenant) is one of the 9 that
   550 moves to ``acb_definer``. A new cross-tenant lookup must join 550's rule.
2. The old files that define the 9 are frozen. The runner re-applies an edited
   file (``scripts/apply_migrations.sh``), and its old CREATE OR REPLACE would
   put the old guard back on a function that ``acb_definer`` owns: NULL
   everywhere, and "must be owner" on Cloud SQL.
3. A later file that replaces one of the 9 takes the steps of 550.
4. 550 itself: each body is the original body, byte for byte, with one more
   term in its guard. The policies are SELECT only, ``USING (true)``, to
   ``acb_definer``. The role gets no power and no write.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from tests.unit import _definer_lookups as dl

_LADDER = Path(__file__).resolve().parents[2] / "infra" / "postgres"

#: The files that define the 9 lookups before 550, and their sha256. A change
#: here re-applies the file on every box. Write a new migration instead.
_FROZEN = {
    "222_chat_session_exists.sql": "e73c787adc6fa42b6561419986989b9c2b568b946111b0d975300e93b41c053f",
    "230_wa_accounts_cloud_number_owner.sql": "e1f82d08b017711e49081adab5aacc9d8ff2bacb22663629f1ed81299a153ba1",
    "236_whatsapp_member_link_lookups.sql": "75bb4a0a91d187ac538ace7c0b8cb5da8ff86c5c1be8d8c14796b70e75815d2a",
    "263_email_gmail_grant_shared.sql": "73c701f5f97f2d5894848dd7f4f1668e785356a5ba3b42d36538fc2e0d302fa5",
    "282_github_app.sql": "bb8268f0d76e3a24ec7086a6eb51bf9f6f721d14dc552d98c86302869dd141df",
    "300_kb_sources.sql": "7faa7135af50f0d6aadfd3a71ecd069bbb5cfd937771039611e17505b09f0780",
    "425_calendar_grant_shared.sql": "2cdb84857f18a2d626ad14a976063c98c065e9548585634af2e316a9d68e8172",
    "466_failure_store.sql": "ee3b6634f03381be43e48e5500cfa93ccb0563943c7ed5777648fbe8a77981e2",
    "540_notes_meeting_org.sql": "cb995cb7af896ffc7d4d3ebcb2b791711b0f998cd7e75a956fdb1cb61c9bfe66",
}

_NUMBERED = re.compile(r"^(\d+)_.*\.sql$")

#: One function definition: its name, its argument text, the text before the
#: body, the dollar-quoted body and the text after it, up to the semicolon.
_FUNCTION = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(?:public\.)?([a-z_][a-z0-9_]*)\s*"
    r"\((.*?)\)(.*?)\$([a-z_]*)\$(.*?)\$\4\$(.*?);",
    re.IGNORECASE | re.DOTALL,
)

#: The term that 550 adds to each guard, as the body holds it (any indent).
_TERM = re.compile(
    r"\n[ ]*-- 550 \(AROH-1c\): or a permissive SELECT policy USING \(true\) for\n"
    r"[ ]*-- this owner on this table \(acb_definer, with no bypass\)\.\n"
    r"[ ]*OR EXISTS \(SELECT 1 FROM pg_catalog\.pg_policy p\n"
    r"[ ]*WHERE p\.polrelid = c\.oid\n"
    r"[ ]*AND p\.polpermissive\n"
    r"[ ]*AND p\.polcmd IN \('r', '\*'\)\n"
    r"[ ]*AND r\.oid = ANY \(p\.polroles\)\n"
    r"[ ]*AND pg_catalog\.pg_get_expr\(p\.polqual, p\.polrelid\) = 'true'\)"
)


def _ladder() -> list[Path]:
    found = [(int(m.group(1)), p) for p in _LADDER.glob("*.sql")
             if (m := _NUMBERED.match(p.name))]
    return [p for _, p in sorted(found)]


def _functions(path: Path) -> list[tuple[str, str, str]]:
    """(name, attributes, body) of each function that *path* defines."""
    sql = path.read_text(encoding="utf-8")
    return [(m.group(1).lower(), m.group(3) + " " + m.group(6), m.group(5))
            for m in _FUNCTION.finditer(sql)]


def _name(signature: str) -> str:
    return signature.split("(", 1)[0]


_NAMES = {_name(s) for s in dl.LOOKUPS}
#: The 9 of 550 and each later lookup (``dl.LATER_LOOKUPS``).
_ALL_NAMES = {_name(s) for s in dl.ALL_LOOKUPS}


def test_each_cross_tenant_definer_is_one_of_the_nine() -> None:
    """A lookup that checks for bypass must be owned by acb_definer, or it sees
    no row where no role has BYPASSRLS."""
    found = set()
    migration = dl.definer_migration()
    for path in _ladder():
        if path == migration:
            continue
        for name, attrs, body in _functions(path):
            if re.search(r"SECURITY\s+DEFINER", attrs, re.I) and "rolbypassrls" in body:
                found.add(name)
    assert found == _ALL_NAMES, (
        f"cross-tenant definer lookups {sorted(found - _ALL_NAMES)} are not in "
        f"the list (tests/unit/_definer_lookups.py LOOKUPS or LATER_LOOKUPS); "
        f"{sorted(_ALL_NAMES - found)} no longer exist")


def test_the_old_lookup_files_are_frozen() -> None:
    for name, want in _FROZEN.items():
        got = hashlib.sha256((_LADDER / name).read_bytes()).hexdigest()
        assert got == want, (
            f"{name} changed. The runner re-applies a changed file, and its "
            "CREATE OR REPLACE puts the old guard back on a function that "
            "acb_definer owns: the lookup answers NULL on every box, and Cloud "
            "SQL refuses it ('must be owner'). Write a new migration with the "
            "steps of 550 instead (infra/postgres/README.md).")


def test_the_frozen_list_holds_every_old_file_of_the_nine() -> None:
    migration = dl.definer_migration()
    holders = {p.name for p in _ladder() if p != migration
               and int(_NUMBERED.match(p.name).group(1)) < int(_NUMBERED.match(migration.name).group(1))
               and {n for n, _, _ in _functions(p)} & _NAMES}
    assert holders == set(_FROZEN)


def test_a_later_file_that_replaces_a_lookup_takes_the_steps_of_550() -> None:
    migration = dl.definer_migration()
    after = [p for p in _ladder()
             if int(_NUMBERED.match(p.name).group(1)) > int(_NUMBERED.match(migration.name).group(1))]
    for path in after:
        names = {n for n, _, _ in _functions(path)} & _ALL_NAMES
        if not names:
            continue
        sql = path.read_text(encoding="utf-8")
        for need in ("GRANT CREATE ON SCHEMA public TO acb_definer",
                     "SET ROLE acb_definer", "RESET ROLE",
                     "REVOKE CREATE ON SCHEMA public FROM acb_definer"):
            assert need in sql, f"{path.name} replaces {sorted(names)} without `{need}`"
        for name, _, body in _functions(path):
            if name in names:
                assert _TERM.search(body), f"{path.name}: {name} lost the policy term of its guard"


def test_each_later_lookup_is_made_by_one_file_with_the_steps_of_550() -> None:
    """A lookup of ``LATER_LOOKUPS`` is created as acb_definer, between the
    grant and the revoke of CREATE, and EXECUTE never goes to PUBLIC."""
    files = dl.later_migrations()
    for sig in dl.LATER_LOOKUPS:
        name = _name(sig)
        makers = [p for p in files if name in {n for n, _, _ in _functions(p)}]
        assert len(makers) == 1, f"{sig}: expected one file, found {makers}"
        code = re.sub(r"--[^\n]*", "", makers[0].read_text(encoding="utf-8"))
        grant_create = code.index("GRANT CREATE ON SCHEMA public TO acb_definer")
        set_role = code.index("SET ROLE acb_definer;")
        create = code.index(f"FUNCTION public.{name}(", set_role)
        reset_role = code.index("RESET ROLE;")
        revoke_create = code.index("REVOKE CREATE ON SCHEMA public FROM acb_definer")
        assert grant_create < set_role < create < reset_role < revoke_create, sig
        assert f"REVOKE ALL ON FUNCTION public.{name}(text) FROM PUBLIC" in code, sig
        attrs = next(a for n, a, _ in _functions(makers[0]) if n == name)
        assert "search_path TO 'pg_catalog', 'pg_temp'" in attrs, sig


def _original_bodies() -> dict[str, str]:
    """The newest body of each of the 9 before 550."""
    migration = dl.definer_migration()
    out: dict[str, str] = {}
    for path in _ladder():
        if path == migration:
            break
        for name, _, body in _functions(path):
            if name in _NAMES:
                out[name] = body
    return out


def test_550_keeps_each_body_and_adds_one_guard_term() -> None:
    old = _original_bodies()
    new = {n: (a, b) for n, a, b in _functions(dl.definer_migration())}
    assert set(new) == _NAMES
    for name in sorted(_NAMES):
        attrs, body = new[name]
        assert re.search(r"SECURITY\s+DEFINER", attrs), name
        assert "search_path TO 'pg_catalog', 'pg_temp'" in attrs, name
        assert len(_TERM.findall(body)) == 1, f"{name}: the guard term is not there once"
        assert _TERM.sub("", body) == old[name], (
            f"{name}: 550's body differs from the original by more than the guard term")


def test_550_moves_each_lookup_in_the_right_order() -> None:
    sql = dl.definer_migration().read_text(encoding="utf-8")
    code = re.sub(r"--[^\n]*", "", sql)
    grant_create = code.index("GRANT CREATE ON SCHEMA public TO acb_definer")
    set_role = code.index("SET ROLE acb_definer;")
    reset_role = code.index("RESET ROLE;")
    revoke_create = code.index("REVOKE CREATE ON SCHEMA public FROM acb_definer")
    assert grant_create < set_role < reset_role < revoke_create
    for sig in dl.LOOKUPS:
        name, args = sig[:-1].split("(", 1)
        args_re = r",\s*".join(re.escape(a) for a in args.split(",")) if args else ""
        owner = re.search(
            rf"ALTER FUNCTION public\.{name}\({args_re}\) OWNER TO acb_definer;", code)
        assert owner, f"550 does not move {sig}"
        assert grant_create < owner.start() < set_role, sig
    for m in _FUNCTION.finditer(code):
        assert set_role < m.start() < reset_role, f"{m.group(1)} is not replaced as acb_definer"


def test_550_policies_are_select_only_and_true_to_the_role() -> None:
    code = re.sub(r"--[^\n]*", "", dl.definer_migration().read_text(encoding="utf-8"))
    policies = re.findall(r"CREATE POLICY\s+(\w+)\s+ON\s+public\.(\w+)\s+(.*?);", code, re.S)
    assert sorted(t for _, t, _ in policies) == sorted(dl.POLICY_TABLES)
    for name, table, rest in policies:
        assert name == f"{table}_definer_read"
        assert " ".join(rest.split()) == "AS PERMISSIVE FOR SELECT TO acb_definer USING (true)"
        assert f"DROP POLICY IF EXISTS {name} ON public.{table};" in code


def test_550_gives_the_role_no_power_and_no_write() -> None:
    code = re.sub(r"--[^\n]*", "", dl.definer_migration().read_text(encoding="utf-8"))
    assert "CREATE ROLE acb_definer NOLOGIN NOINHERIT;" in code
    # Steps 6 to 9 (the move, the new bodies, the grant back, the revoke) run in
    # one transaction, so no session sees the lookups half moved. The policies
    # run before it, so a lock on a busy table lasts one statement.
    begin = code.index("\nBEGIN;")
    assert code.rstrip().endswith("COMMIT;"), "550 ends its transaction at the end"
    assert code.count("\nBEGIN;") == 1
    assert begin < code.index("GRANT CREATE ON SCHEMA public TO acb_definer"), \
        "the CREATE on the schema is granted inside the transaction"
    assert begin < code.index("ALTER FUNCTION public.chat_session_exists"), \
        "the move and the new bodies are in one transaction"
    assert code.rindex("CREATE POLICY") < begin, "the policies run before the transaction"
    assert not re.search(r"\bALTER\s+ROLE\b", code, re.I)
    assert not re.search(r"\bWITH\s+(SUPERUSER|BYPASSRLS|REPLICATION|LOGIN)\b", code, re.I)
    assert "WITH INHERIT FALSE, SET TRUE" in code
    targets = set(re.findall(r"GRANT\s+acb_definer\s+TO\s+([A-Za-z_%]+)", code, re.I))
    # CURRENT_USER: the owner that runs the ladder. %: the RAISE text that names
    # the GRANT a maker must run for another owner.
    assert targets <= {"CURRENT_USER", "%"}, \
        f"only the owner that runs the ladder may join acb_definer: {targets}"
    grants = re.findall(r"GRANT\s+(.*?)\s+ON\s+(?:TABLE\s+)?(.*?)\s+TO\s+acb_definer", code, re.S)
    tables = [g for g in grants if "SCHEMA" not in g[1]]
    assert [g[0] for g in tables] == ["SELECT"]
    granted = {t.strip().removeprefix("public.") for t in tables[0][1].split(",")}
    assert granted == set(dl.SELECT_TABLES)


def test_a_later_policy_table_gets_the_policy_and_the_grant_of_550() -> None:
    """A lookup of ``LATER_LOOKUPS`` that reads a NEW table (``public_doors``,
    STU-O1) adds the read in the shape of 550 step 4 and step 5: one SELECT
    grant, and one permissive SELECT policy ``USING (true)`` to acb_definer.
    It is in one later file, and 550 never names the table."""
    sql550 = dl.definer_migration().read_text(encoding="utf-8")
    later = [p for p in _ladder()
             if int(_NUMBERED.match(p.name).group(1))
             > int(_NUMBERED.match(dl.definer_migration().name).group(1))]
    for table in dl.LATER_POLICY_TABLES:
        assert f"public.{table}" not in sql550, table
        assert table not in dl.POLICY_TABLES, table
        name = f"{table}_definer_read"
        makers = [p for p in later if f"CREATE POLICY {name}" in p.read_text(encoding="utf-8")]
        assert len(makers) == 1, f"{table}: expected one file, found {makers}"
        code = re.sub(r"--[^\n]*", "", makers[0].read_text(encoding="utf-8"))
        assert f"GRANT SELECT ON TABLE public.{table} TO acb_definer;" in code, table
        assert f"DROP POLICY IF EXISTS {name} ON public.{table};" in code, table
        policy = re.search(rf"CREATE POLICY {name} ON public\.{table}\s+(.*?);", code, re.S)
        assert policy and " ".join(policy.group(1).split()) == (
            "AS PERMISSIVE FOR SELECT TO acb_definer USING (true)"), table
        assert not re.search(rf"GRANT\s+(INSERT|UPDATE|DELETE|ALL)[^;]*public\.{table}"
                             r"[^;]*TO\s+acb_definer", code, re.I), table
        assert any(table in ts for ts in dl.LATER_LOOKUPS.values()), table
