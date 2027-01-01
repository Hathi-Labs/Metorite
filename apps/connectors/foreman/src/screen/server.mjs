// @ts-check
/**
 * The local server of the screen. Loopback only, one fixed address, guarded on each call (guard.mjs).
 * It serves four static files, one JSON state, and the routes of add-ons (addons.mjs).
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import { fileURLToPath } from 'node:url';
import { HOST, PORT, refusal, url } from './guard.mjs';
import { loadAddons } from './addons.mjs';
import { screenState } from './state.mjs';
import { trayOf } from './tray.mjs';
import { maskDeep } from './words.mjs';
import { createFeed, defaultMapReader } from './machines.mjs';
import { connectionInfo } from '../connection.mjs';
import { homeDir, readJson, writeJson } from '../store.mjs';

/** The file that only this person reads: the pid and the secret of the running screen. */
export const screenFile = () => path.join(homeDir(), 'screen.json');
/** A command stopped the screen. The app then starts no new one for a while, because an update can be at work. */
const restFile = () => path.join(homeDir(), 'screen-stopped.json');
const REST_MS = 5 * 60000;
/** The time of the last stop, or null. Each stop writes a new one, and nothing removes it. @returns {number|null} */
export const stoppedAt = () => readJson(restFile(), null)?.at ?? null;
/** The last stop of this program itself. @type {number|null} */ let own = null;
export const ownStop = () => own;
export const restScreen = () => { const at = Date.now(); try { writeJson(restFile(), { at }); own = at; } catch { own = stoppedAt(); /* disk */ } };
export const screenRests = (now = Date.now()) => { const f = readJson(restFile(), null); return Boolean(f && Number.isFinite(f.at) && f.at <= now && now - f.at < REST_MS && readJson(screenFile(), null)?.after !== f.at); };
/**
 * Did a stop come after the start of a screen? `at` is the last stop, and `before` is the last one that the starter knew.
 * A start at sign-in knows none (undefined), so the time `born` of the process counts. A mark of the future is of a clock that went back.
 * @param {number|null} at @param {number|null|undefined} before @param {number} [born] @param {number} [now]
 */
export const stoppedSince = (at, before, born = performance.timeOrigin, now = Date.now()) => at !== null && (before === undefined ? at > born && at <= now : at !== before);
const COOKIE = 'foreman_screen';
const cookieOf = (req) => { const m = new RegExp(`(?:^|;\\s*)${COOKIE}=([A-Za-z0-9_-]{20,64})`).exec(String(req.headers.cookie || '')); return m ? m[1] : null; };
const same = (a, b) => { const x = Buffer.from(String(a)); const y = Buffer.from(String(b)); return x.length === y.length && crypto.timingSafeEqual(x, y); };

const web = (n) => fs.readFileSync(fileURLToPath(new URL(`./web/${n}`, import.meta.url)));
const FILES = { '/': ['index.html', 'text/html; charset=utf-8'], '/screen.css': ['screen.css', 'text/css; charset=utf-8'], '/screen.js': ['screen.js', 'text/javascript; charset=utf-8'], '/icon.svg': ['icon.svg', 'image/svg+xml'] };
const HEAD = {
  'cache-control': 'no-store', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'x-frame-options': 'SAMEORIGIN',
  'content-security-policy': "default-src 'self'; img-src 'self' data:; frame-ancestors 'self'; base-uri 'none'; form-action 'self'",
};
const MAX_BODY = 64 * 1024;

/** @param {http.ServerResponse} res @param {Record<string,string>} [extra] */
const send = (res, status, type, body, extra = {}) => { res.writeHead(status, { ...HEAD, ...extra, 'content-type': type }); res.end(body); };

/**
 * The page of the bare address (FORGE-W12, task 6153): a person who types the address with no cookie gets a short
 * help in the one look, with the status 403 as before. The page holds the one stylesheet inline, because the
 * stylesheet route needs a cookie. THE ONE CHANGE OF THE CSP: this one answer says `style-src 'sha256-...'` (the hash
 * of that inline text) and `default-src 'none'`, so nothing else loads, and no script runs.
 */
function barePage() {
  const css = web('screen.css').toString('utf8');
  const hash = crypto.createHash('sha256').update(css).digest('base64');
  const html = `<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Metorite Foreman</title><style>${css}</style></head>\n<body><main class="bare"><h1>Metorite Foreman</h1><p>Open Metorite Foreman from the Start menu or the desktop, or run <code>foreman open</code> in a terminal.</p></main></body></html>\n`;
  return { html, csp: `default-src 'none'; style-src 'sha256-${hash}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'` };
}
const sendJson = (res, status, o) => send(res, status, 'application/json; charset=utf-8', JSON.stringify(o));

/** @param {http.IncomingMessage} req */
function readBody(req) {
  return new Promise((resolve, reject) => {
    let n = 0; const parts = [];
    req.on('data', (c) => { n += c.length; if (n > MAX_BODY) { reject(new Error('too big')); req.destroy(); } else parts.push(c); });
    req.on('end', () => resolve(Buffer.concat(parts).toString('utf8')));
    req.on('error', reject);
  });
}

