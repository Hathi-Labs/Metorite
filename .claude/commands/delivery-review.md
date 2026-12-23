---
description: Weekly delivery review (CIV-10). Measure CI and the workflow, post one report task, and open one fix task for each item over its threshold.
argument-hint: ""
---

# /delivery-review — the weekly check on delivery speed

Owner directive, 2026-11-04: "constantly revisit the complete development
workflow and CI/CD workflow so that we maintain the velocity of development".
A box user timer starts this command each Monday at 07:00 UTC as a headless
session with the Metorite MCP. `project-docs/specs/ci_velocity.md` (CIV-10)
owns it. The CI model is there too: the PR tier, the batch on main, the release.

Argument: `$ARGUMENTS` (default: 7 days).

## Thresholds

An item over its threshold gets one fix task. The owner may change a number.
Change it here and nowhere else.

| Metric key | Threshold | Why this number |
|---|---|---|
| `pr_check.p90_min` | over 30 | A PR must finish inside one coffee break. CIV-3 aims at 15 min. |
| `pr_check.red_rate` | over 0.20 | One red PR run in five wastes a rerun and a context switch. |
| `queue_wait.p90_min` | over 20 | A job that waits for a runner is idle time, not test time. |
| `batch_main.median_min` | over 60 | The full suite must fit inside a release window (D194). |
| `selection_misses.batch_red_after_pr_green` | over 0 | A miss means the PR selection skipped a test it needed. |
| `quality.revert_share` | over 0.05 | Reverts show that a fast merge let a fault in (D218). |
| `quality.red_main_minutes_per_day` | over 120 | Main that stays red blocks every release slot. |
| `quality.hotfix_releases` | over 0 | A release outside a slot needs a reason in the report. |
| `slowest_tests[].seconds` | over 180 for any file | One slow file sets the floor of the batch time. |
| Owner queue, oldest item | over 3 days | The owner wait is the biggest delay that CI cannot fix. |
| Stale hold | any hold stale over 2 hours | A stale hold blocks a task that nobody works. |
| `open_prs_older_than_2d` | any PR older than 2 days | Long branches cause collisions (root `CLAUDE.md` §4). |
| `built_not_live.open_prs` | over 30 | Built is not done. Done means live (owner directive land before build, 2026-11-26, rule 6). A long queue of open PRs is work that no customer can use. |
| `built_not_live.oldest_days` | over 5 | The oldest open PR shows how long built work waits to go live (same directive). |

## The rollback rule (D218)

When `quality.revert_share` stays over 0.05 in this report and in the one
before it, open one fix task. The task returns the merge bot to the strict
gate for the area that broke. The strict gate re-tests after each merge of
main. Name the area and the reverted pull requests in the task.

## Rules for the headless session

1. Use only these tools. Use Bash for the one `scripts/delivery_metrics.py`
   command of step 1. Use Read and Write for the two `/tmp/delivery_*.json`
   files. Use the Metorite tools that read tasks and create a task.
   The script makes all GitHub calls, and it only reads. The session makes no
   `gh` call.
2. Never cancel or rerun a GitHub run. Never merge. Never push.
3. Never write to a task that you did not create. Create only the report task
   and the fix tasks of step 4.
4. Write all prose in Simplified Technical English (`docs/style_ste.md`).
   Use at most 20 words in a sentence, no semicolon, and the active voice.
5. A metric that is `null` is not a pass. Report it as "no data" and copy its
   line from `errors`. Do not open a fix task for it.

## Steps

### 1. Measure CI

Find the last report. Call `search_tasks` with "Delivery review" in project
Developer Workflow, take the newest report task, and read its description. The
last JSON sits there in a fenced `json` block. Write it to
`/tmp/delivery_prev.json` with the Write tool. If no report task exists, run
the command without `--compare`.

```bash
python3 scripts/delivery_metrics.py --days 7 --compare /tmp/delivery_prev.json --out /tmp/delivery_now.json
```

Give the command a timeout of 10 minutes. It takes about 3 minutes. It reads
every run of the week, and the jobs of an even sample of 300 pr-check runs.

The script prints one JSON object. Its keys:

- `pr_check`: `runs`, `median_min`, `p90_min`, `red_rate`, `top_failing_jobs`
  (name and count over the red runs that were read) and `red_runs_read`.
