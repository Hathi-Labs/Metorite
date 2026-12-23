"""CIV-28 (D218): scripts/home_server/merge_bot.sh.

A temp git repo with a bare origin, a shimmed `gh` and a shimmed premerge serve
every case. One case runs the REAL scripts/premerge.sh.

The `gh` shim is honest about shape. It serves the JSON that real gh prints,
with only the fields that the call asks for in `--json`. It applies `--jq` with
a real `jq` when one exists, and it fails the call when none does, so a script
that leans on `--jq` cannot pass here by luck. `gh pr checks` exits 8 when a
check is pending and 1 when one failed, as real gh does.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.unit._own_files import entries

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "home_server" / "merge_bot.sh"
#: CIV-31d (H1): the one reader of the auto-revert mode.
MODE_READER = ROOT / "scripts" / "home_server" / "auto_revert_mode.sh"
PREMERGE = ROOT / "scripts" / "premerge.sh"
#: Task 3415: the one copy of the release freeze. The bot runs it from its own checkout.
FREEZE = ROOT / "scripts" / "release_freeze.sh"
OUTSIDE_FREEZE = 1794823200  # 2026-11-16 10:00 UTC
IN_FREEZE = 1794861000  # 2026-11-16 20:30 UTC, inside the 20:20 window of the 21:30 slot
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")

REQUIRED = [
    "Lint",
    "Unit tests",
    "Backup/restore rehearsal",
    "Migration ladder replay",
    "Frontend (typecheck + unit tests)",
    "Operator console (typecheck + unit tests)",
    "Secret scan",
]
VERIFY = "Task: x\n\nVERIFY: PASS (verifier run 12)\nVisual review: no UI change\n"

FAKE_GH_SH = """#!/usr/bin/env bash
exec python3 "$(dirname "$0")/gh.py" "$@"
"""

# CIV-31c fix round 1: the fake `systemctl` of the merge bot. It prints the
# Environment of metorite-auto-revert.service with the mode in
# $FIX/auto_revert_mode. With no such file, it fails, as with no user bus.
FAKE_SYSTEMCTL_SH = """#!/usr/bin/env bash
echo "$*" >> "$FIX/systemctl_calls"
[ -f "$FIX/auto_revert_mode" ] || exit 1
echo "PATH=/usr/bin:/bin AUTO_REVERT_MODE=$(cat "$FIX/auto_revert_mode")"
"""

FAKE_GH_PY = r"""
import json, os, shutil, subprocess, sys

fix = os.environ["FIX"]
args = sys.argv[1:]
with open(os.path.join(fix, "calls"), "a", encoding="utf-8", newline="\n") as f:
    f.write(" ".join(args) + "\n")


def opt(name):
    return args[args.index(name) + 1] if name in args else None


def load(name):
    p = os.path.join(fix, name)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def emit(data):
    fields = opt("--json")
    if fields:
        keep = fields.split(",")
        if isinstance(data, list):
            data = [{k: r[k] for k in keep if k in r} for r in data]
        else:
            data = {k: data[k] for k in keep if k in data}
    text = json.dumps(data)
    jq = opt("--jq") or opt("-q")
    if jq:
        exe = shutil.which("jq")
        if not exe:
            sys.stderr.write("gh shim: --jq needs a real jq here, and none is on PATH\n")
            sys.exit(97)
        text = subprocess.run([exe, "-r", jq], input=text, capture_output=True, text=True).stdout
        sys.stdout.buffer.write(text.encode("utf-8"))
        return
    sys.stdout.buffer.write((text + "\n").encode("utf-8"))


if os.environ.get("FAKE_GH_DOWN"):
    sys.stderr.write("error connecting to api.github.com\n")
    sys.exit(1)

if args[0] == "api":
    emit(load("required.json"))
    sys.exit(0)
verb = " ".join(args[:2])
n = args[2] if len(args) > 2 else ""
if verb == "pr view":
    if os.environ.get("FAKE_VIEW_DOWN_AFTER_MERGE") and os.path.exists(os.path.join(fix, "merged")):
        sys.stderr.write("error connecting to api.github.com\n")
        sys.exit(1)
    emit(load(f"view_{n}.json"))
elif verb == "pr checks":
    rows = load(f"checks_{n}.json")
    if rows is None:
        sys.stderr.write("no checks reported on the 'x' branch\n")
        sys.exit(1)
    emit(rows)
    buckets = {r["bucket"] for r in rows}
    sys.exit(1 if "fail" in buckets else 8 if "pending" in buckets else 0)
elif verb == "pr merge":
    left = os.path.join(fix, "base_modified")
    if os.path.exists(left):
        with open(left, encoding="utf-8") as f:
            k = int(f.read() or "0")
        if k > 0:
            with open(left, "w", encoding="utf-8") as f:
                f.write(str(k - 1))
            sys.stderr.write("GraphQL: Base branch was modified. Review and try the merge again.\n")
            sys.exit(1)
    view = load(f"view_{n}.json")
    want = opt("--match-head-commit")
    if want and want != view["headRefOid"]:
        sys.stderr.write("GraphQL: Head branch was modified. Review and try the merge again.\n")
        sys.exit(1)
    view["state"] = "MERGED"
    view["mergeCommit"] = {"oid": "abc123"}
    with open(os.path.join(fix, f"view_{n}.json"), "w", encoding="utf-8") as f:
        json.dump(view, f)
    open(os.path.join(fix, "merged"), "w").close()
    if os.environ.get("FAKE_MERGE_FAIL"):
        sys.stderr.write("unexpected EOF\n")
        sys.exit(1)
elif verb == "pr comment":
    # CIV-28c: the bot sends the comment body on stdin (--body-file -).
    body = sys.stdin.read() if opt("--body-file") == "-" else (opt("--body") or "")
    if os.environ.get("FAKE_COMMENT_FAIL"):
        sys.stderr.write("error connecting to api.github.com\n")
        sys.exit(1)
    with open(os.path.join(fix, f"comments_{n}"), "a", encoding="utf-8", newline="\n") as f:
        f.write(body + "\n=====\n")
