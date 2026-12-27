"""The spend guards of the live measure (2026-10-30 drain of the DeepSeek account).

Each test fixes the clock. Mutations are named in the docstrings.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from evals.one_assistant_measure import run, spend
from evals.one_assistant_measure.scenarios import scenario
from evals.routing.harness import ModelCall, _WireTap


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """November 2026: the 2nd is a Monday, the 7th a Saturday."""
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


def test_the_peak_bands_are_the_two_weekday_windows() -> None:
    """Mutation: widen a band in ``PEAK_BANDS_UTC`` -> the edges below go red."""
    assert at(2, 0, 59).weekday() == 0
    assert [spend.is_peak(at(2, h)) for h in (0, 1, 3, 4, 5, 6, 9, 10, 11)] == [
        False, True, True, False, False, True, True, False, False]
    assert not spend.is_peak(at(7, 2)) and not spend.is_peak(at(8, 7))  # Sat, Sun
    assert spend.is_peak(at(6, 7))  # Friday
    assert spend.PEAK_BANDS_UTC == ((1, 4), (6, 10))


def test_next_off_peak() -> None:
    assert spend.next_off_peak(at(2, 7, 30)) == at(2, 10)
    assert spend.next_off_peak(at(2, 1, 5)) == at(2, 4)
    assert spend.next_off_peak(at(2, 5, 0)) == at(2, 5, 0)


def test_the_gate_refuses_in_a_band_and_names_the_next_start() -> None:
    ok, why = spend.peak_gate(at(2, 7, 30), allow_peak=False)
    assert not ok and "2026-11-02 10:00 UTC" in why and "--allow-peak" in why
    assert spend.peak_gate(at(2, 7, 30), allow_peak=True)[0]
    assert spend.peak_gate(at(2, 12), allow_peak=False) == (True, "")


def test_live_main_refuses_in_a_peak_band_before_any_call(monkeypatch, capsys) -> None:
    """Mutation: drop the ``peak_gate`` call in ``main`` -> the preflight runs -> red."""
    monkeypatch.setattr(run, "router_env", lambda: ("http://127.0.0.1:18090", "k"))
    monkeypatch.setattr(run, "utc_now", lambda: at(2, 7))

    def boom(*_a, **_k):
        raise AssertionError("a call was made in a peak band")

    monkeypatch.setattr(run, "_preflight", boom)
    assert run.main(["--live", "--scenarios", "read_invoice"]) == run.EXIT_NO_GO
    assert "peak band" in capsys.readouterr().out


def _call(**kw) -> ModelCall:
    base = dict(agent="projects-assistant", model="tier-balanced", stream=True, messages=3,
                tools=5, request_chars=30_000, started=1.0, ended=2.0, status=200)
    return ModelCall(**{**base, **kw})


def test_a_peak_call_counts_double() -> None:
    usage = {"cost": 0.01, "prompt_tokens": 100, "completion_tokens": 10}
    off = run.call_row(_call(usage=usage, wall=at(2, 12).timestamp()))
    peak = run.call_row(_call(usage=usage, wall=at(2, 7).timestamp()))
    assert off["cost_usd"] == 0.01 and not off["peak"]
    assert peak["cost_usd"] == 0.02 and peak["peak"]


def test_a_call_with_no_usage_counts_at_the_worst_case_not_zero() -> None:
    """Run 5 held nine such calls (a stream with no usage frame, read as USD 0).
    Mutation: drop the estimate in ``call_row`` -> cost 0 -> red."""
    row = run.call_row(_call(usage={}))
    assert row["cost_source"] == "estimate" and row["cost_usd"] > 0.008
    refused = run.call_row(_call(usage={}, status=429))
    assert refused["cost_usd"] == 0.0


def test_a_send_that_no_tap_saw_is_counted() -> None:
    assert spend.unseen_sends_usd(0, run.RATE_CARD) == 0
    one = spend.unseen_sends_usd(1, run.RATE_CARD)
    assert one > 0.02 and spend.unseen_sends_usd(3, run.RATE_CARD) == 3 * one
    row = {"model_calls": [{"cost_usd": 0.5, "agent": "orchestrator", "prompt": 0,
                            "cached": 0, "completion": 0, "dur_s": 0}], "unseen_usd": one}
    assert run.turn_totals(row)["cost_usd"] == 0.5 + one


def _row(calls: list[tuple[str, float]], unseen: float = 0.0) -> dict:
    return {"model_calls": [{"agent": a, "cost_usd": c} for a, c in calls], "unseen_usd": unseen}


def test_the_spend_is_counted_for_each_agent() -> None:
    """Mutation: key ``spend_by_agent`` on one name -> the split goes red."""
    rows = [_row([("orchestrator", 1.0), ("projects-assistant", 3.0)]),
            _row([("worker", 0.5), ("system-one", 0.25), ("projects-assistant", 1.0)], 0.25)]
    by = spend.spend_by_agent(rows)
    assert by == {"orchestrator": 1.0, "projects-assistant": 4.0, "worker": 0.5,
                  "system-one": 0.25, "unseen": 0.25}
    table = spend.spend_table(rows)
    assert table.splitlines()[2].startswith("| projects-assistant | 4.0000 | 67%")
    assert "| total | 6.0000 |" in table


def test_system_one_has_the_wire_tap() -> None:
    """A live harness puts the tap on the client that System 1 builds.
    Mutation: drop ``tap_system_one`` from ``_use_router`` -> the client stays bare."""
    from acb_skills import system_one

    from evals.routing.harness import RoutingHarness

    with RoutingHarness(live=True, real_specialists=True) as harness:
        run._use_router(harness, ("http://127.0.0.1:1", "k-test"))
        agent, _client = system_one._build_agent()
        http = agent.client.client._client
        assert isinstance(http._transport, _WireTap)
        assert harness.model_calls == []


# -- the cap, inside a chat ---------------------------------------------------


def _fake_chat(per_turn: float):
    def fake(sc, arm, *, on_turn=None, should_stop=None, **_k):
        rows = []
        for i in range(len(sc.turns)):
            if i and should_stop is not None and should_stop():
                break
            row = {"arm": arm, "scenario": sc.id, "turn": i + 1, "repeat": 1, "checks": {},
                   "passed": True, "answer": "", "first_text_s": 0, "total_s": 0,
                   "model_calls": [{"agent": "orchestrator", "cost_usd": per_turn, "prompt": 0,
                                    "cached": 0, "completion": 0, "dur_s": 0}]}
            rows.append(row)
            if on_turn is not None:
                on_turn(row)
        return rows
    return fake


def _live(monkeypatch, tmp_path, per_turn, *, budget, before=0.0, clock=None, allow=True):
    monkeypatch.setattr(run, "run_chat", _fake_chat(per_turn))
    monkeypatch.setattr(run, "router_up", lambda *_a, **_k: True)
    monkeypatch.setattr(run, "_write", lambda out, data: None)
    monkeypatch.setattr(run, "_lost_the_router", lambda rows: False)
    sc = scenario("five_turns")
    return run.run_live(("http://127.0.0.1:1", "k"), (sc,), ("delegation", "pack"), repeat=1,
                        tier="t", budget=budget, out=tmp_path / "o.json", timeout=1,
                        spent_before=before, clock=clock, allow_peak=allow), sc


def test_the_budget_stops_the_run_inside_a_chat(monkeypatch, tmp_path) -> None:
    """Five turns of USD 2 against a cap of 5: the run stops after turn 3, not turn 5.
    Mutation: drop ``should_stop`` from the ``run_chat`` call -> 5 rows -> red."""
    data, sc = _live(monkeypatch, tmp_path, 2.0, budget=5.0)
    assert len(sc.turns) == 5 and len(data["rows"]) == 3
    assert data["spent_usd"] == 6.0 and "inside" in data["stopped"]


def test_the_cap_counts_the_earlier_chunks(monkeypatch, tmp_path) -> None:
    data, _ = _live(monkeypatch, tmp_path, 1.0, budget=5.0, before=4.5)
    assert len(data["rows"]) == 1 and data["spent_usd"] == 5.5


def test_a_run_stops_before_a_chat_that_would_start_in_a_peak_band(monkeypatch, tmp_path) -> None:
    """Mutation: drop the ``peak_gate`` call in ``run_live`` -> the chat runs -> red."""
    data, _ = _live(monkeypatch, tmp_path, 0.1, budget=5.0, clock=lambda: at(2, 7), allow=False)
    assert data["rows"] == [] and "peak band" in data["stopped"]
    data, _ = _live(monkeypatch, tmp_path, 0.1, budget=5.0, clock=lambda: at(2, 7), allow=True)
    assert data["rows"] and data["stopped"] is None


# ── the owner ceiling: USD 10, and USD 500 on the two Aroh Routers only (tasks 3649, 6364, 6922) ──

AROH = spend.AROH_PROD_ROUTER
GATE = spend.AROH_DEV_GATE_ROUTER


def test_the_owner_ceiling_is_ten_dollars_and_five_hundred_on_aroh_only() -> None:
    """Mutation: raise ``OWNER_SPEND_CEILING_USD``, or add a Router to the table -> red."""
    assert spend.OWNER_SPEND_CEILING_USD == 10.0 == run.OWNER_SPEND_CEILING_USD
    assert spend.ROUTER_CEILINGS_USD == {"aroh-prod": 500.0, "aroh-dev-gate": 500.0}
    assert spend.ceiling_for("metorite") == spend.ceiling_for("") == spend.ceiling_for("x") == 10.0


def test_the_ceiling_gate_allows_up_to_the_ceiling_and_refuses_above() -> None:
    """Mutation: drop a ``> top`` check in ``ceiling_gate`` -> red."""
    assert spend.ceiling_gate(10.0, 10.0) == (True, "")
    assert spend.ceiling_gate(500.0, 500.0, AROH) == (True, "")
    for budget, before, router in ((10.01, 0.0, "metorite"), (10.0, 10.5, "metorite"),
                                   (500.0, 0.0, "metorite"), (500.01, 30.0, AROH),
                                   (500.0, 500.5, AROH)):
        ok, why = spend.ceiling_gate(budget, before, router)
        assert not ok and "ceiling" in why and router in why


def test_the_aroh_claim_holds_on_its_own_tunnel_port_only(monkeypatch, capsys) -> None:
    """Mutation: drop the ``router_claim_ok`` call in ``main`` -> the preflight runs -> red."""
    assert spend.router_claim_ok(AROH, "http://127.0.0.1:18095") == (True, "")
    assert spend.router_claim_ok("metorite", "http://127.0.0.1:18090") == (True, "")
    for port in (":18090", ":8090", ":18091", "", ":bad"):
        assert spend.router_claim_ok(AROH, f"http://127.0.0.1{port}")[0] is False, port

    def boom(*_a, **_k):
        raise AssertionError("a call was made")

    monkeypatch.setattr(run, "router_env", lambda: ("http://127.0.0.1:18090", "k"))
    monkeypatch.setattr(run, "utc_now", lambda: at(2, 12))
    monkeypatch.setattr(run, "_preflight", boom)
    code = run.main(["--live", "--router", AROH, "--budget-usd", "400", "--spent-before", "80"])
    assert code == run.EXIT_NO_GO and "18090" in capsys.readouterr().out


# ── task 6922: the local gate Router of aroh-dev-1 ──


def _main_live(monkeypatch, base: str, *argv: str) -> tuple[int, list[str]]:
    """``run.main`` on a live run at *base*. Returns the exit code and the steps that ran."""
    steps: list[str] = []

    def env():
        steps.append("credentials")
        return (base, "k")

    def preflight(*_a, **_k):
        steps.append("preflight")
        return False, "the test stops here"

    def boom(*_a, **_k):
        raise AssertionError("a chat ran")

    monkeypatch.setattr(run, "router_env", env)
    monkeypatch.setattr(run, "utc_now", lambda: at(2, 12))
    monkeypatch.setattr(run, "_preflight", preflight)
    monkeypatch.setattr(run, "run_live", boom)
    return run.main(["--live", *argv]), steps


def _gate_args(router: str = GATE, budget: str = "500", before: str = "415.80") -> tuple[str, ...]:
    return ("--router", router, "--budget-usd", budget, "--spent-before", before)


def test_the_gate_router_reaches_the_preflight_on_its_port(monkeypatch) -> None:
    """Mutation: drop ``AROH_DEV_GATE_ROUTER`` from the ``--router`` choices, or from
    ``ROUTER_CEILINGS_USD`` -> no preflight -> red."""
    assert GATE == "aroh-dev-gate" and spend.ceiling_for(GATE) == 500.0
    code, steps = _main_live(monkeypatch, "http://127.0.0.1:18161", *_gate_args())
    assert code == run.EXIT_NO_GO and steps == ["credentials", "preflight"]


def test_the_gate_port_is_the_default_of_the_release_gate() -> None:
    """Mutation: change ``AROH_DEV_GATE_PORT``, or ``PORT_BASE`` in the script -> red."""
    script = Path(__file__).resolve().parents[2] / "deploy" / "gcp" / "release_gate.sh"
    assert spend.AROH_DEV_GATE_PORT == 18161
    assert f'PORT_BASE="${{PORT_BASE:-{spend.AROH_DEV_GATE_PORT}}}"' in script.read_text("utf-8")


@pytest.mark.parametrize("port", [":18090", ":18095", ":8090", ":18162", "", ":bad"])
def test_the_gate_router_refuses_each_other_port(monkeypatch, capsys, port) -> None:
    """Mutation: drop the port half of the ``AROH_DEV_GATE_ROUTER`` rule in
    ``router_claim_ok`` -> the preflight runs -> red."""
    base = f"http://127.0.0.1{port}"
    assert spend.router_claim_ok(GATE, base)[0] is False
    code, steps = _main_live(monkeypatch, base, *_gate_args())
    assert code == run.EXIT_NO_GO and steps == ["credentials"]
    assert "NO-GO" in capsys.readouterr().out


def test_the_gate_router_must_be_on_a_loopback_host(monkeypatch) -> None:
    """``is_local`` takes ``host.docker.internal``, and this rule does not.
    Mutation: drop ``_is_loopback(host)`` from ``router_claim_ok`` -> red."""
    for host in ("127.0.0.1", "localhost", "[::1]"):
        assert spend.router_claim_ok(GATE, f"http://{host}:18161") == (True, ""), host
    for host in ("host.docker.internal", "10.0.0.5", "metorite.com", "127.0.0.1@metorite.com"):
        assert spend.router_claim_ok(GATE, f"http://{host}:18161")[0] is False, host
    code, steps = _main_live(monkeypatch, "http://host.docker.internal:18161", *_gate_args())
    assert code == run.EXIT_NO_GO and steps == ["credentials"]


@pytest.mark.parametrize(("budget", "before"), [("500.01", "415.80"), ("500", "500.01")])
def test_the_gate_router_stops_at_five_hundred(monkeypatch, capsys, budget, before) -> None:
    """Mutation: raise the ``aroh-dev-gate`` value in ``ROUTER_CEILINGS_USD`` -> red."""
    code, steps = _main_live(monkeypatch, "http://127.0.0.1:18161",
                             *_gate_args(budget=budget, before=before))
    assert code == run.EXIT_NO_GO and steps == []
    assert "ceiling of USD 500.00" in capsys.readouterr().out


def test_the_gate_router_refuses_a_forgotten_count(monkeypatch, capsys, tmp_path) -> None:
    """The USD 500 is one total with ``aroh-prod``, so a count of 0 is never true.
    Mutation: drop the ``s == 0`` rule in ``ceiling_gate`` -> the credentials step runs -> red."""
    base = "http://127.0.0.1:18161"
    forgot = ("--router", GATE, "--budget-usd", "500")
    for argv in (forgot, (*forgot, "--spent-before", "0")):
        code, steps = _main_live(monkeypatch, base, *argv)
        assert code == run.EXIT_NO_GO and steps == [], argv
        assert "--spent-before" in capsys.readouterr().out
    # The count of --spent-before-from is enough. The rule reads the sum of the two.
    monkeypatch.setattr(run, "spent_so_far", lambda paths: 415.8)
    code, steps = _main_live(monkeypatch, base, *forgot, "--spent-before-from",
                             str(tmp_path / "a.json"))
    assert steps == ["credentials", "preflight"]
    # The rule is for the new name only.
    assert spend.ceiling_gate(500.0, 0.0, AROH) == (True, "")
    assert spend.ceiling_gate(10.0, 0.0) == (True, "")


def test_the_gate_port_gives_no_other_router_a_new_right(monkeypatch, capsys) -> None:
    """Mutation: add ``metorite`` to ``ROUTER_CEILINGS_USD``, or accept
    ``AROH_DEV_GATE_PORT`` for ``aroh-prod`` in ``router_claim_ok`` -> red."""
    base = "http://127.0.0.1:18161"
    code, steps = _main_live(monkeypatch, base, *_gate_args("metorite"))
    assert code == run.EXIT_NO_GO and steps == []
    assert "ceiling of USD 10.00" in capsys.readouterr().out
    code, steps = _main_live(monkeypatch, base, *_gate_args(AROH))
    assert code == run.EXIT_NO_GO and steps == ["credentials"]
    assert "18095" in capsys.readouterr().out
    # The rules of ``metorite`` stay: USD 10, and any local port.
    code, steps = _main_live(monkeypatch, base, *_gate_args("metorite", "10", "0"))
    assert steps == ["credentials", "preflight"]


def test_the_results_file_names_the_gate_router(monkeypatch) -> None:
    """Mutation: drop ``router_name=args.router`` from the ``run_live`` call in ``main``
    -> red."""
    seen: dict = {}

    def live(*_a, **kw):
        seen.update(kw)
        return {}

    monkeypatch.setattr(run, "router_env", lambda: ("http://127.0.0.1:18161", "k"))
    monkeypatch.setattr(run, "utc_now", lambda: at(2, 12))
    monkeypatch.setattr(run, "_preflight", lambda *_a, **_k: (True, "ok"))
    monkeypatch.setattr(run, "run_live", live)
    monkeypatch.setattr(run, "public_view", lambda data: data)
    monkeypatch.setattr(run, "report", lambda data: "")
    assert run.main(["--live", *_gate_args()]) == run.EXIT_PASS
    assert seen["router_name"] == GATE
    assert seen["budget"] == 500.0 and seen["spent_before"] == 415.8


def test_the_gate_reads_the_budget_as_a_cumulative_cap() -> None:
    """Task 6364. The old gate refused ``budget + spent_before > ceiling``, but the run
    loop counts the budget from ``spent_before``. A chunk at S=30 under a ceiling of 60
    got 0 of room. Mutation: put back ``b + s > ceiling`` -> (60, 30) refuses -> red."""
    assert spend.ceiling_gate(60.0, 30.0, AROH) == (True, "")
    assert spend.ceiling_gate(500.0, 499.9, AROH) == (True, "")
    assert spend.ceiling_gate(10.0, 9.9) == (True, "")


def test_a_chunk_at_thirty_gets_thirty_of_room(monkeypatch, tmp_path) -> None:
    """Task 6364. The gate passes (60, 30), and the run spends about 30 more before
    the budget stops it. So the room is ceiling - S, not ceiling - 2S."""
    assert spend.ceiling_gate(60.0, 30.0, AROH)[0] is True
    # Ten turns (five_turns on two arms) of USD 3: the run spends all 30 of the room.
    data, _ = _live(monkeypatch, tmp_path, 3.0, budget=60.0, before=30.0)
    assert len(data["rows"]) == 10 and data["spent_usd"] == 60.0


def test_live_main_passes_the_gate_at_thirty_of_sixty(monkeypatch, capsys) -> None:
    """Task 6364: ``--budget-usd 60 --spent-before 30`` reaches the Router step."""
    monkeypatch.setattr(run, "router_env", lambda: None)
    code = run.main(["--live", "--router", AROH, "--budget-usd", "60", "--spent-before", "30"])
    out = capsys.readouterr().out
    assert "ceiling" not in out and "LITELLM_BASE_URL" in out and code == run.EXIT_NO_GO


def test_the_ceiling_gate_refuses_a_negative_or_odd_figure() -> None:
    for budget, before in ((-1.0, 0.0), (5.0, -0.5), (float("nan"), 0.0),
                           (float("inf"), 0.0), ("x", 0.0), (None, 0.0)):
        assert spend.ceiling_gate(budget, before)[0] is False  # type: ignore[arg-type]


def test_live_main_refuses_above_the_ceiling_before_any_credential(monkeypatch, capsys) -> None:
    """Mutation: drop the ``ceiling_gate`` call in ``main`` -> ``router_env`` runs -> red."""
    def boom(*_a, **_k):
        raise AssertionError("a credential or network step ran")

    monkeypatch.setattr(run, "router_env", boom)
    monkeypatch.setattr(run, "_preflight", boom)
    code = run.main(["--live", "--budget-usd", "60"])
    assert code == run.EXIT_NO_GO == 2
    assert "ceiling" in capsys.readouterr().out


def test_the_scripted_run_ignores_the_ceiling(monkeypatch) -> None:
    monkeypatch.setattr(run, "run_scripted", lambda *a, **k: ([], []))
    assert run.main(["--scripted", "--budget-usd", "99"]) == run.EXIT_PASS


def test_the_harness_package_turns_off_the_remote_price_map() -> None:
    """Mutation: drop the ``setdefault`` in ``evals/one_assistant_measure/__init__.py`` -> red.
    A fresh interpreter, so no earlier import of ``litellm`` has set the variable."""
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "LITELLM_LOCAL_MODEL_COST_MAP"}
    out = subprocess.run(
        [sys.executable, "-c",
         "import os, evals.one_assistant_measure; print(os.environ['LITELLM_LOCAL_MODEL_COST_MAP'])"],
        capture_output=True, text=True, env=env, timeout=60, check=True).stdout.strip()
    assert out == "True"
