// @ts-check
/**
 * The guard of the screen. One fixed loopback address, and a check of Host and Origin on each call.
 * A web page of another origin cannot read or call the screen, and a rebinding of a name to this address fails on Host.
 */
export const HOST = '127.0.0.1';
export const PORT = Number(process.env.FOREMAN_SCREEN_PORT) || 47821;

/** The two names of the one address. */
export const names = (port = PORT) => [`${HOST}:${port}`, `localhost:${port}`];
export const origins = (port = PORT) => names(port).map((n) => `http://${n}`);
export const url = (port = PORT) => `http://${HOST}:${port}/`;

/**
 * Say why a call is refused, or null when it passes.
 * @param {{method?:string,headers:Record<string,string|string[]|undefined>,socket?:{remoteAddress?:string}}} req
 * @param {number} [port]
 */
export function refusal(req, port = PORT) {
  const h = req.headers;
  const one = (k) => (typeof h[k] === 'string' ? /** @type {string} */ (h[k]) : undefined);
  const remote = req.socket && req.socket.remoteAddress;
  if (remote && !/^(127\.|::1$|::ffff:127\.)/.test(remote)) return 'not loopback';
  const host = one('host');
  if (!host || !names(port).includes(host.toLowerCase())) return 'bad host';
  const origin = one('origin');
  const method = req.method || 'GET';
  const safe = method === 'GET' || method === 'HEAD';
  if (origin !== undefined && !origins(port).includes(origin.toLowerCase())) return 'bad origin';
  // A call that changes something must carry the own origin, and must not be a plain form post.
  if (!safe) {
    if (origin === undefined) return 'no origin';
    if (!/^application\/json\b/i.test(one('content-type') || '')) return 'not json';
  }
  const site = one('sec-fetch-site');
  if (site !== undefined && site !== 'same-origin' && site !== 'none') return 'cross site';
  return null;
}