sys.exit(0)
"""


def git(cwd, *a):
    return subprocess.run(
        ["git", *a], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout.strip()


def wjson(path: Path, data):
    path.write_text(json.dumps(data), encoding="utf-8", newline="\n")


class Env:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.fix = tmp / "fix"
        self.fix.mkdir()
        self.origin = tmp / "origin.git"
        self.seed = tmp / "seed"
        self.heads = {}
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(
            ["git", "clone", "-q", str(self.origin), str(self.seed)],
            check=True,
            capture_output=True,
        )
        for k, v in (("user.email", "t@x.io"), ("user.name", "t")):
            git(self.seed, "config", k, v)
        self.commit("notes.md", "one\n", "base")
        git(self.seed, "push", "-q", "origin", "main")
        subprocess.run(
            ["git", "clone", "-q", str(self.origin), str(tmp / "work")],
            check=True,
            capture_output=True,
        )
        for k, v in (("user.email", "t@x.io"), ("user.name", "t")):
            git(tmp / "work", "config", k, v)
        bindir = tmp / "bin"
        bindir.mkdir()
        (bindir / "gh").write_text(FAKE_GH_SH, encoding="utf-8", newline="\n")
        (bindir / "gh").chmod(0o755)
        (bindir / "gh.py").write_text(FAKE_GH_PY, encoding="utf-8", newline="\n")
        (bindir / "systemctl").write_text(FAKE_SYSTEMCTL_SH, encoding="utf-8", newline="\n")
        (bindir / "systemctl").chmod(0o755)
        # The auto-revert unit is on, so an auto-revert PR can merge (CIV-31c).
        (self.fix / "auto_revert_mode").write_text("on\n", encoding="utf-8", newline="\n")
        wjson(self.fix / "required.json", {"strict": False, "contexts": REQUIRED, "checks": []})
        (self.fix / "calls").write_text("", encoding="utf-8")
        self.premerge("0")

    def commit(self, path, text, msg):
        (self.seed / path).parent.mkdir(parents=True, exist_ok=True)
        (self.seed / path).write_text(text, encoding="utf-8")
        git(self.seed, "add", "-A")
        git(self.seed, "commit", "-qm", msg)

    def pr(
        self,
        n,
        path="feature.txt",
        text="x\n",
        state="OPEN",
        draft=False,
        checks=None,
        queue=True,
        tier="STANDARD",
        body=VERIFY,
    ):
        """A PR branch cut from the current main, published as refs/pull/<n>/head."""
        git(self.seed, "checkout", "-q", "-B", f"pr{n}", "main")
        self.commit(path, text, f"pr {n}")
        git(
            self.seed,
            "push",
            "-q",
            "origin",
            f"pr{n}:refs/pull/{n}/head",
            f"pr{n}:refs/heads/pr{n}",
        )
        sha = git(self.seed, "rev-parse", "HEAD")
        git(self.seed, "checkout", "-q", "main")
        self.heads[n] = sha
        self.view(
            n,
            state=state,
            isDraft=draft,
            mergeCommit=None,
            headRefOid=sha,
            body=body,
            headRefName=f"pr{n}",
            isCrossRepository=False,
            baseRefName="main",
        )
        self.checks(n, checks)
        if queue:
            self.queue(n, sha=sha, tier=tier)
        return sha

    def push_pr(self, n, path="later.txt"):
        """A new commit on the PR branch, so its head moves."""
        git(self.seed, "checkout", "-q", f"pr{n}")
        self.commit(path, "later\n", f"pr {n} later")
        git(self.seed, "push", "-q", "-f", "origin", f"pr{n}:refs/pull/{n}/head")
        sha = git(self.seed, "rev-parse", "HEAD")
        git(self.seed, "checkout", "-q", "main")
        self.view(n, headRefOid=sha)
        return sha

    def queue(self, n, sha=None, tier="STANDARD", note="note", path=None, wt="/x", lane="lane-x"):
        path = path or self.tmp / "queue.tsv"
        new = not path.exists()
        with path.open("a", encoding="utf-8", newline="\n") as f:
            if new:
                f.write("# PR\ttask\tworktree\tlane\thead_sha\ttier\tnote\n")
            f.write(f"{n}\t99\t{wt}\t{lane}\t{sha or self.heads[n]}\t{tier}\t{note}\n")

    def view(self, n, **fields):
        p = self.fix / f"view_{n}.json"
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        data.update(fields)
        data.setdefault("number", int(n))
        wjson(p, data)

    def checks(self, n, rows=None, **override):
        """rows: dict name -> bucket, or a list of (name, bucket, startedAt). Default: all pass."""
        if isinstance(rows, list):
            items = rows
        else:
            d = dict(rows) if rows is not None else {name: "pass" for name in REQUIRED}
            d.update(override)
            items = [(k, v, "2026-11-13T10:00:00Z") for k, v in d.items()]
        out = []
        for i, (name, bucket, started) in enumerate(items):
            out.append(
                {
                    "name": name,
                    "bucket": bucket,
                    "state": {
                        "pass": "SUCCESS",
                        "fail": "FAILURE",
                        "pending": "PENDING",
                        "cancel": "CANCELLED",
                        "skipping": "SKIPPED",
                    }[bucket],
                    "link": f"https://github.com/o/r/actions/runs/{700 + i}/job/1",
                    "startedAt": started,
                    "completedAt": "0001-01-01T00:00:00Z" if bucket == "pending" else started,
                    "workflow": "pr-check",
                }
            )
        wjson(self.fix / f"checks_{n}.json", out)

    def premerge(self, code, move_main_once=False, move_head_of=None):
        s = self.fix / "premerge.sh"
        seed = self.seed.as_posix()
        extra = ""
        if move_main_once:
            extra += (
                f'if [ "$n" = 1 ]; then cd "{seed}" && git checkout -q main && '
                "echo more >> notes.md && git commit -qam moved && git push -q origin main; fi\n"
            )
        if move_head_of is not None:
            extra += (
                f'cd "{seed}" && git checkout -q pr{move_head_of} && echo l > later.txt && '
                f"git add -A && git commit -qm later && git push -q -f origin pr{move_head_of}:refs/pull/{move_head_of}/head && "
                f"python3 -c \"import json,sys; p=sys.argv[1]; d=json.load(open(p)); d['headRefOid']=sys.argv[2]; json.dump(d, open(p, 'w'))\" "
                f'"{self.fix.as_posix()}/view_{move_head_of}.json" "$(git rev-parse HEAD)" && git checkout -q main\n'
            )
        s.write_text(
            "#!/usr/bin/env bash\n"
            f'echo run >> "{self.fix.as_posix()}/premerge.count"\n'
            f'n=$(wc -l < "{self.fix.as_posix()}/premerge.count")\n'
            f'git rev-parse --abbrev-ref HEAD >> "{self.fix.as_posix()}/premerge.branch"\n'
            + extra
            + ('echo "fence failed: boom" >&2\n' if code != "0" else "")
            + f"exit {code}\n",
            encoding="utf-8",
            newline="\n",
        )

    def bot_src(self) -> Path:
        """A checkout of the temp origin that holds a copy of merge_bot.sh.

        CIV-31c: revert_tested reads the tip of main with `git -C "$ROOT"
        ls-remote origin`. The bot's own checkout is $ROOT, so a test of it runs
        this copy. The real checkout would ask GitHub.
        CIV-31d: the copy holds the one reader of the mode too, as the bot's
        real checkout does.
        """
        src = self.tmp / "botsrc"
        if not src.exists():
            subprocess.run(
                ["git", "clone", "-q", str(self.origin), str(src)], check=True, capture_output=True
            )
            copy = src / "scripts" / "home_server" / "merge_bot.sh"
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(SCRIPT, copy)
            shutil.copy(MODE_READER, copy.parent / MODE_READER.name)
            # Task 3415: the bot runs the release freeze of its own checkout.
            shutil.copy(FREEZE, src / "scripts" / FREEZE.name)
        return src / "scripts" / "home_server" / "merge_bot.sh"

    def run(self, home=None, script=None, **extra):
        env = {
            **os.environ,
            "PATH": f"{self.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}",
            "FIX": str(self.fix.as_posix()),
            "MERGE_QUEUE": str((self.tmp / "queue.tsv").as_posix()),
            "MERGE_LOG": str((self.tmp / "queue.log").as_posix()),
            "MERGE_BOT_STATE": str((self.tmp / "state").as_posix()),
            "MERGE_BOT_WORKDIR": str((self.tmp / "work").as_posix()),
            "PREMERGE_CMD": f"bash {(self.fix / 'premerge.sh').as_posix()}",
            # CIV-28c: a BACK comment is one more gh call. A test that is not about
            # the comment turns it off, so a pass of many PRs stays fast. None
            # removes the variable, and the script default (on) applies.
            "MERGE_BOT_BACK_COMMENT": "0",
            # Task 3415: the bot runs the REAL scripts/release_freeze.sh. 10:00 UTC is
            # outside every window, so a case does not depend on the hour that it runs.
            "PREMERGE_NOW": str(OUTSIDE_FREEZE),
            **extra,
        }
        env = {k: v for k, v in env.items() if v is not None}
        if home is not None:
            env["HOME"] = home.as_posix()
            env.pop("MERGE_QUEUE")
            env.pop("MERGE_LOG")
        r = subprocess.run(
            [BASH, str(script or SCRIPT)], env=env, capture_output=True, text=True, encoding="utf-8"
        )
        assert r.returncode == 0, r.stderr
        return r

    @property
    def log(self):
        p = self.tmp / "queue.log"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    @property
    def calls(self):
        return (self.fix / "calls").read_text(encoding="utf-8")

    def comments(self, n):
        """The PR comments that the bot posted on PR n, oldest first."""
        p = self.fix / f"comments_{n}"
        text = p.read_text(encoding="utf-8") if p.exists() else ""
        return [c.strip("\n") for c in text.split("\n=====\n") if c.strip()]

    @property
    def merges(self):
        return [c for c in self.calls.splitlines() if c.startswith("pr merge")]

    @property
    def premerge_runs(self):
        p = self.fix / "premerge.count"
        return len(p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_a_pending_required_check_waits(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Unit tests": "pending"})
    env.run()
    assert env.log == "" and "pr merge" not in env.calls and env.premerge_runs == 0


def test_a_missing_required_check_is_not_ready(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED if n != "Unit tests"})
    env.run()
    assert env.log == "" and "pr merge" not in env.calls


def test_a_red_required_check_goes_back(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail", "Secret scan": "fail"})
    env.run()
    assert env.log == "BACK 5 red: Lint, Secret scan\n" and "pr merge" not in env.calls


def test_a_cancelled_check_reruns_once_then_waits(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Unit tests": "cancel"})
    env.run()
    env.run()
    assert env.log == "" and "pr merge" not in env.calls
    reruns = [c for c in env.calls.splitlines() if c.startswith("run rerun")]
    assert len(reruns) == 1 and reruns[0] == "run rerun 701 --failed"


def test_a_green_clean_pr_merges_once_at_its_pinned_head(env):
    sha = env.pr(
        5, checks={n: "skipping" if n == "Backup/restore rehearsal" else "pass" for n in REQUIRED}
    )
    env.run()
    assert env.merges == [f"pr merge 5 --squash --match-head-commit {sha}"]
    assert env.log == "DONE 5 abc123\n" and env.premerge_runs == 1


def test_the_browser_suite_never_blocks(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Browser suite": "fail"})
    env.run()
    assert env.log == "DONE 5 abc123\n"


def test_a_draft_is_made_ready_before_the_merge(env):
    env.pr(5, draft=True)
    env.run()
    lines = env.calls.splitlines()
    merge = next(i for i, c in enumerate(lines) if c.startswith("pr merge 5"))
    assert "pr ready 5" in lines and lines.index("pr ready 5") < merge


def test_a_conflict_goes_back_and_names_the_file(env):
    env.pr(5, path="notes.md", text="mine\n")
    git(env.seed, "checkout", "-q", "main")
    env.commit("notes.md", "theirs\n", "main edit")
    git(env.seed, "push", "-q", "origin", "main")
    env.run()
    assert env.log.startswith("BACK 5 conflict: ") and "notes.md" in env.log
    assert "pr merge" not in env.calls and env.premerge_runs == 0


def test_a_behind_branch_with_a_clean_trial_merge_merges(env):
    env.pr(5)
    env.commit("other.txt", "y\n", "main moved")
    git(env.seed, "push", "-q", "origin", "main")
    env.run()
    assert env.log == "DONE 5 abc123\n"


def test_a_premerge_failure_goes_back_with_its_output(env):
    env.pr(5)
    env.premerge("1")
    env.run()
    assert env.log.startswith("BACK 5 premerge: ") and "boom" in env.log
    assert "pr merge" not in env.calls and env.log.count("\n") == 1


def test_a_release_freeze_is_a_wait_and_never_a_back(env):
    """premerge.sh exits 75 inside a freeze window (task 3415). A wait, not a BACK to the lane."""
    env.pr(5)
    env.premerge("75")
    env.run()
    assert "BACK" not in env.log, env.log
    assert "pr merge" not in env.calls


def test_the_bot_freezes_a_pr_whose_premerge_has_no_freeze_step(env):
    """Review of PR 2488 (P1): the gate runs the premerge.sh of the PR HEAD. A PR cut
    before task 3415 has no step 00, so the bot runs the freeze of its own checkout."""
    env.pr(5, path="scripts/premerge.sh", text="#!/usr/bin/env bash\nexit 0\n")
    r = env.run(PREMERGE_CMD="bash scripts/premerge.sh", PREMERGE_NOW=str(IN_FREEZE),
                PREMERGE_RUNS_CMD="true")
    assert env.log == "", env.log  # no BACK, no DONE: the next pass tries again
    assert "pr merge" not in env.calls
    assert "release freeze" in r.stderr
    # The next pass, outside the window, merges it.
    env.run(PREMERGE_CMD="bash scripts/premerge.sh")
    assert env.log == "DONE 5 abc123\n", env.log


def test_the_bot_checks_the_freeze_again_right_before_the_merge(env):
    """The gate can pass on one side of a window and the merge come on the other.
    The first gh answer lists the nightly run, and the second lists none."""
    env.pr(5)
    count = (env.fix / "runs.count").as_posix()
    runs = (f'n=$(cat "{count}" 2>/dev/null || echo 0); echo $((n + 1)) > "{count}"; '
            f'if [ "$n" = 0 ]; then printf "2026-11-16T21:20:00Z\\tdeploy (nightly)\\n"; fi')
    r = env.run(PREMERGE_NOW=str(IN_FREEZE + 3300), PREMERGE_RUNS_CMD=runs)  # 21:25 UTC
    assert env.premerge_runs == 1
    assert env.log == "", env.log
    assert "pr merge" not in env.calls
    assert "release freeze" in r.stderr


def test_main_moving_during_premerge_runs_premerge_again(env):
    env.pr(5)
    env.premerge("0", move_main_once=True)
    env.run()
    assert env.premerge_runs == 2 and env.log == "DONE 5 abc123\n"


def test_an_already_merged_pr_is_done_and_a_closed_pr_goes_back(env):
    env.pr(5, state="MERGED")
    env.view(5, mergeCommit={"oid": "deadbeef"})
    env.pr(6, state="CLOSED")
    env.run()
    assert env.log == "DONE 5 deadbeef\nBACK 6 closed\n" and "pr merge" not in env.calls


def test_dry_run_calls_no_write_command_and_logs_nothing(env):
    env.pr(5)
    env.pr(6, checks={n: "pass" for n in REQUIRED} | {"Unit tests": "cancel"}, draft=True)
    r = env.run(MERGE_BOT_DRY_RUN="1")
    for bad in ("pr merge", "pr ready", "run rerun", "pr comment"):
        assert bad not in env.calls
    assert env.log == "" and "DRY RUN" in r.stderr


def test_a_pr_in_the_log_is_skipped(env):
    env.pr(5)
    (env.tmp / "queue.log").write_text("BACK 5 red: Lint\n", encoding="utf-8")
    env.run()
    assert env.calls == "" and env.log == "BACK 5 red: Lint\n"


def test_no_call_ever_uses_admin_or_auto(env):
    env.pr(5)
    env.pr(6, checks={n: "pass" for n in REQUIRED} | {"Unit tests": "cancel"})
    env.pr(7, draft=True)
    env.run()
    assert "--admin" not in env.calls and "--auto" not in env.calls and "deploy" not in env.calls


def test_a_gh_error_that_hid_a_merge_still_logs_done(env):
    # The merge landed (state MERGED on re-read) even though gh exited 1.
    env.pr(5)
    env.run(FAKE_MERGE_FAIL="1")
    assert env.log == "DONE 5 abc123\n"


def test_a_second_hand_over_after_a_back_is_handled_again(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"})
    env.run()
    assert env.log == "BACK 5 red: Lint\n"
    env.checks(5)
    env.queue(5, note="again")
    env.run()
    assert env.log == "BACK 5 red: Lint\nDONE 5 abc123\n"


def test_a_back_with_no_new_hand_over_is_skipped(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"})
    env.run()
    env.checks(5)
    env.run()
    assert env.log == "BACK 5 red: Lint\n" and "pr merge" not in env.calls


def test_a_stray_hand_over_after_done_is_skipped(env):
    env.pr(5)
    env.run()
    assert env.log == "DONE 5 abc123\n"
    env.queue(5, note="again")
    env.run()
    assert env.log == "DONE 5 abc123\n" and len(env.merges) == 1


# ── Repair round 1 (PR 2183 review) ─────────────────────────────────────────


def test_p0_1_a_head_that_moved_after_the_hand_over_goes_back(env):
    env.pr(5)
    env.push_pr(5)
    env.run()
    assert env.log == "BACK 5 head moved after the hand-over: hand over again\n"
    assert env.merges == [] and env.premerge_runs == 0


def test_p0_1_a_head_that_moves_during_premerge_is_not_merged(env):
    sha = env.pr(5)
    env.premerge("0", move_head_of=5)
    env.run()
    # The merge call pins the SHA that was gated, so GitHub refuses the newer head.
    assert env.merges == [f"pr merge 5 --squash --match-head-commit {sha}"]
    assert env.log.startswith("BACK 5 merge failed: ") and "Head branch was modified" in env.log


def test_p0_1_the_gate_checks_out_the_pinned_sha(env):
    sha = env.pr(5)
    env.run()
    assert git(env.tmp / "work", "rev-parse", "refs/heads/merge-bot/pr-5") == sha


def test_p0_2_the_old_queue_is_never_read(env, tmp_path):
    home = tmp_path / "home"
    (home / "lanes").mkdir(parents=True)
    old = home / "lanes" / "merge-queue.tsv"
    env.pr(5, queue=False)
    old.write_text(
        f"5\t99\t/x\tlane-x\tnote\nHOLD 6 owner said wait\n5\t99\t/x\tlane-x\t{env.heads[5]}\tLOW\tn\n",
        encoding="utf-8",
    )
    before = old.read_text(encoding="utf-8")
    env.run(home=home)
    assert env.calls == "" and env.merges == []
    assert old.read_text(encoding="utf-8") == before
    assert not (home / "lanes" / "merge-queue.log").exists()
    assert not (home / "lanes" / "merge-bot.log").exists()


def test_p0_2_the_new_queue_and_log_are_the_defaults(env, tmp_path):
    home = tmp_path / "home"
    (home / "lanes").mkdir(parents=True)
    env.pr(5, queue=False)
    env.queue(5, path=home / "lanes" / "merge-bot-queue.tsv")
    env.run(home=home)
    assert (home / "lanes" / "merge-bot.log").read_text(encoding="utf-8") == "DONE 5 abc123\n"
    assert not (home / "lanes" / "merge-queue.log").exists()


def test_p0_2_an_old_format_line_in_the_new_queue_is_skipped(env):
    env.pr(5, queue=False)
    (env.tmp / "queue.tsv").write_text("5\t99\t/x\tlane-x\tnote\n", encoding="utf-8")
    r = env.run()
    assert env.calls == "" and env.log == "" and "bad queue line" in r.stderr


def test_p1_1_the_real_premerge_gates_a_branch_one_commit_behind(env):
    env.pr(5)
    env.commit("other.txt", "y\n", "main moved")
    git(env.seed, "push", "-q", "origin", "main")
    # The REAL premerge.sh reads the clock for the release freeze (task 3415). 10:00 UTC is
    # outside every window, so this case does not depend on the hour that it runs.
    env.run(PREMERGE_CMD=f"bash {PREMERGE.as_posix()}", PREMERGE_NOW=str(OUTSIDE_FREEZE))
    assert "detached" not in env.log
    assert env.log == "DONE 5 abc123\n"


def test_p1_1_premerge_runs_on_a_bot_branch(env):
    env.pr(5)
    env.run()
    assert (env.fix / "premerge.branch").read_text(encoding="utf-8").split() == ["merge-bot/pr-5"]


def test_p1_2_the_bot_never_merges_a_high_tier_pr(env):
    env.pr(5, tier="HIGH")
    env.run()
    assert env.log == "BACK 5 HIGH tier: lane-merge or a person merges it\n"
    assert env.merges == [] and env.premerge_runs == 0


def test_p1_2_a_body_with_no_verify_pass_line_goes_back(env):
    env.pr(5, body="Visual review: no UI change\nVERIFY: FAIL\n  VERIFY: PASS indented\n")
    env.run()
    assert env.log == "BACK 5 no VERIFY: PASS line in the PR body\n" and env.merges == []


def test_p1_3_the_newest_row_of_a_check_wins(env):
    rows = [(n, "pass", "2026-11-13T10:00:00Z") for n in REQUIRED if n != "Lint"]
    env.pr(
        5,
        checks=[
            *rows,
            ("Lint", "fail", "2026-11-13T09:00:00Z"),
            ("Lint", "pass", "2026-11-13T11:00:00Z"),
        ],
    )
    env.pr(
        6,
        checks=[
            *rows,
            ("Lint", "pass", "2026-11-13T09:00:00Z"),
            ("Lint", "fail", "2026-11-13T11:00:00Z"),
        ],
    )
    env.run()
    assert env.log == "DONE 5 abc123\nBACK 6 red: Lint\n"


def test_p1_3_a_queued_rerun_counts_as_newest(env):
    rows = [(n, "pass", "2026-11-13T10:00:00Z") for n in REQUIRED if n != "Lint"]
    env.pr(
        5,
        checks=[
            *rows,
            ("Lint", "fail", "2026-11-13T09:00:00Z"),
            ("Lint", "pending", "0001-01-01T00:00:00Z"),
        ],
    )
    env.run()
    assert env.log == "" and env.merges == []


def test_p2a_a_gh_network_error_is_a_skip(env):
    env.pr(5)
    env.run(FAKE_GH_DOWN="1")
    assert env.log == "" and env.merges == []


def test_p2a_a_failed_fetch_is_a_skip(env):
    env.pr(5)
    shutil.move(str(env.origin), str(env.tmp / "gone.git"))
    env.run()
    assert env.log == "" and env.merges == []


def test_p2a_a_failed_view_after_the_merge_is_a_skip_then_done(env):
    env.pr(5)
    env.run(FAKE_VIEW_DOWN_AFTER_MERGE="1")
    assert env.log == "" and len(env.merges) == 1
    env.run()
    assert env.log == "DONE 5 abc123\n" and len(env.merges) == 1


def test_p2b_the_gate_cleans_the_bot_workdir_first(env):
    env.pr(5)
    work = env.tmp / "work"
    (work / "notes.md").write_text("dirty\n", encoding="utf-8")
    (work / "stray.txt").write_text("left over\n", encoding="utf-8")
    env.run()
    assert env.log == "DONE 5 abc123\n" and not (work / "stray.txt").exists()


def test_p2b_the_bot_refuses_to_clean_its_own_checkout(env):
    # A copy of the script inside the temp workdir, so ROOT == WORKDIR. A broken
    # guard then resets only the temp repo, never this checkout.
    env.pr(5)
    work = env.tmp / "work"
    copy = work / "scripts" / "home_server" / "merge_bot.sh"
    copy.parent.mkdir(parents=True)
    shutil.copy(SCRIPT, copy)
    # Task 3415: the bot runs the release freeze of its own checkout before the gate.
    shutil.copy(FREEZE, work / "scripts" / FREEZE.name)
    keep = work / "keep.txt"
    keep.write_text("mine\n", encoding="utf-8")
    env_ = {
        **os.environ,
        "PREMERGE_NOW": str(OUTSIDE_FREEZE),
        "PATH": f"{env.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "FIX": env.fix.as_posix(),
        "MERGE_QUEUE": (env.tmp / "queue.tsv").as_posix(),
        "MERGE_LOG": (env.tmp / "queue.log").as_posix(),
        "MERGE_BOT_STATE": (env.tmp / "state").as_posix(),
        "MERGE_BOT_WORKDIR": work.as_posix(),
        "PREMERGE_CMD": f"bash {(env.fix / 'premerge.sh').as_posix()}",
    }
    r = subprocess.run(
        [BASH, str(copy)], env=env_, capture_output=True, text=True, encoding="utf-8"
    )
    assert r.returncode == 0, r.stderr
    assert "the workdir is the bot's own checkout" in r.stderr
    assert keep.exists() and env.log == "" and env.merges == []


def test_p2c_premerge_does_not_inherit_the_lock_fd(env):
    # The probe proves it only where flock exists (the box). The source line holds everywhere.
    assert '"$PREMERGE_CMD" 9>&-' in SCRIPT.read_text(encoding="utf-8")
    env.pr(5)
    probe = env.fix / "premerge.sh"
    probe.write_text(
        "#!/usr/bin/env bash\n"
        f'if {{ true >&9; }} 2>/dev/null; then echo open > "{env.fix.as_posix()}/fd9"; fi\nexit 0\n',
        encoding="utf-8",
        newline="\n",
    )
    env.run()
    assert not (env.fix / "fd9").exists() and env.log == "DONE 5 abc123\n"


def test_p2d_a_stale_mkdir_lock_is_cleared(env):
    env.pr(5)
    lock = env.tmp / "state" / "lock.d"
    lock.mkdir(parents=True)
    old = 1_700_000_000
    os.utime(lock, (old, old))
    r = env.run(MERGE_BOT_LOCK="mkdir")
    assert "cleared a stale lock" in r.stderr and env.log == "DONE 5 abc123\n"


def test_p2d_a_fresh_mkdir_lock_stops_the_pass(env):
    env.pr(5)
    (env.tmp / "state" / "lock.d").mkdir(parents=True)
    r = env.run(MERGE_BOT_LOCK="mkdir")
    assert "another pass runs" in r.stderr and env.calls == ""


def test_civ28b_the_diff_sets_a_tier_floor(env):
    """A lane that queues a migration as STANDARD is wrong: the diff is HIGH."""
    env.pr(5, path="infra/postgres/999_x.sql", tier="STANDARD")
    env.pr(6, path="apps/services/gateway/gateway/routes/billing.py", tier="LOW")
    env.pr(7, path="deploy/run.sh", tier="STANDARD")
    env.pr(8, path="ok/feature.txt", tier="STANDARD")
    env.run()
    lines = env.log.splitlines()
    assert len(lines) == 4
    for line, n in zip(lines[:3], (5, 6, 7), strict=True):
        assert line.startswith(f"BACK {n} tier floor HIGH, queued as ")
    assert lines[3] == "DONE 8 abc123"
    assert len(env.merges) == 1 and env.premerge_runs == 1


def test_civ28b_base_branch_was_modified_retries_then_merges(env):
    sha = env.pr(5)
    (env.fix / "base_modified").write_text("2", encoding="utf-8")
    env.run(MERGE_BASE_RETRY_WAIT="0")
    assert env.log == "DONE 5 abc123\n"
    assert env.merges == [f"pr merge 5 --squash --match-head-commit {sha}"] * 3


def test_civ28b_base_branch_modified_every_time_is_a_skip_not_a_back(env):
    env.pr(5)
    (env.fix / "base_modified").write_text("99", encoding="utf-8")
    env.run(MERGE_BASE_RETRY_WAIT="0")
    assert env.log == ""
    (env.fix / "base_modified").write_text("0", encoding="utf-8")
    env.run(MERGE_BASE_RETRY_WAIT="0")
    assert env.log == "DONE 5 abc123\n"


def test_civ28b_a_run_cancelled_a_second_time_goes_back(env):
    rows = [(n, "pass", "2026-11-13T10:00:00Z") for n in REQUIRED if n != "Unit tests"]
    env.pr(5, checks=[*rows, ("Unit tests", "cancel", "2026-11-13T10:00:00Z")])
    env.run()
    env.run()
    assert env.log == ""  # the same attempt: the rerun has not started
    env.checks(5, [*rows, ("Unit tests", "cancel", "2026-11-13T10:30:00Z")])
    env.run()
    assert env.log == "BACK 5 cancelled twice: run 706\n"
    assert len([c for c in env.calls.splitlines() if c.startswith("run rerun")]) == 1


def test_civ28b_the_floor_covers_the_auth_package_billing_routes_and_the_migration_runner(env):
    env.pr(5, path="packages/acb_auth/acb_auth/roles.py")
    env.pr(6, path="workbench/control_plane/src/app/api/billing/checkout/route.ts")
    env.pr(7, path="scripts/apply_migrations.sh")
    env.pr(8, path="workbench/control_plane/src/app/api/auth/session/route.ts")
    env.pr(9, path="packages/acb_memory/acb_memory/tenant_guard.py")
    env.pr(10, path="workbench/operator_console/src/app/api/operator/credits/route.ts")
    env.pr(11, path="packages/acb_skills/acb_skills/tenant_file_store.py")
    env.pr(12, path="workbench/operator_console/src/lib/tenantDoor.ts")
    env.run()
    lines = env.log.splitlines()
    assert len(lines) == 8
    for line, n in zip(lines, (5, 6, 7, 8, 9, 10, 11, 12), strict=True):
        assert line.startswith(f"BACK {n} tier floor HIGH, queued as ")
    assert env.merges == [] and env.premerge_runs == 0


#: CIV-31b: the scoping files that the tier floor must call HIGH. The fix round
#: of PR 2276 added the member, role, group, identity, money and sharing files.
SCOPING_HIGH = [
    "apps/services/gateway/gateway/studio/batch_store.py",
    "packages/acb_skills/acb_skills/permission_policy.py",
    "apps/services/gateway/gateway/routes/apps/grants.py",
    "apps/services/gateway/gateway/kb_access/resolve.py",
    "packages/acb_common/acb_common/studio_access.py",
    "apps/x/visibility.py",
    "apps/services/gateway/gateway/routes/admin/_common.py",
    "apps/services/gateway/gateway/routes/admin/members.py",
    "apps/services/gateway/gateway/routes/admin/roles.py",
    "apps/services/gateway/gateway/routes/admin/groups.py",
    "apps/services/customer_console/customer_console/operator_roles.py",
    "apps/services/customer_console/customer_console/operator_sessions.py",
    "apps/services/customer_console/customer_console/operator_signin.py",
    "apps/services/gateway/gateway/routes/signin.py",
    "apps/services/gateway/gateway/routes/signup.py",
    "apps/services/gateway/gateway/routes/oauth.py",
    "apps/services/gateway/gateway/routes/seats.py",
    "apps/services/customer_console/customer_console/seats.py",
    "packages/acb_common/acb_common/org_settings.py",
    "workbench/control_plane/src/app/api/admin/members/invite/route.ts",
    "apps/services/gateway/gateway/routes/notes/share.py",
    "apps/services/gateway/gateway/connections/shared_token.py",
    "apps/services/gateway/gateway/package_host/sharing.py",
    "apps/services/gateway/gateway/routes/projects/report_scope.py",
    # Fix round 2: the customer-console member, money, identity and key files,
    # and the OAuth token endpoint and bearer check of the agent edge.
    "apps/services/customer_console/customer_console/store.py",
    "apps/services/customer_console/customer_console/payments.py",
    "apps/services/customer_console/customer_console/keys.py",
    "apps/services/customer_console/customer_console/apps.py",
    "apps/services/customer_console/customer_console/main.py",
    "apps/services/customer_console/customer_console/operators.py",
    "apps/services/customer_console/customer_console/deployment_keys.py",
    "apps/services/customer_console/customer_console/provider_keys.py",
    "apps/services/agent_edge/agent_edge/token_endpoint.py",
    "apps/services/agent_edge/agent_edge/bearer.py",
    # CIV-31c (P2): four authorization files. lifecycle.py (capabilities_of),
    # mcp.py (the read-only narrowing, insufficient_scope), app.py (EdgeGate),
    # and gateway.ts, the identity door of the BFF.
    "apps/services/customer_console/customer_console/lifecycle.py",
    "apps/services/agent_edge/agent_edge/mcp.py",
    "apps/services/agent_edge/agent_edge/app.py",
    "workbench/control_plane/src/lib/gateway.ts",
]
#: Near misses that stay STANDARD: an ordinary store, a UI helper, a signing file.
SCOPING_LOW = [
    "apps/services/gateway/gateway/studio/views_store.py",
    "workbench/control_plane/src/lib/access.ts",
    "apps/services/gateway/gateway/routes/email/transport/signing.py",
    "apps/services/agent_edge/agent_edge/tools.py",
]


#: CIV-31c fix round 1: one run of all 42 paths took 692 s on the PC, over the
#: 600 s limit of a test. Each chunk is its own test, with its own run.
SCOPING_CHUNKS = 4
SCOPING_ALL = [(p, True) for p in SCOPING_HIGH] + [(p, False) for p in SCOPING_LOW]


@pytest.mark.parametrize("chunk", range(SCOPING_CHUNKS))
def test_civ31b_the_floor_covers_the_scoping_files(env, chunk):
    """CIV-31b: the tenancy, RLS, grant, visibility, member, role, group, identity,
    money and sharing files are HIGH. An ordinary store, a UI access helper and a
    signing file are not."""
    part = SCOPING_ALL[chunk::SCOPING_CHUNKS]
    numbers = list(range(5, 5 + len(part)))
    for n, (path, _) in zip(numbers, part, strict=True):
        env.pr(n, path=path)
    env.run()
    lines = env.log.splitlines()
    assert len(lines) == len(numbers)
    for line, n, (path, high) in zip(lines, numbers, part, strict=True):
        if high:
            assert line.startswith(f"BACK {n} tier floor HIGH, queued as "), (path, line)
        else:
            assert line == f"DONE {n} abc123", (path, line)


def test_civ31c_the_scoping_chunks_cover_every_path():
    covered = [p for k in range(SCOPING_CHUNKS) for p in SCOPING_ALL[k::SCOPING_CHUNKS]]
    assert sorted(covered) == sorted(SCOPING_ALL)


def test_civ31b_an_auto_revert_pr_merges_only_after_the_pass_tested_main(env):
    """CIV-31b (P2): a fix can land while a revert PR waits. The bot merges an
    auto-revert PR only when open/<pr>.json holds the tip of main now. Another
    tip waits for the next auto-revert pass, and so does a state file that does
    not parse. No state file goes BACK. A held PR stops before the gate, so it
    runs no trial merge and no premerge (fix round 2, point 5)."""
    state = env.tmp / "auto-revert"
    (state / "open").mkdir(parents=True)
    tip = git(env.seed, "rev-parse", "main")
    for n, short in ((5, "a"), (6, "b"), (7, "c"), (9, "d")):
        env.pr(n, path=f"revert_{n}.txt")
        env.view(n, headRefName=f"auto-revert/{short * 12}")
    wjson(state / "open" / "5.json", {"culprit": "a" * 40, "ids": ["t"], "tip": tip})
    wjson(state / "open" / "6.json", {"culprit": "b" * 40, "ids": ["t"], "tip": "0" * 40})
    (state / "open" / "9.json").write_text('{"culprit": "dd', encoding="utf-8")
    bot = env.bot_src()
    r = env.run(script=bot, AUTO_REVERT_STATE=state.as_posix())
    lines = env.log.splitlines()
    assert lines[0] == "DONE 5 abc123"
    assert lines[1].startswith("BACK 7 auto-revert PR with no state file")
    assert len(lines) == 2 and len(env.merges) == 1
    assert "PR 9: auto-revert PR: the state file" in r.stderr and "does not parse" in r.stderr
    # Only PR 5 reached the gate: PR 6, 7 and 9 stopped before it.
    assert env.premerge_runs == 1
    # The next auto-revert pass tests the tip, and then PR 6 merges.
    wjson(state / "open" / "6.json", {"culprit": "b" * 40, "ids": ["t"], "tip": tip})
    env.run(script=bot, AUTO_REVERT_STATE=state.as_posix())
    assert env.log.splitlines()[2:] == ["DONE 6 abc123"]
    # A PR of a lane is not an auto-revert PR, so the state does not hold it.
    env.pr(8)
    env.run(script=bot, AUTO_REVERT_STATE=state.as_posix())
    assert env.log.splitlines()[-1] == "DONE 8 abc123"


def test_civ31c_revert_tested_reads_main_with_no_workdir(env):
    """CIV-31c: revert_tested reads the tip with `git -C "$ROOT" ls-remote origin`.
    A held auto-revert PR makes no workdir, runs no git fetch and no gate. The
    tip is the tip of the origin of the bot's checkout, not of the workdir."""
    text = SCRIPT.read_text(encoding="utf-8")
    body = text[text.index("revert_tested() {") : text.index("# A gh error that a later pass")]
    assert 'git -C "$ROOT" ls-remote origin refs/heads/main' in body
    assert "ensure_workdir" not in body and "$WORKDIR" not in body
    state = env.tmp / "auto-revert"
    (state / "open").mkdir(parents=True)
    env.pr(5, path="revert_5.txt")
    env.view(5, headRefName="auto-revert/" + "a" * 12)
    wjson(state / "open" / "5.json", {"culprit": "a" * 40, "ids": ["t"], "tip": "0" * 40})
    nowork = env.tmp / "no-workdir"
    r = env.run(
        script=env.bot_src(),
        AUTO_REVERT_STATE=state.as_posix(),
        MERGE_BOT_WORKDIR=nowork.as_posix(),
    )
    tip = git(env.seed, "rev-parse", "main")
    assert f"has not tested main at {tip[:9]}" in r.stderr
    assert not nowork.exists() and env.log == "" and env.premerge_runs == 0


