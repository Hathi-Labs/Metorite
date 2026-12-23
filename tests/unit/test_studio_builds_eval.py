"""The Studio build eval harness (task 6522, evals/studio_builds/). No model, no browser.

It fences the three rules that keep the rounds comparable and the spend capped:
the old briefs do not change, the mechanical checks stay frozen, and the spend
count prices every call from the router log (an unknown price never reads as 0).
Mutations are named in the docstrings.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from evals.studio_builds import mech_check, spend

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "evals" / "studio_builds"
TEMPLATES = ROOT / "packages" / "acb_common" / "acb_common" / "studio_templates"

#: sha256[:16] of each brief that rounds 1 to 4 built. A changed brief breaks the R1-R4 columns.
ROUND_1_BRIEFS = {
    "field-visits": "8364369169d8e97e",
    "support-desk": "21e77e924fed9efa",
    "purchase-requests": "f253445014e8852f",
    "expense-claims": "64e3ee027b6129d9",
    "hiring": "25ed89e58ff0fbbc",
    "spares": "9bdda1336fc0ff91",
    "shipment-tracker": "685383c0d33bda40",
    "site-survey": "25bf91a21a7c5a32",
    "stl-cost-calculator": "f77cc388c8d78466",
}

#: The regex checks of round 3. A new check gets a new name. An old one is never edited.
FROZEN_CHECKS = ("bare_write", "invented_action", "number_on_money", "link_eq_text", "colour_literal",
                 "placeholder_text", "hardcoded_me")


def briefs() -> list[dict]:
    return json.loads((HERE / "briefs.json").read_text(encoding="utf-8"))


def test_the_round_1_briefs_are_unchanged() -> None:
    """Mutation: edit one word of an old brief -> its hash differs."""
    got = {b["slug"]: hashlib.sha256(b["brief"].encode("utf-8")).hexdigest()[:16]
           for b in briefs() if b["since"] == "r1"}
    assert got == ROUND_1_BRIEFS


def test_each_brief_has_a_unique_slug_a_round_and_a_known_reference() -> None:
    """Mutation: name a reference app that is not a template -> the run compares with nothing."""
    ids = {json.loads(p.read_text(encoding="utf-8")).get("id") for p in TEMPLATES.glob("*.json")}
    seen = set()
    for b in briefs():
        assert set(b) == {"slug", "since", "reference", "brief"}, b["slug"]
        assert b["slug"] not in seen and b["slug"].replace("-", "").isalnum()
        seen.add(b["slug"])
        assert b["since"][0] == "r" and b["since"][1:].isdigit()
        assert len(b["brief"]) > 150, b["slug"]
        assert b["reference"] is None or b["reference"] in ids, (b["slug"], b["reference"])
    # The six reference apps of the task: four of them are old slugs, two join in round 5.
    assert {"quote-builder", "leave-planner", "purchase-requests", "expense-claims", "support-desk",
            "hiring"} <= seen


def test_the_mechanical_checks_are_the_frozen_set() -> None:
    """Mutation: drop or rename a check -> the round table loses a column."""
    assert list(mech_check.CHECKS) == list(FROZEN_CHECKS)


def test_mech_check_counts_the_hits_of_one_app(tmp_path, capsys) -> None:
    """Mutation: break the walk over files.json -> the row is missing or reads 0."""
    app = tmp_path / "demo"
    app.mkdir()
    screen = "\n".join([
        'const a = "#ff0000";',
        'const b = "Customer 3";',
        'const me = "Asha Rao";',
        "door.run('object:claim.create', {data: {}});",
    ])
    (app / "files.json").write_text(json.dumps({"files": {"screens/main/index.tsx": screen}}), encoding="utf-8")
    (app / "check.json").write_text(json.dumps({"results": {"screens/main": {"rendered": True}}}), encoding="utf-8")
    (tmp_path / "demo.out").write_text("a log, not an app", encoding="utf-8")
    mech_check.main(str(tmp_path))
    rows = capsys.readouterr().out.strip().splitlines()
    assert rows[0].startswith("app | files | lines | biggest | rendered | bare_write")
    assert len(rows) == 2
    cells = [c.strip() for c in rows[1].split("|")]
    hits = dict(zip(list(FROZEN_CHECKS), cells[5:], strict=True))
    assert cells[:5] == ["demo", "1", "4", "4", "True"]
    assert hits["colour_literal"] == "1" and hits["placeholder_text"] == "1"
    # The known false hit of RUBRIC.md section 6: the regex backtracks over the space before
    # "{data", so a correct create counts. It stays, so the rounds compare.
    assert hits["bare_write"] == "1" and hits["invented_action"] == "0"


RATES = {"gemini-4-hydrogen": (1.5e-06, 7.5e-06, 7.5e-08)}


def test_the_rates_come_from_the_one_table_of_the_repo() -> None:
    """Mutation: rename or move _FALLBACK_RATES -> the count cannot price a call, and fails loud."""
    rates = spend._rates()
    assert rates[spend.CEILING_MODEL] == (1.5e-06, 7.5e-06, 7.5e-08)


def test_a_call_with_no_price_is_priced_at_the_ceiling_never_at_zero() -> None:
    """Mutation: price an unknown model at 0 -> a round of flash calls reads as free."""
    usd, known = spend.price({"model": "gemini/gemini-3.5-flash", "prompt_tokens": 1_000_000}, RATES)
    assert usd == pytest.approx(1.5) and known is False


def test_cached_tokens_take_the_cache_rate_and_a_litellm_price_wins() -> None:
    """Mutation: price cached input at the full rate -> the count runs 20 times too high on it."""
    row = {"model": "gemini/gemini-4-hydrogen", "prompt_tokens": 1_000_000, "cached_tokens": 800_000,
           "completion_tokens": 100_000}
    usd, known = spend.price(row, RATES)
    assert known and usd == pytest.approx(200_000 * 1.5e-06 + 800_000 * 7.5e-08 + 100_000 * 7.5e-06)
    assert spend.price({**row, "cost_usd": 0.25}, RATES) == (0.25, True)
    assert spend.price({**row, "cost_usd": 0}, RATES)[0] == pytest.approx(usd)


def _log(tmp_path: Path) -> Path:
    rows = [
        {"at": "2026-12-23T06:00:00Z", "model": "gemini/gemini-4-hydrogen", "prompt_tokens": 100_000,
         "completion_tokens": 10_000, "ok": True},
        {"at": "2026-12-23T06:10:00Z", "model": "gemini/gemini-4-hydrogen", "prompt_tokens": 200_000,
         "cached_tokens": 100_000, "completion_tokens": 20_000, "ok": True},
        {"at": "2026-12-23T06:20:00Z", "model": "gemini/gemini-3.5-flash", "prompt_tokens": 50_000,
         "completion_tokens": 0, "ok": False},
    ]
    log = tmp_path / "model-spend.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
    return log


def test_the_total_of_a_window(tmp_path) -> None:
    """Mutation: read until as inclusive -> one build's spend counts in the next build too."""
    log = _log(tmp_path)
    whole = spend.total(log, rates=RATES)
    assert whole.calls == 3 and whole.failed == 1 and whole.unpriced == 1
    assert whole.usd == pytest.approx(0.15 + 0.075 + 0.15 + 0.0075 + 0.15 + 0.075)
    first = spend.total(log, until=spend._when("2026-12-23T06:10:00Z"), rates=RATES)
    assert first.calls == 1 and first.usd == pytest.approx(0.225)
    later = spend.total(log, since=spend._when("2026-12-23T06:10:00Z"), rates=RATES)
    assert later.calls == 2
    assert spend.total(tmp_path / "none.jsonl", rates=RATES).calls == 0


