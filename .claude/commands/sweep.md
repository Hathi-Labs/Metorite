---
description: Close out the finished sessions, worktrees and branches of this machine. Ask the peers, sweep with the safe rules, and tell the owner which sessions can close.
argument-hint: "[dry | apply]"
---

# /sweep — clean up what the parallel sessions leave

Owner directive, 2026-12-13 (task 6299). Many sessions share this machine.
Each session leaves a worktree, a branch and a session. They use disk, they
confuse the next session, and they hide the live work. The orchestrator runs
`/sweep` at least once a day. If it cannot, it gives the owner the one-line
count from the session-start notice.

Argument: `$ARGUMENTS`. With `dry`, stop after step 2. With no argument or
`apply`, do all the steps.

---

## The rule underneath

**The script decides what goes, and you do not.** `scripts/sweep.py` holds
every rule, and `tests/unit/test_sweep.py` fences each rule. When the script
keeps a worktree or a branch, do not remove it by hand. The report gives the
reason. Tell the owner about it.

The script removes a worktree only through `scripts/worktree.sh remove
<slug>`, and never with `--force`. It stops no process. `scripts/reaper.py`
does that job on a Linux box. It ends no session. You and the owner do that in
step 4.

Its merged test is `reaper.merged_at_head`, the one that `reaper.py` and
`lane_release.py` use. A PR that closed without a merge stays, with the reason
"closed, not merged". Do not pass `--include-closed`. Only the owner decides on
such a PR.

**To keep a worktree, lock it** with `git worktree lock --reason "<why>"
<path>`. The script keeps each locked worktree at every run. The apply run
sorts the rows again, so a row of the dry run does not keep a tree.

## Steps

1. **Ask each peer for its close-out status.** Call `ListAgents`. Send one
   `SendMessage` to each session that is not you, with this text:

   > Close-out check from /sweep. Reply in four lines. 1: done, or what is
   > left. 2: your open PRs. 3: your branches and worktrees. 4: can this
   > session close?

   - When `ListAgents` gives one name to two sessions, address `name [ref]`.
     Match the ref by its start time. A message to a bare name can wake an old
     session.
   - Do not send to a `lane-`, `gcp-` or `forge-` session. Their keepers own
     them.
   - Wait up to 5 minutes for the replies. A session with no reply is "no
     answer", and "no answer" is not "done".
2. **Run the dry run.** Run `timeout 900 uv run python scripts/sweep.py`.
   Read the go rows and the stay reasons.
   - When a guard refuses the process list, add `--no-process-scan`. A
     worktree must then be idle 12 h, not 2 h.
   - A peer that said "left" in step 1 keeps its worktree. If the script says
     go for that worktree, lock it with `git worktree lock` before step 3.
   - A row near a limit, such as "active 1.9 h", can go in step 3. Lock that
     worktree too if a peer still needs it.
3. **Apply.** Run `timeout 1800 uv run python scripts/sweep.py --apply`. The
   script reads each worktree again just before it removes it. Then it reads
   the open PRs again, deletes the local branches, and then deletes the remote
   branches in atomic batches. It reads the remote tips again before each
   batch, and it stops at the first failed batch.
4. **Report to the owner.** Give the counts: worktrees and branches removed,
   and what stays, by reason. Then name the sessions that can close.
   - A session can close when its peer reply says done, or the script says it
     looks done.
   - Only the owner closes an interactive session, in the UI. Give the name
     and the ref of each one.
   - You may run `claude rm <id>` for a background session that ended. The
     report gives the id. Do not use it on any other session.
     ⚠️ It also deletes `~/.claude/jobs/<id>`. First look in the `tmp` of that
     folder. When it holds a file, keep the session: it can be a clone with
     work that is on no remote.
   - Never end a `lane-` or `gcp-` session. Only `forge stop` ends a
     `forge-*` job.

## The one-line count

`.claude/hooks/worktree-notice.mjs` prints one line at session start when the
last count is 24 h old, or when it passes a limit:

```
N worktrees and M branches can go, and K sessions look done. Run /sweep.
```

The hook reads the cache that `scripts/sweep.py` writes in the shared `.git`
folder, `metorite-sweep.json`. It calls no `gh` and no network. When you
cannot run `/sweep`, give the owner that line and ask for a time to run it.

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