@pytest.mark.parametrize("mode", ["dry", "off", None], ids=["dry", "off", "no-unit"])
def test_civ31c_the_bot_holds_an_auto_revert_pr_while_the_mode_is_not_on(env, mode):
    """CIV-31c fix round 1 (P2-B): only mode on opens the culprit's task again after
    the merge. So while AUTO_REVERT_MODE of the auto-revert unit is not on, or
    systemctl cannot read it, the bot holds an auto-revert PR. It writes one HOLD
    line, not one per pass, and it merges the PR once the mode is on. A PR of a
    lane does not wait for the mode."""
    state = env.tmp / "auto-revert"
    (state / "open").mkdir(parents=True)
    tip = git(env.seed, "rev-parse", "main")
    env.pr(5, path="revert_5.txt")
    env.view(5, headRefName="auto-revert/" + "a" * 12)
    wjson(state / "open" / "5.json", {"culprit": "a" * 40, "ids": ["t"], "tip": tip})
    env.pr(6)
    if mode is None:
        (env.fix / "auto_revert_mode").unlink()
    else:
        (env.fix / "auto_revert_mode").write_text(mode + "\n", encoding="utf-8")
    bot = env.bot_src()
    for _ in range(2):
        r = env.run(script=bot, AUTO_REVERT_STATE=state.as_posix())
    lines = env.log.splitlines()
    want = mode or "unknown"
    assert lines[0].startswith(f"HOLD 5 the auto-revert mode is '{want}', not on"), lines
    assert lines[1:] == ["DONE 6 abc123"]
    assert f"PR 5: auto-revert PR: the auto-revert mode is '{want}', not on" in r.stderr
    assert env.merges == [f"pr merge 6 --squash --match-head-commit {env.heads[6]}"]
    calls = (env.fix / "systemctl_calls").read_text(encoding="utf-8").splitlines()
    assert calls[0] == "--user show -p Environment --value metorite-auto-revert.service"
    # The mode is on again: the PR merges.
    (env.fix / "auto_revert_mode").write_text("on\n", encoding="utf-8")
    env.run(script=bot, AUTO_REVERT_STATE=state.as_posix())
    assert env.log.splitlines()[2:] == ["DONE 5 abc123"]


