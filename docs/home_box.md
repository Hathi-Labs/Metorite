# The home box: agent sessions and CI on `metorite-home`

The home box is the CI and agent machine of the project (task 1534). This
page tells a session how to reach it, how to give it a session, and how to
run CI there. It points to the code and does not copy it. The owner of each
topic is named in its section.

Task 2519 wrote this page on 2026-11-09. Before then, most of it lived only in
a session scratchpad and on the owner's PC.

This page is the worked case for one machine. `docs/dev_capacity.md` holds
the method for any machine: how to size the work, and how to add or retire a
machine.

To build and see a feature on a dev stack with a real model, read
`docs/local_first.md`. It holds `dev_up.sh --model --profile`, the proof robot
and the loop for a new developer.

---

## 1. What the box is

| Part | Value |
|---|---|
| Host | The owner's Windows 11 PC. The owner also uses it as a desktop. |
| Linux | The WSL distro `metorite`, Ubuntu 24.04. |
| Size | 16 CPUs and 24 GB of WSL memory, with 16 GB of swap. **Memory is the limit, not CPU.** |
| Disk | `C:\wsl\metorite\ext4.vhdx`. It grows and never shrinks. A full `C:` drive stops the box (§7). |
| Network | Tailscale. The box is on the tailnet as `metorite-home`. |
| Claude | Claude Code, signed in as user `dev` through the account Hub (§5). |

### Users and how to reach them

| User | What it does | From the owner's PC |
|---|---|---|
| `dev` | Agent sessions, the lane keeper, the Hub and Remote Control | `ssh metorite-home` |
| `acb` | Admin, with passwordless sudo | `ssh metorite-home-admin` |
| `ci` | The `ci_local` lane. Docker, no sudo. | `bash scripts/ci_local.sh` reaches it |
| `ghrunner` | The GitHub Actions runners, with rootless Docker (§6.3) | Through `acb` only |
| Windows admin | Repairs only: restart WSL, free disk space | `ssh metorite-home-win` (10 to 17 s per call) |

The three aliases live in `~/.ssh/config` on the owner's PC. `metorite-home`
and `metorite-home-admin` go to the tailnet name `metorite-home`, port 2222,
as `dev` and `acb`. `metorite-home-win` goes to port 22 of the Windows host.
Both sshd servers take keys only.

To set the box up from nothing, use `scripts/home_server/`:
`remote_access.ps1`, then `wsl_setup.ps1`, then `setup.sh`. The user units
are in `scripts/home_server/systemd/README.md`.

---

## 2. Check the box

Run these from the owner's PC. Each one only reads.

```bash
ssh metorite-home 'free -m | sed -n 2p; df -h ~ | tail -1; claude --version'
ssh metorite-home 'cd ~/Metorite && claude mcp list'     # metorite must say "Connected"
ssh metorite-home 'tail -5 ~/lanes/keeper.log; cat ~/lanes/keeper-lanes.txt'
ssh metorite-home 'systemctl --user list-timers --no-legend'
bash scripts/home_server/box.sh sessions                 # each session, its task, its last line
```

Read the results this way:

- Do not start a test run, `dev_up` or a new lane when `available` memory
  is below 5000 MB.
- When `claude mcp list` shows `metorite` as "Needs authentication", a lane
  cannot claim a task or write a comment. Repair the sign-in first (§5.2).
- `claude agents --json --all` lists every session, also the old ones. A
  session with no process is a dead record.

⚠️ An `ssh` call whose output goes straight to the Bash tool can hang past
its timeout. Write the output to a file, then read the file.

---

## 3. Give the box a session (a lane)

A **lane** is one `claude --bg` session on the box, named `lane-<x>`, with
Remote Control on. It works one stream of Metorite tasks, and it follows the
lane rules in `scripts/home_server/lanes/lane-rules.md`.

### 3.1 Before you start a lane

1. Check the box (§2). The Metorite MCP must be connected, and 5000 MB of
   memory must be free.
2. Read the live account and its limits: `bash scripts/home_server/box.sh accounts`.
   On 2026-11-07, twelve lanes used about 4% of one Max 5x account's weekly
   limit in one hour.
3. Choose the tasks. Name the task numbers in the start note. A lane that
   gets "take the next free task" often reports that it has nothing to do.

### 3.2 Write the start note

The start note is the first prompt of the session. Put these parts in one
plain text file on the PC:

1. The lane's name, its stream and the task numbers, in priority order. Name
   the lane as `agent_label`, and the machine as `host`. The lane sends both
   with each claim (task 3626, SW-105).
2. A time window, not a hard deadline. A lane refuses a HIGH slice that
   cannot finish before a hard deadline, so it stops early.
3. The full text of `scripts/home_server/lanes/lane-rules.md`.
4. For the merge lane only: `scripts/home_server/lanes/lane-merge.md` before
   the lane rules.

When an orchestrator writes the note, its first line names the run id of the
orchestrator, for example `Dispatched by run <run id>`. The lane passes that id
as `dispatched_by` on each claim. A server that does not know the input
refuses the claim, so the lane then claims again without it. The lane keeps
the line in the note header, so a lane that restarts finds its dispatcher
(SW-108). A note with no orchestrator carries no such line.

### 3.3 Start the lane

```bash
bash scripts/home_server/box.sh start lane-x sonnet path/to/start-note.txt
```

The helper copies the note to `~/lanes/lane-x.txt` on the box and runs this
command there:

```bash
cd ~/Metorite && git fetch -q origin && \
  claude --bg --remote-control lane-x -n lane-x --model sonnet \
    --permission-mode auto "$(cat ~/lanes/lane-x.txt)"
```

Always pass `--model` and `--permission-mode auto`. A background session that
stops on a permission prompt waits forever, because nobody reads its terminal.
Use `opus` only for a lane that does HIGH-tier work (CLAUDE.md §4).

### 3.4 Watch a lane

- `bash scripts/home_server/box.sh sessions` lists each session, its task and
  its last line.
- `bash scripts/home_server/box.sh tail lane-x 10` prints its last 10 messages.
- The Metorite board is the source of truth: each lane posts on its task.
- The Remote Control link opens the lane in the Claude app. The app shows
  `metorite-home` only when it is signed in as the box's live account.
- ⚠️ `SendMessage` cannot reach a box lane. Only sessions on the PC are listed.
- ⚠️ `claude agents` can say `working` for a lane whose turn ended. Read the
  last message with `box.sh tail` before you decide.

### 3.5 Give a lane new orders, or wake it

A lane cannot read a message while it runs. Stop it, then resume it with a
wake note:

```bash
ssh metorite-home 'claude stop <first 8 characters of the session id>'
ssh metorite-home 'cd ~/Metorite && claude --bg --resume <full session id> \
  --remote-control lane-x -n lane-x --model sonnet --permission-mode auto "<wake note>"'
```

- **A resume forks the session.** The new session gets a new id. Take the
  next id from `claude agents --json --all`.
- **Stop the old session first.** Two copies of one lane do the same work
  twice. Two copies of lane-merge can both pass the migration-number check.
- **Pass `-n` and `--remote-control` again.** Without them the fork gets an
  automatic name, and the keeper wakes the old session.
- **Never stop a lane during `premerge.sh`.** The stop leaves its worktree in
  the middle of a merge.
- After an outage or a sign-in repair, start a **fresh** session (§3.3), not
  a resume. A resumed lane kept a dead MCP connection for 12 hours on
  2026-11-08.

### 3.6 Stop a lane

```bash
bash scripts/home_server/box.sh stop lane-x
ssh metorite-home 'pgrep -af wt-<slug>'   # a test run of the lane can outlive it
```

`claude stop` does not stop the session's child processes. Stop a test run
that is left by its process id, never by its test name.

### 3.7 The lane keeper

`metorite-lane-keeper.timer` runs `lane_keeper.py` every 10 minutes as `dev`.
The code and its header are the contract: `scripts/home_server/lane_keeper.py`.
Its fence is `tests/unit/test_lane_keeper.py`.

| File on the box | What it does |
|---|---|
| `~/lanes/keeper-lanes.txt` | The only lanes that may wake, one name per line. Empty file: nothing wakes. |
| `~/lanes/start/<lane>.txt` | The start note of a listed lane that has no session. With no file, the keeper starts nothing. |
| `~/lanes/keeper.log` | Each wake and each skip, with its reason. |
| `~/lanes/keeper-state.json` | The time of the last wake of each lane, the network backoff step, and the open stops. |
| `~/lanes/lane-stops.tsv` | One row for each stop of a fault cause. See "Stop causes" below. |
| `~/lanes/limit-state.json` | The open Claude limits of the listed lanes. See "Limit state" below. |

- To pause all waking, empty `keeper-lanes.txt`. Do not stop the timer.
- A session counts as a lane only when its name starts with a prefix of
  `KEEPER_LANE_PREFIXES` (default `lane-,gcp-`). A session with a live
  process beats a stopped session of the same name.
- **After an account change, a lane continues in a copy** (task 7141, owner
  2026-12-29). A session continues only under the account that started it. A resume
  opens on a dialog that nobody sees, and still exits 0. So the keeper reads the
  last `session-owner` row. It copies the session with `--fork-session` and
  `--allow-account-switch`, which are options of Claude Code. The copy keeps the
  name, the model and the history, and the live account owns it.
  - The history goes through the new account. The admins of its organization may
    be able to read it.
  - `~/lanes/copies/` names each copy. When `claude agents` lists the copy, the old
    transcript moves to `~/.claude/switched-sessions/`. To undo, move it back.
  - Each try counts before it runs, also when the copy, the stop or the resume
    fails. After 3 tries, the keeper makes no more copies of that session.
  - A copy that did not start goes to `~/.claude/switched-sessions/` too. The
    keeper ignores a session of that folder that has no process.
  - A limit of the account that left does not hold the lane.
  - When the copy fails, the lane starts fresh from its start note, or from
    `~/lanes/<lane>.txt`. A lane with no note stays down, and one NOTE goes to
    `merge-queue.log`.
  - A lane with `#` in `keeper-lanes.txt` stays paused. No copy is made.
