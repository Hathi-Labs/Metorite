"""Task 7208: the limit waker (scripts/home_server/limit_waker.py).

Fake agents, a fake wake and real transcript files serve each case, so no session wakes.
"""

import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import pytest

BOX = Path(__file__).resolve().parents[2] / "scripts" / "home_server"
SAID = dt.datetime(2026, 12, 25, 12, 34, tzinfo=dt.UTC)


@pytest.fixture
def waker(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["limit_waker.py"])
    monkeypatch.syspath_prepend(str(BOX))
    monkeypatch.delitem(sys.modules, "lane_keeper", raising=False)
    (tmp_path / "lanes").mkdir()
    spec = importlib.util.spec_from_file_location("limit_waker", BOX / "limit_waker.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(mod, "box_busy", lambda: (False, 1.0, 20))
    mod.woken = []

    def lanes(*rows):
        monkeypatch.setattr(mod, "live_lanes", lambda: list(rows))

    def run(argv, **kw):
        # wake_box.sh types the note into the session, and the transcript holds it.
        mod.woken.append(argv[2])
        if not mod.lost:
            for f in tmp_path.glob(f".claude/projects/*/{argv[2]}.jsonl"):
                with f.open("a", encoding="utf-8") as h:
                    note = Path(argv[3]).read_text(encoding="utf-8")
                    h.write(json.dumps({"type": "user", "message": {"content": note}}) + "\n")

    mod.lost = False
    mod.lanes = lanes
    monkeypatch.setattr(mod.subprocess, "run", run)
    monkeypatch.setattr(mod, "now", lambda: dt.datetime(2027, 1, 1, 2, 5, tzinfo=dt.UTC))
    yield mod
    sys.modules.pop("lane_keeper", None)


def _session(home, sid, text, api_error=True, at=SAID):
    d = home / ".claude" / "projects" / "-p"
    d.mkdir(parents=True, exist_ok=True)
    rec = {
        "type": "assistant",
        "timestamp": at.isoformat().replace("+00:00", "Z"),
        "message": {"model": "<synthetic>", "content": [{"type": "text", "text": text}]},
    }
    if api_error:
        rec |= {"isApiErrorMessage": True, "error": "rate_limit"}
    else:
        rec["message"]["model"] = "claude-opus-5-6"
    (d / f"{sid}.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
    return {"sessionId": sid, "id": sid, "name": f"lane-{sid}", "pid": 1, "startedAt": 1}


def _log(home):
    p = home / "lanes" / "limit_waker.log"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def test_a_limit_with_a_year_or_a_zone_wakes_the_lane_once(waker, tmp_path):
    a = _session(
        tmp_path, "aaaa1111", "You've hit your weekly limit · resets Jan 1, 2027, 2am (UTC)"
    )
    b = _session(
        tmp_path, "bbbb2222", "You've hit your weekly limit · resets Dec 27, 12:30am (Asia/Kolkata)"
    )
    waker.lanes(a, b)
    waker.main()
    assert waker.woken == ["aaaa1111", "bbbb2222"]
    waker.main()
    assert waker.woken == ["aaaa1111", "bbbb2222"]
    assert _log(tmp_path).count("delivered") == 2


def test_it_waits_until_two_minutes_after_the_reset(waker, tmp_path, monkeypatch):
    waker.lanes(
        _session(tmp_path, "aaaa1111", "You've hit your limit · resets Jan 1, 2027, 2am (UTC)")
    )
    monkeypatch.setattr(waker, "now", lambda: dt.datetime(2027, 1, 1, 2, 1, tzinfo=dt.UTC))
    waker.main()
    assert waker.woken == []


def test_an_unread_reset_wakes_nothing_and_logs_one_line(waker, tmp_path):
    waker.lanes(_session(tmp_path, "aaaa1111", "You've hit your limit · resets soon"))
    waker.main()
    waker.main()
    assert waker.woken == []
    assert _log(tmp_path).count("cannot read") == 1


def test_a_lane_that_only_quotes_a_limit_message_is_not_woken(waker, tmp_path):
    waker.lanes(
        _session(
            tmp_path,
            "aaaa1111",
            "The waker reads: You've hit your limit · resets Jan 1, 2027, 2am (UTC)",
            api_error=False,
        )
    )
    waker.main()
    assert waker.woken == []


def test_a_note_that_did_not_arrive_goes_again_at_the_next_tick(waker, tmp_path):
    waker.lanes(
        _session(tmp_path, "aaaa1111", "You've hit your limit · resets Jan 1, 2027, 2am (UTC)")
    )
    waker.lost = True
    waker.main()
    waker.lost = False
    waker.main()
    assert waker.woken == ["aaaa1111", "aaaa1111"]


def test_a_busy_box_and_the_cap_hold_the_wakes(waker, tmp_path, monkeypatch):
    rows = [
        _session(tmp_path, f"{c * 8}", "You've hit your limit · resets Jan 1, 2027, 2am (UTC)")
        for c in "abcde"
    ]
    waker.lanes(*rows)
    monkeypatch.setattr(waker, "box_busy", lambda: (True, 99.0, 1))
    waker.main()
    assert waker.woken == []
    monkeypatch.setattr(waker, "box_busy", lambda: (False, 1.0, 20))
    waker.main()
    assert len(waker.woken) == waker.MAX_WAKES


def test_the_waker_holds_no_parser_of_its_own():
    src = (BOX / "limit_waker.py").read_text(encoding="utf-8")
    assert "keeper.limit_of(" in src
    assert "strptime" not in src and "re.compile" not in src


def test_the_unit_runs_the_installed_copy():
    svc = (BOX / "limit-waker.service").read_text(encoding="utf-8")
    assert "ExecStart=/usr/bin/python3 %h/.local/lib/metorite/limit_waker.py" in svc
    assert "OnCalendar=*:0/10" in (BOX / "limit-waker.timer").read_text(encoding="utf-8")
