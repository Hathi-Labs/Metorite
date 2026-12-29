"""Task 6921: a release that does not reach production reaches a person (R7 fence).

Spec: ``project-docs/specs/staging_and_daily_release.md``.

The job ``delivery`` of ``vps-health.yml`` named each lost release slot from
2026-12-25 to 12-27. It only turned its own run red, and nobody saw it. Now
``scripts/release_alarm.sh`` keeps one open GitHub issue:

  1. A fault opens it. A new slot adds one comment. The same slot adds none.
  2. Only a proven recovery closes it. A crash or a silent box does not.
  3. A lost slot is named also after the next slot shipped, one time (task 6943).
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.unit import test_daily_release as daily

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "release_alarm.sh"

#: A gh with one repository of issues in a file. It refuses a call that it does not know.
_GH = '''#!/usr/bin/env python3
import json, os, subprocess, sys
path = os.environ["FAKE_ISSUES"]
db = json.load(open(path, encoding="utf-8"))
a = sys.argv[1:]
if os.environ.get("FAIL_ON") and os.environ["FAIL_ON"] in " ".join(a): sys.exit("HTTP 502")
flag = lambda n: a[a.index(n) + 1]
def row(i):
    return {"body": i["texts"][0], "comments": [
        {"body": t, "author": {"login": "stranger" if t.startswith("STRANGER") else "github-actions"}}
        for t in i["texts"][1:]]}
def cut(doc):
    sys.stdout.write(subprocess.run(["jq", "-r", flag("--jq")], input=json.dumps(doc), text=True,
                                    capture_output=True, check=True).stdout)
assert a[0] == "label" or flag("--repo") == "o/r", a
if a[:2] == ["label", "create"]:
    db["labels"].append(a[2])
elif a[:2] == ["issue", "list"]:
    assert flag("--label") == "release-stuck"
    hit = [i for i in db["issues"] if i["label"] == "release-stuck" and (i["open"] or flag("--state") == "all")]
    if flag("--state") == "all":
        assert flag("--json") == "body,comments"
        cut([{**row(i), "comments": row(i)["comments"][:100]} for i in reversed(hit)])
    elif hit: print(hit[-1]["number"])
elif a[:2] == ["issue", "view"]:
    cut(row(db["issues"][int(a[2]) - 1]))
elif a[:2] == ["issue", "edit"]:
    if flag("--add-assignee") == "nobody": sys.exit("not found")
    db["issues"][int(a[2]) - 1].setdefault("told", []).append(flag("--add-assignee"))
elif a[:2] == ["issue", "create"]:
    assert flag("--label") in db["labels"], "gh refuses a label that does not exist"
    db["issues"].append({"number": len(db["issues"]) + 1, "open": True, "label": flag("--label"),
                         "texts": [open(flag("--body-file"), encoding="utf-8").read()]})
    print(f"https://github.com/o/r/issues/{len(db['issues'])}")
elif a[:2] == ["issue", "comment"]:
    db["issues"][int(a[2]) - 1]["texts"].append(open(flag("--body-file"), encoding="utf-8").read())
elif a[:2] == ["issue", "close"]:
    i = db["issues"][int(a[2]) - 1]
    i["open"] = False
    i["texts"].append(flag("--comment"))
else:
    sys.exit(f"unknown call: {a}")
json.dump(db, open(path, "w", encoding="utf-8"))
'''


class _Repo:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.db = tmp, tmp / "issues.json"
        self.db.write_text(json.dumps({"labels": [], "issues": []}), encoding="utf-8")
        (tmp / "ghbin").mkdir()
        gh = tmp / "ghbin" / "gh"
        gh.write_text(_GH, encoding="utf-8")
        gh.chmod(0o755)

    def run(self, lines: str = "", clean: str = "", *, missing: bool = False,
            to: str = "owner", fail: str = "") -> list[dict]:
        alarm = self.tmp / "alarm.tsv"
        alarm.unlink(missing_ok=True)
        if not missing:
            alarm.write_text(lines, encoding="utf-8")
        env = {**os.environ, "PATH": f"{self.tmp / 'ghbin'}{os.pathsep}{os.environ['PATH']}",
               "FAKE_ISSUES": str(self.db), "GITHUB_REPOSITORY": "o/r", "RUN_URL": "https://run/1",
               "ALARM_TO": to, "FAIL_ON": fail}
        p = subprocess.run([daily._BASH, str(SCRIPT), str(alarm), clean], env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert p.returncode == 0, p.stdout + p.stderr
        self.out = p.stdout
        return json.loads(self.db.read_text(encoding="utf-8"))["issues"]


@pytest.fixture
def repo(tmp_path: Path) -> _Repo:
    if not daily._BASH:
        pytest.skip("no bash")
    return _Repo(tmp_path)


_ONE = "slot 2026-12-26 21:30\tThe 2026-12-26 21:30 UTC release slot did not ship.\n"
_TWO = "slot 2026-12-27 05:30\tThe 2026-12-27 05:30 UTC release slot did not ship.\n"


def test_a_lost_slot_opens_one_issue_and_sends_one_message(repo: _Repo) -> None:
    issues = repo.run(_ONE)
    assert len(issues) == 1 and "The 2026-12-26 21:30 UTC release slot did not ship." in issues[0]["texts"][0]
    assert "https://run/1" in issues[0]["texts"][0]
    # The job runs 3 to 5 times a day, and the slot is still the same.
    assert len(repo.run(_ONE)[0]["texts"]) == 1
    # The next lost slot goes to the same issue, one time.
    repo.run(_TWO)
    issues = repo.run(_TWO)
    assert len(issues) == 1 and len(issues[0]["texts"]) == 2


def test_the_issue_is_assigned_to_a_person(repo: _Repo) -> None:
    """GitHub tells nobody of an issue with no assignee that nobody watches."""
    assert repo.run(_ONE)[0]["told"] == ["owner"]
    assert "::warning::" not in repo.out
    # The assignee comes before the comment, so the comment tells them.
    script = SCRIPT.read_text(encoding="utf-8")
    assert script.index('assign "$open"') < script.index('gh issue comment "$open"')


def test_a_name_that_comes_later_is_assigned_with_no_new_message(repo: _Repo) -> None:
    repo.run(_ONE, to="")
    issue = repo.run(_ONE)[0]
    assert issue["told"] == ["owner"] and len(issue["texts"]) == 1


@pytest.mark.parametrize("to", ["", "nobody"])
def test_no_person_to_tell_still_opens_the_issue_and_warns(repo: _Repo, to: str) -> None:
    issues = repo.run(_ONE, to=to)
    assert len(issues) == 1 and "told" not in issues[0]
    assert "::warning::" in repo.out and "RELEASE_ALARM_TO" in repo.out
    assert len(repo.run(_TWO, to=to)[0]["texts"]) == 2


def test_a_comment_of_a_stranger_silences_nothing(repo: _Repo) -> None:
    """The repository is public, and a slot key is easy to guess."""
    repo.run(_ONE)
    db = json.loads(repo.db.read_text(encoding="utf-8"))
    db["issues"][0]["texts"].append("STRANGER <!-- release-alarm: slot 2026-12-27 05:30 -->")
    repo.db.write_text(json.dumps(db), encoding="utf-8")
    assert len(repo.run(_TWO)[0]["texts"]) == 3


def test_two_faults_of_one_run_go_in_one_message(repo: _Repo) -> None:
    repo.run(_ONE)
    issues = repo.run(_ONE + "box abc\tThe box did not install it.\n")
    assert len(issues) == 1 and "The box did not install it." in issues[0]["texts"][1]


def test_only_a_proven_recovery_closes_the_issue(repo: _Repo) -> None:
    repo.run(_ONE)
    for clean in ("", "false"):
        assert repo.run("", clean)[0]["open"], "no alarm and no proof must change nothing"
    assert repo.run(missing=True)[0]["open"]
    assert repo.run(_ONE, "true")[0]["open"], "an alarm wins over `clean`"
    issues = repo.run("", "true")
    assert not issues[0]["open"]
    # A later fault opens a new issue, because the old one is closed.
    issues = repo.run(_TWO)
    assert [i["open"] for i in issues] == [False, True]


def test_a_recovery_with_no_issue_writes_nothing(repo: _Repo) -> None:
    assert repo.run("", "true") == []


# ── A lost slot that a later slot repaired (task 6943) ───────────────────────

_PAST = _ONE.replace("\n", "\tpast\n")


def test_a_past_slot_opens_an_issue_and_the_next_clean_run_closes_it(repo: _Repo) -> None:
    issues = repo.run(_PAST, "true")
    assert len(issues) == 1 and issues[0]["open"] and issues[0]["told"] == ["owner"]
    text = issues[0]["texts"][0]
    assert "The 2026-12-26 21:30 UTC release slot did not ship.\n" in text and "past" not in text
    assert "Merged work waits" not in text, "a later slot can have shipped it"
    assert "if main was red" in text and "RELEASE_HOLD=1" in text, "the other causes"
    issues = repo.run(_PAST, "true")
    assert len(issues) == 1 and not issues[0]["open"]
    # The job names the slot for two days. The closed issue holds it.
    assert repo.run(_PAST, "true") == issues


@pytest.mark.parametrize("clean", ["", "true"])
def test_a_slot_that_was_told_while_it_was_lost_is_not_told_again(repo: _Repo, clean: str) -> None:
    repo.run(_ONE)
    issues = repo.run(_PAST, clean)
    assert len(issues) == 1 and issues[0]["open"] is (clean != "true")
    assert "release slot did not ship" not in "".join(issues[0]["texts"][1:])


def test_a_new_fault_does_not_repeat_the_past_slot_of_a_closed_issue(repo: _Repo) -> None:
    repo.run(_PAST)
    repo.run(_PAST, "true")
    issues = repo.run(_PAST + _TWO)
    assert [i["open"] for i in issues] == [False, True]
    assert "12-27 05:30" in issues[1]["texts"][0] and "12-26 21:30" not in issues[1]["texts"][0]
    assert "Merged work waits" in issues[1]["texts"][0]


def test_a_failed_list_of_old_issues_does_not_stop_a_fault_of_now(repo: _Repo) -> None:
    issues = repo.run(_PAST + _TWO, fail="--state all")
    assert len(issues) == 1 and "12-27 05:30" in issues[0]["texts"][0]
    assert "12-26 21:30" not in issues[0]["texts"][0] and "::warning::GitHub did not list" in repo.out
    # The next run tells the past slot.
    assert "12-26 21:30" in repo.run(_PAST + _TWO)[0]["texts"][1]


def test_the_list_that_cuts_the_comments_does_not_hold_the_issue_open(repo: _Repo) -> None:
    """`gh issue list` gives 100 comments of an issue, and `gh issue view` gives all."""
    repo.run(_TWO)
    db = json.loads(repo.db.read_text(encoding="utf-8"))
    db["issues"][0]["texts"] += ["STRANGER hello"] * 100
    repo.db.write_text(json.dumps(db), encoding="utf-8")
    assert "12-26 21:30" in repo.run(_PAST)[0]["texts"][-1]
    assert not repo.run(_PAST, "true")[0]["open"]


def test_a_stranger_cannot_silence_a_past_slot(repo: _Repo) -> None:
    repo.run(_TWO)
    db = json.loads(repo.db.read_text(encoding="utf-8"))
    db["issues"][0]["texts"].append("STRANGER <!-- release-alarm: slot 2026-12-26 21:30 -->")
    repo.db.write_text(json.dumps(db), encoding="utf-8")
    assert "12-26 21:30" in repo.run(_PAST)[0]["texts"][-1]


# ── The job writes what the script reads ─────────────────────────────────────


def _delivery() -> dict:
    return yaml.safe_load(daily._HEALTH.read_text(encoding="utf-8"))["jobs"]["delivery"]


def test_the_job_may_write_issues_and_sends_the_alarm_after_a_red_check() -> None:
    job = _delivery()
    assert job["permissions"] == {"contents": "read", "issues": "write"}
    names = [s.get("id") or s.get("name") for s in job["steps"]]
    send = job["steps"][-1]
    assert names[-2] == "compare" and "scripts/release_alarm.sh" in send["run"]
    assert send["if"] == "${{ !cancelled() }}", "the check before it ends red on each fault"
    assert send["env"]["ALARM_TO"] == "${{ vars.RELEASE_ALARM_TO }}"
    assert send["env"]["CLEAN"] == "${{ steps.compare.outputs.clean }}"
    assert job["steps"][-2]["env"]["ALARM_FILE"] == "${{ runner.temp }}/release_alarm.tsv"
    assert '"$RUNNER_TEMP/release_alarm.tsv"' in send["run"]


@daily.needs_bash
@pytest.mark.parametrize("green", ["main", "release"])
def test_a_lost_slot_writes_its_line(tmp_path: Path, monkeypatch, green: str) -> None:
    """One key for both causes, so a slot sends one message."""
    alarm, output = tmp_path / "alarm.tsv", tmp_path / "output"
    monkeypatch.setenv("ALARM_FILE", str(alarm))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    rc, out, _ = daily._run_delivery_check(tmp_path, green=green, now="2026-12-22 20:54",
                                           merged="2026-12-22 05:42")
    assert rc == 1, out
    key, text = alarm.read_text(encoding="utf-8").rstrip("\n").split("\t")
    assert key == "slot 2026-12-22 13:30" and "The 2026-12-22 13:30 UTC" in text
    assert not output.exists()


@daily.needs_bash
@pytest.mark.parametrize(("moved", "rc", "said"), [
    # The commit is 40 h old, and `release` moved to it one hour ago.
    ("2026-12-22T11:00:00Z", 0, []),
    ("2026-12-22T08:59:00Z", 1, ["box"]),
    # GitHub does not say when. The run is red, and no false time goes out.
    (None, 1, []),
])
def test_a_box_behind_release_counts_from_the_move(tmp_path: Path, monkeypatch, moved: str | None,
                                                   rc: int, said: list[str]) -> None:
    alarm = tmp_path / "alarm.tsv"
    monkeypatch.setenv("ALARM_FILE", str(alarm))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    got, out, _ = daily._run_delivery_check(tmp_path, green="main", waiting=0, serving="before", moved=moved,
                                            now="2026-12-22 12:00", merged="2026-12-20 20:00")
    lines = alarm.read_text(encoding="utf-8").splitlines() if alarm.exists() else []
    assert (got, [line.split()[0] for line in lines]) == (rc, said), out


@daily.needs_bash
@pytest.mark.parametrize(("serving", "hold", "waiting", "clean", "keys"), [
    ("release", "", 0, True, []),
    ("release", "1", 0, False, []),       # a hold is no recovery
    ("release", "", 2, False, ["slot"]),  # the box is right, and the slot is lost
    (None, "", 0, False, []),             # a silent box proves nothing
    ("null", "", 0, False, []),           # a box that does not know its commit, too
    ("f" * 40, "", 0, False, ["foreign"]),
])
def test_clean_needs_the_proof(tmp_path: Path, monkeypatch, serving: str | None, hold: str,
                               waiting: int, clean: bool, keys: list[str]) -> None:
    alarm, output = tmp_path / "alarm.tsv", tmp_path / "output"
    monkeypatch.setenv("ALARM_FILE", str(alarm))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    rc, out, _ = daily._run_delivery_check(tmp_path, green="main", hold=hold, waiting=waiting,
                                           serving=serving)
    said = output.read_text(encoding="utf-8") if output.exists() else ""
    assert (said == "clean=true\n") is clean, out
    lines = alarm.read_text(encoding="utf-8").splitlines() if alarm.exists() else []
    assert [line.split()[0] for line in lines] == keys, out
    assert rc == (1 if keys else 0), out


@daily.needs_bash
@pytest.mark.parametrize(("now", "merged", "moves", "slots"), [
    # The 13:30 slot of 12-22 shipped nothing, and the 21:30 slot shipped at 22:35.
    ("2026-12-22 23:00", "2026-12-22 05:42", ["2026-12-22 22:35"], ["2026-12-22 13:30"]),
    # `release` moved two times since. The line names the first move.
    ("2026-12-23 07:00", "2026-12-22 05:42", ["2026-12-23 06:30", "2026-12-22 22:35"], ["2026-12-22 13:30"]),
    # Two slots in a row were lost. Each one gets its line.
    ("2026-12-23 07:00", "2026-12-22 05:42", ["2026-12-23 06:30"], ["2026-12-22 13:30", "2026-12-22 21:30"]),
    # The slot shipped at the end of its window.
    ("2026-12-22 23:00", "2026-12-22 05:42", ["2026-12-22 20:29"], []),
    # Nothing was ready 6 h before the slot, and one minute more makes it ready.
    ("2026-12-22 23:00", "2026-12-22 07:31", ["2026-12-22 22:35"], []),
    ("2026-12-22 23:00", "2026-12-22 07:30", ["2026-12-22 22:35"], ["2026-12-22 13:30"]),
    # GitHub left 26 h between two runs of the job.
    ("2026-12-23 23:00", "2026-12-22 05:42", ["2026-12-22 22:35"], ["2026-12-22 13:30"]),
    # Two days after the close it is old news.
    ("2026-12-24 20:30", "2026-12-22 05:42", ["2026-12-22 22:35"], ["2026-12-22 13:30"]),
    ("2026-12-24 20:31", "2026-12-22 05:42", ["2026-12-22 22:35"], []),
])
def test_a_lost_slot_is_named_after_the_next_slot_shipped(
    tmp_path: Path, monkeypatch, now: str, merged: str, moves: list[str], slots: list[str],
) -> None:
    alarm, output = tmp_path / "alarm.tsv", tmp_path / "output"
    monkeypatch.setenv("ALARM_FILE", str(alarm))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    log = [*((m, "base") for m in moves), ("2026-12-01 05:40", "before")]
    rc, out, _ = daily._run_delivery_check(tmp_path, green="main", waiting=0, serving="release",
                                           now=now, merged=merged, log=log)
    assert rc == 0, "nothing waits now, so the run stays green: " + out
    assert output.read_text(encoding="utf-8") == "clean=true\n"
    rows = [x.split("\t") for x in alarm.read_text(encoding="utf-8").splitlines()] if alarm.exists() else []
    assert [(r[0], r[2]) for r in rows] == [(f"slot {s}", "past") for s in slots], out
    # `merged` holds for the commit before `base` too, so one commit waited.
    assert all("left 1 commit(s) behind that merged 6 h or more before it." in r[1] and f"moved next at {moves[-1]} UTC" in r[1] for r in rows), rows


@daily.needs_bash
def test_a_slot_that_is_still_open_is_not_lost(tmp_path: Path, monkeypatch) -> None:
    """The 13:30 slot closes at 20:30. Until then it can still ship."""
    alarm = tmp_path / "alarm.tsv"
    monkeypatch.setenv("ALARM_FILE", str(alarm))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    rc, out, _ = daily._run_delivery_check(tmp_path, green="main", now="2026-12-22 20:29",
                                           merged="2026-12-22 05:42", log=[("2026-12-01 05:40", "base")])
    assert rc == 0 and not alarm.exists(), out


@daily.needs_bash
def test_the_slot_that_still_waits_gets_one_line_and_not_two(tmp_path: Path, monkeypatch) -> None:
    alarm = tmp_path / "alarm.tsv"
    monkeypatch.setenv("ALARM_FILE", str(alarm))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    rc, out, _ = daily._run_delivery_check(tmp_path, green="main", now="2026-12-23 04:30",
                                           merged="2026-12-22 05:42", log=[("2026-12-01 05:40", "base")])
    assert rc == 1, out
    rows = [x.split("\t") for x in alarm.read_text(encoding="utf-8").splitlines()]
    assert [(r[0], r[2:]) for r in rows] == [("slot 2026-12-22 21:30", []), ("slot 2026-12-22 13:30", ["past"])]
    assert "They still wait." in rows[1][1]


@daily.needs_bash
@pytest.mark.parametrize(("hold", "log", "said"), [
    ("1", [("2026-12-22 22:35", "base"), ("2026-12-01 05:40", "before")], None),
    ("", None, "GitHub did not give the log of release"),
    # The log starts after the slot, or it names a commit that main does not hold.
    ("", [("2026-12-22 22:35", "base")], "does not say what it held"),
    ("", [("2026-12-22 22:35", "base"), ("2026-12-01 05:40", "f" * 40)], "does not say what it held"),
])
def test_a_past_slot_needs_the_log_and_no_hold(tmp_path: Path, monkeypatch, hold: str,
                                               log: list | None, said: str | None) -> None:
    alarm = tmp_path / "alarm.tsv"
    monkeypatch.setenv("ALARM_FILE", str(alarm))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    rc, out, _ = daily._run_delivery_check(tmp_path, green="main", waiting=0, serving="release", hold=hold,
                                           now="2026-12-22 23:00", merged="2026-12-22 05:42", log=log)
    assert rc == 0 and not alarm.exists(), out
    assert ("::warning::" not in out) if said is None else said in out


def test_the_past_check_reads_the_same_slots_and_close(tmp_path: Path) -> None:
    """Move a slot or the close, and both parts of the job must move."""
    run = next(s for s in _delivery()["steps"] if s.get("id") == "compare")["run"]
    now_part, past_part = run.split("# ── 2b.")
    loop = next(x.strip() for x in now_part.splitlines() if x.strip().startswith("for s in "))
    assert loop in past_part
    close = now_part.split("closed=$(( now - ")[1].split(" ")[0]
    assert f"shut=$(( slot + {close} ))" in past_part
