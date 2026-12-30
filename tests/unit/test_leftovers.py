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
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("MAINT_DOCKER_ALONE", raising=False)
    monkeypatch.delenv("METORITE_DEADLINE", raising=False)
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
    (folder / "tmp").mkdir(parents=True, exist_ok=True)
    (folder / "timeline.jsonl").touch()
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


@pytest.mark.parametrize("path", ["tmp/clone/.git", "tmp/note.md", "tmp/.hidden", "fmh.txt"])
def test_a_job_folder_with_a_file_of_the_session_stays(lo, monkeypatch, path):
    """`claude rm` deletes the job folder. On 2026-12-29 two of them held work that was on no remote."""
    row = record(lo)
    f = lo.jobs_dir() / "0000000a" / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("work", encoding="utf-8")
    assert not sessions(lo, monkeypatch, row)["0000000a"]
    # The same look comes again right before the removal: a file can arrive after the list.
    monkeypatch.setattr(lo, "run", lambda *a, **k: pytest.fail("it removed"))
    assert "job folder" in lo.remove(lo.Item("session", "0000000a", True, "x"))


def test_a_job_folder_with_a_link_as_its_tmp_stays(lo, monkeypatch, tmp_path):
    row = record(lo)
    tmp = lo.jobs_dir() / "0000000a" / "tmp"
    tmp.rmdir()
    tmp.symlink_to(tmp_path / "away")
    assert not sessions(lo, monkeypatch, row)["0000000a"]


def test_the_record_of_an_open_foreman_job_stays(lo, monkeypatch):
    """Foreman closes a session by the state of its record. With no record it never closes."""
    job = Path.home() / ".metorite" / "foreman" / "jobs" / "j1"
    job.mkdir(parents=True)
    (job / "job.json").write_text(json.dumps({"bgId": "0000000a"}), encoding="utf-8")
    row = record(lo)
    assert not sessions(lo, monkeypatch, row)["0000000a"]
    (job / "closed").touch()
    assert sessions(lo, monkeypatch, row)["0000000a"]
    (job / "closed").unlink()
    (job / "job.json").write_text("{cut", encoding="utf-8")
    assert lo.session_items(NOW) is None  # a job that cannot be read keeps each record
    (job / "job.json").write_text(json.dumps({"bgId": "0000000a"}), encoding="utf-8")
    moved = Path.home() / "other"
    job.parent.parent.rename(moved)
    assert sessions(lo, monkeypatch, row)["0000000a"]
    monkeypatch.setenv("FOREMAN_HOME", str(moved))
    assert not sessions(lo, monkeypatch, row)["0000000a"]


def test_a_job_folder_that_cannot_be_read_stays(lo, monkeypatch):
    row = record(lo)
    monkeypatch.setattr(lo.Path, "iterdir", lambda self: (_ for _ in ()).throw(PermissionError()))
    assert not sessions(lo, monkeypatch, row)["0000000a"]


def test_the_origin_of_a_live_copy_stays(lo, monkeypatch):
    """The sweep reads the trees of a lane in its origin, and it finds the origin through this record."""
    row = record(lo, sessionId="0000000a-1")
    middle = record(lo, "0000000c", sessionId="0000000c-1", extra={"copiedFromSessionId": "0000000a-1"})
    copy = record(lo, "0000000b", name="b", state="working", sessionId="0000000b-1", extra={"copiedFromSessionId": "0000000c-1"})
    found = sessions(lo, monkeypatch, row, middle, copy)
    assert not found["0000000a"] and not found["0000000c"]
    copy["state"] = "done"  # a stopped lane starts again from its newest record
    found = sessions(lo, monkeypatch, row, middle, copy)
    assert not found["0000000a"] and not found["0000000c"]
    newer = record(lo, "0000000d", name="b", sessionId="0000000d-1", startedAt=NOW * 1000)
    assert sessions(lo, monkeypatch, row, middle, copy, newer)["0000000a"]
    copy["state"] = "working"
    (lo.jobs_dir() / "0000000b" / "state.json").write_text("{cut", encoding="utf-8")
    monkeypatch.setattr(lo.sweep, "load_sessions", lambda mine: [row, copy])
    assert lo.session_items(NOW) is None