- Each start and each resume of the keeper passes
  `--disallowedTools EnterWorktree`.
- The keeper never wakes `lane-chat` or `lane-bill`, because those lanes
  wait on the owner.
- ⚠️ **The timer runs an installed copy, not the checkout:**
  `~/.local/lib/metorite/lane_keeper.py`. After a merge that changes the
  keeper, copy it again:

  ```bash
  ssh metorite-home 'cd ~/Metorite && git fetch -q origin && \
    git show origin/main:scripts/home_server/lane_keeper.py > ~/.local/lib/metorite/lane_keeper.py'
  ```

- ⚠️ **A start from a queue row passes `--model` and `--permission-mode auto`**
  (LANE-LIFE-3, §3.11.6). A wake, and a start from a start note, still pass
  neither (task 2466, gap 7). Start such a lane yourself (§3.3). Use the
  keeper only to wake lanes that already run with those flags.

#### Stop causes (CIV-LIVE)

The keeper reads the end of the transcript of each lane and names why its last
turn ended (task 4060). The keeper log shows the cause on each wake and skip
line.

| Cause | What the keeper sees | What the keeper does |
|---|---|---|
| `network` | An API error record of a lost connection, a 5xx status or a short server throttle | Wakes it at the first keeper pass after 2, 5, 15, then 30 minutes. The timer runs every 10 minutes. A good turn sets the wait back to 2 minutes. |
| `credits` | An API error record: the credit balance is too low, or the account reached its API usage limits | No wake for 60 minutes after the last transcript write. |
| `usage` | An API error record of a usage limit | No wake until the reset time plus 2 minutes. With no reset time, it waits 60 minutes. |
| `signout` | A `/login` error of Claude, or a sign-in error of a Metorite tool in the last turn | No wake. One NOTE line goes to `~/lanes/merge-queue.log`, and it names the kind. For a Claude account, see §5.1: run `hub-add-accounts`, then start fresh lanes. For the Metorite MCP, see §5.2 and §5.3. |
| `memory` | No end record, and the session has no process | The normal rules |
| `normal` | Any other end | The normal rules |

- The network wait takes the place of the 10-minute age and the 30-minute cap.
- An account change wakes a `usage` lane and a `credits` lane. It never wakes
  a `signout` lane.
- `lane-orch` keeps its event wake (§3.10). It gets no wake on a sign-out,
  and no wake before the end of a `usage` or `credits` wait.
- If the keeper cannot read the tail of a lane, it logs the error and uses
  `normal` for that lane.
- `~/lanes/lane-stops.tsv` has one row for each stop of a fault cause:
  `<start>`, `<end or ->`, `<lane>` and `<cause>`, split by tabs. The times are
  ISO UTC. A row opens when the keeper first sees the stop. It closes when the
  lane runs again, or when the lane leaves the list. The keeper removes a
  closed row after 30 days.
- The weekly review (CIV-10) shows the hours by cause for each lane. To see
  the table now, run
  `python3 ~/.local/lib/metorite/lane_keeper.py --time-lost --days 7`.

#### Limit state (LIMIT-1a)

Each keeper pass writes `~/lanes/limit-state.json` (task 4702). An empty
`limits` list means no limit. Each item holds these fields:

- `kind`: `subscription` (a usage limit) or `api_credits`.
- `since` and `account_masked`: the values of the pass that opened the kind.
- `resets_at`: the latest known reset, or null.
- `lanes`: the listed lanes that hold the limit.

Only a later good answer of the model clears a lane. A wake with no answer
clears nothing. A lane that leaves `keeper-lanes.txt` leaves the file. The
file holds no raw address and no error text.

#### Limit waker

`limit-waker.timer` runs `limit_waker.py` every 10 minutes (task 7208). It
wakes each live session whose last answer is a usage limit, 2 minutes after the
reset. It also covers the sessions that `keeper-lanes.txt` does not list. It types
the note with `~/lanes/wake_box.sh`, which is on the box only.

- It reads the limit with `limit_of` of `lane_keeper.py`, so one parser exists.
  Keep both files in `~/.local/lib/metorite/`, from the same commit.
- `~/lanes/limit_waker.log` has one line for each wake. A reset that it cannot
  read gets one line and no wake.
- `~/lanes/limit_waker.allow` limits the lanes that wake while two boxes share
  one Claude account.
- To see what it would do, run
  `python3 ~/.local/lib/metorite/limit_waker.py --dry`.

Install it, or update it after a merge. ⚠️ This also replaces the installed
keeper. First make sure that the box does not run a keeper from an open pull
request: compare its SHA-256 with the file on `main`.

```bash
cd ~/Metorite && git fetch -q origin main
for f in lane_keeper.py limit_waker.py; do
  git show origin/main:scripts/home_server/$f > ~/.local/lib/metorite/$f
done
for u in limit-waker.service limit-waker.timer; do
  git show origin/main:scripts/home_server/$u > ~/.config/systemd/user/$u
done
systemctl --user daemon-reload && systemctl --user enable --now limit-waker.timer
```

### 3.8 The merge lane and its queue

One lane, `lane-merge`, waits for the GitHub checks of every pull request and
merges it. The other lanes keep building. Its role is in
`scripts/home_server/lanes/lane-merge.md`.

| File on the box | What it holds |
|---|---|
| `~/lanes/merge-bot-queue.tsv` | One line for each hand-over: pull request, task, worktree, lane, head SHA, tier, note. Tabs between the fields, under a `#` header line. Only `lane_handover.sh` writes it. A hand-over by PR number writes `-` as the worktree. |
| `~/lanes/merge-bot.log` | One line for each result: `DONE <pull request> <sha>`, `RESOLVED <pull request> <rules>`, `RENUMBERED <pull request> <old>-><new>[, ...]` or `BACK <pull request> <reason>`. Only the merge bot writes it. The bot also posts each BACK reason on the pull request as a comment. |
| `~/lanes/merge-queue.tsv`, `~/lanes/merge-queue.log` | History of the lane-merge session, with HOLD, RED and NOTE lines that people wrote. The merger lane reads `merge-queue.tsv`: it is the HIGH queue, with one `REQUEUE<TAB>pr<TAB>task<TAB>lane<TAB>note` line for each PR (`engineering_practice.md` §7b.5). |

A lane hands over a pull request only after three steps. The verifier passed,
the review of its risk tier passed, and the owner approved its preview when
it needed one.

**A hand-over from any machine** (CIV-28c, task 3229). A session on the PC has
no worktree on the box. It runs `bash scripts/hand_over.sh <PR> <task> <tier> "<note>"`.
Over `ssh metorite-home`, the wrapper goes to the bot's checkout
`~/lanes/merge-bot-src` and fetches `main`. Then it runs
`origin/main:scripts/home_server/lane_handover.sh --pr` from a temp file. So
an old copy in the bot's checkout never runs. On the box as `dev`, it runs
there with no ssh. A box lane can still give its own worktree to
`lane_handover.sh`.

The `--pr` mode checks out nothing. It reads the PR head and `origin/main` as
git objects, and the trial merge reads the attributes of the PR head
(`git --attr-source`, git 2.42 or newer). It first refuses what the bot would
send back:

- The bot timer `metorite-merge-bot.timer` is not active (exit 3).
- The tier is HIGH, or the diff touches a path of `HIGH_PATHS_RE` (exit 4).
- The head is in a fork, the base is not `main`, or the head branch matches
  `PROTECTED_HEAD_RE` (exit 4).

Exit 4 is final. The session merges the pull request with the full loop, and
never changes the diff to get past the tier floor. Exit 1 is a refusal that a
fix can pass: `VERIFY: PASS`, `Visual review:`, a conflict, or R1. Exit 3
means that the box cannot take it, or that the result is unknown.

It reads both lists from `merge_bot.sh` in the bot's checkout, the file that
the bot runs. So each list stays in one place. A list that does not parse in
full, or that `grep -E` rejects, stops the hand-over with exit 3. The tier
floor never passes in silence.

**The wait** (fix round 1 of PR 2294). Nothing on the box can write to
Metorite, so the session stays the actor. It runs
`bash scripts/hand_over.sh --wait <PR>`. Once a minute, the wait reads the
queue and the log, with no lock. The bot gives the nth hand-over of a pull
request the nth `DONE` or `BACK` line. It prints the line. Exit 0 is `DONE`,
exit 1 is `BACK`, and exit 3 means no line in `HAND_OVER_WAIT` minutes (120).

**The number of a hand-over** (fix round 2). Before it hands over, the
wrapper counts the hand-overs of the pull request in the queue. This
hand-over is that count plus 1. The wrapper writes the number to
`~/.cache/metorite-hand-over/pr-<PR>` on the machine that runs it. `--wait`
and `--status` read the result of that number, so an old `BACK` never reads as
the result of a new hand-over.

**After an unknown result**, run `bash scripts/hand_over.sh --status <PR>`.
It reads once, and gives one exit code for each state:

| Exit | State | Next step |
|---|---|---|
| 0 | `DONE` | The bot merged it. |
| 1 | `BACK` for this hand-over | Read the reason. |
| 5 | In the queue, with no result yet | Run `--wait`. |
| 6 | Not in the queue | Hand it over again, or merge it yourself. |
| 3 | The box cannot be read | Merge it yourself. |

