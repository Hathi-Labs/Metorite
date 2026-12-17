"""Aroh release gate (AROH-GEMINI 16, task 6402).

deploy/gcp/release_gate.py compares a candidate eval run with the baseline.
deploy/gcp/release_gate.sh is the one command around it. These tests build
small run folders in tmp_path and prove the verdict: PASS, FAIL on a drop of
more than 2 points in right answers, FAIL on a new runaway, FAIL on a missing
turn. They also prove that the command promotes the baseline only on PASS,
and that it names no release, deploy or production act.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE_PY = ROOT / "deploy" / "gcp" / "release_gate.py"
GATE_SH = ROOT / "deploy" / "gcp" / "release_gate.sh"


def _row(scenario: str, turn: int, ok: bool = True, n_calls: int = 3, secs: float = 10.0,
         rep: int = 1, strict: bool | None = None, capped=None) -> dict:
    return {
        "scenario": scenario, "turn": turn, "repeat": rep, "set": "crm",
        "checks": {"ran": True, "names_the_deal": ok, "no_email_delegation": strict if strict is not None else ok},
        "passed": ok if strict is None else (ok and strict),
        "model_calls": [{}] * n_calls, "total_s": secs, "capped": capped, "error": None,
    }


def _run_dir(path: Path, rows_by_chunk: dict[str, list[dict]]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for name, rows in rows_by_chunk.items():
        (path / name).write_text(json.dumps({"rows": rows}), encoding="utf-8")
    return path


def _base_rows(n: int = 50, rep: int = 1) -> list[dict]:
    return [_row(f"s{i}", 1, ok=(i < 45), rep=rep) for i in range(n)]  # 90 % right


def _gate(base: Path, cand: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", "-I", str(GATE_PY), "--baseline", str(base),
                           "--candidate", str(cand), *extra],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_same_result_passes(tmp_path):
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    cand = _run_dir(tmp_path / "c", {"chunk_aroh_crm_r1.json": _base_rows()})
    r = _gate(base, cand, "--json", str(tmp_path / "g.json"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Aroh release gate: PASS" in r.stdout
    res = json.loads((tmp_path / "g.json").read_text(encoding="utf-8"))
    assert res["baseline"]["right_pct"] == 90.0 and res["right_drop_points"] == 0.0
    assert res["candidate"]["calls_per_right"] == round(150 / 45, 2)
    assert res["candidate"]["p90_s"] == 10.0


def test_a_drop_of_two_points_passes_and_more_fails(tmp_path):
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    two = _base_rows()
    two[0]["checks"]["names_the_deal"] = False  # 44/50 = 88 %: a drop of exactly 2 points
    assert _gate(base, _run_dir(tmp_path / "c2", {"chunk_aroh_crm_r1.json": two})).returncode == 0
    three = [dict(r, checks=dict(r["checks"])) for r in two]
    three[1]["checks"]["names_the_deal"] = False  # 43/50 = 86 %: 4 points
    r = _gate(base, _run_dir(tmp_path / "c3", {"chunk_aroh_crm_r1.json": three}))
    assert r.returncode == 1 and "FAIL: right answers drop 4.0 points" in r.stdout


def test_right_ignores_no_email_delegation(tmp_path):
    """The gate's right answer is that of analyze6388.py: every check but no_email_delegation."""
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    rows = _base_rows()
    for r in rows[:10]:
        r["checks"]["no_email_delegation"] = False
        r["passed"] = False
    r = _gate(base, _run_dir(tmp_path / "c", {"chunk_aroh_crm_r1.json": rows}))
    assert r.returncode == 0, r.stdout