def test_civ31d_the_bot_reads_the_mode_with_the_one_reader(env):
    """CIV-31d (H1): the bot, the auto-revert pass and lane-merge step g run the
    one reader auto_revert_mode.sh. The bot has no systemctl call of its own, so
    it cannot read the mode another way than the pass. An AUTO_REVERT_MODE in
    the bot's env counts for nothing: the unit says dry, so the bot holds."""
    text = SCRIPT.read_text(encoding="utf-8")
    code = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    assert not any("systemctl" in ln for ln in code)
    assert 'bash "$ROOT/scripts/home_server/auto_revert_mode.sh" 9>&-' in text
    state = env.tmp / "auto-revert"
    (state / "open").mkdir(parents=True)
    tip = git(env.seed, "rev-parse", "main")
    env.pr(5, path="revert_5.txt")
    env.view(5, headRefName="auto-revert/" + "a" * 12)
    wjson(state / "open" / "5.json", {"culprit": "a" * 40, "ids": ["t"], "tip": tip})
    (env.fix / "auto_revert_mode").write_text("dry\n", encoding="utf-8")
    env.run(script=env.bot_src(), AUTO_REVERT_STATE=state.as_posix(), AUTO_REVERT_MODE="on")
    assert env.log.startswith("HOLD 5 the auto-revert mode is 'dry', not on")
    assert env.merges == []


