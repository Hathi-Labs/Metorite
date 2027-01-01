// @ts-check
/**
 * The stored connection of this machine to Metorite: one box token, and the
 * runner token of the sync in a second file. Both are for this OS user alone. This file uses no network.
 *
 * Both files have the same rules.
 * Linux and macOS: the file has mode 0600, and a read refuses a link,
 * a second hard link, another owner or a looser mode.
 * Windows: the token in the file is encrypted with the Windows data
 * protection of this user (DPAPI, CurrentUser), through Windows PowerShell.
 * A mode has no meaning there, and an access list alone would leave the text
 * readable in a backup or a copy of the disk.
 *
 * The token is never an argument, an environment value or a part of an error.
 */
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { homeDir, readJson, testOn, writeJson } from './store.mjs';

const WIN = process.platform === 'win32';

/** The shape of a box token (`TOKEN_RE` of scripts/metorite_box_headers.sh). */
export const TOKEN_RE = /^mbt_[A-Za-z0-9_-]{43}$/;
/** The bearer of a refusal. It is never a token. With it, a CLI starts no sign-in of its own. */
export const REFUSED_BEARER = 'box-token-helper-refused';
/** Hide each text that begins like a box token. */
export const redact = (text) => String(text).replace(/mbt_[A-Za-z0-9_-]+/gi, 'mbt_[redacted]');

const METORITE_URL = 'https://mcp.metorite.com/mcp';
/**
 * The fixed paths of Metorite. `sync` is `agent_oauth.FOREMAN_SYNC_ROUTE` of
 * FORGE-4a (metorite_forge.md §4.2). `map` is the one read of the Machines view
 * (FORGE-W12): a GET on the same host as the sync. `log` is `agent_oauth.FOREMAN_LOG_ROUTE`, the work log (§23.5 D). The last four are the public files of an update of
 * Foreman (agent_edge/foreman_update.py, §22.5 U7). No path comes from input.
 */
export const ROUTES = Object.freeze({
  mcp: '/mcp', sync: '/foreman/sync', map: '/foreman/map', log: '/foreman/log',
  updatefile: '/foreman/update', updatesig: '/foreman/update.sig', updateengine: '/foreman/update/engine', updateapp: '/foreman/update/app-win32-x64',
});
/**
 * The one address of Metorite, for one fixed route. A test never gets it: it
 * can name an address on this computer only, or none.
 * @param {keyof typeof ROUTES} [route]
 */
export function metoriteUrl(route = 'mcp') {
  if (!Object.hasOwn(ROUTES, route)) throw new Error('Foreman knows no such address of Metorite.');
  if (!testOn()) return route === 'mcp' ? METORITE_URL : new URL(ROUTES[route], METORITE_URL).href;
  const other = process.env.FOREMAN_METORITE_URL || '';
  const base = /^http:\/\/127\.0\.0\.1:\d{1,5}\/[a-z]*$/.test(other) ? other : 'http://127.0.0.1:9/none';
  return route === 'mcp' ? base : new URL(ROUTES[route], base).href;
}

/** The address of the Metorite app (the pages that a person opens). A link is built from this and a checked id, never from data of a map. */
export const APP_URL = 'https://app.metorite.com';

/** In the folder of the program: what a person types for `foreman` on this machine. */
export const COMMAND_FILE = 'command.txt';

/** The page of Metorite that sets up a machine, and the one install command of each system. The same command renews Foreman. */
export const appAgentsUrl = () => `${APP_URL}/integrations?view=agents`;
export const INSTALL = Object.freeze({ posix: `bash <(curl --proto '=https' -fsSL ${APP_URL}/foreman/install.sh)`, win: `irm ${APP_URL}/foreman/install.ps1 | iex` });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
/** The link to a task in Metorite, or null when the id is not a UUID. @param {unknown} id */
export function appTaskUrl(id) {
  const t = typeof id === 'string' ? id.toLowerCase() : '';
  return UUID.test(t) ? `${APP_URL}/projects?task=${t}` : null;
}
/** The link to the page of the agents (the map) in Metorite. */
export const appMapUrl = () => `${APP_URL}/agents`;

export const NOT_CONNECTED = 'This machine is not connected to Metorite. Run: foreman connect';
const BAD_STORE = 'The saved sign-in of this machine is not safe to use or does not open. Run: foreman connect';

export const connectionFile = () => path.join(homeDir(), 'connection.json');

/**
 * The second token of a seat (FORGE-7a, metorite_forge.md §4.2): `box:runner`, for the sync of the Foreman alone.
 * It has the rules of the first one, and its own file. No job and no MCP file ever names this file.
 */
export const runnerFile = () => path.join(homeDir(), 'connection-runner.json');
export const NO_RUNNER = 'This machine has no runner token. Run: foreman connect --runner';
const BAD_RUNNER = 'The saved runner token of this machine is not safe to use or does not open. Run: foreman connect --runner';

// ---- Windows data protection ----

