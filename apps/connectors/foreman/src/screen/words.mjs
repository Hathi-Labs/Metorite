// @ts-check
/**
 * The words of the screen: clean text, a masked address, and the ONE helper for short dates.
 * This file uses no network and no file.
 */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/**
 * A short date or age, in words. A time in the past reads "12 min" (or "2 min ago" with `ago`).
 * A time in the future reads as a date: "18 Dec". Returns null for a value that is no time.
 * @param {string|number|null|undefined} value an ISO text or a time in ms
 * @param {number} [now] the time now, in ms
 * @param {{ago?:boolean}} [o]
 */
export function relTime(value, now = Date.now(), { ago = false } = {}) {
  const t = typeof value === 'number' ? value : typeof value === 'string' ? Date.parse(value) : NaN;
  if (!Number.isFinite(t)) return null;
  const s = (now - t) / 1000;
  if (s < -60) { const d = new Date(t); return `${d.getDate()} ${MONTHS[d.getMonth()]}`; }
  if (s < 45) return 'just now';
  const m = Math.round(s / 60);
  const n = m < 60 ? `${m} min` : s < 48 * 3600 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} d`;
  return ago ? `${n} ago` : n;
}

/** Show an address as its first letter, "...", and its domain. Any text with an "@" in a word is masked. @param {string} text */
export function maskAddress(text) {
  return text.replace(/[^\s@<>()"',;]+@[^\s@<>()"',;]+/g, (m) => `${m[0]}...${m.slice(m.indexOf('@'))}`);
}

/**
 * One value of Metorite as a short plain text: a string, or the object {untrusted_text} of the edge.
 * Control characters go, white space folds, an address is masked, and THEN the text is cut to `n`.
 * (A cut before the mask would leave the start of a local part with no "@" to find.)
 * @param {unknown} v @param {number} [n]
 */
export function plain(v, n = 120) {
  let x = v;
  if (v && typeof v === 'object' && !Array.isArray(v)) x = /** @type {any} */ (v).untrusted_text;
  if (typeof x !== 'string') return '';
  let t = x.slice(0, 2000);
  // A cut at the limit can split an address: drop the last word of a text that was cut, so that no half address stays.
  if (x.length > 2000) t = t.replace(/\S*$/, '');
  return maskAddress(t.replace(/[\p{C}]/gu, ' ').replace(/\s+/g, ' ').trim()).slice(0, n);
}

/**
 * Mask each address in each string of a value. Strings only, to a depth of 12 and at most 50000 nodes. A node beyond
 * the limits is dropped (a string reads empty), so that nothing unmasked passes. The keys `folder` (a path) and `tabs`
 * (paths that the server builds from a checked add-on id) are not masked. Nor are `setup` and `program` at the top: they
 * hold commands to copy, and a home folder can have an "@". They hold no address of a person's account.
 * @param {any} v @returns {any}
 */
export function maskDeep(v) {
  let budget = 50000;
  const go = (x, depth) => {
    budget -= 1;
    if (typeof x === 'string') return budget < 0 ? '' : maskAddress(x);
    if (!x || typeof x !== 'object') return x;
    if (depth >= 12 || budget < 0) return Array.isArray(x) ? [] : {};
    if (Array.isArray(x)) return x.map((y) => go(y, depth + 1));
    return Object.fromEntries(Object.entries(x).map(([k, y]) => [k, k === 'folder' || k === 'tabs' || (depth === 0 && (k === 'setup' || k === 'program')) ? y : go(y, depth + 1)]));
  };
  return go(v, 0);
}
