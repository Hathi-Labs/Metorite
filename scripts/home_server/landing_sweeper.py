#!/usr/bin/env python3
"""The landing sweeper of the home box (LBB-3a task 4043, LBB-3b task 4410).

Spec: project-docs/specs/engineering_practice.md section 7b.5.

It reads every open PR and appends one line for each to
``~/lanes/landing-sweeper.tsv``: what it WOULD do (``dry``), or what it did
(``on``).

Mode: ``LANDING_SWEEPER_MODE`` is ``on``, ``dry`` or ``off`` (the default). Any
other value reads as ``off``.

- ``off``: no call at all.
- ``dry``: the report only. No GitHub write, no queue line, no hand-over.
- ``on`` (LBB-3b): each verdict acts, through ``Sweeper.act`` only:
  UPDATE: ``gh api -X PUT repos/{owner}/{repo}/pulls/N/update-branch -f
  expected_head_sha=<head>``, at most UPDATE_BUDGET in a run. REQUEUE: one
  ``REQUEUE`` line in ``~/lanes/merge-queue.tsv``. HANDOVER: ``hand_over.sh N
  <task> <tier> <note>``. LAND: one NOTE FOR metorite-78 in
  ``~/lanes/merge-queue.log``. ASK: one NOTE FOR metorite-78 in
  merge-queue.log. CLOSE stays report-only (a later slice, LBB-3d, needs an
  owner yes). No act at all while ``release_freeze.sh`` does not exit 0. After
  RUN_TIME_BUDGET_S of run time, no new UPDATE and no new HANDOVER starts. A
  run holds ``<lanes>/landing-sweeper.lock``, so two runs never overlap. Never a
  push, a merge or a force.

LBB-3c (task 4409) adds the verdicts ASK and CLOSE. ASK reads one MCP tool,
``get_task``, through answer_watcher.py (reads only). Seams: ``LANDING_SWEEPER_MCP_DISABLE=1``
and ``LANDING_SWEEPER_QUESTIONS`` (a JSON file of task id to a bool).

Test seams: ``LANDING_SWEEPER_GH`` (the gh command), ``LANDING_SWEEPER_FREEZE_CMD``
(the freeze check), ``LANDING_SWEEPER_LANES`` (the folder of the queue files and
the report), ``LANDING_SWEEPER_SRC`` (the clone) and ``LANDING_SWEEPER_HANDOVER_CMD``
(the hand-over command, default ``bash <clone>/scripts/hand_over.sh``).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import time
from typing import Any

try:
    import fcntl  # the box is Linux. Windows has no fcntl, and then no run lock.
except ImportError:  # pragma: no cover - only on Windows
    fcntl = None  # type: ignore[assignment]

REPO_URL_DEFAULT = "https://github.com/Hathi-Labs/Metorite.git"
GH_FIELDS = (
    "number,author,headRefName,headRefOid,baseRefName,isDraft,isCrossRepository,"
    "mergeable,title,body,createdAt"
)
#: Mirror of PROTECTED_HEAD_RE in scripts/home_server/merge_bot.sh (line 119).
PROTECTED_HEAD_RE = re.compile(r"^(main|master|release|release/.*|green/.*|HEAD)$")
VERIFY_RE = re.compile(r"^VERIFY: PASS ([0-9a-f]{7,40})", re.MULTILINE)
TIER_LINE_RE = re.compile(r"^Tier: (LOW|STANDARD|HIGH)\b", re.MULTILINE)
TIER_TITLE_RE = re.compile(r"\((HIGH|STANDARD|LOW)")
OWNER_WAIT_RE = re.compile(
    r"owner preview first|owner must approve|owner answers|hold the merge until the owner", re.IGNORECASE)
TASK_URL_RE = re.compile(r"^Task:.*?\btask=([0-9a-fA-F-]{36})", re.MULTILINE)
REFRESH_RE = re.compile(r"^(durations-refresh-)(\d{4}-\d{2}-\d{2})$", re.ASCII)
TASK_NUM_RE = re.compile(r"\btask (\d{2,7})\b", re.IGNORECASE | re.ASCII)
SHA40_RE = re.compile(r"[0-9a-f]{40}")
HOUR = 3600
SUBPROCESS_TIMEOUT = 120
#: LBB-3a2 (task 4408): reads of `gh pr view N --json mergeable` for a PR that
#: `gh pr list` gives as UNKNOWN, and the seconds between them.
UNKNOWN_READS = 2
UNKNOWN_WAIT_S = 5.0
#: LBB-3b (task 4410, owner decision 2026-11-30): at most 4 branch updates in a
#: run of 2 hours, so at most 48 GitHub CI runs a day from the sweeper.
UPDATE_BUDGET = 4
#: The lane field of a REQUEUE or NOTE line, and HAND_OVER_LANE of a hand-over.
LANE = "landing-sweeper"
#: The lane that reads a LAND NOTE in merge-queue.log (the dispatcher).
DISPATCHER = "metorite-78"
#: A LAND or ASK NOTE for one head goes out at most once in this time.
NOTE_REPEAT_S = 24 * 3600
#: hand_over.sh waits HAND_OVER_TIMEOUT for the box. The call waits a little longer.
HANDOVER_TIMEOUT_S = 240
#: After this much run time, no UPDATE and no HANDOVER, so the run ends inside
#: TimeoutStartSec=900 of the unit.
RUN_TIME_BUDGET_S = 600
#: A BACK of the bot for these reasons is transient: the sweeper may hand the head over again.
TRANSIENT_BACK = ("main moved during premerge", "cancelled")
#: The cut of the reason in a report line. The act result comes after the cut.
REASON_CUT = 500
#: The verdicts that act in `on`. CLOSE only reports (LBB-3d needs an owner yes).
ACT_KINDS = ("UPDATE", "REQUEUE", "HANDOVER", "LAND", "ASK", "CLOSE")


class RunEnd(Exception):
    """An answer did not parse: end the run with exit 0 and one log line."""


def clean(text: Any, limit: int = 300) -> str:
    """One line of *text*: no tab, no newline, no control character.

    A PR title, a branch name and a reason are untrusted. Each one goes into a
    TSV line or a NOTE line through this function, so it cannot add a field or
    a line.
    """
    s = re.sub(r"\s+", " ", str(text or ""))
    s = "".join(ch for ch in s if ch.isprintable())
    return s.strip()[:limit]


def refresh_date(text: str) -> dt.date | None:
    """The date of a ``durations-refresh-YYYY-MM-DD`` branch, or None.

    REFRESH_RE checks the shape only, so ``9999-99-99`` matched and won the
    string compare (the LBB-3c verifier). A date that does not parse gives None,
    and None never gives a CLOSE.
    """
    try:
        return dt.date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def log(msg: str) -> None:
    stamp = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"{stamp} landing-sweeper: {msg}", flush=True)


# ── Reading gh the way merge_bot.sh does ────────────────────────────────────


def newest_check_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The newest row for each check name.

    Mirror of PY_CHECKS in scripts/home_server/merge_bot.sh (line 303): a re-run
    adds a second row with the same name, and only the newest row counts. A
    queued row has no start time yet, so it is the newest.
    """

    def when(r: dict[str, Any]) -> str:
        start = r.get("startedAt") or ""
        start = "" if start.startswith("0001-") else start
        if not start and r.get("bucket") == "pending":
            return "9999"
        end = r.get("completedAt") or ""
        return start or ("" if end.startswith("0001-") else end)

    best: dict[str, dict[str, Any]] = {}
    for r in rows:
        name = r.get("name") or ""
        if name not in best or when(r) >= when(best[name]):
            best[name] = r
    return best