def test_an_unknown_session_list_removes_nothing(lo, monkeypatch):
    monkeypatch.setattr(lo.sweep, "load_sessions", lambda mine: None if mine else [])
    assert lo.session_items(NOW) is None


# --- the volumes -----------------------------------------------------------------------


def rows_of(*rows):
    """The pg_database file: an OID and a name of 64 bytes in each row, with other bytes between."""
    return b"".join(b"\x0b\x09" + oid.to_bytes(4, "little") + n.encode().ljust(64, b"\0") + b"\xff" * 6 for oid, n in rows)


def pg_database(*names, folders=None, spaces=0):
    rows = [(5, "postgres"), (4, "template0"), (1, "template1"), *enumerate(names, 16384)]
    dirs = [str(o) for o, _ in rows] if folders is None else folders
    return f"{' '.join(dirs)} /{spaces}/{len(rows_of(*rows))}", rows_of(*rows)


def volumes(lo, monkeypatch, *, name=ANON, age_h=25.0, labels=None, raw=None, alone=True, user="dev"):
    made = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - age_h * H))
    calls = []

    def run(argv, timeout=0):
        calls.append(argv)
        if argv[1:3] == ["volume", "ls"]:
            return 0, name + "\n"
        if argv[1:3] == ["volume", "inspect"]:
            return 0, json.dumps([{"Name": name, "CreatedAt": made, "Labels": labels}])
        body = f"{raw[0]}\n{base64.b64encode(raw[1]).decode()}\n" if raw is not None else ""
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
    for names in ((), ("acb",), ("acb_tenant", "acb"), ("acb_tenant", "customers"), ("acb_tenantx",),
                  *(("acb_tenant", n) for n in ("My App", "shop.live", "2024sales", "données", "acb_tenant x"))):
        assert not volumes(lo, monkeypatch, raw=pg_database(*names)), names
    assert not volumes(lo, monkeypatch, raw=None)  # empty, or a Redis dump


def test_each_database_folder_needs_its_row(lo, monkeypatch):
    """A crash can lose the row of a new database, and a name can be one that no pattern reads."""
    folders, raw = pg_database("acb_tenant")
    assert volumes(lo, monkeypatch, raw=(folders, raw))
    assert volumes(lo, monkeypatch, raw=(folders.replace("16384", "16384 pgsql_tmp"), raw))
    for bad in (folders.replace("16384", "16384 16999"),  # a database with no row
                folders.replace("/0/", "/1/"),  # a tablespace: its databases have no folder in base/
                folders.split("/")[0], folders.rpartition("/")[0],  # cut output
                folders.replace("16384", "")):
        assert not volumes(lo, monkeypatch, raw=(bad, raw)), bad
    size = f"/{len(raw)}"
    renamed = raw + rows_of((16384, "My App"))  # the same database, with another name in a second row
    assert not volumes(lo, monkeypatch, raw=(folders.replace(size, f"/{len(renamed)}"), renamed))
    assert not volumes(lo, monkeypatch, raw=(folders, raw[:-3]))  # a file that is cut


def test_a_probe_that_fails_proves_nothing_and_leaves_no_container(lo, monkeypatch):
    calls = []
    folders, raw = pg_database("acb_tenant")
    said = f"#{ANON}\n{folders}\n{base64.b64encode(raw).decode()}\n"
    monkeypatch.setattr(lo, "run", lambda argv, timeout=0: calls.append(argv) or (1, said))
    assert lo.look([ANON]) == {}
    name = calls[0][calls[0].index("--name") + 1]
    assert calls[1] == ["docker", "rm", "-f", name]


