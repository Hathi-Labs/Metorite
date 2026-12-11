// @ts-check
/**
 * The local server of the screen. Loopback only, one fixed address, guarded on each call (guard.mjs).
 * It serves three static files, one JSON state, and the routes of add-ons (addons.mjs).
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import { fileURLToPath } from 'node:url';
import { HOST, PORT, refusal, url } from './guard.mjs';
import { loadAddons } from './addons.mjs';
import { screenState } from './state.mjs';
import { homeDir, readJson, writeJson } from '../store.mjs';

/** The file that only this person reads: the pid and the secret of the running screen. */
export const screenFile = () => path.join(homeDir(), 'screen.json');
const COOKIE = 'foreman_screen';
const cookieOf = (req) => { const m = new RegExp(`(?:^|;\\s*)${COOKIE}=([A-Za-z0-9_-]{20,64})`).exec(String(req.headers.cookie || '')); return m ? m[1] : null; };
const same = (a, b) => { const x = Buffer.from(String(a)); const y = Buffer.from(String(b)); return x.length === y.length && crypto.timingSafeEqual(x, y); };

const web = (n) => fs.readFileSync(fileURLToPath(new URL(`./web/${n}`, import.meta.url)));
const FILES = { '/': ['index.html', 'text/html; charset=utf-8'], '/screen.css': ['screen.css', 'text/css; charset=utf-8'], '/screen.js': ['screen.js', 'text/javascript; charset=utf-8'] };
const HEAD = {
  'cache-control': 'no-store', 'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'x-frame-options': 'SAMEORIGIN',
  'content-security-policy': "default-src 'self'; img-src 'self' data:; frame-ancestors 'self'; base-uri 'none'; form-action 'self'",
};
const MAX_BODY = 64 * 1024;

/** @param {http.ServerResponse} res */
const send = (res, status, type, body) => { res.writeHead(status, { ...HEAD, 'content-type': type }); res.end(body); };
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
 * @param {{port?:number,addons?:any[]}} [o]
 * @returns {Promise<{server:http.Server,port:number,close:()=>Promise<void>}>}
 */
export async function startScreen(o = {}) {
  const want = o.port ?? PORT;
  const loaded = o.addons ? { addons: o.addons, problems: [] } : await loadAddons();
  const addons = loaded.addons;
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
      if (!mine || !sessions.has(mine)) return send(res, 403, 'text/plain; charset=utf-8', 'Open the screen with: foreman open');
      if (method === 'GET' && FILES[u.pathname]) return send(res, 200, FILES[u.pathname][1], web(FILES[u.pathname][0]));
      if (method === 'GET' && u.pathname === '/api/state') return sendJson(res, 200, { ...(await screenState(addons)), problems: loaded.problems });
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
  if (o.port === undefined) writeJson(screenFile(), { pid: process.pid, secret, port });
  const close = () => new Promise((r) => { try { if (o.port === undefined && readJson(screenFile(), {}).pid === process.pid) fs.unlinkSync(screenFile()); } catch { /* gone */ } server.close(() => r(undefined)); server.closeAllConnections?.(); });
  return { server, port, newCode, close };
}

/** Does a Foreman screen answer at this address? One loopback call, with a time limit. */
export function screenAnswers(port = PORT) {
  return new Promise((resolve) => {
    const r = http.get({ host: HOST, port, path: '/api/health', timeout: 1500, headers: { host: `${HOST}:${port}` } }, (res) => {
      let t = '';
      res.on('data', (d) => { if (t.length < 1024) t += d; });
      res.on('end', () => { try { resolve(JSON.parse(t).foreman === true); } catch { resolve(false); } });
    });
    r.on('timeout', () => { r.destroy(); resolve(false); });
    r.on('error', () => resolve(false));
  });
}

/** The running screen of THIS person, from screen.json: the pid and the secret. Null when none runs or the file lies. */
export async function ownScreen(port = PORT) {
  const f = readJson(screenFile(), null);
  if (!f || !Number.isInteger(f.pid) || f.pid <= 1 || typeof f.secret !== 'string' || f.port !== port) return null;
  try { process.kill(f.pid, 0); } catch (e) { if (!e || /** @type {any} */ (e).code !== 'EPERM') return null; }
  return (await screenAnswers(port)) ? f : null;
}

/** Ask the own screen for a code that opens the page one time. */
export function launchCode(f) {
  return new Promise((resolve) => {
    const o = `http://${HOST}:${f.port}`;
    const r = http.request({ host: HOST, port: f.port, path: '/api/launch', method: 'POST', timeout: 3000, headers: { host: `${HOST}:${f.port}`, origin: o, 'content-type': 'application/json', 'x-foreman-secret': f.secret, 'content-length': 0 } }, (res) => {
      let t = ''; res.on('data', (d) => { if (t.length < 1024) t += d; });
      res.on('end', () => { try { const c = JSON.parse(t).code; resolve(typeof c === 'string' ? c : null); } catch { resolve(null); } });
    });
    r.on('timeout', () => { r.destroy(); resolve(null); });
    r.on('error', () => resolve(null));
    r.end();
  });
}