- `queue_wait`: `jobs`, `median_min`, `p90_min`, `max_min`, `runs_read`.
- `pr_check`, `queue_wait` and `batch_main` also hold `from` and `to`: the span
  that the numbers cover. When `from` is later than 7 days ago, say so in the
  report. `red_main_minutes_per_day` uses the span of `batch_main`.
- `batch_main`: `runs`, `median_min`, `p90_min`, `red_rate`, `no_verdict`. It
  counts the `deploy.yml` runs with event push on `main`. Red and green come
  from the unit batch job of each run, not from the run (CIV-30b). So a run
  that is red only because `mark-green` failed is a green batch. `no_verdict`
  counts the runs with no unit batch verdict. `red_rate`, `selection_misses`
  and `red_main_minutes_per_day` do not count them as green.
- `selection_misses`: `batch_red_after_pr_green`, `red_batches`, `matched`.
- `quality`: `merged_prs`, `reverts`, `revert_share`, `red_main_minutes_per_day`,
  `hotfix_releases`, `hotfix_run_ids`. `selection_misses` in this block only
  points to the top-level `selection_misses`.
- `slowest_tests`: the 10 slowest files, with `seconds`.
- `open_prs_older_than_2d`: `number`, `title`, `age_days`.
- `built_not_live`: `open_prs` (open PRs that are not drafts), `over_24h`
  (each such PR older than 24 hours: `number`, `title`, `age_days`, oldest
  first) and `oldest_days`.
- `delta`: this week minus last week, for every number. It exists only with
  `--compare`.
- `truncated`: a note for each list that a limit cut short. The note of a run
  list gives the time from which it is complete.
- `errors`: the calls that failed. A metric that needs all of a failed list is
  `null`. One unread batch makes `red_main_minutes_per_day` and
  `selection_misses` `null`. One unread pr-check run only makes the sample
  smaller: see `runs_read` and `red_runs_read`.
- A note "the time ended" in `errors` means that the numbers rest on fewer
  runs. For `batch_main`, `from` is then later.

### 2. Measure the Metorite items

Call the MCP. The script cannot do it.

- **Owner queue.** Find the task "Owner queue · the daily pass". Count its open
  items. Find the age of the oldest one in days.
- **Stale holds.** Call `list_tasks` for tasks In progress. Keep those with
  `held_by.stale` true. Note the task number and the hold age.
- **Waits on the owner.** Call `list_agent_runs` with `needs_agent` false and
  status awaiting. Count them, and note the oldest.

### 2b. Read the time lost by lane

`delivery_review.sh` puts the table "Time lost by lane" at the end of the
system prompt of this session. The lane keeper keeps the stop log
`~/lanes/lane-stops.tsv` (CIV-LIVE, task 4060). The table gives the hours of
each lane by cause, for the last 7 days, and a total. It has no threshold, so
it opens no fix task. If the table step failed, the prompt holds one line that
says so. Copy that line.

### 3. Compare with the thresholds

Build one table. Use one row for each line of the Thresholds table above.
Give the measured value, the delta from last week, and a verdict of ok, over or
no data.

### 4. Post the tasks

1. Create ONE report task in project Developer Workflow (id
   `519d9f0d-8dde-4910-b733-b4fa2ed3c2b9`). Title it `Delivery review YYYY-MM-DD`
   with today's date. Set its parent to epic task 1628 (id
   `ed3027f8-bf27-4f56-9a40-2c89141606d0`).
2. Put the comparison table and the deltas in its description. Then copy the
   table "Time lost by lane" from the system prompt as it is.
3. Add the full JSON of `/tmp/delivery_now.json` in a fenced `json` block at
   the end of the description. The next run reads it as its last week.
4. For each item over its threshold, create ONE fix task. Title it
   `Fix: <metric key> over <threshold>`. Set importance 2 and parent epic 1628.
   Put the measurement and the cause in the description. For a red rate, list
   `top_failing_jobs`.
5. Before each fix task, call `search_tasks` for its title. If an open task
   with the same title exists, skip it and say so in the report task.
6. Add a comment on the report task that lists the fix tasks you opened.

### 5. Stop

Finish the run. The report task is the only output the owner needs to read.
