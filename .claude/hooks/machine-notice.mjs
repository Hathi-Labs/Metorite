#!/usr/bin/env node
/**
 * machine-notice — tell the session the name of its machine, so that every
 * agent run on the Metorite board names it (task 4594, MCP-HOST).
 *
 * WHY. Owner, 2026-11-30: the Agents map showed "Machine not named" for runs
 * of the PC and of aroh-dev-1. The map reads `host` and `host_kind` from the
 * run, and only the agent sends them. An OAuth session has no other source.
 *
 * THE DECLARATION. Each dev machine holds one file:
 *
 *     ~/.config/metorite/machine.env
 *     METORITE_HOST=aroh-dev-1
 *     METORITE_HOST_KIND=server        # computer | server | cloud
 *
 * An environment variable of the same name wins over the file. With no
 * declaration, the hook uses the hostname and the kind `computer`, and says
 * how to declare the machine.
 *
 * The hook runs inside `worktree-notice.mjs` (SessionStart), so
 * `.claude/settings.json` does not change.
 *
 * ⚠️ FAILS OPEN AND SILENT. It only informs. Every path ends in exit 0.
 *
 * Test: `node .claude/hooks/machine-notice.test.mjs`.
 */

import { readFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const HOST_KINDS = ['computer', 'server', 'cloud']
export const MACHINE_FILE = '~/.config/metorite/machine.env'

/** The KEY=value lines of a machine.env text. Comments and blanks drop. */
export function parseMachineEnv(text) {
  const out = {}
  for (const raw of String(text || '').split(/\r?\n/)) {
    const line = raw.replace(/\s+#.*$/, '').trim()
    if (!line || line.startsWith('#')) continue
    const m = /^(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*(.*)$/.exec(line)
    if (!m) continue
    out[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2').trim()
  }
  return out
}

/** A host name that the MCP accepts: no control character, at most 60. */
function cleanHost(value) {
  const v = String(value || '').replace(/[\x00-\x1f\x7f-\x9f]/g, '').trim()
  return v ? v.slice(0, 60) : ''
}

/**
 * The machine of this session.
 * @returns {{host: string, kind: string, declared: boolean}}
 */
export function resolveMachine({ env = {}, fileText = '', hostname = '' } = {}) {
  const file = parseMachineEnv(fileText)
  const declaredHost = cleanHost(env.METORITE_HOST || file.METORITE_HOST)
  const rawKind = String(env.METORITE_HOST_KIND || file.METORITE_HOST_KIND || '').trim().toLowerCase()
  const kind = HOST_KINDS.includes(rawKind) ? rawKind : 'computer'
  if (declaredHost) return { host: declaredHost, kind, declared: true }
  return { host: cleanHost(hostname) || 'unknown', kind, declared: false }
}

/** The notice that goes into the session's context. */
export function machineNotice(machine) {
  const line =
    `Your machine is ${machine.host} (kind ${machine.kind}). Send host "${machine.host}", ` +
    `host_kind "${machine.kind}", agent_label and model on every claim_task, ` +
    `start_agent_run and ask_on_task.`
  const fix = machine.declared
    ? ''
    : `\n\nNo machine is declared here, so the name is the hostname. To choose ` +
      `the name, write \`${MACHINE_FILE}\` with \`METORITE_HOST=<name>\` and ` +
      `\`METORITE_HOST_KIND=computer|server|cloud\` (docs/dev_capacity.md §5.1).`
  return `## Metorite machine\n\n${line}${fix}`
}

function readFileText() {
  try {
    return readFileSync(path.join(os.homedir(), '.config', 'metorite', 'machine.env'), 'utf8')
  } catch {
    return ''
  }
}

/** The notice for this process, or '' when anything fails. */
export function currentMachineNotice() {
  try {
    return machineNotice(resolveMachine({ env: process.env, fileText: readFileText(), hostname: os.hostname() }))
  } catch {
    return ''
  }
}

const isMain = Boolean(process.argv[1]) && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)

if (isMain) {
  try {
    const text = currentMachineNotice()
    if (text) console.log(text)
  } catch {
    // Deliberately silent. See the header.
  }
  process.exit(0)
}
