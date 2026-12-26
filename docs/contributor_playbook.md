# The contributor playbook: build Metorite with your own agent fleet

<!-- ste-tier: strict -->

**Who reads this:** a developer who builds Metorite with his own agents, on
his own machine, beside the owner's fleet. The first contributor is Ishaan
(2026-11-19). His agents read it too.

**Status:** written 2026-11-19, task 3833 (WS-ONB, epic 1872). The owner
decided every open point by 2026-11-21. §11 lists the decisions. Each rule on
this page binds.

**What this page owns:** only what changes when a second person runs a fleet.
Every other fact has one owner file, and §1 points to it. Do not copy a fact
from those files into this page.

---

## 0. The short version

- You run your own fleet on your own machine, with your own Claude accounts.
- The owner runs his fleet on the home box and on his PC.
- The two fleets share three things only: the Metorite board, GitHub `main`,
  and the release slots.
- **The board claim is the lock.** Claim a task before the first edit. Never
  work on a task that another live session holds.
- You own the project "MCP & External Agents" and the warm-up tasks of §2.
  The owner's fleet does not claim them. You do not claim the owner's tasks.
- GitHub `pr-check` is the gate. Then `scripts/premerge.sh` tests the merge
  with today's `main`. Then you merge (§6).
- **You may deploy and act on production (D243.6, 2026-12-01).** The owner gave
  you full permission, inside the dated window of `.claude/OWNER_GRANTS.md`.
  Production takes `main` at 05:30, 13:30 and 21:30 UTC. Follow the three care
  rules of CLAUDE.md §3a: a backup before a production migration, a report of
  each production act with its evidence, and a stop before money, identity
  or a real person.

---

## 1. Read these first

| Topic | The owner file |
|---|---|
| The rules of every session | `CLAUDE.md` (read §8 below first: it tells you how to read it as a contributor) |
| Which specs you may build from | `project-docs/INDEX.md` |
| The product shape and the seams | `project-docs/specs/building_blocks.md` |
| The spec contract, the R rules, the decisions, the owner gates | `project-docs/work_plan.md` §1, §3 and §6 |
| How we build: environments, migrations, tests, dividing work | `project-docs/specs/engineering_practice.md` |
| The cycle of one slice, the risk tiers, the model for each job | `.claude/commands/next-ticket.md` |
| The rules at the end of each lane's start note | `scripts/home_server/lanes/lane-rules.md` |
| Set up a machine, size the fleet | `docs/dev_capacity.md` §4 and §5 |
| Many people on one board | `project-docs/specs/agent_coordination.md` §3.10 (D183) |
| The files that every PR edits at the same place | `docs/merge_hotspots.md` |
| How to write | `docs/style_ste.md` |

---

## 2. What you own

D183 makes an **app project** the unit of ownership. **Your project is "MCP &
External Agents"** (owner, 2026-11-19). No lane of the owner's fleet builds
there. Your first work is the orchestration map: one view of every agent of
both fleets.

| Order | Work | Tasks | State on 2026-11-19 |
|---|---|---|---|
| 1 | Warm-up: the local stack | 2455 and 3826 in one PR | WIP branch `devstack-3826` at `c7e38021f`. tsc and `test_dev_up.py` not run. No verifier, no PR. |
| 2 | The plan of the Agents view | 3794 (docs) | Written on branch `agent-graph-view`. Review it, then open the PR. |
| 3 | Rung M1: a map of every agent, each person, each session by name, and its task | 3619 and its slices | Not started |
| 4 | Rung M2: where each agent runs and on which model | 3620 | Not started |
| 5 | Rung M3: who dispatched whom | 3621 | Not started |
| 6 | Rung M4: a lane opens into its sub-agents, a machine into its health | 3622 | Not started |

`project-docs/specs/agent_coordination.md` §3.12 owns the map. Slices SW-101
to SW-111 build it. Find the slice task of each rung on the board.

The warm-up tasks sit in other projects. They are yours because they fix the
local stack that you preview on.

**Not yours:** every other project, and every task of the owner's fleet. The
pull requests in the owner's merge queue stay with the owner's merger. Do not
push to their branches.

**When your project has no free task:** ask the owner for the next work with
`ask_on_task` on task 3833. Do not take a task in another project because it
is free.

---

## 3. The access you need

