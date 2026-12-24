#!/usr/bin/env node
/**
 * worktree-notice — say, at session start, whether this session has the
 * working tree to itself, and whether the rules it loaded are current.
 *
 * WHY. Owner directive 2026-09-03: every development session starts in its own
 * git worktree, so sessions can run in parallel. Two sessions in ONE checkout
 * fight over one working tree — one switches branch under the other, `git
 * status` mixes their edits, and a `reset --hard` by either destroys the
 * other's uncommitted work. None of that announces itself; it looks like the
 * other session being wrong.
 *
 * STALE RULES. A session loads CLAUDE.md and `.claude/` from its checkout. On
 * 2026-11-03 the primary checkout sat 258 commits behind `origin/main`, so the
 * owner's sessions loaded rules from before D135 (work under a Metorite task)
 * and D145 (preview, approve, gate, merge), and nothing said so. This hook now
 * names the gap and the one command that closes it. It reads the local
 * `origin/main` ref and never fetches, so it stays fast and works offline.
 *
 * This hook cannot change the session's directory, and it does not try. It
 * reports which checkout it is in and names the one command that fixes it.
 * The agent decides, with the fact in front of it rather than three tool calls
 * away.
 *
 * SWEEP (task 6299). When the cache of `scripts/sweep.py` is a day old, or it
 * counts many worktrees, branches or done sessions, the hook prints one line
 * that names `/sweep`. `sweepNotice` below holds the rule.
 *
 * ⚠️ FAILS OPEN AND SILENT. A notice is not a gate. `plan-guard.mjs` is the
 * layer that refuses things; this one only informs, so a crash here must never
 * cost a session. Every path below ends in exit 0.
 *
 * Test: `node .claude/hooks/worktree-notice.test.mjs`.
 */

import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PROJECT_DIR = process.env.CLAUDE_PROJECT_DIR || process.cwd()

/** The files whose content IS the rules a session loads. */
export const RULE_PATHS = ['CLAUDE.md', 'AGENTS.md', '.claude/commands', '.claude/agents', '.claude/hooks']

/**
 * THE SWEEP NUDGE (task 6299, owner directive 2026-12-13). Finished worktrees,
 * dead branches and done sessions pile up across parallel sessions. The owner
 * asked for the clean-up to happen without a request, or for a prompt to run
 * it. `scripts/sweep.py` writes this cache in the shared `.git`. The hook only
 * reads it, so it calls no `gh` and no network, and it stays fast.
 */
export const SWEEP_STAMP = 'metorite-sweep.json'
/** A count older than this is stale, so the line shows again. */
export const SWEEP_STALE_HOURS = 24
/** The line shows when worktrees + sessions pass the first, or branches pass the second. */
export const SWEEP_LIMITS = { worktreesAndSessions: 10, branches: 200 }

/**
 * The one-line sweep nudge, or '' when nothing calls for it.
 * @param {object|null} cache the parsed stamp of scripts/sweep.py, or null when no sweep has run
 * @param {number} nowMs the clock, in milliseconds
 * @param {{worktrees: number, branches: number}|null} local the counts from local git, used only with no cache
 */
export function sweepNotice(cache, nowMs, local) {
  if (!cache) {
    if (!local || (local.worktrees < 1 && local.branches <= 10)) return ''
    return (
      `No sweep has run in this repo yet. It has ${local.worktrees} worktrees and ` +
      `${local.branches} local branches. Run /sweep.`
    )
  }
  const can = cache.can_go || {}
  const n = Number(can.worktrees) || 0
  const m = Number(can.branches) || 0
  const k = Number(can.sessions) || 0
  const ageH = (nowMs / 1000 - Number(cache.checked_at)) / 3600
  // NaN (no time in the cache) counts as stale.
  const stale = !(ageH < SWEEP_STALE_HOURS)
  const over = n + k > SWEEP_LIMITS.worktreesAndSessions || m > SWEEP_LIMITS.branches
  if (!stale && !over) return ''
  const line = `${n} worktrees and ${m} branches can go, and ${k} sessions look done. Run /sweep.`
  return stale && Number.isFinite(ageH) ? `${line} The count is ${Math.floor(ageH)} h old.` : line
}

/** Read the cache in the shared .git. A cache that does not parse gives '' (fail open). */
function sweepNudge(commonDir) {
  let cache = null
  try {
    cache = JSON.parse(readFileSync(path.join(commonDir, SWEEP_STAMP), 'utf8'))
  } catch (err) {
    if (!err || err.code !== 'ENOENT') return ''
  }
  let local = null
  if (!cache) {
    const worktrees = (git('worktree', 'list', '--porcelain') || '').split('\n').filter((l) => l.startsWith('worktree ')).length
    const branches = (git('for-each-ref', '--format=x', 'refs/heads') || '').split('\n').filter(Boolean).length
    local = { worktrees: Math.max(0, worktrees - 1), branches }
  }
  return sweepNotice(cache && typeof cache === 'object' ? cache : null, Date.now(), local)
}