def test_civ31b_an_auto_revert_pr_gets_no_retry_when_main_moves(env):
    """CIV-31b (P2): "Base branch was modified" means that main moved, and the
    auto-revert pass has not tested the new tip. The bot does not try again in
    the same pass. The PR waits, and the next pass checks the tip again."""
    state = env.tmp / "auto-revert"
    (state / "open").mkdir(parents=True)
    tip = git(env.seed, "rev-parse", "main")
    sha = env.pr(5)
    env.view(5, headRefName="auto-revert/" + "a" * 12)
    wjson(state / "open" / "5.json", {"culprit": "a" * 40, "ids": ["t"], "tip": tip})
    (env.fix / "base_modified").write_text("1", encoding="utf-8")
    bot = env.bot_src()
    env.run(script=bot, AUTO_REVERT_STATE=state.as_posix(), MERGE_BASE_RETRY_WAIT="0")
    assert env.merges == [f"pr merge 5 --squash --match-head-commit {sha}"]
    assert env.log == ""
    env.run(script=bot, AUTO_REVERT_STATE=state.as_posix(), MERGE_BASE_RETRY_WAIT="0")
    assert len(env.merges) == 2 and env.log == "DONE 5 abc123\n"


def test_civ28b_a_rename_out_of_a_high_path_is_seen(env):
    env.commit("infra/postgres/998_old.sql", "select 1;\n", "a migration")
    git(env.seed, "push", "-q", "origin", "main")
    git(env.seed, "checkout", "-q", "-B", "pr5", "main")
    (env.seed / "ok").mkdir()
    git(env.seed, "mv", "infra/postgres/998_old.sql", "ok/moved.sql")
    git(env.seed, "commit", "-qm", "rename out")
    git(env.seed, "push", "-q", "origin", "pr5:refs/pull/5/head")
    sha = git(env.seed, "rev-parse", "HEAD")
    git(env.seed, "checkout", "-q", "main")
    env.heads[5] = sha
    env.view(
        5,
        state="OPEN",
        isDraft=False,
        mergeCommit=None,
        headRefOid=sha,
        body=VERIFY,
        headRefName="pr5",
        isCrossRepository=False,
        baseRefName="main",
    )
    env.checks(5, None)
    env.queue(5, sha=sha)
    env.run()
    assert env.log.startswith(
        "BACK 5 tier floor HIGH, queued as STANDARD: infra/postgres/998_old.sql"
    )
    assert env.merges == []


