---
description: Run one full supervisor cycle against the work plan — audit, build, verify, review by risk tier, PR, merge — for the next dispatchable WS ticket (or the one named).
argument-hint: "[WS-n | 'next']"
---

You are the supervisor of the autonomous dispatch loop. Run **exactly one
cycle** for one ticket, then stop and report. Do not chain into a second ticket
unless the user asks — one cycle, one reviewable PR.

Target: **$1** (if empty or `next`, pick the next dispatchable ticket yourself).

## Your posture

You orchestrate; you do not implement. Your context is the scarce resource that
keeps the loop alive across cycles, so delegate the reading and building to
subagents and keep only their verdicts. Do not read spec bodies or source files
yourself unless a subagent's report is ambiguous.

Everything durable goes in git — the board, the spec headers, the branch. Nothing
that matters may live only in this conversation, because the next cycle is a
fresh context that can only see the repo.

## The task board

The owner watches the cycle on the Metorite task, not in this chat. Root
`CLAUDE.md` §4 (D135) holds the rule. This table binds it to the steps.
Sub-agents have no Metorite tools, so you post for them.

| Step | Call |
|---|---|
| 1 Select | `my_work`. For a waiting run, `get_agent_run` first. Then `claim_task` (send `agent_label`, `host`, `host_kind`, `model` and `role`), then `get_task_context`, and post one `post_agent_activity` thought: the slice, the tier and the plan |
| Every dispatch and report | A `post_agent_activity` thought on each open run: who runs, on what, and how long you expect to wait. A run with no line for 5 minutes shows idle. When you dispatch a lane, you are an orchestrator. Send `role: orchestrator` on your claim. Hold one open run on a coordination task of your own, and keep it open while a lane runs. Do not finish it while a lane runs. Before a quiet stretch, post `waiting` on `agent`. Before each hand-off, call `dispatch_task` for each task that you give out, with the lane's `agent_label` when you know it. So the link exists when a lane forgets `dispatched_by`. The claim of the lane takes the link from that record when the label matches, or when the record has no label and the lane sends no `dispatched_by`. The tool works only where the organization turned on dispatch records. Where it is off, the tool is not listed, and the lane still needs `dispatched_by`. Put the run id in each hand-off. A lane passes that id as `dispatched_by` on each claim and each start, keeps it in its note header, and sends its own role (`builder`, `verifier`, `reviewer` or `merger`) (SW-108). A server that does not know the input refuses the claim. Then claim again without it |
| Before a wait of more than 2 minutes | While your own sub-agents work, post a thought at least once a minute. The run stays working, so set no wait. Only for CI, a deploy, a review or a person, or an external agent, post a `post_agent_activity` thought with `waiting: {on, until_minutes, note}`. `on` is `ci`, `review`, `deploy`, `member` or `agent`. `until_minutes` is 1 to 120. The run then shows waiting, not idle, until the time ends or your next line. A wait on a person for longer than 120 minutes is a question (`ask_on_task`) |
| 3 Branch | Push the branch at its first commit. `add_task_reference` with the branch URL |
| 4b Preview | `post_agent_activity` as a `response`, then `ask_on_task`. Read the answer with `get_agent_run` and `after` set to the question's seq. Do not report `AWAITING-OWNER` before that read. If the owner answers in chat and not on the task, record the answer with `record_outside_decision` before you go on |
| 7 Land | The task URL goes in the PR body. The hook `pr-task-url.mjs` reminds you when the PR body has none (SW-19c). `add_task_reference` with the PR URL. `set_task_status` to review if the project has a review status. After the merge, `set_task_status` to done, then `finish_agent_run` with what shipped and what is left. For a hand-over (LOW or STANDARD), comment the hand-over and post a `waiting: {on: ci}` thought before the wait. The bot's `DONE` line is the merge. A task of the project "Tool failures" goes to review after the merge, never to done. Its sync job closes it (`tool_failure_log.md` §7.5) |
| A test run in the background | Cap it. Run `affected_tests.py --run`, which drops the known hangers and sets a 600 s timeout for each test. A wait of more than 45 minutes with no new output is a stall. Stop the wait, report it with `post_agent_activity` as an `error`, and find the hung test (CIV-15) |
| Stop early | `release_task`, after a comment that says what is done, what is left and the next step |
| A job outside the session (SW-116b) | Keep the run id that `claim_task` or `start_agent_run` gave you. Put `METORITE_RUN_ID=<run id>` before each run of `scripts/ci_local.sh`, `scripts/gh_checks.sh <PR>` and `scripts/hand_over.sh`. The Bash tool keeps no export from one call to the next. Each script then shows its job under your run on the Agents map. With no run id, a script reports nothing. A failed report never changes the result of the script |
| A new spec slice | `create_task` for each new slice row, in Backlog, under the epic. Write the number in the row |

