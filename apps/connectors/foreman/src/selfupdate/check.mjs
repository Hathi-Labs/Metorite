// @ts-check
/**
 * The checks of an update of Foreman (APP-4a, metorite_forge.md §21.5, U1 to U6).
 *
 * The scheme is the one of LNK-5 (`tally_bridge/update/verify.py`). The signature comes first, over the exact bytes,
 * and nothing of the file is read before it holds. Then come the product, the version and the files.
 * Nothing here reads the network, the disk, the clock or a setting, and nothing here changes a file.
 */
import crypto from 'node:crypto';

export const MAX_MANIFEST_BYTES = 256 * 1024;
export const MAX_FILE_BYTES = 128 * 1024 * 1024;
const MAX_FILES = 1000;
const SIGNATURE_BYTES = 64;
const PRODUCT = 'foreman';
/** The DER bytes that go before the 32 raw bytes of an Ed25519 public key. */
const SPKI = Buffer.from('302a300506032b6570032100', 'hex');

const VERSION = /^(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})$/;
const DATE = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/;
const SHA256 = /^[0-9a-f]{64}$/;
const PLATFORM = /^(any|(win32|darwin|linux)-(x64|arm64))$/;
/** Plain names with "/" between them. No name starts or ends with a dot, so "..", "a." and ".git" do not pass. */
const FILE = /^\w([\w.-]*\w)?(\/\w([\w.-]*\w)?)*$/;
/** Windows opens a device for these names, with any ending. */
const DEVICE = /(^|\/)(con|prn|aux|nul|com\d|lpt\d)(\.|\/|$)/i;

/** An update that Foreman must not take. `reason` is a fixed code, and the text holds no part of the file. */
export class UpdateRefused extends Error {
  /** @param {'bad_key'|'bad_signature'|'bad_manifest'|'other_product'|'downgrade'|'replay'|'refused_version'|'old_node'|'bad_files'} reason */
  constructor(reason) { super(`The update was refused: ${reason}`); this.reason = reason; }
}

/** @typedef {{platform: string, path: string, size: number, sha256: string}} UpdateFile */
/** @typedef {{version: string, date: string, files: UpdateFile[]}} Offer */

/** The keys, or null for an empty list (updates off). One bad key refuses all: a typing error must not pass in silence. @param {readonly string[]} list */
export function readKeys(list) {
  if (!Array.isArray(list) || list.length > 2 || !list.every((k) => typeof k === 'string' && /^[0-9a-f]{64}$/.test(k))) throw new UpdateRefused('bad_key');
  if (!list.length) return null;
  try { return list.map((k) => crypto.createPublicKey({ key: Buffer.concat([SPKI, Buffer.from(k, 'hex')]), format: 'der', type: 'spki' })); } catch { throw new UpdateRefused('bad_key'); }
}

/** @param {unknown} text @returns {[number, number, number]} */
function version(text) {
  const m = typeof text === 'string' ? VERSION.exec(text) : null;
  if (!m) throw new UpdateRefused('bad_manifest');
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

/** Below 0 when `a` is older than `b`. @param {string} a @param {string} b */
export function compareVersions(a, b) {
  const x = version(a); const y = version(b);
  return x[0] - y[0] || x[1] - y[1] || x[2] - y[2];
}

/**
 * The offer of an update file that passes each check, or null when it names the version that runs now.
 * @param {Buffer} manifest @param {Buffer} signature
 * @param {{keys: crypto.KeyObject[], current: string, floor?: string|null, refused?: readonly string[], platform: string, node: string}} o
 *   `floor` is the highest version that this machine verified. `refused` holds each version that came back to the old one.
 * @returns {Offer|null}
 */
export function checkUpdate(manifest, signature, { keys, current, floor = null, refused = [], platform, node }) {
  if (manifest.length > MAX_MANIFEST_BYTES) throw new UpdateRefused('bad_manifest');
  if (signature.length !== SIGNATURE_BYTES || !keys.some((k) => crypto.verify(null, manifest, k, signature))) throw new UpdateRefused('bad_signature');
  const offer = readManifest(manifest);
  if (compareVersions(offer.version, current) < 0) throw new UpdateRefused('downgrade');
  if (floor && compareVersions(offer.version, floor) < 0) throw new UpdateRefused('replay');
  if (compareVersions(offer.version, current) === 0) return null;
  if (refused.includes(offer.version)) throw new UpdateRefused('refused_version');
  if (Number.parseInt(node, 10) < offer.node) throw new UpdateRefused('old_node');
  return { version: offer.version, date: offer.date, files: offer.files.filter((f) => f.platform === 'any' || f.platform === platform) };
}

/** @param {Buffer} manifest @returns {Offer & {node: number}} */
function readManifest(manifest) {
  const bad = () => new UpdateRefused('bad_manifest');
  let body;
  try { body = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(manifest)); } catch { throw bad(); }
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw bad();
  if (body.product !== PRODUCT) throw new UpdateRefused('other_product');
  version(body.version);
  if (typeof body.date !== 'string' || !DATE.test(body.date) || Number.isNaN(Date.parse(body.date))) throw bad();
  if (!Number.isInteger(body.node) || body.node < 1) throw bad();
  if (!Array.isArray(body.files) || body.files.length > MAX_FILES) throw bad();
  const seen = new Set();
  const files = body.files.map((/** @type {any} */ f) => {
    if (!f || typeof f !== 'object' || typeof f.platform !== 'string' || !PLATFORM.test(f.platform)) throw bad();
    if (typeof f.path !== 'string' || f.path.length > 200 || !FILE.test(f.path) || DEVICE.test(f.path)) throw bad();
    if (!Number.isInteger(f.size) || f.size < 0 || f.size > MAX_FILE_BYTES || typeof f.sha256 !== 'string' || !SHA256.test(f.sha256)) throw bad();
    // Windows and macOS see "A" and "a" as one file, so the second would replace the first.
    const key = `${f.platform} ${f.path.toLowerCase()}`;
    if (seen.has(key) || (f.platform !== 'any' && seen.has(`any ${f.path.toLowerCase()}`))) throw bad();
    seen.add(key);
    return { platform: f.platform, path: f.path, size: f.size, sha256: f.sha256 };
  });
  for (const f of files) if (f.platform !== 'any' && seen.has(`any ${f.path.toLowerCase()}`)) throw bad();
  for (const need of ['foreman.mjs', 'package.json']) if (!files.some((/** @type {UpdateFile} */ f) => f.platform === 'any' && f.path === need)) throw bad();
  return { version: body.version, date: body.date, node: body.node, files };
}

/**
 * The downloaded files are the files of the offer: each one is there, with its size and its sha256, and no other is.
 * The new program must also say the version of the offer, or a machine would take the same update again and again.
 * @param {Offer} offer @param {Map<string, Buffer>} got
 */
export function checkFiles(offer, got) {
  const bad = () => new UpdateRefused('bad_files');
  if (got.size !== offer.files.length) throw bad();
  for (const f of offer.files) {
    const bytes = got.get(f.path);
    if (!bytes || bytes.length !== f.size || crypto.createHash('sha256').update(bytes).digest('hex') !== f.sha256) throw bad();
  }
  let said;
  try { said = JSON.parse(String(got.get('package.json'))).version; } catch { throw bad(); }
  if (said !== offer.version) throw bad();
}