| Access | State on 2026-11-19 | Who gives it |
|---|---|---|
| A Metorite member with a grant on your projects | Done. The project "AI Chat Interface" lists you. Check with the MCP tool `list_members`. | The owner (a member write) |
| Write access to the GitHub repo `Hathi-Labs/Metorite` | Done. You hold the admin role (read 2026-11-21). Admin can bypass branch protection. Never do it (§6 step 4). | The owner |
| Claude accounts | Your own. **Never the account that the owner's PC or box uses.** Two fleets on one account share one usage limit. | You |
| SSH to production, `.env` files, deploy | **Granted by D243.6 (2026-12-01).** Send the owner your own public key for the user `acb` on production, with your name as its comment. Never use a key of the owner's. | The owner |
| SSH to the home box `metorite-home` | **None.** The box is the owner's. | Nobody |

---

## 4. Set up your machine

1. Follow `docs/dev_capacity.md` §5.1, steps 2 to 5, on Ubuntu 24.04 LTS.
   Skip step 1 (the owner's tailnet) and step 6 (an alias on the owner's PC).
2. Sign in to the Metorite MCP as yourself. In a terminal on your machine,
   run `claude mcp login metorite --no-browser`. Open the link and approve it.
   Then open the callback address on the same machine, before it expires.
   `docs/home_box.md` §5.2 explains the traps. Check with `claude mcp list`.
3. Sign in to GitHub with `gh auth login`, as yourself.
4. Put the block of §10 in `~/.claude/CLAUDE.md` for the user that runs your
   sessions.
5. Run `bash scripts/home_server/dev_verify.sh`. Every step must pass, and the
   R8 test must not skip.

**Install none of these on your machine.** Each one acts for the whole
company, and exactly one copy may run:

- The release timer `metorite-nightly-release.timer`. Two timers dispatch a
  release twice.
- Its backup `metorite-release-backup.timer`. One other machine of the company
  may run it, and the owner chooses that machine (task 5669).
- The merge bot timer and the lane keeper of the home box.
- A GitHub Actions runner with the label `metorite-box`.
  `vars.USE_BOX_RUNNERS` sends jobs to every runner with that label, so your
  machine would take jobs of the owner's pull requests.

Your machines are your own computer and the Google Cloud box `aroh-dev-1`.
`docs/gcp_aroh.md` owns the facts of that box.

---

## 5. Run your fleet

- **One orchestrator.** One interactive session plans, starts the lanes,
  reads their results and merges. It is you, or a session that you watch.
- **Lanes.** A lane is a background session on one stream:
  `claude --bg --remote-control <name> -n <name> --model sonnet "<start note>"`.
  Start each lane in its own worktree: `bash scripts/worktree.sh new <slug>`.
  End each start note with the text of `scripts/home_server/lanes/lane-rules.md`.
  Read "the home box" in those rules as your machine. Rule 14 and every
  hand-over to lane-merge or the merge bot do not apply to you. §6 replaces them.
- **Size.** You are one integrator, so keep three or four branches in flight
  (`engineering_practice.md` §5). Each lane has at most four open PRs.
  `docs/dev_capacity.md` §4 sizes lanes to your memory and account limits.
- **Models.** `next-ticket.md` step 1c holds the model and the effort for
  each job (D218). Use that table, not a rule from memory.
- **One slice at a time.** Each lane runs the `/next-ticket` cycle. The
  verifier is never the implementer. The review depth follows the risk tier.
- **The board is the truth.** Each lane follows CLAUDE.md §4 "Work under a
  Metorite task". It finds and claims the task, and posts progress. It links
  the branch and the PR, moves the status, and releases the task when it stops.
- **Clean up.** Stop each background job, local stack and container that you
  start. Remove each worktree after its merge with
  `bash scripts/worktree.sh remove <slug>`.

---

## 6. The merge path

You cannot reach the home box. So `scripts/hand_over.sh` and the merge queue
files on the box are not for you. **You merge your own pull request** with
the full loop:

1. The verifier passed, and the review of the risk tier passed, on the
   pushed head.
2. GitHub `pr-check` passed.
3. In the PR's worktree, run `bash scripts/premerge.sh`. On exit 1, merge
   `origin/main` into the branch, push, and wait for `pr-check` again.
   On exit 75 the checks passed and a release freeze is on. Wait for its end, run
   `git fetch origin main`, and run premerge again when main moved.
   Then read its block "READ BEFORE gh pr merge" (task 5619), if it prints one.
   A `NEW` line is a process fence that this merge turns red on main. Fix it
   on the branch first. An `OLD` line fails on main already. An `UNPROVEN`
   line means that you read the Lint job of the PR by hand.