def test_nothing_starts_near_the_end_of_the_job(lo, monkeypatch, capsys):
    monkeypatch.setenv("METORITE_DEADLINE", str(int(time.time()) + 600))
    monkeypatch.setattr(lo, "run", lambda *a, **k: pytest.fail("it started"))
    assert lo.look([ANON]) == {}
    record(lo)
    monkeypatch.setattr(lo, "session_items", lambda now: [lo.Item("session", "0000000a", True, "x")])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [])
    assert lo.main(["--apply"]) == 0
    assert "1 wait for the next run" in capsys.readouterr().out


def test_a_first_database_with_another_name_stays(lo, monkeypatch):
    """`postgres` has an OID that initdb gave. With another name it can hold work of a person."""
    folders, raw = pg_database("acb_tenant")
    other = raw.replace(b"postgres" + bytes(4), b"customer" + bytes(4))
    assert other != raw
    assert not volumes(lo, monkeypatch, raw=(folders, other))


def test_a_volume_with_an_unreadable_age_stays(lo, monkeypatch):
    monkeypatch.setattr(lo.time, "strftime", lambda *a: "no date")
    assert not volumes(lo, monkeypatch, labels={"metorite.user": "dev"})


@pytest.mark.parametrize(("value", "alone"), [(None, False), ("", False), ("0", False), ("1", True)])
def test_only_the_switch_says_that_one_person_uses_docker(lo, monkeypatch, value, alone):
    seen = []
    if value is not None:
        monkeypatch.setenv("MAINT_DOCKER_ALONE", value)
    monkeypatch.setattr(lo, "session_items", lambda now: [])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, a: seen.append((user, a)) or [])
    assert lo.main([]) == 0
    assert seen == [(lo.getpass.getuser(), alone)]


def test_an_unread_volume_list_is_not_an_empty_one(lo, monkeypatch):
    monkeypatch.setattr(lo, "run", lambda argv, timeout=0: (1, ""))
    assert lo.volume_items(NOW, "dev", True) is None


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
    assert "dangling=true" in lo.calls[0]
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
    assert "24 h" in lo.remove(lo.Item("session", "0000000a", True, "x"))
    assert "cannot be read" in lo.remove(lo.Item("session", "0000000b", True, "no state file"))
    assert calls == []


@pytest.mark.parametrize(("codes", "result"), [([1, 1], 1), ([1, 0], 0)])
def test_the_job_fails_only_when_every_removal_fails(lo, monkeypatch, capsys, codes, result):
    monkeypatch.setattr(lo, "session_items", lambda now: [])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [lo.Item("volume", c * 64, True, "x") for c in "ab"])
    left = iter(codes)
    monkeypatch.setattr(lo, "run", lambda argv, timeout=0: (next(left), "volume is in use"))
    assert lo.main(["--apply"]) == result
    assert "\tvolume is in use" in capsys.readouterr().out


def test_failures_count_when_the_time_ends_first(lo, monkeypatch):
    """Each removal hangs until its own limit, so the run never gets to the end of the list."""
    monkeypatch.setattr(lo, "session_items", lambda now: [])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [lo.Item("volume", c * 64, True, "x") for c in "ab"])
    monkeypatch.setattr(lo, "run", lambda argv, timeout=0: (1, "TimeoutExpired"))
    left = iter([100.0, -1.0])
    monkeypatch.setattr(lo, "time_left", lambda: next(left))
    assert lo.main(["--apply"]) == 1


def test_a_run_has_a_limit_and_says_so(lo, monkeypatch, capsys):
    monkeypatch.setattr(lo, "MAX_REMOVALS", 1)
    monkeypatch.setattr(lo, "session_items", lambda now: [])
    monkeypatch.setattr(lo, "volume_items", lambda now, user, alone: [lo.Item("volume", c * 64, True, "x") for c in "ab"])
    assert lo.main([]) == 0
    out = capsys.readouterr().out
    assert "2 can go, 0 stay. This run takes 1" in out
    assert out.count("  go\t") == 1