**The bot's checkout** is `~/lanes/merge-bot-src`, a detached worktree of
`~/Metorite`. The unit `metorite-merge-bot.service` runs
`%h/lanes/merge-bot-src/scripts/home_server/merge_bot.sh` from it. The release
timer uses `~/Metorite`, so the bot never shares that checkout. The drop-in
`~/.config/systemd/user/metorite-merge-bot.service.d/override.conf` on the box
sets the same two paths, and it can stay.

**Move the bot's checkout forward** after a merge that changes the bot or its
lists. Do these steps on the box as `dev`:

```bash
systemctl --user stop metorite-merge-bot.timer
# Let a pass that runs now end. A pass can take up to 2 hours.
while systemctl --user is-active --quiet metorite-merge-bot.service; do sleep 10; done
cd ~/lanes/merge-bot-src && git fetch -q origin main \
  && git -c core.fileMode=false checkout -q --detach origin/main
systemctl --user start metorite-merge-bot.timer
```

Between the stop and the start, a hand-over stops with exit 3.

**The merge bot** (D218, task 3053). `scripts/home_server/merge_bot.sh` merges
the queued pull requests with no model and no Metorite credential. One pass
reads the queue, and handles each hand-over that has no result line yet. It
never merges a `HIGH` tier slice, and it needs a PR body line that starts with
`VERIFY: PASS`. It logs a BACK when the PR head moved after the hand-over. It
waits for the seven required checks of `main` (a missing or pending one means
not ready, and only the newest row of a check counts), and reruns a cancelled
job once.

It then runs the trial merge with
`origin/main` and `scripts/premerge.sh` on the pinned SHA, and runs
`gh pr merge --squash --match-head-commit <sha>`. A
branch behind `main` still merges when the trial merge is clean. It never
pushes, except the merge commit of a resolved conflict. It never passes `--admin` or `--auto`. `MERGE_BOT_DRY_RUN=1` prints
the actions and calls no write command.

Each BACK line, except `BACK <pull request> closed`, also goes on the pull
request as a comment (CIV-28c). The comment holds the reason and the
hand-over command. The comment drops each credential shape of
`acb_common/secret_shapes.py`. When that scrub fails, the comment holds no
reason. A failed comment changes no log line.
`MERGE_BOT_BACK_COMMENT=0` turns the comment off.

The bot takes only a PR of this repo with base `main`. A fork, another base,
or a head branch with a protected name (`main`, `master`, `release`,
`release/*`, `green/*`) goes BACK before any merge work.

**Conflicts** (CIV-34a, `ci_velocity.md` §8.9). When the trial merge
conflicts, the bot merges `main` into the PR branch. It tries the rules of
`scripts/merge_conflict_rules.py` on each conflicted file. It checks and tests
the merged tree, and commits the merge only when all pass. It reads the head
branch again, and pushes the merge commit only when the branch did not move.
It never uses force, and `rerere` stays off.

The log then gets `RESOLVED <pull request> <rules>`, and the next pass waits
for the new pr-check. The lane pulls its branch after a `RESOLVED` line.

**Migration numbers** (CIV-RN, `ci_velocity.md` §8.10). lane-merge runs
`~/lanes/merge-bot-src/scripts/home_server/merge_bot.sh --renumber <pull request> <sha>`
before premerge. A migration at or below main's highest gets the next number
of the ledger, and each later migration of the PR moves above it. The bot
pushes the move with no force, and the log gets
`RENUMBERED <pull request> <old>-><new>[, ...][ check by hand: <file>:<line>, ...]`.
The lane pulls its branch after a `RENUMBERED` line.

The log gets `BACK <pull request> conflict: ...` in these cases:

- A file fits no rule, or the conflict is in a HIGH, workflow or schema path.
- A check or a test fails on the merged tree.
- The tests need more time than the cap.
- The head branch moved during the resolution.

The bot runs ruff from `~/lanes/merge-bot-wt/.venv/bin`, or through
`uv run --no-sync`. The unit PATH has no ruff.

The units are
`scripts/home_server/systemd/metorite-merge-bot.service` and `.timer`, every
2 minutes, user `dev`. The owner installs them (see the header of the service
file). `lane-merge` reads the log and closes or returns each task. A hand-over
needs no box run since D218, because GitHub pr-check is the gate.

**The automatic revert** (CIV-31, task 3056). `scripts/home_server/auto_revert.py`
reads a red push batch of `main`, names the culprit, and reverts it through a
revert PR. The merge bot merges that PR. It ships dark: the unit sets
`AUTO_REVERT_MODE=dry` for one week first. `ci_velocity.md` §8.8 holds the
design.

| File on the box | What it holds |
|---|---|
| `~/lanes/auto-revert.log` | One line for each decision: `WOULD-REVERT` (dry), `REVERT`, `REVERTED`, `REOPENED`, `SKIP` or `PERSON`. Only the auto-revert pass writes it. |
| `~/lanes/auto-revert/run-<id>.md` | One report for each red batch run: the checks, the decision, and the PR, comment and task text. |

Read each new `PERSON` line. It names the doubt, the culprit and its task.
The revert PR goes to the merge bot with the task `0`, so no task closes when
it merges. Then the pass opens the culprit's task again (CIV-31c). It runs one
`claude -p` call with the Metorite sign-in of the box, and writes `REOPENED`.
When that call fails, the pass writes a `PERSON` line with `reopen=failed`.
Then `lane-merge` opens the task by hand (`lanes/lane-merge.md`).

The units are
`scripts/home_server/systemd/metorite-auto-revert.service` and `.timer`, every
5 minutes, user `dev`. They take the place of `metorite-bisect-poll`.

**The mode** (CIV-31d). The mode has one source: the line
`Environment=AUTO_REVERT_MODE=<mode>` of `metorite-auto-revert.service`, in
the unit file or in a drop-in. On the box, it is in the drop-in
`~/.config/systemd/user/metorite-auto-revert.service.d/override.conf`. The mode
has one reader, `scripts/home_server/auto_revert_mode.sh`. The pass, the merge
bot and `lane-merge` run it, and none of them reads the mode from its own env.
So the pass and the bot always see the same mode.

To set the mode, do these steps on the box as `dev`. Write `on`, `dry` or
`off` in place of `on` in the `sed` line.

```bash
cd ~/.config/systemd/user
sed -i 's/^Environment=AUTO_REVERT_MODE=.*/Environment=AUTO_REVERT_MODE=on/' \
  metorite-auto-revert.service metorite-auto-revert.service.d/*.conf
systemctl --user daemon-reload
bash ~/lanes/auto-revert-src/scripts/home_server/auto_revert_mode.sh   # prints: on
```

The `sed` line sets each mode line, so no drop-in keeps an old value. The
next pass of each unit reads the new mode, and no unit needs a restart. A pass
that runs now keeps the mode that it read at its start. An empty line, or a
word that is not `on`, `dry` or `off`, means `off`.

**Before `on`: one supervised reopen** (CIV-31d). Do this check once, before
the first `on`. It runs the reopen of mode `on` with the real sign-in of the
box, on a task that nobody needs. These must be true first:

1. The owner makes a long-lived Claude token with `claude setup-token`. The
   owner gives it to `claude` of the user `dev`, for the shell and for the
   unit. The token never goes in the repo or in a log. The Claude sign-in of
   the box can expire, and then each reopen fails with a `PERSON` line.
2. `claude mcp list` in `~/lanes/auto-revert-src` shows `metorite` as
   connected (§5.2).
3. A scratch task exists in Metorite, in a project with a status of the
   category `in_progress`. Put the task in a status of another category, so
   that the move shows.

Then run the check on the box as `dev`:

```bash
cd ~/lanes/auto-revert-src
python3 scripts/home_server/auto_revert.py reopen-check <the scratch task id>
```

The command prints a folder. Check each of these:

- The exit is 0, and the last line of the command says `REOPENED`.
- In Metorite, the scratch task has a status of the category `in_progress`.
- The task has one new comment that starts with
  `Auto-revert (CIV-31): the revert PR 0`.
- `calls.jsonl` in the folder has an `allow` line for each of the four calls,
  and no `deny` line.
- `stream.jsonl` in the folder has four tool calls, each on the scratch task.
- `check.log` holds the line of the check. `~/lanes/auto-revert.log` has no
  new line.

When one check fails, do not set `on`. Read the reason in `check.log`, repair
the cause, and run the check again. Then delete the folder.

### 3.9 End of a delegation

1. Each lane ends its task with one disposition (lane rule 12). That is Done,
   a question with `ask_on_task`, or `release_task` with a hand-off comment.
2. Stop the lane (§3.6).
3. Remove its merged worktrees on the box with
   `bash scripts/worktree.sh remove <slug>`. Before you remove one, push any
   commit that is on no remote.

### 3.10 The orchestrator lane and its watch (CIV-ORCH)

The orchestrator watch ran on the owner's PC, and it stopped when the PC shut
down. Now the box runs it (task 4058). Two parts do the work:

- `metorite-orch-watch.timer` runs `scripts/home_server/orch_watch.py` every
  5 minutes. One pass writes one line to `~/lanes/orch-events.log` for each
  new event. An event is an idle lane, a silent lane-merge, or a new queue
  line. A queue line is `BACK`, `HOLD` or `RED` in `~/lanes/merge-queue.log`,
  or `BACK` or `RED` in `~/lanes/merge-bot.log`. The header of the script
  holds the rules. It uses no model and reads no credential, so the memory
  floor of lane rule 11 does not apply.
