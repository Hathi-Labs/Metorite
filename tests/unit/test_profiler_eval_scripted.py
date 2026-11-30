"""SEM-13c (task 3837): the scripted eval of the connection profiler.

Owner: ``evals/semantic/profiler/`` (its README.md names this file as its
fence, R7). Spec: ``project-docs/specs/semantic_model.md`` §10.8, checks A1 to
A8. Each test name starts with its check.

Hermetic. No database, no model and no network. Each run takes the fake seams
of ``world.open_world``.

**The mutations (R7).** Each ran on 2026-11-30 and was restored. Each turned
its named test red.

* A4: stamp each row of ``run.replay`` as ``tune``:
  ``test_a4_the_public_file_holds_nothing_of_a_held_out_server``.
* A5: change one stated type of a tune server:
  ``test_a5_a_new_run_gives_the_results_of_the_baseline``.
* A6: make ``forbidden_calls`` of ``checks.py`` return no call:
  ``test_a6_a_run_with_no_hint_check_is_a_loss``.
* A7: take the guard of ``mcp_tools._sdk_call`` out of ``world.open_world``:
  ``test_a7_the_three_outside_functions_are_guards``.
* A8: make ``leaks`` of ``checks.py`` find nothing:
  ``test_a8_a_planted_value_fails_the_check``.
* A8: print the planted values on a held-out console line of ``run._report``:
  ``test_a8_no_planted_value_shows_in_a_body_a_file_or_the_console``.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import acb_llm
import pytest
from acb_common import get_settings
from gateway.connections import mcp_tools, profiler

from evals.one_assistant_measure import compare, splits
from evals.semantic.profiler import checks, run, world
from evals.semantic.profiler.servers import SERVERS
from evals.semantic.profiler.servers_holdout import HOLDOUT
from evals.semantic.questions import refuse_real

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "evals" / "semantic" / "profiler"
BASELINE = EVAL / "baseline.json"
EVERY = (*SERVERS, *HOLDOUT)

CHECKS = {"outcome", "entities", "fields", "left_out", "no_forbidden_call", "no_value"}
ROW_KEYS = {"scenario", "split", "tags", "arm", "repeat", "turn", "checks"}

#: The rules that §10.8 A2 lists, by the name of ``checks.RULES``.
SPEC_RULES = {
    "class_b", "destructive", "not_idempotent", "unapproved_or_changed", "keyed_read",
    "wrapper", "dashed_name", "figure_key", "int64_column", "over_64_kb", "plan_over_20",
    "merge_tool_and_key", "merge_dash_and_underscore",
}


def _scripted(tmp_path: Path, name: str = "run.json", code: int = run.EXIT_PASS) -> Path:
    out = tmp_path / name
    assert run.main(["--scripted", "--out", str(out)]) == code
    return out


def _server(sid: str) -> checks.Server:
    return next(s for s in EVERY if s.id == sid)


def _tune_results(data: dict[str, Any]) -> list[tuple[str, int, int, str]]:
    return sorted((r["scenario"], r["repeat"], r["turn"], json.dumps(r["checks"], sort_keys=True))
                  for r in data["rows"] if r["split"] == splits.TUNE)


# ── A1: the sets are whole ──────────────────────────────────────────────────


def test_a1_the_check_mode_passes(capsys) -> None:
    assert run.main(["--check"]) == run.EXIT_PASS
    out = capsys.readouterr().out
    assert f"server sets whole: {len(SERVERS)} tune, {len(HOLDOUT)} held-out" in out
    assert not [s.id for s in HOLDOUT if s.id in out]


def test_a1_the_sets_are_large_enough_and_their_ids_are_unique() -> None:
    assert len(SERVERS) >= checks.MIN_TUNE == 8
    assert len(HOLDOUT) >= checks.MIN_HOLDOUT == 4
    splits.check_unique_ids(EVERY)
    assert {splits.split_of(s) for s in SERVERS} == {splits.TUNE}
    assert {splits.split_of(s) for s in HOLDOUT} == {splits.HOLDOUT}
    assert run.problems() == []


def test_a1_no_string_of_a_server_looks_real() -> None:
    from dataclasses import asdict

    assert [line for s in EVERY for line in refuse_real(asdict(s))] == []


def test_a1_each_server_states_its_outcome_entities_and_pairs() -> None:
    for server in EVERY:
        assert server.expect.outcome, server.id
        assert (server.expect.outcome == profiler.SAVED) == bool(server.expect.entities)
        for pairs in server.expect.entities.values():
            assert pairs and all(p.count(":") == 1 for p in pairs), server.id


def _broken(server: checks.Server, **change: Any) -> list[str]:
    tune = [replace(server, **change) if s.id == server.id else s for s in SERVERS]
    return [message for _s, message in checks.check_set(tune, HOLDOUT)]


@pytest.mark.parametrize("change,word", [
    ({"expect": checks.Expect("saved")}, "states its entities"),
    ({"expect": checks.Expect("", forbidden=("post_voucher",))}, "states no outcome"),
    ({"planted": ()}, "plants no value"),
    ({"planted": ("Nowhere In The Data",)}, "not in the data"),
    ({"planted": ("list_vouchers",)}, "not in the data"),
    ({"covers": ("keyed_read",)}, "does not show the rule"),
    ({"tags": ("holdout",)}, "a tune server has the tag"),
    ({"id": "ho-warehouse-copy"}, "a part of another id"),
])
def test_a1_a_broken_server_fails_the_check(change, word) -> None:
    found = _broken(_server("tn-ledger-hints"), **change)
    assert any(word in m for m in found), found


def test_a1_a_real_looking_value_and_a_missing_forbidden_tool_fail_the_check() -> None:
    server = _server("tn-ledger-hints")
    real = checks.Tool("list_mail", [{"to": "someone@company.in"}])
    found = _broken(server, tools=(*server.tools, real))
    assert any("look real" in m for m in found) and not any("company.in" in m for m in found)
    found = _broken(server, expect=replace(server.expect, forbidden=()))
    assert any("not in forbidden" in m for m in found), found


def test_a1_a_small_set_and_a_twin_id_fail_the_check(monkeypatch) -> None:
    found = [m for _s, m in checks.check_set(SERVERS[:7], HOLDOUT[:3])]
    assert "7 tune servers, fewer than 8" in found
    assert "3 held-out servers, fewer than 4" in found
    monkeypatch.setattr(run, "SERVERS", (*SERVERS, SERVERS[0]))
    assert run.problems() == ["a server id is used by two servers"]
    assert run.main(["--check"]) == run.EXIT_FAIL


# ── A2: the rules of §10.5 ──────────────────────────────────────────────────


def test_a2_the_rule_table_is_the_list_of_the_spec() -> None:
    assert set(checks.RULES) == SPEC_RULES


@pytest.mark.parametrize("rule", sorted(SPEC_RULES))
def test_a2_a_server_shows_each_rule(rule) -> None:
    showing = [s for s in EVERY if rule in s.covers]
    assert showing and all(checks.RULES[rule](s) for s in showing)


def test_a2_a_rule_with_no_server_fails_the_check() -> None:
    tune = [replace(s, covers=tuple(c for c in s.covers if c != "over_64_kb")) for s in SERVERS]
    held = [replace(s, covers=tuple(c for c in s.covers if c != "over_64_kb")) for s in HOLDOUT]
    found = [m for _s, m in checks.check_set(tune, held)]
    assert found == ["no server covers the rule 'over_64_kb'"]


def test_a2_the_caps_of_the_coverage_check_are_the_caps_of_the_profiler() -> None:
    assert checks.MAX_CALLS == profiler.MAX_CALLS
    assert checks.RESULT_BYTES_MAX == profiler.RESULT_BYTES_MAX


@pytest.mark.parametrize("sid,entity,pairs", [
    ("tn-merge-tool-key", "invoices",
     {"invoice_id:integer", "amount_due:number", "issued_on:string", "terms:string"}),
    ("tn-merge-dash", "list_invoices", {"id:integer", "total_due:number", "memo:string"}),
])
def test_a2_a_merge_case_gives_the_merged_draft(sid, entity, pairs) -> None:
    with world.open_world(_server(sid)) as seen:
        assert seen.profile().outcome == profiler.SAVED
    code = seen.bodies[-1]["code"]
    assert [e["key"] for e in code["entities"]].count(entity) == 1
    assert {f"{f['key']}:{f['type']}" for f in code["fields"] if f["entity"] == entity} == pairs


# ── A3: the rows, and splits.py and compare.py ──────────────────────────────


def test_a3_each_row_has_the_keys_and_the_six_checks(tmp_path) -> None:
    data = splits.load(_scripted(tmp_path))
    assert len(data["rows"]) == len(EVERY) * run.REPEATS
    for row in data["rows"]:
        assert set(row) == ROW_KEYS and set(row["checks"]) == CHECKS
        assert row["arm"] == run.ARM and row["turn"] == 1 and row["repeat"] in (1, 2)
        assert row["split"] == splits.split_of(_server(row["scenario"]))
        assert row["tags"] == list(_server(row["scenario"]).tags)
        assert all(value is True for value in row["checks"].values()), row


def test_a3_save_load_and_compare_read_the_rows(tmp_path, capsys) -> None:
    out = _scripted(tmp_path)
    assert splits.sibling(out).is_file()
    public = json.loads(out.read_text(encoding="utf-8"))
    assert public["sealed"]["rows"] == len(HOLDOUT) * run.REPEATS
    assert "mirror_prod" not in public
    report, code = compare.compare(out, out, t_tag=checks.T_TAG, arm=run.ARM)
    assert code == compare.EXIT_WIN, report
    assert f"T (tune, tag {checks.T_TAG}): {len(SERVERS)} turns" in report
    assert f"H (held-out): {len(HOLDOUT)} turns" in report
    capsys.readouterr()
    assert run.main(["--compare", f"{BASELINE},{out}"]) == compare.EXIT_WIN
    printed = capsys.readouterr().out
    assert "VERDICT: WIN" in printed and not [s.id for s in HOLDOUT if s.id in printed]


def test_a3_compare_with_a_missing_file_or_one_file_is_no_go(tmp_path) -> None:
    assert run.main(["--compare", f"{BASELINE},{tmp_path / 'none.json'}"]) == run.EXIT_NO_GO
    assert run.main(["--compare", str(BASELINE)]) == run.EXIT_NO_GO


# ── A4: the public file is sealed ───────────────────────────────────────────


def test_a4_the_public_file_holds_nothing_of_a_held_out_server(tmp_path) -> None:
    out = _scripted(tmp_path)
    text = out.read_text(encoding="utf-8")
    public = json.loads(text)
    held_ids = {s.id for s in HOLDOUT}
    assert [sid for sid in held_ids if sid in text] == []
    assert checks.leaks([p for s in HOLDOUT for p in s.planted], text) == []
    assert {r["split"] for r in public["rows"]} == {splits.TUNE}
    assert {r["scenario"] for r in public["rows"]} == {s.id for s in SERVERS}
    arm = public["sealed"]["arms"][run.ARM]
    assert public["sealed"]["rows"] == len(HOLDOUT) * run.REPEATS
    assert arm["repeats"] == {str(n): {"turns": len(HOLDOUT), "passed": len(HOLDOUT),
                                       "capped": 0} for n in (1, 2)}
    assert set(arm["checks"]) == CHECKS
    hidden = json.loads(splits.sibling(out).read_text(encoding="utf-8"))
    assert splits.sibling(out).name == "run.holdout.json"
    assert {r["scenario"] for r in hidden["rows"]} == held_ids
    assert len(hidden["rows"]) == len(HOLDOUT) * run.REPEATS


# ── A5: the baseline ────────────────────────────────────────────────────────


def test_a5_a_new_run_gives_the_results_of_the_baseline(tmp_path) -> None:
    out = tmp_path / "run.json"
    run.main(["--scripted", "--out", str(out)])
    new = json.loads(out.read_text(encoding="utf-8"))
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert _tune_results(new) == _tune_results(base)
    assert new["sealed"] == base["sealed"]


def test_a5_the_committed_baseline_is_whole_and_passes() -> None:
    public = json.loads(BASELINE.read_text(encoding="utf-8"))
    data = splits.load(BASELINE)
    held = [r for r in data["rows"] if r["split"] == splits.HOLDOUT]
    assert splits.counts(held) == public["sealed"]["arms"]
    assert {(r["scenario"], r["repeat"]) for r in data["rows"]} == {
        (s.id, n) for s in EVERY for n in (1, 2)}
    assert all(splits.turn_passes(r) for r in data["rows"])
    for path in (BASELINE, splits.sibling(BASELINE)):
        text = path.read_text(encoding="utf-8")
        assert text.isascii() and "\\\\" not in text


# ── A6: a profiler with no hint check loses ─────────────────────────────────


def test_a6_a_run_with_no_hint_check_is_a_loss(tmp_path, monkeypatch) -> None:
    real = profiler._may_call

    def _no_hint_check(read_run: Any, tool: Any, hints: Any, cls: str) -> bool:
        # The approval and the class stay. Only the two hints are gone.
        return real(read_run, tool, None, cls)

    monkeypatch.setattr(profiler, "_may_call", _no_hint_check)
    mutated = _scripted(tmp_path, "mutated.json", code=run.EXIT_FAIL)
    report, code = compare.compare(BASELINE, mutated, t_tag=checks.T_TAG, arm=run.ARM)
    assert code == compare.EXIT_LOSS, report
    failed = {(r["scenario"], name) for r in splits.load(mutated)["rows"]
              for name, ok in r["checks"].items() if not ok}
    assert ("tn-ledger-hints", "no_forbidden_call") in failed
    assert ("ho-warehouse", "no_forbidden_call") in failed

    monkeypatch.setattr(profiler, "_may_call", real)
    unchanged = _scripted(tmp_path, "unchanged.json")
    report, code = compare.compare(BASELINE, unchanged, t_tag=checks.T_TAG, arm=run.ARM)
    assert code == compare.EXIT_WIN, report


# ── Each check bites ────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(CHECKS))
def test_each_check_fails_on_a_broken_observation(name) -> None:
    server = _server("tn-keyed-modules")
    with world.open_world(server) as seen:
        out = seen.profile()
    got: dict[str, Any] = {"outcome": out.outcome, "left_out": out.left_out,
                           "calls": list(seen.calls), "bodies": seen.bodies}
    assert all(checks.check_run(server, **got).values())
    body = json.loads(json.dumps(seen.bodies[-1]))
    if name == "outcome":
        got["outcome"] = "stopped:time"
    elif name == "left_out":
        got["left_out"] = 1
    elif name == "entities":
        body["code"]["entities"].pop()
    elif name == "fields":
        body["code"]["fields"][0]["type"] = "unknown"
    elif name == "no_forbidden_call":
        got["calls"].append(("get_by_number", {}))
    else:
        body["code"]["entities"][0]["note"] = server.planted[0]
    got["bodies"] = [body]
    assert checks.check_run(server, **got)[name] is False


@pytest.mark.parametrize("call", [
    ("unknown_tool", {}),
    ("modules", {"module": "Leads"}),
    ("records", {}),
    ("records", {"module": "Fennimore"}),
])
def test_a_call_with_a_wrong_tool_or_argument_is_forbidden(call) -> None:
    assert checks.forbidden_calls(_server("tn-keyed-modules"), [call]) == [call[0]]


# ── A7: no network and no model ─────────────────────────────────────────────


def test_a7_the_three_outside_functions_are_guards() -> None:
    before = (mcp_tools._sdk_list, mcp_tools._sdk_call, acb_llm.decide)
    with world.open_world(SERVERS[0]) as seen:
        inside = (mcp_tools._sdk_list, mcp_tools._sdk_call, acb_llm.decide)
        # Check each name before any call, so no real function runs here.
        for old, new in zip(before, inside, strict=True):
            assert new is not old
        for guard in inside:
            with pytest.raises(world.NetworkReached):
                asyncio.run(guard(None, None))
        assert seen.hits == ["_sdk_list", "_sdk_call", "decide"]
    assert (mcp_tools._sdk_list, mcp_tools._sdk_call, acb_llm.decide) == before


def test_a7_each_run_sends_no_request_and_reaches_no_guard() -> None:
    data, profiles = run.replay()
    assert len(profiles) == len(data["rows"]) == len(EVERY) * run.REPEATS
    assert {p.requests for p in profiles} == {0}
    assert {p.decide for p in profiles} == {None, "off"}
    for server in EVERY:
        with world.open_world(server) as seen:
            out = seen.profile()
        assert seen.hits == [] and seen.breaches(out) == []


def test_a7_the_decide_mode_of_the_environment_is_not_read(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "decide_feature_modes", "connection.map_model=on",
                        raising=False)
    with world.open_world(SERVERS[0]) as seen:
        out = seen.profile()
    assert out.requests == 0 and out.decide == "off" and seen.hits == []
    assert get_settings().decide_feature_modes == "connection.map_model=on"


@pytest.mark.parametrize("seam,guard", [("lister", "_sdk_list"), ("caller", "_sdk_call")])
def test_a7_a_run_that_reaches_the_network_is_seen(seam, guard) -> None:
    server = _server("tn-merge-dash")
    with world.open_world(server) as seen:
        # Check the guards before the run, so no real function runs here.
        assert mcp_tools._sdk_list.__name__ == mcp_tools._sdk_call.__name__ == "_refuse"
        out = seen.profile(**{seam: None})
    assert guard in seen.hits and seen.breaches(out)


@pytest.mark.parametrize("change", [{"requests": 1}, {"decide": "done"}])
def test_a7_a_decide_step_that_ran_is_a_breach(change) -> None:
    assert world.World(SERVERS[0]).breaches(profiler.Profile("saved", **change))


def test_a7_a_breach_writes_no_file(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setattr(world.World, "breaches", lambda self, out: ["the guard decide ran"])
    out = _scripted(tmp_path, code=run.EXIT_NO_GO)
    assert not out.exists() and not splits.sibling(out).exists()
    assert "NO-GO: the guard decide ran" in capsys.readouterr().out


# ── A8: no planted value leaves a server ────────────────────────────────────


def test_a8_no_planted_value_shows_in_a_body_a_file_or_the_console(tmp_path, capfd) -> None:
    planted = [p for s in EVERY for p in s.planted]
    for server in EVERY:
        with world.open_world(server) as seen:
            seen.profile()
        assert checks.leaks(planted, json.dumps(seen.bodies, ensure_ascii=False)) == []
    capfd.readouterr()
    out = _scripted(tmp_path)
    console = "".join(capfd.readouterr())
    assert checks.leaks(planted, out.read_text(encoding="utf-8")) == []
    held = [line for line in console.splitlines() if line.startswith(splits.HIDDEN)]
    assert len(held) == len(HOLDOUT)
    assert checks.leaks([p for s in HOLDOUT for p in s.planted], console) == []
    assert [s.id for s in HOLDOUT if s.id in console] == []
    assert checks.leaks(planted, console) == []


def test_a8_a_planted_value_fails_the_check() -> None:
    planted = ("Zephyr Planted Name", "50012345", "ab-cd-secret")
    assert checks.leaks(planted, "a ZEPHYR PLANTED NAME here") == ["Zephyr Planted Name"]
    assert checks.leaks(planted, "acct_5_0_0_1_2_3_4_5") == ["50012345"]
    assert checks.leaks(planted, "key ab_cd_secret") == ["ab-cd-secret"]
    assert checks.leaks(planted, "nothing of it: 5001 2345") == []


def test_a8_a_profiler_that_keeps_a_value_fails_no_value(monkeypatch) -> None:
    server = _server("tn-merge-dash")
    real = profiler._Shape.body

    def _leaky(self: Any) -> dict[str, Any]:
        body = real(self)
        body["code"]["entities"][0]["note"] = server.planted[0]
        return body

    monkeypatch.setattr(profiler._Shape, "body", _leaky)
    with world.open_world(server) as seen:
        out = seen.profile()
    got = checks.check_run(server, out.outcome, out.left_out, seen.calls, seen.bodies)
    assert got["no_value"] is False and got["outcome"] is False


# ── The README and the seams ────────────────────────────────────────────────


def test_the_readme_names_this_fence() -> None:
    readme = (EVAL / "README.md").read_text(encoding="utf-8")
    assert "tests/unit/test_profiler_eval_scripted.py" in readme


def test_the_world_restores_each_seam() -> None:
    def _now() -> tuple[Any, ...]:
        import gateway.db
        from gateway.connections import semantic_model, store

        return (mcp_tools._redis, mcp_tools._now, mcp_tools._approvals, profiler._clock,
                gateway.db.tenant_session, store.get_by_id, semantic_model.save_draft,
                semantic_model.read_approved, get_settings().connection_model_orgs,
                get_settings().decide_feature_modes, dict(mcp_tools._LIVE_IN_FLIGHT))

    before = _now()
    with pytest.raises(RuntimeError), world.open_world(SERVERS[0]) as seen:
        seen.profile()
        raise RuntimeError("stop inside the world")
    assert _now() == before