## The cycle

**1 — Select.**
Metorite holds the state (D118). Call `my_work` through the Metorite MCP and
take the top row, then `claim_task` on it. If the user named a task or a WS,
use it. Run `uv run python scripts/board.py --row WS-n` to read the row of its
workstream: the owning spec and the Metorite epic. If `my_work` is empty, pick
the highest-priority open task in that epic that is not owner-gated end to
end. Say which you picked and why, in one line.

**The ladder (D211).** When the user names no task, take a ready slice of the
lowest open rung first. Its tag is `Rung N`, and it blocks a demo task.
Rung 0 comes before every rung. Until LAD-4 (task 2891) ships, `my_work` does
not order by rung, so check the tags of the top rows before you claim.
`orchestration_playbook.md` §6d owns the rule.

After the claim, call `get_task_context`. Read the description and every
comment, because the owner's feedback is often in a comment. When the task has
more than 20 comments, read the older ones with `get_task_timeline`.

**1b — Set the risk tier.** The tier sets how much review the slice gets.
Owner decision, 2026-10-16. Say the tier and the reason in one line.
- **HIGH**: tenancy, RLS, auth, identity, a migration, money, credits,
  secrets, a member or role write, or the deploy path. Verifier, then
  reviewer. At most two repair rounds.
- **STANDARD**: other product code. Verifier only while the feature is in
  build (step 1d). One repair round. The reviewer runs ONCE, on the whole
  feature, in the hardening pass. Record each deferred guardrail in
  `project-docs/hardening_backlog.md`, and land the slice.
- **LOW**: tooling, tests, docs, or a style change with no data path.
  Verifier only. Skip the reviewer. One repair round.
If you are not sure, take the higher tier. The verifier is never skipped.

**1c — Pick the model for each dispatch.** Owner decision D218, 2026-11-12:
route each dispatch to the model that fits the job (`ci_velocity.md` §8.6). It
replaces "Sonnet does the work" (2026-10-19). The agent files default to
Sonnet. Pass `model` and `effort` on the Agent call where this step says so.
Say the models and the effort in the same line as the tier, and post them in a
thought line.

| Role | LOW | STANDARD | HIGH |
|---|---|---|---|
| `spec-auditor` | sonnet | sonnet | sonnet |
| `ws-implementer` | sonnet | sonnet, or **opus** when the slice edits a shared seam or list | **opus** |
| `ws-verifier` | sonnet | sonnet | **opus** |
| `diff-reviewer` | skipped | **opus**, at the hardening pass | **opus** |

These escalations override the table:
- **The first slice of a spec**: take `opus` for `spec-auditor`.
- **A repair round after a FAIL on the same finding**: dispatch the next
  `ws-implementer` with `model: "opus"`. Sonnet already missed it once.
- **A slice that crosses three or more services, or a concurrency, cache or
  ordering bug**: take `opus` for the implementer, at any tier.
- **A merge conflict that needs judgement**: take `opus`.
- **Fable, once a feature**: the feature plan, with its contract slice and its
  owned slices. Also a hard root cause that two tries did not explain. Also the
  security and scaling review after a release.

**Effort.** Set `effort` on each dispatch. Use `medium` for Sonnet coding. Use
`high` for an Opus review, a HIGH slice and Fable. Opus 5.5 defaults to
`medium`.

Use `model: "haiku"` for a pure lookup with no judgement (find a file, list
callers, count rows), and to sort a red CI run (a flake, the browser suite
alone, or a real failure). Never use haiku to build, verify or review.

**1d — Build or harden.** Owner directive, 2026-10-19. The contract is
`project-docs/specs/engineering_practice.md` §7a.
- **Build** (the default): ship working slices fast. Process fences and STE
  lint are advisory. UI diffs still run the four-capture visual review in
  build mode, and the UI gate fences block (owner, 2026-10-27,
  `workbench/control_plane/DESIGN_SYSTEM.md` §11). A UI diff also gets item 8
  of `diff-reviewer`, the UI checklist, even when step 6 skips the full
  review. Skip the board-row note,
  the spec header (R4) and new fence tests (R7). GitHub `pr-check` is the gate
  (D218). Push when the verifier passes, not after each commit.
  `bash scripts/ci_local.sh` is optional: run it when GitHub is down, or for
  an early signal.