- The lane keeper (§3.7) wakes `lane-orch` when the log has lines after the
  cursor `~/.local/state/metorite/orch_events.cursor`. It wakes it one time
  for each new batch. Only events wake lane-orch. The plain 30-minute wake
  leaves it out. Its role is `scripts/home_server/lanes/lane-orch.md`.

| File on the box | What it does |
|---|---|
| `~/lanes/orch-events.log` | One `EVENT` line for each new event. |
| `~/lanes/orch_resting.txt` | Lanes that rest on purpose. Each line starts with a lane name or a session id. The watch skips them. |
| `~/.local/state/metorite/orch_watch.json` | The conditions that the watch reported, so it does not repeat one. |
| `~/.local/state/metorite/orch_watch.pos` | The place in `merge-queue.log`. |
| `~/.local/state/metorite/orch_watch_bot.pos` | The place in `merge-bot.log`. |
| `~/.local/state/metorite/orch_events.cursor` | The count of event lines that lane-orch handled. |

The timer ships DISABLED. After the merge, the owner or lane-devx does these
steps on the box:

1. Run `bash scripts/home_server/orch_watch.sh install`. It fetches
   `origin/main` and takes each file from there with `git show`, never from
   the working tree. It copies `orch_watch.py`, `lane_keeper.py` and
   `secret_shapes.py` to `~/.local/lib/metorite`, and the units to
   `~/.config/systemd/user`. It enables nothing. `secret_shapes.py` is the one
   credential list (task 1272). The watch scrubs each detail with it.
2. Run `bash scripts/home_server/orch_watch.sh enable`. This is OWNER-GATE
   `deploy`.
3. Write the start note `~/lanes/start/lane-orch.txt` from `lane-orch.md` and
   `lane-rules.md` (§3.2).
4. Add `lane-orch` to `~/lanes/keeper-lanes.txt`.
5. Stop the PC loop `~/lanes/orch_watch.sh` on the PC, so that two watches do
   not run.

To stop the watch, run `bash scripts/home_server/orch_watch.sh disable`.

### 3.11 A lane's life: states, release, next task (LANE-LIFE, task 4589)

**Status: LANE-LIFE-1 to LANE-LIFE-4 are BUILT. LANE-LIFE-5 is BUILT (code).**
Its install on `aroh-dev-1` waits on open decision 8 and on the `deploy` gate.
LANE-LIFE-5 (task 4633) makes the files machine-neutral (§3.11.8). LANE-LIFE-4 (task 4632) adds the dead-lane recovery
of §3.11.7, the `dead` event of `orch_watch.py` and the `dead` step of
`lane-orch.md`. LANE-LIFE-3 (task 4631) adds `queue.sh add`, the take
of a row, the gated stop of a free session, and `--model` plus
`--permission-mode` in `_start`. The keeper acts only when `KEEPER_LIFE_MODE`
is `on`. `dry` logs each act, and `off` changes nothing.

LANE-LIFE-2 (task 4630) adds `lane_release.sh`, the
`metorite-lane` file of `worktree.sh new`, the `scratch_starter` label of
`dev_db.sh` and `recheck_lane_process` of `reaper.py`. The release acts
only when `KEEPER_LIFE_MODE` is `on`, and that flip is an `enforcement-flip`
(§3.11.9). An unset mode runs `dry`, and `off` refuses with exit 2.

The owner asked for this design on 2026-11-30. A lane that ends its work gives back its resources, so
other work can use them or start on the same lane. A lane that is stuck
or waits starts again, so its work merges. No lane stays stuck.

**Evidence (2026-11-30, about 20:45 UTC, on the box).**

- `free -m` showed 271 MB free and 4509 MB available. lane-fo-bk,
  lane-fo-mkt, lane-fo-rec and lane-orch were idle, and each held about
  0.5 GB.
- The keeper woke lane-fo-bk and lane-fo-mkt at 20:40 UTC with the reason
  `done`. Both lanes had written FREE, so each wake found no work.
- `claude agents --json` listed 37 sessions. 23 had the state `blocked`, and
  21 of them had no process. Nobody can tell a dead row from a waiting row.
- Each session has the cwd `/home/dev/Metorite`. So the cwd does not name the
  worktree of a lane.
- `git worktree list` in `~/Metorite` showed 336 worktrees.
- The scratch sets `-s1`, `-s4` and the default set ran for 2 days. They have
  no label, so nothing can say which lane started them.

#### 3.11.1 What it extends (no parallel system)

LANE-LIFE adds no new loop and no new MCP client. It joins pieces that exist.

| Piece | What it does today | What LANE-LIFE adds to it |
|---|---|---|
| `lane_keeper.py` (§3.7) | One pass every 10 minutes. `stop_cause` reads the tail of a transcript. `_wake` resumes a lane, and `_start` starts one from `~/lanes/start/<lane>.txt` | The classifier, the write of `state.tsv`, the take of a queue row, and the stop of a free session |
| `orch_watch.py` (§3.10) | Its idle rule: a `bash -c` child of an ended session means `waiting` | The classifier uses the same rule, from one shared function |
| `stop-disposition.mjs` | A `waiting` post on `ci`, or on `agent`, `review` or `deploy` with `until_minutes` 1 to 120, is a park (task 4515) | The classifier reads the same post, and its until time is the deadline |
| `idle_work.py` (IDLE-0, `engineering_practice.md` §7b.11) | Wrappers on `answer_watcher.py`, the one MCP client of the box (task 1731), with the box token: `metorite_open_runs`, `metorite_release`, `metorite_comment`. `Stopper.trees_block` maps a run to a worktree | `lane_release.sh` and the dead-lane recovery call these functions |
| `reaper.py` (CIV-14j, CIV-16) | The merged-worktree test, the stack test, `stop_process`, which checks the pid start time | `lane_release.sh` calls them for the paths of one lane only |
| `scripts/worktree.sh remove` | Refuses a worktree with uncommitted or untracked work (LD-6) | Each removal goes through it, never with `--force` |
| `dev_up.sh --down`, `dev_db.sh --down` | Remove a dev stack, or one scratch set | `lane_release.sh` calls them |
| `answer_watcher.py` (task 4062) | An answer on a run of a box lane goes to `orch-events.log`, and lane-orch resumes the lane | No change. It restarts a lane that LANE-LIFE stopped while it waited on a member. Task 4411: a run in `answer_unread` with no activity for 2 hours has no live session. The watcher then appends one `NOTE answer-watcher FOR metorite-78` line to `merge-queue.log`. It keeps the answer ids in `notified-answers.txt` in its state directory, so each answer gives one NOTE. It posts on no run. FORGE-W1 (task 5944): the timer ticks every 30 seconds. A run that a member queued (status `created`) starts at the next tick, with no quiet time. A run whose `box` names another machine than the `connection_name` of `whoami` is left alone. A press has 2 slots of its own above the cap of 2, and its units start with `answer-press-`. A failed tick backs off from 30 seconds to 5 minutes |

IDLE-0 rule 4 says that `idle_work.py` never stops a lane on
`keeper-lanes.txt`. LANE-LIFE is the keeper's own path for those lanes. So the
two never act on one session. IDLE-0 rule 2 (no act on a session with a
transcript record in the last hour) and rule 7 (`~/.claude/idle-keep.txt`)
bind LANE-LIFE too (§3.11.4).

#### 3.11.2 How a lane and its resources are found

| Resource | How it maps to a lane today | Gap, and the smallest fix |
|---|---|---|
| The lane | The session name `lane-<x>` (`-n` and `--remote-control`), a line of `keeper-lanes.txt`, and `agent_label` plus `host` on each claim (lane rule 1). `CLAUDE_JOB_DIR` only marks a background session. It does not name the lane | None |
| A worktree | Indirect. An open run of the lane names a task, and a branch that carries `mt-<8 hex>` names that task (`Stopper.trees_block`). `merge-bot-queue.tsv` has a worktree and a lane column | A worktree of a task that the lane released, or a branch with no `mt-` id, has no owner. **Fix:** `worktree.sh new` writes the lane name to `$(git rev-parse --git-path metorite-lane)`. That file is in the private git folder of the worktree, so `git status` stays clean. The name comes from `METORITE_LANE`, or from the session name of `CLAUDE_CODE_SESSION_ID`. On 2026-11-30 that variable in the env of lane-devx equalled the `sessionId` of its `claude agents --json` row, whose `name` is `lane-devx`. With no name, it writes no file |
| A dev stack | The containers `metorite-dev-<worktree>-pg` and `-redis` carry the label `metorite.dev_up=<worktree path>` (`dev_up.sh`) | None. The stack follows its worktree |
| A scratch set | `metorite-scratch-console-s<n>` and `-tenant-s<n>` (`dev_db.sh`). No label and no owner. `start_one` reuses a running set ("reusing"), so several worktrees can share one set | A label at the start names only the first user, so a label alone never proves ownership. **Fix:** §3.11.4 step 4 checks the live users of the set. `dev_db.sh` adds the label `metorite.scratch_starter=<git top level of the caller>` as a hint only. The default set (no suffix) has no slot number, so the release never removes it |
| A process | `reaper.py` reads the cwd and the parent chain of each process from `/proc` | None. A process is of the lane when its parent chain reaches the process of the lane's session. An orphan is of the lane when its cwd is in a worktree of the lane, and no live session of another lane works there |

#### 3.11.3 The four states and `~/lanes/state.tsv`

Each lane on `keeper-lanes.txt` is in exactly one state.

