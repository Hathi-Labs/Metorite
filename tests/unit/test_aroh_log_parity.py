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

The R8 case at the end runs both templates through ``ops_pgurl.py`` and psql
on a real Console database.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
TEMPLATE = GCP / "env" / "app.env.template"
TENANT_WHERE = "u.organization_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
ROUTER_TEMPLATES = ("router_steps", "router_usage_summary")

sys.path.insert(0, str(GCP))
import ops_logs  # noqa: E402
import ops_pgurl  # noqa: E402
import release_request  # noqa: E402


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
    assert 'CUSTOMER_CONSOLE_DATABASE_URL PGSSLROOTCERT || exit 2' in console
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
    monkeypatch.setenv("CUSTOMER_CONSOLE_DATABASE_URL", _url())
    monkeypatch.setenv("PGHOST", "elsewhere")       # the app login never wins
    monkeypatch.setenv("PGSERVICE", "other")         # nor any other PG* name
    monkeypatch.setenv("PGOPTIONS", "-c default_transaction_read_only=on")
    with pytest.raises(SystemExit):
        ops_pgurl.main(["-X", "-f", "-"])
    assert seen["file"] == "psql" and seen["args"] == ["psql", "-X", "-f", "-"]
    assert PASSWORD not in " ".join(seen["args"])
    env = seen["env"]
    assert env["PGHOST"] == "10.44.0.3" and env["PGPASSWORD"] == PASSWORD
    assert "PGSERVICE" not in env and "CUSTOMER_CONSOLE_DATABASE_URL" not in env
    assert env["PGOPTIONS"] == "-c default_transaction_read_only=on"


def test_a_bad_url_stops_with_one_fixed_line(monkeypatch: pytest.MonkeyPatch,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("CUSTOMER_CONSOLE_DATABASE_URL", "mysql://owner:" + PASSWORD + "@h/db")
    assert ops_pgurl.main([]) == 2
    out = capsys.readouterr()
    assert out.out == "" and out.err == "!! the Console database URL is missing or does not parse\n"


# ── 4. R8: both templates on a real Console database ────────────────────────

_CC_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()


@pytest.mark.skipif(not _CC_URL, reason=(
    "CUSTOMER_CONSOLE_DATABASE_URL unset: R8 needs a REAL Postgres. A skip here is not a pass."))
def test_r8_the_router_templates_run_on_the_console_database() -> None:
    from sqlalchemy import create_engine, text

    from tests.unit._customer_console_ladder import apply_ladder

    eng = create_engine(_CC_URL, future=True)
    tag = uuid.uuid4().hex[:8]
    run_a, run_b = f"run-{tag}-a", f"run-{tag}-b"
    try:
        with eng.begin() as conn:
            apply_ladder(conn)
            org, other = (conn.execute(text("INSERT INTO organization (slug, name) VALUES (:s, :s) RETURNING id"),
                                       {"s": f"lp-{tag}-{i}"}).scalar_one() for i in (1, 2))
            rows = [
                (org, run_a, "orchestrator", "tier-balanced", "gemini/gemini-4-hydrogen", 1, 30000, 120, 20000, None, 3),
                (org, run_a, "orchestrator", "tier-balanced", "gemini/gemini-3.8-flash", 2, 31000, 80, 0, None, 2),
                (org, run_b, "orchestrator", "tier-balanced", "gemini/gemini-4-hydrogen", 1, 5, 0, 0,
                 "insufficient_credits", 1),
                (org, None, "decide", "tier-decide", "gemini/gemini-3.5-flash-lite", 1, 900, 40, 0, None, 1),
                (other, run_a, "orchestrator", "tier-fast", "gemini/gemini-3.8-flash", 1, 7, 7, 0, None, 1),
            ]
            for o, run, agent, tier, model, rank, p, c, cached, refusal, mins_ago in rows:
                conn.execute(text(
                    "INSERT INTO usage_event (organization_id, request_id, user_email, agent, model, tier, "
                    "served_rank, prompt_tokens, completion_tokens, cached_tokens, refusal_reason, run_id, "
                    "created_at) VALUES (:o, :rq, 'a@b.test', :a, :m, :t, :r, :p, :c, :k, :ref, :run, "
                    "now() - make_interval(mins => :ago))"),
                    {"o": o, "rq": f"rq-{uuid.uuid4().hex}", "a": agent, "m": model, "t": tier, "r": rank,
                     "p": p, "c": c, "k": cached, "ref": refusal, "run": run, "ago": mins_ago})
        out = {}
        for name in ROUTER_TEMPLATES:
            script = subprocess.run(["bash", str(GCP / "ops_sql.sh"), "--print", name], input=f"{org}\n",
                                    capture_output=True, text=True, timeout=30,
                                    env={**os.environ, "AROH_AGENT_LIB": str(GCP)}).stdout
            r = subprocess.run(
                [sys.executable, "-I", str(GCP / "ops_pgurl.py"), "-X", "-q", "-A", "-F", "|", "-P", "footer=off",
                 "-v", "ON_ERROR_STOP=1", "-f", "-"],
                input=script, capture_output=True, text=True, timeout=60,
                env={**os.environ, "CUSTOMER_CONSOLE_DATABASE_URL": _CC_URL,
                     "PGOPTIONS": "-c default_transaction_read_only=on"})
            assert r.returncode == 0, r.stderr
            out[name] = r.stdout
            # No id, no person: not the run id, the request id, the org or the address.
            for bad in (run_a, run_b, "rq-", str(org), str(other), "a@b.test"):
                assert bad not in r.stdout, (name, bad)

        steps = [ln.split("|") for ln in out["router_steps"].splitlines()[1:] if ln]
        assert steps[0][0] == "1" and len(steps) == 4  # the other org's row stays out
        # Columns: org, at, run, step, agent, tier, model, rank, in, out, cached, refusal.
        hydro = [s for s in steps if s[6] == "gemini/gemini-4-hydrogen" and s[8] == "30000"][0]
        assert hydro[3] == "1" and hydro[8:12] == ["30000", "120", "20000", ""]
        flash = [s for s in steps if s[6] == "gemini/gemini-3.8-flash"][0]
        assert flash[2] == hydro[2] and flash[3] == "2" and flash[7] == "2"  # same run, step 2, rank 2 (a fallback)
        refused = [s for s in steps if s[11] == "insufficient_credits"][0]
        assert refused[2] not in ("0", hydro[2])
        decide = [s for s in steps if s[4] == "decide"][0]
        assert decide[2] == "0" and decide[3] == "0"  # a call outside a run

        summary = [ln.split("|") for ln in out["router_usage_summary"].splitlines()[1:] if ln]
        hyd = [s for s in summary if s[3] == "gemini/gemini-4-hydrogen"][0]
        assert hyd[5:11] == ["2", "2", "1", "30005", "120", "20000"]  # calls, runs, refused, tokens
    finally:
        with eng.begin() as conn:
            conn.execute(text("DELETE FROM organization WHERE slug LIKE :s"), {"s": f"lp-{tag}-%"})
        eng.dispose()