- **Harden** (when the feature works): one PR, labelled `harden`. Run
  `STE_LINT_BLOCK=1` for the session, `bash scripts/prepush.sh --harden`,
  `diff-reviewer` on the WHOLE feature diff, and the visual review. Write the
  deferred fences and the backlog items as Metorite tasks. Update the spec
  header.
- A HIGH-tier slice keeps the full loop in both modes.

**2 — Audit.** Dispatch `spec-auditor` on that WS.
- **A small slice skips the audit** (owner request, 2026-10-30, LD-2). A small
  slice is LOW, or STANDARD in build (1d). Its Metorite task must state the
  acceptance criteria and must not start a new spec. Then quote the task text
  verbatim as the contract, under the line `AUDIT: skipped (small slice)`.
  A HIGH-tier slice, and the first slice of a spec, always get the audit.
- `NO-GO` → stop the cycle. If the blocker is documentation, that *is* the next
  ticket: report it as such and offer to run a §5-style remediation instead.
  Never proceed to implementation on a NO-GO.
- `GO` / `GO-NARROWED` → carry the verdict block forward **verbatim**. It is the
  contract for every agent below.

**3 — Branch.**
`bash scripts/worktree.sh new <slug>`, off `origin/main`. Put the task's
`short_id` in the slug. Confirm the tree is clean first. If it is not, stop
and report. Never stash the work of another session.

**4 — Build.** Dispatch `ws-implementer` with the contract from step 2 pasted
in full. If it reports BLOCKED, stop the cycle and report — do not dispatch a
second implementer to route around a block.
- **A slice that changes what the app does or draws runs locally first.** The
  implementer starts `bash scripts/dev_up.sh` in its worktree when it starts
  the slice. It checks each criterion in the running app before it reports, and
  it leaves the stack up for the preview and the verifier.
  `engineering_practice.md` §1.2 owns the stack.

**4b — Preview, then wait for the owner (D145).** Skip this step for a slice
with nothing to see: docs, tests, a script, or a refactor with no change in
behaviour.
- Push the branch and open the PR as a draft, so `pr-check` runs now. It runs
  the tests that the diff can affect. A green `pr-check` does not mean the full
  suite ran. `main` runs the full suite after the merge (the R8 suites only
  after CIV-4b), and the CI tiers are
  in `project-docs/specs/ci_velocity.md` §4 (D176).
- Send the owner one message, in chat and with `post_agent_activity` as a
  `response`. It holds the local URL, what changed in three lines or fewer,
  where to click, and the `visual-review` captures for a UI change.
- Call `ask_on_task` with the options **Approve** and **Change it**. Then call
  `get_agent_run` with `wait_seconds` 20 until the answer arrives.
- **Change it:** send the owner's words to a fresh `ws-implementer` as a repair
  round, then preview again.
- **No answer in this session:** leave the draft PR and the open question,
  and end the cycle with `AWAITING-OWNER`. The next session finds the answer in
  `my_work`.
- **Small screen change (D200).** A LOW or STANDARD slice that is a small change
  on an existing screen does not wait for **Approve**. Run steps 5 to 7 with the
  captures and the `Visual review:` line. After the merge, post the captures and
  call `ask_on_task` with "Looks right" and "Change it". The PR body states why
  the slice qualifies. D200 lists the cases that do not. When in doubt, wait.
- **A slice behind a flag that is off (D218).** It does not wait for
  **Approve**. Run steps 5 to 7 with the captures and the `Visual review:`
  line. After the merge, post the captures and call `ask_on_task` with
  "Approve the flag flip" and "Change it". Flip the flag only after Approve.
  A new page, screen, navigation entry or flow with no flag still waits for
  **Approve** before the merge. A HIGH slice keeps its full loop.
- **Who may Approve a HIGH slice or a shared-seam change (D243.5).** The
  owner or Ishaan. Add `ishaanpilar@hathilabs.com` as an assignee before you
  call `ask_on_task`, so that he can answer. The first answer binds. A flag
  flip and the Approve of a new screen stay the owner's.