| State | What it means | The evidence that the keeper reads |
|---|---|---|
| `working` | A turn runs now | The session is `busy`. Or the tail has no end record and the process lives. Or a `bash -c` child runs, and the transcript changed in the last 30 minutes |
| `waiting` | The lane waits, with a deadline | The last `waiting` post of the turn, and its until time. A `ci` wait also reads `gh pr checks` of the lane's PR. A `member` wait reads the open `ask_on_task` of its run. A `usage`, `network` or `signout` stop of `stop_cause` is a wait too, and a `credits` stop reads as a `usage` wait |
| `free` | The turn ended, and the lane holds nothing | The last turn ended `normal`. The lane has no open run on this machine (`agent_label` and `agent_host`), no open question and no wait |
| `dead` | The lane cannot go on by itself | No process and no end record (`memory`). Or a wait past its deadline with no new transcript record. Or two wakes in a row that changed nothing |

The `waiting` state has an `on` value. A post gives one of `ci`, `review`,
`deploy`, `member` or `agent`, the list `RUN_WAITING_ON` of
`acb_auth/agent_oauth.py`. A wait on the owner is `on: member` with the
owner's email. The keeper adds `usage`, `network` and `signout` from
`stop_cause`, with no post. The proposed deadlines follow. Decision 2 of
§3.11.10 confirms them.

| `on` | Deadline | At the deadline |
|---|---|---|
| `ci` | 120 minutes after the post, as `HAND_OVER_WAIT` | Read `gh pr checks`. Green or red: wake the lane with the verdict. Pending: add 30 minutes, at most twice. Then `dead` |
| `agent`, `review`, `deploy` | The `until_minutes` of the post, plus 10 minutes | Wake the lane once. No change after that wake: `dead` |
| `member` | None. After 30 minutes, the keeper releases the lane and asks for the gated stop of §3.11.4. While the gate refuses on rule 2 only, the keeper asks again at each pass | The answer watcher routes the answer, and lane-orch starts the lane again |
| `usage` | The reset time plus 2 minutes (§3.7) | The keeper wakes it, as today |
| `network` | The backoff of §3.7 | The keeper wakes it, as today |
| `signout` | None. A person must sign in (§5.1 to §5.3) | No wake, no release and no stop, as today. The keeper writes the one sign-out NOTE of §3.7. A `signout` lane never becomes `dead`, so no recovery takes its tasks |

**`~/lanes/state.tsv`.** The first line is `# machine=<host> updated=<ISO UTC>`.
Then each lane has one line, with tabs between the fields:

`<lane>  <state>  <on or ->  <until ISO or ->  <since ISO>  <session id or ->  <tasks or ->  <PRs or ->  <evidence>`

- **Only the keeper writes it.** It writes a temp file and renames it, so a
  reader never sees half a file.
- `box.sh sessions`, `orch_watch.py`, lane-orch and the weekly review read it.
- Nobody reads the `blocked` state of `claude agents` as a lane state. The
  keeper reads `claude agents` only as raw input.
- A lane that changes state gets one line in `keeper.log`.

#### 3.11.4 The release: `lane_release.sh <lane>`

```bash
bash scripts/home_server/lane_release.sh <lane> [--dry-run]
```

A lane runs it when its list is empty, before its final message. The keeper
runs it for a lane that is `free`, or that waits on a member past 30
minutes, or that is `dead`. It holds the lock `~/lanes/release-<lane>.lock`,
so two runs for one lane never overlap. It does these steps in order:

1. Read `state.tsv`. Stop with exit 4 when the lane is `working`, or when a
   session of the lane is `busy`. Never release a lane during `premerge.sh`
   (§3.5).
   - **A self-release.** A lane can release itself. When
     `CLAUDE_CODE_SESSION_ID` equals the id of a session of the lane, that
     one session does not cause exit 4. Each other busy session does.
   - In a self-release, the script stops no process in the chain of the
     caller, and it releases no run. It keeps the worktree that holds the cwd
     of the caller. IDLE-0 rule 2 does not bind the caller's own session.
   - An id that names no session of the lane gives no exemption.
2. List the worktrees of the lane (§3.11.2). Check each one against the
   refusals below. A refused worktree stays, with all its resources.
   Steps 3 to 5 apply only to a worktree that step 6 also removes. That
   worktree is merged at its HEAD and has no open PR. So a preview stack stays while a lane waits.
3. Stop the dev stack: `bash scripts/dev_up.sh --down` in the worktree.
   `stop_one` of `dev_up.sh` signals a pid or a port listener only when its
   cwd is in that worktree. Else it writes "not ours, left". A refused stack
   keeps its worktree.
4. Remove a slot set only when it has no user. The command is
   `METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --down`.
   - A live process with `METORITE_SCRATCH_SLOT=<n>` or a port of the set in
     its env (`reaper.read_environ`) is a user.
   - A client in `pg_stat_activity` of either container is a user.
   - Only a set whose `scratch_starter` label is a worktree of this lane can
     go. The default set never goes.
   - Each start of a slot set touches `~/.cache/metorite/scratch-s<n>.lease`
     (`METORITE_SCRATCH_LEASE_DIR`). A set with a lease younger than 60
     minutes stays.
   - When a worktree needs the set again, it runs `dev_db.sh`, and the set
     comes back.
5. Stop the left processes of the lane with `reaper.stop_process`. It
   signals one pid only while the pid has the same start time
   (`proc_start`): SIGTERM, then SIGKILL after 10 seconds. `recheck_process`
   of `reaper.py` lists only wait loops and `pytest` runs. So it cannot
   recheck a lane process, and LANE-LIFE-2 adds `recheck_lane_process`.
   Just before each signal, that function reads `/proc` again. The parent
   chain must still reach the session of the lane. Or the cwd must still be
   in a worktree of the lane. Else the process stays.
6. Remove each merged worktree with `bash scripts/worktree.sh remove <slug>`.
   The merged test is the test of `reaper.py`. A clean worktree with an open
   PR stays, because CI or a review still needs it.
7. Release each open run of the lane on this machine, with
   `idle_work.metorite_release`. The handoff names what is done, what is left
   and the next step, and `handoff.to` is `{"lane": "<lane>"}`. A live
   session does its own release (lane rule 12). So the script does this step
   only when the session has no process. A `dead` lane with a process gets the
   gated stop first (§3.11.7).
8. Write one line to `~/lanes/release.log`:
   `<UTC>  <lane>  FREED  <worktrees>  <stacks>  <sets>  <pids>  <runs>  <refused, with reasons>`.
   Only `lane_release.sh` writes that file. The keeper reads it, and writes
   `free` to `state.tsv`.

| Exit | Meaning |
|---|---|
| 0 | The script freed all items |
| 1 | Some items stay, and the log names each one with its reason |
| 2 | A usage error, or `KEEPER_LIFE_MODE` is `off` |
| 3 | The script cannot read `state.tsv`, `claude agents`, `/proc` or `git worktree list`. It changed nothing |
| 4 | The lane is `working`, or a session of the lane is `busy`. Or `premerge.sh` runs in a worktree of the lane. Or another release holds the lock for 60 seconds (mode `on` only). It changed nothing |

**The refusals.** Each one is a hard rule, and each one has a test.

- A worktree with uncommitted or untracked work, or with commits that no
  remote holds. `worktree.sh remove` refuses the first one too.
- A worktree whose `metorite-lane` file names another lane, or a worktree
  that no file and no run maps to this lane.
- A worktree that an open run of another lane maps to, or that holds the cwd
  of a live session of another lane. The file does not follow a hand-over.
  When the script cannot read the runs, each worktree stays.
- A worktree of a person: a branch that matches `PERSON_HEAD_RE` of
  `idle_work.py` (`ishaan-`, `auto-revert/`), or a PR by `ishaanpilar`.
- A worktree with a file change in the last hour (IDLE-0 rule 2).
- A worktree that has a hand-over in `merge-bot-queue.tsv` with no result
  line. The merge bot runs `premerge.sh` in it (lane rule 14).
- A process that the lane did not start. **Never stop another lane's
  processes** (lane rule 11). Never stop a process of another user.
- A container with no `metorite.dev_up` label of a worktree of the lane.
- A scratch set with a user, a set started by another lane, and the default
  set.

**The gated stop of a session.** Every stop in LANE-LIFE goes through one
function of the keeper. It stops a `free` lane, a lane that waits on a
member, and a `dead` lane. It runs `claude stop <short id>` only when each
check passes. Else it stops nothing, and `keeper.log` names the reason.

- The session name and its id are not in `~/.claude/idle-keep.txt` (IDLE-0
  rule 7).
- The transcript has no record from the last hour (IDLE-0 rule 2). Decision 1
  asks whether a keeper lane may stop sooner.
- The lane is not `lane-orch` (`ORCH_LANE`), and its name does not start with
  `lane-merge`.
- The session is not `busy`, and it is not `working` in a fresh read of
  `claude agents`, by its session id.
- No other session on the machine has the same name, as in
  `idle_work.Stopper.stop`.

#### 3.11.5 The queue: `~/lanes/queue.tsv`

One queue for each machine. The orchestrator fills it, and a free lane takes
the next row with no message from a person.

`<row id>  <task>  <tier>  <model>  <lane or *>  <dispatched_by run id or ->  <added ISO>  <brief>`

- The brief is one line. A long brief goes to `~/lanes/briefs/<row id>.txt`,
  and the column holds that path.
- **One writer for each file.** One writer function writes `queue.tsv`:
  `lane_keeper.append_queue_row`, under `queue.lock`. `queue.sh add` calls
  it, and the dead-lane recovery of §3.11.7 calls it.
  lane-orch and metorite-78 call it, on the box or over `ssh`. Nobody edits
  the file by hand. The command is
  `bash scripts/home_server/queue.sh add --task <n> --tier <tier> --model <model> [--lane <lane>] [--dispatched-by <run id>] --brief <text>`.
  `--brief -` reads the brief from stdin. It prints the row id. Exit 2 is a
  bad input, and exit 3 is a lock that did not come in 240 seconds. Both
  write nothing.