def test_the_budget_exit_code(tmp_path, capsys) -> None:
    """Mutation: compare with > not >= -> a round that spent exactly the budget starts one more build."""
    log = _log(tmp_path)
    assert spend.main([str(log), "--budget-usd", "100"]) == 0
    assert spend.main([str(log), "--budget-usd", "0.1"]) == 3
    assert "USD 0.6075 over 3 calls (1 failed)" in capsys.readouterr().out


def test_the_watcher_ends_when_the_end_file_exists(tmp_path) -> None:
    """Mutation: drop the end-file check -> a stray watcher runs for ever after the round."""
    end = tmp_path / "end"
    end.write_text("", encoding="utf-8")
    code = spend.main([str(_log(tmp_path)), "--budget-usd", "100", "--watch", str(tmp_path / "STOP"),
                       "--end-file", str(end)])
    assert code == 0 and not (tmp_path / "STOP").exists()


def test_the_runner_refuses_a_build_round_with_no_budget_or_no_spend_log() -> None:
    """Mutation: drop a guard of run.sh -> a round can spend with nothing to stop it."""
    text = (HERE / "run.sh").read_text(encoding="utf-8")
    assert '--budget-usd is required for a build round' in text
    assert '[ -f "$SPEND_LOG" ] || fail "no spend log' in text
    assert '--watch "$STOP" --end-file "$WATCH_END"' in text
    assert 'stop_watch() { touch "$WATCH_END"' in text
    assert "DEV_UP_APP_URL" in text and "3429" not in text
