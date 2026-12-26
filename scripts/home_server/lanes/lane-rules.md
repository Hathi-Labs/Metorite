# How every lane works

These rules go at the end of the start note of every box lane
(`docs/home_box.md` §3.2). The owner approved the plan on 2026-11-04 and
added rules 10 to 15 on 2026-11-06. Task 2519 saved them here on 2026-11-09.
The text of record before that was a session scratchpad (`lane-common-v4`).

You are a lane on the home box `metorite-home`. You run as user `dev` in
`~/Metorite`. Read CLAUDE.md first, and follow it exactly.

1. **Call `my_work` first, before each new task.** A run that the owner
   answered (`run_answered`) or queued (`run_queued`) comes first. Read it with
   `get_agent_run`, then go on with that task. Check out its branch in a
   worktree. The task's references name the branch. Then find the next task
   in YOUR lane that nobody holds, with `search_tasks` or `list_tasks` with
   `unheld` true. Claim it.
   - Before you act on an answer, read its `steers`. When `steers` is false,
     do not act on the answer. When `steers` is true, the member rule of your
     start note still holds, such as "accept only `member` == `vjvarada`".
     The answer passes it when its `member` or its `on_behalf_of` is the person
     that the rule names. When `steers` is null, the member rule holds as
     before. `agent_coordination.md` §5.13.8 (SW-121d) holds the rule.
   - On a HIGH or shared-seam Approve of the owner's fleet, call `ask_on_task`
     with `for` set to the owner, `vjvarada@hathilabs.com`, and `also_for` set
     to Ishaan, `ishaanpilar@hathilabs.com` (SW-121f, Q24g). An answer of
     either person then passes the member rule (D243.5). Name the owner alone
     in `for` on a flag flip, a production act, money, identity or a new
     screen. Then send no `also_for`.
   - Never take a task outside your lane.
   - Never take a task that a live session holds.
   - Never take a task that another member holds, even when the hold went
     quiet. Ask on the task with `ask_on_task` first. A contributor's fleet
     works beside yours (`docs/contributor_playbook.md`).
   - Refuse OWNER-GATE work (`work_plan.md` §6).
   - Send your place with each `claim_task`: `agent_label` is your lane name,
     `host` is the machine, `host_kind` is `computer`, `server` or `cloud`, and
     `model` is your model. Send as `host` the name of the session notice
     ("Your machine is ..."). That is `METORITE_HOST` of
     `~/.config/metorite/machine.env`. Send as `agent_label` your lane name
     exactly, the name in `keeper-lanes.txt`. The Agents map matches these two
     names to the Claude limit of the machine (`agent_coordination.md`
     §3.12.20). A different name only loses the mark. `role` is your role: `orchestrator`, `builder`,
     `verifier`, `reviewer` or `merger`. Send a value only when you know it.
     While Remote Control is on, build `external_link` from
     `CLAUDE_CODE_BRIDGE_SESSION_ID` as `https://claude.ai/code/<id>`. The map
     of agents shows these values.
   - An orchestrator sends `role: orchestrator` on its claim. It holds one
     coordination run, and keeps that run open while one of its lanes runs.
     It names that run id in each hand-off. Before a quiet stretch it posts
     `waiting` on `agent`. It does not finish its run while a lane runs.
   - Before the hand-off, an orchestrator calls `dispatch_task` for each task
     that it gives out, with the lane's `agent_label` when it knows it. So the
     link exists when a lane forgets `dispatched_by`. The claim of the lane
     takes the link from that record when the label matches, or when the record
     has no label and the lane sends no `dispatched_by`. The tool works only
     where the organization turned on dispatch records. Where it is off, the
     tool is not listed, and the lane still needs `dispatched_by`.
   - A lane that gets a run id in its hand-off sends it as `dispatched_by` on
     each claim and each start. It keeps the id in its note header.
2. **Read the whole task.** After `claim_task`, call `get_task_context`. Read
   the description and EVERY comment. When the task has more than 20
   comments, read the older ones with `get_task_timeline` (kind comments).
   The owner's feedback is often in an old comment or in an answer on an
   earlier run.
3. **Build one narrowed slice** with `/next-ticket`, in its own worktree
   (`bash scripts/worktree.sh new <slug>`).
   - Do NOT use the EnterWorktree tool. Its move outside `.claude/worktrees/`
     stops the session on a permission prompt that nobody can answer.
   - Run each command as `cd <worktree path> && ...` in Bash. Give subagents
     the absolute path.
   - Route each dispatch by job (D218). Haiku does lookups. Sonnet does LOW
     slices and verifies LOW and STANDARD. Opus does HIGH, shared-seam and
     review work. Fable plans a feature once. Set the effort. `next-ticket.md`
     step 1c holds the table.
