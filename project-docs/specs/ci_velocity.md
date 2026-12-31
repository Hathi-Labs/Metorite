# CI velocity: the relevant tests per PR, the full suite once per batch (WS-CIV)

**Status:** ACTIVE (owner directive, 2026-11-04). Verified against code on
2026-11-04 (branch base `fb26ada52`, after a spec audit). CIV-1 and CIV-2 are
done. CIV-3 and CIV-7 are built on branch `civ3-pr-tier` (2026-11-05), and
they are done at merge. CIV-4, CIV-8 and CIV-9 are AGENT-SAFE.
CIV-4, CIV-4b, CIV-4c and CIV-13 are HIGH tier, because they change the deploy path.
CIV-6 is built (task 1634, PR open). CIV-4b merged on 2026-11-05 (task 1711). CIV-13 (D178) is BUILT on
2026-11-05: the home box starts the 21:30 release. The owner installs its timer.

CIV-4c is BUILT on 2026-11-07 (task 1736, branch `civ4c-r8-cover`).

CIV-21 (D194) is BUILT on 2026-11-07 (task 2210, branch
`civ21-three-releases-mt-06e30527`). Production releases three times a day,
at 05:30, 13:30 and 21:30 UTC. The owner installs the new timer.

**D218 (2026-11-12):** §8 adds the rule "merge to main as fast as we build".
Its slices are CIV-26 to CIV-38 (tasks 3051 to 3066). CIV-32 (task 3057) is BUILT
on 2026-11-13, branch `civ32-repair-retest-mt-924c7003`. A repair round runs the
failed files, the reach of the fix, and the reach of main's move (`gate-meta`).
§8.5 holds the state of each other slice. CIV-30, CIV-30c and CIV-33a to
CIV-33f are BUILT.

**The one gate of a release is BUILT on 2026-12-27** (task 6915, branch
`mt-1feed7b8-release-gate`). The section "One gate for a release" holds it.
**A shorter line for a release is BUILT on 2026-12-27** (task 6921, branch
`mt-6e9cd931-release-line`). The section "One line for each workflow file" holds it.

**CIV-4e-1 is BUILT on 2026-11-30** (task 4495, branch `civ4e-mt-58dbaa7c`).
The daily timing refresh can land again. The section CIV-4e holds the plan.
**CIV-4e-2 is BUILT on 2026-11-30** (task 4499, branch `civ4e2`). Each pr-check
unit shard runs 4 pytest-xdist workers, and each worker has its own R8 databases.
**The faster SAFETY floor is BUILT on 2026-12-24** (CIV-17, task 1988, branch
`mt-741d9bab-faster-safety`). The section CIV-17 holds the finding.
**CIV-9e is BUILT on 2026-12-23** (task 6590, branch `civ-r8-workers`). Each R8 shard
of a release runs 4 pytest-xdist workers too.
**CIV-4e-1c is BUILT on 2026-12-01** (task 4671, branch `refreshsrc-mt-092a981e`).
The refresh reads only a run of a merged PR. The scanner budget follows the run speed, against a fixed anchor.
**CIV-4e-5 is BUILT on 2026-11-30** (task 4501, branch `civ4e5-mt-58d0e879`).
The CIV-32 repair round now works across a merge of main.

**CIV-4e-4 is BUILT on 2026-12-02** (task 4500, branch `civ4e4-shard-files`).
Each shard of a FULL pr-check run collects only its own test files.

**CIV-30 is BUILT on 2026-11-13** (task 3055, branch
`civ30-green-pointer-mt-b1b2dd41`). HIGH tier. When the batch of a push
passes, it moves `green/main`. Each release slot ships that commit. §8.7
holds the design. A repair round after the verifier, on 2026-11-13, makes the
R8 guard read the lists of the release commit.

**CIV-30c is BUILT on 2026-11-14** (task 3121, branch `civ30c-mt-c746154d`).
HIGH tier. A green batch also puts the commit status `green/main` on its
commit, and a slot run picks at its slot, not before. §8.7 holds the change.

**CIV-30b is BUILT on 2026-12-01** (task 3079, branch `greenptr-mt-e7d2de52`).
STANDARD tier. The readers of the push batch read the unit batch job, not the
run. The hourly health check names a red main. §8.7 holds the change.

**CIV-31 is BUILT on 2026-11-14** (task 3056, branch
`civ31-auto-revert-mt-7191b0bd`). HIGH tier, and dark. The code default of
`AUTO_REVERT_MODE` is `off`. The unit file sets `dry` for the one-week dry
run (D218). It is not live until the orchestrator installs the unit. §8.8
holds the design. A review round on 2026-11-14 added the HIGH stop, the second
read of `main`, 3 runs per tree and the task `0` of the hand-over.

**CIV-31c is BUILT on 2026-11-14** (task 3228, branch `civ31c-mt-99515257`).
HIGH tier. It is the last code before `AUTO_REVERT_MODE=on`. The pass opens
the culprit's task again, and a pure revert PR verifies itself. §8.8 holds it.
Fix round 1 (same day): a guard hook and a check of the tool calls hold the
reopen to one task, and the merge bot holds a revert PR while the mode is not on.

**CIV-31d is BUILT on 2026-11-15** (task 3307, branch `civ31d-mt-b4984c11`).
HIGH tier. It is the last code before `AUTO_REVERT_MODE=on`. The guard fails
closed and checks the status, the mode has one reader, and one supervised
reopen comes before `on`. §8.8 holds it.

**CIV-31e is BUILT on 2026-11-15** (task 3359, branch `civ31e-mt-f772bcaf`).
The probe of the bisect and of the pass leaves out a failed test that is not
in the probed tree. So a commit before the culprit added the test is good, and
the revert tree passes. Stdout of `bisect_main.sh` holds only the answer line.
CIV-5 and §8.8 hold it.

**CIV-31f is BUILT on 2026-11-15** (task 3379, branch `civ31f-mt-c7e389ac`).
HIGH tier. It must merge before `on`. A probe that ran no test is not a pass.
The pass calls it `absent`. On a tip of `main`, `absent` goes to a person and is
never a fix. On the parent and the revert tree, it makes the case vacuous, and
a vacuous revert PR gets no `VERIFY: PASS` and no hand-over. The helper judges
each file, so a module-level skip is no longer absent. CIV-5 and §8.8 hold it.

**CIV-31g is BUILT on 2026-11-30** (task 3056, branch `civ31g-mt-7191b0bd`).
HIGH tier. The probe runs in a private loopback with Python 3.12, as CI does.
Before it, the bisect read a good commit as bad on the box. §8.8 holds it.

**CIV-31h is BUILT on 2026-11-30** (task 3389, branch `arskip-mt-c91d937a`).
HIGH tier, the fix round of an Opus verify (D218). The probe helper records
the outcome of each test, so a skipped test is no longer a pass. The revert commit states
only what the checks proved. A dry report shows a comment only when `on` posts
one. §8.8 holds it.

**CIV-RN is BUILT on 2026-11-26** (task 4055, branch `devx-migration-at-merge`).
HIGH tier. lane-merge sets the migration number at merge with
`merge_bot.sh --renumber <pr> <sha>`. §8.10 holds the rule and the fence.

**CIV-ORCH is BUILT on 2026-11-27** (task 4058, branch `devx-orch-off-pc`).
HIGH tier (the box path). The orchestrator watch runs on the box, and the lane
keeper wakes `lane-orch` for each new batch of events. The timer ships
disabled. §5 CIV-ORCH holds it.

**CIV-LIVE is BUILT on 2026-11-27** (task 4060, branch `devx-lane-liveness`,
stacked on CIV-ORCH). HIGH tier (the box path). The lane keeper names why a
lane stopped, and it wakes a lane after a network error or a usage reset. The
weekly review shows the time lost. §5 CIV-LIVE holds it.

**Shell manifest:** none. This is CI, not an app, so R9 does not apply.

**Owning spec** for how much CI runs, and where. `engineering_practice.md` §7a
keeps the two-speed rules. `staging_and_daily_release.md` keeps the release
slots at 05:30, 13:30 and 21:30 UTC (D194). This spec links to them and adds nothing to them.

---

## 1. The rule

**Each PR proves the code it changes. The common checks run once per batch.**

- A PR runs lint, the secret scan, the type checks, the SAFETY fences, and the
  unit tests that its diff can affect. Target: about 10 minutes.
- After the merge, `main` runs the full suite in batches. While one run goes,
  new merges wait, and the next run tests them together.
- Each release slot (05:30, 13:30 and 21:30 UTC, D194) ships only a `main`
  whose full suite is green.
- **R8 runs at the release.** The batch has no database, so its R8 suites
  skip. Each release runs every R8 file against two real Postgres servers,
  and a red R8 gate holds the release (CIV-4b). CIV-9 makes the R8 files
  fast, and then R8 moves into the batch too.
- The owner decision of 2026-10-16 stays: **no merge queue**. A red batch on
  `main` is fixed forward or reverted at once.
- **D218 (§8) changes how a PR merges and what a release ships.** A script
  merges a green PR, and each release ships the newest green commit. Each
  point binds when its slice merges.

Decision: D176 (2026-11-04). Re-check the number at merge.

**The risk we accept.** Some tests read files by a glob and name no path. For
a change to a file that is not Python, the selector can miss such a test. The
batch run on `main` catches it within one run, and the session fixes forward.

## 2. Why (measured 2026-11-04)

| Fact | Number |
|---|---|
| pr-check, opened to last job, median | 40.5 min |
| The 6 unit shards, median each | 26.1 min |
| PRs merged a day (7-day mean) | about 30 |
| Docs-only PRs that still ran all 6 shards | 14% |
| Workbench-only PRs that still ran all 6 shards | 8.5% |
| Full suite again on each push to `main` | about 35 min, about 1,000 runner-min a day |
| Red pr-check runs (13 of 21) | 62% |
| Serial unit time (`.test_durations`) | 5,062 s. R8 files are 75%. |
| The slowest file (`test_crm_field_studio_r8.py`) | 598 s, the floor of any split |

GitHub gives the org 20 hosted jobs at a time. Two PR runs fill it, and a job
waited up to 22 minutes for a runner.

## 3. Scope and non-goals

**In scope:** pr-check, deploy.yml's `test` job, `scripts/affected_tests.py`,
`scripts/ci_local.sh`, a red-batch bisect, the red rate, the suite's speed.

**Non-goals:**
- No merge queue (D-2026-10-16).
- No GitHub self-hosted runner, except the box runners of CIV-23 (D201). They
  carry only the label `metorite-box`, run the light jobs (not the unit shards) and the nightly browser suite (D203), and never
  take a fork PR. They run as user `ghrunner` with no sudo and a rootless
  Docker. The home box also takes work from our own sessions, over Tailscale
  (task 1534).
- This spec does not change the full-suite rule of a release. CIV-21
  (D194) changes only the clock: production moves three times a day, at
  05:30, 13:30 and 21:30 UTC.
- No change to the owner's preview step for a UI slice (D145 step 1).

## 4. The tiers

| Tier | Where | What runs | Gate? |
|---|---|---|---|
| 0. Local | Home box first, this PC second (`ci_local.sh`) | The affected tests, lint, the touched app's type check | Advice before a push |
| 1. PR | GitHub (pr-check) | Lint, secret scan, type checks, SAFETY fences, the affected tests. The full set when the diff is FULL. | The 7 required checks |
| 2. Batch | GitHub (deploy.yml on push to `main`) | The full unit suite with no database, so R8 skips until CIV-9. One run at a time. Pending merges fold into the next run. | Signal. Red means fix forward now. |
| 3. Release | GitHub (deploy.yml at 05:30, 13:30 and 21:30 UTC, D194) | The full suite on the tip of `main`, and the R8 files in 6 shards with both databases (CIV-4b) | Gate for the release |

## 5. Slices

### CIV-1 · Outside contributors need approval before Actions runs (DONE)

- **Done 2026-11-04.** The repo's fork PR policy moved from
  `first_time_contributors` to `all_external_contributors`, with
  `PUT repos/Hathi-Labs/Metorite/actions/permissions/fork-pr-contributor-approval`.
- **Verify:** `gh api repos/Hathi-Labs/Metorite/actions/permissions/fork-pr-contributor-approval --jq .approval_policy`
  prints `all_external_contributors`.
- **Fence:** advisory. It is a GitHub setting, and no repo test can read it.
- AGENT-SAFE. Task: see §7.

### CIV-2 · `affected_tests.py --gate`: the PR tier's selection, fail open

**Today (verified 2026-11-04).** `FULL_SUITE` (line 42) holds 4 names:
`pyproject.toml`, `uv.lock`, `tests/conftest.py`, `tests/unit/conftest.py`.
`HUB_LIMIT = 40` (line 45) stops only the one-level upstream expansion
(line 208). The selector always picks the direct importers of a hub. It skips
frontend files at line 192, so it matches no test to them by name. A change
under `infra/postgres/` adds only `test_migration_prefixes.py`. The CLI has
`--base` and `--run`, and no `--gate`.

**Done when:**
- `python3 scripts/affected_tests.py --gate --base <sha>` prints one JSON
  object: `{"full": bool, "files": [...], "reasons": [...]}`. It reads
  `git diff <base>...HEAD`. It uses the standard library only, because the CI
  `changes` job has plain `python3` and no `uv`.
- It returns `full: true` for a change to any of these:
  - a file named `conftest.py` anywhere (a basename match), and any file
    under `tests/` whose name starts with `_`.
  - `pyproject.toml`, `uv.lock`, `.test_durations`.
  - `.github/`, `scripts/affected_tests.py`, `scripts/fences.py`,
    `scripts/ci_unit_guard.py`, `scripts/ci_local.sh`, `scripts/ci_pc/`.
  - `packages/acb_common/` (the DB seam and the shared settings). CIV-33c-3
    (2026-11-14) replaced this prefix with narrower rules. The comment above
    `ACB_COMMON` in `scripts/affected_tests.py` names them.
  - a changed module that more than 40 test files import directly.
- A change under `infra/postgres/` selects every R8 file, plus
  `test_migration_prefixes.py`. CIV-4b widened the R8 rule to
  `r8_files()`: `_DB_GATE`, an R8 variable, a helper that names one, or a
  skip that comes from another test file (task 6892).
  `_DB_GATE` alone found 348 of the 454 R8 files.
- A changed file that is not Python (frontend, docs, config) selects the
  tests whose text names its path. No import tracing for these files.
- The Python SAFETY fences (`python.safety` in `tests/fences.json`, read
  through `scripts/fences.py`) are always in `files`.
- Any error inside the selector gives `full: true`, with the error in
  `reasons`.
- The current list output and `--run` work as today.

**Files:** `scripts/affected_tests.py`, `tests/unit/test_affected_tests.py`,
`tests/unit/test_affected_tests_real_tree.py` (the cases that read the real tree).
**Fence:** `tests/unit/test_affected_tests.py`. Add one case for each FULL
trigger, the R8 rule, the name match and the error rule. Prove each case red
first.
**Verify:** `uv run pytest tests/unit/test_affected_tests.py tests/unit/test_affected_tests_real_tree.py -q`.
AGENT-SAFE. STANDARD tier.

### CIV-3 · pr-check runs the selection (BUILT 2026-11-05, merges only after CIV-4b)

Starts after CIV-2 and CIV-4b merge. Without CIV-4b, an R8 suite that a PR
did not select would run nowhere before production.

Starts after CIV-2 merges. **Built choices:** the file list travels as one
space-separated line in a job output (a typical list is 2-20 KB against a 1 MB
limit, and no shard downloads anything). `ci_unit_guard.py gate-output` sends a
list over 200 KB, or a path outside `tests/*.py`, to a full run. The shard
step `Pick this shard's tests` sets `mode` to `full`, `selection` or `empty`.
One rule in `affected_tests.py` covers a test that reads files it never names.
`scanning_tests` picks every unit test with a scan idiom. The idioms are `glob`,
`rglob`, `iglob`, `iterdir`, `os.walk`, `Path.walk()`, `listdir`, `scandir`,
`git ls-files`, `git ls-tree`, `git grep`, a `grep` or `rg` argument, `fnmatch`,
`iter_modules`, `walk_packages` and `importlib.resources`.
The rule runs when the PR changes any Python file, in `tests/` or `workbench/` too.
A docs-only PR picks only the tests that name the doc. The owner chose this rule
on 2026-11-05 (option A, on task 1631). Round 6 extends the trigger to `tests/`
and `workbench/`, so no selection shrinks against round 4. Four rounds of folder and tree heuristics had missed
scanners, so the heuristics are gone.

**Done when:**
- The `changes` job runs CIV-2. It exports `full` and the file list through
  `needs.changes.outputs`.
- The `test` job needs `changes`, with the idiom that `test_fence_lists.py`
  pins for the other jobs:
  `!cancelled() && (needs.changes.result != 'success' || ...)`. When `changes`
  fails, all 6 shards run the full suite (fail open).
- When `full` is true, the 6 shards run as today.
- When `full` is false and the list is not empty, the shards split only the
  selected files. pytest-split splits an explicit file list.
- **An empty list never reaches pytest.** pytest with no paths collects the
  whole tree, and an empty group exits with code 5. So a shard with an empty
  list skips the pytest step, writes an empty JUnit report, and passes.
  Test both cases.
- `scripts/ci_unit_guard.py` gets `--only-selected <file list>`. With it,
  `--must-run` checks only the listed R8 files that are in the selection.
  Since CIV-33c-2 the lists are the `r8` key of `tests/fences.json`, and the
  command takes them with `--lists-from-fences`. The test files that name
  themselves read that key through `tests/unit/_r8_lists.py`. A new
  case in `tests/unit/test_ci_unit_guard.py` covers the filter.
  deploy.yml's R8 gate keeps the full list, with no `--only-selected`.
  `test_deploy_pipeline.py` fails when a workflow carries a list of its own.
- The guard still finds a JUnit report for each shard. A skipped pytest step
  must not leave it with none.
- The step that writes the measured timings runs only on a FULL run. A
  selection run must not publish part of the timings.
- The aggregate job `Unit tests` has `if: ${{ !cancelled() }}`. It runs after a
  red or a skipped shard, because GitHub counts a skipped job as a pass. In a
  cancelled run it ends at once as "cancelled", which is no pass. `always()`
  kept a replaced run open, and the new run waited up to 60 minutes (task
  6761). Fence: `test_fence_lists.py`. The 7 required check names
  do not change. No filter at the trigger (`test_pr_check_triggers`).
- The shard step keeps `fences.py pytest-ignore`, `--reruns 1`, and no `-x`
  (`test_the_shards_skip_the_process_fences_and_report_every_failure`).
  ⚠️ `--ignore` does not drop a file that the command line names (pytest
  9.1, measured 2026-11-05). So a selection run must also remove the
  process fences from its file list, as `affected_tests.py --r8` does.
- The `frontend` job and its Visual review step stay unfiltered.

**Advisory target (not a test):** a docs-only PR finishes in under 12
minutes. The evidence is one draft PR per class (docs-only, workbench-only,
Python, migration), with each run's job list and wall time, in the PR body.

**Files:** `.github/workflows/pr-check.yml`, `scripts/ci_unit_guard.py`,
`tests/unit/test_ci_unit_guard.py`, `tests/unit/test_fence_lists.py`.
**Verify:** `uv run pytest tests/unit/test_ci_unit_guard.py tests/unit/test_fence_lists.py tests/unit/test_affected_tests.py tests/unit/test_affected_tests_real_tree.py tests/unit/test_pr_check_triggers.py -q`,
then the four draft PRs above.
AGENT-SAFE. STANDARD tier, with an adversarial review (it changes the merge gate).

### CIV-4 · `main` runs the full suite in batches (HIGH: deploy path)

**Status: BUILT (2026-11-05).** Branch `civ4-batch`, task 1632. The verifier
gave PASS. The Opus review asked for one change in round 1, then gave APPROVE.
The live evidence comes after the merge. Two review rounds added the three
"Built" points below.

**Built beyond the first text (review rounds, 2026-11-05):**
- **A rerun is not batched.** The group is
  `${{ github.event_name == 'push' && github.run_attempt == 1 && 'main-full-suite' || format('release-{0}', github.run_id) }}`.
  A person's rerun of an old push run gets its own group, so it cannot cancel
  a newer batch. `test` has `timeout-minutes: 120` (90 until 2026-11-27,
  task 4065: the batches took 55 to 83 min that day).
- **A batch tests the tip of `main`.** GitHub does not keep pending jobs in
  order ("ordering is not guaranteed"), so the job that survives can belong to
  an OLDER merge. On a first-attempt push, the step "Test the tip of main"
  fetches `main` and checks out its tip when the job starts. It prints a
  "Tested commit" notice. A release, a dispatch and a rerun still test exactly
  `GITHUB_SHA`, the commit they ship.
- **The range** runs from the commit that the last green batch tested (its
  "Tested commit" notice, through check-run annotations, so the job has
  `checks: read`) to the tested tip. CIV-5's bisect reads that notice, not
  `head_sha`.
