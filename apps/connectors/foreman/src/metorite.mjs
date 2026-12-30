// @ts-check
/**
 * The one file of the Foreman that uses the network. It reads Metorite over
 * MCP, and a tool that is not in READS or WRITES is refused here. It also sends the one
 * call of the Foreman, `POST /foreman/sync` (FORGE-7, metorite_forge.md §4.2).
 * Both go through `send`, which holds the one network call of the program.
 *
 * Every error is a MetoriteError with a fixed sentence. No text of a server,
 * of a run or of the token reaches a message.
 */
import { TOKEN_RE, metoriteUrl } from './connection.mjs';

/** The only tools that this program may call. Each one is a read. */
export const READS = new Set(['whoami', 'list_agent_runs', 'get_agent_run', 'get_task', 'get_project']);

/**
 * The one write over MCP (FORGE-STEER): how to reach a session that this Foreman
 * started. It changes no task and no status.
 */
export const WRITES = new Set(['report_session_reach']);

const MAX_BYTES = 8 * 1024 * 1024;
const TIMEOUT_MS = 20000;
/** The most bytes of a 401 body that Foreman reads, to find the code `revoked`. */
const MAX_REFUSAL_BYTES = 4096;
/** The wait after a report that Metorite cannot read. */
export const BAD_BODY_WAIT_S = 900;
/** The start of the one answer that a runner token gets from each other tool: `TEXT_BOX_RUNNER_ONLY` in agent_edge/tools.py. Pinned by test/forge-wire.test.mjs. */
export const RUNNER_TEXT = 'This is a runner token (the scope box:runner).';

/** The start of the refusal of a report on a run that this connection does not hold: `TEXT_REACH_NOT_YOUR_RUN` in agent_edge/tools.py. Pinned by test/forge-wire.test.mjs. */
export const NOT_YOUR_RUN_TEXT = 'That run belongs to another member or connection.';

/**
 * kind: `signin` (401), `revoked` (401 with the body `{"error":"revoked"}`, on
 * the sync only), `refused` (403), `busy` (429, or a wait that the server
 * names), `redirect`, `notyet` (404 on the map: the read is dark), `down` (no
 * network, 5xx, or an answer we cannot read), `bad_body` (400, 413 or 422 on
 * the sync: the same report gets the same answer, so the wait is long).
 */
/** Metorite does not take the token. `revoked` is final, and `later` can pass by itself. @param {string|null|undefined} kind @returns {'revoked'|'later'|null} */
export const refusedKind = (kind) => (kind === 'revoked' ? 'revoked' : kind === 'signin' || kind === 'refused' ? 'later' : null);

export class MetoriteError extends Error {
  /**
   * @param {'signin'|'revoked'|'refused'|'busy'|'redirect'|'notyet'|'down'|'bad_body'} kind @param {number} [retryAfterS]
   * @param {boolean} [ofRunner] the call used the runner token, so the sentence names its command
   */
  constructor(kind, retryAfterS, ofRunner = false) {
    const text = {
      signin: 'Metorite did not accept this machine. Sign in again. Run: foreman connect',
      revoked: 'A person revoked the token of this machine in Metorite. Run: foreman connect',
      refused: 'Metorite refused this machine. Check its token in Metorite, under Integrations, AI agents.',
      busy: 'Metorite asked this machine to wait. Foreman tries again later.',
      redirect: 'Metorite answered with another address. Foreman did not follow it.',
      notyet: 'Metorite does not show other machines yet.',
      down: 'Metorite does not answer. Foreman tries again by itself.',
      bad_body: 'Metorite did not accept the report of this machine. Foreman tries again in 15 minutes. Update Foreman if this line comes back.',
    }[kind];
    super(!ofRunner ? text : kind === 'refused' ? `${text} To save a new runner token, run: foreman connect --runner` : text.replace(/foreman connect$/, 'foreman connect --runner'));
    this.kind = kind;
    this.retryAfterS = retryAfterS;
    /** True only when Metorite said that this token is a runner token. */
    this.runner = false;
    /** True when a tool read the call and refused it. False when Metorite did not answer, is busy or did not know this machine. */
    this.answered = false;
    /** True only when the run of a report is not a run of this connection. */
    this.notYours = false;
  }
}

/** The seconds of a Retry-After header, 1 to 900, or undefined. @param {string|null} v */
function seconds(v) {
  const t = String(v ?? '').trim();
  const n = /^\d{1,9}$/.test(t) ? Number(t) : (Date.parse(t) - Date.now()) / 1000;
  return Number.isFinite(n) && n > 0 ? Math.min(900, Math.ceil(n)) : undefined;
}

