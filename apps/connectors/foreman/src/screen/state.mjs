// @ts-check
/** What the page shows: this machine, its link to Metorite, the allowed folders, the jobs, and the Claude account. */
import fs from 'node:fs';
import path from 'node:path';
import { connectionInfo } from '../connection.mjs';
import { listJobs } from '../jobs.mjs';
import { allowedFolders, commandFolders, homeDir, readJson, settings } from '../store.mjs';
import { claudeAccount } from './account.mjs';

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
  return {
    version: VERSION,
    at: new Date().toISOString(),
    metorite: { connected: Boolean(c), email: c ? clean(c.email) : null, machine: c ? clean(c.machine) : null },
    watcher: watcher(),
    folders: folders.map((f) => ({ folder: f, commands: cmd.includes(f) })),
    jobs: listJobs({ all: true }).slice(-20).reverse().map((j) => ({ id: j.id, agent: j.agent, name: j.name ? clean(j.name, 60) : null, task: j.task ?? null, status: j.status, folder: j.folder, startedAt: j.startedAt })),
    maxRunning: settings().maxRunning,
    account,
    tabs: addons.filter(/** @param {any} a */ (a) => a.tab).map(/** @param {any} a */ (a) => ({ id: a.id, title: a.title, src: `/addon/${a.id}${a.tab}` })),
  };
}