def test_civ28b_a_failed_diff_fails_closed(env, tmp_path):
    env.pr(5)
    shim = tmp_path / "gitshim"
    shim.mkdir()
    real = shutil.which("git", path=os.environ["PATH"])
    (shim / "git").write_text(
        f'#!/usr/bin/env bash\n[ "$1" = diff ] && exit 128\nexec "{Path(real).as_posix()}" "$@"\n',
        encoding="utf-8",
        newline="\n",
    )
    (shim / "git").chmod(0o755)
    env.run(PATH=f"{shim.as_posix()}{os.pathsep}{env.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}")
    assert env.log == "BACK 5 tier floor unknown: git diff failed\n"
    assert env.merges == [] and env.premerge_runs == 0


# ── CIV-34a: the conflict rules ──────────────────────────────────────────────

TABLE_BASE = (
    "| Slice | Task |\n|---|---|\n| CIV-27 | a |\n| CIV-28 | b |\n| CIV-29 | c |\n| CIV-30 | d |\n"
)
TEST_BASE = "import os\n\n\ndef test_a():\n    assert os.sep\n"
ROW28 = TABLE_BASE.replace("| CIV-28 | b |", "| CIV-28 | b built |")
ROW29 = TABLE_BASE.replace("| CIV-29 | c |", "| CIV-29 | c built |")


def _ruff_exe():
    exe = Path(sys.executable)
    for cand in (exe.with_name("ruff.exe"), exe.with_name("ruff")):
        if cand.exists():
            return cand.as_posix()
    return shutil.which("ruff") or ""


def _push_main(env, path, text, msg):
    git(env.seed, "checkout", "-q", "main")
    env.commit(path, text, msg)
    git(env.seed, "push", "-q", "origin", "main")


def conflict_pr(env, n, path, base, mine, theirs, **kw):
    """A PR and a main that both edit `path` after one base commit."""
    _push_main(env, path, base, "base " + path)
    env.pr(n, path=path, text=mine, **kw)
    _push_main(env, path, theirs, "main edit " + path)


def run_rules(env, test_rc=0, during_tests="", **extra):
    """A pass of the bot with the REAL test selection, shimmed tests and a real ruff."""
    tests = env.fix / "tests.sh"
    tests.write_text(
        f'#!/usr/bin/env bash\necho "$@" >> "{env.fix.as_posix()}/tests.args"\n'
        f"{during_tests}\n"
        f'echo "FAILED boom" >&2\nexit {test_rc}\n',
        encoding="utf-8",
        newline="\n",
    )
    return env.run(
        CONFLICT_TEST_CMD=f"bash {tests.as_posix()}",
        CONFLICT_RULES_RUFF=_ruff_exe(),
        **extra,
    )


def ran_tests(env):
    p = env.fix / "tests.args"
    return p.read_text(encoding="utf-8").split() if p.exists() else []


def pr_branch(env, n):
    return git(env.origin, "rev-parse", f"refs/heads/pr{n}")


def pr_file(env, n, path):
    return git(env.origin, "show", f"refs/heads/pr{n}:{path}")


def pr_message(env, n):
    return git(env.origin, "log", "-1", "--format=%B", f"refs/heads/pr{n}")


def test_civ34a_adjacent_table_rows_are_resolved_pushed_and_named(env):
    # The checks are still pending: a conflicted PR gets no GitHub CI, so the bot looks early.
    pending = dict.fromkeys(REQUIRED, "pending")
    conflict_pr(env, 5, "spec.md", TABLE_BASE, ROW28, ROW29, checks=pending)
    old = env.heads[5]
    run_rules(env)
    assert env.log == "RESOLVED 5 table-rows\n"
    body = pr_file(env, 5, "spec.md")
    assert "| CIV-28 | b built |" in body and "| CIV-29 | c built |" in body
    assert pr_branch(env, 5) != old and "pr merge" not in env.calls and env.premerge_runs == 0
    assert "Conflict-Rule: table-rows spec.md" in pr_message(env, 5).splitlines()
    # No test names spec.md, so the resolution reaches no test.
    assert ran_tests(env) == []
    # The pull ref moves, and a fresh pr-check passes. The next pass merges at the NEW head.
    new = pr_branch(env, 5)
    git(env.origin, "update-ref", "refs/pull/5/head", new)
    env.view(5, headRefOid=new)
    env.checks(5)
    run_rules(env)
    assert env.log == "RESOLVED 5 table-rows\nDONE 5 abc123\n"
    assert f"--match-head-commit {new}" in env.merges[0]