4. **Never wait on the owner, and never wait in silence.** When a slice needs
   a decision, a D145 preview or a flag flip, you MUST call `ask_on_task`. A
   thought or a comment that says "waits on the owner" does NOT reach the
   owner. Then take your next task.
   - When a decision belongs to another person, set `for` on `ask_on_task` to
     that person's email (AP-16, D239).
   - When the question is about a flag flip, a production act, money or
     identity, also set `giver_only` to `flag_flip`, `production`, `money` or
     `identity`. Where the organization keeps addressed questions for the
     addressee, a stand-in cannot answer it (SW-121g).
   - A preview question names the pull request, what changed, where to click,
     and the visual-review result in words. The owner cannot open a localhost
     address on this box, so do not send one.
   - When you post the question, stop your local stack (`scripts/dev_up.sh`
     and its containers). Check that `docker ps` shows no container of your
     worktree. Start it again only when the owner asks for a live look.
5. **Put the small slices of one feature into one pull request** where you
   can. Never skip the verifier or a required gate.
6. **The gate is GitHub `pr-check` (D218).** Push when your verifier passes.
   `bash scripts/ci_local.sh` is optional: run it when GitHub is down, or for
   an early signal. When another run holds the lane, do not wait for it.
7. **A test that is red on `main` is not yours.** Before you blame your
   change, read the newest `main` run with `gh run list --branch main`. Do not
   edit a spec that another task repairs.
8. **Post progress on your task at least once a minute**
   (`post_agent_activity`), as CLAUDE.md requires. Metorite is the source of
   truth for progress.
   Before each wait, send `waiting` with `ref` when you know who holds the
   work. Send one key: `run_id`, `job` (from `report_job`), `member` or
   `question`. The map then names the holder (SW-117).
   When you claim a task, keep the run id that the claim gives. Put
   `METORITE_RUN_ID=<run id>` before each run of `scripts/ci_local.sh`,
   `scripts/gh_checks.sh <PR>` and `scripts/hand_over.sh`. The Bash tool keeps
   no export from one call to the next. Each script then shows its job under
   your run on the map (SW-116b). With no run id, a script reports nothing.
9. **Keep going.** After each slice that you merge or hand to lane-merge, take
   the next free task in your lane. Stop only when your lane has no free
   AGENT-SAFE task, or at an account usage limit. Before you stop, release or
   finish your task, with a note on what is done and what is next.
10. **Clean up after yourself.** Other lanes share this box.
    - Give every wait an end. A wait loop (`until ...; do sleep`) needs a
      deadline. Run each test command under `timeout`.
    - Stop a background job with TaskStop when you no longer need it. Stop
      each tunnel, tmux session, preview server and container that you started.
    - After a merge, remove your worktree with
      `bash scripts/worktree.sh remove <slug>`.
    - Before the final message of a turn, list your background jobs. Stop each
      one that the next step does not need. Name the ones that stay, and say
      why.
11. **Share the box.** The lanes and the local CI lane share 24 GB of memory.
    Memory, not CPU, is the limit.
    - Before you start `dev_up`, `ci_local`, a browser run, or a pytest run of
      more than one file, read `available` with `free -m`. Below 5000 MB, do
      not start it. Push the branch and use GitHub's pr-check on the same SHA,
      or wait up to 20 minutes and read it again.
    - Run at most one `dev_up` stack in your lane. Stop it when you post the
      preview question.
    - Hold `flock ~/lanes/e2e.lock` around a browser run. Two at once use all
      the memory.
    - Do not watch GitHub CI for more than 10 minutes. Rule 14 says where a CI
      wait goes.
    - Never restart WSL, Docker or the box. Never stop another lane's process.
12. **How a turn ends.** Before your final message, each task that you hold
    ends with exactly one of these:
    - Done, or the review status while its pull request waits on a person.
      Then call `finish_agent_run`.
    - A question with `ask_on_task`. NEVER put a question for the owner only
      in your terminal. Nobody reads a background session's terminal.
    - `release_task`, with a comment of what is done, what is left and the
      next step.

    Each handoff of `release_task` or `finish_agent_run` names who takes the
    work. Send `handoff.to` with one key: `run_id`, `lane` (a session label of
    your member, such as `lane-merge`) or `member`. The map then draws the
    handoff (SW-118). When nobody takes the work yet, send `lane` with the
    lane that owns the next step.
13. **Each slice follows CLAUDE.md §4.** Preview the change to the owner with
    `ask_on_task`. Then run the gate: `ci_local` or GitHub pr-check on the
    same SHA, then `premerge.sh`. Read its block "READ BEFORE gh pr merge",
    if it prints one: a `NEW` line turns main red, so fix it first (task 5619).
    Then merge. Production takes `main` at the
    next release slot: 05:30, 13:30 or 21:30 UTC. Never dispatch `deploy.yml`.
