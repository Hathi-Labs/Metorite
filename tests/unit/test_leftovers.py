"""Task 7233: the ended session records and the left test volumes (scripts/home_server/leftovers.py).

A fake runner serves docker and claude. Each test breaks one keep rule of an item that can go.
"""

import base64
import importlib
import json
import os
import sys
import time
from pathlib import Path

import pytest

BOX = Path(__file__).resolve().parents[2] / "scripts" / "home_server"
NOW = time.time()
H = 3600.0
ANON = "a" * 64


@pytest.fixture
def lo(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv("MAINT_DOCKER_ALONE", raising=False)
    monkeypatch.syspath_prepend(str(BOX.parent))
    monkeypatch.syspath_prepend(str(BOX))
    monkeypatch.delitem(sys.modules, "leftovers", raising=False)
    mod = importlib.import_module("leftovers")
    mod.main_dir = str(tmp_path / "Metorite")
    monkeypatch.setattr(mod.sweep, "list_worktrees", lambda cwd: [mod.sweep.Worktree(path=mod.main_dir)])
    yield mod
    sys.modules.pop("leftovers", None)


# --- the session records -----------------------------------------------------------


def record(lo, sid="0000000a", age_h=25.0, *, start=1, state="done", extra=None, **over):
    folder = lo.jobs_dir() / sid
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "state.json"
    f.write_text(json.dumps({"cwd": lo.main_dir, **(extra or {})}), encoding="utf-8")
    os.utime(f, (NOW - age_h * H,) * 2)
    return {"id": sid, "name": "lane-a", "state": state, "startedAt": start, "sessionId": f"s-{sid}",
            "cwd": lo.main_dir, **over}


def sessions(lo, monkeypatch, *rows):
    newest = record(lo, "000000ff", start=9)
    monkeypatch.setattr(lo.sweep, "load_sessions", lambda mine: [*rows, newest])
    return {i.target: i.go for i in lo.session_items(NOW)}


@pytest.mark.parametrize("state", ["done", "stopped"])
def test_an_old_ended_record_goes_and_the_newest_of_its_name_stays(lo, monkeypatch, state):
    assert sessions(lo, monkeypatch, record(lo, state=state)) == {"0000000a": True, "000000ff": False}


@pytest.mark.parametrize(("why", "kw"), [
    *[("not ended", {"state": w}) for w in ("blocked", "idle", "waiting", "working", None, "new-word")],
    ("not ended", {"pid": 7}),
    ("24 h", {"age_h": 23.0}),
    ("no id or no name", {"name": ""}),
    ("no id or no name", {"id": "../../x"}),
    ("a worktree", {"extra": {"worktreePath": "/home/dev/wt-a"}}),
    ("not the main checkout", {"cwd": "/home/dev/wt-a"}),
    ("not the main checkout", {"extra": {"cwd": "/home/dev/wt-a"}}),
], ids=str)
def test_each_keep_rule_of_a_record(lo, monkeypatch, why, kw):
    """Some rules overlap, so the reason must name the rule. Else a second rule hides a lost one."""
    row = record(lo, **kw)
    assert not any(sessions(lo, monkeypatch, row).values())
    [item] = [i for i in lo.session_items(NOW) if i.target == row["id"]]
    assert why in item.why


def test_a_record_with_no_state_file_or_a_live_conversation_stays(lo, monkeypatch):
    row = record(lo)
    live = record(lo, "0000000b", name="other", state="working", sessionId=row["sessionId"])
    assert not sessions(lo, monkeypatch, row, live)["0000000a"]
    (lo.jobs_dir() / "0000000a" / "state.json").unlink()
    assert not sessions(lo, monkeypatch, row)["0000000a"]


def test_an_unknown_session_list_removes_nothing(lo, monkeypatch):
    monkeypatch.setattr(lo.sweep, "load_sessions", lambda mine: None if mine else [])
    assert lo.session_items(NOW) is None


# --- the volumes -----------------------------------------------------------------------


def pg_database(*names):
    return b"\1\2\3\4".join(n.encode().ljust(64, b"\0") for n in ("postgres", "template0", "template1", *names))


def volumes(lo, monkeypatch, *, name=ANON, age_h=25.0, labels=None, raw=None, alone=True, user="dev"):
    made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - age_h * H))
    calls = []

    def run(argv, timeout=0):
        calls.append(argv)
        if argv[1:3] == ["volume", "ls"]:
            return 0, name + "\n"
        if argv[1:3] == ["volume", "inspect"]:
            return 0, json.dumps([{"Name": name, "CreatedAt": made, "Labels": labels}])
        body = base64.b64encode(raw).decode() + "\n" if raw is not None else ""
        return 0, f"#{name}\n{body}"

    monkeypatch.setattr(lo, "run", run)
    [item] = lo.volume_items(NOW, user, alone)
    lo.calls = calls
    return item.go


