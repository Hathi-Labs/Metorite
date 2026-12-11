// @ts-check
/**
 * The local server of the screen. Loopback only, one fixed address, guarded on each call (guard.mjs).
 * It serves three static files, one JSON state, and the routes of add-ons (addons.mjs).
 */
import fs from 'node:fs';
import http from 'node:http';
import { fileURLToPath } from 'node:url';
import { HOST, PORT, refusal, url } from './guard.mjs';
import { loadAddons } from './addons.mjs';
import { screenState } from './state.mjs';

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
  const server = http.createServer(async (req, res) => {
    try {
      if (refusal(req, port)) return send(res, 403, 'text/plain; charset=utf-8', 'Refused.');
      const u = new URL(req.url || '/', url(port));
      const method = req.method || 'GET';
      if (method === 'GET' && FILES[u.pathname]) return send(res, 200, FILES[u.pathname][1], web(FILES[u.pathname][0]));
      if (method === 'GET' && u.pathname === '/api/health') return sendJson(res, 200, { foreman: true, pid: process.pid });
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
  return { server, port, close: () => new Promise((r) => { server.close(() => r(undefined)); server.closeAllConnections?.(); }) };
}

/** Is a Foreman screen at this address? One loopback call, with a time limit. */
export function screenAnswers(port = PORT) {
  return new Promise((resolve) => {
    const r = http.get({ host: HOST, port, path: '/api/health', timeout: 1500, headers: { host: `${HOST}:${port}` } }, (res) => {
      let t = '';
      res.on('data', (d) => { if (t.length < 1024) t += d; });
      res.on('end', () => { try { const j = JSON.parse(t); resolve(j && j.foreman === true ? { pid: Number(j.pid) || null } : null); } catch { resolve(null); } });
    });
    r.on('timeout', () => { r.destroy(); resolve(null); });
    r.on('error', () => resolve(null));
  });
}
