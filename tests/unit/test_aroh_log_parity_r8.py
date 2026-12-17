"""R8 for task 6400 (AROH-GEMINI 13): the two router_* ops sql templates run on a
real Console database, through ops_pgurl.py and psql.

A hermetic fake agrees with whatever SQL it gets (CLAUDE.md R8). This case
writes usage_event rows for two orgs, prints each template with
``ops_sql.sh --print`` for one org, and runs the script. It proves the tenant
bind, the run ordinal, the step number, the served rank, the token sums, and
that no id or address leaves. The rest of the fence is test_aroh_log_parity.py.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
ROUTER_TEMPLATES = ("router_steps", "router_usage_summary")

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
        hydro = next(s for s in steps if s[6] == "gemini/gemini-4-hydrogen" and s[8] == "30000")
        assert hydro[3] == "1" and hydro[8:12] == ["30000", "120", "20000", ""]
        flash = next(s for s in steps if s[6] == "gemini/gemini-3.8-flash")
        assert flash[2] == hydro[2] and flash[3] == "2" and flash[7] == "2"  # same run, step 2, rank 2 (a fallback)
        refused = next(s for s in steps if s[11] == "insufficient_credits")
        assert refused[2] not in ("0", hydro[2])
        decide = next(s for s in steps if s[4] == "decide")
        assert decide[2] == "0" and decide[3] == "0"  # a call outside a run

        summary = [ln.split("|") for ln in out["router_usage_summary"].splitlines()[1:] if ln]
        hyd = next(s for s in summary if s[3] == "gemini/gemini-4-hydrogen")
        assert hyd[5:11] == ["2", "2", "1", "30005", "120", "20000"]  # calls, runs, refused, tokens
    finally:
        with eng.begin() as conn:
            conn.execute(text("DELETE FROM organization WHERE slug LIKE :s"), {"s": f"lp-{tag}-%"})
        eng.dispose()