def test_a_volume_with_the_label_of_this_user_goes_and_of_another_user_stays(lo, monkeypatch):
    mine = {"metorite.user": "dev"}
    assert volumes(lo, monkeypatch, labels=mine, alone=False)
    assert not volumes(lo, monkeypatch, labels=mine, age_h=23, alone=False)
    assert not volumes(lo, monkeypatch, labels={"metorite.user": "other"}, raw=pg_database("acb_tenant"))


def test_only_a_server_with_nothing_but_test_databases_is_proved(lo, monkeypatch):
    assert volumes(lo, monkeypatch, raw=pg_database("acb_tenant", "acb_tenant_gw0_h3rls"))
    for names in ((), ("acb",), ("acb_tenant", "acb"), ("acb_tenant", "customers"), ("acb_tenantx",)):
        assert not volumes(lo, monkeypatch, raw=pg_database(*names)), names
    assert not volumes(lo, monkeypatch, raw=None)  # empty, or a Redis dump


def test_the_content_proves_nothing_on_a_shared_docker(lo, monkeypatch):
    """Two people use the Docker of aroh-dev-1, and the test databases of both have the same names."""
    assert not volumes(lo, monkeypatch, raw=pg_database("acb_tenant"), alone=False)
    assert not any(c[1] == "run" for c in lo.calls)


def test_a_named_or_a_young_volume_stays(lo, monkeypatch):
    assert not volumes(lo, monkeypatch, name="metorite_data", raw=pg_database("acb_tenant"))
    assert not volumes(lo, monkeypatch, age_h=23, raw=pg_database("acb_tenant"))


def test_the_look_mounts_read_only_with_no_network(lo, monkeypatch):
    volumes(lo, monkeypatch, raw=pg_database("acb_tenant"))
    [argv] = [c for c in lo.calls if c[1] == "run"]
    assert f"{ANON}:/v/{ANON}:ro" in argv
    assert argv[argv.index("--network") + 1] == "none"
    assert argv[argv.index("--pull") + 1] == "never"


# --- the run ------------------------------------------------------------------------------


def test_a_dry_run_removes_nothing_and_apply_forces_nothing(lo, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(lo, "session_items", lambda now: [lo.Item("session", "0000000a", True, "x"),
                                                          lo.Item("session", "0000000b", False, "y")])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [lo.Item("volume", ANON, True, "x")])
    record(lo)
    monkeypatch.setattr(lo, "run", lambda argv, timeout=0: calls.append(argv) or (0, ""))
    assert lo.main([]) == 0
    assert calls == []
    assert lo.main(["--apply"]) == 0
    assert calls == [["claude", "rm", "0000000a"], ["docker", "volume", "rm", ANON]]


def test_an_unread_source_fails_the_job(lo, monkeypatch):
    monkeypatch.setattr(lo, "session_items", lambda now: None)
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [])
    assert lo.main(["--apply"]) == 1


def test_a_session_that_opens_again_during_the_run_stays(lo, monkeypatch):
    calls = []
    monkeypatch.setattr(lo, "run", lambda argv, timeout=0: calls.append(argv) or (0, ""))
    record(lo, age_h=0.1)
    assert not lo.remove(lo.Item("session", "0000000a", True, "x"))
    assert not lo.remove(lo.Item("session", "0000000b", True, "no state file"))
    assert calls == []


@pytest.mark.parametrize(("codes", "result"), [([1, 1], 1), ([1, 0], 0)])
def test_the_job_fails_only_when_every_removal_fails(lo, monkeypatch, codes, result):
    monkeypatch.setattr(lo, "session_items", lambda now: [])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [lo.Item("volume", c * 64, True, "x") for c in "ab"])
    left = iter(codes)
    monkeypatch.setattr(lo, "run", lambda argv, timeout=0: (next(left), ""))
    assert lo.main(["--apply"]) == result


def test_a_run_has_a_limit_and_says_so(lo, monkeypatch, capsys):
    monkeypatch.setattr(lo, "MAX_REMOVALS", 1)
    monkeypatch.setattr(lo, "session_items", lambda now: [])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [lo.Item("volume", c * 64, True, "x") for c in "ab"])
    assert lo.main([]) == 0
    out = capsys.readouterr().out
    assert "2 can go, 0 stay. This run takes 1" in out
    assert out.count("  go\t") == 1