4. Run `gh pr merge <number> --squash`. Never pass `--admin` or `--auto`.
5. Move the task to done, with the merge SHA in a comment.

**Freeze windows.** Merge nothing from 04:20, 12:20 and
20:20 UTC until the release run of that slot starts. The owner's merger keeps
this rule, so that each release picks a green `main`. No file in the
repo states it yet.

**You have full merge rights (D243, 2026-12-01).** You open pull requests
and merge them to `main` yourself, at every risk tier, with no approval from
the owner. This includes a HIGH slice, a change to a shared seam, and a new
page, screen or flow. D243 replaces the three owner waits of 2026-11-21
(§11, rows 5 to 7).

- **The quality gates stay.** Steps 1 to 5 above bind each merge. The
  verifier is never the implementer. A HIGH slice gets an Opus review on the
  pushed head. HIGH means tenancy, RLS, auth, identity, a migration, money,
  credits, secrets, a member or role write, or the deploy path.
- **Record a HIGH or seam merge.** After the merge, post one comment on the
  task: what merged, its risk tier, and the merge SHA. This is a record, not
  a gate. The seams are tenancy and security, the shell, the design system,
  the chat orchestrator and its tool packs, migrations, and Platform and
  CI/CD (`agent_coordination.md` §3.10.1).
- **A new screen.** Post its captures on the task when you merge, so the
  owner can look later (D200).
- **You approve the owner's HIGH and seam PRs too (D243.5, 2026-12-01).**
  When a lane of the owner asks for an Approve on a HIGH slice or a
  shared-seam change, your answer counts as the owner's. The lane adds you
  as an assignee first, so the question reaches you. Before you answer, read
  the evidence on the task: the Opus review, the verify line and a green
  `pr-check`. Since D243.6 you may also give the Approve of a new screen.

**Flag flips and production (amended 2026-12-01 by D243.6).** A merge is not
a flip. You may flip a flag on production, deploy and act on production
inside the dated window of `.claude/OWNER_GRANTS.md`. Look at the captures
before a flip. Name the flag, the box and the evidence on the task in the
same step (CLAUDE.md §3a rule 2).

---

## 7. Do not collide with the owner's fleet

| Collision | What stops it | Fence |
|---|---|---|
| Two sessions build one task | `claim_task` refuses a held task with 409 | The Metorite server |
| You take a task from a lane that went quiet | A hold with no activity for 2 hours goes to the next claim. So the server lets you take it. Never take a hold of another member, quiet or live. Ask on the task with `ask_on_task` first. `lane-rules.md` rule 1 binds the owner's lanes the same way. | Advisory |
| Two tasks for the same work | Search the board before you make a task (`search_tasks`). Make new tasks only under your own epics. | Advisory |
| Two fleets build one area | §2: you own your project, and the owner's fleet does not claim tasks in it | Advisory |
| Two PRs take one migration number | Take main's highest number plus one at build time. Write the number on the task. `premerge.sh` refuses a number at or below main's highest. The later PR takes a new number. | `premerge.sh`, `tests/unit/test_premerge.py` |
| Two PRs take one D-number or H-id | The first merge wins. The later PR takes a new number. | `premerge.sh` |
| Two PRs pass alone and fail together | `premerge.sh` runs the tests that both sides can affect | `premerge.sh` |
| A text collision in a shared file | Merge `main` into your branch often. Keep each PR small. | `docs/merge_hotspots.md` |
| A rewritten branch | Never rebase or force-push a pushed branch. Merge `main` into it. | `plan-guard.mjs` blocks a force-push |
| Work on another person's branch | Push only to a branch that you made, or one that §2 gives you | Advisory |
| A release that runs twice | Never install the release timer. Dispatch `deploy.yml` only for a hotfix or when production is down, as the owner's fleet does (D243.6). | Advisory |
| One usage limit for two fleets | Use your own Claude accounts | Advisory |

**See who works on what.** Open a task with `get_task`, or on the board.
It shows the holder: the member, the client and the last activity. It also
shows each open agent run, with its label and its newest line. This works
across both fleets.

`list_agent_runs` lists only your own runs. No view shows every agent of both
fleets at once yet. The orchestration map adds it (`agent_coordination.md`
§3.12, rung M1, task 3619).

The owner's fleet keeps its own lists on the home box: the merge queue and a
list of booked migration numbers. They are not in this repo, and you cannot
read them. The fences above work from GitHub alone.

---

## 8. How to read CLAUDE.md as a contributor

