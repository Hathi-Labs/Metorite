"""Aroh logs match Metorite's (task 6400, AROH-GEMINI 13). Way A: Aroh settings only.

Aroh production wrote 0 ``tool_result.size`` lines and showed no served model
and no tokens for a step (task 6364 comment 2111b125). The ops filter was not
the cause: ``ops_logs.py`` already keeps the line. Two Aroh settings close it:

1. ``TOOL_RESULT_SPILL=shadow`` in the Aroh app template. Shadow writes one
   ``tool_result.size`` line for each tool step and changes no result
   (``tests/unit/test_tool_result_spill.py::TestShadow`` fences that). The code
   default stays ``off``, so Metorite does not change.
2. Two ``router_*`` ops sql templates on the Console database, where the Router
   writes one ``usage_event`` row for each model call: the served model, the
   tier, the rank in the fallback chain, and the tokens in, out and cached.
   ``ops_pgurl.py`` gives psql the Console login in its env only.

The R8 case, ``test_aroh_log_parity_r8.py``, runs both templates through
``ops_pgurl.py`` and psql on a real Console database.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
TEMPLATE = GCP / "env" / "app.env.template"
TENANT_WHERE = "u.organization_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
ROUTER_TEMPLATES = ("router_steps", "router_usage_summary")
# The env name of the Console URL. This file needs no database, and the R8
# selector (scripts/affected_tests.py) reads the plain name as an R8 gate.
URL_NAME = "CUSTOMER_CONSOLE_" + "DATABASE_URL"

sys.path.insert(0, str(GCP))
# No .pyc file in deploy/gcp: the deploy fences read every file there as text.
_bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True
import ops_logs  # noqa: E402
import ops_pgurl  # noqa: E402
import release_request  # noqa: E402

sys.dont_write_bytecode = _bytecode


def _lines(path: Path, name: str) -> list[str]:
    return [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith(f"{name}=")]


# ── 1. One tool_result.size line for each tool step ─────────────────────────

def test_the_aroh_template_turns_the_spill_to_shadow_only() -> None:
    assert _lines(TEMPLATE, "TOOL_RESULT_SPILL") == ["TOOL_RESULT_SPILL=shadow"]
    # No overlay replaces it (render_env.sh lets an overlay line win).
    for overlay in (GCP / "parity").glob("*.env"):
        assert not _lines(overlay, "TOOL_RESULT_SPILL"), overlay.name


def test_metorite_keeps_the_spill_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """The code default is unchanged, so a box with no line (Metorite) reads off."""
    from acb_common import settings as s

    monkeypatch.delenv("TOOL_RESULT_SPILL", raising=False)
    assert s.Settings.model_fields["tool_result_spill"].default == "off"


def test_the_ops_filter_keeps_the_shadow_line_as_numbers() -> None:
    raw = ('{"event": "tool_result.size", "timestamp": "2026-12-18T01:00:00Z", "tool": "query_inbox", '
           '"chars": 31000, "tokens": 7750, "source": "mcp", "untrusted": true, "would_spill": false, '
           '"oversize": false, "mode": "shadow", "run_id": "r-1", "user": "a@b.test"}')
    out = ops_logs.parse(raw)
    assert out is not None and out.startswith("2026-12-18T01:00:00Z tool_result.size ")
    assert "chars=31000" in out and "tokens=7750" in out
    # No tool name a tenant chose, no id, no person, no flag word.
    for bad in ("query_inbox", "r-1", "a@b.test", "untrusted", "shadow"):
        assert bad not in out, bad


# ── 2. The served model and the tokens of each step: the Console database ──

def test_the_router_templates_are_allowed_and_installed() -> None:
    boot = (GCP / "bootstrap.sh").read_text(encoding="utf-8")
    assert "ops_pgurl.py:ops_pgurl.py" in boot
    for name in ROUTER_TEMPLATES:
        assert name in release_request.SQL_TEMPLATES
        assert f"ops_sql/{name}.sql:ops_sql/{name}.sql" in boot


@pytest.mark.parametrize("name", ROUTER_TEMPLATES)
def test_a_router_template_binds_each_row_to_the_bound_tenant(name: str) -> None:
    """usage_event has no RLS, so the WHERE clause is the only tenant bind."""
    sql = "\n".join(ln for ln in (GCP / "ops_sql" / f"{name}.sql").read_text(encoding="utf-8").splitlines()
                    if not ln.startswith("--"))
    assert TENANT_WHERE in sql
    assert not re.search(r"(?<![A-Z_])OR(?![A-Z_])", sql.upper())
    assert "FROM usage_event u" in sql and sql.count("FROM ") == (2 if name == "router_steps" else 1)
    # The model, tier and agent leave only as one plain word.
    for col in ("agent", "tier", "model"):
        assert re.search(rf"CASE WHEN [su]\.{col} ~ '\^\[[^']+\]\{{1,[0-9]+\}}\$' THEN [su]\.{col} "
                         rf"ELSE '\(other\)' END AS {col}", sql), (name, col)


def test_ops_sql_runs_a_router_template_on_the_console_database_only() -> None:
    text = (GCP / "ops_sql.sh").read_text(encoding="utf-8")
    assert 'router_*) shift; psql_as_acb_console "$@" ;;' in text
    console = text.split("psql_as_acb_console() {", 1)[1].split("\n}\n", 1)[0]
    # Two names only, and the URL goes to the helper through the env, never as
    # an argument of psql (a command line shows in ps).
    assert f"{URL_NAME} PGSSLROOTCERT || exit 2" in console
    assert console.count("export_names") == 1
    assert 'exec python3 -I "$3"' in console and "default_transaction_read_only=on" in console
    assert "-d " not in console
    # Both psql runs (the org list and the script) take the same switch.
    assert text.count('run_psql "$1"') == 2


def test_the_print_mode_takes_a_router_template() -> None:
    o1 = "1" * 8 + "-1111-1111-1111-" + "1" * 12
    r = subprocess.run(["bash", str(GCP / "ops_sql.sh"), "--print", "router_steps"], input=f"{o1}\n",
                       capture_output=True, text=True, timeout=30,
                       env={**os.environ, "AROH_AGENT_LIB": str(GCP)})
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[0] == "BEGIN READ ONLY;" and "FROM usage_event u" in r.stdout


# ── 3. ops_pgurl.py: the Console login reaches psql's env only ──────────────

PASSWORD = "p@ss:w/rd" + "x" * 3


def _url(password: str = PASSWORD) -> str:
    from urllib.parse import quote

    return f"postgresql+psycopg://owner:{quote(password, safe='')}@10.44.0.3:5432/console?sslmode=verify-ca"


def test_pg_env_reads_the_console_url() -> None:
    assert ops_pgurl.pg_env(_url()) == {
        "PGHOST": "10.44.0.3", "PGPORT": "5432", "PGUSER": "owner", "PGDATABASE": "console",
        "PGPASSWORD": PASSWORD, "PGSSLMODE": "verify-ca",
    }


@pytest.mark.parametrize("bad", ["", "mysql://u:p@h/db", "postgresql://h/db", "postgresql://u@/db",
                                 "postgresql://u:p@h:99999/db", "postgresql://u:p@h/"])
def test_pg_env_refuses_a_url_that_does_not_name_a_login(bad: str) -> None:
    assert ops_pgurl.pg_env(bad) is None


def test_the_helper_gives_psql_the_login_in_its_env_only(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict = {}

    def _exec(file: str, args: list[str], env: dict[str, str]) -> None:
        seen.update(file=file, args=args, env=env)
        raise SystemExit(0)

    monkeypatch.setattr(ops_pgurl.os, "execvpe", _exec)
    monkeypatch.setenv(URL_NAME, _url())
    monkeypatch.setenv("PGHOST", "elsewhere")       # the app login never wins
    monkeypatch.setenv("PGSERVICE", "other")         # nor any other PG* name
    monkeypatch.setenv("PGOPTIONS", "-c default_transaction_read_only=on")
    with pytest.raises(SystemExit):
        ops_pgurl.main(["-X", "-f", "-"])
    assert seen["file"] == "psql" and seen["args"] == ["psql", "-X", "-f", "-"]
    assert PASSWORD not in " ".join(seen["args"])
    env = seen["env"]
    assert env["PGHOST"] == "10.44.0.3" and env["PGPASSWORD"] == PASSWORD
    assert "PGSERVICE" not in env and URL_NAME not in env
    assert env["PGOPTIONS"] == "-c default_transaction_read_only=on"


def test_a_bad_url_stops_with_one_fixed_line(monkeypatch: pytest.MonkeyPatch,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(URL_NAME, "mysql://owner:" + PASSWORD + "@h/db")
    assert ops_pgurl.main([]) == 2
    out = capsys.readouterr()
    assert out.out == "" and out.err == "!! the Console database URL is missing or does not parse\n"
