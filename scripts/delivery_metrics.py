#!/usr/bin/env python3
"""CIV-10: the weekly delivery metrics. Read-only, stdlib only.

Prints ONE JSON object. Every GitHub read goes through gh_json(), which runs
`gh api <path>`. A failing call gives the metric as null and adds a line to
`errors`. It never crashes the run.

    python3 scripts/delivery_metrics.py --days 7 --compare prev.json --out now.json

Metrics that need Metorite (the owner queue, stale holds) are NOT here. The
command .claude/commands/delivery-review.md reads them through the MCP.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from batch_verdict import verdict as batch_verdict  # scripts/batch_verdict.py

REPO = "Hathi-Labs/Metorite"
PR_WORKFLOW = "pr-check.yml"
# deploy.yml triggers on `push` to branch `main`: that run is the batch.
BATCH_WORKFLOW = "deploy.yml"
ROOT = Path(__file__).resolve().parents[1]
DURATIONS = ROOT / ".test_durations"
CALL_TIMEOUT_S = 60
RETRY_TIMEOUT_S = 180   # the second and last try of a read
MAX_RUNS = 5000         # a safety limit per run list, not a sample size
LIST_LIMIT = 1000       # GitHub serves no more results for one query
JOBS_SAMPLE = 300       # pr-check runs whose jobs are read, spread over the window
JOBS_WORKERS = 6
# The weekly session stops a command after 10 minutes, and then it has no JSON at
# all. So the script ends by itself: no jobs read starts after JOBS_END_S, and
# every read ends by END_S.
JOBS_END_S = 400
END_S = 540
COPIED_JOB_S = 60       # a rerun copies the jobs that passed: they start before they are created
RED = ("failure", "timed_out")
DONE = ("success", "failure", "timed_out")


def gh_json(path: str, timeout: float = CALL_TIMEOUT_S):
    """The ONLY GitHub read. Tests monkeypatch it."""
    res = subprocess.run(
        ["gh", "api", path],
        capture_output=True, text=True, timeout=timeout, encoding="utf-8",
    )
    if res.returncode != 0:
        raise RuntimeError((res.stderr or "gh api failed").strip()[:200])
    return json.loads(res.stdout)


class OutOfTime(RuntimeError):
    """The time of the script ended before this read."""


class Reader:
    """Every read of `collect` goes through here: one more try with a longer
    limit, and no read past the end. The busiest hour of the week is also the
    hour in which GitHub is slow, so a first timeout must not drop that hour
    from the numbers (task 5755)."""

    def __init__(self, gh):
        self.gh, self.begin = gh, time.monotonic()

    def left(self, end):
        return self.begin + end - time.monotonic()

    def __call__(self, path):
        for limit in (CALL_TIMEOUT_S, RETRY_TIMEOUT_S):
            left = self.left(END_S)
            if left <= 0:
                raise OutOfTime(f"not read, the script ends after {END_S} s")
            try:
                return self.gh(path, timeout=min(limit, left))
            except Exception as e:
                last = e
        raise last


def _t(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _p90(vals):
    s = sorted(vals)
    return s[max(0, math.ceil(0.9 * len(s)) - 1)]  # nearest rank


def _stats(vals, scale=1.0):
    vals = [v / scale for v in vals]
    return {"median_min": round(statistics.median(vals), 2),
            "p90_min": round(_p90(vals), 2)}


def _run_minutes(run):
    return (_t(run["updated_at"]) - _t(run["run_started_at"])).total_seconds() / 60


LIVE_RUNS = 30  # queued and in-progress runs whose jobs are read for the queue wait, per state


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch_runs(gh, workflow, extra, start, now, max_runs, trunc=None):
    """The runs of one workflow from `start` to `now`, newest first, in every
    status, and the time from which the list is complete.

    One list for each day, because GitHub serves at most LIST_LIMIT results for
    one query. No `status` in the query: `status=completed` left out 2 of 105
    finished batches (task 5755). `max_runs` counts the finished runs only, so a
    backlog of queued runs cannot fill it (verifier finding, 2026-11-07). A list
    that stops early adds a note to `trunc`, and the returned time is then later
    than `start`."""
    runs, end = {}, now
    while end > start:
        begin = max(start, end - timedelta(days=1))
        page, served = 1, 0
        while True:
            batch = gh(f"repos/{REPO}/actions/workflows/{workflow}/runs?per_page=100"
                       f"&created={_iso(begin)}..{_iso(end)}&page={page}{extra}").get("workflow_runs", [])
            for r in batch:
                runs.setdefault(r["id"], r)  # two days share the second between them
            served += len(batch)
            full = sum(r.get("status") == "completed" for r in runs.values()) >= max_runs
            if full or served >= LIST_LIMIT or len(batch) < 100:
                break
            page += 1
        if full or served >= LIST_LIMIT:
            out, done = [], 0
            for r in runs.values():
                out.append(r)
                done += r.get("status") == "completed"
                if done == max_runs:
                    break
            since = max(start, min(_t(r["created_at"]) for r in out))
            if trunc is not None:
                why = f"at least {max_runs} finished runs" if full else f"{LIST_LIMIT} runs in one day"
                trunc.append(f"{workflow}: {why} in the window, read from {_iso(since)} only")
            return out, since
        end = begin
    return list(runs.values()), start


def _span(since, now):
    return {"from": _iso(since), "to": _iso(now)}


def _sample(runs, n):
    """At most `n` runs, spread evenly over the list, so each hour has its share."""
    if len(runs) <= n:
        return list(runs)
    return [runs[i * len(runs) // n] for i in range(n)]


def _spread_order(runs):
    """The same runs in an order whose every beginning is even over the list
    (bit reversal: first, middle, quarters). When the time ends, the runs that
    were read still stand for the whole window."""
    width = len(runs).bit_length()
    return [runs[i] for i in sorted(range(len(runs)), key=lambda i: int(f"{i:0{width}b}"[::-1], 2))]


def _finished(runs):
    return [r for r in runs if r.get("status") == "completed"
            and r.get("conclusion") in DONE and r.get("run_started_at")]


def _jobs(gh, runs, errors, what):
    """One jobs call per run, JOBS_WORKERS at a time. A run whose two tries
    fail is logged and skipped. After JOBS_END_S no new read starts, and one
    note says how many runs of `what` are missing. Returns the jobs by run id,
    and the runs that the time left out."""

    def read(r):
        if gh.left(JOBS_END_S) <= 0:
            return None, "late"
        try:
            path = f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page=100"
            return gh(path).get("jobs", []), None
        except OutOfTime:
            return None, "late"
        except Exception as e:
            return None, f"jobs of run {r['id']}: {e}"

    out, late = {}, []
    with ThreadPoolExecutor(JOBS_WORKERS) as pool:
        for r, (jobs, err) in zip(runs, pool.map(read, runs), strict=True):
            if err == "late":
                late.append(r)
            elif err:
                errors.append(err)
            else:
                out[r["id"]] = jobs
    if late:
        errors.append(f"jobs of {what}: {len(late)} of {len(runs)} runs not read, the time ended")
    return out, late


def _pr_check(pr_runs, jobs):
    if not pr_runs:
        return {"runs": 0, "median_min": None, "p90_min": None,
                "red_rate": None, "top_failing_jobs": []}
    red = [r for r in pr_runs if r["conclusion"] in RED]
    names = Counter()
    for r in red:
        for j in jobs.get(r["id"], []):
            if j.get("conclusion") in RED:
                names[j["name"]] += 1
    top = sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    return {"runs": len(pr_runs),
            **_stats([_run_minutes(r) for r in pr_runs]),
            "red_rate": round(len(red) / len(pr_runs), 4),
            "top_failing_jobs": [{"name": n, "count": c} for n, c in top]}


def _queue_wait(jobs, now=None):
    """Seconds from job creation to start. A job that has not started yet waits
    until `now`: the longest waits are the ones still in the queue, and leaving
    them out would bias the p90 low. A small negative value is clock skew and
    counts as 0. A large one is a job that a rerun copied, and it is left out."""
    now = now or datetime.now(UTC)
    waits = []
    for js in jobs.values():
        for j in js:
            if not j.get("created_at"):
                continue
            if j.get("started_at"):
                end = _t(j["started_at"])
                if (_t(j["created_at"]) - end).total_seconds() > COPIED_JOB_S:
                    continue  # it ran in an earlier attempt, so it did not wait here
            elif j.get("status") in ("queued", "waiting", "pending"):
                end = now
            else:
                continue
            waits.append(max(0.0, (end - _t(j["created_at"])).total_seconds()))
    if not waits:
        return {"jobs": 0, "median_min": None, "p90_min": None, "max_min": None}
    return {"jobs": len(waits), **_stats(waits, 60.0), "max_min": round(max(waits) / 60, 2)}


# CIV-30b: the verdict of a batch run is its unit batch JOB, not the run. A
# run is red when only `mark-green` failed. `collect` reads the jobs of each
# batch run and puts the verdict in the key UNIT_BATCH: `success`, `failure`
# or None. None is not green and not red (fail closed).
UNIT_BATCH = "unit_batch"


def _batch_red(run):
    return run.get(UNIT_BATCH) == "failure"


def _batch_green(run):
    return run.get(UNIT_BATCH) == "success"


def _with_verdicts(gh, runs, since, errors):
    """Put the unit batch verdict on each run. A failed jobs read gives None.

    Returns the runs, the time from which they are complete, and the number of
    failed jobs reads. The reads go from new to old, so when the time ends the old runs are missing. Those days
    then leave the span: a day with no verdict must not read as a green day."""
    jobs, late = _jobs(gh, runs, errors, "the main batches")
    if late:
        since = max(_t(r["created_at"]) for r in late) + timedelta(seconds=1)
        runs = [r for r in runs if _t(r["created_at"]) >= since]
        if not runs:
            raise OutOfTime("no batch was read before the time ended")
    for r in runs:
        r[UNIT_BATCH] = batch_verdict(jobs[r["id"]]) if r["id"] in jobs else None
    unread = sum(r["id"] not in jobs for r in runs)
    if unread and unread == len(runs):
        raise RuntimeError("the jobs of no batch were read")
    return runs, since, unread


def _need_every_batch(unread):
    """One unknown batch can hide a red stretch, or make it longer."""
    if unread:
        raise RuntimeError(f"the jobs of {unread} batch runs were not read")


def _wait_of(sample, jobs, live_jobs, now):
    if sample and not jobs:
        raise RuntimeError("no jobs of a finished run were read")
    return {**_queue_wait({**jobs, **live_jobs}, now), "runs_read": len(jobs) + len(live_jobs)}


def _batch_main(runs):
    if not runs:
        return {"runs": 0, "median_min": None, "p90_min": None, "red_rate": None,
                "no_verdict": 0}
    judged = [r for r in runs if r.get(UNIT_BATCH) in ("success", "failure")]
    red = sum(1 for r in judged if _batch_red(r))
    return {"runs": len(runs), **_stats([_run_minutes(r) for r in runs]),
            "red_rate": round(red / len(judged), 4) if judged else None,
            "no_verdict": len(runs) - len(judged)}


def _selection_misses(gh, batch_runs, pr_runs):
    """Count red main batches whose PR run was green.

    A squash merge gives main a NEW sha, so the PR run never shares it. For
    each red batch we ask `commits/<sha>/pulls` for the merged PR, take its
    head sha, and find the newest pr-check run of that head sha in the window.
    Green PR run + red batch = a miss. A batch with no PR or no PR run in the
    window is "unmatched": it is not counted as a miss.
    """
    red = [r for r in batch_runs if _batch_red(r)]
    by_sha = {}
    for r in sorted(pr_runs, key=lambda r: r["run_started_at"]):
        by_sha[r["head_sha"]] = r  # newest wins
    matched = misses = 0
    for r in red:
        pulls = gh(f"repos/{REPO}/commits/{r['head_sha']}/pulls")
        if not pulls:
            continue
        pr_run = by_sha.get(pulls[0]["head"]["sha"])
        if pr_run is None:
            continue
        matched += 1
        if pr_run["conclusion"] == "success":
            misses += 1
    return {"batch_red_after_pr_green": misses, "red_batches": len(red), "matched": matched}


SLOTS = ((5, 30), (13, 30), (21, 30))  # release slots, UTC (D194)
SLOT_GRACE_MIN = 45
MERGED_PAGES = 10


def _is_revert(pr):
    body = pr.get("body") or ""
    return (str(pr.get("title") or "").startswith("Revert ")
            or "This reverts commit" in body or "Auto-Revert:" in body)


def _merged_prs(gh, start, trunc=None):
    """Merged PRs of the window, newest update first, read from closed PRs.

    A read that uses every page without reaching the window start notes it in
    `trunc`, so a short count never looks complete (verifier, 2026-11-12)."""
    out = []
    for page in range(1, MERGED_PAGES + 1):
        batch = gh(f"repos/{REPO}/pulls?state=closed&sort=updated&direction=desc"
                   f"&per_page=100&page={page}")
        if not batch:
            break
        out += [p for p in batch if p.get("merged_at") and _t(p["merged_at"]) >= start]
        if all(_t(p["updated_at"]) < start for p in batch):
            break
    else:
        if trunc is not None:
            trunc.append(f"quality.merged_prs: the cap of {MERGED_PAGES} pages ended the read")
    return out


def _red_main_minutes_per_day(batch, start, now, days):
    """Red stretches: from a red batch's completion to the next green batch's
    completion, clipped to the window. A run before the window is not read, so
    a stretch that began earlier counts only from the first run inside it.

    `start` is the time from which the batch list is complete, and `days` is the
    length of that span. Red and green are the unit batch verdict, not the run (CIV-30b). Only a
    green batch ends a stretch. A run with no verdict (cancelled, skipped, or
    no suite job) says nothing about main, so it is ignored. With no batch
    run at all the number is no data, not a zero (verifier, 2026-11-12)."""
    if not batch:
        raise ValueError("no batch run on main in the window")
    red_since, total = None, 0.0
    for r in sorted(batch, key=lambda r: r["updated_at"]):
        done = _t(r["updated_at"])
        if _batch_red(r):
            if red_since is None:
                red_since = done
        elif _batch_green(r) and red_since is not None:
            total += (min(done, now) - max(red_since, start)).total_seconds() / 60
            red_since = None
    if red_since is not None:
        total += (now - max(red_since, start)).total_seconds() / 60
    return round(max(total, 0.0) / days, 2)


def _in_slot(run):
    t = _t(run["run_started_at"])
    for h, m in SLOTS:
        slot = t.replace(hour=h, minute=m, second=0)
        if timedelta(0) <= t - slot <= timedelta(minutes=SLOT_GRACE_MIN):
            return True
    return False


def _hotfix_ids(gh, start, now, max_runs, trunc):
    runs, _ = _fetch_runs(gh, BATCH_WORKFLOW, "&event=workflow_dispatch", start, now, max_runs, trunc=trunc)
    return [r["id"] for r in runs if r.get("status") == "completed" and r.get("run_started_at") and not _in_slot(r)]


def _slowest(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    files = Counter()
    for test_id, sec in data.items():
        files[test_id.split("::", 1)[0]] += sec
    top = sorted(files.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    return [{"file": f, "seconds": round(s, 2)} for f, s in top]


def _open_prs(gh, now):
    """Open, non-draft PRs with their age in days. One paging loop serves both keys."""
    out, page = [], 1
    while page <= 5:
        batch = gh(f"repos/{REPO}/pulls?state=open&per_page=100&page={page}")
        if not batch:
            break
        for p in batch:
            age = (now - _t(p["created_at"])).total_seconds() / 86400
            out.append({"number": p["number"], "title": p["title"], "age": age,
                        "draft": bool(p.get("draft"))})
        page += 1
    return out


def _old_prs(gh, now):
    out = [{"number": p["number"], "title": p["title"], "age_days": round(p["age"], 2)}
           for p in _open_prs(gh, now) if p["age"] > 2]
    return sorted(out, key=lambda p: -p["age_days"])


def _built_not_live(gh, now):
    prs = [p for p in _open_prs(gh, now) if not p["draft"]]
    over = [{"number": p["number"], "title": p["title"], "age_days": round(p["age"], 2)}
            for p in prs if p["age"] > 1]
    over.sort(key=lambda p: -p["age_days"])
    oldest = round(max((p["age"] for p in prs), default=0.0), 2)
    return {"open_prs": len(prs), "over_24h": over, "oldest_days": oldest}


def collect(gh, days=7, max_runs=MAX_RUNS, now=None, durations=None):
    now = now or datetime.now(UTC)
    gh = Reader(gh)
    start = now - timedelta(days=days)
    errors: list[str] = []
    out: dict = {"generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "days": days}

    def guard(key, fn, into=None, label=None):
        target = out if into is None else into
        try:
            target[key] = fn()
        except Exception as e:
            target[key] = None
            errors.append(f"{label or key}: {e}")

    trunc: list[str] = []
    # The batches first: when the time ends, the red time of main must be whole.
    batch = None
    try:
        pushes, listed = _fetch_runs(gh, BATCH_WORKFLOW, "&event=push&branch=main", start, now, max_runs,
                                     trunc=trunc)
        batch, batch_since, unread = _with_verdicts(gh, _finished(pushes), listed, errors)
    except Exception as e:
        errors.append(f"batch_main: {e}")
    if batch is not None:
        guard("batch_main", lambda: {**_batch_main(batch), **_span(batch_since, now)})
    else:
        out["batch_main"] = None

    pr_runs = None
    try:
        pr_all, pr_since = _fetch_runs(gh, PR_WORKFLOW, "&event=pull_request", start, now, max_runs, trunc=trunc)
        pr_runs = _finished(pr_all)
    except Exception as e:
        errors.append(f"pr_check runs: {e}")
    jobs = {}
    if pr_runs is not None:
        # The jobs calls are the slow part. The queue wait takes an even sample
        # of the whole window, and never extra red runs: they would bias it.
        # The failing jobs take an even sample of the red runs.
        sample = _sample(pr_runs, JOBS_SAMPLE)
        red = _sample([r for r in pr_runs if r["conclusion"] in RED], JOBS_SAMPLE)
        seen = {r["id"] for r in sample}
        # Runs that wait or run now go first: their queued jobs are the longest waits.
        live = []
        for st in ("queued", "in_progress"):
            live += [r for r in pr_all if r.get("status") == st][:LIVE_RUNS]
        live_jobs, _ = _jobs(gh, live, errors, "the pr-check runs that wait or run")
        reads = _spread_order(sample + [r for r in red if r["id"] not in seen])
        all_jobs, _ = _jobs(gh, reads, errors, "pr-check")
        jobs = {i: j for i, j in all_jobs.items() if i in seen}
        red_jobs = {r["id"]: all_jobs[r["id"]] for r in red if r["id"] in all_jobs}
        guard("pr_check", lambda: {**_pr_check(pr_runs, red_jobs), "red_runs_read": len(red_jobs),
                                   **_span(pr_since, now)})
        guard("queue_wait", lambda: {**_wait_of(sample, jobs, live_jobs, now), **_span(pr_since, now)})
    else:
        out["pr_check"] = out["queue_wait"] = None

    guard("slowest_tests", lambda: _slowest(durations or DURATIONS))
    guard("open_prs_older_than_2d", lambda: _old_prs(gh, now))
    guard("built_not_live", lambda: _built_not_live(gh, now))
    if batch is not None and pr_runs is not None:
        def misses():
            _need_every_batch(unread)
            return _selection_misses(gh, batch, pr_runs)

        guard("selection_misses", misses)
    else:
        out["selection_misses"] = None
        errors.append("selection_misses: needs both the pr-check and batch runs")
    q: dict = {}
    out["quality"] = q

    def qguard(key, fn):
        guard(key, fn, into=q, label=f"quality.{key}")

    merged: dict = {}

    def read_merged():
        merged["prs"] = _merged_prs(gh, start, trunc)
        return len(merged["prs"])

    qguard("merged_prs", read_merged)
    q["reverts"] = sum(1 for p in merged["prs"] if _is_revert(p)) if "prs" in merged else None
    q["revert_share"] = round(q["reverts"] / q["merged_prs"], 4) if q["merged_prs"] else None
    if batch is not None:
        # Over the span that the list covers. A short list divided by the whole
        # window read as a quiet week (175 for a real 293, task 5755).
        covered = max((now - batch_since).total_seconds() / 86400, 1 / 24)

        def red_minutes():
            _need_every_batch(unread)
            return _red_main_minutes_per_day(batch, batch_since, now, covered)

        qguard("red_main_minutes_per_day", red_minutes)
    else:
        q["red_main_minutes_per_day"] = None
        errors.append("quality.red_main_minutes_per_day: needs the batch runs")
    ids: dict = {}

    def read_hotfix():
        ids["ids"] = _hotfix_ids(gh, start, now, max_runs, trunc)
        return len(ids["ids"])

    qguard("hotfix_releases", read_hotfix)
    q["hotfix_run_ids"] = ids.get("ids")
    q["selection_misses"] = "selection_misses.batch_red_after_pr_green"  # not counted twice
    out["truncated"] = trunc
    out["errors"] = errors
    return out


def compute_delta(cur, prev):
    """This week minus last week, for every numeric leaf found in both."""
    delta = {}
    for k, v in cur.items():
        pv = prev.get(k) if isinstance(prev, dict) else None
        if isinstance(v, dict) and isinstance(pv, dict):
            sub = compute_delta(v, pv)
            if sub:
                delta[k] = sub
        elif (isinstance(v, (int, float)) and not isinstance(v, bool)
              and isinstance(pv, (int, float)) and not isinstance(pv, bool)):
            delta[k] = round(v - pv, 4)
    return delta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--out")
    ap.add_argument("--compare")
    ap.add_argument("--max-runs", type=int, default=MAX_RUNS)
    a = ap.parse_args(argv)
    res = collect(gh_json, days=a.days, max_runs=a.max_runs)
    if a.compare:
        try:
            prev = json.loads(Path(a.compare).read_text(encoding="utf-8"))
            res["delta"] = compute_delta({k: v for k, v in res.items() if k not in ("days", "errors")}, prev)
        except Exception as e:
            res["delta"] = None
            res["errors"].append(f"compare: {e}")
    text = json.dumps(res, indent=2)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