CLAUDE.md speaks to the owner's agents. Read these parts this way:

- **"The owner"** is Vijay. You ask him with `ask_on_task` on the task.
- **§3a, the autonomy window.** `.claude/OWNER_GRANTS.md` opens gates for the
  owner's agents and, since D243.6 (2026-12-01), for your fleet too. Inside a
  dated line you may SSH to a host, run deploy scripts, read and write `.env`
  files and flip flags. The four acts that no grant opens stay refused.
- **"Merge your own PR"** means the path of §6 on this page.
- **The home box, `ci_local.sh --home` and `hand_over.sh`** are the owner's.
  GitHub `pr-check` is your gate. `ci_local.sh` is optional (D218).
- **Verify each release on production.** Both fleets may do it: the
  migration ledger, the deployed SHA and the log line (CLAUDE.md §3 rule 8).
  Read the release run with `gh run list --workflow deploy.yml`.

---

## 9. What you must refuse

- **Production outside the window.** With no valid dated line in
  `.claude/OWNER_GRANTS.md`: SSH to a host, deploy, `.env` files, a migration
  on production, a flag flip. Inside the window these are yours (D243.6).
- **Money, identity and real people.** No credit write, no member or role
  write, no mail or WhatsApp to a real person.
- **A live eval.** A run that spends more than USD 0.50 needs the owner's yes.
- **History.** No force-push, no history rewrite, no commit on `main`. Never
  write `.claude/OWNER_GRANTS.md`. `plan-guard.mjs` blocks these.
- **Owner-only code.** The `TOOL_PACKS` list of a pack is the owner's choice.
- **A secret in text.** Never paste a key or a token into chat, a task or a
  PR. An MCP address that holds a key is a secret too.

---

## 10. The block for `~/.claude/CLAUDE.md` on your machine

Put this block in the user CLAUDE.md of each user that runs your sessions.
Every session on the machine then loads it before the repo CLAUDE.md.

```markdown
# Metorite contributor fleet

You work for a contributor to Metorite, not for the owner.
Read docs/contributor_playbook.md before your first tool call.

- "The owner" in CLAUDE.md is Vijay. Ask him with ask_on_task on the task.
- .claude/OWNER_GRANTS.md opens gates for both fleets (D243.6, 2026-12-01).
  Inside a dated line you may SSH to a host, deploy, use .env files and flip flags.
  Back up before a production migration. Report each production act with
  its evidence. Stop before money, identity or a real person.
- Take tasks only from the work in section 2 of the playbook.
  Never claim a task that another live session holds.
- Merge only by the steps in section 6 of the playbook.
  Never merge in a freeze window (04:20, 12:20, 20:20 UTC to the release).
- Never install the release timer, the merge bot or a runner
  with the label metorite-box.
```

---

## 11. The owner's decisions (task 3833)

The owner decided point 1 on 2026-11-19. On 2026-11-21 the owner told the
orchestrator in chat to decide points 2 to 9 by its recommendations. Each
default of this page became the rule.

| # | Decision | The rule |
|---|---|---|
| 1 | The unit of ownership | Decided 2026-11-19: the project "MCP & External Agents" (§2), with the local-stack warm-up. |
| 2 | GitHub write access | Done before the decision: Ishaan holds the admin role (§3). Never bypass branch protection. |
| 3 | Claude accounts | Separate accounts. The owner's PC and box use none of them. |
| 4 | The OWNER_GRANTS window | **Amended 2026-12-01 by D243.6:** the dated window covers the contributor's fleet too: deploy, SSH, `.env` files and flag flips, with the care rules of CLAUDE.md §3a. |
| 5 | The merge path | The contributor merges his own PR by §6, at every tier. **Amended 2026-12-01 by D243:** a HIGH slice no longer waits for the owner's Approve. |
| 6 | Seam review | **Amended 2026-12-01 by D243:** no question to the owner first. One comment on the task records the merge. |
| 7 | Previews and flag flips | **Amended 2026-12-01 by D243:** a preview merges with no approval, and its captures go on the task. **Amended again by D243.6:** the contributor may flip a flag on production inside the dated window. |
| 8 | Runners and the machine | No `metorite-box` runner. The machines: his own computer and the Google Cloud box `aroh-dev-1` (§4). |
| 9 | The merge freeze windows | 04:20, 12:20 and 20:20 UTC, until the release run starts. The owner's merger keeps them. Task 3415 (PR 2488) makes `premerge.sh` refuse a merge in them. |