- **A timeout also shows as `cancelled`.** A fold is "cancelled and never
  started". A hung batch ran 120 minutes and carries the annotation "The job
  has exceeded the maximum execution time". Treat a hung batch as red.
  next-ticket.md and AGENTS.md say so, and they tell a session to find the
  push run whose `test` job started after its merge and whose summary names
  its PR.

**Before (verified 2026-11-04).** The `test` job (deploy.yml line 131) has
`needs: lint` and `if: !inputs.skip_tests`. The triggers are push, the 21:30
schedule and dispatch. `publish-release` (line 271) needs `[lint, test,
release-window]` and demands `needs.test.result == 'success'`.

**The trap.** GitHub cancels an older PENDING run in a concurrency group when
a newer one arrives. If the release's `test` job shared the push group, the
next merge would cancel it. `publish-release` would then skip, and that day's
release would be lost. Lines 320 to 330 of deploy.yml record this failure mode
for `deploy`.

**Done when:**
- The `test` job gets a concurrency group for pushes only:
  `group: ${{ github.event_name == 'push' && 'main-full-suite' || format('release-{0}', github.run_id) }}`
  with `cancel-in-progress: false`. A release or dispatch `test` job never
  queues behind a push and is never cancelled.
- A push run that GitHub folds into a later one shows as a cancelled `test`
  job. That is the design. The job comment says so.
- On a push only (behind `if:`), a step writes the tested range to
  `$GITHUB_STEP_SUMMARY`: the SHA of the last green push run, found with the
  Actions API (or "unknown"), to this SHA, with the PR numbers from
  `git log --merges` or the API. A failure of this step never fails `test`.
- `tests/unit/test_deploy_pipeline.py` lines 93 to 104 ban `concurrency` on
  the jobs `lint`, `test` and `publish-release`. Change that test in the same
  PR: allow exactly the expression above on `test`, and keep the ban on the
  workflow level, `lint` and `publish-release`.
- Do not touch the `Run unit tests` step (`test_fence_lists.py` pins
  `fences.py pytest-ignore` there). `test_daily_release.py` still passes.

**Files:** `.github/workflows/deploy.yml`, `tests/unit/test_deploy_pipeline.py`.
**Verify:** `uv run pytest tests/unit/test_deploy_pipeline.py tests/unit/test_daily_release.py tests/unit/test_fence_lists.py -q`.
After the merge, the live evidence is two merges that land during one run:
one green `test` run with both PRs in its summary, and one cancelled run.
AGENT-SAFE. **HIGH tier.** Opus builds it, with an adversarial review.

### CIV-4b · A release runs every R8 suite against real databases (HIGH: deploy path)

**Status: BUILT (2026-11-05).** Branch `civ4b-r8-main`. Task 1711. CIV-4
merged first.

**Why.** pr-check is the only workflow that sets the two R8 variables and
starts the two Postgres services. The `test` job of deploy.yml has no
database, so every R8 suite skips there. Today each PR runs each R8 suite, and that
hides the gap. After CIV-3, an R8 suite that a PR did not select would run
nowhere before production.

**The measurement (2026-11-05), and the decision.**
- With both databases set, the full suite needs 127.7 and 131.7 min of test
  time. These are the JUnit sums of two green pr-check runs. The R8 files
  take 102.5 to 104.4 min of that.
- The `test` job of deploy.yml stopped at 90 minutes then (120 since
  2026-11-27). With two services on
  `test`, each batch and each release would end as `cancelled`. Then
  `publish-release` would skip.
- A higher `timeout-minutes` also fails. The schedule run starts 1.9 to 3.6
  hours late, so a gate of 140 minutes would miss the release window on
  most nights.
- The decision (coordinator, 2026-11-05): a release runs the R8 files in 6
  shards, beside `test`. CIV-9 makes the R8 files fast, and then R8 moves
  into the push batch.

**Built:**
- `r8-suite` is a matrix of 6 shards. It runs on the schedule, and on each
  dispatch without `skip_tests`. A `nightly` dispatch (CIV-13) runs it too.
  The condition names the two events, so a new trigger does not start it.
  A push does not run it. It joins no concurrency group.
- It copies pr-check's two services exactly: `postgres:16` on port 5433 and
  `pgvector/pgvector:pg16` on port 5434. It also copies the two variables
  and the two assert steps.
- Each shard runs the output of `affected_tests.py --r8` (480 files on 2026-11-05),
  plus the guard's 4 files that need no database (`GUARD_ALSO`). It uses
  pr-check's split by duration, `--reruns 1`, no `-x`, and a JUnit report.
- A list of fewer than 100 files stops the shard before pytest starts.
- `release-gate` was the job `r8-gate` before task 6915. It fails when a shard
  failed. Then it runs `ci_unit_guard.py check` over the 6 reports. It uses
  the full lists of the release commit's `tests/fences.json` (`r8` key), and no `--only-selected`.
  A release commit from before CIV-33c-2 has no such key. Then the guard
  reads the lists in that commit's own deploy.yml.
- `publish-release` needs `release-gate` green. It accepts a skip only on a
  `skip_tests` dispatch, the same rule as for `test`. `release-gate` reads
  the clock after its last check.
- No job in deploy.yml sets `DATABASE_URL`. pr-check.yml gives the reason.
- `r8_files()` in `affected_tests.py` is the one rule for an R8 file. The
  file holds `_DB_GATE`, names an R8 variable, or names a
  `tests/unit/_*.py` helper that names one.
- That rule found all 454 files that skipped for an unset R8 variable in
  deploy run 41951395371. `_DB_GATE` alone found 348.
- A file that takes its skip from ANOTHER test file is an R8 file too, over any
  number of steps (task 6892, 2026-12-26). An example is
  `from tests.unit.test_x import pytestmark`. An import of a helper, a text or
  a fixture that no test uses adds no file. Fence: `test_r8_files_follow_a_gate_that_another_test_file_holds`.
- `r8_gate_files()` leaves out the process fences. pytest's `--ignore` does
  not drop a file that the command line names.
- The `test` job, its group, its tip step and its timeout do not change. It
  keeps `-x`. CIV-4d (2026-11-29) amends this line: `test` runs in 8 shards.

**The files that check for their own name** read the `r8` key of
`tests/fences.json` through `tests/unit/_r8_lists.py` (CIV-33c-2). Both
workflows read that one key, so no second list exists. Add a new R8 suite
there. `test_ci_unit_guard.py` fails when a test reads a workflow for a listed path.

**Fence:** `tests/unit/test_deploy_pipeline.py` covers the triggers, the
needs chain, the `skip_tests` rule, the services, the variables, the assert
steps, the split and the guard lists. `tests/unit/test_affected_tests.py`
covers the R8 rule.
**Files:** `.github/workflows/deploy.yml`, `scripts/affected_tests.py`,
`tests/unit/test_deploy_pipeline.py`, `tests/unit/test_affected_tests.py`.
**Verify:** `uv run pytest tests/unit/test_deploy_pipeline.py tests/unit/test_daily_release.py tests/unit/test_fence_lists.py tests/unit/test_ci_unit_guard.py tests/unit/test_affected_tests.py tests/unit/test_affected_tests_real_tree.py -q`.

After the merge, the live evidence is the first 21:30 UTC run: six green R8
shards, a green `r8-gate` (now `release-gate`), and a moved `release` ref.
AGENT-SAFE. **HIGH tier.** Opus builds it, with an adversarial review.

### CIV-4d · The push batch runs in 8 shards (task 4065, HIGH: deploy path)

**Status: BUILT (2026-11-29).** Branch `civ4d-build-mt-f93f43b2`. Task 4065.
The live test on a test branch passed on 2026-11-29 (runs 46322013183,
46322063059, 46322116580 and 46322416007). The merge waits for review.

Run 46322013183 tested a small set of files. Run 46326773442 ran all of
`tests/unit` in 8 green shards. The longest shard took 17 min 19 s, and the
whole batch took 18 min.

**Rung 0.** The batch unit job took 64 and 78 min on 2026-11-29, against a
limit of 120 min. It grew from 37 min in 3 weeks. At the limit, `main` reads
red and the release slot ships an older commit.

**The measure.** The spec audit of 2026-11-29 read the `unit-junit` reports of
two green push batches (runs 46304517617 and 46297974069). The test time was
59 and 73 min, over 2,325 files. No test took more than 87 s, and no hang
explains the growth. A simulated pytest-split over `.test_durations` gives a
longest shard of 13 min at 8 shards. Each shard adds about 5 min of setup.

**The design.**

- The job `test` keeps its id and its group expression. It becomes a caller
  job that runs a reusable workflow (`uses: ./.github/workflows/<file>.yml`).
- Inside that workflow, one tip job runs the tip and range steps once, and
  gives `tested`. Then 8 shard jobs run pytest-split with the flags of
  pr-check (`--splits 8 --group N --splitting-algorithm
  duration_based_chunks`) and `.test_durations`. CIV-4f replaced that cut: each
  shard takes its own files. Then one aggregate job runs
  `always()`. It fails unless each shard is `success`, runs the `r8-covered`
  guard over each report, and uploads them all as `unit-junit`.
- The shard count is `ci_unit_guard.ALL_SHARDS`, so one constant drives both
  workflows. Each shard has `timeout-minutes: 45`.
  Since task 6904 (2026-12-27) each job of each workflow has a limit. Without
  one, GitHub stops a hung job after 6 hours. A new limit is about three times
  the longest measured run, and at least 10 minutes. A job with `fetch-depth: 0`
  gets 45 minutes or more, because a slow checkout took 29 minutes on
  2026-12-25. Two older limits stay lower: `pull-delivery` (30) and
  `release-record` (5).
  Fence: `tests/unit/test_ci_job_time_limits.py`.
- The batch shards take the name "Unit batch (shard N/8)". The repair rounds
  of `ci_unit_guard.py` match only "Unit tests (shard N)".
- `needs.test.result` and `needs.test.outputs.tested` keep their meaning for
  `mark-green`, `release-gate` and `publish-release`.

**As built (2026-11-29).** Task 6915 (2026-12-27) amends this list: the
aggregate runs on a push batch only. See "One gate for a release" below.

- The file is `.github/workflows/unit-batch.yml`. Its jobs are `tip`,
  `shard` and `aggregate`. `test` passes one input, `release_sha`.
- Two more inputs keep their defaults in deploy.yml: `tip_branch` (`main`)
  and `paths` (`tests/unit/`). The live test set them on its test branch.
- The tip job and the aggregate each stop at 15 min. The aggregate also
  fails when a shard report is missing.
- The aggregate writes the "Tested commit" notice. The range step finds the
  last green batch by the aggregate's name. It also takes the name of the
  single job, for the runs from before CIV-4d.

**Why not a matrix on `test`.** The group is on the job. Eight shards in one
group cancel each other, and GitHub keeps one running and one pending.
Groups for each shard let two runs fold out of step, so one run can lose some
of its shards. That turns `main` red with no failure.

**Readers to update.** The job names in the jobs API become "<caller> /
<inner>". The range step (`SUITE_JOB`), `scripts/home_server/bisect_poll.sh`,
`AGENTS.md` and `.claude/commands/next-ticket.md` name the job. bisect_poll
reads the artifact `unit-junit` by name, and that name stays.

**Done when:**

- A push batch, a release and a dispatch each run `tests/unit` in 8 shards.
- `needs.test.result` is `success` only when all 8 shards pass. On a release,
  the gate also asks the jobs API (task 6915, "One gate for a release").
- `needs.test.outputs.tested` is the one tip commit.
- `unit-junit` holds each shard report, and `r8-covered` reads them all.
- A live run on a test branch or a dispatch shows these points:
  - The longest shard takes under 30 min.
  - Two pushes during one batch give one green batch and one folded batch,
    with no partial set of shards.
  - `mark-green` moves `green/main`.
  - `bisect_poll` downloads `unit-junit`.

**Fences.** Change the pins in `test_deploy_pipeline.py`,
`test_fence_lists.py`, `test_green_pointer.py`, `test_daily_release.py` and
`test_green_slot.py`. Add these new fences:

- The shard count equals `ALL_SHARDS`.
- The shard step uses the split flags of pr-check.
- The group is on the caller only.
- The aggregate runs `always()` and needs each shard green.
- Each shard has a timeout of 45 min or less.

**Verify:** `uv run pytest tests/unit/test_deploy_pipeline.py tests/unit/test_daily_release.py tests/unit/test_fence_lists.py tests/unit/test_green_pointer.py tests/unit/test_green_slot.py tests/unit/test_ci_unit_guard.py -q`,
then one `workflow_dispatch` of deploy.yml outside the release windows.
AGENT-SAFE. **HIGH tier.** Opus builds it, with an adversarial review. A live
test of the group must pass before the merge.

### One gate for a release (task 6915, HIGH: deploy path)

**Status: BUILT (2026-12-27).** Branch `mt-1feed7b8-release-gate`. The first
slot after the merge is the live proof.

**Why.** GitHub gives this account 20 jobs at once, so a job waits 20 to 60
minutes for a runner. A release had two waits between the last test shard and
the clock of the window. In run 52011426477 the last shard was green at 00:16
UTC, and the two result jobs ran at 00:53. The window closed at 02:00 with no
runner for `release-window`. Production got nothing.

**What it gives.** From 24 to 27 December, the queue took 4 of 9 slots. This
change saves one kind of loss: the last shard is green in time, and the clock
is read too late. That was 1 of the 4. In the other 3, the last shard itself
ended after the window closed. The hours of the windows and the plan of the
GitHub account (task 4815) decide those.

| | The jobs after the last shard |
|---|---|
| Before | the aggregate and `r8-gate`, then `release-window`, then `publish-release`, then `deploy` |
| After | `release-gate`, then `publish-release`, then `deploy` |

**Built:**
- The job `release-gate` of `deploy.yml` replaces `r8-gate` and
  `release-window`. It runs on the schedule and on each dispatch without
  `skip_tests`. Its token has read rights only.
- It does the checks first: the results of the jobs before it, each unit
  shard, the R8 guard, and the three checks of the aggregate. The clock and
  "a slot ships once" are its last two steps, on a nightly run only.
- `unit-batch.yml` has a new input, `aggregate`, with the default true.
  `deploy.yml` passes true on a push only. So a push batch, `mark-green` and
  the bisect poller do not change.
- `scripts/ci_batch_checks.sh` holds the three checks for both jobs.
- `publish-release` needs `release-gate` green, and it needs its output `open`
  on a nightly run. `RELEASE_HOLD` and a plain dispatch behave as before.

**How the gate reads the shards.** The aggregate skips on a release. The
caller job `test` then reads `success` when each other inner job passed. It
reads `failure` when one failed. Two public runs showed both on 2026-12-27.
Nobody saw the value for a cancelled inner job. GitHub also gives an empty
text for `jobs.<id>.result` as an output of a called workflow
(actions/runner issues 2495 and 3087). So the gate needs `needs.test.result`
to be `success`, and it asks the jobs API for each shard by name
(`batch_verdict.py --shards`). It asks 5 times, and then it fails closed.

**A cancel stops the release.** `release-gate` and `publish-release` run on
`!cancelled()`, not on `always()`. Before, a run that a person cancelled could
still take a runner for its gate, and then move `release`.

**Undo.** Revert the PR, but keep `scripts/ci_batch_checks.sh` for one release.
A push run from before the revert still calls it in the tip tree.

**An older release tree.** The steps come from the tip of `main`, and the tree
comes from `green/main` (CIV-30b). So `ci_batch_checks.sh` and
`batch_verdict.py` come from the commit of the workflow
(`github.workflow_sha`), as the steps do. They call `ci_unit_guard.py`,
`affected_tests.py` and `fences.py` of the release tree. A check that needs a
newer subcommand asks first if the tree knows it.

**Fail open stays for one step.** A crash of the step `once` falls back to the
clock (CIV-13). `publish-release` now needs the job green, so `once` has
`continue-on-error` and a limit of 5 minutes.

**What does not change.** The hours of the windows, in this slice. The owner's
answer moved each close 2 hours later on the same day (§CIV-21). `publish-release` and
`deploy` still wait for a runner each, after the clock.

**Fence:** `tests/unit/test_release_gate.py`. It computes the waits from the
two workflow files, and it runs the steps of the gate in bash.

### One line for each workflow file (task 6921, HIGH: deploy path)

**Status: BUILT (2026-12-27).** Branch `mt-6e9cd931-release-line`.

**The finding.** At the limit of 20 jobs at once, the waiting jobs of one
workflow FILE start in turn, and each file has its own line. GitHub does not
document this. The measurement of 26 and 27 December:

| | Jobs of `deploy.yml` | Jobs of `unit-batch.yml`, called from it |
|---|---|---|
| Median wait, 27 December, 00:00 to 07:00 UTC | 98 min | 23 min |
| Started out of turn by more than 3 minutes | 10 of 416 | not measured |

So the pushes to PR branches do not hold a release back much. The merges do.
Each merge added five jobs to the line of `deploy.yml`, and a release joined that
line six times. At 06:55 UTC, 23 jobs of older merges stood in front of one job of
the 05:30 release.

**Built:**
- The job `lint` is gone. Its ruff and mypy steps were "info only", and
  pr-check lints each PR. Its `uv sync` could fail, and each suite runs the same
  command. A release waited for this job before each suite.
- One path lost a check. A plain dispatch with `skip_tests` runs no suite, so no
  job runs `uv sync` before `release` moves. A broken lock file then fails on the
  box. Only a person can start that run.
- The job `publish-staging` is gone. D144 retired staging, and no box polls the
  ref. The ref `staging` stays where it is.
- A merge now adds three jobs: `release-commit`, `workbench-types` and
  `mark-green`. A release joins the line five times.

**A backup run ends in its first job (BUILT 2026-12-27, branch
`mt-6e9cd931-backup-run`).** GitHub's crons are the backup of the home box. GitHub
starts them mostly 2 to 8 hours late, and each one ran the full release again: 21
jobs and about 160 runner-minutes, 3 times a day. On 2026-12-27 the 05:30 cron came at
11:56, and it stood in one line with the 13:30 release.
- The step `backup` of `release-commit` asks the Actions API for a nightly dispatch
  of the current slot. When one is live or ended well, the cron run starts no job
  that tests or ships.
- It goes on when the box did not start the slot, and when that run failed or was
  cancelled.
- It also goes on when GitHub gives no answer. The step `once` still ships a slot
  one time, unless GitHub gives no answer there too.
- A limit: in three cases no backup comes, and the next slot ships. The run of the
  box fails after the cron run ended. The run of the box never ends. Or the owner
  clears `RELEASE_HOLD` in the window, after the run of the box ended.
- A cron run that ended early is green, and it tested nothing. Only a push run shows
  that `main` is green. A slot release tests `green/main`, and not the tip.

**Not built, on purpose:**
- `release-commit` still runs on a push. GitHub skips a job when any job before
  it in the chain skipped (actions/runner issue 2205). Nobody has shown what the
  inner jobs of `unit-batch.yml` do then.
- `workbench-types` joins no group on a push. A fold cancels a job, and
  `batch_verdict.py` reads a cancelled type check as a red gate.

**A lost slot opens an issue.** `vps-health.yml` named each lost slot before, and
it only turned its own run red. Now `scripts/release_alarm.sh` keeps one open issue
with the label `release-stuck`. One slot sends at most one message. A slot can send
none when the next slot ships before a check runs. Only a proven recovery
closes the issue. GitHub tells only the assignee, because nobody watches the
repository. The repository variable `RELEASE_ALARM_TO` names that person, and the
owner sets it. With no name, the issue opens and tells nobody.

**Fence:** `tests/unit/test_release_line.py`, `tests/unit/test_release_alarm.py`,
`tests/unit/test_release_backup_run.py`.
**Verify:** `uv run pytest tests/unit/test_release_gate.py tests/unit/test_daily_release.py tests/unit/test_deploy_pipeline.py tests/unit/test_green_pointer.py tests/unit/test_green_slot.py tests/unit/test_batch_verdict.py tests/unit/test_release_line.py tests/unit/test_release_alarm.py tests/unit/test_release_backup_run.py -q`.

### CIV-4e · pr-check under 15 minutes (task 4495, HIGH)

**Status: CIV-4e-1 is BUILT (2026-11-30).** Branch `civ4e-mt-58dbaa7c`, task 4495.
**CIV-4e-2 is BUILT (2026-11-30).** Branch `civ4e2`, task 4499. The pr-check run
of its pull request is the live test.
**CIV-4e-1c is BUILT (2026-12-01).** Branch `refreshsrc-mt-092a981e`, task 4671.
**CIV-4e-5 is BUILT (2026-11-30).** Branch `civ4e5-mt-58d0e879`, task 4501.

**CIV-4e-4 is BUILT (2026-12-02).** Branch `civ4e4-shard-files`, task 4500.
The command `ci_unit_guard.py select --group N` cuts the files of tests/unit
into 8 groups of equal measured time. The pick step gives each FULL shard its
group. The shard collects only those files through `pytest_only_selected.py`.
pytest-split stays out.

On the box, one group collects in 36 s. Before, each shard collected the whole
tree in about 3.3 minutes. With no `.test_durations`, or with an empty group, every
shard keeps the old split. The PC lane passes empty paths, so it keeps the old
split too.
Fence: `test_ci_unit_guard.py`.

