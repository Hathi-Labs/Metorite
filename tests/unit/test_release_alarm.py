"""Task 6921: a release that does not reach production reaches a person (R7 fence).

Spec: ``project-docs/specs/staging_and_daily_release.md``.

The job ``delivery`` of ``vps-health.yml`` named each lost release slot from
2026-12-25 to 12-27. It only turned its own run red, and nobody saw it. Now
``scripts/release_alarm.sh`` keeps one open GitHub issue:

  1. A fault opens it. A new slot adds one comment. The same slot adds none.
  2. Only a proven recovery closes it. A crash or a silent box does not.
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
flag = lambda n: a[a.index(n) + 1]
assert a[0] == "label" or flag("--repo") == "o/r", a
if a[:2] == ["label", "create"]:
    db["labels"].append(a[2])
elif a[:2] == ["issue", "list"]:
    assert flag("--label") == "release-stuck" and flag("--state") == "open"
    hit = [i for i in db["issues"] if i["open"] and i["label"] == "release-stuck"]
    if hit: print(hit[-1]["number"])
elif a[:2] == ["issue", "view"]:
    i = db["issues"][int(a[2]) - 1]
    row = {"body": i["texts"][0], "comments": [
        {"body": t, "author": {"login": "stranger" if t.startswith("STRANGER") else "github-actions"}}
        for t in i["texts"][1:]]}
    sys.stdout.write(subprocess.run(["jq", "-r", flag("--jq")], input=json.dumps(row), text=True,
                                    capture_output=True, check=True).stdout)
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
            to: str = "owner") -> list[dict]:
        alarm = self.tmp / "alarm.tsv"
        alarm.unlink(missing_ok=True)
        if not missing:
            alarm.write_text(lines, encoding="utf-8")
        env = {**os.environ, "PATH": f"{self.tmp / 'ghbin'}{os.pathsep}{os.environ['PATH']}",
               "FAKE_ISSUES": str(self.db), "GITHUB_REPOSITORY": "o/r", "RUN_URL": "https://run/1",
               "ALARM_TO": to}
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