def test_a_new_runaway_fails_and_an_old_one_does_not(tmp_path):
    b = _base_rows()
    b[3]["model_calls"] = [{}] * 40  # s3 ran away in the baseline already
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": b})
    old = _base_rows()
    old[3]["model_calls"] = [{}] * 25
    assert _gate(base, _run_dir(tmp_path / "c1", {"chunk_aroh_crm_r1.json": old})).returncode == 0
    new = _base_rows()
    new[7]["model_calls"] = [{}] * 11  # 11 > 10: a runaway; s7 was 3 calls in the baseline
    r = _gate(base, _run_dir(tmp_path / "c2", {"chunk_aroh_crm_r1.json": new}))
    assert r.returncode == 1 and "1 new runaway(s): s7#1 (11 calls)" in r.stdout
    ten = _base_rows()
    ten[7]["model_calls"] = [{}] * 10  # 10 is not a runaway
    assert _gate(base, _run_dir(tmp_path / "c3", {"chunk_aroh_crm_r1.json": ten})).returncode == 0


def test_a_runaway_in_any_baseline_round_counts_as_old(tmp_path):
    r2 = _base_rows(rep=2)
    r2[7]["model_calls"] = [{}] * 30
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows(), "chunk_aroh_crm_r2.json": r2})
    cand = _base_rows()
    cand[7]["model_calls"] = [{}] * 30
    assert _gate(base, _run_dir(tmp_path / "c", {"chunk_aroh_crm_r1.json": cand})).returncode == 0


def test_with_three_candidate_rounds_a_runaway_must_hold_in_most_rounds(tmp_path):
    """One round moves a turn from 7 to 12 calls by chance (task 6393), so a
    3-round candidate counts a new runaway only when most rounds run away."""
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    once = {f"chunk_aroh_crm_r{n}.json": _base_rows(rep=n) for n in (1, 2, 3)}
    once["chunk_aroh_crm_r2.json"][7]["model_calls"] = [{}] * 12
    assert _gate(base, _run_dir(tmp_path / "c1", once)).returncode == 0
    twice = {f"chunk_aroh_crm_r{n}.json": _base_rows(rep=n) for n in (1, 2, 3)}
    twice["chunk_aroh_crm_r1.json"][7]["model_calls"] = [{}] * 11
    twice["chunk_aroh_crm_r3.json"][7]["model_calls"] = [{}] * 25
    r = _gate(base, _run_dir(tmp_path / "c2", twice))
    assert r.returncode == 1 and "1 new runaway(s): s7#1 (25 calls)" in r.stdout


def test_a_missing_turn_fails(tmp_path):
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    r = _gate(base, _run_dir(tmp_path / "c", {"chunk_aroh_crm_r1.json": _base_rows()[:-1]}))
    assert r.returncode == 1 and "lacks 1 baseline turn(s), e.g. s49#1" in r.stdout


def test_only_the_candidate_sets_compare(tmp_path):
    """A narrow run (ONLY_SETS) compares with the same sets of the baseline."""
    other = [dict(_row(f"e{i}", 1, ok=False), set="email") for i in range(20)]
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows(), "chunk_aroh_email_r1.json": other})
    r = _gate(base, _run_dir(tmp_path / "c", {"chunk_aroh_crm_r1.json": _base_rows()}))
    assert r.returncode == 0, r.stdout
    assert "sets crm; 50 matched turns" in r.stdout


def test_holdout_other_arms_and_capped_turns_stay_out(tmp_path):
    bad = [_row(f"s{i}", 1, ok=False, n_calls=50) for i in range(50)]
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    rows = _base_rows() + [_row("s99", 1, ok=False, n_calls=60, capped=True)]
    cand = _run_dir(tmp_path / "c", {
        "chunk_aroh_crm_r1.json": rows,
        "chunk_aroh_crm_r1.holdout.json": bad,
        "chunk_claude_crm_r1.json": bad,
    })
    r = _gate(base, cand)
    assert r.returncode == 0, r.stdout


def test_an_empty_candidate_fails_and_bad_input_exits_2(tmp_path):
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    empty = _run_dir(tmp_path / "c", {})
    assert _gate(base, empty).returncode == 1
    assert _gate(tmp_path / "nope", empty).returncode == 2
    assert _gate(empty, base).returncode == 2  # a baseline with no chunk