function git(...args) {
  try {
    return execFileSync('git', args, {
      encoding: 'utf8',
      cwd: PROJECT_DIR,
      stdio: ['ignore', 'pipe', 'ignore'],
    }).trim()
  } catch {
    return null
  }
}

/**
 * The stale-rules notice, or '' when the rules are current.
 * @param {number} behind commits that origin/main has and HEAD lacks
 * @param {string[]} changed rule files that differ between HEAD and origin/main
 * @param {number} ahead commits that HEAD has and origin/main lacks
 */
export function staleRulesNotice(behind, changed, ahead) {
  if (!(behind > 0) || !changed || changed.length === 0) return ''
  const shown = changed.slice(0, 6).map((f) => `\`${f}\``).join(', ')
  const more = changed.length > 6 ? `, and ${changed.length - 6} more` : ''
  const fix =
    ahead > 0
      ? `This branch has ${ahead} commits of its own, so merge \`origin/main\` into it ` +
        `when its work allows.`
      : `This branch has no commits of its own. When \`git status\` shows no ` +
        `tracked change, run \`git merge --ff-only origin/main\` here, then start ` +
        `a new session.`
  return (
    `## ⚠️ The rules this session loaded are ${behind} commits behind origin/main\n\n` +
    `These rule files differ from \`origin/main\` (as of the last fetch): ${shown}${more}. ` +
    `Root \`CLAUDE.md\` on main is the rule of record. Until you update, read it ` +
    `with \`git show origin/main:CLAUDE.md\`.\n\n` +
    `${fix}`
  )
}

async function main() {
  // Task 4594 (MCP-HOST): the machine line comes first, and it shows in
  // every checkout, also outside a repo. A dynamic import keeps a load error
  // of that file from killing the notice below.
  try {
    const { currentMachineNotice } = await import('./machine-notice.mjs')
    const machine = currentMachineNotice()
    if (machine) console.log(machine + '\n')
  } catch {
    // Fail open.
  }

  // `--git-common-dir` is the SHARED .git for every worktree; `--git-dir` is
  // this checkout's own. In the primary checkout they resolve to the same
  // place. In a worktree they do not. That difference is the whole test, and
  // it needs no path convention to hold.
  const gitDir = git('rev-parse', '--absolute-git-dir')
  const commonDir = git('rev-parse', '--path-format=absolute', '--git-common-dir')
  const branch = git('rev-parse', '--abbrev-ref', 'HEAD')

  if (!gitDir || !commonDir) return // not a repo, or an old git

  // One call gives both counts: "<ahead>\t<behind>". The diff runs only when
  // the checkout is behind, so a current checkout pays for one git call.
  const [ahead = 0, behind = 0] = (git('rev-list', '--left-right', '--count', 'HEAD...origin/main') || '')
    .split(/\s+/)
    .map(Number)
  const changed =
    behind > 0
      ? // Three dots: only what main changed since this branch left it, never
        // this branch's own edits to the rules.
        (git('diff', '--name-only', 'HEAD...origin/main', '--', ...RULE_PATHS) || '')
          .split('\n')
          .filter(Boolean)
      : []
  const stale = staleRulesNotice(behind, changed, ahead)
  if (stale) console.log(stale + '\n')

  // Task 6299: one line when the sweep is due. It shows in a worktree and in
  // the primary checkout, so it comes before the early return below.
  const nudge = sweepNudge(commonDir)
  if (nudge) console.log(nudge + '\n')

  const same = path.resolve(gitDir).toLowerCase() === path.resolve(commonDir).toLowerCase()

  if (!same) {
    console.log(
      `## Worktree: yes — this session is isolated\n\n` +
        `Branch \`${branch}\`, at \`${PROJECT_DIR}\`. Another session can work in ` +
        `parallel without touching your files.`,
    )
    return
  }

  const count = (git('worktree', 'list') || '').split('\n').filter(Boolean).length

  console.log(
    `## ⚠️ You are in the PRIMARY checkout, not a worktree\n\n` +
      `Owner directive 2026-09-03: **a development session starts in its own ` +
      `git worktree**, so sessions run in parallel. Here, a second session ` +
      `switches the branch under you and a \`reset --hard\` by either destroys ` +
      `the other's uncommitted work.\n\n` +
      `Before you start work:\n\n` +
      '```\n' +
      `bash scripts/worktree.sh new <slug>\n` +
      '```\n\n' +
      `Then \`cd\` into the path it prints. ${count} worktrees exist now — ` +
      `\`bash scripts/worktree.sh list\` shows them.\n\n` +
      `⚠️ Two exceptions, and they are the common case for a SHORT session: ` +
      `reading or answering a question changes nothing and needs no worktree, ` +
      `and neither does a one-file fix the owner is watching. Use judgement — ` +
      `this is a directive about parallel WORK, not a toll on every session.`,
  )
}

const isMain = Boolean(process.argv[1]) && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)

if (isMain) {
  try {
    await main()
  } catch {
    // Deliberately silent. See the header.
  }
  process.exit(0)
}