def test_civ34a_both_sides_adding_tests_keeps_both(env):
    mine = TEST_BASE + "\n\ndef test_mine():\n    assert True\n"
    theirs = TEST_BASE + "\n\ndef test_theirs():\n    assert True\n"
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, mine, theirs)
    run_rules(env)
    assert env.log == "RESOLVED 5 additions\n"
    body = pr_file(env, 5, "tests/unit/test_x.py")
    assert body.index("test_mine") < body.index("test_theirs")
    compile(body, "test_x.py", "exec")
    assert "Conflict-Rule: additions tests/unit/test_x.py" in pr_message(env, 5)


def test_civ34a_the_fences_list_keeps_both_sides(env):
    base = json.dumps({"python": {"safety": ["a.py", "c.py"]}}, indent=2) + "\n"
    mine = json.dumps({"python": {"safety": ["a.py", "b.py", "c.py"]}}, indent=2) + "\n"
    theirs = json.dumps({"python": {"safety": ["a.py", "c.py", "d.py"]}}, indent=2) + "\n"
    conflict_pr(env, 5, "tests/fences.json", base, mine, theirs)
    run_rules(env)
    assert env.log == "RESOLVED 5 union\n"
    got = json.loads(pr_file(env, 5, "tests/fences.json"))
    assert got["python"]["safety"] == ["a.py", "b.py", "c.py", "d.py"]


def test_civ34a_the_same_row_on_both_sides_goes_back(env):
    mine = TABLE_BASE.replace("| CIV-28 | b |", "| CIV-28 | mine |")
    theirs = TABLE_BASE.replace("| CIV-28 | b |", "| CIV-28 | theirs |")
    conflict_pr(env, 5, "spec.md", TABLE_BASE, mine, theirs)
    old = env.heads[5]
    run_rules(env)
    assert env.log == "BACK 5 conflict: no rule fits spec.md\n"
    assert pr_branch(env, 5) == old and env.premerge_runs == 0


def test_civ34a_a_conflict_in_a_high_path_goes_back(env):
    conflict_pr(env, 5, "infra/postgres/998_x.sql", "a\n", "b\n", "c\n")
    old = env.heads[5]
    run_rules(env)
    assert env.log.startswith("BACK 5 ") and "RESOLVED" not in env.log
    assert pr_branch(env, 5) == old and not (env.fix / "tests.args").exists()


def test_civ34a_a_conflict_in_a_workflow_file_goes_back_even_when_a_rule_fits(env):
    conflict_pr(env, 5, ".github/workflows/pr-check.yml", TABLE_BASE, ROW28, ROW29)
    old = env.heads[5]
    run_rules(env)
    assert env.log.startswith("BACK 5 conflict: no rule fits .github/workflows/pr-check.yml")
    assert pr_branch(env, 5) == old


MINE = TEST_BASE + "\n\ndef test_mine():\n    assert True\n"
THEIRS = TEST_BASE + "\n\ndef test_theirs():\n    assert True\n"


def test_civ34a_a_resolution_whose_tests_fail_is_not_pushed(env):
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, MINE, THEIRS)
    old = env.heads[5]
    run_rules(env, test_rc=1)
    assert env.log.startswith("BACK 5 conflict: resolved by additions but the tests failed")
    assert "boom" in env.log and pr_branch(env, 5) == old and "pr merge" not in env.calls


def test_civ34a_a_resolution_that_does_not_parse_is_not_pushed(env):
    """Both sides add a def at the same spot, and one of them is cut in half."""
    mine = TEST_BASE + "\n\ndef test_mine(:\n    pass\n"
    theirs = TEST_BASE + "\n\ndef test_theirs():\n    assert True\n"
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, mine, theirs)
    old = env.heads[5]
    run_rules(env)
    assert env.log.startswith("BACK 5 conflict: no rule fits tests/unit/test_x.py")
    assert pr_branch(env, 5) == old


def test_civ34a_a_failed_push_goes_back_and_never_forces(env):
    conflict_pr(env, 5, "spec.md", TABLE_BASE, ROW28, ROW29)
    hook = env.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    old = env.heads[5]
    run_rules(env)
    assert env.log.startswith("BACK 5 conflict: resolved by table-rows but the push failed")
    assert pr_branch(env, 5) == old


def test_civ34a_the_rules_can_be_turned_off(env):
    conflict_pr(env, 5, "spec.md", TABLE_BASE, ROW28, ROW29)
    run_rules(env, CONFLICT_RULES="0")
    assert env.log.startswith("BACK 5 conflict: spec.md")


# ── CIV-34a fix round (PR 2266 review) ───────────────────────────────────────


def test_fix_p0_the_real_selection_tests_only_what_the_resolution_reaches(env):
    """No shim: the bot's own selection runs. A scanner test is never picked."""
    # Two parts, so that the picker does not take this file for a scanner.
    scan = "from pathlib import Path\n\n\ndef test_scan():\n    assert list(Path('.').iter" "dir())\n"
    _push_main(env, "tests/unit/test_scan.py", scan, "a scanner")
    _push_main(env, "tests/unit/test_other.py", "def test_o():\n    pass\n", "another test")
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, MINE, THEIRS)
    run_rules(env)
    assert env.log == "RESOLVED 5 additions\n"
    assert ran_tests(env) == ["tests/unit/test_x.py"]


def test_fix_p0_a_selection_over_the_time_cap_goes_back_without_a_run(env):
    durations = json.dumps({"tests/unit/test_x.py::test_a": 5000.0})
    _push_main(env, ".test_durations", durations, "durations")
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, MINE, THEIRS)
    old = env.heads[5]
    run_rules(env)
    assert env.log.startswith("BACK 5 conflict: resolved by additions but the tests need ")
    assert "over the cap of 900 s" in env.log
    assert ran_tests(env) == [] and pr_branch(env, 5) == old


def test_fix_p1_rerere_stays_off_even_when_the_shared_repo_has_a_cache(env):
    """An rr-cache folder turns rerere on by itself. The bot passes rerere.enabled=false."""
    cache = env.tmp / "work" / ".git" / "rr-cache"
    cache.mkdir()
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, MINE, THEIRS)
    run_rules(env, test_rc=1)
    assert env.log.startswith("BACK 5 ")
    assert entries(cache) == []


def test_fix_p1_rerere_cache_is_never_made(env):
    conflict_pr(env, 5, "spec.md", TABLE_BASE, ROW28, ROW29)
    run_rules(env)
    assert env.log == "RESOLVED 5 table-rows\n"
    assert not (env.tmp / "work" / ".git" / "rr-cache").exists()


def test_fix_p1_the_checks_run_before_the_merge_commit(env):
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, MINE, THEIRS)
    run_rules(env, test_rc=1)
    assert env.log.startswith("BACK 5 conflict: resolved by additions but the tests failed")
    subjects = git(env.tmp / "work", "reflog", "show", "--format=%gs", "refs/heads/merge-bot/pr-5")
    assert not [s for s in subjects.splitlines() if s.startswith("commit")], subjects


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"isCrossRepository": True}, "a fork"),
        ({"baseRefName": "release"}, "not main"),
        ({"headRefName": "main"}, "protected"),
        ({"headRefName": "master"}, "protected"),
        ({"headRefName": "release"}, "protected"),
        ({"headRefName": "green/main"}, "protected"),
        ({"headRefName": "green/x"}, "protected"),
        ({"headRefName": ""}, "protected"),
    ],
)
def test_fix_p1_a_fork_another_base_or_a_protected_head_goes_back_first(env, fields, reason):
    conflict_pr(env, 5, "spec.md", TABLE_BASE, ROW28, ROW29)
    main_before = git(env.origin, "rev-parse", "refs/heads/main")
    old = env.heads[5]
    env.view(5, **fields)
    run_rules(env)
    assert env.log.startswith("BACK 5 ") and reason in env.log, env.log
    assert git(env.origin, "rev-parse", "refs/heads/main") == main_before
    assert pr_branch(env, 5) == old
    assert "pr checks" not in env.calls and env.premerge_runs == 0


def test_fix_p2_a_second_resolution_keeps_the_queued_sha(env):
    conflict_pr(env, 5, "spec.md", TABLE_BASE, ROW28, ROW29)
    queued = env.heads[5]
    run_rules(env)
    assert env.log == "RESOLVED 5 table-rows\n"
    new1 = pr_branch(env, 5)
    git(env.origin, "update-ref", "refs/pull/5/head", new1)
    env.view(5, headRefOid=new1)
    # main moves again, next to the row that the PR changed.
    row27 = ROW29.replace("| CIV-27 | a |", "| CIV-27 | a built |")
    _push_main(env, "spec.md", row27, "main edit 2")
    run_rules(env)
    assert env.log == "RESOLVED 5 table-rows\nRESOLVED 5 table-rows\n"
    new2 = pr_branch(env, 5)
    assert new2 != new1
    state = (env.tmp / "state" / "resolved-5").read_text(encoding="utf-8").split()
    assert state == [queued, new2]
    git(env.origin, "update-ref", "refs/pull/5/head", new2)
    env.view(5, headRefOid=new2)
    run_rules(env)
    assert env.log.endswith("DONE 5 abc123\n"), env.log
    assert f"--match-head-commit {new2}" in env.merges[0]