def _sh(home: Path, *args: str) -> subprocess.CompletedProcess:
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "AROH_EVAL_HOME": str(home / "eval"),
           "AROH_GATE_HOME": str(home / "gate"), "PYTHON": sys.executable}
    return subprocess.run(["bash", str(GATE_SH), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=60)


def test_the_command_promotes_the_baseline_only_on_pass(tmp_path):
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    good = _run_dir(tmp_path / "good", {"chunk_aroh_crm_r1.json": _base_rows()})
    worse = _base_rows()
    for r in worse[:5]:
        r["checks"]["names_the_deal"] = False
    bad = _run_dir(tmp_path / "bad", {"chunk_aroh_crm_r1.json": worse})

    assert _sh(tmp_path, "--compare-only", str(good)).returncode == 2  # no baseline yet
    assert _sh(tmp_path, "--set-baseline", str(base)).returncode == 0
    pointer = tmp_path / "gate" / "BASELINE"
    assert pointer.read_text(encoding="utf-8").strip() == str(base)

    r = _sh(tmp_path, "--compare-only", str(bad))
    assert r.returncode == 1 and "baseline kept" in r.stdout
    assert pointer.read_text(encoding="utf-8").strip() == str(base)
    assert (bad / "gate.json").exists()

    r = _sh(tmp_path, "--compare-only", str(good), "--no-promote")
    assert r.returncode == 0 and pointer.read_text(encoding="utf-8").strip() == str(base)

    r = _sh(tmp_path, "--compare-only", str(good))
    assert r.returncode == 0, r.stdout + r.stderr
    assert pointer.read_text(encoding="utf-8").strip() == str(good)
    hist = (tmp_path / "gate" / "history.log").read_text(encoding="utf-8")
    assert "FAIL" in hist and "PASS" in hist


def test_the_command_warns_when_the_flags_differ(tmp_path):
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    (base / "AROH_FLAGS").write_text("CHAT_STEP_LIMIT_ORGS=* CHAT_STEP_LIMIT=20\n", encoding="utf-8")
    same = _run_dir(tmp_path / "same", {"chunk_aroh_crm_r1.json": _base_rows()})
    (same / "flags.env").write_text("CHAT_STEP_LIMIT=20\nCHAT_STEP_LIMIT_ORGS=*\n", encoding="utf-8")
    other = _run_dir(tmp_path / "other", {"chunk_aroh_crm_r1.json": _base_rows()})
    (other / "flags.env").write_text("CHAT_STEP_LIMIT=30\nCHAT_STEP_LIMIT_ORGS=*\n", encoding="utf-8")
    r = _sh(tmp_path, "--compare-only", str(same), "--baseline", str(base), "--no-promote")
    assert r.returncode == 0 and "other CHAT_* flags" not in r.stdout
    r = _sh(tmp_path, "--compare-only", str(other), "--baseline", str(base), "--no-promote")
    assert r.returncode == 0 and "other CHAT_* flags" in r.stdout and "CHAT_STEP_LIMIT=30" in r.stdout


def test_the_run_mode_needs_the_eval_harness(tmp_path):
    base = _run_dir(tmp_path / "b", {"chunk_aroh_crm_r1.json": _base_rows()})
    r = _sh(tmp_path, "origin/main", "--baseline", str(base))
    assert r.returncode == 2 and "no eval harness" in r.stderr


def test_the_gate_does_no_release_and_reaches_no_box():
    """The gate only runs the eval on this box. It names no release, deploy or production act."""
    for p in (GATE_SH, GATE_PY):
        code = "\n".join(l for l in p.read_text(encoding="utf-8").splitlines()
                         if not l.lstrip().startswith("#"))
        code = code.split('"""', 2)[-1] if p.suffix == ".py" else code
        for word in ("infra.sh", "release.sh", "deploy.sh", "remote_release", "switch.sh",
                     "gcloud", "ssh ", "aroh-prod", "aroh.si", "gh workflow", "gh pr merge"):
            assert word not in code, f"{p.name} names {word!r}"