- Before the start, the keeper appends `<row id>  <lane>  starting  <ISO>` to
  `queue-taken.tsv`. After the start, it appends a line with the session id,
  `-` or `failed`. A row with a taken line never starts again. A person adds
  a failed row again with `queue.sh add`.
- The take needs fewer live lanes than `KEEPER_LANE_CAP` (default 6,
  decision 5).
- **The take.** Only the keeper takes a row. It holds `flock ~/lanes/queue.lock`,
  reads the oldest open row that fits the lane, and appends
  `<row id>  <lane>  <session id>  <ISO>` to `~/lanes/queue-taken.tsv`. A
  row is open while no taken line names its id. Only the keeper writes
  `queue-taken.tsv`.
- A row fits a lane when its lane column is the lane or `*`. The lane must be
  on `keeper-lanes.txt`, and not in `KEEPER_SKIP_LANES` or
  `orch_resting.txt`.
- No row fits `lane-orch` (`ORCH_LANE`, which `plan_fresh` also leaves out)
  or a lane whose name starts with `lane-merge`. A `*` row never starts a
  build in the orchestrator or in a merger.
- The keeper takes a row only when `MemAvailable` is at least 5000 MB (lane
  rule 11). It takes at most one row in a pass.

#### 3.11.6 Stop an idle session, and start one from a row

- **The runs must be read first.** The keeper acts only on a free lane whose
  open runs it read, and found empty. No runs reader exists yet, so the
  release, the stop and the take wait for a later slice. Until then, such a
  lane keeps its plain wake, and the log gets one line for each change of state.
- The acts run after the wakes. One release runs in a pass, for at most 300
  seconds. The start note marks the brief as data, not instructions.
- **An empty queue.** A lane is `free`, and no open row fits it. The keeper
  runs `lane_release.sh <lane>`. On exit 0 it asks for the gated stop of
  §3.11.4, and the memory of the session goes back to the box. `lane-orch`
  and a `lane-merge` lane never get this stop. The lane stays on
  `keeper-lanes.txt` with the state `free` and no session.
- **A free lane gets no plain wake.** Today the keeper wakes a `done` lane
  every 30 minutes, and the lane finds no work. LANE-LIFE ends that wake.
- **A new row.** The keeper takes the row for a free lane, and writes a
  start note from it. The first line is `Dispatched by run <id>` (§3.2). Then
  come the lane, the task, the tier and the brief. Last comes `lane-rules.md`
  from `origin/main`. It starts a **fresh** session through `_start`, never a
  resume (§3.5).
- **The start passes `--model` and `--permission-mode auto`.** Today `_start`
  passes neither (task 2466, gap 7, §3.7). LANE-LIFE-3 adds both, and the
  model comes from the row.
- The start note `~/lanes/start/<lane>.txt` keeps its job: it starts a listed
  lane with no queue row (§3.7 point 8).

#### 3.11.7 A dead lane

When a lane becomes `dead`, the keeper does these steps once:

1. When a session of the lane still has a process, ask for the gated stop of
   §3.11.4. When the gate refuses the stop, stop here. Write the NOTE of step 4
   with the reason, and keep the tasks out of the queue. Its runs stay held,
   so no other lane takes the task and gets a 409. Rule 2 refuses a stop
   within one hour of the last record. When only rule 2 refuses, the keeper
   asks again at each pass. Recovery goes on when the hour ends.
2. Run `lane_release.sh <lane>`. Step 7 releases each held run with a
   handoff. The handoff says why the lane is dead and where its work is.
3. Check each open PR of the lane. A PR with a hand-over and no result in
   `merge-bot-queue.tsv` stays, because the bot owns it. For each other PR,
   comment its link on its task with `idle_work.metorite_comment`.
4. Write one NOTE line to `~/lanes/merge-queue.log` for metorite-78. It names
   the lane, its tasks, its PRs and the cause. The keeper writes the sign-out
   NOTE there today (§3.7).
5. The keeper adds one `*` queue row for each released task, with the tier
   `HIGH`, through `lane_keeper.append_queue_row` (LANE-LIFE-4, task 4632).
   `orch_watch.py` reads the `dead` line in `state.tsv` and writes one `dead`
   EVENT. The keeper wakes lane-orch. When the keeper gave a task no row,
   lane-orch adds it with `queue.sh add`. It does this only after the NOTE of
   step 4 names the release of its run.

**How it is built (LANE-LIFE-4).** The keeper acts only in mode `on`. `dry`
logs the recovery once, and `off` changes nothing. The keeper saves
`recovery: started` to `keeper-state.json` before the first write. A pass that
the unit kills leaves `started`. The next pass marks it `unfinished`, writes
one NOTE and repeats nothing.

The keeper reads and writes Metorite through
`scripts/home_server/lane_mcp.py`. It runs that file from `~/Metorite` as a
child process with a timeout, as it runs `lane_release.sh`. The file calls the
box-token wrappers of `idle_work.py`. The installed keeper has no copy of
`idle_work.py`, and a copy could not load `secret_shapes.py`. Fence:
`tests/unit/test_lane_dead.py`.

The guards of the recovery (LANE-LIFE-4):

- A fork can hold the run of the lane. So the recovery waits while any live
  session carries the lane, by its name or by its transcript header.
- A dead spell gets two plain wakes at most. The keeper counts each try,
  also a try that exits 0, by the lane and the `since` of the spell. A new
  spell starts at 0. The count goes when the lane is no longer dead.
- A dead lane with no process gets its recovery at a pass after the second
  try. When the keeper did not wake the lane, the recovery runs when the
  spell is 45 minutes old. Then the keeper writes one NOTE with the name of
  the lane.
- The keeper saves each release at once. When the keeper or `lane_release.sh`
  step 7 releases a run, the keeper adds the row of its task once.
- Each row needs time left in the pass. A row that waits goes in the next pass.
- In mode `on`, `orch_watch.py` writes no `idle` event for a dead lane. It
  writes a `dead` event at the start of the spell, and a second one after the
  NOTE of the keeper. In mode `off` or `dry`, it writes no `dead` event.

Only the rule-2 retry of step 1 repeats while the lane stays `dead`. Each other refusal waits for a person. A new session clears it.

#### 3.11.8 Every machine

Each machine runs the same scripts from `origin/main`, and has its own
`~/lanes` folder, its own `state.tsv` and its own `queue.tsv`.

The files are machine-neutral (LANE-LIFE-5, task 4633). No lane-life script holds
a `/home/dev` path or the user `dev`. Paths come from `$HOME`, the git top level,
`METORITE_REPO` and the existing `METORITE_WT_ROOT`. The default checkout stays
`~/Metorite`. A machine with no `/proc` skips four steps of
`lane_release.sh`: the process step, the sets step, the worktree removal and the
runs release. Only `/proc` shows a live user of a set, a `premerge.sh` in a
worktree, or a live session. The run says "skipped: no /proc on this machine"
for each step, in its output and in the `release.log` line. It does the stack
step only. That step fails safe, because `dev_up.sh` refuses a pid that it cannot
prove is ours. A machine where
`/proc` exists and cannot be read still exits 3. The `aroh-dev-1` user is open
decision 8: the owner names it. Run `getent passwd` there first.

| Machine | User | What runs |
|---|---|---|
| `metorite-home` | `dev` | The keeper timer, the classifier, the release, the queue take and the stop |
| `aroh-dev-1` | To check at build time (LANE-LIFE-5). Task 4578 says `vj`, and `docs/gcp_aroh.md` says `dev` and `acb` | The same, after the install of §5.2 of `docs/dev_capacity.md` |
| The PC (Windows) | the owner | Light work only. No keeper timer, no queue take and no session stop. `lane_release.sh` runs by hand. It skips the `/proc` step and says so |

#### 3.11.9 What stays owner-gated

- To install or enable a unit or a timer on a box, or to change the keeper
  env file `~/.config/metorite-lane-keeper.env`: gate `deploy`.
- To move `KEEPER_LIFE_MODE` from `off` to `dry`, or from `dry` to `on`: gate
  `enforcement-flip`. The mode starts `off`, then runs `dry` for one day.
  In `dry`, the keeper writes `state.tsv` and logs each act that it would do.
- To change `plan-guard.mjs`, `plan-guard.test.mjs` or `.claude/settings.json`:
  gate `guard-write`.
- To stop a session on the PC: a dated "yes" from the owner (the S4 row of
  `engineering_practice.md` §7b.11.2). IDLE-0 rule 7 (`idle-keep.txt`) binds
  on every machine, with no grant.

#### 3.11.10 Slices and open decisions

