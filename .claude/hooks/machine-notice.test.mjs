#!/usr/bin/env node
/**
 * Tests for machine-notice.mjs. Run: node .claude/hooks/machine-notice.test.mjs
 *
 * R7 — the fence for task 4594 (MCP-HOST). Owner, 2026-11-30: the Agents map
 * showed "Machine not named", because no session knew the name of its
 * machine. These tests fail when the SessionStart context stops naming the
 * machine and the four fields, or when the hook starts to crash a session.
 */
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const DIR = path.dirname(fileURLToPath(import.meta.url))
const { parseMachineEnv, resolveMachine, machineNotice } = await import(new URL('./machine-notice.mjs', import.meta.url))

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

test('parses the declaration file, with comments, quotes and export', () => {
  const env = parseMachineEnv('# my box\nexport METORITE_HOST="aroh-dev-1"\nMETORITE_HOST_KIND=server  # a VPS\n\nBAD LINE\n')
  assert.equal(env.METORITE_HOST, 'aroh-dev-1')
  assert.equal(env.METORITE_HOST_KIND, 'server')
})

test('the file declares the machine', () => {
  const m = resolveMachine({ fileText: 'METORITE_HOST=metorite-home\nMETORITE_HOST_KIND=server\n', hostname: 'DESKTOP-X' })
  assert.deepEqual(m, { host: 'metorite-home', kind: 'server', declared: true })
})

test('the environment wins over the file', () => {
  const m = resolveMachine({ env: { METORITE_HOST: 'Ingenuity', METORITE_HOST_KIND: 'computer' }, fileText: 'METORITE_HOST=other\n' })
  assert.deepEqual(m, { host: 'Ingenuity', kind: 'computer', declared: true })
})

test('no declaration falls back to the hostname, kind computer', () => {
  const m = resolveMachine({ hostname: 'Ingenuity' })
  assert.deepEqual(m, { host: 'Ingenuity', kind: 'computer', declared: false })
})

test('a bad kind becomes computer, and a control character drops', () => {
  const m = resolveMachine({ fileText: 'METORITE_HOST=box\u0007one\nMETORITE_HOST_KIND=laptop\n' })
  assert.deepEqual(m, { host: 'boxone', kind: 'computer', declared: true })
})

test('the context line names the machine, the kind and the four fields on the three tools', () => {
  const text = machineNotice({ host: 'aroh-dev-1', kind: 'server', declared: true })
  assert.match(text, /Your machine is aroh-dev-1 \(kind server\)\./)
  for (const w of ['host "aroh-dev-1"', 'host_kind "server"', 'agent_label', 'model', 'claim_task', 'start_agent_run', 'ask_on_task']) {
    assert.ok(text.includes(w), `missing ${w}`)
  }
  assert.ok(!text.includes('machine.env'), 'a declared machine needs no fix line')
})

test('an undeclared machine gets the one-line fix that names the file', () => {
  const text = machineNotice({ host: 'DESKTOP-X', kind: 'computer', declared: false })
  assert.ok(text.includes('~/.config/metorite/machine.env'))
  assert.ok(text.includes('METORITE_HOST_KIND=computer|server|cloud'))
})

function runHook(file, home, extraEnv = {}) {
  const env = { ...process.env, HOME: home, USERPROFILE: home, ...extraEnv }
  delete env.METORITE_HOST
  delete env.METORITE_HOST_KIND
  Object.assign(env, extraEnv)
  return spawnSync(process.execPath, [path.join(DIR, file)], { env, cwd: home, encoding: 'utf-8' })
}

const home = mkdtempSync(path.join(tmpdir(), 'machine-notice-'))
try {
  test('the hook reads ~/.config/metorite/machine.env and exits 0', () => {
    mkdirSync(path.join(home, '.config', 'metorite'), { recursive: true })
    writeFileSync(path.join(home, '.config', 'metorite', 'machine.env'), 'METORITE_HOST=aroh-dev-1\nMETORITE_HOST_KIND=server\n')
    const r = runHook('machine-notice.mjs', home)
    assert.equal(r.status, 0)
    assert.match(r.stdout, /Your machine is aroh-dev-1 \(kind server\)\./)
  })

  test('the SessionStart hook worktree-notice carries the machine line, also outside a repo', () => {
    const r = runHook('worktree-notice.mjs', home, { CLAUDE_PROJECT_DIR: home })
    assert.equal(r.status, 0)
    assert.match(r.stdout, /## Metorite machine/)
    assert.match(r.stdout, /Your machine is aroh-dev-1/)
  })
} finally {
  rmSync(home, { recursive: true, force: true })
}

console.log(`machine-notice: ${passed} passed`)
