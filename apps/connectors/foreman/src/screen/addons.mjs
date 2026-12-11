// @ts-check
/**
 * The one seam for add-ons of the screen: a tab and its routes.
 *
 * An add-on is a folder with an `index.mjs`. Its default export is
 *   { id, title, tab: '/tab', routes: { 'GET /tab': fn, 'POST /x': fn }, account?: async (base) => partial }
 * A route function gets `{ method, path, query, body }` and returns `{ status?, type?, body }` or `{ json }`.
 * The screen shows the tab in an iframe of its own address, and it guards each route like its own.
 * `account` may add fields (such as the use in percent) to the account block of the page.
 * It may also add `addonProblem`, one short text that the page shows when the add-on cannot work (with its next step).
 *
 * The package that customers get holds no add-on. The list is a file of the home folder, and only
 * `foreman addon add <folder>` writes it. Fence: test/screen.test.mjs.
 */
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { homeDir, readJson, writeJson } from '../store.mjs';

const ID = /^[a-z][a-z0-9-]{0,30}$/;
const listFile = () => path.join(homeDir(), 'addons.json');

/** @returns {{id:string,folder:string}[]} */
export function addonList() {
  const l = readJson(listFile(), []);
  return Array.isArray(l) ? l.filter((x) => x && ID.test(x.id) && typeof x.folder === 'string') : [];
}

/** Read the id of a folder without running its code twice. @param {string} folder */
async function open(folder) {
  const file = path.join(folder, 'index.mjs');
  const m = await import(pathToFileURL(file).href + `?t=${Date.now()}`);
  const a = m.default;
  if (!a || !ID.test(String(a.id)) || typeof a.title !== 'string' || !a.title.trim()) throw new Error(`The add-on in "${folder}" has no valid id and title.`);
  const routes = a.routes && typeof a.routes === 'object' ? a.routes : {};
  for (const k of Object.keys(routes)) if (!/^(GET|POST) \/[A-Za-z0-9/_.-]*$/.test(k) || typeof routes[k] !== 'function') throw new Error(`The add-on "${a.id}" has a bad route "${k}".`);
  return { id: String(a.id), title: String(a.title).slice(0, 40), tab: typeof a.tab === 'string' && a.tab.startsWith('/') ? a.tab : null, routes, account: typeof a.account === 'function' ? a.account : null };
}

/** Add one folder to the list. Returns the id. @param {string} folder */
export async function addAddon(folder) {
  const dir = fs.realpathSync.native(path.resolve(folder));
  const a = await open(dir);
  writeJson(listFile(), [...addonList().filter((x) => x.id !== a.id), { id: a.id, folder: dir }]);
  return a.id;
}

/** @param {string} id */
export function removeAddon(id) {
  const had = addonList();
  writeJson(listFile(), had.filter((x) => x.id !== id));
  return had.some((x) => x.id === id);
}

/** Load each add-on of the list. A broken one is named in `problems` and the others still load. */
export async function loadAddons() {
  const addons = [];
  const problems = [];
  for (const { id, folder } of addonList()) {
    try { addons.push(await open(folder)); } catch (e) { problems.push(`The add-on "${id}" did not load: ${String((e && /** @type {any} */ (e).message) || e).split('\n')[0].slice(0, 200)}`); }
  }
  return { addons, problems };
}