The other slices are open. HIGH tier, because the slices touch the merge gate.

**The measurement (2026-11-30).** The audit read the jobs API for 25 pr-check runs.

- pr-check takes 30.4 min at p50 and 63.7 min at p90.
- A unit shard is the critical path in 24 of 25 runs.
- The shards are not balanced. The slowest shard takes 1.55 times the mean.
  In a FULL run, shard 1 takes 41 to 46 min, and shard 4 takes about 20 min.
- The root cause is a stale `.test_durations`. It records 128 min of tests.
  The newest FULL junit (run 46389605778) measures 226 min.
- The daily refresh opens a PR each day. The timer is
  `scripts/home_server/systemd/metorite-durations-refresh.timer`, and it runs
  `scripts/refresh_test_durations.py`. Each refresh PR since 2026-11-26 went
  red and closed with no merge (2796, 2822, 2828, 2912, 2962 and 3026). PR 3117
  is red now.
- Two causes make the refresh PRs red. `test_scanner_budget.py` fails on the
  new timings ("Scanner files over 30 s"). And gitleaks finds a `private-key`
  and a `generic-api-key` in two test ids in `.test_durations`.
- The job cap: 8 unit shards (`ci_unit_guard.ALL_SHARDS`), each one runner.
- The fixed cost: each shard spends about 5 min on setup before its first test.
- The floor: 226 CPU-min of tests. 8 balanced shards give about 28 min of
  tests and 5 min of setup. So the target needs more than balanced shards.

**Targets.** Over 20 runs, read from the jobs API, pr-check takes less than
15 min at p50 and less than 25 min at p90.

**Slices.**

| Slice | Rung | Gate | What |
|---|---|---|---|
| 4e-1 | 0 | AGENT-SAFE | The timings land every day. This slice. The refresh records each new slow scanner. The fence reads the diff. gitleaks allows one fake value |
| 4e-2 | 1 | AGENT-SAFE, HIGH | BUILT (task 4499). pytest-xdist in each shard, with one database for each worker. R8 work |
| 4e-3 | 1 | AGENT-SAFE | CIV-9: one template database for the R8 files (the row above) |
| 4e-4 | 2 | AGENT-SAFE | Each FULL shard gets its own file list. Collection goes from 3.3 min to 0.5 min |
| 4e-5 | 2 | AGENT-SAFE | **BUILT 2026-11-30** (task 4501). A sharper selection. The CIV-32 repair works across a merge of main |
| 4e-6 | – | OWNER-GATE (money) | A paid runner plan or larger runners |
| 4e-7 | – | OWNER-GATE (D176 tier change) | Move the two 50,000-row perf tests of `test_studio_objects_batch_r8.py` (558 s and 286 s) to the batch and release tier |
| 4f | 1 | AGENT-SAFE, HIGH | BUILT 2026-12-22 (task 6476). The batch shards of `unit-batch.yml` run `-n 4 --dist loadfile` with `PYTHONHASHSEED=0`, as pr-check does. Each shard takes its own files, as in 4e-4, and `--no-db-list` counts an R8 file at 5% of its time. Shard 2 had taken up to 41 of its 45 minutes. Fence: `test_deploy_pipeline.py`. |
| 4g | 1 | AGENT-SAFE, HIGH | BUILT 2026-12-22 (task 6477). The aggregate job of `unit-batch.yml` fails when a test file ran in no shard, or when one test ran in two shards. `ci_unit_guard.py batch-complete` compares the 8 reports with the tree. It asks pytest about a file with no test case, so a marker needs no list. Fence: `test_deploy_pipeline.py`, `test_ci_unit_guard.py`. |

**Names that must stay stable.** A slice must not change these names:

- The required contexts of branch protection. `scripts/home_server/merge_bot.sh`
  reads them in `load_required` (line 367).
- The shard job name "Unit tests (shard N)". `scripts/ci_unit_guard.py` matches
  it with `SHARD_JOB` and `_SHARD_NAME` (lines 468 and 469).
- The artifacts `junit-shard-N`, `gate-meta` and `test-durations`.
- The batch shards of `unit-batch.yml` take the name "Unit batch (shard N/8)".
  That name must never match `_SHARD_NAME`.

**CIV-4e-1 as built.**

- `scripts/scanner_budget.py` holds the budget, the helpers and the list
  editor. `test_scanner_budget.py` holds the list `OVER_BUDGET`.
- The fence fails a pull request that edits a scanner file over 30 s that the
  list does not hold. It does not stop a new slow scanner at its own PR. That
  file has no timing yet, or an old one.
- The next daily refresh catches a new slow scanner. It adds each unlisted
  scanner over 30 s to `OVER_BUDGET`. It names each one under "New over
  budget" in the PR body. The refresh also adds a file that was already over.
  A change to the scanner rules can make a file a scanner with no edit of its
  own. The refresh also drops each listed file under 20 s.
- The stale rule reads the same diff. A change to a listed file must remove
  that file when it is stale.
- A change to `test_scanner_budget.py` or `scripts/scanner_budget.py` is a full
  audit. Both rules then check every file. A refresh PR that edits the list
  passes that audit, because the refresh adds and drops the files itself.
- The fence reads the diff as the `changes` job does. On the merge ref of a
  pull request it reads `HEAD^1..HEAD`. The unit shard checks out at depth 2
  for that.
- Elsewhere the fence reads the diff from `origin/main`.
- On a pull request, a git error fails the fence. Elsewhere it warns, prints
  the error to stderr, and checks no file. The fence also warns with the set of
  changed paths that it judged.
- `.gitleaks.toml` allows one fake value of
  `test_agent_registry_read_tools.py`, with no anchor. gitleaks 8.18.4 cannot
  limit a default rule to one path. So the entry allows a finding in any file
  whose secret holds the value. It clears both findings of PR 3117.
- `refresh_test_durations.py` writes the recorded total, the measured total and
  their ratio into the body of the refresh PR.
- PR 3117 changes only `.test_durations`, so it does not record its new slow
  scanners. Close it, and let the next refresh open a new PR.

**Fences.** `tests/unit/test_scanner_budget.py`,
`tests/unit/test_refresh_test_durations.py`.
**Verify:** `uv run pytest tests/unit/test_scanner_budget.py tests/unit/test_refresh_test_durations.py -q`,
and `gitleaks detect` over the diff of the next refresh PR gives no finding.

**CIV-4e-2 as built.**

- The step "Run unit tests (this shard)" of pr-check adds `-n 4 --dist loadfile`.
  The runner has 4 vCPU. `loadfile` keeps each file on one worker, in its order.
- Every file runs under xdist. No file runs in a second, serial pass. The R8
  files are about two thirds of the test time, so a serial pass would keep
  most of the cost.
- `tests/conftest.py` gives each worker its own pair of R8 databases. It runs
  at import, before the launch snapshots and before a test module reads a DSN.
- The worker database takes the base name plus the worker id, for example
  `acb_tenant_gw0` and `cc_platform_gw0`. It is on the same server as the base.
- The conftest creates a missing worker database and keeps one that exists.
  A failed CREATE stops the worker. A worker never falls back to the shared pair.
- A worker sees what a serial run of its own files sees. A dedicated database
  of a suite takes its name from the worker database, so it is private too.
- The worker also sets `_ACB_TENANT_LADDER_URL_AT_LAUNCH` to its own DSN. The
  marker `_ACB_XDIST_WORKER_DATABASES` stops a second suffix in a subprocess.
- The roles are global to the server. The audit found a separate role name in
  each file, and each shared role is made in a block that catches a duplicate.
  Each `pg_terminate_backend` names one database.
- `scripts/pytest_only_selected.py` keeps its two variables in an xdist
  controller. Each worker reads the list and then takes them out. Before this
  change, each worker would collect the whole tree.
- The step keeps no `-x`, as before. One run reports every failure. CIV-4e-2
  did not change the batch shards. CIV-4f did that later.
- Run 46780912865 failed
  `test_agent_limit_alerts_r8.py::TestOneBell::test_two_concurrent_first_reports_send_one_bell`
  with "Connect call failed ('127.0.0.1', 5432)". The test sends two requests
  with `asyncio.gather`, and each one opened its own `tenant_engine_scope`.
  The first scope to end disposed the engine and took DATABASE_URL away. The
  other request then built an engine from the default DSN. The race needs a
  slow machine, so serial runs did not show it.
- `tests/unit/_tenant_ladder.py`: a scope of the url of the newest open scope
  now joins it, when another task opened that scope. A scope nested in the
  same task, or in a task that the scope started, disposes the engine it finds,
  as before. Each scope keeps its own record, and its exit ends exactly that
  record. Only the newest record may change the engine and DATABASE_URL, so no
  exit order can point an open scope at another database. Fence:
  `test_tenant_engine_scope_joins.py`, with the exit order that the verifier
  found.
- `scripts/ci_pc/steps.py` renders each pr-check job for the PC lane. A FULL
  context now gets the outputs of a FULL `changes` job (`CHANGES_FULL`), and
  `${{ a || 3 }}` takes the literal when `a` is empty. A later step reads the
  output of an earlier step of its job from that step's own file. So
  `test_ci_pc.py::test_every_job_renders[e2e]` passes again. It failed on main.
- `scripts/ci_pc/run_suite.sh` replaces the flags with `-n 0`. A PC shard has a
  4 GB cap for one pytest process. So the PC lane is serial, and it cannot see
  a failure that only xdist shows.
- The first pr-check run of PR 3176 stopped four shards with "Different tests
  were collected". Test ids held uuid4 values that each worker made again.
- `tests/conftest.py` records each uuid1, uuid4, token_hex and token_urlsafe
  value of a collection. The collection fails when a test id holds one.
- A hex value matches as a whole, or as a prefix of 8 or more characters. The
  match is exact on a run of hex text, so a fixed hash in an id cannot match
  by chance. Text that the test file holds as a literal is a fixed value.
- The check runs in a serial run too, so the PC lane and a local run catch a
  random id. Its fence is `tests/unit/test_collection_ids_are_stable.py`.
  It does not record `random`, `time` or `os.urandom`.
- 19 affected files now give fixed values or fixed `ids=`. A full collection
  with the check finds no other one.
- Run 46686432616 met a new file of main, `test_wa_send_function.py`, with
  random ids. The check found all six forms in a serial run, and the Sandbox
  Docker job (serial) failed on it. Under xdist the log showed only "Different
  tests were collected". pytest sends the ids of a worker after a raise in
  `pytest_collection_modifyitems` too, so the mismatch hid the message.
- So in a worker the check now names the n-th random id `[random-id-n]`, the
  same in each worker, and that test fails with the message. A serial run still
  stops at collection. The file now gives fixed `ids=`.
- A `pytest_runtest_makereport` wrapper turns each skipped outcome of such a
  test into a failure. It covers skip, skipif, xfail (strict or not, and
  run=False) and a `pytest.skip()` in a fixture. A skip in setup then counts as
  an error, and the shard still fails.
- A lock probe names its own database. Under xdist another worker's database
  is on the same server, and its lock waiter must not end the wait.
- The same run failed 21 log capture tests on one worker. A gateway lifespan
  turns on the structlog logger cache. A cached logger kept an old processor
  list, so `capture_logs` saw nothing. The serial order hid it.
- `tests/conftest.py` turns that cache off for every configure under test. Its
  fence is `tests/unit/test_structlog_cache_off.py`.
- `create_worker_database` reads the SQLSTATE from psycopg 3 or psycopg2.

- `pytest-xdist>=3.6` joins the dev group, and `uv.lock` holds 3.8.0.
- The probe of `test_crm_change_history.py` reads `pg_stat_activity` with
  `datname = current_database()`. A row lock is a `transactionid` lock, and
  `pg_locks` gives that lock no database.
- Each worker database starts empty. Three Console files read the DSN and
  built no schema, so they passed only after another file. They now apply the
  ladder. `tests/unit/test_r8_files_build_their_schema.py` refuses a file that
  reads an R8 DSN and builds no schema, unless an allowlist gives the reason.
- pr-check puts `PYTHONHASHSEED=0` on the pytest command of the unit step, and
  the PC lane renders that command too. The env of the step keeps `SHARD_`
  names only. The id check records from the import of the conftest.
- ADVISORY (R7), not fenced: a test id made from `random`, `os.urandom` or the
  clock. The workers then collect different ids, and the run fails at once.
- The unit step prints a `SHARD-MONITOR` line each 30 s with the load, the free
  memory and the used swap. It changes no test.

**The measurement (2026-11-30).** The step "Run unit tests (this shard)" of the
serial FULL run 46448390047, and of the xdist run 46475024647 (head
`57166d7a5b`). Both runs use the same `.test_durations`.

| Shard | Serial | xdist | Gain |
|---|---|---|---|
| 1 | 40.1 min | 25.1 min | 1.6x |
| 2 | 26.3 min | stalled | none (see below) |
| 3 | 31.7 min | 14.0 min | 2.3x |
| 4 | 23.2 min | 15.9 min | 1.5x |
| 5 | 27.2 min | 12.4 min | 2.2x |
| 6 | 31.8 min | 14.4 min | 2.2x |
| 7 | 25.1 min | 12.7 min | 2.0x |
| 8 | 18.0 min | 11.0 min, red | none (the schema fault above) |

- The six shards that ended green take 179.1 min serial and 94.5 min under
  xdist, a gain of 1.9x. The slowest shard sets the time of pr-check. It falls
  from 40.1 min to 25.1 min, a gain of 1.6x. The target of about 3x is not met.
- Each test runs slower under xdist. On shard 1 the sum of the test times
  goes from 35.6 min to 69.9 min (1.96x). On shard 3 it goes from 27.8 min to
  37.4 min (1.34x). The four workers and the two Postgres services share
  4 vCPU, so 4 workers give about 2.8 workers of work on shard 1.
- One file sets a floor. `test_agent_map_r8.py` takes 14.0 min on one worker
  of shard 1 (7.2 min serial). `loadfile` cannot split a file.
- Each worker collects the whole tree. The first test starts about 2.6 min
  after the step starts.
- Shard 2 stalled. All four workers stopped within 10 s, at 17:43:37, after
  6 min of tests. No stack dump came in 50 min, although `faulthandler_timeout`
  is 900 s. The cancel took 4 min, and the log gained no line. That points to
  the runner and not to one test, for example a lack of memory. One collection
  of the tree holds 1.3 GB or more on the box. It is not proven. The
  `SHARD-MONITOR` lines of the next run give the evidence.
- Run 46505998117 proved it. On shard 2 the free memory fell by about 1 GB a
  minute, from 9.3 GB to 0.3 GB, and the swap filled. The log then stopped.
- The cause is in `tests/unit/test_mcp_edge_authority.py`. Its `_gateway()`
  built a new app for each request. Each app built the route contexts of the
  whole Projects router again. One process of `test_board_stats_filters_r8.py`
  grew from 0.3 GB to 4.3 GB in 5 min, and it did not end in 15 min.
- `_gateway()` now builds the app once, and it sets the overrides again on each
  call. The same file then holds 0.4 GB and passes in 150 s. The compact file
  holds 0.4 GB and passes in 159 s. The fix costs no speed. It keeps `-n 4`.
- The `SHARD-MONITOR` line also prints the tmpfs of the two Postgres services
  (`shmem`) and the four largest processes (`top`).
- `test_r8_files_build_their_schema.py` reads the tree, so it is a scanner. It
  is in the `safety` list of `tests/fences.json`.
- The structlog patch of `tests/conftest.py` skips when structlog is missing.
  The Windows job of the Tally bridge installs the bridge and pytest only, and
  it failed to load the conftest. `test_structlog_cache_off.py` imports the
  conftest with structlog and sqlalchemy blocked.
- `test_web_fetch_guard.py` measured one pause of 153 ms against its bound of
  150 ms. The worst-case read now takes the best of three tries, as
  `test_web_readers.py` does. The bound stays 150 ms. A read that stops the
  loop stops it on each try. Rule C of `test_no_new_clock_flakes.py` refuses
  a single try of `_longest_gap`. That file is a process fence, so it warns in
  build.
- Not chosen: `--dist loadgroup` runs each test with no group alone, so it
  breaks the file order that `loadfile` keeps. A serial pass would add a second
  pytest start to each shard.

- Run 46546404375 failed one test on shard 5, after its rerun:
  `test_mcp_edge_claim.py::TestTheClaimRaceWithRuns::test_a_claim_and_a_member_start_never_deadlock`
  gave 409 "This idempotency_key started another run". The race keys were
  fixed (`race-member-{n}`). pytest-rerunfailures runs the test again on the
  same module database, so the rerun reused the key of the first try. A local
  run of the race twice on one database gives the same 409 with the old keys,
  and 2 passed with the new ones.
- The three race tests of that class now take a new key for each call
  (`_race_key`). The cause of the first failed try is not known. A rerun
  hides its message, and 40 runs of each race on a loaded box passed.
- ADVISORY (R7), not fenced: a fixed idempotency key in an R8 test. A fixed
  key is safe on the first try. A rerun after a failure can meet it again,
  and then it fails with a 409 that hides the first failure. No fence: a key
  that a test replays on purpose looks the same as a key that it reuses by
  chance. The 16 files with a fixed key on 2026-12-01, with the count:
  `test_agent_claim_scope_r8.py` 1, `test_agent_client_stamp.py` 6,
  `test_agent_label_fence.py` 9, `test_agent_run_wait_ref_r8.py` 2,
  `test_app_requests_r8.py` 2, `test_mcp_edge_agent_runs.py` 15,
  `test_mcp_edge_archive.py` 1, `test_mcp_edge_assignees.py` 1,
  `test_mcp_edge_claim.py` 4, `test_mcp_edge_comment_edit_r8.py` 7,
  `test_mcp_edge_comments.py` 16, `test_mcp_edge_outside_decision.py` 1,
  `test_mcp_edge_task_writes.py` 4, `test_mcp_edge_write_clarity.py` 1,
  `test_pm_project_updates_r8.py` 4 and `test_pm_templates_r8.py` 1.
- `test_lock_probes_name_their_database.py` refuses a probe of `pg_locks` or
  `pg_stat_activity` that names no database and no pid. `pid <>
  pg_backend_pid()` is not a filter. `test_mcp_registry_r8.py` now names its
  database. The allowlist holds `test_reach_push.py::_foreign_waiters`: it
  counts waiters that it made itself, on keys of a fresh organization.
- ADVISORY (R7), not fenced: a test helper must not build a new FastAPI app for
  each request in a loop. Each app builds the route contexts of its routers
  again, and one worker grew by 0.8 GB a minute. No fence: an app for each test
  is fine and common, and a scan cannot tell a call per test from a call per
  request. The `top` field of `SHARD-MONITOR` shows the next one.

**The measurement of run 46541257528 (head `b681e8294e`).**

| Shard | Serial | xdist | Gain |
|---|---|---|---|
| 1 | 40.1 min | 16.8 min | 2.4x |
| 2 | 26.3 min | 10.1 min | 2.6x |
| 3 | 31.7 min | 14.0 min | 2.3x |
| 4 | 23.2 min | 13.3 min | 1.7x |
| 5 | 27.2 min | 11.8 min | 2.3x |
| 6 | 31.8 min | 18.0 min | 1.8x |
| 7 | 25.1 min | 9.8 min | 2.6x |
| 8 | 18.0 min | 13.5 min, one red test | 1.3x |

The eight shards take 223.4 min serial and 107.3 min under xdist, a gain of
2.1x. The slowest shard falls from 40.1 min to 18.0 min, a gain of 2.2x. The
target of about 3x is not met.

**Fences.** `tests/unit/test_xdist_worker_databases.py` (R8, in the `must_run`
list), `tests/unit/test_collection_ids_are_stable.py`,
`tests/unit/test_r8_files_build_their_schema.py`,
`tests/unit/test_lock_probes_name_their_database.py`,
`tests/unit/test_structlog_cache_off.py`,
`tests/unit/test_pytest_only_selected.py`,
`tests/unit/test_ci_unit_guard.py`, `tests/unit/test_ci_pc.py` and
`tests/unit/test_deploy_pipeline.py`.
**Verify:** run each of the nine files with `uv run pytest <file> -q`, with
both R8 variables set. The live test is one FULL pr-check run of the pull
request. Its shards must be green. The test steps of the eight shards must take
about half of their serial sum or less, and the slowest shard must gain 1.6x or
more. The target of about 3x stays a target. This slice does not meet it.

**CIV-4e-1c as built (task 4671).**

- The fault. Refresh PR 3247 read run 46565190167. That run is of PR 3176,
  which is open and runs pytest-xdist with `-n 4`. Main did not hold that code.
- The body of PR 3247 gave measured / recorded = 2.09. It named 13 scanners
  as new over budget. Contention between the xdist workers made both numbers.

*The source.*

- `refresh_test_durations.py` reads only a green FULL pr-check run of a merged
  PR. The run head must be the head that the PR merged with.
  `GET /repos/{o}/{r}/commits/{sha}/pulls` gives that fact.
