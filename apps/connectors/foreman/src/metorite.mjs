// @ts-check
/**
 * The one file of the Foreman that uses the network. It reads Metorite over
 * MCP and never writes: a tool that is not in READS is refused here.
 *
 * Every error is a MetoriteError with a fixed sentence. No text of a server,
 * of a run or of the token reaches a message.
 */
import { TOKEN_RE, metoriteUrl } from './connection.mjs';

/** The only tools that this program may call. Each one is a read. */
export const READS = new Set(['whoami', 'list_agent_runs', 'get_agent_run']);

const MAX_BYTES = 8 * 1024 * 1024;
const TIMEOUT_MS = 20000;

/**
 * kind: `signin` (401), `refused` (403), `busy` (429, or a wait that the server
 * names), `redirect`, `down` (no network, 5xx, or an answer we cannot read).
 */
export class MetoriteError extends Error {
  /** @param {'signin'|'refused'|'busy'|'redirect'|'down'} kind @param {number} [retryAfterS] */
  constructor(kind, retryAfterS) {
    super({
      signin: 'Metorite did not accept this machine. Sign in again. Run: foreman connect',
      refused: 'Metorite refused this machine. Check its token in Metorite, under Integrations, AI agents.',
      busy: 'Metorite asked this machine to wait. Foreman tries again later.',
      redirect: 'Metorite answered with another address. Foreman did not follow it.',
      down: 'Metorite does not answer. Foreman tries again by itself.',
    }[kind]);
    this.kind = kind;
    this.retryAfterS = retryAfterS;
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
    let res;
    try {
      const headers = { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' };
      if (method !== 'initialize') {
        headers['MCP-Protocol-Version'] = '2025-06-18';
        if (session) headers['Mcp-Session-Id'] = session;
      }
      const body = JSON.stringify({ jsonrpc: '2.0', ...(isNotice ? {} : { id: (id += 1) }), method, ...(params ? { params } : {}) });
      res = await fetch(metoriteUrl(), { method: 'POST', redirect: 'manual', headers, body, signal: AbortSignal.timeout(TIMEOUT_MS) });
    } catch {
      throw new MetoriteError('down');
    }
    const s = res.status;
    if (s !== 200 && s !== 202) {
      await res.body?.cancel().catch(() => {});
      if (res.type === 'opaqueredirect' || (s >= 300 && s < 400)) throw new MetoriteError('redirect');
      if (s === 401) throw new MetoriteError('signin');
      if (s === 403) throw new MetoriteError('refused');
      if (s === 429) throw new MetoriteError('busy', seconds(res.headers.get('retry-after')));
      if (s === 404 && session) return 'gone';
      throw new MetoriteError('down', seconds(res.headers.get('retry-after')));
    }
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

  return {
    /**
     * Call one read tool. Returns the object of its result.
     * @param {string} name @param {Record<string, unknown>} [args]
     * @returns {Promise<any>}
     */
    async read(name, args = {}) {
      if (!READS.has(name)) throw new MetoriteError('refused');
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
        throw new MetoriteError(wait ? 'busy' : 'down', wait);
      }
      if (!body) throw new MetoriteError('down');
      return body;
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