| Slice | What | Tier | Gate | Done when | Fence (R7) | Needs |
|---|---|---|---|---|---|---|
| LANE-LIFE-0 (task 4589) | This design. Design only, no code | LOW (a docs PR) | metorite-78 approves the PR | This section merges | `ste-lint.mjs` | None |
| LANE-LIFE-1 (task 4629) | `state.tsv` and the classifier in `lane_keeper.py`, mode `dry`. `orch_watch.py` uses the same idle function | STANDARD | `deploy` for the copy of the keeper, then `enforcement-flip` for `dry` | For one day, `state.tsv` agrees with `box.sh tail` for each lane | `tests/unit/test_lane_keeper.py`: the classifier on five fixture transcripts (working, waiting-CI, waiting-member, free, dead), and a `signout` tail | -0 |
| LANE-LIFE-2 (task 4630) | `lane_release.sh`, the `metorite-lane` file of `worktree.sh new`, the `scratch_starter` label of `dev_db.sh`, and `recheck_lane_process` in `reaper.py` | HIGH | `enforcement-flip` for mode `on` | A free lane on the box loses its stack, its sets and its merged worktrees in one run | `tests/unit/test_lane_release.py`: it refuses a worktree with uncommitted work, and the worktree stays byte-equal. It refuses another lane's worktree and process, a set with a user, the default set, and a session in `idle-keep.txt` | -1 |
| LANE-LIFE-3 (task 4631) | `queue.sh add`, the take, the stop of a free session, and `--model` plus `--permission-mode` in `_start` | HIGH | `deploy`, then `enforcement-flip` | Within 10 minutes, the keeper frees a lane with an empty queue. It stops the session after one hour (IDLE-0 rule 2, decision 1). A lane given a row starts it with no orchestrator message | `test_lane_keeper.py`: a row starts one session with the model of the row. Two passes start one. An empty queue gives one release and one `claude stop`. A `*` row never starts `lane-orch` or a `lane-merge` lane | -1, -2 |
| LANE-LIFE-4 (task 4632) | The dead-lane recovery, the `dead` event, the re-queue step in `lane-orch.md` | HIGH | `enforcement-flip` | A killed lane's task returns to the queue with a comment | A test with a fake MCP: one release with a handoff, one comment, one NOTE, one event. The pass after it writes nothing | -1, -2, -3 |
| LANE-LIFE-5 (task 4633) | `aroh-dev-1` and the PC. First run `getent passwd` on `aroh-dev-1` to find the lane user | STANDARD | `deploy` on `aroh-dev-1` | The same files run on `aroh-dev-1` as the user that `getent` shows. The PC run skips the `/proc` step and says so | `test_lane_release.py`: with no `/proc`, the process step reports skipped | -1 to -4 |

Each build slice gets a task in Backlog under the epic, and its number goes
in its row. The open decisions are for the owner and metorite-78:

1. **May the keeper run `claude stop` on an idle keeper lane, and how soon?**
   IDLE-0 rule 4 bars `idle_work.py` from it. This design gives that act to
   the keeper. IDLE-0 rule 2 bars a stop within one hour of the last
   transcript record. So the resources go back within 10 minutes. The
   session stops after one hour, unless the owner lifts rule 2 for keeper
   lanes.
2. **The deadlines** of §3.11.3: 120 minutes for CI, `until_minutes` plus 10
   for an agent wait, two empty wakes to `dead`.
3. **Stop a lane that waits on a member?** It frees about 0.5 GB. The answer
   watcher starts it again when the owner answers.
4. **The PC's role.** The proposal is light work and no keeper. The other
   choice is a keeper in Task Scheduler.
5. **A cap of live lanes on each machine** for the take, beside the memory
   floor of 5000 MB.
6. **Who calls `queue.sh add`** on each machine: lane-orch, metorite-78 or
   both. One writer function, `append_queue_row`, stays the only writer of
   the file. `queue.sh add` and the dead-lane recovery of the keeper call it.
7. **The queue of `aroh-dev-1`:** its own queue (the proposal), or rows from
   the box queue.

---

## 4. Remote Control and the web UI

| Unit (user `dev`) | What it runs |
|---|---|
| `metorite-rc.service` | `claude remote-control --name metorite-home --spawn worktree`, through the wrapper `~/.local/bin/metorite-rc`. It lets the owner open a box session from the Claude app. |
| `claude-hub.service` | The Hub on `127.0.0.1:4777`: the web UI and the accounts (§5) in one service. Tailscale Serve publishes it on the tailnet. It replaced `cloudcli` and `claude-account-switcher` on 2026-12-29 (task 7141). Both old units are disabled. |

A session that the owner opens through Remote Control runs as `dev` in
`~/Metorite`. It does not end by itself. Archive it in the Claude app when it
is done.

---

## 5. Claude accounts and the Metorite sign-in

### 5.1 Accounts

The Hub holds several Claude accounts and makes one of them live for every
session on the box. Its code is in the separate `claude-hub` repository.

```bash
export BOX_HUB=https://<the box's tailnet name>     # the Hub address, not in this repo
export BOX_SWITCH_SKIP=<the account that this PC's sessions use>
bash scripts/home_server/box.sh accounts           # each account, its session and weekly use
bash scripts/home_server/box.sh switch auto        # switch only when the live one is near a limit
```

- `box.sh` signs in to the Hub with the secret in
  `~/.metorite/secrets/switcher-login.txt` on the PC. Never print that file.
- Put the PC's own account in `BOX_SWITCH_SKIP`. Two machines on one account
  share its limits.
- ⚠️ **A switch ends the turn of every busy lane.** Wake each lane again after
  each switch (§3.5).
- Remote Control is registered under the live account.
- `~/.local/bin/hub-add-accounts` on the box signs a new account in.

### 5.2 The Metorite MCP sign-in on the box

When `claude mcp list` shows `metorite` as "Needs authentication":

1. The owner runs this in PowerShell on the PC:
   `ssh -t metorite-home "cd ~/Metorite && claude mcp login metorite --no-browser"`.
2. The owner opens the link and approves it.
3. The owner sends the address `http://localhost:<port>/callback?...` that the
   browser shows.
4. Deliver it on the box at once, while the listener lives:
   `ssh metorite-home 'curl -s "<that address>"'`.
5. Check with `claude mcp list`. Then start fresh lanes (§3.3), not resumes.

The login needs a terminal. A login with no terminal opens no listener. A
callback address that waits too long expires.

The per-box token of task 1819 (MCP-G17) replaces this procedure when it
ships. `docs/box_connect.md` holds the box-token steps. A lane does not load
`~/.config/metorite/box.env`. The user entry gets its header from the helper
`~/.local/bin/mcp-box-headers`, or the old name `metorite-box-headers`, so
`box.sh start` needs no change. The
OWNER STEP about the project entry of `.mcp.json` (`docs/box_connect.md` §4)
still applies.

With a box token, the sign-in ends only through an org switch:
`scripts/metorite_switch_org.sh` (`docs/box_connect.md` §7).

### 5.2a Declare the machine (task 4594)

Each user that runs lanes on the box holds `~/.config/metorite/machine.env`.
On metorite-home, as `dev`:

    METORITE_HOST=metorite-home
    METORITE_HOST_KIND=server

On aroh-dev-1, as `vj` and as `dev`, the name is `aroh-dev-1` and the kind is
`server`. The SessionStart hook `.claude/hooks/machine-notice.mjs` reads the
file, and each session then sends that `host` on each claim. Without the file,
the session sends the hostname or nothing, and the Agents map shows "Machine
not named". `docs/dev_capacity.md` §5.1 step 7 holds the rule. A box token
(`docs/box_connect.md`) names its machine by itself.

### 5.3 The sign-in alarm

A timer checks the sign-in of §5.2 every 10 minutes on a dev machine. When
`metorite` shows "Needs authentication" or is missing, it writes one NOTE
line to `~/lanes/merge-queue.log`. A repeat sends nothing. A "back" NOTE
marks the recovery. A failed check (timeout, odd text) changes nothing.

⚠️ The check must never refresh the shared OAuth token. A refresh by the
alarm can make a lane present a spent refresh token, and then the server
signs out every lane. So the alarm reads `expiresAt` of the `metorite`
entry in `~/.claude/.credentials.json` first. It runs the check only when
the access token has 10 minutes or more left, or when no OAuth entry
exists (a box token). An expired token does not page, because it can mean
that nobody called. So with OAuth, the alarm cannot see a dead refresh
token that no lane retries. The box token of task 1819 has no refresh
token, and the alarm then checks on each run.

- Install: `bash scripts/home_server/mcp_signin_alarm.sh install`. This
  enables nothing. Enable with `... enable` (OWNER-GATE `deploy`).
- Settings: `~/.config/metorite/alarm.env`. `METORITE_ALARM_CHANNEL` is
  `note` (default) or `gh`. The `gh` channel opens one issue, and it closes
  the issue on recovery. It needs `METORITE_ALARM_GH_USER`, the login to
  mention. Without it, nothing is sent. `METORITE_ALARM_GH_REPO` sets the
  repository (default `Hathi-Labs/Metorite`). A new issue also notifies the
  watchers of the repository. `METORITE_ALARM_HOST` names the box.
- Logs: `journalctl --user -u metorite-signin-alarm.service`. State is in
  `~/.local/state/metorite/signin_alarm.json`.
- `aroh-dev-1` and the PC's WSL install it the same way. When the checkout
  is not `~/Metorite`, set `METORITE_REPO=<path>` in `alarm.env`.

---

## 6. CI and CD on the box

### 6.1 `ci_local`: the full pr-check, on the box

```bash
bash scripts/ci_local.sh          # the commit at HEAD. Commit first.
bash scripts/ci_local.sh --home   # only the home box
bash scripts/ci_local.sh --full   # every test, as pr-check does on a merge
```

The home box is the default lane, and this PC's `metorite-ci` distro is the
second lane. The script's header and `engineering_practice.md` §7a own the
details. On 2026-11-06 a full suite peaked at about 10.7 GB of memory and
took about 41 minutes (task 1907). So run one full suite at a time on the box.

GitHub `pr-check` is the gate (D218), so `ci_local` is optional. Before each
push, run the tests that the diff can affect:
`timeout 2400 uv run python scripts/affected_tests.py --run`.

### 6.2 Merge and release