- The refresh skips a run of an open PR. It also skips a run of an older head
  of a merged PR. Main never got the code of that head.
- It reads every live `test-durations` artifact, page by page. On 2026-12-01
  the 14 days held 266 artifacts, and one page of 100 held only 2.2 days.
- With no such run, it writes no file and opens no PR. It exits 1 with the
  reason. A failed `gh` call stops it the same way, and the message names the
  call and its error.
- The push batch of main is not a source. It skips the R8 suites, so its total
  is 85 min against 206 min for a FULL pr-check run. Those timings cut the
  pr-check shards wrong.

*The rule.*

- `scripts/scanner_budget_anchor.json` holds fixed file costs. Each cost is
  the median of 5 serial FULL runs of merged PRs (3122, 3229, 3220, 3246 and
  3241). It holds the 387 files of 5 s or more.
- `scanner_budget.durations_basis` is the median of cost over anchor cost, for
  the anchor files in `.test_durations`. The anchor cost selects each file,
  never the new cost.
- The fence and the refresh compute the basis live from `.test_durations`. No
  file stores it. So the basis always matches the file that it judges.
- Both rules multiply their limit by the basis. The basis is never under 1.0,
  so the limit is never under 30 s. A run that is not slower keeps the rule of
  CIV-4e-1.
- A raw median under 0.6 or over 3.0 fails loud. The fence goes red, and the
  refresh writes nothing.
- The band starts at 0.6 and not at 0.8, because the `.test_durations` of
  main gives 0.776 today. A band at 0.8 would turn every full audit red until
  the first refresh lands.
- The rule needs no worker count. A uniform slowdown flags no scanner. A file
  that grew more than the run as a whole still crosses.

**CIV-4e-1d: the xdist anchor (BUILT 2026-12-03, task 4905).** This block
replaces the numbers of the rule above.

- The anchor holds the median of 5 xdist FULL runs of merged PRs (3314, 3428,
  3411, 3494 and 3505). It holds 593 files.
- Every cost is now in xdist seconds. So `BUDGET_S` is 50 and `LEAVE_BELOW_S`
  is 34. The old 30 and 20 were serial seconds, and xdist read 1.68 times
  slower. The limit on `.test_durations` stays about the same (50.5 s before).
- `BASIS_BAND` is 0.55 to 3.0. A serial run (about 0.6) still gives a basis.
  A 0.5x hand edit still fails loud. Fence:
  `test_a_serial_run_passes_the_band_and_a_halved_file_does_not`.
- The five runs read 0.88 to 1.00 against the new anchor. One slow or fast
  runner can still print `RE-ANCHOR DUE` for a day.

*Why a fixed anchor (fix round).* The first build multiplied a stored basis by
the slowdown of each run against the file before it. It picked the probe files
by their old cost, so noisy files pulled the ratio low. The verifier measured
a product of 0.934 to 0.991 for each pair of real runs. A chain of 16
refreshes ended at 0.749.

A hand edit of `.test_durations` also moved that basis for good. The anchored
basis reads no earlier basis, so the noise and a hand edit cannot add up.

*The data.* The audit read 19 serial FULL runs and the one xdist run, from
2026-11-30 to 2026-12-01.

- Under xdist, the files of 20 s to 60 s ran 1.32 times slower than in the
  serial runs. The files under 1 s ran 1.59 times slower. So the anchor holds
  only files of 5 s or more.
- Against the anchor, the serial runs give 0.97 to 1.12. The xdist run gives
  1.35.
- With this rule, the xdist run flags 6 scanners and not 13. The serial runs
  flag 5 to 11, because their noise puts files near 30 s over the limit.
- `test_aroh_sql_test_script.py` (42 s to 65 s serial) crosses in every run.
  So does `test_no_direct_ai_vendor_calls_web.py` (42 s to 91 s serial).

*Re-anchor (ADVISORY).* No test fails when the anchor gets old. The refresh
only prints a line. The basis follows the growth of the suite and the
run speed. The verifier saw the runs outside the anchor go from 0.78 to 1.0 in
two weeks.

- The refresh PR body says `RE-ANCHOR DUE` when the raw basis leaves 0.9 to
  1.1, or when fewer than 200 anchor files ran. The line gives the raw basis
  and the count. `scanner_budget.reanchor_due` writes it.
- Fence of the line:
  `test_refresh_test_durations.py::test_the_body_says_re_anchor_due_when_the_anchor_is_old`.
- The first re-anchor from xdist runs is CIV-4e-1d (task 4905, below).
- Do not lower the top of `BASIS_BAND` to 1.5 for this. The xdist runs would
  then come too near the band.

1. Download the `test_durations.json` of at least 3 FULL runs of merged PRs.
   Take the runs of the shard setup that pr-check uses now.
2. Run `python scripts/scanner_budget.py --anchor <files> --source "<runs and PRs>"`.
3. Open a PR of its own. Put the printed lines in its body. They give the median
   ratio of `.test_durations` against the old and the new anchor.
4. The anchor is in `AUDIT_PATHS`, so the PR is a full audit.

*The manual refresh.* `pr-check.yml` (lines 378 to 380) says: download the
`test-durations` artifact of a green run and commit it. That text is now
wrong. Do it this way:

1. Pick a green FULL pr-check run of a merged PR, at the head that merged.
2. Run `python scripts/refresh_test_durations.py`. It picks that run, writes
   `.test_durations` and edits the list.

PR 3176 edits `pr-check.yml`, so this slice leaves that comment alone. After
PR 3176 merges, a follow-up changes the comment to name the script.

**Fences.**

- `tests/unit/test_refresh_test_durations.py`:
  - `test_an_open_pr_run_is_never_read`,
    `test_a_merged_pr_run_is_read_only_at_the_head_that_merged`,
    `test_no_merged_pr_run_opens_no_pr`, `test_the_refresh_pages_to_an_older_merged_run`
    and `test_an_api_error_is_named_and_writes_nothing`.
  - `test_a_chain_of_refreshes_at_one_speed_keeps_its_basis` (40 noisy
    refreshes stay within 10 %) and
    `test_a_hand_edit_does_not_move_the_basis_of_the_next_refresh`.
  - `test_a_run_outside_the_band_opens_no_pr` and
    `test_a_re_anchor_names_the_median_ratio`.
- `tests/unit/test_scanner_budget.py`:
  - `test_a_uniform_xdist_slowdown_flags_no_scanner` and
    `test_a_real_slow_scanner_is_still_flagged_under_xdist`.
  - `test_the_anchor_is_audited_and_names_its_source` and
    `test_a_basis_outside_the_band_fails_loud`.
- A mutation that puts back the stored cumulative basis fails the chain fence
  and the hand-edit fence.

**Verify:** the same command as CIV-4e-1.

**CIV-4e-5 as built.**

- The cause. On 2026-11-30, the repair step of 12 of 25 pr-check runs gave
  the full selection. Its reason was "a merge commit sits between the old head
  and the new head" (`scripts/ci_unit_guard.py`).
- `gate-meta` now records three values of the merge that a run tests: the
  base, the head and the tree.
- With no merge commit between the old head and the new head, the repair works
  as CIV-32 built it.
- With a merge commit there, the repair compares the two tested trees.
  `git merge-tree` rebuilds the old tree from the old base and the old head.
  The rebuilt tree must equal the tree that the old run recorded. The new tree
  is the tree of HEAD.
- The set is each file that failed in the old run, plus the reach of each file
  that differs between the two trees. The tree diff holds the PR's change and
  main's move, so the repair reads no other diff.
- Why not the diff from the old head to the new head. It can miss a file. Main
  changed `f` before the old run, and the PR's merge kept the PR's `f`. No head
  diff names `f`, and main's move does not name it. But the tested `f` changed.
  A fence holds this case.
- The head diff also holds each file that main changed before the old run.
  The old run tested those files already. The tree diff leaves them out, so the
  set stays small.
- The repair gives the full selection when any of these is true:
  - the new head does not descend from the old head (a force-push or a rebase),
  - the old run recorded no tree (a run from before this slice),
  - the rebuilt tree is not the recorded tree,
  - the tree diff selects the full suite by the rules of `affected_tests.py`,
  - a git command fails, or git is older than 2.38.
- **What a repair round skips.** It skips a test file that passed in the old
  run, when no file that differs between the two tested trees reaches it. A
  change since the old run, from the PR or from main, never makes it skip a
  test that the change reaches.
- The saving is a target, not a measurement: about 3 to 5 min at p50. A run
  from before this slice records no tree. So the first push after the merge of
  this slice gets the full selection. The `gate-meta` artifact expires after 7
  days.

**Fences.** `tests/unit/test_ci_unit_guard.py`. The tests use real git
repositories with an old head, a merge of main and a new head. They cover the
fallbacks: a rebase, no recorded tree, a wrong tree, a conflict and a git error.

**Verify:** `uv run pytest tests/unit/test_ci_unit_guard.py -q`. Then find a
pr-check run that comes after a merge of main. Open the summary of that run.
The section "Unit test selection" reads "repair mode" and "tested trees".

### CIV-4c · Every R8 skip of a release runs in the R8 gate (HIGH: deploy path)

**Status: BUILT (2026-11-07).** Branch `civ4c-r8-cover`. Task 1736.

**Why.** `r8_files()` finds an R8 file by a text match, one level deep. A
new file can get its database gate by import only, and name no mark. Then
`--r8` leaves it out. The `test` job skips it, and the R8 gate never runs
it. On 2026-11-07 the list held each such file, but no fence proved it.
Since task 6892 (2026-12-26) `r8_files()` follows such an import, and this
fence still catches a form that it does not read.

**Built:**
- The `test` job of deploy.yml writes a JUnit report to `junit/test.xml`.
  Its pytest command keeps `-x`, `-v`, `--reruns 1` and the fence ignore.
- A new step after the unit run writes `affected_tests.py --r8` to
  `r8_files.txt`. Then it runs `ci_unit_guard.py r8-covered`.
- The step has no `if:`. It runs only after a green unit run, so a red run
  stays red.
- `r8-covered` fails for each file that skipped for an R8 reason and is not
  in the list. A module that skipped at collection counts.
- An R8 reason starts with `CUSTOMER_CONSOLE_DATABASE_URL` or
  `TENANT_LADDER_DATABASE_URL`. Or it names `R8` and also a variable or
  "real Postgres". A platform skip is not an R8 reason. A skip that starts
  with a Redis variable of a suite is one since task 1856.
- It fails closed. No report, a report with no test, a missing list and an
  empty list each fail. The step also stops on an empty list before the
  guard starts.
- pr-check.yml gets no copy. Its shards have both databases, and its guard
  already fails on each R8 skip.
- `r8-suite`, `r8-gate`, `publish-release` and the release window did not
  change in this slice. Task 6915 later joined the gate and the window.

**Fence:** `tests/unit/test_ci_unit_guard.py` covers the rule with JUnit
reports in a temporary folder. `tests/unit/test_deploy_pipeline.py` covers
the step, its place, the old flags and the unchanged jobs.

**Files:** `.github/workflows/deploy.yml`, `scripts/ci_unit_guard.py`,
`tests/unit/test_ci_unit_guard.py`, `tests/unit/test_deploy_pipeline.py`.
**Verify:** `uv run pytest tests/unit/test_ci_unit_guard.py tests/unit/test_deploy_pipeline.py -q`.
AGENT-SAFE. **HIGH tier.**

### CIV-5 · A red batch names the PR that broke it

**Done when:**
- `scripts/bisect_main.sh <good_sha> <bad_sha> <test ids...>` does a binary
  search over the merge commits in the range. It runs only the failed tests,
  on the home box (the `ci_local.sh` lanes). It prints the first bad merge and
  its PR.
- A user timer on the box polls the batch runs every 5 minutes. On a red run,
  it reads the failed test ids from the JUnit artifact, runs the bisect, and
  posts the culprit on a Metorite task.

**Files:** `scripts/bisect_main.sh`, `scripts/home_server/`, `tests/unit/test_bisect_main.py`.
**Verify:** `uv run pytest tests/unit/test_bisect_main.py -q`, with a fixture
repo in which one known commit breaks one test.
AGENT-SAFE. STANDARD tier.

**Status: BUILT 2026-11-07** (task 1633, branch `civ5-bisect`). Not live: the
owner has not installed the timer.

**Built.**
- `scripts/bisect_main.sh <good> <bad> <test id>...` searches the first-parent
  commits in (good, bad]. It does not call `git bisect`. Each probe has a
  detached worktree in a temp dir, and the EXIT trap removes it. It checks
  first that the good commit passes and the bad commit fails, else it exits 3.
  A probe exit code of 0 is good and 1 is bad. Any other code skips the commit.
  Adjacent commits that cannot be judged give exit 4 and the range. The cap
  is 12 probes (exit 5). It prints `FIRST_BAD <sha> <subject> PR=<n or none>`.
- **A test that is not in the tree** (CIV-31e, 2026-11-15). The default probe
  is `scripts/probe_present_tests.sh`. The bisect calls it by the absolute
  path of the running checkout, because the probed commit can be older than
  the helper. An id is absent when its file (the text before the first `::`)
  is not in the tree. It is also absent when the collection exits 0 or 5, its
  file gives at least one node id, and its exact node id is not one of them
  (CIV-31f: the rule applies to each file). A file that gives no node id keeps
  its ids. A module-level skip (`pytest.importorskip`, or `pytest.skip` with
  `allow_module_level=True`) is such a file, and so is a file whose tests the
  `-m` filter deselects. pytest then runs those ids and exits 4 or 5, so the
  bisect cannot judge the commit. When every id is absent, the commit is good. A
  collection that exits with another code leaves nothing out. So while the
  file of an id is in the tree, a collection error never makes the commit
  good. An id whose file is not in the tree passes with no pytest run, also
  when the conftest does not load. An id that the `-m` filter deselects is
  absent when its file gives other node ids, because the collection applies
  that filter. CIV-31f: the helper removes a trailing CR
  from each id first. On 2026-11-14, 5 of 7 red runs stopped with exit 3,
  because each failed test was new in the range.
- **A known limit: a moved test** (CIV-31f). The bisect calls an absent test
  good. When a PR moves or renames the failed test, the commits before it do
  not hold the new name, so the bisect names the move and not the break. The
  automatic revert finds that its proof ran no test (§8.8, vacuous), and a
  person acts.
- **The two absent notes are a contract** (CIV-31f). The helper writes
  `these ids are absent from this tree, so they do not run:` with each id
  after it, and `ALL_ABSENT:` when no id is left. `auto_revert.py` reads both.
  Each text lives in one place on each side. Fence:
  `test_civ31f_the_absent_notes_are_one_contract`.
- **A skip is no pass** (CIV-31h). A pytest plugin of the helper records the
  outcome of each node id of the run. When pytest exits 0, the helper reads
  that record. A present id with a skip, an xfail or no run goes in a third
  note, `NOT_PASSED:`, in the same form. `auto_revert.py` reads it as
  `absent`. The helper still exits 0, so the bisect reads such a commit as
  good. When the record is not there or does not parse, the helper exits 3.
  The same fence holds the third note. §8.8 holds the rule.
- **Stdout is the answer line** (CIV-31e). The output of each probe goes to
  stderr. Exits 3 and 5 print their reason as the one stdout line, so the
  poller result names the reason and not a line of pytest.
- `scripts/home_server/bisect_poll.sh` is one poll pass. It acts only when the
  newest completed batch run is red and new. It finds the last green batch as
  the good sha, reads the failed ids with `scripts/junit_failed_ids.py`, runs
  the bisect and prints `BISECT_RESULT <json>`. State is `handled` in
  `~/.cache/metorite-bisect`. It never reruns or cancels a run.
- `scripts/home_server/systemd/metorite-bisect-poll.{service,timer}` are unit
  files. Nobody installed them.
- Fence: `tests/unit/test_bisect_main.py` (22 tests, a fixture repo and a
  shimmed `gh_cmd`) and `tests/unit/test_probe_present_tests.py` (40 tests).
  The second file holds the absent rule, the rule for each file, the CR and
  the exact match. It also holds one bisect with the default probe, the
  private network, and the run result of CIV-31h.

**By hand.** `bash scripts/bisect_main.sh <good> <bad> tests/unit/test_x.py::test_y`.
The default probe is `bash <checkout>/scripts/probe_present_tests.sh "$@"`. It
runs `uv run python -m pytest -x -q -p no:cacheprovider -- <the ids in the tree>`.
`PROBE_PYTEST_CMD` sets its pytest command.
Set `BISECT_TEST_CMD` to reuse a prepared lane or venv. `BISECT_TIMEOUT_S` and
`BISECT_MAX_PROBES` set the limits.

**Left for the owner.**
- Install the timer (steps in the service file).
- The script has no Metorite credentials. Since CIV-31 (§8.8), the automatic
  revert pass runs the poller and reads its `BISECT_RESULT` line. It writes
  each decision in `~/lanes/auto-revert.log`, and a lane session reads that log.
- The JUnit report is there (CIV-5b). The `test` job of `deploy.yml` runs
  pytest with `--junitxml=junit/test.xml`. It uploads the file as
  `unit-junit` on every run, a red run too. The poller reads that artifact
  (`BISECT_ARTIFACT`). It records a run with no failed test as "no failed
  test id". CIV-31 (§8.8) runs this poller and acts on its result.

### CIV-6 · Local tier: the affected tests by default, several runs at once on the box

**Done when:**
- `bash scripts/ci_local.sh` runs the CIV-2 selection. `--full` runs the whole suite.
- Each run on the box has its own checkout, so two runs never share a working
  tree.
- The box takes a second run when free memory allows it. Shards come from
  measured peak memory, not from a 2.5 GB guess.

**Files:** `scripts/ci_local.sh`, `scripts/ci_pc/`, `tests/unit/test_ci_pc.py`.
**Verify:** `uv run pytest tests/unit/test_ci_pc.py -q`, then two runs at
once on the box, both green.
AGENT-SAFE. STANDARD tier.

**Built (2026-11-04).** Measured on the home box with cgroup `memory.peak`: a
shard is 3.2 to 4.4 GB, a full run of 5 shards peaked at 17.7 GB, and the jobs
around the shards add about 5 GB. The slot defaults are 3 GB per shard and 5 GB
fixed (`scripts/ci_pc/slots.sh`). A 23 GB box takes two selected runs at once,
or one full run. Evidence: two selected runs at once, both green, in 245 s and
252 s. A selected run alone took 184 s. Two jobs run one at a time across runs,
because they read the whole Docker daemon or the CPU clock: `backup-restore`
and `frontend`. Two tests fail in every full run on the box, before and after
this slice: `test_attachment_ocr.py` and `test_web_reader_confine.py`
(`test_each_attack_works_unconfined`). That is a finding for the board. The PC
lane is unchanged in kind, but nobody ran `--pc` from Windows yet.

### CIV-7 · The harness says it (BUILT 2026-11-05 with CIV-3, done at merge)

**Done when:**
- CLAUDE.md §6 no longer says "pr-check runs every test on each PR". It names
  the tiers in §4.
- `engineering_practice.md` §1.3 and §7a, and `.claude/commands/next-ticket.md`,
  describe the tiers. Each one points here.
- Every open session is told.

**Fence:** the PROCESS fences that read those files. Re-run them.
AGENT-SAFE. LOW tier.

### CIV-8 · Cut the red rate

**Done when:** the last 50 red pr-check runs are sorted into real failures,
flakes and infrastructure. Each flake has a task, or a fix, or a quarantine
marker with a named owner. The red rate over the next 50 runs is under 20%.

**Verify:** the sorted table, in the task.
AGENT-SAFE. STANDARD tier.

**A PR also runs its database tests with no database (task 5744).** The shards
of pr-check have a database, and main's unit batch has none. So a database test
with no gate passed on the PR and turned main red. That was 8 of the 10 red
batches in the week to 2026-12-23. The `Lint` job now runs
`scripts/no_db_tests.py` on the database tests that the PR adds or changes. A
missing `_DB_GATE` blocks the PR there.

Limits: a changed helper or fixture file does not select the tests that import
it. A file with no gate, no R8 name and no `_r8` import is not selected. Fence: `tests/unit/test_no_db_tests.py`.

### CIV-9 · A faster full suite

**Done when:**
- The R8 ladder files clone one migrated template database, instead of
  applying the ladder per file.
- `test_crm_field_studio_r8.py` seeds once per module and splits, so no file
  takes more than 180 s.
- `.test_durations` is refreshed.
- The full suite's wall time is under 15 minutes.
- **R8 moves into the push batch** (the follow-up of CIV-4b). The R8 files
  must fit in the 120 minutes of `test` on one runner, with a margin. Then
  `test` gets pr-check's two services, the two variables and the guard. The
  push batch then finds an R8 break within one run, not at the release.