def required_names(d: dict[str, Any]) -> list[str]:
    """Mirror of PY_REQUIRED in merge_bot.sh (line 277)."""
    names = list(d.get("contexts") or []) + [c.get("context", "") for c in d.get("checks") or []]
    seen: list[str] = []
    for n in names:
        if n and n not in seen:
            seen.append(n)
    return seen


def parse_time(s: str | None) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)


# ── The sweeper ─────────────────────────────────────────────────────────────


class Sweeper:
    def __init__(self, env: dict[str, str], mode: str = "dry", clock: Any = None):
        #: "dry" or "on". Only `on` reaches Sweeper.act.
        self.mode = mode
        #: LBB-3b: the clock of the run time budget. A test passes its own.
        self.clock = clock or time.monotonic
        self.started: float | None = None
        home = pathlib.Path(os.path.expanduser("~"))
        self.lanes = pathlib.Path(env.get("LANDING_SWEEPER_LANES") or home / "lanes")
        self.src = pathlib.Path(env.get("LANDING_SWEEPER_SRC") or self.lanes / "sweeper-src")
        self.gh = shlex.split(env.get("LANDING_SWEEPER_GH") or "gh")
        self.freeze_cmd = env.get("LANDING_SWEEPER_FREEZE_CMD") or ""
        self.handover_cmd = shlex.split(env.get("LANDING_SWEEPER_HANDOVER_CMD") or "") or [
            "bash", str(self.src / "scripts" / "hand_over.sh")]
        #: LBB-3b: the update-branch calls of this run, against UPDATE_BUDGET.
        self.updates = 0
        #: LBB-3b: what classify found for the act of each PR (tier, task, twin).
        self.facts: dict[int, dict[str, Any]] = {}
        self.repo_url = env.get("LANDING_SWEEPER_REPO_URL") or REPO_URL_DEFAULT
        self.now = dt.datetime.now(dt.UTC)
        self.required: list[str] | None = None
        self.frozen: bool | None = None
        self.pp_cache: dict[str, str | None] = {}
        #: LBB-3c (task 4409): the open PRs of this run, for CLOSE.
        self.open_prs: list[dict[str, Any]] = []
        #: LBB-3c: the read of one task. Returns True (open question), False (none) or
        #: None (unknown). A test sets it. The default reads get_task over MCP.
        self.question_reader = self.mcp_open_question
        #: Test seam: a JSON file {task id: true|false} answers the read, with no MCP.
        self.questions_file = env.get("LANDING_SWEEPER_QUESTIONS") or ""
        if self.questions_file:
            self.question_reader = self.file_open_question
        self.mcp_disabled = (env.get("LANDING_SWEEPER_MCP_DISABLE") or "") == "1"
        self._mcp: tuple[Any, str, str | None] | None = None
        self._mcp_tried = False
        #: LBB-3a2 (task 4408): the wait between the two reads of a lazy UNKNOWN.
        try:
            self.unknown_wait_s = max(0.0, float(env.get("LANDING_SWEEPER_UNKNOWN_WAIT_S") or UNKNOWN_WAIT_S))
        except ValueError:
            self.unknown_wait_s = UNKNOWN_WAIT_S

    # -- process helpers (every failure is a (rc, out) pair, never a raise) --

    def _run(self, argv: list[str], cwd: pathlib.Path | None, stdin: str | None = None,
             env: dict[str, str] | None = None, timeout: int = SUBPROCESS_TIMEOUT) -> tuple[int, str]:
        try:
            p = subprocess.run(
                argv, cwd=str(cwd) if cwd else None, input=stdin, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
            )
        except (OSError, subprocess.SubprocessError):
            return 127, ""
        return p.returncode, p.stdout

    def gh_(self, *args: str) -> tuple[int, str]:
        return self._run([*self.gh, *args], self.src)

    def mergeable_now(self, n: Any, listed: str) -> str:
        """The mergeable state of PR *n*, read again while GitHub has not computed it.

        ``gh pr list`` says UNKNOWN until GitHub computes the state for that PR
        (LBB-3a2, task 4408: 25 of 40 PRs on the first dry run). So an UNKNOWN
        from the list costs at most two reads of ``gh pr view N --json
        mergeable``, *unknown_wait_s* apart. A failed read counts as UNKNOWN.
        Only reads: a run makes no gh write.
        """
        state = listed or "UNKNOWN"
        for i in range(UNKNOWN_READS):
            if state != "UNKNOWN":
                break
            if i and self.unknown_wait_s:
                time.sleep(self.unknown_wait_s)
            rc, out = self.gh_("pr", "view", str(n), "--json", "mergeable")
            if rc != 0:
                continue
            try:
                state = json.loads(out).get("mergeable") or "UNKNOWN"
            except (ValueError, AttributeError):
                state = "UNKNOWN"
        return state

    def file_open_question(self, task_id: str) -> bool | None:
        try:
            v = json.loads(pathlib.Path(self.questions_file).read_text(encoding="utf-8")).get(task_id)
        except (OSError, ValueError, AttributeError):
            return None
        return v if isinstance(v, bool) else None

    def mcp_open_question(self, task_id: str) -> bool | None:
        """True when the task has an open question for a person. Reads only (get_task).

        The token comes once per run, on the first owner-wait PR, through the helper
        of answer_watcher.py. No token or a failed read gives None. Never logs the token.
        """
        if not self._mcp_tried:
            self._mcp_tried = True
            try:
                if self.mcp_disabled:
                    raise RuntimeError("disabled")
                sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
                import answer_watcher as aw  # installed beside this script

                token = aw.token_from_helper()
                if token:
                    self._mcp = (aw, token, aw.open_session(token))
            except Exception:
                self._mcp = None
        if self._mcp is None:
            return None
        aw, token, sid = self._mcp
        try:
            data = aw._payload(aw._rpc(token, sid, 2, "get_task", {"task_id": task_id}))
        except Exception:
            return None
        stage = data.get("work_stage") if isinstance(data.get("work_stage"), dict) else {}
        task = data.get("task") if isinstance(data.get("task"), dict) else {}
        if stage.get("waiting_on_person") or task.get("waiting_on_person"):
            return True
        runs = data.get("agent_runs") or []
        return any(isinstance(r, dict) and r.get("open_question") for r in runs)

    def rule_ask_close(self, pr: dict[str, Any]) -> tuple[str, str]:
        """LBB-3c: ASK, then CLOSE, else the SKIP of rule 7. Reads only."""
        body = (pr.get("body") or "").replace("\r", "")
        if OWNER_WAIT_RE.search(body):
            m = TASK_URL_RE.search(body)
            if not m:
                return "ASK", "owner wait, no Task line"
            q = self.question_reader(m.group(1))
            if q is None:
                return "SKIP", "owner wait, question unknown"
            if not q:
                self.facts.setdefault(pr.get("number"), {})["task_id"] = m.group(1)
                return "ASK", f"owner wait, no open question on task {m.group(1)}"
        head = pr.get("headRefName") or ""
        m = REFRESH_RE.match(head)
        mine = refresh_date(m.group(2)) if m else None
        if m and mine is not None:
            newer = [
                p["number"] for p in self.open_prs
                if p is not pr and not p.get("isDraft")
                and (m2 := REFRESH_RE.match(p.get("headRefName") or ""))
                and m2.group(1) == m.group(1)
                and (theirs := refresh_date(m2.group(2))) is not None and theirs > mine
            ]
            if newer:
                self.facts.setdefault(pr.get("number"), {})["twin"] = max(newer)
                return "CLOSE", f"replaced by PR {max(newer)}"
        return "SKIP", "nothing to do"

    def git(self, *args: str) -> tuple[int, str]:
        return self._run(["git", *args], self.src)

    # -- the box files --

    def read_lines(self, name: str) -> list[str]:
        try:
            return (self.lanes / name).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []

    def handovers(self, pr: int) -> list[list[str]]:
        """Valid hand-over rows of the PR. Mirror of read_script in hand_over.sh (line 76)."""
        rows = []
        for line in self.read_lines("merge-bot-queue.tsv"):
            f = line.rstrip("\r").split("\t")
            if (len(f) == 7 and f[0] == str(pr) and len(f[4]) == 40
                    and re.fullmatch(r"[0-9a-f]+", f[4]) and f[5] in ("LOW", "STANDARD", "HIGH")):
                rows.append(f)
        return rows

    def results(self, pr: int) -> tuple[int, bool]:
        """(count of DONE and BACK lines, has a DONE line) in merge-bot.log."""
        n = 0
        done = False
        pat = re.compile(rf"^(DONE|BACK|RESOLVED) {pr}( |$)")
        for line in self.read_lines("merge-bot.log"):
            m = pat.match(line.rstrip("\r"))
            if m and m.group(1) in ("DONE", "BACK"):
                n += 1
                done = done or m.group(1) == "DONE"
        return n, done

    def newest_back(self, pr: int) -> tuple[list[str], str] | None:
        """(the newest hand-over row of *pr*, the reason of its BACK line), or None.

        The bot gives the nth hand-over of a PR the nth DONE or BACK line. None
        when the PR has no hand-over, no result line for the newest one yet, or
        a DONE.
        """
        rows = self.handovers(pr)
        if not rows:
            return None
        pat = re.compile(rf"^(DONE|BACK) {pr}(?: (.*))?$")
        res = [m for line in self.read_lines("merge-bot.log") if (m := pat.match(line.rstrip("\r")))]
        if len(res) < len(rows) or res[len(rows) - 1].group(1) != "BACK":
            return None
        return rows[-1], (res[len(rows) - 1].group(2) or "").strip()

    def requeued(self, pr: int) -> bool:
        for line in self.read_lines("merge-queue.tsv"):
            f = line.rstrip("\r").split("\t")
            if len(f) >= 2 and f[0] == "REQUEUE" and f[1] == str(pr):
                return True
        return False

    def held_by_merger(self, pr: int) -> str | None:
        hand = len(self.handovers(pr))
        res, done = self.results(pr)
        if hand > res and not done:
            return f"held by the merge bot: {hand} hand-over(s), {res} result line(s)"
        if self.requeued(pr):
            return "REQUEUE line in merge-queue.tsv"
        return None

    # -- the freeze --

    def is_frozen(self) -> bool:
        if self.frozen is None:
            cmd = shlex.split(self.freeze_cmd) if self.freeze_cmd else [
                "bash", str(self.src / "scripts" / "release_freeze.sh")]
            rc, _ = self._run(cmd, self.src)
            # release_freeze.sh: 0 clear, 75 frozen, 1 an answer it cannot read.
            # Anything else is also not "clear", so the sweeper waits.
            self.frozen = rc != 0
        return self.frozen

    # -- the clone --

    def ensure_clone(self) -> bool:
        if not (self.src / ".git").exists():
            self.src.parent.mkdir(parents=True, exist_ok=True)
            rc, _ = self._run(["git", "clone", "-q", self.repo_url, str(self.src)], None)
            if rc != 0:
                return False
        rc, _ = self.git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
        if rc != 0:
            return False
        if not self.freeze_cmd:
            # the default freeze check is a script of the clone: keep it at main
            self.git("checkout", "-q", "--detach", "origin/main")
        return True

    def fetch_pr(self, pr: int) -> bool:
        rc, _ = self.git("fetch", "-q", "origin", f"+refs/pull/{pr}/head:refs/sweeper-pull/{pr}")
        return rc == 0

    def commit_ok(self, sha: str) -> bool:
        rc, _ = self.git("rev-parse", "--verify", "-q", f"{sha}^{{commit}}")
        return rc == 0

    def is_ancestor(self, a: str, b: str) -> bool | None:
        rc, _ = self.git("merge-base", "--is-ancestor", a, b)
        return {0: True, 1: False}.get(rc)

    def own_patch_id(self, commit: str) -> str | None:
        """The patch-id of the own diff: git diff $(git merge-base origin/main C) C."""
        if commit in self.pp_cache:
            return self.pp_cache[commit]
        pid = None
        rc, base = self.git("merge-base", "origin/main", commit)
        if rc == 0 and base.strip():
            rc, diff = self.git("diff", base.strip(), commit)
            if rc == 0 and diff.strip():
                rc, out = self._run(["git", "patch-id", "--stable"], self.src, stdin=diff)
                if rc == 0 and out.split():
                    pid = out.split()[0]
        self.pp_cache[commit] = pid
        return pid

    # -- the rules --

    def load_required(self) -> list[str] | None:
        if self.required is None:
            rc, out = self.gh_("api", "repos/{owner}/{repo}/branches/main/protection/required_status_checks")
            if rc != 0:
                return None
            try:
                names = required_names(json.loads(out))
            except (ValueError, AttributeError, TypeError):
                raise RunEnd("the required-checks answer did not parse") from None
            if not names:
                return None
            self.required = names
        return self.required

    def classify(self, pr: dict[str, Any], others_bases: set[str]) -> tuple[str, str]:  # noqa: C901 - the rules of 7b.5 in their order
        n = pr.get("number")
        sha = pr.get("headRefOid") or ""
        head = pr.get("headRefName") or ""
        author = ((pr.get("author") or {}).get("login") or "")
        # Rule 1, the parts that need no gh call.
        if author == "ishaanpilar":
            return "SKIP", "author ishaanpilar"
        if head.startswith("ishaan-") or head.startswith("auto-revert/") or PROTECTED_HEAD_RE.match(head):
            return "SKIP", f"head branch {head} is not for the sweeper"
        if pr.get("isDraft"):
            return "SKIP", "draft"
        if pr.get("baseRefName") != "main":
            return "SKIP", f"base {pr.get('baseRefName')} is not main"
        if pr.get("isCrossRepository"):
            return "SKIP", "fork"
        if head in others_bases:
            return "SKIP", "head is the base of another open PR"
        mergeable = self.mergeable_now(n, pr.get("mergeable") or "UNKNOWN")
        if mergeable == "UNKNOWN":
            return "SKIP", "mergeable is UNKNOWN"
        # Rule 1, the last commit age.
        rc, out = self.gh_("pr", "view", str(n), "--json", "commits")
        if rc != 0:
            return "SKIP", "error commits"
        try:
            commits = json.loads(out).get("commits") or []
            pushed = parse_time(commits[-1].get("committedDate"))
        except (ValueError, AttributeError, IndexError, TypeError):
            return "SKIP", "error commits"
        if pushed is None:
            return "SKIP", "error commits"
        if (self.now - pushed).total_seconds() < 24 * HOUR:
            return "SKIP", "last commit is less than 24 hours old"
        # Rule 2.
        why = self.held_by_merger(n)
        if why:
            return "WAIT", why
        # The checks.
        required = self.load_required()
        if required is None:
            return "SKIP", "error required"
        rc, out = self.gh_("pr", "checks", str(n), "--json", "name,bucket,link,startedAt,completedAt")
        # gh pr checks exits 8 (pending) or 1 (failed) and still prints rows: read the text.
        if rc != 0 and not out.strip():
            return "SKIP", "error checks"
        try:
            rows = json.loads(out) if out.strip() else []
            if not isinstance(rows, list):
                raise ValueError
        except ValueError:
            return "SKIP", "error checks"
        if rc not in (0, 1, 8) and not rows:
            return "SKIP", "error checks"
        best = newest_check_rows(rows)
        buckets = [(best.get(r) or {}).get("bucket") or "" for r in required]
        red = [r for r, b in zip(required, buckets, strict=False) if b == "fail"]
        green_n = sum(1 for b in buckets if b in ("pass", "skipping"))
        pending = any(b == "pending" for b in buckets)
        all_green = green_n == len(required)
        age_h = (self.now - (parse_time(pr.get("createdAt")) or self.now)).total_seconds() / HOUR
        old = age_h > 48
        # The freeze turns every action below into WAIT.
        frozen = self.is_frozen()

        def act(would: str, reason: str) -> tuple[str, str]:
            return ("WAIT", f"release freeze (would {would}: {reason})") if frozen else (would, reason)

        # Rule 3.
        if (mergeable == "CONFLICTING" or red) and old:
            if mergeable == "CONFLICTING":
                return act("LAND", "merge conflict, PR older than 48 hours")
            return act("LAND", "red checks: " + ", ".join(red) + ", PR older than 48 hours")
        # LBB-3b review: a conflict gets no update. Rule 3 takes it after 48 hours.
        if mergeable == "CONFLICTING":
            return "WAIT", "merge conflict, PR younger than 48 hours"
        # The clone, for rules 4 and 5.
        if not self.fetch_pr(n):
            return "SKIP", "error fetch"
        if not self.commit_ok(sha):
            return "SKIP", "error fetch"
        # Rule 4.
        holds_main = self.is_ancestor("origin/main", sha)
        if holds_main is None:
            return "SKIP", "error ancestry"
        if not holds_main and green_n == 0:
            # pr-check cancels a run in progress, so an update while a check is pending wastes it.
            if pending:
                return "WAIT", "a required check is pending"
            if mergeable == "MERGEABLE":
                return act("UPDATE", "head does not hold main and no required check is green")
        # Rule 5 and 6.
        verifies = VERIFY_RE.findall((pr.get("body") or "").replace("\r", ""))
        if all_green and verifies:
            return self.rule5(pr, n, sha, verifies[-1], act)
        if all_green and old:
            return act("LAND", "no verify sha")
        return self.rule_ask_close(pr)

    def rule5(self, pr: dict[str, Any], n: int, sha: str, vsha: str, act) -> tuple[str, str]:
        if not self.commit_ok(vsha):
            return "SKIP", "error verify sha"
        # A short sha resolves only from the objects of main and of this PR head.
        in_main = self.is_ancestor(vsha, "origin/main")
        in_head = self.is_ancestor(vsha, sha)
        if in_main is None or in_head is None or not (in_main or in_head):
            return "SKIP", "error verify sha"
        head_pid = self.own_patch_id(sha)
        if head_pid is None or head_pid != self.own_patch_id(vsha):
            return self.rule_ask_close(pr)
        body = (pr.get("body") or "").replace("\r", "")
        m = TIER_LINE_RE.search(body) or TIER_TITLE_RE.search(pr.get("title") or "")
        tier = m.group(1) if m else "HIGH"
        self.facts.setdefault(n, {})["tier"] = tier
        if tier == "HIGH":
            return act("REQUEUE", f"verified at {vsha[:12]}, tier HIGH")
        # LBB-3b review: the bot sent this very head back. A new hand-over loops,
        # unless the reason is transient.
        back = self.newest_back(n)
        if back and back[0][4] == sha and not back[1].startswith(TRANSIENT_BACK):
            return act("LAND", f"the bot sent this head back: {back[1] or 'no reason'}")
        for row in self.handovers(n):
            if self.commit_ok(row[4]) and self.own_patch_id(row[4]) == head_pid:
                self.facts[n]["task"] = row[1]
                return act("HANDOVER", f"verified at {vsha[:12]}, tier {tier}, earlier hand-over by {row[3]}")
        return act("REQUEUE", f"verified at {vsha[:12]}, tier {tier}, no earlier hand-over at this patch-id")

    # -- LBB-3b: the acts of `on` (task 4410) --

    def freeze_now(self) -> bool:
        """A fresh read of release_freeze.sh before each act. A run can reach a window."""
        self.frozen = None
        return self.is_frozen()

    def append_line(self, name: str, line: str) -> bool:
        """The one writer of the sweeper's box lines: one whole line, appended."""
        try:
            self.lanes.mkdir(parents=True, exist_ok=True)
            with open(self.lanes / name, "a", encoding="utf-8", newline="") as f:
                f.write(line if line.endswith("\n") else line + "\n")
        except OSError:
            return False
        return True

    def task_of(self, pr: dict[str, Any]) -> str:
        """The task number of a PR: its newest hand-over row, else ``task N`` in the
        title, then in the body. Else ``-``."""
        n = pr.get("number")
        for row in reversed(self.handovers(n) if isinstance(n, int) else []):
            if row[1].isdigit() and row[1].isascii():
                return row[1]
        for text in (pr.get("title") or "", pr.get("body") or ""):
            m = TASK_NUM_RE.search(text)
            if m:
                return m.group(1)
        return "-"

    def noted_before(self, n: int, sha: str, kind: str) -> str | None:
        """The time of a done act of *kind* for this head in the last NOTE_REPEAT_S."""
        for line in reversed(self.read_lines("landing-sweeper.tsv")):
            f = line.rstrip("\r").split("\t")
            if len(f) != 5 or f[1] != str(n) or f[2] != sha or f[3] != kind or "(done:" not in f[4]:
                continue
            t = parse_time(f[0])
            if t and (self.now - t).total_seconds() < NOTE_REPEAT_S:
                return f[0]
        return None

    def head_moved(self, n: int, sha: str) -> str | None:
        """A fresh read of the head right before a hand-over. None when it holds.

        One read: ``gh pr view N --json headRefOid,commits``. It also checks the
        24-hour rule of rule 1 again, on the fresh commits.
        """
        rc, out = self.gh_("pr", "view", str(n), "--json", "headRefOid,commits")
        if rc != 0:
            return "cannot read the head again"
        try:
            data = json.loads(out)
            head = data.get("headRefOid") or ""
            commits = data.get("commits") or []
            pushed = parse_time(commits[-1].get("committedDate")) if commits else None
        except (ValueError, AttributeError, TypeError):
            return "cannot read the head again"
        if head != sha:
            return "the head moved"
        if pushed is not None and (dt.datetime.now(dt.UTC) - pushed).total_seconds() < 24 * HOUR:
            return "last commit is less than 24 hours old"
        return None

    def act(self, pr: dict[str, Any], would: str, reason: str) -> str:
        """Do the act of *would* for *pr*, in mode `on` only. Returns "done: ..." or
        "not done: ...". Every failure is a "not done", never a raise."""
        n = pr.get("number")
        sha = pr.get("headRefOid") or ""
        head = pr.get("headRefName") or ""
        author = (pr.get("author") or {}).get("login") or ""
        # The exclusions of rule 1, once more, right before a write.
        if author == "ishaanpilar" or head.startswith(("ishaan-", "auto-revert/")) or PROTECTED_HEAD_RE.match(head):
            return "not done: the sweeper never touches this branch"
        if not isinstance(n, int) or not SHA40_RE.fullmatch(sha):
            return "not done: no PR number or head sha"
        if would == "CLOSE":
            return "not done: report only, LBB-3d"
        if would in ("UPDATE", "HANDOVER") and self.started is not None \
                and self.clock() - self.started > RUN_TIME_BUDGET_S:
            return f"not done: the run time budget of {RUN_TIME_BUDGET_S} s is used"
        if would == "UPDATE" and self.updates >= UPDATE_BUDGET:
            return f"not done: the update budget of {UPDATE_BUDGET} for this run is used"
        if self.freeze_now():
            return "not done: release freeze"
        facts = self.facts.get(n, {})
        if would == "UPDATE":
            rc, _ = self.gh_("api", "-X", "PUT", f"repos/{{owner}}/{{repo}}/pulls/{n}/update-branch",
                             "-f", f"expected_head_sha={sha}")
            if rc != 0:
                return f"not done: update-branch exit {rc}"
            # The budget counts CI runs, and only a call that worked starts one.
            self.updates += 1
            return "done: update-branch asked"
        if would == "REQUEUE":
            row = "\t".join(["REQUEUE", str(n), self.task_of(pr), LANE, clean(reason)])
            return "done: REQUEUE line" if self.append_line("merge-queue.tsv", row) else "not done: merge-queue.tsv"
        if would == "HANDOVER":
            task, tier = facts.get("task") or "", facts.get("tier") or ""
            if not (task.isdigit() and task.isascii()) or tier not in ("LOW", "STANDARD"):
                return "not done: no task number or tier for hand_over.sh"
            moved = self.head_moved(n, sha)
            if moved:
                return f"not done: {moved}"
            env = {k: v for k, v in os.environ.items() if k != "METORITE_RUN_ID"}
            env.update(HAND_OVER_LANE=LANE, HAND_OVER_TIMEOUT=str(HANDOVER_TIMEOUT_S))
            rc, _ = self._run([*self.handover_cmd, str(n), task, tier, clean(f"landing sweeper: {reason}")],
                              self.src, env=env, timeout=HANDOVER_TIMEOUT_S + 60)
            return "done: hand_over.sh exit 0" if rc == 0 else f"not done: hand_over.sh exit {rc}"
        if would in ("LAND", "ASK"):
            when = self.noted_before(n, sha, would)
            if when:
                return f"not done: a NOTE for this head went out at {when}"
            hhmm = dt.datetime.now(dt.UTC).strftime("%H:%M")
            note = (f"NOTE\t{LANE}\t{hhmm} UTC: FOR {DISPATCHER}: {would} PR {n} "
                    f"({clean(pr.get('title'), 120)}): {clean(reason)}")
            return "done: NOTE in merge-queue.log" if self.append_line("merge-queue.log", note) \
                else "not done: merge-queue.log"
        return "not done: no act for this verdict"

    # -- the run --

    def run(self) -> int:
        """One run, under the run lock. A held lock ends the run with exit 0."""
        if fcntl is None:
            return self._run_once()
        try:
            self.lanes.mkdir(parents=True, exist_ok=True)
            fh = open(self.lanes / "landing-sweeper.lock", "a", encoding="utf-8")  # noqa: SIM115 - held for the run
        except OSError:
            log("cannot open the run lock: no report this run")
            return 0
        try:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                log("another run holds the lock: no report this run")
                return 0
            return self._run_once()
        finally:
            fh.close()

    def _run_once(self) -> int:
        if self.started is None:
            self.started = self.clock()
        if not self.ensure_clone():
            log("cannot make or fetch the clone: no report this run")
            return 0
        rc, out = self.gh_("pr", "list", "--state", "open", "--limit", "300", "--json", GH_FIELDS)
        if rc != 0:
            log("gh pr list failed: no report this run")
            return 0
        try:
            prs = json.loads(out)
            if not isinstance(prs, list):
                raise ValueError
            prs = [p for p in prs if isinstance(p, dict) and isinstance(p.get("number"), int)]
        except ValueError:
            log("the answer of gh pr list did not parse: no report this run")
            return 0
        self.open_prs = prs
        stamp = self.now.strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = []
        acted = 0
        try:
            for pr in prs:
                others = {p.get("baseRefName") or "" for p in prs if p is not pr}
                would, reason = self.classify(pr, others)
                reason = clean(reason, REASON_CUT)
                text = reason
                if self.mode == "on" and would in ACT_KINDS:
                    result = self.act(pr, would, reason)
                    acted += result.startswith("done")
                    # After the cut, so the dedupe of noted_before always sees the result.
                    text = f"{reason} ({clean(result, 120)})"
                line = f"{stamp}\t{pr['number']}\t{clean(pr.get('headRefOid'), 64)}\t{would}\t{text}\n"
                if self.mode == "on":
                    # LBB-3b: an act is on the record at once, before the next PR.
                    self.append_line("landing-sweeper.tsv", line)
                else:
                    lines.append(line)
        except RunEnd as e:
            log(f"{e}: no report this run")
            return 0
        if self.mode == "on":
            log(f"on: {len(prs)} open PR(s), {acted} act(s), {self.updates} update(s)")
            return 0
        self.lanes.mkdir(parents=True, exist_ok=True)
        with open(self.lanes / "landing-sweeper.tsv", "a", encoding="utf-8", newline="") as f:
            f.writelines(lines)
        log(f"dry report: {len(lines)} open PR(s)")
        return 0


def main(env: dict[str, str] | None = None) -> int:
    env = dict(os.environ if env is None else env)
    mode = (env.get("LANDING_SWEEPER_MODE") or "off").strip()
    if mode == "off":
        return 0
    if mode not in ("dry", "on"):
        log(f"LANDING_SWEEPER_MODE={mode!r} is not a mode of the sweeper: read as off")
        return 0
    try:
        return Sweeper(env, mode).run()
    except Exception as e:  # fails safe: a defect must never reach a GitHub write
        log(f"unexpected {type(e).__name__}: no report this run")
        return 0


if __name__ == "__main__":
    sys.exit(main())