/** Read a body up to a limit. @param {Response} res */
async function bodyText(res) {
  const parts = [];
  let size = 0;
  for await (const chunk of res.body ?? []) {
    size += chunk.length;
    if (size > MAX_BYTES) throw new MetoriteError('down');
    parts.push(chunk);
  }
  return Buffer.concat(parts).toString('utf8');
}

/** The message of an answer: plain JSON, or the last data line of an event stream. @param {string} text */
function message(text) {
  const t = text.trim();
  if (t.startsWith('{')) return JSON.parse(t);
  const data = t.split(/\r?\n/).filter((l) => l.startsWith('data:'));
  return JSON.parse(data[data.length - 1].slice(5));
}

/**
 * The one network call of the program: a POST to a fixed route of Metorite
 * (a GET for the one read, `map`), with no redirect and with a time limit.
 * The token goes only into the header.
 * @param {'mcp'|'sync'|'map'} route @param {string} token @param {Record<string,string>} headers @param {string} [body]
 * @returns {Promise<Response>}
 */
async function send(route, token, headers, body) {
  try {
    headers = { ...headers, Authorization: `Bearer ${token}` };
    return await fetch(metoriteUrl(route), { method: route === 'map' ? 'GET' : 'POST', redirect: 'manual', headers, body, signal: AbortSignal.timeout(TIMEOUT_MS) });
  } catch {
    throw new MetoriteError('down');
  }
}

/**
 * Throw the MetoriteError of an answer that is not a success. A 401 on the sync
 * is `revoked` only when its whole body is `{"error":"revoked"}`, the body of
 * `REVOKED` in apps/services/agent_edge/agent_edge/connector_link.py:85. Any
 * other 401 is `signin`. No body text reaches a message.
 * @param {Response} res @param {'mcp'|'sync'|'map'} route
 */
async function refuseStatus(res, route) {
  const s = res.status;
  if (s === 200 || s === 202) return;
  if (s === 401 && route === 'sync' && (await isRevoked(res))) throw new MetoriteError('revoked', undefined, true);
  await res.body?.cancel().catch(() => {});
  if (res.type === 'opaqueredirect' || (s >= 300 && s < 400)) throw new MetoriteError('redirect');
  if (s === 404 && route === 'map') throw new MetoriteError('notyet');
  if (s === 401) throw new MetoriteError('signin', undefined, route === 'sync');
  if (s === 403) throw new MetoriteError('refused', undefined, route === 'sync');
  if ((s === 400 || s === 413 || s === 422) && route === 'sync') throw new MetoriteError('bad_body', BAD_BODY_WAIT_S);
  if (s === 429) throw new MetoriteError('busy', seconds(res.headers.get('retry-after')));
  throw new MetoriteError('down', seconds(res.headers.get('retry-after')));
}

/** True when a 401 says `revoked`, and nothing else. @param {Response} res */
async function isRevoked(res) {
  try {
    const parts = [];
    let size = 0;
    for await (const chunk of res.body ?? []) {
      size += chunk.length;
      if (size > MAX_REFUSAL_BYTES) return false;
      parts.push(chunk);
    }
    const o = JSON.parse(Buffer.concat(parts).toString('utf8'));
    return Boolean(o) && typeof o === 'object' && !Array.isArray(o) && Object.keys(o).length === 1 && o.error === 'revoked';
  } catch {
    return false;
  }
}

/**
 * The sync of the Foreman for one token (FORGE-7). `sync(body)` sends one
 * report and returns the answer object of Metorite. The caller checks its keys.
 * @param {string} token
 */
export function createSyncer(token) {
  if (!TOKEN_RE.test(token)) throw new MetoriteError('signin', undefined, true);
  return {
    /** @param {Record<string, unknown>} body @returns {Promise<any>} */
    async sync(body) {
      const res = await send('sync', token, { 'Content-Type': 'application/json', Accept: 'application/json' }, JSON.stringify(body));
      await refuseStatus(res, 'sync');
      let answer;
      try { answer = JSON.parse(await bodyText(res)); } catch { throw new MetoriteError('down'); }
      if (!answer || typeof answer !== 'object' || Array.isArray(answer)) throw new MetoriteError('down');
      return answer;
    },
  };
}

