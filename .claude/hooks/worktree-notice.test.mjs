#!/usr/bin/env node
/**
 * Tests for worktree-notice.mjs. Run: node .claude/hooks/worktree-notice.test.mjs
 *
 * R7 — the fence for the stale-rules notice (owner, 2026-11-03). A session
 * loads CLAUDE.md and `.claude/` from its own checkout. When that checkout
 * falls behind `origin/main`, the session follows old rules and nothing says
 * so. On 2026-11-03 the primary checkout was 258 commits behind, and the
 * owner's sessions did not know D135 or D145. These tests fail when the hook
 * stops naming that gap, or when it starts to crash a session.
 */
import assert from 'node:assert/strict'
import { spawnSync, execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { mkdtempSync, writeFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

const HOOK = path.join(path.dirname(fileURLToPath(import.meta.url)), 'worktree-notice.mjs')

// Importing the hook must not run it: a top-level process.exit would end this
// test here, before any check below, and print nothing.
const { staleRulesNotice, RULE_PATHS, sweepNotice, SWEEP_STAMP } = await import(
  new URL('./worktree-notice.mjs', import.meta.url)
)

let passed = 0
function test(name, fn) {
  try {
    fn()
    passed += 1
  } catch (err) {
    console.error(`FAIL ${name}\n${err.stack}`)
    process.exit(1)
  }
}

function gitIn(root, ...args) {
  return execFileSync('git', args, { cwd: root, encoding: 'utf-8', stdio: ['ignore', 'pipe', 'pipe'] }).trim()
}

function runHook(root) {
  return spawnSync(process.execPath, [HOOK], {
    env: { ...process.env, CLAUDE_PROJECT_DIR: root },
    encoding: 'utf-8',
  })
}

test('current rules give no notice', () => {
  assert.equal(staleRulesNotice(0, ['CLAUDE.md'], 0), '')
  assert.equal(staleRulesNotice(12, [], 0), '')
})

test('stale rules name the gap, the files and the rule of record', () => {
  const text = staleRulesNotice(258, ['CLAUDE.md', '.claude/commands/next-ticket.md'], 0)
  assert.match(text, /258 commits behind origin\/main/)
  assert.match(text, /`CLAUDE.md`/)
  assert.match(text, /next-ticket\.md/)
  assert.match(text, /git show origin\/main:CLAUDE\.md/)
})

test('a branch with no commits of its own is told to fast-forward', () => {
  assert.match(staleRulesNotice(3, ['CLAUDE.md'], 0), /git merge --ff-only origin\/main/)
})

test('a branch with its own commits is told to merge main, never to reset', () => {
  const text = staleRulesNotice(3, ['CLAUDE.md'], 2)
  assert.match(text, /merge `origin\/main` into it/)
  assert.doesNotMatch(text, /--ff-only|reset/)
})

test('a long file list is cut, and says how many it left out', () => {
  const files = Array.from({ length: 9 }, (_, i) => `.claude/hooks/h${i}.mjs`)
  assert.match(staleRulesNotice(5, files, 0), /and 3 more/)
})

test('the rule paths hold CLAUDE.md and the loop command', () => {
  assert.ok(RULE_PATHS.includes('CLAUDE.md'))
  assert.ok(RULE_PATHS.includes('.claude/commands'))
})

test('the hook reports a checkout that is behind on its rules', () => {
  const root = mkdtempSync(path.join(tmpdir(), 'wt-notice-'))
  try {
    gitIn(root, 'init', '-q', '-b', 'main')
    gitIn(root, 'config', 'user.email', 'test@example.com')
    gitIn(root, 'config', 'user.name', 'test')
    writeFileSync(path.join(root, 'CLAUDE.md'), 'old rules\n', 'utf-8')
    gitIn(root, 'add', 'CLAUDE.md')
    gitIn(root, 'commit', '-q', '-m', 'old')
    const old = gitIn(root, 'rev-parse', 'HEAD')
    writeFileSync(path.join(root, 'CLAUDE.md'), 'new rules\n', 'utf-8')
    gitIn(root, 'commit', '-q', '-am', 'new')
    gitIn(root, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
    gitIn(root, 'checkout', '-q', '--detach', old)

    const r = runHook(root)
    assert.equal(r.status, 0)
    assert.match(r.stdout, /1 commits behind origin\/main/)
    assert.match(r.stdout, /`CLAUDE.md`/)
    assert.match(r.stdout, /PRIMARY checkout/)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})

test('a checkout level with main gets no stale notice', () => {
  const root = mkdtempSync(path.join(tmpdir(), 'wt-notice-'))
  try {
    gitIn(root, 'init', '-q', '-b', 'main')
    gitIn(root, 'config', 'user.email', 'test@example.com')
    gitIn(root, 'config', 'user.name', 'test')
    writeFileSync(path.join(root, 'CLAUDE.md'), 'rules\n', 'utf-8')
    gitIn(root, 'add', 'CLAUDE.md')
    gitIn(root, 'commit', '-q', '-m', 'one')
    gitIn(root, 'update-ref', 'refs/remotes/origin/main', 'HEAD')

    const r = runHook(root)
    assert.equal(r.status, 0)
    assert.doesNotMatch(r.stdout, /commits behind/)
    // One branch and no worktree: nothing to sweep, so no nudge.
    assert.doesNotMatch(r.stdout, /sweep/)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})

// --- The sweep nudge (task 6299, owner directive 2026-12-13) ---

const NOW_MS = 1_790_000_000_000
const cacheAt = (hoursAgo, can) => ({ checked_at: NOW_MS / 1000 - hoursAgo * 3600, can_go: can })
const LINE = /^(\d+) worktrees and (\d+) branches can go, and (\d+) sessions look done\. Run \/sweep\./

test('a fresh count under the limits gives no nudge', () => {
  assert.equal(sweepNotice(cacheAt(2, { worktrees: 3, branches: 150, sessions: 2 }), NOW_MS, null), '')
})

test('a count a day old gives the one line, with its age', () => {
  const text = sweepNotice(cacheAt(30, { worktrees: 2, branches: 5, sessions: 1 }), NOW_MS, null)
  assert.equal(text, '2 worktrees and 5 branches can go, and 1 sessions look done. Run /sweep. The count is 30 h old.')
  assert.ok(!text.includes('\n'))
})

test('a fresh count over a limit gives the line with no age', () => {
  assert.equal(
    sweepNotice(cacheAt(1, { worktrees: 8, branches: 0, sessions: 3 }), NOW_MS, null),
    '8 worktrees and 0 branches can go, and 3 sessions look done. Run /sweep.',
  )
  assert.match(sweepNotice(cacheAt(1, { worktrees: 0, branches: 201, sessions: 0 }), NOW_MS, null), LINE)
  assert.equal(sweepNotice(cacheAt(1, { worktrees: 10, branches: 200, sessions: 0 }), NOW_MS, null), '')
})

test('a cache with no time counts as stale and does not crash', () => {
  assert.match(sweepNotice({ can_go: {} }, NOW_MS, null), LINE)
  assert.match(sweepNotice({}, NOW_MS, null), /^0 worktrees and 0 branches/)
})

test('with no cache, local git counts decide', () => {
  assert.equal(sweepNotice(null, NOW_MS, { worktrees: 0, branches: 3 }), '')
  assert.equal(sweepNotice(null, NOW_MS, null), '')
  assert.equal(
    sweepNotice(null, NOW_MS, { worktrees: 4, branches: 90 }),
    'No sweep has run in this repo yet. It has 4 worktrees and 90 local branches. Run /sweep.',
  )
})

function initRepo(root) {
  gitIn(root, 'init', '-q', '-b', 'main')
  gitIn(root, 'config', 'user.email', 'test@example.com')
  gitIn(root, 'config', 'user.name', 'test')
  writeFileSync(path.join(root, 'CLAUDE.md'), 'rules\n', 'utf-8')
  gitIn(root, 'add', 'CLAUDE.md')
  gitIn(root, 'commit', '-q', '-m', 'one')
  gitIn(root, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
}

test('the hook reads the cache of sweep.py from the shared .git', () => {
  const root = mkdtempSync(path.join(tmpdir(), 'wt-notice-'))
  try {
    initRepo(root)
    const old = { checked_at: Date.now() / 1000 - 48 * 3600, can_go: { worktrees: 6, branches: 40, sessions: 2 } }
    writeFileSync(path.join(root, '.git', SWEEP_STAMP), JSON.stringify(old), 'utf-8')
    const r = runHook(root)
    assert.equal(r.status, 0)
    assert.match(r.stdout, /6 worktrees and 40 branches can go, and 2 sessions look done\. Run \/sweep\. The count is 4[78] h old\./)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})

test('with no cache and many branches, the hook asks for a first sweep', () => {
  const root = mkdtempSync(path.join(tmpdir(), 'wt-notice-'))
  try {
    initRepo(root)
    for (let i = 0; i < 11; i += 1) gitIn(root, 'branch', `b${i}`)
    const r = runHook(root)
    assert.equal(r.status, 0)
    assert.match(r.stdout, /No sweep has run in this repo yet\. It has 0 worktrees and 12 local branches\. Run \/sweep\./)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})

test('a cache that does not parse gives no nudge and no crash', () => {
  const root = mkdtempSync(path.join(tmpdir(), 'wt-notice-'))
  try {
    initRepo(root)
    // Many branches, so a broken cache read as "no cache" would print a line.
    for (let i = 0; i < 11; i += 1) gitIn(root, 'branch', `b${i}`)
    writeFileSync(path.join(root, '.git', SWEEP_STAMP), '{not json', 'utf-8')
    const r = runHook(root)
    assert.equal(r.status, 0)
    assert.doesNotMatch(r.stdout, /sweep/i)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})

test('outside a git repo the hook exits 0 and says only the machine line (task 4594)', () => {
  const root = mkdtempSync(path.join(tmpdir(), 'wt-notice-'))
  try {
    const r = runHook(root)
    assert.equal(r.status, 0)
    assert.match(r.stdout, /^## Metorite machine\n\nYour machine is /)
    assert.doesNotMatch(r.stdout, /Worktree|PRIMARY checkout|commits behind/)
  } finally {
    rmSync(root, { recursive: true, force: true })
  }
})

console.log(`worktree-notice: ${passed} passed`)