- `bash scripts/premerge.sh` runs the collision fences right before
  `gh pr merge` (CLAUDE.md §3 rule 7). Merge with `--squash`. Never pass
  `--admin` or `--auto`.
- `metorite-nightly-release.timer` starts each release. It runs
  `nightly_release.sh` at 05:30, 13:30 and 21:30 UTC, and the script
  dispatches `deploy.yml` on `main` (D178, D194).
- `metorite-release-backup.timer` is the backup, for a second machine that is
  always on (task 5669). It fires 10 and 25 minutes after each slot. It starts a
  run when the slot has no run, or when GitHub gives no list of runs. Install it
  there with
  `bash scripts/home_server/nightly_release.sh install-backup`. The user needs a
  signed-in `gh`. Logs: `journalctl --user -u metorite-release-backup.service`.
- ⚠️ Each timer runs the installed copy of its own machine,
  `~/.local/lib/metorite/nightly_release.sh`. Copy it again after a merge
  that changes it, as for the keeper (§3.7).
- Verify each release by evidence: the backup line, the migration ledger, the
  deployed SHA and the smoke job (CLAUDE.md §3 rule 8).

### 6.3 GitHub Actions runners on the box

The runners run as user `ghrunner` with the label `metorite-box` only (task
2304, CIV-23). Eight are registered. `metorite-box-1` to `metorite-box-4` are
online, and `metorite-box-5` to `metorite-box-8` are offline. Read them with
`gh api repos/Hathi-Labs/Metorite/actions/runners --jq '.runners[] | "\(.name) \(.status)"'`.

The `runs-on` line of each pr-check job says where it runs. Eight jobs can go
to the box: `changes`, `lint`, `unit-tests`, `migrations`, `frontend`,
`frontend-operator`, `caddy` and `secret-scan`. The unit shards (`test`),
`backup-restore` and `e2e` always run on GitHub-hosted runners. A job goes
to the box only when both of these are true:

- The repository variable `USE_BOX_RUNNERS` is `1`.
- The run is not a pull request from a fork. A push run counts as ours.

**They are off now.** `USE_BOX_RUNNERS` has been `0` since 2026-11-09 02:22
UTC, because the box ran the jobs 2 to 3 times slower than GitHub-hosted
runners. Turn them on only when GitHub's own queue backs up
(`gh run list --status queued`):

```bash
gh variable set USE_BOX_RUNNERS --body 1   # on
gh variable set USE_BOX_RUNNERS --body 0   # off: the kill switch
```

The variable changes only where jobs go. The online runners keep running in
both states.

### 6.4 Postgres for tests

Put the data directory of a test database on tmpfs:
`--tmpfs /var/lib/postgresql/data`. A benchmark on 2026-11-08 (task 2304)
measured about 2.5 ms for each commit on the WSL disk. R8 suites on the box
then ran 10 to 50 times slower than on GitHub.

### 6.5 The maintenance timers

`scripts/home_server/maint.py` runs the clean-up jobs of this machine (task
7194). The header of that file is the contract, and its fence is
`tests/unit/test_maint.py`. `engineering_practice.md` §7b.12 holds the rules.

| Timer | When | What it does |
|---|---|---|
| `metorite-maint-reaper.timer` | Each 30 minutes | `reaper.py`: stops a left test stack, a left wait loop and a left `pytest`. It removes no worktree. |
| `metorite-maint-sweep.timer` | 08:00 UTC each day | `sweep.py --mine`: removes merged worktrees and branches. Never in a merge freeze. |
| `metorite-maint-leftovers.timer` | 09:30 UTC each day | `leftovers.py`: clears the records of ended sessions with `claude rm`, and the left Docker volumes of tests. |
| `metorite-maint-stalled.timer` | 10:30 UTC each day | `stalled.py`: reports the work that stopped on this machine. It deletes nothing. |

- Each run fetches `main` and runs the code of that commit. It never runs a
  file of `~/Metorite`, so an old checkout does no harm.
- The output of the last run is `~/.local/state/metorite/maint/<job>.log`.
- Each run adds one line to `runs.tsv` in the same folder. To read the last
  line of each job, run `python3 ~/.local/lib/metorite/maint.py status`.
- `stalled.py` adds one comment a day at most to task 7194, and only when the
  rows changed. It needs the box token (§5.2). A job that did not run is a
  row of the report. The full list is `stalled.log`.
- `leftovers.py` removes a Docker volume with no label only on a machine where
  one person uses Docker. To say so, write `MAINT_DOCKER_ALONE=1` in
  `~/.config/metorite/maint.env`. ⚠️ **Never write it on `aroh-dev-1`:** two
  people share its Docker (task 7145). With no such line, only a volume with
  the label `metorite.user=<you>` goes.
- A dry run from the shell does not read `maint.env`. Give the value in the
  command, as the install steps show.
- To keep a worktree at every run, lock it: `git worktree lock <path>`.

Install the timers. The first run of a job on a machine is a dry run, and
`enable` refuses without it:

```bash
cd ~/Metorite && git fetch -q origin main
mkdir -p ~/.local/lib/metorite
systemctl --user disable --now metorite-reaper.timer    # only if this older unit is there
git show origin/main:scripts/home_server/maint.py > ~/.local/lib/metorite/maint.py
python3 ~/.local/lib/metorite/maint.py install          # maint.py and the units. Starts nothing
python3 ~/.local/lib/metorite/maint.py run reaper --dry # read the list
python3 ~/.local/lib/metorite/maint.py enable reaper
python3 ~/.local/lib/metorite/maint.py run sweep --dry  # read the list. It can take 20 minutes
python3 ~/.local/lib/metorite/maint.py enable sweep
MAINT_DOCKER_ALONE=1 python3 ~/.local/lib/metorite/maint.py run leftovers --dry  # aroh-dev-1: without the value
python3 ~/.local/lib/metorite/maint.py enable leftovers
python3 ~/.local/lib/metorite/maint.py run stalled --dry
python3 ~/.local/lib/metorite/maint.py enable stalled
```

To stop a timer, run `python3 ~/.local/lib/metorite/maint.py disable <job>`.
Run `install` again only when a merge changes the units or the first step of
`maint.py`. A change of a job needs no install.

**A Windows PC** gets the sweep and the stalled report, as daily scheduled
tasks. Run this in PowerShell on the PC, as your own user, in your clone:

```powershell
cd $HOME\Metorite                        # or the folder of your clone
git fetch -q origin main
cmd /c 'git show origin/main:scripts/home_server/laptop_maint.ps1 > "%TEMP%\laptop_maint.ps1"'
$repo = (git rev-parse --show-toplevel)
function lm { powershell -NoProfile -ExecutionPolicy Bypass -File "$env:TEMP\laptop_maint.ps1" -Repo $repo @args }
lm -Action Install                       # maint.py from origin/main. Starts nothing
lm -Action DryRun -Job sweep             # read the list
lm -Action Enable -Job sweep
lm -Action DryRun -Job stalled
lm -Action Enable -Job stalled
```

`lm -Action Status` shows the last runs, and it warns when a task started and
wrote no line. `lm -Action Uninstall` removes the two
tasks and nothing else. The stalled report needs the box token (§5.2) on the
PC first. With no token its dry run fails, so `Enable` refuses it.

---

## 7. Traps

| Trap | What to do |
|---|---|
| A closed local port **hangs** on the box (WSL mirrored loopback). It does not refuse. | A test that expects a refused connection hangs. `metorite-close-6379.service` closes port 6379 until task 1745 lands. |
| `C:` on the Windows host fills up, and WSL fails with `E_FAIL`. | Only the owner deletes host files. Look for orphan `swap.vhdx` files under `%LOCALAPPDATA%\Temp`. The lasting fix is to move the distro to `D:`. |
| Two browser suites at once use all the memory. | Hold `flock ~/lanes/e2e.lock` around a browser run. |
| `ssh box 'pkill -f "<match>"'` kills its own shell. | Build the match from two parts. |
| An agent cannot install a service on the box or delete host files. The classifier blocks both. | Give the owner the exact command. |
| A lane restarts WSL, Docker or the box. | Never. Other lanes and the CI lane share it. |
| A lane calls the EnterWorktree tool in a `--bg` session. | The tool stops on a permission prompt that nobody answers. Every start and resume passes `--disallowedTools EnterWorktree`. |
| `--disallowedTools` takes a list. A note after it reads as a second tool name, and the session starts with no prompt. | Put `--` right before the note. `box.sh start` and the keeper do. |
| A lane has a prefix other than `lane-` (for example `gcp-`), or a stopped row is newer than the live one. | The keeper reads `KEEPER_LANE_PREFIXES` and ranks a live process first. Without that it starts a duplicate lane every 30 minutes. |
| A lane waits on the owner in its terminal. | Nobody reads a background terminal. Ask with `ask_on_task`. |

---

## 8. Files and units on the box

| Path | What it is |
|---|---|
| `~/Metorite` | The checkout that lanes and the keeper use. Lanes work in their own worktrees beside it (`~/wt-<slug>`). |
| `~/lanes/` | Keeper files, start notes, the merge queue and `e2e.lock`. |
| `~/.local/lib/metorite/` | The installed copies of `lane_keeper.py` and `nightly_release.sh`. |
| `~/.local/bin/` | `metorite-rc`, `hub-add-accounts`, `metorite-dev-toolchain`, `metorite-dev-verify`. |
| `~/.claude/settings.json` | Allows the project MCP servers `metorite`, `supabase` and `codegraph`. |
| User units of `dev` | `metorite-rc`, `claude-hub`, `metorite-lane-keeper.timer`, `metorite-nightly-release.timer`, `metorite-maint-<job>.timer` (§6.5), `metorite-close-6379`. |
