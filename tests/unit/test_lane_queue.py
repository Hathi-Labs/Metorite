"""LANE-LIFE-3 (task 4631): ``queue.sh add``, the one writer of ``~/lanes/queue.tsv``.

Every case runs in a temp HOME and a temp lanes folder. No session starts.
Spec: docs/home_box.md §3.11.5.
"""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HS = ROOT / "scripts" / "home_server"
QUEUE_SH = HS / "queue.sh"


def _env(home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("KEEPER_")}
    env.update(HOME=str(home), KEEPER_LANES_DIR=str(home / "lanes"))
    return env


def _add(home, *args, stdin=None):
    return subprocess.run(
        ["bash", str(QUEUE_SH), "add", *args],
        capture_output=True, text=True, timeout=60, env=_env(home), input=stdin, cwd=home,
    )


GOOD = ("--task", "4631", "--tier", "HIGH", "--model", "opus")


def _keeper(home, monkeypatch):
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("KEEPER_LANES_DIR", str(home / "lanes"))
    for name in ("lane_keeper", "lane_queue"):
        sys.modules.pop(name, None)
    mods = []
    for name in ("lane_keeper", "lane_queue"):
        spec = importlib.util.spec_from_file_location(name, HS / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        mods.append(mod)
    return mods


def test_add_writes_one_row_in_the_column_order_of_the_spec(tmp_path, monkeypatch):
    r = _add(tmp_path, *GOOD, "--brief", "Build the take.", "--dispatched-by", "run-9")
    assert r.returncode == 0, r.stderr
    row_id = r.stdout.strip()
    lines = (tmp_path / "lanes" / "queue.tsv").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    f = lines[0].split("\t")
    assert f[0] == row_id and f[1:7] == ["4631", "HIGH", "opus", "*", "run-9", f[6]]
    assert f[7] == "Build the take."
    lk, _ = _keeper(tmp_path, monkeypatch)
    rows = lk.read_queue(tmp_path / "lanes" / "queue.tsv")
    assert [(r.row_id, r.lane, r.model) for r in rows] == [(row_id, "*", "opus")]
    # A second add appends. It never rewrites the first row.
    assert _add(tmp_path, *GOOD, "--lane", "lane-devx", "--brief", "Two.").returncode == 0
    lines2 = (tmp_path / "lanes" / "queue.tsv").read_text(encoding="utf-8").splitlines()
    assert lines2[0] == lines[0] and lines2[1].split("\t")[4] == "lane-devx"


@pytest.mark.parametrize(
    "args",
    [
        ("--task", "12; rm -rf /", "--tier", "HIGH", "--model", "opus"),
        ("--task", "0", "--tier", "HIGH", "--model", "opus"),
        ("--task", "4631\n", "--tier", "HIGH", "--model", "opus"),  # "$" lets a new line through
        ("--task", "4631", "--tier", "HIGH", "--model", "opus\n"),
        (*GOOD, "--lane", "lane-devx\n"),
        (*GOOD, "--dispatched-by", "run-9\n"),
        ("--task", "4631", "--tier", "MEGA", "--model", "opus"),
        ("--task", "4631", "--tier", "HIGH", "--model", "--dangerously-skip-permissions"),
        ("--task", "4631", "--tier", "HIGH", "--model", "opus $(id)"),
        (*GOOD, "--lane", "lane-orch"),
        (*GOOD, "--lane", "lane-merge-2"),
        (*GOOD, "--lane", "lane a"),
        (*GOOD, "--dispatched-by", "run;x"),
    ],
)
def test_add_rejects_a_bad_row_and_writes_nothing(tmp_path, args):
    r = _add(tmp_path, *args, "--brief", "x")
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert not (tmp_path / "lanes" / "queue.tsv").exists()


@pytest.mark.parametrize("brief", ["", "   ", "bell \x07 here", "nul \x1b esc"])
def test_add_rejects_a_bad_brief(tmp_path, brief):
    r = _add(tmp_path, *GOOD, "--brief", brief)
    assert r.returncode == 2
    assert not (tmp_path / "lanes" / "queue.tsv").exists()


def test_add_has_no_shell_injection(tmp_path):
    r = _add(tmp_path, *GOOD, "--brief", "$(touch pwned) `touch pwned2`; touch pwned3")
    assert r.returncode == 0
    assert not any((tmp_path / n).exists() for n in ("pwned", "pwned2", "pwned3"))
    f = (tmp_path / "lanes" / "queue.tsv").read_text(encoding="utf-8").rstrip("\n").split("\t")
    assert f[7] == "$(touch pwned) `touch pwned2`; touch pwned3"


def test_a_long_brief_from_stdin_goes_to_a_brief_file(tmp_path, monkeypatch):
    text = "Line one.\n\tLine two with a tab.\n" + "x" * 400
    r = _add(tmp_path, *GOOD, "--brief", "-", stdin=text)
    assert r.returncode == 0, r.stderr
    row_id = r.stdout.strip()
    path = tmp_path / "lanes" / "briefs" / f"{row_id}.txt"
    f = (tmp_path / "lanes" / "queue.tsv").read_text(encoding="utf-8").rstrip("\n").split("\t")
    assert len(f) == 8 and f[7] == str(path)
    assert path.read_text(encoding="utf-8") == text.strip() + "\n"
    lk, _ = _keeper(tmp_path, monkeypatch)
    row = lk.read_queue(tmp_path / "lanes" / "queue.tsv")[0]
    assert lk.row_brief(row) == text.strip()


def test_add_waits_for_the_queue_lock_and_writes_nothing_when_it_does_not_come(tmp_path, monkeypatch):
    lk, lq = _keeper(tmp_path, monkeypatch)
    monkeypatch.setattr(lq, "LOCK_WAIT_S", 0.3)
    with lk.queue_lock(tmp_path / "lanes") as got:
        assert got
        rc = lq.main(["add", *GOOD, "--brief", "x"])
    assert rc == 3
    assert not (tmp_path / "lanes" / "queue.tsv").exists()
    assert lq.main(["add", *GOOD, "--brief", "x"]) == 0


def test_the_keeper_skips_a_hand_edited_bad_line(tmp_path, monkeypatch):
    lk, _ = _keeper(tmp_path, monkeypatch)
    (tmp_path / "lanes").mkdir()
    good = "\t".join(("q20261201120000-abcdef", "7", "LOW", "sonnet", "*", "-", "2026-12-01T12:00:00Z", "ok"))
    bad = "\t".join(("q20261201120000-abcdef", "7", "LOW", "-x", "*", "-", "2026-12-01T12:00:00Z", "no"))
    (tmp_path / "lanes" / "queue.tsv").write_text(f"{bad}\nshort line\n{good}\n", encoding="utf-8")
    rows = lk.read_queue(tmp_path / "lanes" / "queue.tsv")
    assert [r.brief for r in rows] == ["ok"]


def test_the_lock_wait_of_add_outlasts_a_take(tmp_path, monkeypatch):
    lk, lq = _keeper(tmp_path, monkeypatch)
    assert lq.LOCK_WAIT_S >= 240  # the take holds the lock through claude --bg (120 s)
    row = lk.QueueRow("q20261201120000-abcdef", "4631\n", "LOW", "sonnet", "*", "-",
                      "2026-12-01T12:00:00Z", "x")
    assert lk.row_problem(row) == "bad the task (a task number)"