/**
 * `before` is the last stop that the starter of this screen knew (`stoppedSince`).
 * @param {{port?:number,before?:number|null,addons?:any[],mapReader?:()=>Promise<{map:any,machines:any}>}} [o] `mapReader` replaces the one read of Metorite (a test or a capture serves fixture data)
 * @returns {Promise<{server:http.Server,port:number,close:()=>Promise<void>}>}
 */
export async function startScreen(o = {}) {
  const want = o.port ?? PORT;
  const loaded = o.addons ? { addons: o.addons, problems: [] } : await loadAddons();
  const addons = loaded.addons;
  const feed = createFeed({ read: o.mapReader || defaultMapReader() });
  let port = want;
  // Another OS user of this machine can reach the loopback port too. So a call needs a cookie, and only the
  // person who can read screen.json (mode 0600) can get one: through a one-time code, from `foreman open`.
  const secret = crypto.randomBytes(24).toString('base64url');
  const sessions = new Set();
  const codes = new Map();
  const newCode = () => { const c = crypto.randomBytes(18).toString('base64url'); codes.set(c, Date.now() + 60000); for (const [k, t] of codes) if (t < Date.now()) codes.delete(k); return c; };
  const server = http.createServer(async (req, res) => {
    try {
      if (refusal(req, port)) return send(res, 403, 'text/plain; charset=utf-8', 'Refused.');
      const u = new URL(req.url || '/', url(port));
      const method = req.method || 'GET';
      if (method === 'GET' && u.pathname === '/api/health') return sendJson(res, 200, { foreman: true });
      if (method === 'POST' && u.pathname === '/api/launch') {
        // A call of `foreman open`: it proves that it can read screen.json, and it gets a code that works one time.
        if (!same(req.headers['x-foreman-secret'] || '', secret)) return send(res, 403, 'text/plain; charset=utf-8', 'Refused.');
        return sendJson(res, 200, { code: newCode() });
      }
      if (method === 'GET' && u.pathname === '/' && u.searchParams.has('c')) {
        const c = u.searchParams.get('c') || '';
        const ok = codes.has(c) && /** @type {number} */ (codes.get(c)) >= Date.now();
        codes.delete(c);
        if (!ok) return send(res, 403, 'text/plain; charset=utf-8', 'This link is used or old. Run: foreman open');
        const id = crypto.randomBytes(24).toString('base64url');
        if (sessions.size > 20) sessions.clear();
        sessions.add(id);
        res.writeHead(302, { ...HEAD, location: '/', 'set-cookie': `${COOKIE}=${id}; HttpOnly; SameSite=Strict; Path=/` });
        return res.end();
      }
      const mine = cookieOf(req);
      if (!mine || !sessions.has(mine)) {
        if (method === 'GET' && u.pathname === '/') { const b = barePage(); return send(res, 403, 'text/html; charset=utf-8', b.html, { 'content-security-policy': b.csp }); }
        return send(res, 403, 'text/plain; charset=utf-8', 'Open the screen with: foreman open');
      }
      if (method === 'GET' && FILES[u.pathname]) return send(res, 200, FILES[u.pathname][1], web(FILES[u.pathname][0]));
      if (method === 'GET' && (u.pathname === '/api/state' || u.pathname === '/api/tray')) {
        const quiet = u.pathname === '/api/tray';
        const st = await screenState(addons, { quiet });
        const c = connectionInfo();
        const machines = feed.snapshot(c ? { machine: c.machine, email: c.email, stamp: c.stamp } : null, { account: st.account, maxRunning: st.maxRunning, running: st.running, jobs: st.here });
        if (quiet) return sendJson(res, 200, maskDeep(trayOf({ ...st, machines })));
        // ONE pass masks each address in each string of the final object.
        return sendJson(res, 200, maskDeep({ ...st, machines, problems: loaded.problems }));
      }
      const m = /^\/addon\/([a-z][a-z0-9-]{0,30})(\/.*)?$/.exec(u.pathname);
      if (m && (method === 'GET' || method === 'POST')) {
        const a = addons.find((x) => x.id === m[1]);
        const fn = a && a.routes[`${method} ${m[2] || '/'}`];
        if (!fn) return send(res, 404, 'text/plain; charset=utf-8', 'Not found.');
        const body = method === 'POST' ? await readBody(req) : '';
        let json = null; try { json = body ? JSON.parse(body) : null; } catch { return send(res, 400, 'text/plain; charset=utf-8', 'Bad JSON.'); }
        const r = await fn({ method, path: m[2] || '/', query: Object.fromEntries(u.searchParams), body: json });
        if (r && r.json !== undefined) return sendJson(res, r.status || 200, r.json);
        return send(res, (r && r.status) || 200, (r && r.type) || 'text/html; charset=utf-8', (r && r.body) ?? '');
      }
      return send(res, 404, 'text/plain; charset=utf-8', 'Not found.');
    } catch {
      if (!res.headersSent) send(res, 500, 'text/plain; charset=utf-8', 'The screen could not answer.'); else res.destroy();
    }
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(want, HOST, () => resolve(null)); });
  port = /** @type {any} */ (server.address()).port;
  const close = () => new Promise((r) => { try { if (o.port === undefined && readJson(screenFile(), {}).pid === process.pid) fs.unlinkSync(screenFile()); } catch { /* gone */ } server.close(() => r(undefined)); server.closeAllConnections?.(); });
  if (o.port === undefined) {
    // A stop writes its mark and then looks for the file. This writes the file and then looks for the mark. So one of the two sees
    // the other, and no screen of before a stop stays. `after` is the stop that this screen came after: it ends the rest.
    writeJson(screenFile(), { pid: process.pid, secret, port, after: stoppedAt() });
    if (stoppedSince(stoppedAt(), o.before)) { await close(); throw Object.assign(new Error('A stop came while the Foreman screen started, so it ended.'), { code: 'STOPPED' }); }
  }
  return { server, port, newCode, close };
}

