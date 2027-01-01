// @ts-check
/** What the page shows: this machine, its link to Metorite, the allowed folders, the jobs, and the Claude account. */
import fs from 'node:fs';
import path from 'node:path';
import { COMMAND_FILE, INSTALL, appAgentsUrl, connectionInfo, hasRunner, savedOrganization } from '../connection.mjs';
import { holdsSlot, listJobs } from '../jobs.mjs';
import { fromInstaller } from '../setup.mjs';
import { allowedFolders, bindings, commandFolders, homeDir, installedBase, readJson, settings } from '../store.mjs';
import { claudeAccount } from './account.mjs';
import { jobRow } from './here.mjs';
import { updateView } from '../selfupdate/window.mjs';
import { setupSteps } from './steps.mjs';
import { plain, relTime } from './words.mjs';

const VERSION = (() => {
  try { return JSON.parse(fs.readFileSync(new URL('../../package.json', import.meta.url), 'utf8')).version; } catch { return null; }
})();
/** When this program was put here. An update writes each file again, so a person sees that it landed. */
const PLACED = (() => { try { return fs.statSync(new URL('../../foreman.mjs', import.meta.url)).ctimeMs; } catch { return null; } })();
/** What a person types for `foreman` on this machine. The installer wrote it. */
const COMMAND = (() => { try { return fs.readFileSync(new URL(`../../${COMMAND_FILE}`, import.meta.url), 'utf8').trim() || 'foreman'; } catch { return 'foreman'; } })();
const clean = (v, n = 160) => String(v ?? '').replace(/[\p{C}]/gu, ' ').trim().slice(0, n);

/** The watcher files are the ones that `foreman watch --status` reads. This is a read of its output. */
function watcher() {
  const dir = path.join(homeDir(), 'watch');
  const s = readJson(path.join(dir, 'status.json'), null);
  const age = s && Number.isFinite(s.at) ? Math.max(0, Math.round((Date.now() - s.at) / 1000)) : null;
  return {
    on: !fs.existsSync(path.join(dir, 'off')),
    watching: age !== null && s.loop === true && age < (s.waitS ?? 0) + 60,
    refused: s && ['revoked', 'later'].includes(s.refused) && s.loop === true && age !== null && age < (s.waitS ?? 0) + 60 ? s.refused : null,
    lastLookSeconds: age,
    state: s ? clean(s.state) : null,
  };
}

/** The tray asks all day, also with no window. It takes an account that is up to 10 minutes old, so it starts few programs. */
const QUIET_ACCOUNT_MS = 600000;

/** @param {{account?:(base:any)=>Promise<any>}[]} [addons] @param {{quiet?:boolean}} [o] `quiet` is for the tray: no add-on call, and an older account. */
export async function screenState(addons = [], { quiet = false, base = installedBase(), keys } = {}) {
  const c = connectionInfo();
  const folders = allowedFolders();
  const cmd = commandFolders();
  let account = claudeAccount(quiet ? { maxAgeMs: QUIET_ACCOUNT_MS } : {});
  for (const a of addons) {
    if (quiet || !a.account) continue;
    try { const extra = await a.account({ ...account }); if (extra && typeof extra === 'object') account = { ...account, ...extra }; } catch { /* an add-on never breaks the page */ }
  }
  // No full address leaves this file: the page shows the first letter, "...", and the domain.
  if (typeof account.name === 'string') account = { ...account, name: plain(account.name, 120) };
  // Dates are short words from the ONE helper (words.mjs): "resets 18 Dec", "since 12 min".
  const now = Date.now();
  if (account.usage && typeof account.usage === 'object') {
    const usage = {};
    for (const k of ['fiveHour', 'weekly']) if (account.usage[k]) usage[k] = { ...account.usage[k], resets: relTime(account.usage[k].resetsAt, now) };
    account = { ...account, usage: { ...account.usage, ...usage } };
  }
  if (account.limit && account.limit.reached) account = { ...account, limit: { ...account.limit, sinceText: relTime(account.limit.since, now, { ago: true }) } };
  const all = listJobs({ all: true });
  const running = all.filter((j) => holdsSlot(j.status));
  const job = (j) => ({ id: j.id, agent: j.agent, name: j.name ? clean(j.name, 60) : null, task: j.task ?? null, status: j.status, folder: j.folder, startedAt: j.startedAt, startedText: relTime(j.startedAt, now, { ago: true }) });
  const runner = hasRunner();
  const org = savedOrganization();
  // The same rule as the installer: an older sign-in names no organization, and then each folder counts.
  const bound = bindings().filter((b) => folders.includes(b.folder) && (org === null || b.organizationId === org));
  const w = watcher();
  /** An update of this program (§22.5 U26). An error here never takes the page away. */
  const update = quiet ? null : (() => { try { return updateView({ base, keys, working: running.length }); } catch { return null; } })();
  // The server masks each address in the final object with ONE pass (maskDeep, server.mjs).
  return ({
    version: VERSION,
    at: new Date().toISOString(),
    metorite: { connected: Boolean(c), email: c ? plain(c.email, 160) : null, machine: c ? clean(c.machine) : null },
    watcher: w,
    setup: setupSteps({ claude: { found: account.found, signedIn: account.signedIn }, connected: Boolean(c), runner, folder: runner ? bound.length > 0 : folders.length > 0, on: w.on, watching: w.watching, refused: w.refused, agentsUrl: appAgentsUrl(), command: COMMAND, platform: process.platform }),
    program: { installed: fromInstaller(), since: relTime(PLACED, now, { ago: true }), update: process.platform === 'win32' ? INSTALL.win : INSTALL.posix, open: `${COMMAND} open`, remove: `${COMMAND} uninstall`, logOn: `${COMMAND} config workLog on`, logOff: `${COMMAND} config workLog off`, agentsUrl: appAgentsUrl() },
    update: update && { text: update.text, holds: update.holds, ask: update.ask, command: update.ask ? `${COMMAND} update --now` : update.run === 'install' ? (process.platform === 'win32' ? INSTALL.win : INSTALL.posix) : update.run && `${COMMAND} ${update.run}` },
    folders: folders.map((f) => ({ folder: f, commands: cmd.includes(f), label: clean(bound.find((b) => b.folder === f)?.label, 80) || null })),
    // The last 20, and each one that still runs: an agent can work longer than 20 others.
    jobs: all.filter((j, i) => i >= all.length - 20 || running.includes(j)).reverse().map(job),
    here: running.map((j) => jobRow(job(j))),
    maxRunning: settings().maxRunning,
    workLog: settings().workLog,
    running: running.length,
    account,
    tabs: addons.filter(/** @param {any} a */ (a) => a.tab).map(/** @param {any} a */ (a) => ({ id: a.id, title: a.title, src: `/addon/${a.id}${a.tab}` })),
  });
}
