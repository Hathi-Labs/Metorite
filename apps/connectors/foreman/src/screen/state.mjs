// @ts-check
/** What the page shows: this machine, its link to Metorite, the allowed folders, the jobs, and the Claude account. */
import fs from 'node:fs';
import path from 'node:path';
import { connectionInfo } from '../connection.mjs';
import { listJobs } from '../jobs.mjs';
import { allowedFolders, commandFolders, homeDir, readJson, settings } from '../store.mjs';
import { claudeAccount } from './account.mjs';
import { maskDeep, plain, relTime } from './words.mjs';

const VERSION = (() => {
  try { return JSON.parse(fs.readFileSync(new URL('../../package.json', import.meta.url), 'utf8')).version; } catch { return null; }
})();
const clean = (v, n = 160) => String(v ?? '').replace(/[\p{C}]/gu, ' ').trim().slice(0, n);

/** The watcher files are the ones that `foreman watch --status` reads. This is a read of its output. */
function watcher() {
  const dir = path.join(homeDir(), 'watch');
  const s = readJson(path.join(dir, 'status.json'), null);
  const age = s && Number.isFinite(s.at) ? Math.max(0, Math.round((Date.now() - s.at) / 1000)) : null;
  return {
    on: !fs.existsSync(path.join(dir, 'off')),
    watching: age !== null && s.loop === true && age < (s.waitS ?? 0) + 60,
    lastLookSeconds: age,
    state: s ? clean(s.state) : null,
  };
}

/** @param {{account?:(base:any)=>Promise<any>}[]} [addons] */
export async function screenState(addons = []) {
  const c = connectionInfo();
  const folders = allowedFolders();
  const cmd = commandFolders();
  let account = claudeAccount();
  for (const a of addons) {
    if (!a.account) continue;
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
  const running = listJobs();
  // ONE pass masks each address in each string that goes to the page (the keys of an add-on too). A folder path is not an address.
  return maskDeep({
    version: VERSION,
    at: new Date().toISOString(),
    metorite: { connected: Boolean(c), email: c ? plain(c.email, 160) : null, machine: c ? clean(c.machine) : null },
    watcher: watcher(),
    folders: folders.map((f) => ({ folder: f, commands: cmd.includes(f) })),
    jobs: listJobs({ all: true }).slice(-20).reverse().map((j) => ({ id: j.id, agent: j.agent, name: j.name ? clean(j.name, 60) : null, task: j.task ?? null, status: j.status, folder: j.folder, startedAt: j.startedAt, startedText: relTime(j.startedAt, now, { ago: true }) })),
    maxRunning: settings().maxRunning,
    running: running.length,
    noTask: running.filter((j) => !j.task).length,
    account,
    tabs: addons.filter(/** @param {any} a */ (a) => a.tab).map(/** @param {any} a */ (a) => ({ id: a.id, title: a.title, src: `/addon/${a.id}${a.tab}` })),
  });
}