// Each call has its own connection (`agent: false`). A busy screen closes a reused one, and that reads as "no screen".

/** Does a Foreman screen answer at this address? One loopback call. Null when something is there and gives no answer in time. @returns {Promise<boolean|null>} */
export function screenAnswers(port = PORT, ms = 1500) {
  return new Promise((resolve) => {
    const r = http.get({ host: HOST, port, path: '/api/health', agent: false, timeout: ms, headers: { host: `${HOST}:${port}` } }, (res) => {
      let t = '';
      res.on('data', (d) => { if (t.length < 1024) t += d; });
      res.on('end', () => { try { resolve(JSON.parse(t).foreman === true); } catch { resolve(false); } });
    });
    r.on('timeout', () => { resolve(null); r.destroy(); });
    r.on('error', () => resolve(false));
  });
}

/** What screen.json says, when its pid lives. The pid can be another program: only an answer to the secret proves the screen. */
export function savedScreen(port = PORT) {
  const f = readJson(screenFile(), null);
  if (!f || !Number.isInteger(f.pid) || f.pid <= 1 || typeof f.secret !== 'string' || f.port !== port) return null;
  try { process.kill(f.pid, 0); } catch (e) { if (!e || /** @type {any} */ (e).code !== 'EPERM') return null; }
  return f;
}

/** The running screen of THIS person: the pid and the secret. Null when none runs, when it is busy, or when the file lies. */
export async function ownScreen(port = PORT) {
  const f = savedScreen(port);
  return f && (await screenAnswers(port)) ? f : null;
}

/** Ask the own screen for a code that opens the page one time. Null when it refuses, and undefined with no answer in time. */
export function launchCode(f, ms = 3000) {
  return new Promise((resolve) => {
    const o = `http://${HOST}:${f.port}`;
    const r = http.request({ host: HOST, port: f.port, path: '/api/launch', agent: false, method: 'POST', timeout: ms, headers: { host: `${HOST}:${f.port}`, origin: o, 'content-type': 'application/json', 'x-foreman-secret': f.secret, 'content-length': 0 } }, (res) => {
      let t = ''; res.on('data', (d) => { if (t.length < 1024) t += d; });
      res.on('end', () => { try { const c = JSON.parse(t).code; resolve(typeof c === 'string' ? c : null); } catch { resolve(null); } });
    });
    r.on('timeout', () => { resolve(undefined); r.destroy(); });
    r.on('error', () => resolve(null));
    r.end();
  });
}

/**
 * One GET of the own screen, for `foreman follow`. Loopback only, and no redirect is followed.
 * @param {string} path @param {Record<string,string>} headers @returns {Promise<{status:number,headers:http.IncomingHttpHeaders,text:string}|null>}
 */
function look(path, headers, ms) {
  return new Promise((resolve) => {
    const r = http.get({ host: HOST, port: PORT, path, agent: false, timeout: ms, headers: { host: `${HOST}:${PORT}`, ...headers } }, (res) => {
      let t = '';
      res.on('data', (d) => { if (t.length < MAX_BODY) t += d; });
      res.on('end', () => resolve({ status: res.statusCode || 0, headers: res.headers, text: t }));
      res.on('error', () => resolve(null));
    });
    r.on('timeout', () => { resolve(null); r.destroy(); });
    r.on('error', () => resolve(null));
  });
}

/** Use a one-time code. Returns the cookie of the visit, or null. @param {string} code */
export async function visit(code) {
  const r = await look(`/?c=${encodeURIComponent(code)}`, {}, 5000);
  const c = r && r.status === 302 ? String(r.headers['set-cookie'] || '').split(';')[0] : '';
  return c.startsWith(`${COOKIE}=`) ? c : null;
}

/** What the tray shows. Null with no answer. The account check of Claude Code can take 15 seconds. @param {string} cookie */
export async function readTray(cookie) {
  const r = await look('/api/tray', { cookie }, 25000);
  if (!r) return null;
  let json = null; try { json = JSON.parse(r.text); } catch { /* a refusal is plain text */ }
  return { status: r.status, json };
}