/**
 * The reader of the Machines view (FORGE-W12) for one token: ONE `GET /foreman/map`.
 * The answer is `{map, machines}`. The caller reads each key as untrusted text and
 * ignores a key that it does not know. A 404 is the error `notyet` (the read is dark).
 * @param {string} token
 */
export function createMapReader(token) {
  if (!TOKEN_RE.test(token)) throw new MetoriteError('signin');
  return {
    /** @returns {Promise<{map:any,machines:any}>} */
    async read() {
      const res = await send('map', token, { Accept: 'application/json' });
      await refuseStatus(res, 'map');
      let answer;
      try { answer = JSON.parse(await bodyText(res)); } catch { throw new MetoriteError('down'); }
      if (!answer || typeof answer !== 'object' || Array.isArray(answer)) throw new MetoriteError('down');
      const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : null);
      return { map: obj(answer.map), machines: obj(answer.machines) };
    },
  };
}

/**
 * A reader of Metorite for one token. It keeps one MCP session.
 * @param {string} token
 */
export function createReader(token) {
  if (!TOKEN_RE.test(token)) throw new MetoriteError('signin');
  let session = null;
  let ready = false;
  let id = 0;

  /** One POST. Returns the answer object, or null for an empty body. */
  async function post(method, params, isNotice = false) {
    const headers = { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' };
    if (method !== 'initialize') {
      headers['MCP-Protocol-Version'] = '2025-06-18';
      if (session) headers['Mcp-Session-Id'] = session;
    }
    const body = JSON.stringify({ jsonrpc: '2.0', ...(isNotice ? {} : { id: (id += 1) }), method, ...(params ? { params } : {}) });
    const res = await send('mcp', token, headers, body);
    const s = res.status;
    if (s === 404 && session) { await res.body?.cancel().catch(() => {}); return 'gone'; }
    await refuseStatus(res, 'mcp');
    try {
      const text = await bodyText(res);
      if (method === 'initialize') {
        const sid = res.headers.get('mcp-session-id');
        session = sid && /^[\x21-\x7e]{1,512}$/.test(sid) ? sid : null;
      }
      return text.trim() ? message(text) : null;
    } catch {
      throw new MetoriteError('down');
    }
  }

  async function open() {
    session = null;
    const m = await post('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'metorite-foreman', version: '1' } });
    if (!m || typeof m !== 'object' || !m.result) throw new MetoriteError('down');
    await post('notifications/initialized', undefined, true);
    ready = true;
  }

  async function call(name, args) {
    if (!ready) await open();
    let m = await post('tools/call', { name, arguments: args });
    if (m === 'gone') { // the server ended the session: start a new one, one time
      ready = false;
      await open();
      m = await post('tools/call', { name, arguments: args });
    }
    const r = m && typeof m === 'object' ? m.result : null;
    if (!r || typeof r !== 'object') throw new MetoriteError('down');
    const body = r.structuredContent && typeof r.structuredContent === 'object' ? r.structuredContent : firstObject(r.content);
    if (r.isError) {
      const wait = body && Number.isInteger(body.retry_after) && body.retry_after > 0 ? Math.min(900, body.retry_after) : undefined;
      const error = new MetoriteError(wait ? 'busy' : 'down', wait);
      const said = Array.isArray(r.content) ? r.content[0]?.text : null;
      error.runner = typeof said === 'string' && said.startsWith(RUNNER_TEXT);
      error.answered = !wait && !(typeof said === 'string' && / is busy\. /.test(said)); // `TEXT_BUSY` of the edge
      error.notYours = typeof said === 'string' && said.startsWith(NOT_YOUR_RUN_TEXT);
      throw error;
    }
    if (!body) throw new MetoriteError('down');
    return body;
  }

  return {
    /**
     * Call one read tool. Returns the object of its result.
     * @param {string} name @param {Record<string, unknown>} [args]
     * @returns {Promise<any>}
     */
    async read(name, args = {}) {
      if (!READS.has(name)) throw new MetoriteError('refused');
      return call(name, args);
    },
    /** Call the one write tool. @param {string} name @param {Record<string, unknown>} args @returns {Promise<any>} */
    async write(name, args) {
      if (!WRITES.has(name)) throw new MetoriteError('refused');
      return call(name, args);
    },
  };
}

/** The first JSON object in the text parts of a result, or null. */
function firstObject(content) {
  for (const part of Array.isArray(content) ? content : []) {
    try {
      const o = JSON.parse(part.text);
      if (o && typeof o === 'object' && !Array.isArray(o)) return o;
    } catch { /* not JSON */ }
  }
  return null;
}