// Both texts are fixed. The secret goes in on stdin and comes out on stdout. The
// .NET calls (and not ConvertTo-SecureString) keep it out of the PowerShell
// module log, which can record the parameters of a cmdlet.
const PS_HEAD = "$ErrorActionPreference='Stop';[void][Reflection.Assembly]::LoadWithPartialName('System.Security');$t=[Console]::In.ReadLine();";
const PS_PROTECT = `${PS_HEAD}[Console]::Out.Write([Convert]::ToBase64String([Security.Cryptography.ProtectedData]::Protect([Text.Encoding]::UTF8.GetBytes($t),$null,'CurrentUser')))`;
const PS_UNPROTECT = `${PS_HEAD}[Console]::Out.Write([Text.Encoding]::UTF8.GetString([Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($t),$null,'CurrentUser')))`;

/**
 * Run one fixed PowerShell text. Returns its stdout, or null when it failed. It is undefined when the text did not come to
 * its end, such as at the time limit: that says nothing about the input. It never passes on an error text. A busy PC can
 * need many seconds.
 */
export function powershell(script, input, timeout = 30000) {
  const root = process.env.SystemRoot || 'C:\\Windows';
  const exe = path.join(root, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const env = {};
  for (const k of ['SystemRoot', 'windir', 'SystemDrive', 'TEMP', 'TMP', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA']) if (process.env[k]) env[k] = process.env[k];
  const r = spawnSync(exe, ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script], {
    input: `${input}\n`, env, encoding: 'utf8', shell: false, windowsHide: true, timeout, stdio: ['pipe', 'pipe', 'ignore'], maxBuffer: 1024 * 1024,
  });
  if (r.error || r.status === null) return undefined;
  return r.status === 0 && r.stdout ? r.stdout : null;
}

// ---- The store ----

/** The two fields of a sealed token, for the file of a token. @param {string} token @param {string} bad */
function sealed(token, bad) {
  if (!TOKEN_RE.test(token)) throw new Error(bad);
  let secret = token;
  if (WIN) {
    const text = powershell(PS_PROTECT, token);
    if (!text || !/^[A-Za-z0-9+/=]{40,}$/.test(text)) throw new Error('Windows could not protect the token, so Foreman did not save it. Run the command again as the same Windows user.');
    secret = text;
  }
  return { protection: WIN ? 'windows-user' : 'file-0600', secret };
}

/**
 * Save the connection of this machine. The caller has checked the token.
 * @param {{token:string,email:string,machine:string,organizationId?:string|null}} c
 */
export function saveConnection({ token, email, machine, organizationId }) {
  writeJson(connectionFile(), { version: 1, email, machine, ...(organizationId ? { organizationId } : {}), savedAt: new Date().toISOString(), ...sealed(token, BAD_STORE) });
}

/** Save the runner token. The caller has checked it. The file names no person, because nothing proves one. @param {string} token */
export function saveRunner(token) {
  writeJson(runnerFile(), { version: 1, kind: 'runner', savedAt: new Date().toISOString(), ...sealed(token, BAD_RUNNER) });
}

/**
 * Save both tokens of one setup code (FORGE-8f). The caller has checked them.
 * Both are sealed before the first change, so a Windows that cannot protect one keeps the old pair.
 * The runner token goes first: a stop between the two writes leaves a machine that is not
 * signed in. Then nothing starts an agent, and the next install asks for the code again.
 * `locked` runs the change. A caller can take a lock there and look one last time: when it throws, the old pair stays.
 * @param {{token:string,runner:string,email:string,machine:string,organizationId?:string|null,projectId?:string|null}} c
 * @param {(write:()=>void)=>void} [locked]
 */
export function savePair({ token, runner, email, machine, organizationId, projectId }, locked = (write) => write()) {
  const savedAt = new Date().toISOString();
  const second = { version: 1, kind: 'runner', savedAt, ...sealed(runner, BAD_RUNNER) };
  const first = { version: 1, email, machine, ...(organizationId ? { organizationId } : {}), ...(projectId ? { projectId } : {}), savedAt, ...sealed(token, BAD_STORE) };
  // The old two go first, so an old token never stands beside a new one. The sign-in goes before the runner token:
  // a sign-in alone can start an agent in the old way. When it does not go, the old pair stays whole.
  locked(() => {
    fs.rmSync(connectionFile(), { force: true });
    try {
      forgetRunner();
      writeJson(runnerFile(), second);
      writeJson(connectionFile(), first);
    } catch (e) { forgetConnection(); throw e; }
  });
}

/** True when a runner token is saved, also one that does not open: then the sync says so, and the old way never comes back by itself. */
export const hasRunner = () => stampOf(runnerFile()) !== null;

/** Delete the runner token alone. Returns true when there was one. */
export function forgetRunner() {
  try { fs.unlinkSync(runnerFile()); return true; } catch (e) { if (e.code === 'ENOENT') return false; throw e; }
}

/** A text that changes at each save of a file, or null with no file. @param {string} file */
function stampOf(file) {
  try { const s = fs.lstatSync(file); return `${s.mtimeMs}.${s.size}`; } catch { return null; }
}

/** The stamp of both sign-ins. It changes when a person connects, disconnects or saves a runner token. */
export const seatStamp = () => `${stampOf(connectionFile())}|${stampOf(runnerFile())}`;

/** The stamp of the runner token alone. A new one can be of another organization, and nothing here can see that. */
export const runnerStamp = () => stampOf(runnerFile());

/** The organization that `foreman connect` saved, or null for a sign-in of an older Foreman. @returns {string|null} */
export function savedOrganization() {
  const id = readJson(connectionFile(), null)?.organizationId;
  return typeof id === 'string' && UUID.test(id) ? id : null;
}

/** The project of the setup code, or null. A new sign-in replaces it. @returns {string|null} */
export function savedProject() {
  const id = readJson(connectionFile(), null)?.projectId;
  return typeof id === 'string' && UUID.test(id) ? id : null;
}

/** The connection with no secret: who, which machine, and a stamp that changes at each save. Null when there is none. */
export function connectionInfo() {
  const file = connectionFile();
  const stamp = stampOf(file);
  if (stamp === null) return null;
  const c = readJson(file, null);
  if (!c || typeof c.email !== 'string' || typeof c.machine !== 'string') return { email: '', machine: '', stamp };
  return { email: c.email, machine: c.machine, stamp };
}

/** Read a file that only this user may hold. One open descriptor serves each check and the read. */
function readPrivate(file) {
  if (fs.lstatSync(file).isSymbolicLink()) throw new Error(BAD_STORE);
  const fd = fs.openSync(file, fs.constants.O_RDONLY | (WIN ? 0 : fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK));
  try {
    const s = fs.fstatSync(fd);
    const safe = s.isFile() && s.size < 64 * 1024 && (WIN || ((s.mode & 0o777) === 0o600 && s.nlink === 1 && s.uid === process.getuid?.()));
    if (!safe) throw new Error(BAD_STORE);
    return fs.readFileSync(fd, 'utf8');
  } finally { fs.closeSync(fd); }
}

/**
 * Read the token. Throws one fixed sentence when there is none, or when the file is not safe.
 * @param {string} [file] @param {number} [timeoutMs] how long Windows may take to open it
 * @returns {string}
 */
export function loadToken(file = connectionFile(), timeoutMs = 30000) {
  return openToken(file, timeoutMs, undefined, NOT_CONNECTED, BAD_STORE);
}

/** Read the runner token, with the same checks. @returns {string} */
export const loadRunner = () => openToken(runnerFile(), 30000, 'runner', NO_RUNNER, BAD_RUNNER);

/** The one reader of both files. A file of the other kind does not open. */
function openToken(file, timeoutMs, kind, none, bad) {
  if (!fs.existsSync(file)) throw new Error(none);
  let token = null;
  try {
    const c = JSON.parse(readPrivate(file));
    if (c.kind !== kind) throw new Error(bad);
    const secret = c && typeof c.secret === 'string' ? c.secret : '';
    if (WIN) token = /^[A-Za-z0-9+/=]{40,}$/.test(secret) ? powershell(PS_UNPROTECT, secret, timeoutMs) : null;
    else token = secret;
  } catch { token = null; }
  // The same sentence, with a mark for a caller that must not read a slow PC as a bad file.
  if (token === undefined) throw Object.assign(new Error(bad), { slow: true });
  if (!token || !TOKEN_RE.test(token)) throw new Error(bad);
  return token;
}

/** Delete both saved tokens. Returns true when there was one. A failure on one file does not keep the other. */
export function forgetConnection() {
  let had = false;
  let failed = null;
  for (const file of [connectionFile(), runnerFile()]) { // the sign-in first: alone, it can start an agent in the old way
    try { fs.unlinkSync(file); had = true; } catch (e) { if (e.code !== 'ENOENT') failed = e; }
  }
  if (failed) throw failed;
  return had;
}

// ---- The MCP configuration of one job ----

const HEADERS = path.join(path.dirname(fileURLToPath(import.meta.url)), 'headers.mjs');

/** One path as a quoted word that cmd.exe and a POSIX shell read the same way. */
function quoted(p) {
  if (/["$`%!\r\n\0]/.test(p) || (!WIN && p.includes('\\')) || !path.isAbsolute(p)) {
    throw new Error('A folder name on this machine has a character that the sign-in helper cannot use. Move Foreman, or set FOREMAN_HOME to a folder with a plain name.');
  }
  return `"${p}"`;
}

/**
 * The MCP file of one job. It holds no token. It names a command that prints
 * the header, and the CLI runs that command when it connects.
 */
export function mcpConfig() {
  return {
    mcpServers: {
      metorite: { type: 'http', url: metoriteUrl(), headersHelper: [process.execPath, HEADERS, path.resolve(connectionFile())].map(quoted).join(' ') },
    },
  };
}