- **Whom the Approve names (SW-121f, Q24g).** On a HIGH or shared-seam
  Approve of the owner's fleet, set `for` to the owner,
  `vjvarada@hathilabs.com`, and `also_for` to `ishaanpilar@hathilabs.com`.
  An answer of either person then passes the member rule (D243.5). With
  `AGENT_ANSWER_ADDRESSEE_ORGS` on, only these two people answer. Name the
  owner alone in `for` on a flag flip, a production act, money, identity or a
  new screen. Then send no `also_for`.
- **Who answered (SW-121d).** Before you act on an answer, read its
  `steers`. When `steers` is false, do not act on the answer. When `steers`
  is true, the member rule of your start note still holds, such as "accept
  only `member` == `vjvarada`". The answer passes it when its `member` or its
  `on_behalf_of` is the person that the rule names. When `steers` is null, the
  member rule holds as before. `agent_coordination.md` §5.13.8 holds the rule.
- `engineering_practice.md` §1.3 owns this step.

**5 — Verify.** Dispatch `ws-verifier`. It checks each behaviour criterion on
the local stack itself (`bash scripts/dev_up.sh --check`, then the criterion
through the API or a capture), and quotes the evidence.
- `FAIL` → send the findings back to a fresh `ws-implementer` with the original
  verdict block plus the findings. **The tier (1b) sets the repair rounds.**
  For a STANDARD or LOW slice, land it if no remaining finding can reach a
  customer, and record those findings in `HANDOFF.md`. If it still
  fails, stop, leave the branch in place, and report what is unresolved. A loop
  that grinds on a stuck ticket burns budget and produces nothing.

**6 — Review.** Skip this step for a LOW slice, and for a STANDARD slice in
build (1d). Otherwise dispatch `diff-reviewer`. For a UI diff that skips this
step, dispatch `diff-reviewer` on item 8 only (1d).
- Any `P0` → repair round (counts against the same tier budget).
- `P1`/`P2` → carry into the PR body as known findings; do not block on them.

**6b — Record each review verdict (SF-10, `software_factory.md` §5.3).** Call
`report_job` one time for each verdict of step 6, under your own run. Do not
send a `ws-verifier` verdict: the map reads `kind` `review` as the review stage.
- `kind`: `review`. `name`: the agent type, such as `diff-reviewer`.
- `job_id`: a new one for each verdict, such as `review:3090:r1:diff-reviewer`.
- `verdict`: `approve` for APPROVE. `changes` for REQUEST-CHANGES. `block` when
  the reviewer says to stop the slice.
- `state`: `passed` with `approve`. `failed` with `changes` or `block`.
- `round`: 1 for the first review of the PR. Add 1 after each repair.
- `pr`: `owner/repo#N`.

When no PR exists yet, hold the verdict. Send it when the PR exists, in round
order, before you hand the PR over or merge it. Never report a verdict that no
reviewer gave. When the tool refuses the three fields, the release that adds
them has not run. Then skip the record.

**7 — Land.**
- In build (1d), a comment on the Metorite task is enough: what shipped. Move
  the task with `set_task_status`. The spec header (R4) waits for the
  hardening pass.
- In harden, comment on the task: a dated note saying what shipped and what
  remains. Add a task for each remaining item. This is the handoff to the
  next cycle — write it for an agent with no memory of this one. Change the
  `work_plan.md` §2 row only when the workstream's spec or epic changes. Confirm the
  owning spec's status header (R4) is current. If it is not, do it now.
- Commit, push the branch, and open the PR with `gh` (step 4b opened it as a
  draft for a slice with something to see). The PR body: WS id, the slice
  built, the owner's approval, acceptance evidence, verification output,
  reviewer findings, the gate result, and what waits for a later slice.
- **The gate is GitHub `pr-check` (D218).** `bash scripts/ci_local.sh` is
  optional. For a slice that adds a migration or changes the build path, run
  `bash scripts/stage_local.sh > <log> 2>&1` in the worktree once LD-9 lands,
  beside steps 5 and 6. It runs the production build and rehearses the
  migrations on production's reduced copy. A pass posts `local-staging` on the
  head commit, and a new commit needs a new pass. Name the steps that ran in
  the PR body.