def test_fix_p3_a_head_branch_that_moved_back_is_not_pushed_over(env):
    """The author resets the branch during the tests. A plain push would still be a fast-forward."""
    conflict_pr(env, 5, "tests/unit/test_x.py", TEST_BASE, MINE, THEIRS)
    parent = git(env.seed, "rev-parse", "pr5~1")
    move = f'git -C "{env.seed.as_posix()}" push -q -f origin {parent}:refs/heads/pr5'
    run_rules(env, during_tests=move)
    assert env.log.startswith("BACK 5 conflict: resolved by additions but the head branch moved")
    assert pr_branch(env, 5) == parent


# ── CIV-28c: a BACK reaches the PR ──────────────────────────────────────────


def test_civ28c_a_back_posts_one_pr_comment_with_the_reason(env):
    sha = env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"})
    env.run(MERGE_BOT_BACK_COMMENT=None)
    # The log line is as before. The comment comes on top of it.
    assert env.log == "BACK 5 red: Lint\n"
    assert [c for c in env.calls.splitlines() if c.startswith("pr comment")] == [
        "pr comment 5 --body-file -"
    ]
    (body,) = env.comments(5)
    assert body.startswith(
        f"Merge bot: BACK. The bot did not merge this PR at `{sha[:9]}` (task 99)."
    )
    assert "```text\nred: Lint\n```" in body
    assert 'bash scripts/hand_over.sh 5 99 STANDARD "<note>"' in body
    # A second pass with no new hand-over posts nothing more.
    env.run(MERGE_BOT_BACK_COMMENT=None)
    assert len(env.comments(5)) == 1


def test_civ28c_every_kind_of_back_is_commented_but_closed_and_done_are_not(env):
    env.pr(5, tier="HIGH")
    env.pr(6, state="CLOSED")
    env.pr(7)
    env.pr(8)
    env.push_pr(8)
    env.run(MERGE_BOT_BACK_COMMENT=None)
    assert env.log == (
        "BACK 5 HIGH tier: lane-merge or a person merges it\n"
        "BACK 6 closed\n"
        "DONE 7 abc123\n"
        "BACK 8 head moved after the hand-over: hand over again\n"
    )
    assert "HIGH tier" in env.comments(5)[0]
    assert env.comments(6) == [] and env.comments(7) == []
    assert "head moved after the hand-over" in env.comments(8)[0]


def test_civ28c_a_failed_comment_keeps_the_log_line(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"})
    r = env.run(FAKE_COMMENT_FAIL="1", MERGE_BOT_BACK_COMMENT=None)
    assert env.log == "BACK 5 red: Lint\n"
    assert "the BACK comment failed" in r.stderr


def test_civ28c_the_comment_can_be_turned_off(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"})
    env.run(MERGE_BOT_BACK_COMMENT="0")
    assert env.log == "BACK 5 red: Lint\n" and "pr comment" not in env.calls


def test_civ28c_a_code_fence_in_the_reason_cannot_end_the_block(env):
    env.pr(5)
    (env.fix / "premerge.sh").write_text(
        "#!/usr/bin/env bash\necho 'see ```x``` and @someone' >&2\nexit 1\n",
        encoding="utf-8",
        newline="\n",
    )
    env.run(MERGE_BOT_BACK_COMMENT=None)
    (body,) = env.comments(5)
    assert body.count("```") == 2 and "'''x'''" in body and "@someone" in body


def test_civ28c_a_hand_over_by_pr_number_merges(env):
    # lane_handover.sh --pr writes "-" in the worktree field. The bot reads no path.
    env.pr(5, queue=False)
    env.queue(5, wt="-")
    env.run(MERGE_BOT_BACK_COMMENT=None)
    assert env.log == "DONE 5 abc123\n" and env.comments(5) == []


def test_civ28c_a_dry_run_posts_no_comment(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"})
    r = env.run(MERGE_BOT_DRY_RUN="1", MERGE_BOT_BACK_COMMENT=None)
    assert env.log == "" and "pr comment" not in env.calls
    assert "DRY RUN would comment the BACK on PR 5" in r.stderr


# ── Fix round 1 (PR 2294 review): no credential in a BACK comment ───────────

#: A key shape, built from parts so that the secret scan of the repo skips it.
FAKE_KEY = "sk" + "-" + "q" * 24


def _premerge_says(env, text):
    (env.fix / "premerge.sh").write_text(
        f"#!/usr/bin/env bash\necho '{text}' >&2\nexit 1\n", encoding="utf-8", newline="\n"
    )


def test_civ28c_fix1_the_comment_drops_a_credential_shape(env):
    env.pr(5)
    _premerge_says(env, f"fence failed: key {FAKE_KEY} in the log")
    env.run(MERGE_BOT_BACK_COMMENT=None)
    (body,) = env.comments(5)
    assert FAKE_KEY not in body and "[redacted]" in body and "fence failed" in body
    # The log line on the box keeps the full reason.
    assert FAKE_KEY in env.log


def test_civ28c_fix1_a_failed_scrub_posts_no_reason(env, tmp_path):
    env.pr(5)
    _premerge_says(env, f"fence failed: key {FAKE_KEY}")
    env.run(MERGE_BOT_BACK_COMMENT=None, MERGE_BOT_SECRET_SHAPES=str(tmp_path / "missing.py"))
    (body,) = env.comments(5)
    assert FAKE_KEY not in body and "fence failed" not in body
    assert "credential scrub failed" in body
    assert env.log.startswith("BACK 5 premerge: ")


# ── SW-116b (task 4223): the bot ends the merge_queue job of a hand-over ─────

RUN = "6a0c6c1e-6f8e-4a51-9a52-2f3b1b2e9d10"


def _report_env(env, code=0, sleep=0):
    """A fake report_job command: one line of its arguments per call."""
    fake = env.tmp / "bin" / "fake_report.sh"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{(env.tmp / "reports").as_posix()}"\n'
        f"sleep {sleep}\n"
        "echo noise; echo noise >&2\n"
        f"exit {code}\n",
        encoding="utf-8",
        newline="\n",
    )
    fake.chmod(0o755)
    return {"REPORT_JOB_CMD": f"bash {fake.as_posix()}", "METORITE_RUN_ID": None}


def _reports(env):
    p = env.tmp / "reports"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def test_sw116b_a_done_line_reports_the_job_passed(env):
    env.pr(5, queue=False)
    env.queue(5, lane=f"session@pc run={RUN} job=merge_queue:5:1")
    env.run(**_report_env(env))
    assert env.log == "DONE 5 abc123\n"
    assert _reports(env) == [f"--run {RUN} merge_queue merge_queue:5:1 passed merge queue"]


def test_sw116b_a_back_line_reports_the_job_failed(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"}, queue=False)
    env.queue(5, lane=f"session@pc run={RUN} job=merge_queue:5:1")
    env.run(**_report_env(env))
    assert env.log == "BACK 5 red: Lint\n"
    assert _reports(env) == [f"--run {RUN} merge_queue merge_queue:5:1 failed merge queue"]


def test_sw116b_with_no_job_the_id_is_the_number_of_the_hand_over(env):
    env.pr(5, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"}, queue=False)
    env.queue(5, lane=f"session@pc run={RUN}")
    env.run(**_report_env(env))
    env.checks(5)
    env.queue(5, lane=f"session@pc run={RUN}", note="again")
    env.run(**_report_env(env))
    assert env.log == "BACK 5 red: Lint\nDONE 5 abc123\n"
    assert _reports(env) == [
        f"--run {RUN} merge_queue merge_queue:5:1 failed merge queue",
        f"--run {RUN} merge_queue merge_queue:5:2 passed merge queue",
    ]


def test_sw116b_a_line_with_no_run_reports_nothing(env):
    env.pr(5)  # the lane field is "lane-x", as before SW-116b
    env.pr(6, queue=False)
    env.queue(6, lane="session@pc run=newest job=merge_queue:6:1")  # not a run id
    # The bot never reads a run from its own environment.
    env.run(**(_report_env(env) | {"METORITE_RUN_ID": RUN}))
    assert env.log == "DONE 5 abc123\nDONE 6 abc123\n"
    assert _reports(env) == []


def test_sw116b_a_failed_or_slow_report_changes_nothing(env):
    env.pr(5, queue=False)
    env.queue(5, lane=f"session@pc run={RUN}")
    env.pr(6, checks={n: "pass" for n in REQUIRED} | {"Lint": "fail"}, queue=False)
    env.queue(6, lane=f"session@pc run={RUN}")
    r = env.run(**_report_env(env, code=1, sleep=5), REPORT_JOB_TIMEOUT="1")
    assert env.log == "DONE 5 abc123\nBACK 6 red: Lint\n"
    assert len(_reports(env)) == 2
    assert "noise" not in r.stdout + r.stderr


def test_sw116b_a_dry_run_reports_nothing(env):
    env.pr(5, queue=False)
    env.queue(5, lane=f"session@pc run={RUN}")
    env.run(**_report_env(env), MERGE_BOT_DRY_RUN="1")
    assert _reports(env) == []
