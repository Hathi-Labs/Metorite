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
 * Control characters go, white space folds, the text is capped, and an address is masked.
 * @param {unknown} v @param {number} [n]
 */
export function plain(v, n = 120) {
  const x = v && typeof v === 'object' && !Array.isArray(v) ? /** @type {any} */ (v).untrusted_text : v;
  if (typeof x !== 'string') return '';
  return maskAddress(x.slice(0, 600).replace(/[\p{C}]/gu, ' ').replace(/\s+/g, ' ').trim().slice(0, n));
}