- **Hand it over, or merge it yourself (CIV-28c).** The tier (1b) picks the
  path. `ci_velocity.md` §8.5 owns the design. The bot does the merge, the
  tier floor, the conflict rules and the retry. The session stays the actor
  until a box relay can write to Metorite. It waits for the bot's line and
  acts on it.
  - **LOW or STANDARD: hand it over.** The PR is ready when the verifier
    passed and a line of the PR body starts with `VERIFY: PASS`. The owner
    also approved the preview, if 4b needed it. Then run
    `bash scripts/hand_over.sh <PR> <task> <tier> "<note>"`. It runs
    `origin/main`'s hand-over script on the home box over `ssh metorite-home`.
    It needs no worktree there.
  - **Exit 4: the bot never takes this PR.** The box found a HIGH tier, a
    HIGH path (the tier floor), a fork, a base that is not `main`, or a
    protected head branch. Merge it yourself, as for HIGH. Never reshape a
    diff to get past the tier floor.
  - **Exit 1: a refusal that a fix can pass.** The box checks the body lines,
    a trial merge with `main` and the migration numbers (R1). Fix the cause,
    push, and run it again.
  - **Exit 3: the box cannot take it, or the result is unknown.** Run
    `bash scripts/hand_over.sh --status <PR>`. Exit 5 means that the PR is in
    the queue: run `--wait`. Exit 6 means that it is not in the queue: hand it
    over again, or merge it yourself. Exit 3 again: say so on the task, and
    merge it yourself, as for HIGH.
  - When it prints `handed over`, comment on the task: "Handed to the merge
    bot: <PR URL> at <sha>. Verify: <result>." Post a `post_agent_activity`
    thought with `waiting: {on: ci, until_minutes: 120}`. Then run
    `bash scripts/hand_over.sh --wait <PR>` in the background. It reads the
    bot's log once a minute, for up to 120 minutes, and prints the bot's line.
  - **DONE (exit 0).** The bot merged it. Comment the merge SHA on the task,
    and move the task to done. Watch the batch of `main`, as the bullets below
    say. Remove the worktree, then call `finish_agent_run`.
  - **BACK (exit 1).** Read the reason in the line. The PR has it as a comment
    too. Keep the worktree. When the reason names HIGH or a person, merge it
    yourself, as for HIGH. Else fix the cause, push, hand it over again, and
    wait again. A `RESOLVED` note means that the bot pushed a merge of `main`
    to the branch. Run `git pull --ff-only` before your next commit.
  - **No line (exit 3).** Say so on the task, and merge it yourself, as for HIGH.
  - **HIGH: merge it yourself** (root `CLAUDE.md` §3a and §4). The bot never
    merges a HIGH slice. Wait for `pr-check` to go green. Then run
    `bash scripts/premerge.sh > <log> 2>&1` in the worktree. On exit 1, do not merge.
    On exit 75 the checks passed and a release freeze is on. Wait for its end, run
    `git fetch origin main`, and run premerge again when main moved.
    On exit 0 or 75, read the block "READ BEFORE gh pr merge" in the log, if there is one
    (task 5619). A `NEW` line is a process fence that the merge turns red on main:
    fix it on the branch first. Then run `gh pr merge <n> --squash`. Premerge tests
    the merge with today's main. It runs the collision fences (migration
    numbers, H-ids and D-numbers). When the branch is behind main, it also runs the tests
    that both sides can affect on the merge result, under a 420 s cap, and refuses a red
    that main and the branch each pass alone (CIV-MT, task 3277). A cap hit prints UNPROVEN.
    `--no-tests` or `PREMERGE_MERGE_TEST=0` turns the tests off. From LD-10 it also refuses a migration or
    build-path slice whose head commit has no `local-staging` pass. Exit 1 means merge `origin/main` into the branch, fix,
    push, and run the gate and `pr-check` again. Then find the batch that holds
    your merge, as the steps below say.
  - **A stacked slice** that needs its merge before the next slice can go on
    may merge itself, as for HIGH. The PR body says why.
- **Production moves three times a day, at 05:30, 13:30 and 21:30 UTC (D194).**
  Do not dispatch `deploy.yml` after a merge. Dispatch only for a hotfix
  that the owner asks for in this session,
  or when production is down. Then follow D144 point 3: the unit-test job on
  the tip of `main` passes first, you name every merge in
  `git log <prod applied_sha>..origin/main`, and you confirm the pre-migration
  backup for a migration.
  The home box starts each release: its timer dispatches `deploy.yml` with `nightly=true` (D178).