**Measured 2026-12-03 (task 1637).** The CRM and template slices are on main
(PRs #1828, #1831, #1838, #1852, #1933). The wall time is not under 15 minutes
yet. In release run 47043025303 the six R8 shards took 23 to 44 minutes, and
the unit shards took 9 to 23 minutes.

Two 50,000-row seeds took 371 s and 188 s there. The cause is old statistics:
when autovacuum read `studio_records` while it was small, the foreign key
check of each hot row takes a slow plan. A forced case of the rollup seed took
184 s, and 12 s with an `ANALYZE` between the two inserts. Both fixtures now
run it. This rule is advisory (R7): no test fails when a new seed omits it.

**CIV-9e (task 6590, HIGH: release path).** Each `r8-suite` shard runs four
pytest-xdist workers, one file at a time each, as pr-check does. Each worker has
its own two databases (`tests/conftest.py`), and both services keep their data in
memory. The file list goes through `scripts/pytest_only_selected.py`. The list,
the split, the guard and the 90-minute limit do not change.

**Measured 2026-12-23** on commit `54d673e743`. The test step of the slowest shard
took 25 minutes with four workers (trial run 51272487920). It took 47 minutes with
one process (release run 51256744738). The same 36,806 test ids ran with the same
results. The trial needed no retry, and the release run needed one. The lowest free
memory of the trial was 3.0 GB.

A shard fails when its report holds no test. Its log gets a memory line each 30 s.

Fence: `tests/unit/test_deploy_pipeline.py`.

**Files:** `tests/unit/_tenant_ladder.py`, `tests/unit/_customer_console_ladder.py`,
`tests/unit/test_crm_field_studio_r8.py`, `.test_durations`.
**Verify:** the same R8 files pass on a real database (R8), before and after,
with the wall times.
AGENT-SAFE. STANDARD tier.

### CIV-13 · The home box starts the 21:30 release (HIGH: deploy path)

Owner decision, 2026-11-05: "Box triggers 21:30" (D178). GitHub starts the
`30 21 * * *` cron 3.5 to 5.5 h late. Run 41949347780 started at 01:33 UTC,
so the window of 21:00 to 02:00 UTC often closed first.

**What changes.**
- A user timer of `dev` on the home box runs at 21:30 UTC. It runs
  `scripts/home_server/nightly_release.sh run`. The script dispatches
  `deploy.yml` on `main` with `nightly=true`, and logs the URL of the run.
- A NIGHTLY run is a schedule run or a dispatch with `nightly=true`. A
  nightly dispatch says "nightly" in its run name, because the runs API does
  not return the inputs.
- `RELEASE_HOLD` and the window hold a nightly dispatch, as they hold the
  schedule. A nightly dispatch with `skip_tests` does not publish.
- A night ships once. The step `once` of `release-gate` holds a nightly
  run when another nightly run's `publish-release` passed since 21:00 UTC.
  After midnight, it looks back to 21:00 on the day before.
- The cron stays as the backup.

**What does not change.** A plain dispatch behaves as before: no hold, no
window, and `skip_tests` still publishes. A push behaves as before. Its run
name stays its commit message.

**The choices.**
- A rerun (`run_attempt` 2 or more) skips the check, as it skips the clock.
- A plain dispatch never counts. The owner's dispatch of 2026-11-05, run
  41969146897, does not hold a nightly run.
- When the API gives no answer, the run SHIPS and warns. A second ship of
  one night is one more apply. A lost night holds a day of merges back.
- ⚠️ A race is possible and benign. Two nightly runs can both pass `once`
  before either publishes. The push of the same sha is then a no-op, and
  `deploy-production` serialises the two deploys. A newer sha makes one
  more restart. No concurrency group goes on `publish-release`, because
  `test_deploy_pipeline.py` bans it.
- The script refuses outside 21:00 to 01:00 UTC. The tests take about
  40 min, and a late `Persistent=true` start must not ship in working hours.

**Acceptance.**
1. A nightly dispatch is held by `RELEASE_HOLD`, and it obeys the 21:00 to
   02:00 UTC window. It cannot skip the tests.
2. A plain dispatch behaves as today, and the tests pin it.
3. A nightly run does not publish when another nightly run's
   `publish-release` passed since 21:00 UTC. A rerun is exempt.
4. The timer, the service, the script and the install step exist, with the
   clock guard and the log of the run URL.
5. D178 and the doc lines are in place.

**Files:** `.github/workflows/deploy.yml`,
`scripts/home_server/nightly_release.sh`,
`scripts/home_server/metorite-nightly-release.service`,
`scripts/home_server/metorite-nightly-release.timer`.
**Fence:** `tests/unit/test_daily_release.py` and
`tests/unit/test_nightly_release_box.py`.
**Install (owner, on the home box, as `dev`):**
`bash ~/Metorite/scripts/home_server/nightly_release.sh install`. It turns
on linger, copies the script, and enables the timer. In WSL, the Windows
task "Metorite WSL keep-alive" keeps the distro up.
HIGH tier.

D194 (CIV-21) moves this timer to three slots. The text above keeps the
record of 2026-11-05.

### CIV-21 · Production releases three times a day (HIGH: deploy path)

**Status: BUILT 2026-11-07** (task 2210, branch
`civ21-three-releases-mt-06e30527`). Owner decision, 2026-11-07 (D194). It
supersedes D145 point 5 and the time in D178 point 1.

**What changes.**
- Production moves three times a day: at 05:30, 13:30 and 21:30 UTC. That
  is 11:00, 19:00 and 03:00 IST.
- `deploy.yml` has three crons: `30 5 * * *`, `30 13 * * *` and
  `30 21 * * *`.
- The step `clock` of `release-gate` opens a window for each slot. Each
  window opens 30 min before its slot: 21:00 to 04:00, 05:00 to 12:00 and
  13:00 to 20:00 UTC. Each window closed 2 hours sooner until 2026-12-27
  (D194 point 2, task 6915). The windows do not overlap. A late nightly run waits
  for the next slot. A person's rerun is not held.
- A slot ships once. The step `once` looks back to the open time of the
  window of the current slot. That is the latest of 05:00, 13:00 and 21:00
  UTC that is not after now.
- The home box timer has three `OnCalendar` lines. The script dispatches
  only from 21:00 to 01:00, 05:00 to 09:00 and 13:00 to 17:00 UTC.

**What does not change.** The input `nightly`, the step id `once`, the
output names and the unit name keep their names. `RELEASE_HOLD`, the R8
gate, the full-suite rule and a plain dispatch behave as before.

**Acceptance.**
1. Each slot has a cron, a window and a timer line. A test fails when one
   is missing.
2. The windows do not overlap, and a test fails when two do.
3. A nightly run in a slot does not publish when another nightly run
   published since the window of that slot opened.
4. D194 and the doc lines are in place.

**Files:** `.github/workflows/deploy.yml`,
`scripts/home_server/nightly_release.sh`,
`scripts/home_server/metorite-nightly-release.service`,
`scripts/home_server/metorite-nightly-release.timer`.
**Fence:** `tests/unit/test_daily_release.py` and
`tests/unit/test_nightly_release_box.py`.
**Install (owner, on the home box, as `dev`):** run
`bash ~/Metorite/scripts/home_server/nightly_release.sh install` again
after the merge. Until then the box fires at 21:30 UTC only.
HIGH tier.

### CIV-22: the box's local CI can be green (task 2288)

**Status: BUILT 2026-11-08** (slices 1 to 3; the one-day measure of slice 4 is open). STANDARD tier.
Every box run from 2026-11-07 ended red on one or two tests of thousands that fail
only on the box, so no box run could be a gate, and the box ran 10 checks in 12.5
hours with its CPU about 78% idle.

**The list.** `scripts/ci_pc/box_known_env.txt` names the unit tests that fail on
the box for a reason of the box. Each entry has the test id, a reason a reviewer
can check, an open task, and a piece of the failure message of the box fault. The
same test with another message is a real failure. Keep the list short (10 at
most), and do not list a flaky test or a bug. When a unit shard of a local run
fails with pytest exit code 1, and every failed test of its report is in the list
with its message, the shard counts as "expected". The test still runs, and the log
still shows it. GitHub's pr-check never reads the list.

**The verdict.** `run_suite.sh` prints one line, and writes it to `$RUN/verdict`:
`GREEN|RED <full commit id> <selection|full> expected=<n> [unexpected=<jobs>]`.
Only a failure outside the list makes the run RED.

**The hand-over.** `lane_handover.sh` refuses a PR until the LAST verdict line of the
head commit is GREEN (a selection run counts, as it does for the CIV-6 default).
Off the box it refuses. Lane rule 14 must name this step. Use
`bash scripts/ci_local.sh`; the slots of CIV-6 let several runs go at once.

**Open.** Measure the GitHub red-run rate and the BACK rate one day after the
change. A box status that replaces a GitHub check, and branch protection, need the
owner (task 1907).

**Files:** `scripts/ci_pc/box_known_env.txt`, `scripts/ci_pc/box_verdict.py`,
`scripts/ci_pc/run_suite.sh`, `scripts/home_server/lane_handover.sh`.
**Fence:** `tests/unit/test_box_verdict.py`, `tests/unit/test_lane_handover.py`.

### CIV-20: fewer PRs sent back (task 2207)

**Status: slices 1 and 3 BUILT 2026-11-07. Slice 2 is CIV-8** (PR 1872, merged).
STANDARD tier. Of the PRs that lane-merge handled from 2026-11-06 22:05 UTC,
21 went BACK, about 1 in 3. The causes: 8 merge conflicts, 6 a missing
"Visual review:" line, 6 a red test, 1 a migration number below main's highest.

**Slice 1.** `scripts/home_server/lane_handover.sh <PR> <task> <worktree> <lane>
<note>` is the one way a lane hands a PR over. It appends the line to
`~/lanes/merge-queue.tsv` only after these checks pass: the worktree is clean
and sits at the PR head, the body has the Visual review line when the diff
touches `workbench/control_plane/src`, a trial merge of `origin/main` has no
conflict, and each new migration number is above main's highest and free of
other open PRs. A failed check prints the reason and appends nothing.
**Fence:** `tests/unit/test_lane_handover.py`.

**Slice 3.** `.gitattributes` gives `project-docs/INDEX.md` the `union` merge
driver, so two PRs that each add a row no longer conflict. A fence checks that
no spec row repeats in one section. Other append-only files stay out: a union
there would keep both sides of a real clash in one line.
**Fence:** `tests/unit/test_index_union.py`.

**Open.** The lane rules live outside the repo. Rule 14 must name
`lane_handover.sh`. The done test is a BACK rate under 1 in 10 over 20
hand-overs.

### CIV-19: the lane keeper (task 2206)

**Status: BUILT 2026-11-07** (task 2206). STANDARD tier.
On 2026-11-07 the box lanes sat idle for about 5 hours. An account switch ended
the turn of 8 lanes. The loops that wake lanes ran on the owner's PC, and the
PC went quiet.

A box user timer runs `lane_keeper.py` every 10 minutes. Only the lanes named in
`~/lanes/keeper-lanes.txt` (one name per line) may wake, and with no file nothing
wakes. The keeper reads `claude agents --json` and keeps the newest session of
each listed lane. A lane is ended when the state is done, blocked or idle and the
transcript is more than 10 minutes old. A lane in a `sleep 600` has state
working, so the keeper leaves it alone. The keeper also leaves a lane alone when
it has a busy session. That is a busy session with the lane's name, or a busy
session of any name whose transcript header names the lane.

**The fork rule (2026-11-08).** A resume of a session that still runs starts a
copy. The first keeper woke the old session again at each pass, and lane-merge
reached 3 live copies. Now the keeper runs `claude stop <old id>` while the old
session has a process, and it resumes only when the stop worked. The resume is
`claude --bg --resume <id> -n <lane> --remote-control=<lane> <note>`. One session
of the lane is left, and it has the lane's name, so the next pass finds it. The
busy check reads the header of a busy session's transcript: a fork copies the
header of its parent, so it still starts with the lane's name.

A lane wakes once in 30 minutes. After an account change the keeper wakes every
ended listed lane once, with no cap. Each wake goes to `~/lanes/keeper.log`.
The keeper stops only the ended session that it is about to resume, and it
never starts a new lane. `lane-chat` and `lane-bill` are also on the default skip
list, because they wait on the owner.

The account switch is a hook. `KEEPER_SWITCH_CMD` names the command, and the
keeper gives it `KEEPER_SKIP_ACCOUNTS`. The keeper does not run it while the box
sits on a skip-list account. The repo holds no switch command, so the owner
supplies it.

**Files:** `scripts/home_server/lane_keeper.py`,
`scripts/home_server/metorite-lane-keeper.service`,
`scripts/home_server/metorite-lane-keeper.timer`.
**Fence:** `tests/unit/test_lane_keeper.py`.

### CIV-ORCH: the orchestrator watch on the box (task 4058)

**Status: BUILT 2026-11-27** (task 4058). HIGH tier, because it changes the
box path. The timer ships disabled.

The orchestrator and its watch loop ran on the owner's PC. When the PC shut
down, nothing watched the lanes. Now the box does it, in two parts.

`metorite-orch-watch.timer` runs `orch_watch.py` every 5 minutes. One pass
checks three rules. (a) A listed lane is idle for more than 30 minutes, or
active for more than 60, and it is not on `~/lanes/orch_resting.txt`. (b) A
new `BACK`, `HOLD` or `RED` line is in `~/lanes/merge-queue.log`, or a new
`BACK` or `RED` line is in `~/lanes/merge-bot.log`. (c) Lane-merge
wrote no NOTE line and no transcript record for 90 minutes.

Each new event is one line in `~/lanes/orch-events.log`. A state file stops a
repeat while the condition stays the same.

The lane keeper wakes `lane-orch` when that log has lines after the cursor of
lane-orch. It wakes it one time for each new batch, and never while it is
busy. Only events wake lane-orch. The plain keeper wake leaves it out. `lanes/lane-orch.md` is its role. It never merges, deploys or flips a flag.

To start it, the owner or lane-devx installs and enables the timer, and adds
`lane-orch` to `keeper-lanes.txt` (`docs/home_box.md` §3.10).

**Files:** `scripts/home_server/orch_watch.py`, `orch_watch.sh`,
`metorite-orch-watch.service`, `metorite-orch-watch.timer`, `lane_keeper.py`,
`lanes/lane-orch.md`.
**Fence:** `tests/unit/test_orch_watch.py` and the `test_civ_orch_*` tests of
`tests/unit/test_lane_keeper.py`. The first file tests each rule, the repeat,
the resting list and the timer. The keeper tests check one wake for each batch.

### CIV-LIVE: the lane keeper brings a lane back by itself (task 4060)

**Status: BUILT 2026-11-27** (task 4060). HIGH tier, because it changes the
box path. Stacked on CIV-ORCH.

Owner, 2026-11-26: lanes stopped on usage limits, network drops, memory kills
and sign-outs, and each one waited for a person. Now the keeper reads why the
last turn of a lane ended. `stop_cause()` reads the transcript tail. The
causes are `network`, `usage`, `credits`, `signout`, `memory` and `normal`.
LIMIT-1a (task 4702) added `credits`. `agent_coordination.md` §3.12.20 owns it.

- `network`: a wake at the first keeper pass after 2, 5, 15 and 30 minutes,
  for each lane. The timer runs every 10 minutes. A good turn resets the wait.
- `usage`: no wake before the reset time plus 2 minutes, or 60 minutes with no
  reset time.
- `credits`: no wake for 60 minutes. An account change wakes it.
- `signout`: no wake, and one NOTE line in `~/lanes/merge-queue.log`. The
  NOTE names §5.1 of `docs/home_box.md` for a Claude account, and §5.2 and
  §5.3 for the Metorite MCP. Only an error result of a `mcp__metorite__*`
  tool counts.
- `memory` and `normal`: the CIV-19 rules.

- `lane-orch` keeps its event wake, but not on a sign-out or in a `usage` or
  `credits` wait.

The keeper writes `~/lanes/lane-stops.tsv`, one row for each stop of a fault
cause. It removes a closed row after 30 days. The weekly review (CIV-10) puts
a table of the hours lost by lane and cause into the prompt of its session. `docs/home_box.md` §3.7 holds the operator view.

**Files:** `scripts/home_server/lane_keeper.py`,
`scripts/home_server/delivery_review.sh`, `.claude/commands/delivery-review.md`.
**Fence:** the `test_civ_live_*` tests of `tests/unit/test_lane_keeper.py`, and
`tests/unit/test_delivery_review.py`.

### CIV-10: the weekly delivery review (task 1643)

**Status: BUILT 2026-11-07** (task 1643, branch `civ10-review`). STANDARD tier.
Owner directive, 2026-11-04: revisit the workflow and CI each week.

A box user timer runs `/delivery-review` each Monday at 07:00 UTC. The command
measures CI, reads the Metorite items through the MCP, and posts one report
task. It opens one fix task for each item over its threshold, under epic
task 1628. The thresholds live in the command file.

**Files:** `scripts/delivery_metrics.py` (read-only, stdlib, prints one JSON
object), `.claude/commands/delivery-review.md`,
`scripts/home_server/delivery_review.sh`,
`scripts/home_server/metorite-delivery-review.service`,
`scripts/home_server/metorite-delivery-review.timer`.
**Fence:** `tests/unit/test_delivery_metrics.py`.

**The owner does two things.** Install the timer (the unit header says how).
Confirm the headless command in `delivery_review.sh`, because the repo holds
no tested launcher. The first run is manual:
`python3 scripts/delivery_metrics.py --days 7` on the box.

**Known limits.** A selection miss is matched through `commits/<sha>/pulls`,
because a squash merge gives main a new sha. A red batch with no PR run in the
window is not counted. Run time is `updated_at` minus `run_started_at`, so a
rerun counts with its last try only. A red run that a rerun turned green
counts as green.

**The whole week (task 5755).** The script reads the run lists day by day, with
no cap below 5,000 runs. It reads the jobs of an even sample of 300 pr-check
runs, and of up to 300 red ones. Every failed read gets one more try with a
longer limit, and the script ends by itself after 9 minutes. The CI metrics say
which span they cover.

Until 2026-12-23 it read only the newest 200 runs, so a busy week looked like
its last 14 hours. Numbers from before that date do not compare with later ones.

## 6. Order

CIV-2 and CIV-4 start now, beside each other. CIV-4b follows CIV-4. It is a
sharded R8 gate. It runs on each release slot and on a dispatch, beside
`test`, and `publish-release` needs it green. CIV-3 merges only after CIV-4b,
because the PR gate then skips R8 suites that CIV-4b still covers. CIV-7
lands with CIV-3. CIV-5, CIV-6, CIV-8 and CIV-9 follow, in any
order.

## 7. Tasks

The Metorite epic is task 1628, under the Developer Workflow project. Each
slice has one subtask:

### CIV-17 · pr-check sizes its unit shards to the selection (task 1988)

The org is on GitHub Free: 20 jobs at once for every repo. One pr-check run
used about 17, and 13 box lanes pushed at once on 2026-11-06. Runs queued for
1 to 3 hours. CIV-3 made a shard run only the selected tests, but all six
shard jobs still started for an empty selection.

**What changes.**
- The `changes` job also puts out `shards`, a JSON list: `[]` for an empty
  selection, `[1]` for 40 test files or fewer, `[1,2,3]` for 120 or fewer, and
  `[1,2,3,4,5,6]` otherwise. `scripts/ci_unit_guard.py` owns the rule
  (`SHARD_TIERS`). The limits are a first guess. Re-pick them from the next 10
  PRs.
- The `test` matrix reads `fromJSON(needs.changes.outputs.shards ||
  '[1,2,3,4,5,6]')`, so a failed `changes` job runs all six. `--splits` comes
  from the pick step, which calls the same function.
- The `test` job does not start for `[]`, because GitHub fails a matrix with
  no values. `Unit tests` still runs (`if: ${{ !cancelled() }}`). It passes a skipped
  `test` job ONLY when `changes` succeeded and `shards` is `[]`. Any other skip
  stays red (#1077).
- Drafts are NOT skipped. The first design skipped the heavy jobs on a draft.
  A skipped required check leaves a passing twin on the head SHA (#1077), and
  skipping the browser suite breaks D-PM-21. So every job runs on a draft too.

**Fence:** `tests/unit/test_ci_unit_guard.py`, `tests/unit/test_fence_lists.py`.
**Verify:** a docs-only PR starts no shard and `Unit tests` passes. A PR that
breaks one test turns `Unit tests` red. Compare jobs per PR before and after
on 10 PRs.
AGENT-SAFE. STANDARD tier, with an Opus diff review.

**The SAFETY floor (built 2026-12-24, task 1988).** Each of the 87 finished
pr-check runs of 2026-12-24, 04:21 to 11:18 UTC, started 8 shards. The cause is a floor and not the
diff. The files of `python.safety` run on each pull request, and they alone
held 1,986 s of `.test_durations`. That is 7 shards of 300 s before one test of
the diff. The list keeps each file, and each check stays as strict. The same
checks got faster:

- The nine cases of `scripts/premerge.sh` that wait for a time limit now run at
  the same time (`tests/unit/test_premerge_caps.py`). They took about 368 s one
  after the other. The file now takes about 88 s, the time of its longest case.
- The source scans of twelve test files parsed each Python file of the tree. A
  scan that looks for a name now parses only a file that can hold the name
  (`may_hold` in `tests/unit/_word_check.py`). `may_hold` sees each spelling
  that Python reads as the name: a split string, an escape and a full-width letter.
- A scan that two tests of one file made twice now runs once.

`may_hold` skips a file with no name in it, also when that file does not parse.
`test_no_copilot_sdk.py::test_every_scanned_file_parses` still parses `apps/`
and `packages/` and names such a file, and the blocking `ruff` step of pr-check
reports it in each folder except `workbench/` and `infra/`, which ruff does not
read. No changed scan reads a Python file there today. The new floor comes from the next timing refresh
(CIV-33b).

**Fence:** `test_the_word_check_sees_each_string_that_python_sees` in
`tests/unit/test_service_identity_and_webhook_auth.py`.

**The goldens of the chat text (built 2026-12-26, task 5471).** Two suites hold a hash of
the system text of a chat turn, and one also holds a hash of the tool list. A text edit changes a hash. The
import graph reaches the suites only through `_tool_injection`, a hub, and lost them. So a pull request
stayed green and `main` went red. A change at a path of `CHAT_TEXT_PATHS` now always runs
`CHAT_TEXT_GOLDENS` (about 16 seconds). **Fence:**
`test_a_change_to_the_chat_text_runs_its_goldens` in `tests/unit/test_affected_tests_real_tree.py`.

**A test that lists its own data (built 2026-12-30, task 7314).** A scan test lists
source files, so each Python change runs it. A test that lists a temporary folder
calls `names()`, `below()` or `files_below()` of `tests/unit/_data_folder.py`, and
then it is no scan test. The helper refuses a folder of the repository. A test that
lists data files uses a literal pattern, for example `glob("*.sql")`. Fences:
`test_the_data_folder_helper_*` and the count limit in `tests/unit/test_affected_tests.py`.

**The scan map (CIV-33f, built 2026-12-25, task 6838).** A scan test lists source
files, and no rule on its text can say which ones. So each Python change ran all 551 scan tests.
`scripts/scan_map.py` now runs each scan test alone and records each folder that it
lists and each file that it reads. The result is `tests/scan_map.json`.
`affected_tests.py --gate` leaves out a scan test only when all of these are true:

- The map has an entry for it.
- The test, each repo file that did its listing, and each test helper or script that it names
  have the same text as at the measurement. So have each test module that it imports and each
  data file that it read.
- No changed file is in a folder that it listed, and it read no changed file.
- No changed Python file is beside a module that it loaded. A test can load a router by a name
  from a manifest, and no import rule sees that. The modules that every test loads do not count.
- The change adds no path that the test looked for and did not find.
- The change deletes no file. The map does not hold the paths that a test only asked for.
- The test is not in `python.safety`. Those files run on each pull request, as before.

In each other case the test runs. A test that starts another process always runs,
because no record shows what the child reads. The batch of main runs every test, so a wrong
entry turns main red and does not stay hidden. The nightly timing refresh (CIV-33b) measures the
new and the edited scan tests. An R8 scan test needs `scripts/dev_db.sh` and a run by hand.

**Result.** 536 of 553 scan tests have an entry, and 443 of them are not SAFETY. A replay of the last 400
commits of main gives the recorded time of the scan tests that are not SAFETY:

| Commit | Before | With the map (mean) |
|---|---|---|
| Only files below `tests/` | 3,639 s | 1,578 s |
| App code | 3,639 s | 3,043 s |

Most scan tests list all of `apps/` or `packages/`, so an app change keeps them.

**Fence:** `tests/unit/test_scan_map.py`.

**The map of what each test runs (CIV-33g, task 6870).** Slice 1 is built 2026-12-26. It is a
shadow. In the import graph, almost every test reaches almost every module. On a sample of 40
test files and 24 commits, the gate picked 78% of the test time. Only 27% of the time ran a
function in a changed file. The gate also left out tests that did run one.

- Each FULL run of pr-check loads `scripts/ran_map_plugin.py`. It records the files of the repo
  that run a function in each test file. The run keeps one map as the artifact `ran-map` for 14 days.
- `scripts/ran_map.py report --map ran_map.json` compares the gate with the map for the last
  commits of main. It counts the commits that the map cannot answer for. Examples are a migration,
  a data file and a module with no function.
- The recorder sees functions only. A change of a constant or a decorator has to keep the gate.
- No gate reads the map. Slice 2 needs 7 days of maps and a count of the misses.
  A miss is a test that went red on main and that the map leaves out.

**Fence:** `tests/unit/test_ran_map.py`.


| Slice | Task | Slice | Task |
|---|---|---|---|
| CIV-1 | 1629 | CIV-6 | 1634 |
| CIV-2 | 1630 | CIV-7 | 1635 |
| CIV-3 | 1631 | CIV-8 | 1636 |
| CIV-4 | 1632 | CIV-9 | 1637 |
| CIV-5 | 1633 | CIV-4b | 1711 |
| CIV-17 | 1988 | CIV-13 | 1721 |
| CIV-10 | 1643 | CIV-4c | 1736 |
| CIV-21 | 2210 | | |
| CIV-20 | 2207 | | |
| CIV-22 | 2288 | | |
| CIV-19 | 2206 | | |
| CIV-ORCH | 4058 | | |
| CIV-LIVE | 4060 | | |

The slices of §8 have their own table in §8.5.

---

## 8. Merge to main as fast as we build (D218, 2026-11-12)

**Owner request, 2026-11-12:** "push code as fast as we develop it". The three
release slots stay (D194). Testing and the merge to `main` go as fast as the
quality allows. Task 3051 (CIV-26) holds this plan.

**Land before build (2026-11-26).** The owner directive that built work must reach production before new work starts is `engineering_practice.md` §7b. It holds the claim gate, the landing sweeper, zero orphans at a stop, done means live and the "built, not live" view (tasks 4040 to 4046).

### 8.1 The rule

**A PR waits only for the tests that its change can break. Each test runs once
before the merge. The full suite runs after the merge, and a bot undoes a
break.**

1. **One gate before the merge.** GitHub pr-check is the gate. `ci_local.sh`
   becomes optional (CIV-27).
2. **Merge on green.** A script merges a green PR when its trial merge with
   today's `main` is clean. The script does not test the PR again after
   `main` moves. D176 stands: we use no merge queue (CIV-28).
3. **Ship green.** Each release slot ships the newest commit that passed the
   full suite. A red tip of `main` holds no release. The R8 gate still runs
   (CIV-30).
4. **Undo a break.** A bot bisects a red batch, reverts the culprit through a
   revert PR, and opens its task again. One week of dry run comes first
   (CIV-31).
5. **Preview the flag.** A slice behind a flag that is off merges on green.
   The owner preview moves to the flag flip (CIV-36).
6. **Route the models by job** (§8.6, CIV-37).
7. **Watch the quality.** The weekly review reads the revert share, the
   minutes that `main` is red, the hotfixes and the selection misses. A revert
   share over 5% for 7 days brings the strict gate back for that area
   (CIV-38).

Each point binds when its slice merges. Until then the old rule holds.

### 8.2 Why (measured 2026-11-12)

| Fact | Number |
|---|---|
| Merges a day | 50 on average. Peaks of 101 (11-07) and 91 (11-11) |
| PR open to merge (133 PRs since 11-09) | Median 1.8 h, p90 18.9 h |
| One pr-check run | Median 32 min, p90 41 min. Runner wait about 0 |
| pr-check runs for each branch | Median 2, p90 4 |
| Red pr-check runs, 7 days | 62%. 36 of 70 red runs failed only the browser suite |
| Unit shard test step | 14 to 33 min |
| Test files that a PR selects | Median 337 of 1,734. 4 of 22 commits ran the full suite |
| Last green run to merge | Median 15 min, p90 2.6 h |
| `main` batch | 50 min, 15% red. 5 of 12 red batches came after a green PR |

Before each push, `ci_local.sh` ran the PR suite again. It took 17 to 50 min,
plus lock waits of up to 1 h (session notes, not measured on 11-12). So a
slice ran the same tests three or four times before its merge. Half of the red
runs came from a check that blocks nothing.

**Sources.**
- Anthropic, "Redesigning source control" (Scion): land with no global lock,
  test after the land, and revert fast.
- `github.com/CarterT27/scion` and `github.com/tinyhumansai/openscion`: two
  clean-room builds of that design.
- `github.com/feder-cr/git-ai`: a green ref, an automatic revert with brakes,
  and conflict rules whose model fixes are only proposals. Its benchmark: 26
  to 29 tries for each landed change when each agent tests again after the
  tip moves.

### 8.3 Before and after

| Step | Before | After |
|---|---|---|
| Local run | `ci_local.sh` before each push | Optional (CIV-27) |
| PR CI | 32 min, with red noise from the browser suite | About 22 min, then about 10 min (CIV-29, CIV-33) |
| A red run | The full PR selection again | The failed tests and the tests that the fix reaches (CIV-32) |
| `main` moved | Merge `main` in and test again | Merge when the trial merge is clean (CIV-28) |
| The merge | A session merges. Median 15 min after green | A script merges in about 1 min (CIV-28) |
| After the merge | An agent watches the batch. A red `main` holds the release | Nobody waits. A bot reverts. The release ships green (CIV-30, CIV-31) |
| Production | Three slots, the full suite and R8 | The same |

**Estimates, not measurements.** Code done to merged: median about 2.3 h now,
about 35 min after rung 0, and about 15 min after rung 2. The merges a day that
GitHub's 20 free runners carry: about 75 now, about 200 after rung 0, and about
450 after rung 2. The rung demos measure them.

### 8.4 What keeps the quality

- Every test still runs. A PR runs what its change reaches. Each batch on
  `main` runs the full unit suite. Each release runs the full suite and the R8
  suites on real databases.
- A release ships only a green commit.
- A HIGH slice keeps its full loop. The verifier is never the implementer.
- The browser suite stays the UI fence on frontend PRs (D-PM-21, CIV-24).
- **The trade.** Some breaks reach `main` for up to one batch, about 50 min,
  before the bot undoes them. That happens today too: 15% of batches are red.

### 8.5 Slices and rungs

Each rung ends in a demo (D211). Each slice of a rung blocks its demo task.

| Slice | Task | Rung | Tier | What |
|---|---|---|---|---|
| CIV-26 | 3051 | – | LOW | This section and D218 |
| CIV-27 | 3052 | 0 | LOW | `ci_local.sh` is optional. A lane pushes once per round |
| CIV-28 | 3053 | 0 | STANDARD | The merge bot. CIV-28b (task 3070): a tier floor from the diff, a retry on "Base branch was modified", and BACK after a second cancel. CIV-28c BUILT 2026-11-14 (task 3229): `scripts/hand_over.sh` hands a PR to the bot from any machine, and `--wait` keeps the session as the actor until the bot's DONE or BACK line. The box refuses early what the bot would send back, and the bot posts each BACK on the PR. |
| CIV-29 | 3054 | 0 | STANDARD | Browser suite: inherited failures, the specs of the changed area, the full suite after merge. CIV-29a BUILT. CIV-29b BUILT 2026-11-14 (tasks 3054 and 3145): the diff of `changes` is `HEAD^1..HEAD` on the merge ref. So a later change on main no longer starts the suite. The unit gate (`--gate --base`) reads the same range. The Visual review step reads the same range (CIV-39). CIV-29d BUILT 2026-11-14 (task 3054): `scripts/e2e_spec_map.json` maps a changed path to its browser specs, and `scripts/e2e_select.py` picks them for the 3 shards. A shared or unknown path runs every spec, and a diff with no web code runs none. `tests/unit/test_e2e_select.py` fences it. CIV-29e BUILT 2026-12-22 (task 3054): the full suite has 6 shards, and a partial selection takes one for each 8 specs. The count changed because shard 1 of 3 took 39 of its 40 minutes and two nightly runs were cancelled there. |
| CIV-36 | 3061 | 0 | LOW | The preview gates the flag |
| CIV-37 | 3062 | 0 | LOW | Model routing by job |
| CIV-38 | 3063 | 0 | LOW | The quality numbers and the rollback rule |
| CIV-30 | 3055 | 1 | HIGH | The green pointer. A release ships green. CIV-30c BUILT 2026-11-14 (task 3121): the status `green/main` marks a batch when GitHub refuses the ref, and a slot run picks at its slot (§8.7). CIV-30b BUILT 2026-12-01 (task 3079): the batch readers (the bisect poller, stop the line and the weekly metrics) read the unit batch job, not the run, and the health check names a red main (§8.7) |
| CIV-31 | 3056 | 1 | HIGH | Automatic revert, with a dry run first. **BUILT 2026-11-14**, dark (code default `off`, unit `dry`). §8.8 holds the design. CIV-31b BUILT 2026-11-14 (task 3212): the pass reads `main` until it holds still, closes an open revert PR when a fix lands, ends the watch of a PR that a person merged or closed, and stops at 14 hours. The merge bot merges a revert PR only after the pass tested the tip of `main`. The HIGH list covers the tenancy, RLS, grant, visibility, member, role, identity, money and sharing files. It must merge before `on`. CIV-31c BUILT 2026-11-14 (task 3228): four authorization files join the HIGH list. A merged revert waits for `DONE` only while the merge bot runs. The pass opens the culprit's task again with one `claude -p` call. A pure revert has `VERIFY: PASS`. The revert author is `Metorite auto-revert`. Fix round 1: a guard hook and the parsed tool calls hold the reopen to one task, the pass pins the MCP entry, the merge bot holds a revert PR while the mode is not `on`, and only the lock shows a live merge bot. CIV-31d BUILT 2026-11-15 (task 3307): the reopen has no allow list, so only the guard's allow output approves a call, and a slow or broken guard approves nothing. The guard lets `set_task_status` set only an `in_progress` status of the task's project. `auto_revert_mode.sh` is the one reader of the mode for the pass, the merge bot and lane-merge. `reopen-check` runs one supervised reopen before `on`. It must merge before `on`. CIV-31e BUILT 2026-11-15 (task 3359): the probe leaves out a failed test that is not in the probed tree, so the parent of a culprit that added the test passes, and so does the revert tree. CIV-31f BUILT 2026-11-15 (task 3379): a probe that ran no test is `absent`, not a pass. On a tip of `main` it goes to a person and never closes a revert PR. On the parent or the revert tree it makes the case vacuous, with no `VERIFY: PASS` and no hand-over. The helper judges each file, removes a trailing CR, and matches a node id exactly. It must merge before `on`. CIV-31g (task 3056, 2026-11-30): the probe runs in a private loopback with Python 3.12, as CI does (§8.8). CIV-31h BUILT 2026-11-30 (task 3389): a pytest plugin of the helper records the outcome of each node id, so a skipped test is `absent`, not a pass. The revert commit states only what the checks proved (§8.8) |
| CIV-32 | 3057 | 2 | STANDARD | **BUILT 2026-11-13.** A repair round tests what failed and what the fix reaches (`ci_unit_guard.py repair`). CIV-4e-5 BUILT 2026-11-30 (task 4501): across a merge of main, the round compares the two tested trees |
| CIV-33 | 3058 | 2 | STANDARD | Profile the shards, then a sharper selection. CIV-33a BUILT 2026-11-13 (task 3071): one `tests/unit` argument plus `scripts/pytest_only_selected.py`. CIV-33d BUILT 2026-11-13 (task 3074): the scan fences of six large files moved to `*_scan.py` files, and `test_scanner_budget.py` caps a scanner file at 30 s. The scanner set costs 1,748 s, down from 2,333 s. `test_affected_tests.py` (381 s) waits for PR 2205. On 2026-12-04 the set cost 4,561 s in 419 files, so the target is not met. A cache of the scan-idiom search then cut `test_affected_tests.py` from 280 s to 83 s on the home box. CIV-33c-1 BUILT 2026-11-13 (task 3073): a hub selects its importers up to 20% of the test files, a flag-only diff of `settings.py` or `env_guard.py` selects the tests that name the flag, and `scripts/replay_gate.py` measures the FULL share. For a hub or a flag diff, an app entry, or a test helper that builds an app, selects its test importers. The closure over test imports starts from the import picks, not from the scanners or the SAFETY fences. CIV-33c-2 BUILT 2026-11-14 (task 3073): the R8 must-run, never-skip and disarmed lists moved from the two workflows to the `r8` key of `tests/fences.json`. A workflow or a composite action stays FULL. Any other file under `.github/` is not FULL. An edit of `tests/fences.json` selects the files it adds to a list and the guard's own tests, and a file that does not parse is FULL. The replay of 300 main commits shows 96 FULL (32.0%), and 38 of the 43 commits whose only FULL reason was `.github/` edited a list only. With those edits in `tests/fences.json`, the projected share is 58 of 300 (19.3%). `packages/acb_common/` is the next cause (37 commits). CIV-33c-3 BUILT 2026-11-14 (task 3073): an acb_common change selects each test that imports it at any depth, and the projected FULL share is 19.3%. The target of 15% is not met. CIV-33c-4 BUILT 2026-12-26 (task 3073): the flag rule compares the syntax trees of the flag files. A comment, a new flag, or a name in a list of flag names does not go FULL, also when another file changed. The FULL share of 300 commits falls from 31.0% to 26.7%. The next cause is the load rule of `packages/acb_common/` (48 commits), and task 6870 (CIV-33g) measures what each test runs. CIV-33e BUILT 2026-11-14 (task 3075): `SHARD_TARGET_S` is 300 and `ALL_SHARDS` is 8, and `test_board_stats_r8.py` split into three files of 300 s or less. |
| CIV-34 | 3059 | 2 | STANDARD | Conflict rules in the merge bot, tested on the merged tree. CIV-34a BUILT 2026-11-14 (§8.9): the rules, the checks on the merged tree, and the trailer. The fix round of the PR 2266 review (same day) removed `rerere`, `rebuild` and the markdown `union`, and added the ref checks and the `ls-remote` check. CIV-34b (a model proposal) is open |
| CIV-35 | 3060 | 2 | LOW | A proposal: review depth by file class. It needs an owner decision |
| CIV-SMOKE-TURN | 4061 | 0 | HIGH | **BUILT 2026-11-27, dark.** The release smoke runs one real model turn with tools on, in the smoke org. It checks the `done` event and a saved answer with text. A Traceback of the turn's own thread id is red with `LOG_FORMAT=json` only. Today T4 warns, and another Traceback is a warning. Two guards hold a monthly cap: the smoke's own count of turns, and the metered spend. `SMOKE_CHAT_TURN` is off, and the owner sets `SMOKE_CHAT_TURN_CAP_USD` before it goes on. `projects_ai_chat.md` §21.10 holds the design |

The demo tasks: rung 0 is task 3064, rung 1 is task 3065, and rung 2 is task
3066. Each slice task holds its full done-when and its fence.

**Order.** Rung 0 comes first, in any order. CIV-38 lands before CIV-31 goes
`on`. CIV-28 and CIV-30 come before CIV-31. CIV-28 comes before CIV-34.

**Links to other work.**
- CIV-25 (task 2329) keeps the causes of red PRs. CIV-29 takes its item 2b,
  and CIV-34 takes its item 3.
  `affected_tests.py --quick --run` is its check before a push. It runs the
  changed files of `tests/unit` and `tests/red_fences.txt`, the cheap files
  that turned pr-check red lately. `scripts/red_fences.py` writes that list,
  and the nightly durations PR refreshes it. Fence:
  `tests/unit/test_affected_tests_quick.py`.
- SC-5 (task 2572) keeps the reserved numbers. Its serialised premerge becomes
  the trial merge of CIV-28.
- SC-9 (task 2576) takes the numbers of CIV-38.

### 8.6 Model routing (CIV-37)

| Job | Model |
|---|---|
| A lookup, sorting a red CI run, finding callers | Haiku |
| A LOW slice, a mechanical repair, the verifier of a LOW or STANDARD slice | Sonnet |
| A STANDARD builder inside one app | Sonnet. Opus when the slice edits a shared seam or list |
| A HIGH builder and verifier, `diff-reviewer`, the audit of a first slice, a retry after a Sonnet failure, a conflict that needs judgement | Opus |
| Once a feature: the plan, a hard root cause, the security and scaling review after a release | Fable |

Set the effort on each dispatch. Opus 5.5 defaults to `medium`. Start Sonnet
at `medium` for coding, and Fable at `high`. Each dispatch posts its model and
effort. The weekly review counts first-pass verify and CI rounds for each
model and tier. Until CIV-37 merges, `CLAUDE.md` §4 and `next-ticket.md`
step 1c keep the old table.

### 8.7 CIV-30 as built: the green pointer (2026-11-13)

`.github/workflows/deploy.yml` holds it. The fence is
`tests/unit/test_green_pointer.py`.

- **Mark.** The job `mark-green` runs after a push batch. When `test`
  passes, it moves `green/main` to the commit that `test` tested. That
  is the tip of main when the batch started. It moves forward only. It does
  not move to a commit that is off main or that does not contain the current
  pointer. A folded, cancelled, failed or skipped `test` does not move it. It
  has `contents: write` on that one job, and it never pushes to `main`.
  Since CIV-30c, it first puts the commit status `green/main` on that commit.
- **Ship.** The job `release-commit` runs first in each run. On a slot run (a
  schedule run, or a dispatch with `nightly=true`), it reads the head of
  `green/main`. Since CIV-30c, it takes a newer commit with the status
  `green/main` when one exists. Each job that builds, tests, gates or deploys the release
  checks out that one commit: `workbench-types`, `test`, `r8-suite`, `release-gate`,
  `publish-release`, `deploy`, `pull-delivery` and `chat-smoke`. The box
  applies it as `DEPLOY_REF`. A push and a plain dispatch use their own
  commit, as before.
- **Fallback.** When `green/main` does not exist, a slot ships the tip of main,
  as before, and the run summary says so. Any other read failure holds the
  release.
- **A red tip holds no release.** The run summary names the release commit.
  It lists the commits on main that the release leaves out.
- **Release never moves back.** A plain dispatch can ship the tip. When a
  later slot finds `green/main` older than `release`, it publishes nothing,
  and the deploy skips.
- **The R8 guard reads the lists of the release commit.** GitHub runs the
  workflow file of the tip of main. So `release-gate` does not use the lists on its
  own command line. It reads the same step in the release commit's copy of
  `deploy.yml` (`git show`), and `ci_unit_guard.py check --lists-from` uses
  those lists. An R8 suite that lands after `green/main` does not hold the
  slot. A copy that the guard cannot read fails the gate.
- **A bad read of `green/main` holds the release.** Only exit 2 of
  `git ls-remote` (no such ref) falls back to the tip. Exit 0 with no line for
  `refs/heads/green/main` fails the job.
- **A known limit: the steps and the scripts come from two commits.** The tip
  gives the steps, and the release commit gives the scripts that they call.
  Two scripts of `release-gate` come from the tip too (task 6915).
  A merge after `green/main` can change a step and its script together. The
  tip's step then calls the old script, the release fails closed, and a later
  slot ships.
- **A known limit: a publish that moves nothing still counts.** A slot run can
  publish nothing, because `release` already holds a newer commit from a plain
  dispatch. The step `once` still counts that run as the ship of its slot. So
  a later nightly run in the same window does not ship a newer `green/main`.
  The next slot ships it.

**CIV-30c (2026-11-14, task 3121).** On 2026-11-13 the 13:30 slot shipped
`151fb81a5`. It left out 11 commits, and the batch on `e9e89b8ce` had passed.
The fence of this change is `tests/unit/test_green_slot.py`.

- **Cause 1 was not a loss.** A push cancelled the run of the push before it.
  Each of those runs never started its `test` job (no runner, no step, 10 runs
  checked). That is the fold of CIV-4. The next batch tested the tip, which
  held those commits. No change.
- **Cause 2: GitHub refused the ref.** The mark of `e9e89b8ce` failed,
  because GitHub refused the ref move (run 43422421248). The message names the
  `workflows` permission, which the GITHUB_TOKEN does not have. Later moves
  across the same workflow change passed, so GitHub's rule is not clear from
  outside.
- **Fix 2: a commit status.** `mark-green` first puts the commit status
  `green/main` (state `success`) on the tested commit. A status is not a ref,
  so GitHub does not apply that refusal to it. Then the job tries the ref as
  before. A refusal for a workflow file is a warning, and the step passes. A
  status that the API refuses 3 times fails the job, and the ref step still
  runs. The job has `statuses: write`, and no other job has it. No new secret.
- **The pick reads both records.** `release-commit` walks the first parents of
  main, from the tip down to the ref. It stops after 100 commits or 120 seconds. It
  takes the first commit with a `green/main` status of `success` from
  `github-actions[bot]`. With none, it takes the ref. When the status read
  fails, it takes the ref and warns. With no ref, a failed read holds the
  release.
- **Cause 3: the cron picked before the slot.** GitHub started the 05:30 cron
  at 13:17 (run 43432451895). It picked at once, published first, and the
  step `once` then held the box's run.
- **Fix 3: a slot run picks at its slot.** The step "Wait for the slot" holds
  a slot run that starts in the 30 min before a slot until 2 min after it.
  The 2 min let the mark of a batch that ended just before the slot land.
  `release-gate` reads `picked_at` and holds a run that picked before the
  slot of its window. That covers a cron that starts in the gap, and whose
  tests end inside the window. A person's rerun does not wait and is not held.
- **What stays.** Each release still runs the full unit suite and the R8 gate
  on the commit that it ships. A status only chooses the commit. So D218
  ("a release ships only a green commit") is as strong as before.
- **A known limit: a slow mark.** A mark that lands more than 2 min after
  the slot misses that slot. The next slot ships it.
- **A known limit: a cron from the gap does not ship.** A cron that starts in the
  gap before a window no longer ships in that window. When the box is down,
  the slot then waits for the cron of the slot itself.

**CIV-30b (2026-12-01, task 3079).** A failed `mark-green` turns a push run
red, but the tests passed. Four readers took that red run as a red batch.
The fences are `tests/unit/test_batch_verdict.py`,
`tests/unit/test_bisect_main.py`, `tests/unit/test_stop_the_line.py`,
`tests/unit/test_delivery_metrics.py`, `tests/unit/test_daily_release.py` and
`tests/unit/test_green_pointer.py`.

- **One rule for the verdict.** `scripts/batch_verdict.py` reads the jobs of a
  run. The suite job is "Unit batch (every shard)" since CIV-4d. A run from
  before CIV-4d has the single job "Unit tests (...)". The range step of
  `unit-batch.yml` uses the same two names. It keeps its own copy, because a
  slot run checks out the green tree. A fence fails when the copies differ.
  The shell readers source one helper, `scripts/home_server/batch_verdict.sh`.
- **Fail closed.** A run with no suite job, or a suite job with the conclusion
  `skipped`, has no verdict. No reader counts it as green.
- **A cancelled aggregate is red.** A fold cancels the caller before
  `unit-batch.yml` starts, so a fold has no aggregate job. An aggregate with
  the conclusion `cancelled` hit its timeout, or a person cancelled it. A
  cancelled "Unit tests (...)" entry has no verdict, because a fold leaves it.
- **Folds drop out first.** The shell helper keeps only the runs with the run
  conclusion `success`, `failure` or `timed_out`, before any jobs read. A fold
  has the run conclusion `cancelled`. On 2026-12-01, 141 of the last 200
  completed push runs were folds. A run that is red only in `mark-green` has
  the run conclusion `failure`, so the filter keeps it.
- **The bisect poller.** It lists 50 completed runs for the red end and 200
  for the good end. A good end 20 runs deep (run 46291992305) once fell off a
  list of 20. The newest run with a verdict decides. A red run whose batch
  passed starts no bisect. A red run with no suite verdict, such as a failed
  lint, names no failed test, so the poller reads the next older run. The good
  end is the newest older run whose batch passed, also when its run is red.
  When `gh` cannot read the jobs, the pass stops with an error and records
  nothing.
- **Stop the line.** `stop_the_line.sh` lists 50 completed runs. The newest
  run with a verdict decides. A red run whose batch passed gives GO, and a red
  batch gives STOP. A red run with no suite verdict gives STOP too, because
  main is broken another way. A failed lint skips `test`, for example. The
  merge line must stop there, so this rule lives in that reader only.
  The STOP line names the failed jobs from the same read. When `gh` cannot
  read the jobs, the script says UNKNOWN and exits 0, never "GO main is
  green". The merge line keeps its rule for a blind `gh`: it must not freeze
  the queue. Each merge reads again, and `pr-check` still gates each PR.
- **The weekly metrics.** `batch_main.red_rate`, `selection_misses` and
  `red_main_minutes_per_day` read the verdict. Only a green batch ends a red
  stretch. The new key `batch_main.no_verdict` counts the runs with no verdict.
  A red run with no suite verdict stays in `no_verdict`, because the metrics
  measure the test batches.
- **The hourly health check.** It looks at the last slot that started 7 hours
  ago or more. It was 5 hours until the windows grew by 2 hours (task 6915). It fails when a commit that was 6 hours old at that slot still
  waits for a release (CIV-21b, task 2219). When the next slot shipped before
  the check ran again, the check reads the log of `release`. It then names the
  lost slot of the last 48 hours, one time (task 6943). When `green/main` equals `release`,
  the slots ran. The check then says "main has been red since <sha>. green/main
  holds the release." Otherwise it names the slot that did not ship the commit.
- **The skew is in the header.** The header of `deploy.yml` names each job
  that runs a script of the release tree on a slot run, and each script.
- **A known limit: the ref and the status.** The health check compares the
  ref `green/main` only. When a slot shipped a newer commit with the status
  `green/main`, `release` is ahead of the ref. Then the check keeps the old
  message.

### 8.8 CIV-31 as built: the automatic revert (2026-11-14)

`scripts/home_server/auto_revert.py` holds it. The fence is
`tests/unit/test_auto_revert.py`. A user timer of `dev` on the home box runs
one pass every 5 minutes (`scripts/home_server/systemd/metorite-auto-revert.*`).
That unit takes the place of `metorite-bisect-poll`, so install only one.

- **The flag.** `AUTO_REVERT_MODE` is `off`, `dry` or `on`. When it is
  unset, empty or unknown, the pass acts as `off` and does nothing. `dry` does
  every check and the local revert. It writes one line in
  `~/lanes/auto-revert.log` and one report in `~/lanes/auto-revert/`. It
  writes nothing to GitHub and nothing to `main`. The unit file sets `dry`.
- **One source and one reader of the mode** (CIV-31d). The source is the line
  `Environment=AUTO_REVERT_MODE=` of `metorite-auto-revert.service`, as
  `systemctl --user show` merges the unit file and each drop-in. The reader is
  `scripts/home_server/auto_revert_mode.sh`. The pass, the merge bot and step g
  of `lane-merge.md` run it. The pass does not read the mode from its own env,
  so the pass and the bot cannot see two modes. `docs/home_box.md` §3.8 gives
  the steps to set it. Fence: `test_civ31d_one_reader_of_the_mode`.
- **The pass.** It runs the CIV-5 poller. When the poller names the first bad
  commit of a red push batch, the pass checks that commit. It runs the failed
  tests 3 times each on the tip of `main`, on the culprit and on its parent.
  Each run must give the same answer. It makes the revert on the tip in a temp
  worktree. The failed tests must pass on that revert tree 3 times (CIV-31c).
- **A test that the culprit added** (CIV-31e). The default probe of the pass is
  the one of the bisect, `scripts/probe_present_tests.sh`, by its absolute
  path in the box checkout. A failed test that is not in the probed tree does
  not run. When the file of a failed test is in the tree and pytest cannot
  collect it, the probe still gives `unknown`, and the pass stops.
- **A probe with no pass of a failed test is not a pass** (CIV-31f, CIV-31h).
  The helper exits 0 when it left out a failed test and no other test failed.
  CIV-31h: it also exits 0 when the run record shows a present test with a
  skip, an xfail or no run. Its stderr note then
  makes the answer of `probe()` `absent`, not `pass`. Exit 1 stays `fail`,
  also when the helper did not run some of the ids. When pytest exits 0 and
  the helper cannot read the run record, it exits 3, and the answer is
  `unknown`. Each check reads `absent` by what it wants:
  - **A tip of `main`** (the first check, the recheck of an open revert PR,
    and the check of a new tip): `absent` counts as `unknown`, so a person
    acts. It is never a fix. When `main` moves or renames a failed test, the
    test can still fail under its new name. So the pass makes no `SKIP`, and
    it does not close an open revert PR. It writes one `PERSON` line.
  - **The culprit** (want fail): `absent` counts as `unknown`, and the pass
    stops.
  - **The parent and the revert tree** (want pass): `absent` counts as a pass,
    and the case is **vacuous**. The `WOULD-REVERT` line and the report carry
    `vacuous=yes`. The PR body says that the proof has no pass there, and it
    names the absent ids. CIV-31h: the pass makes the revert commit before the
    proof runs on it. So the commit message never says that the tests pass on
    the revert tree. It names a parent with no pass, because that check ran
    first. A vacuous revert PR gets no `VERIFY: PASS` line, and the pass does
    not hand it over. It takes the path of a revert that is not pure: the
    `REVERT` line, the state file, and one `PERSON` line with `vacuous=yes`.
    The merge bot never sees the PR, because only a hand-over puts a PR in
    its queue, and `lane_handover.sh` refuses a body with no `VERIFY: PASS`.
    A PR in the queue with no such line goes `BACK` before `revert_tested`.
    The vacuous cases: the culprit added the failed test, or it moved or
    renamed the test while an earlier PR broke the code. The bisect names the
    move in the second case (CIV-5, a known limit). CIV-31h adds a third: an
    earlier PR added the test with a skip marker, and the culprit removed the
    marker while the code was broken. The parent and the revert tree skip it.
  - **dry and the comment** (CIV-31h). `on` comments on the culprit's PR only
    after the hand-over, and a vacuous case gets no hand-over. So the dry
    report prints "The comment that `on` would post" only when the verify
    line starts with `VERIFY: PASS` and the culprit has a PR. Else it says
    that `on` posts no comment, and why.
  - **The run record** (CIV-31h). The helper writes a small pytest plugin in
    its temp dir, and the run loads it with `-p`. The temp dir belongs to the
    real user, so the plugin loads in the private network. The module name
    has the random suffix of the temp dir, so a file of the probed tree
    cannot hide the plugin. The plugin records these by the exact node id:
    - Each node id that the collection found. `pytest_itemcollected` reads
      it before any `pytest_collection_modifyitems` hook can drop it.
    - Each node id that a deselection named (`-m`, `-k`).
    - The outcome of each phase (setup, call, teardown) of each node id.
      With `--reruns`, a new setup starts the record again, so the last run
      wins.
  - **The rule** (CIV-31h). A node id is due when the collection found it and
    no deselection named it. A present id passes only when all three are true:
    - At least one due node id is the id, or starts with the id and `::`, or
      starts with the id and `/`.
    - Each such node id has the call outcome `passed`.
    - No phase of such a node id failed, made an error, or skipped.
    A skip, an xfail, a due node id with no report, or no due node id is no
    pass. A test that a conftest drops with no deselection stays due, so it
    has no report and is no pass. A test that a class takes from a base
    class in another file has the node id of the class. So the id of the
    file owns it.
  - **The loaded mark** (CIV-31h). In `pytest_configure`, the plugin writes a
    mark file beside its record. When the mark is not there after the run,
    the plugin did not load. Then the helper exits 3 for each exit of pytest.
    pytest exits 1 when it cannot import a `-p` module, and that 1 is not a
    fail of a test. `python -E`, a wrapper that clears the env, and a temp
    dir path with `:` are such cases. Before this mark, the helper passed the
    1 on as `fail`. Then a recheck of an open revert PR could read "main is
    still red" after a fix landed.
  - **The limits that stay** (CIV-31h):
    - An id whose file is not in the tree is `absent` with no pytest run,
      also when the conftest does not load.
    - An id that the `-m` filter deselects is `absent` when its file gives
      other node ids, because the collection applies that filter. Under a
      file id or a directory id, such a test is not due.
    - An id of a class is `absent` when its file gives node ids, because
      the match of the collection is exact.
    - An xpass is a pass. The body of the test ran and held.
    - The bisect reads exit 0 as good, with or without a note. So a commit
      that skips the failed test is good for the bisect. The proof of the
      pass then finds the skip on the parent: the case is vacuous.
  - Fence: the `test_civ31f_*` and `test_civ31h_*` tests of
    `tests/unit/test_auto_revert.py`, and the `test_civ31h_*` tests of
    `tests/unit/test_probe_present_tests.py`. S2, a test function that a PR
    renames in its file, has its own case (`variant="rename"`).
    They run the real helper, the real bisect, and the default probe of the
    pass.
- **Main moves.** The probes can take hours, and `main` can move. Before the
  revert goes out, the pass reads `main` again. When the failed tests pass on
  the new tip, a fix landed, and the pass makes no revert (`SKIP`). Else it
  runs them 3 times on the new tip and makes the revert again there. Those
  probes take time too, so the pass reads `main` again, until it holds still.
  It reads `main` at most 3 times (`MAIN_READS`). When the third read finds a
  new tip again, the pass writes a `PERSON` line. The report names each tip.
- **The watch of a revert PR.** Each pass first reads the PR on GitHub, because
  a person can merge or close it by hand. A merged PR gets a `REVERTED` line
  with the merge sha and `by=hand`. A closed PR gets a `SKIP` line that says
  who closed it. Both end the watch. When `gh` cannot read the PR, nothing
  changes, and the next pass reads it again. A PR can merge while the merge
  bot queue still waits on its hand-over. Then the bot writes `DONE` on its
  next pass, and the pass writes no `by=hand` line.
- **The pass waits for `DONE` only while the merge bot runs** (CIV-31c). Only
  the lock of the merge bot counts. Each pass opens the lock file
  `~/.cache/metorite-merge-bot/lock`, so its mtime is the start of the last
  pass. The unit stops a pass at 2 hours, so the window is 2 hours and 15
  minutes. A mkdir lock (`lock.d`) that is less than 3 hours old counts too.
  A timer is a schedule and not a pass, and a log line is no sign. With no
  sign, the pass writes `REVERTED ... by=hand` and does not wait (fix round 1).
- **A fix lands while the revert PR waits.** pr-check takes about 32 minutes
  on the revert PR. While the PR is open, each pass runs the failed tests on
  each new tip of `main`, 3 times. When each run passes, a fix landed. The pass
  closes the PR with `gh pr close` and writes `SKIP` with `fixed_at=<tip>`. A
  failed close writes one `PERSON` line, and each later pass tries it again. A
  fail on the first run keeps the PR. Any other answer writes one `PERSON`
  line. Such an answer comes from a flake, a fix in part, a probe that cannot
  start, or `absent`: a failed test that `main` moved, renamed or deleted
  (CIV-31f). Then the watch belongs to a person, and the pass runs no
  more probes for that PR. A file in `~/.cache/metorite-auto-revert/open/`
  keeps the failed tests and the last tip with a sure answer. The pass writes
  it to a temp file and moves it in place with `os.replace`, so no reader sees
  half a file. A file that does not parse gets one `PERSON` line.
- **The merge bot waits for the test of the tip.** The merge bot merges a PR
  with the head branch `auto-revert/...` only when its file in `open/` holds
  the tip of `main` now. It reads the tip with `git ls-remote` before the
  checks and the gate, so a held PR costs no trial merge and no premerge.
  CIV-31c: it runs `ls-remote` in its own checkout (`$ROOT`), so a held PR
  needs no workdir. It reads the tip again right before the merge, because
  `main` can move during premerge. Another tip waits in the queue for the
  next auto-revert pass, and so does a file that does not parse. A PR with no
  file goes `BACK`.
- **The merge bot holds a revert PR while the mode is not `on`** (CIV-31c fix
  round 1). Only mode `on` opens the culprit's task again after the merge. So
  the bot reads `AUTO_REVERT_MODE` with the one reader of the mode,
  `auto_revert_mode.sh` (CIV-31d).
  When the mode is not `on`, or systemctl gives no mode, the bot holds each
  `auto-revert/...` PR. It writes one `HOLD <pr> <reason>` line in
  `~/lanes/merge-bot.log`, and no second one until the mode was `on` again.
- **The merge bot holds a revert PR on a doubt.** A failed close or a doubt
  keeps the old tip in the file, so the merge bot holds the PR. GitHub can
  answer "Base branch was modified" to the merge call. Then the bot does not
  try the merge again in the same pass, because the new tip is not tested.
- **The limit.** A probe stops at 30 minutes. A bisect holds at most 12 probes,
  and the pass adds 12 to 24. The unit stops a pass at 14 hours
  (`TimeoutStartSec=14h`), and a lock is stale after 15 hours.
- **`on`.** The pass pushes the branch `auto-revert/<sha>`. It opens a PR with
  the title `Revert "<subject>"` and the trailer `Auto-Revert: <sha>` in the
  commit and the body. `lane_handover.sh` hands the PR to the merge bot as
  STANDARD, with the task `0`. The note names the culprit's task, so no lane
  closes it (`scripts/home_server/lanes/lane-merge.md`). Then the pass
  comments on the culprit's PR with the failed tests and the task.
- **The revert PR verifies itself** (CIV-31c, owner decision 2026-11-14). The
  body has a `VERIFY: PASS` line only for a pure `git revert`. The patch of
  the revert must be the reverse of the culprit's patch, with no context lines
  (`git diff -U0 | git patch-id --stable`, as `premerge.sh` reads it). And the
  failed tests must pass in 3 of 3 runs on the revert tree. The line gives
  those numbers. pr-check still gates the PR. Another revert, such as one with
  an edit on top, gets no `VERIFY: PASS` line. The pass does not hand it over,
  and it writes a `PERSON` line. A HIGH or migration culprit still stops first.
  CIV-31f: a vacuous case takes the same path (see "A probe with no pass of a
  failed test is not a pass").
- **The author of a revert** (CIV-31c, owner decision). The revert commit has
  the author and committer name `Metorite auto-revert`. The email is the
  `user.email` of the checkout that the pass runs in (`AUTO_REVERT_REPO_DIR`,
  by default `~/Metorite`). The commit sets both with `git -c`, and it changes
  no git config. A `GIT_AUTHOR_NAME` in the env does not win.
- **The pass opens the culprit's task again** (CIV-31c, owner decision
  2026-11-14, answer `ab354a4d`). After each `REVERTED` line, mode `on` runs
  one `claude -p` call with the Metorite sign-in that the box already has. It
  adds no secret and no token. The call has a limit of 180 seconds and a cap of
  USD 0.50. The guard approves only `get_task`, `get_project`,
  `set_task_status` and `add_comment` of the Metorite server, and refuses each
  other tool (CIV-31d). `--tools ""` removes
  each built-in tool. `--strict-mcp-config` loads only the `metorite` entry of
  `.mcp.json`. The call runs in an empty folder with
  `--setting-sources project`, so it reads no settings file. The prompt names
  the task id and gives the comment: the revert PR, the culprit sha and the
  failed tests. The session moves the task to a status of the category
  `in_progress`, and adds the comment.
- **Mechanism holds the call to the one task** (CIV-31c fix round 1). An
  allow list names tools, not inputs, and each of the four tools takes any id.
  A task text or a test id could ask the session for another task. So:
  - **A guard.** `--settings` adds a PreToolUse hook on each call and a
    PostToolUse hook on `get_task` and `get_project`. The pass writes the
    guard script and its config beside the empty folder. The guard refuses a
    call on another task. It refuses `get_project` for any project but the one
    that `get_task` gave for the task. It refuses a comment with another text
    or another key, and any other tool. An error refuses the call too.
  - **The guard checks the status** (CIV-31d, P3). After `get_project`, the
    guard keeps the ids of the statuses of the category `in_progress`. It
    refuses `set_task_status` before `get_project`, and with any other status.
  - **The guard fails closed** (CIV-31d, G1). The command has no
    `--allowedTools`. `--permission-mode dontAsk` refuses each call that
    nothing approves. The guard approves an allowed call with one output on
    stdout:
    `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"allow"}}`.
    A guard that is slow, killed or broken prints no such output, so Claude
    Code refuses the call. Before CIV-31d, an allow list approved the four
    tools first, and only a guard exit 2 refused a call. Before the session,
    the pass runs the guard twice. It wants a refusal with no allow output for
    another task, and the allow output for the task. Another answer means no
    session.
  - **The tool calls decide.** The call uses `--output-format stream-json`.
    The pass writes `REOPENED` only when exactly the allowed calls on that one
    task succeeded. The status must have the category `in_progress`. A call on
    another task is a `PERSON` line, also when the guard refused it. The last
    line of the answer counts for nothing.
  - **No free text in the prompt.** A test id reaches the prompt only when it
    has the characters `[A-Za-z0-9_./:[]-]`, at most 200 of them. The comment
    lists at most 20 ids, and the prompt calls the comment data to post word
    for word. So no id holds an instruction or an `@` mention.
  - **A pinned MCP entry.** The `metorite` entry of `.mcp.json` must be type
    `http`, with an `https` URL on `mcp.metorite.com` and no other key. Any
    other entry writes a `PERSON` line, and the pass runs nothing.
  - The guard ran under Claude Code 2.1.325, the version on the box, with
    these flags. It passed `get_task` of the task and refused another task and
    another project. The check called only read tools.
  - **The live check of CIV-31d** (2026-11-15). The real `claude` 2.1.325 ran
    the production command with Haiku against a fake stdio MCP server, never
    against Metorite. The guard passed the four calls of a reopen, and the
    audit passed. It refused five calls of a forced prompt: two calls on
    another task, `delete_task`, a `done` status on the task, and another
    project. A hook that slept past its 20 s limit let no call reach the
    server. A hook that exited 1 let no call reach it either. The four runs
    cost USD 0.011.
- **The task id.** It comes only from a task URL in the culprit's PR body or
  in its commit message. A task number or a branch name is not enough. Two task
  ids in one text are a doubt. A PR body and a commit message that name two
  tasks are a doubt too (fix round 1). With no single id, the pass writes a
  `PERSON` line with `reopen=none`. When the call fails, runs past its limit, or meets a broken
  sign-in, the pass writes one `PERSON` line with `reopen=failed`. The revert
  stands in each case, and
  `lane-merge` opens the task by hand. `dry` prints the command in its report
  and runs nothing.
- **A drop from `on`** (CIV-31c). Only `on` watches a revert PR. When the mode
  drops to `dry`, to `off` or to an unknown value while a revert PR is open,
  the pass writes one `PERSON` line with `watch=off` for it. It writes no
  second line for that PR. Mode `off` takes no lock and runs no poller for
  this check (fix round 1). The merge bot holds the PR until the mode is `on`.
- **The brakes.** The log counts the reverts, and a fourth in one hour stops.
  A culprit that is a revert is never reverted. A second red run of the same
  culprit opens no second PR. An open PR that names `This reverts commit
  <sha>` stops it too, and in mode `on` lane-merge makes no revert of its own.
- **The re-land check.** `scripts/premerge.sh` compares the patch of a branch
  with each commit that an `Auto-Revert:` trailer on `main` names. It refuses
  an equal patch, and a revert of the revert has that patch too. The patch has
  no context lines (`git diff -U0`), so an edit near the reverted lines on
  `main` does not hide it. Any change to the changed lines lets it through.
- **Its scope.** Only a merge through `premerge.sh` runs the check. The merge
  bot runs it, and so does step d of `lane-merge`. A merge in the GitHub UI,
  or with `gh pr merge` alone, skips it. No pr-check job runs it.
- **Fail closed.** Each doubt stops the revert, and the pass writes a `PERSON`
  line for a person. These are the doubts:
  - The poller names no single commit, or no failed test.
  - The culprit is a merge commit, is not on `main`, or `main` holds its revert.
  - The culprit touches a path of the merge bot's HIGH list (`HIGH_PATHS_RE`
    of CIV-28b, mirrored in `auto_revert.py`), such as `infra/postgres/`. Or
    its subject or PR title says HIGH. A revert deletes a migration file, but
    each database that applied it keeps the schema (R6). This stops `dry` too.
    CIV-31b added the tenancy, RLS, grant and visibility files to the list:
    the DB seams, `provisioning.py`, `org_settings.py`, the Studio row-rule
    stores (`batch_store.py`, `objects_store.py`), `kb_access/`, and a file
    named for a permission, a grant, tenancy, visibility or row rules. A server
    file (`.py`, `.sql`) with an `access` part in its name is HIGH too. Its fix
    round added the members, roles and groups of `routes/admin/`, the admin API
    of the UI, the operator console files and the seats. A server file with a
    `signin`, `signup`, `oauth`, `seats`, `share`, `sharing`, `shared_token` or
    `report_scope` part in its name is HIGH too. The second fix round added
    the operator console files that write members, identities, seats and
    credits (`store.py`, `main.py`), the money path (`payments.py`), the keys
    (`keys.py`, `deployment_keys.py`, `provider_keys.py`), `apps.py` and
    `operators.py`. It added `token_endpoint.py` and `bearer.py` of the agent
    edge too. CIV-31c added four authorization files. `lifecycle.py` of the
    operator console holds `capabilities_of`. `mcp.py` of the agent edge holds
    the read-only narrowing and the `insufficient_scope` check. `app.py` holds
    `EdgeGate`. `workbench/control_plane/src/lib/gateway.ts` is the identity
    door of the BFF. The list now matches 683 tracked files (679 before).
  - `main` moves on each of 3 reads after the probes.
  - The revert PR of the culprit merged or closed, and a later run is red
    again. A run of a tree from before that merge or that fix is an old run,
    and the pass writes `SKIP`. `deploy.yml` does not cancel a batch, so an old
    batch can end red after the fix. The same rule holds when `main` holds the
    revert. The tree of a run is its head sha (the known limit of the bad
    commit below).
  - `gh` cannot search the open PRs.
  - A re-run gives another answer, or a probe cannot judge.
  - The revert does not apply cleanly, or the failed tests fail on it.
  - A step of `on` fails.
  - The merge bot sends the revert PR back (`BACK`). The next pass reads it,
    and a later `DONE` still gives a `REVERTED` line.
  - The pass ends early: a crash, or a stop of the unit. The poller already
    took the run, so the pass writes its line and its report first. The
    SIGTERM handler writes them before the pass removes its probe worktrees.
    That removal can be slow on the HDD of the box, and systemd sends SIGKILL
    90 seconds after SIGTERM.
- **Never.** The pass never pushes to `main` and never force-pushes. It never
  merges and never dispatches a workflow. The merge bot merges the revert PR.
- **A known limit: a stop during the reopen.** A stop of the unit during the
  `claude -p` call leaves the `REVERTED` line with no `REOPENED` or `PERSON`
  line after it. A person reads the log and opens the task.
- **A known limit: the bad commit.** The poller takes the head sha of the red
  run as the bad commit. The batch tests the tip of `main`, which can be
  newer. Then the bisect can exit 3, and the pass writes a `PERSON` line.
- **A known limit: the speed.** The merge bot merges a revert PR only after
  pr-check passes on it, with a median of 32 minutes (§8.2).
- **A known limit: the check of the tip.** The merge bot reads the tip of
  `main` right before its merge call. A fix that lands in the seconds between
  the read and the merge is not seen. A pass that holds the lock for hours
  runs no recheck, so the revert PR waits in the queue until that pass ends.
  On a busy `main`, each new tip needs a new test, so a revert PR can wait for
  several passes.
- **Before `on`: one supervised reopen** (CIV-31d). A person runs
  `python3 scripts/home_server/auto_revert.py reopen-check <task id>` once on
  the box, as `dev`, on a scratch task. It runs the reopen of mode `on` with
  the real sign-in, whatever the mode of the unit is. It never writes the log
  of the pass. It keeps a folder with its line (`check.log`), the stream
  (`stream.jsonl`) and the guard log (`calls.jsonl`). The person checks the
  status of the task, the one comment, and the four approved calls on that
  task. Exit 0 means `REOPENED`. The owner's long-lived Claude token
  (`claude setup-token`) is a precondition, because the box sign-in can
  expire. `docs/home_box.md` §3.8 holds the exact steps.
- **Go `on`.** After the week of `dry`, read the log and the reports. CIV-38
  lands first (§8.5), CIV-31f lands too, and the supervised reopen passes.
  Then set the mode to `on` with the steps of `docs/home_box.md` §3.8.

#### The probe runs in a private loopback, as CI does (CIV-31g)

**The cause.** On 2026-11-30 the bisect stopped 5 times with "ASSUMPTION
FAILED: the good commit ... does not pass". The probe ran pytest on the box
host. On the box, a connect to a CLOSED loopback port hangs. The kernel does
not refuse it. A test fell back to `localhost:5432`, and each connect waited the
10 s of `db_connect_timeout`.

The pytest timeout of 600 s then failed the test, and the bisect read the good
commit as `bad`. On a GitHub runner, the kernel refuses the same connect at
once. The probe also used Python 3.13, and CI
uses 3.12. `scripts/ci_pc/run_suite.sh` names the same hazard.

**The change.** `scripts/probe_present_tests.sh` does five things:

- It sets `UV_PYTHON=3.12`. With the default pytest command, it runs
  `uv sync` once on the host, because the namespace has no network.
- It runs the collection and the test run in a private network namespace
  with `lo` up (`PROBE_NETNS_CMD`, default `unshare -rn`). The pytest
  command is `uv run --no-sync python -m pytest`.
- It runs the tests as the real user, not as root. `unshare -r` makes the
  caller root, so a nested `unshare --user` maps the real uid and gid back.
  CI runs as a normal user. As root, a test reads a mode-000 file, and a
  test that skips for root always passes. Then a bisect ends as "cannot judge".
- It fails closed. It first runs `true` in the wrapper. When that fails, or
  the sync fails, it exits 3 ("cannot judge"). No test runs on the shared
  network. A pytest exit inside the namespace stands: 0 is good, 1 is bad.
- It writes a marker. Each call starts a new namespace, and a later
  `unshare` can fail under load with exit 1. So the wrapper writes a marker
  file right before it starts the command. When the marker is not there
  after a call, the helper exits 3, and it never reads the exit as `bad`.

**Acceptance.**

- The good commit `8967e85d7ff5` passes the probe of
  `test_every_studio_turn_passes_on_the_pack_arm`.
- A probe cannot reach a port of the host.
- A probe that cannot start its namespace is `skip`, and never `bad`.
- The tests in the probe run as the real user, not as root.

**The fences.** `tests/unit/test_probe_present_tests.py` and
`tests/unit/test_bisect_main.py` hold them:

- F1: a wrapper that fails gives exit 3, and pytest does not run.
- A wrapper that fails on the collection call or the run call gives exit 3,
  not 1. The marker shows that pytest did not start.
- F2: the collection and the run both go through the wrapper, with
  `UV_PYTHON=3.12`. A test that fails still gives exit 1, and a pass gives 0.
- F3 is advisory (R7). It skips where `unshare -rn` fails, as on GitHub
  runners and in Docker. Through the real wrapper, the kernel refuses a
  connect to a listening host port in less than one second. The test runs as the
  real uid and gid, and it cannot read a mode-000 file. F3 also skips when
  the test process runs as root.
- F4: the bisect reads a probe with no namespace as `(skip)`, not `(bad)`.

**The box step after the merge.** The coordinator moves
`~/lanes/auto-revert-src` to the merge commit. That is a `deploy`-gate act.
Until then, the pass on the box runs the old probe.

### 8.9 CIV-34a as built: conflict rules in the merge bot (2026-11-14)

A conflict gave 28 of 52 BACKs (CIV-25), and a conflicted PR gets no GitHub CI.
The bot now merges `main` into the PR branch and tries three rules per hunk.
`scripts/merge_conflict_rules.py` holds the rules. `merge_bot.sh` holds the
steps around them.

| Rule | When it applies |
|---|---|
| `trivial` | One side equals the base, or both sides are equal. |
| `table-rows` | A markdown table (`*.md` only) keyed by its first cell. Each side keeps its own rows. The rule refuses a row that changed on both sides, a changed header or separator row, and a row whose cell count is not the header's. |
| `additions` | Both sides only added lines, in a Python test file or an import block. Ruff must sort the imports. |
| `union` | `tests/fences.json` only. The helper merges it as JSON, and unites the list arrays with no repeat. |

Three rules of the first build are gone, because no real conflict reaches them.
`.gitattributes` gives `INDEX.md`, `HANDOFF.md` and `.env.example` the
`merge=union` driver, so git never stops on them, and no `CHANGELOG` file
exists. The tier floor (CIV-28b) sends a PR that touches `infra/postgres/`
BACK first, so `rebuild` had no case. `rerere` is off on every bot merge.

The helper refuses a file when one of these is true:

- A hunk fits no rule.
- A side holds a NUL byte or is not UTF-8.
- The path has the `binary` or `-merge` attribute.
- The result holds a conflict marker. The helper asks `git merge-file` for
  31-character markers and reads only those, so an RST border is text.
- The Python result does not compile.
- The Python result has one function or class name more often in one scope
  than ours or theirs has it. Python keeps the last def, so a test would
  vanish.

The PR then goes BACK with `conflict: no rule fits <files>`. A conflict in a
HIGH path, in `.github/workflows/` or in `infra/postgres/` always goes BACK.

The bot takes only a PR of this repo with base `main`. The head branch must
not have a protected name: `main`, `master`, `release`, `release/*` or
`green/*`. The bot checks this before any merge work.

The checks run on the merged tree before the commit. The bot runs `py_compile`
on the changed Python files and a YAML parse on the changed workflow files. It
runs only the tests that the resolution reaches: the conflicted test files,
plus `affected_tests.select` of the resolved files with no scanners. The full
gate is not here, because pr-check runs it on the new head. When the
`.test_durations` time of that set is over the cap (900 s), the PR goes BACK
with no run.

Ruff comes from `.venv/bin` of the bot checkout, or from `uv run --no-sync`.
With neither, the file is not resolved.

When all checks pass, the bot commits the merge. Each resolution adds one
`Conflict-Rule: <rule> <file>` trailer. Right before the push, the bot reads
the head branch with `git ls-remote`. When it moved, the PR goes BACK. The
push never uses force. The bot then logs `RESOLVED <pr> <rules>`, and the
state file pairs the queued SHA with the new head.

The push starts a new pr-check. The merge goes through `--match-head-commit`
on the new head. A conflicted PR never gets checks. So the bot looks for a
conflict while a PR waits on checks. A lane that reads a `RESOLVED` line pulls
its branch before its next commit. CIV-34b (a model-written proposal for a
conflict that no rule fits) is open.

### 8.10 CIV-RN as built: the merge gate sets the migration number (2026-11-26)

A builder books a number with `reserve_migration.sh`. When `main` takes that
number while the PR waits, premerge step 1 refuses the PR (R1). Before this
slice, the PR went back to its lane for a renumber by hand.

**The rule.** The builder keeps the number that it booked. lane-merge runs
the bot's own copy, `~/lanes/merge-bot-src/scripts/home_server/merge_bot.sh
--renumber <pr> <sha>`, right before premerge (`lane-merge.md` step d). The
copy in a PR branch can be old or changed, so lane-merge never runs it. The
sub-command does these steps:

1. It refuses a PR that is not open, a fork, or a base that is not `main`.
   It also refuses a protected head branch, and a head that is not `<sha>`.
2. It checks out `<sha>` on the bot branch `merge-bot/pr-<n>`, in the bot
   workdir, under the lock of the bot.
3. It reads the `.sql` files that the PR adds at the top level of
   `infra/postgres/`. Main's highest number comes from the same files. A
   subfolder such as `infra/postgres/generated/` never counts.
4. When one added file has a number at or below main's highest, every added
   file from that number up moves. So the PR keeps its own order (R6). An
   `ALTER` never lands before its `CREATE`.
5. It runs main's `scripts/renumber_migration.py`, from `git show
   origin/main:...` into the bot state folder. A PR cannot change the tool
   that runs with the push reach of the bot.
6. Each file first moves to a work number (900000 and up). Then, lowest first,
   it moves to the next number of `~/lanes/reserve_migration.sh <lane> <task>
   <pr>`, at the width of its old name. So no booked number meets a file of
   the PR. Each move rewrites each reference to the file name.
7. One commit holds all the moves:
   `merge gate: renumber migration <old> to <new> above main's <top> (R1)`.
8. `push_head` pushes it with no force. It is the one push of the bot
   (CIV-34a). It pushes only when the head branch on GitHub is still `<sha>`.
9. The log gets `RENUMBERED <pr> <old>-><new>[, ...]`. When a prose line still
   says `migration <old>`, the line ends with `check by hand: <file>:<line>`.
   The sub-command prints the new head SHA, and nothing else, on stdout.

The ledger books the number, so premerge step 0b names no other pull request.
A PR with no low number prints `nothing to renumber`, and nothing changes.
Each failure exits 1, resets the workdir to `<sha>` and pushes nothing. A
refused push, a moved head, a failed booking, a taken number and a dirty tree
are failures. A number that the ledger booked before the failure stays
booked, because only `reserve_migration.sh` writes the ledger.

When a pass of
the bot holds the lock, the sub-command waits up to `MERGE_BOT_RENUMBER_WAIT`
seconds (600). Then it exits 75. The flock lock and the mkdir lock both wait.

The sub-command never merges. The new head needs its own pr-check. lane-merge
waits for it, and then starts again at the first step of `lane-merge.md`. The
bot pass is the same as before, because a migration PR is HIGH tier (D218,
CIV-28b).

**Fence:** `tests/unit/test_merge_bot_renumber.py`. It covers a low number that
moves to the ledger's next number, with a rewritten reference. Then the real
premerge passes.

The fence also covers the order of a low and a high file, and a subfolder.
It covers main's copy of the tool, and two PRs with the same number. It covers a PR
with no migration, and each refusal that leaves the PR as it was. Exit 75
has a test for each lock. A second `git push` in the bot fails the test of the
push seam. `tests/unit/test_renumber_migration.py` covers `--file` and
`--width`.

### 8.11 SW-72 as built: the release record job (2026-11-29)

`deploy.yml` has the job `release-record`. `agent_coordination.md` row SW-72
owns it. This section is only a pointer.

- The job runs after `deploy`, `pull-delivery` and `release-commit`. It has
  `continue-on-error: true` and `timeout-minutes: 5`, and no job needs it. A
  failure of the job never turns a release red.
- The output `stale` of the `deploy` job tells the job to skip a stale run.
  The pull request window starts at the newest stored record, which the
  script reads through the signed `POST /releases/last`. It never starts at
  what the box served before the apply.
- The job runs `scripts/post_release_record.sh`. The script posts a signed
  record to `POST /releases` only when `/version` `sha` and `applied_sha`
  both contain the release commit. Each fault prints a warning and exits 0.
- The key is the secret `METORITE_RELEASE_KEY`, and the organization is the
  variable `METORITE_RELEASE_ORG`. With either one empty, the script prints a
  notice and posts nothing. The owner sets both.

**Fence:** `tests/unit/test_deploy_release_record.py`.
