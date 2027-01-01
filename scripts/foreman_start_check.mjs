// @ts-check
/**
 * Start the built Foreman one time, on a runner of GitHub (APP-5a, task 7455, metorite_forge.md §22.5, U30).
 *
 *   node scripts/foreman_start_check.mjs            the engine of this commit
 *   node scripts/foreman_start_check.mjs <app.exe>  the same, and then the Windows app, in the tray and with no window
 *
 * It takes the files from the release tool, and never from the checkout. So it starts what a machine would get.
 * ⚠️ It starts real programs, so it refuses to run anywhere but on GitHub. Fence: `tests/unit/test_foreman_release.py`.
 */
import { execFileSync, spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import readline from 'node:readline';
import { fileURLToPath } from 'node:url';
import { APP_FILE, buildRelease, readProgram } from './foreman_release.mjs';

if (process.env.GITHUB_ACTIONS !== 'true') throw new Error('This check starts Foreman, so it runs on GitHub only.');

const LIMIT_MS = 90 * 1000;
const sleep = (/** @type {number} */ ms) => new Promise((r) => setTimeout(r, ms));
const until = async (/** @type {string} */ what, /** @type {() => unknown} */ fn) => {
  for (const end = Date.now() + LIMIT_MS; Date.now() < end; await sleep(200)) if (fn()) return;
  throw new Error(`Not in time: ${what}`);
};
const freePort = () => new Promise((r) => { const s = net.createServer().listen(0, '127.0.0.1', () => { const { port } = /** @type {net.AddressInfo} */ (s.address()); s.close(() => r(port)); }); });
/** What this process starts has no window, and its current folder is outside the program (§22.5 U24). */
const quiet = { cwd: os.homedir(), windowsHide: true };

const repo = fileURLToPath(new URL('..', import.meta.url));
const commit = execFileSync('git', ['-C', repo, 'rev-parse', 'HEAD'], { encoding: 'utf8', windowsHide: true }).trim();
const exe = process.argv[2];
const app = exe ? fs.readFileSync(exe) : null;
const release = app ? buildRelease({ repo, commit, app }) : readProgram(repo, commit);
const engine = createHash('sha256').update(release.engine).digest('hex');
console.log(`Foreman ${release.version} of ${commit}: engine.json has the sha256 ${engine}`);
if (process.env.GITHUB_OUTPUT) fs.appendFileSync(process.env.GITHUB_OUTPUT, `engine=${engine}\n`);

// The folder of a machine: the files of `engine.json`, the app, and the local file that the installer writes.
const root = fs.mkdtempSync(path.join(fs.realpathSync.native(os.tmpdir()), 'foreman-start-'));
const dir = path.join(root, 'app');
for (const [name, text] of Object.entries(JSON.parse(release.engine.toString('utf8')).files)) {
  const file = path.join(dir, ...name.split('/'));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
}
const main = path.join(dir, 'foreman.mjs');
if (app) fs.writeFileSync(path.join(dir, APP_FILE), app);
fs.writeFileSync(path.join(dir, 'engine.json'), JSON.stringify({ node: process.execPath, foreman: main }));

/** Each start gets a home and a port of its own. @param {string} name @param {(env: NodeJS.ProcessEnv, home: string) => Promise<void>} body */
async function world(name, body) {
  const home = path.join(root, name);
  fs.mkdirSync(home);
  const env = { ...process.env, FOREMAN_HOME: home, FOREMAN_SCREEN_PORT: String(await freePort()) };
  try { await body(env, home); } finally {
    try { execFileSync(process.execPath, [main, 'screen', '--stop'], { ...quiet, env, timeout: 30000, stdio: 'inherit' }); } catch (e) { console.log(`The screen did not stop: ${/** @type {Error} */ (e).message}`); }
  }
}

await world('engine', async (env) => {
  const child = spawn(process.execPath, [main, 'follow'], { ...quiet, env, stdio: ['pipe', 'pipe', 'inherit'] });
  /** @type {any[]} */ const said = [];
  /** @type {number|null|undefined} */ let code;
  child.on('exit', (c) => { code = c; });
  readline.createInterface({ input: child.stdout }).on('line', (l) => said.push(JSON.parse(l)));
  try {
    // `screen` is the process id of the screen that the engine started, or 0.
    await until('a line of the engine with a screen', () => code !== undefined || said.some((s) => s.type === 'tray' && s.screen > 0));
    child.stdin.write('quit\n');
    await until('the end of the engine', () => code !== undefined);
    if (code !== 0 || said.at(-1)?.type !== 'quit') throw new Error(`The engine ended with ${code}: ${JSON.stringify(said)}`);
  } finally { child.kill(); }
  console.log('The engine started, and it ended after the word quit.');
});

if (app) await world('tray', async (env, home) => {
  const child = spawn(path.join(dir, APP_FILE), ['--tray'], { ...quiet, env, stdio: 'ignore' });
  /** @type {unknown} */ let ended;
  child.on('exit', (c) => { ended = c ?? 'a signal'; });
  child.on('error', (e) => { ended = e.message; });
  try {
    // Only the engine writes this file, and here only the app starts an engine.
    await until('the screen of the engine that the app starts', () => ended !== undefined || fs.existsSync(path.join(home, 'screen.json')));
    await sleep(10000);
    if (ended !== undefined) throw new Error(`The app ended with ${ended}.`);
  } finally { child.kill(); }
  console.log('The app started in the tray, and it started its engine.');
});

try { fs.rmSync(root, { recursive: true, force: true, maxRetries: 10, retryDelay: 500 }); } catch { /* the runner goes away */ }