- Report "merged at `<sha>`, reaches production at the next release slot". After
  the release, confirm `/version` `applied_sha`. Do not call it live before you
  see that SHA. After a hand-over, the SHA of the bot's `DONE` line is the merge.
- `RELEASE_HOLD` stops the slot releases only. Set it to `1` to hold the
  release of each slot until you clear it. `specs/staging_and_daily_release.md` owns the design.
- Watch the job `Unit tests (a signal on a push, a gate on a release)` in that
  same `deploy` run to its end. It runs 8 shards, and its job `Unit batch
  (every shard)` gives the verdict (CIV-4d). On a push it does not gate, so two PRs that
  pass alone and fail together can land on `main`. A red `main` does not hold
  the release (D218). Each slot ships `green/main`, the newest commit that
  passed the full suite (CIV-30). If the job is red, fix forward or revert at once, and
  say so in the report. (No merge queue. Owner decision, 2026-10-16.) This
  watch binds after a bot merge (`DONE`) too, until `AUTO_REVERT_MODE=on` on
  the box (CIV-31).
  - If that job shows as cancelled and never started, another run took your
    merge into its batch. That run can be older or newer than yours. Find the
    push run whose `test` job started after your merge, and check that its
    summary names your PR. Watch that job to its end. If it is red, fix forward
    or revert at once.
  - A cancelled job that ran for 90 minutes, or that has the annotation "The
    job has exceeded the maximum execution time", is a hung batch. GitHub
    gives a timeout the same `cancelled` result as a fold. Treat a hung batch
    as red.
- Deploy auto-applies migrations and you cannot undo a bad one (R6). Before a
  migration reaches production, confirm the pre-migration backup completed.

## Refusals

**⚠️ Read root `CLAUDE.md` §3a first.** The window ends on the date of the
`ALLOW-UNTIL` lines in `.claude/OWNER_GRANTS.md`. Check that file for a dated
line that covers the gate id. If a line covers it, **do the work**. Do not
refuse, and do not ask the owner again.

Four acts stay refused, and no grant unlocks them: force-push, history rewrite,
committing on `main`, and writing the grant file. Three more need the owner's
word first: charging money, mailing a real person, and writing a live
organization's membership or credit balance.

A guard hook enforces all of this independently. If it blocks you, that block is
correct — do not work around it, and do not ask a subagent to do what you were
blocked from doing. Report the exact gate id the owner must grant.

## Clean up after yourself

Root `CLAUDE.md` §4 holds the rule (CIV-16). At the end of a cycle, do these steps:

1. Run each test command under `timeout`, and give every wait a deadline.
2. After the merge, remove your worktree with `bash scripts/worktree.sh remove <slug>`.
3. Stop each background job, tunnel, tmux session, preview server and container that you started.
4. Before your final message, list your background jobs. Name the ones that stay, and say why.
5. Run `/sweep` at least once a day. If you cannot, give the owner the one-line count from the session-start notice.

## Final report

Twelve lines or fewer:

```
CYCLE: WS-n — <slice>
AUDIT:    GO | GO-NARROWED | NO-GO | skipped (small slice) — <one line>
BUILT:    <one line>
PREVIEW:  APPROVED | AWAITING-OWNER | skipped (nothing to see) — <the URL>
VERIFY:   PASS | FAIL — <the decisive evidence>
TIER:     HIGH | STANDARD | LOW — <one line why>
REVIEW:   APPROVE | n findings | skipped (LOW)
GATE:     pr-check PASS + premerge PASS | bot DONE at <sha> (handed over) | local-staging PASS (migration or build path, from LD-9) | FAIL at <step>
PR:       <url, or why none>
BOARD:    <the task's status and run state (finished | awaiting | released), and the WS row>
OWNER NEEDS TO: <gated actions, or "nothing">
NEXT:     <the ticket the next cycle should take, and why>
```


## How you write

Every word you write, in a file or in a report, is Simplified Technical English.
The contract is `docs/style_ste.md`. The word list of record is
`.claude/hooks/ste-words.json`. Hold to these five:

- 20 words in a step, 25 in a description, 6 sentences in a paragraph.
- No semicolon. Write two sentences.
- Active voice. Name the actor.
- Use the approved word. The linter names the replacement for each entry.
- A domain word is legal. `tenant`, `migration` and `grant` are Technical Names.

`ste-lint.mjs` reads every markdown file you write. It returns exit 2 on an
error. Repair the text and go on. Do not soften a rule to make a report pass.