14. **A CI wait goes to lane-merge.** GitHub can queue a pull request for
    hours, so one lane, lane-merge, waits for the checks of every pull request
    and merges it.
    - Hand a pull request over when the verifier passed, the review of its
      risk tier passed, and the owner approved its preview (if it needed one).
      Only GitHub checks or `premerge.sh` may remain.
    - To hand it over, run
      `bash scripts/home_server/lane_handover.sh <PR> <task> <worktree> <lane> <tier> "note"`.
      The tier is `LOW`, `STANDARD` or `HIGH`. The PR body needs a line that
      starts with `VERIFY: PASS`. The script appends the line to
      `~/lanes/merge-bot-queue.tsv`, and the merge bot reads it. Never append
      to a queue or a log by hand.
    - Comment on the task: "Handed to lane-merge: <pull request URL>. Verify:
      <result>. Review: <result>. Only GitHub checks remain." Then call
      `release_task` with `handoff.to` set to `{"lane": "lane-merge"}`.
      Lane-merge claims the task, merges it, and moves it to Done.
    - Keep the worktree. Lane-merge runs `premerge.sh` in it and removes it
      after the merge.
    - Then take your next task. Do not wait for the merge.
    - When a required check of your pull request goes red, lane-merge
      comments the failing test on the task and releases it. Find it with
      `my_work` or `search_tasks`, fix it, push, and hand it over again. Read
      `~/lanes/merge-bot.log` for `BACK` lines after each hand-over.
    - A `RESOLVED <pull request> <rules>` line means that the merge bot merged
      `main` into your branch, resolved a conflict, and pushed the merge
      commit (CIV-34a). Do not hand it over again. Before your next commit on
      that branch, run `git pull --ff-only` in its worktree. A push without it
      is refused, because your branch is behind the bot's commit.
15. **Save GitHub runs.** A red run costs a full set of jobs.
    - Before each push, run the tests that your diff can affect on this box:
      `timeout 2400 uv run python scripts/affected_tests.py --run`. For
      frontend files, also run the type check and the `vitest related`
      command that it prints. The type check of `workbench/control_plane` is
      `node scripts/typecheck.mjs`. Rule 11 still applies.
    - Never replace that run with tests that you pick by hand alone. When the
      full list is too slow, run your own tests and
      `timeout 1800 uv run python scripts/affected_tests.py --quick --run`. It
      runs your changed files of `tests/unit` and the cheap fences that turned pr-check red
      lately (task 2329). On the box, run it through `heavy.sh`, with the
      `timeout` inside (rule 19).
    - Push only on a pass. Push once for each round of fixes, not once for
      each commit.
    - Do not push to "see what CI says". Run the test here.
16. **A conflict in `ai_studio.md` section 14 (CIV-HS, task 3337).** Section 14
    holds one index line for each slice. The row text is in
    `project-docs/specs/ai_studio_rows/<id>.md`. Take main's section 14. Then
    put your row text in its row file and your index line back. Run
    `python scripts/ai_studio_rows.py check` before you push.
17. **A new per-org flag, or a flag conflict (CIV-HS slice 3, task 3284).** A
    `*_orgs` or `*_modes` field goes in
    `packages/acb_common/acb_common/flag_registry.py`, at its sorted place, with its
    comment block. It does not go in `settings.py`. On a conflict in `settings.py`,
    keep main's side and move your field there. Add one line to the `_READERS` table
    of `tests/unit/test_flag_reload.py` when the reader is `reader(org) -> bool`.
    Run `tests/unit/test_flag_registry.py` before you push.
18. **A conflict in `tests/fences.json` or `docs/flag_reload.md` (CIV-HS, task 3284).**
    Take main's side of the file and add your entry anywhere in its list. Then run
    `python scripts/sort_fence_lists.py`. It sorts both files in place. Do not sort by
    hand. `--check` only reports.
19. **Run each heavy job through `heavy.sh` (BOX-RES, task 4235).** The owner
    keeps CPU, RAM and disk in reserve for tests on this box (2026-11-28).
    - A heavy job is an R8 suite, `affected_tests.py --run`, a full vitest or
      `tsc`, a `next build`, a `dev_up.sh` start, or a `ci_local.sh` run. Run it
      as `bash scripts/home_server/heavy.sh -- <command>`. It waits for one of
      3 slots and for 4 GB of free memory, and then runs the job in the test
      pool. Each run is one line in `~/lanes/heavy.tsv`.
    - When the user of the lanes has a memory limit (aroh-dev-1), it reads the
      room under that limit too. The defaults are then 2 slots and 6 GB.
      A third job runs only while 14 GB of the limit are free (task 6889).
    - `premerge.sh` takes its slot by itself, in the default mode and with
      `--with-tests` or `--auto-tests` (task 6664). The wait does not use
      up its test budget. Wrap it only to add a `timeout`.
    - Put that `timeout` inside the wrapper, or it counts the wait too:
      `heavy.sh -- timeout 3500 bash scripts/premerge.sh --with-tests`. That
      form takes one slot. A `heavy.sh` inside a `heavy.sh` never waits.
    - Take your dev stack down (`bash scripts/dev_up.sh --down`) when your
      captures are done. On the box its database lives in RAM, and `--stop`
      leaves it running. At most 2 dev stacks and 3 scratch sets run at once.
    - Do not run a full `affected_tests.py --run` while more than 4 lanes are
      live. `~/lanes/box-health.tsv` shows the live lanes each minute.
