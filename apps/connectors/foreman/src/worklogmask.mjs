// @ts-check
/**
 * The mask of the work log (SRV-5b, metorite_forge.md §23.5 C). It takes what the agent
 * said, and it gives one line that may leave this machine, or null.
 *
 * ⚠️ A PORT. `packages/acb_common/acb_common/secret_shapes.py` (`mask_secrets`,
 * `REDACTION_BEARER`, `REDACTION_SHAPES`, `_is_pair_name`) and `scrub_text` of
 * `tool_refusals.py` are the source. The server runs them again on each text. The cases of
 * `tests/fixtures/work_log_mask_cases.json` go through both, so a difference fails.
 *
 * Python has a possessive repeat and JavaScript has none. `atom` gives the same: a lookahead
 * never gives back a character, and the back reference then takes what it found. So no
 * pattern here goes back into a long run. Fence: the hostile texts of worklogmask.test.mjs.
 *
 * Node 20.0 has no inline flag, and a group name may stand one time in a pattern. So each
 * part that stands two times is a function, and it makes new names.
 */
import os from 'node:os';

/** The bounds of §23.5 C. */
export const SAID_MAX = 1000;
export const TEXT_MAX_BYTES = 64 * 1024;
const ENV_MIN = 8;

const SECRET = '<secret removed>';
const PATH = '<path removed>';
const CODE = '[code removed]';

let names = 0;
/** An atomic group. @param {string} src */
const atom = (src) => { names += 1; return `(?=(?<a${names}>${src}))\\k<a${names}>`; };
/** `\w` and `\b` of Python read each letter of Unicode. */
const W = '\\p{L}\\p{N}_';

// ---- Hidden characters: `reply_card.is_invisible_char` and `foreman_log._clean` ----

const HIDDEN = /(?![\n\r\t])[\p{C}\u{AD}\u{34F}\u{61C}\u{115F}\u{1160}\u{17B4}\u{17B5}\u{180B}-\u{180F}\u{200B}-\u{200F}\u{202A}-\u{202E}\u{2060}-\u{206F}\u{2800}\u{3164}\u{FE00}-\u{FE0F}\u{FEFF}\u{FFA0}\u{FFF0}-\u{FFF8}\u{1BCA0}-\u{1BCA3}\u{1D159}\u{1D173}-\u{1D17A}\u{E0000}-\u{E0FFF}]/gu;
/** @param {string} t */
const seen = (t) => t.replace(/[\u2028\u2029]/g, '\n').replace(HIDDEN, '');

// ---- The shapes of `secret_shapes.py` ----

const MARKER = '<(?:(?:secret|link|address|path) removed|redacted|secret)>';
const ANY_MARKER = `(?:${MARKER}|\\(secret\\)|\\[redacted\\]|\\{secret\\})`;
const VALUE_END = '(?![^\\s&,;])';
const NOT_WORD = '(?<![A-Za-z0-9_])';

const pemLabel = () => `${atom(`(?:(?!PRIVATE )${atom('[A-Z0-9]{1,20}')} ){0,4}`)}PRIVATE KEY(?: BLOCK)?-----`;
const EOL = '(?:\\r?\\n|(?:\\\\r)?\\\\n)';
const armor = () => atom(`(?:${EOL}${atom(`(?:${atom('[A-Za-z0-9_\\-]{1,40}')}: ?${atom('(?:[^\\r\\n\\\\]|\\\\(?![rn])){0,512}')}${EOL}){0,8}`)})?`);
const PEM_BLOCK = `-----BEGIN ${pemLabel()}${armor()}${atom('(?:[A-Za-z0-9+/=\\s\\\\:,.]|-(?!----)){0,16384}')}(?:-----END ${pemLabel()})?`;
const SSH2_LABEL = 'SSH2 (?:ENCRYPTED )?PRIVATE KEY ----';
const SSH2_BLOCK = `---- BEGIN ${SSH2_LABEL}${armor()}${atom('(?:[A-Za-z0-9+/=\\s\\\\:,."]|-(?!---)){0,16384}')}(?:---- END ${SSH2_LABEL})?`;

/** `_password_after`. @param {...string} seps */
function passwordAfter(...seps) {
  const heads = [];
  for (const key of ['password', 'passwd']) for (const quote of ['', '"', "'", '\\"', "\\'", '\\\\\\"']) for (const space of ['', ' ', '\t']) for (const sep of seps) heads.push((key + quote + space + sep).replace(/\\/g, '\\\\').replace(/\t/g, '\\t'));
  const bare = heads.map((h) => `(?<=${h})`).join('|');
  const spaced = heads.map((h) => `(?<=${h} )`).join('|');
  return `(?:${spaced}|(?:${bare})(?! [^ \\t]))${atom('[ \\t]{0,8}')}`;
}
const quoteOf = () => `(?:${atom('\\\\{0,32}')}["'])`;
/** `_kept_start`. @param {string} tag */
const keptStart = (tag) => `(?!${quoteOf()}?[$%*=>|]|(?<kq${tag}>${atom('\\\\{0,32}')}["'])${ANY_MARKER}\\k<kq${tag}>|${ANY_MARKER}${VALUE_END}|(?!${ANY_MARKER})[(\\[{])`;
const PASSWORD_TEXT = '(?:'
  + `"""${atom('(?:[^"\\\\]|\\\\[\\s\\S]|"(?!"")){1,1024}')}(?:""")?`
  + `|'''${atom("(?:[^'\\\\]|\\\\[\\s\\S]|'(?!'')){1,1024}")}(?:''')?`
  + `|(?<esc>${atom('\\\\{1,32}')})(?<q>["'])${atom(`(?:(?!\\k<esc>\\k<q>)(?:${atom('\\\\{1,64}')}\\k<q>?|(?!\\k<q>)[^\\\\\\r\\n])){1,512}`)}(?:\\k<esc>\\k<q>)?`
  + `|"${atom('(?:[^"\\\\\\r\\n]|\\\\[^\\n]){1,512}')}"?`
  + `|'${atom("(?:[^'\\\\\\r\\n]|\\\\[^\\n]){1,512}")}'?`
  + `|${ANY_MARKER}${atom('[^\\s&,;]{0,512}')}`
  + `|[^\\s"'&,;]${atom('[^\\s&,;]{0,511}')})`;
const PASSWORD_VALUE = new RegExp('(?:(?<=[=:>])|(?<=[=:>] ))(?:'
  + `${passwordAfter('=', '=>')}${keptStart('e')}(?!${atom(`[${W}.]{1,200}`)}[(\\[])`
  + `|${passwordAfter(':')}${keptStart('c')}(?=${atom('\\\\{0,32}')}["']|${atom('[A-Za-z.,;:!?]{0,512}')}[^\\sA-Za-z.,;:!?]))`
  + PASSWORD_TEXT, 'giu');

/** The keys of a vendor: the shape, and what may not stand after it. A text over a line break has no such end. @type {[string,string?][]} */
const KEYS = [
  [`${NOT_WORD}[spr]k[\\-_]${atom('[A-Za-z0-9_\\-]{6,512}')}`],
  [`${NOT_WORD}(?:gsk|xai|pplx|csk)[\\-_]${atom('[A-Za-z0-9_\\-]{16,512}')}`],
  [`${NOT_WORD}gh[pousr]_${atom('[A-Za-z0-9]{20,512}')}`],
  [`${NOT_WORD}github_pat_${atom('[A-Za-z0-9_]{20,512}')}`],
  [`${NOT_WORD}xox[abprs]-${atom('[A-Za-z0-9\\-]{6,512}')}`],
  [`${NOT_WORD}cc_(?:live|depl)_${atom('[A-Za-z0-9_\\-]{6,512}')}`],
  [`${NOT_WORD}msbx_${atom('[A-Za-z0-9_\\-]{6,512}')}`],
  [`${NOT_WORD}m(?:bt|lc|dl|ul)_(?=${atom('[a-z0-9_\\-]{0,512}')}[A-Z])${atom('[A-Za-z0-9_\\-]{16,512}')}`],
  [`${NOT_WORD}(?:AKIA|ASIA)[0-9A-Z]{16}`, '(?![0-9A-Z])'],
  [`${NOT_WORD}AIza${atom('[0-9A-Za-z_\\-]{6,512}')}`],
  [`(?<![A-Za-z0-9_\\-])eyJ${atom(`[${W}\\-]{1,256}`)}\\.${atom(`[${W}\\-]{1,2048}`)}\\.${atom(`[${W}\\-]{1,1024}`)}`],
  [`${NOT_WORD}1000\\.[0-9a-fA-F]{32}\\.[0-9a-fA-F]{32}`, '(?![0-9A-Za-z])'],
  [`${NOT_WORD}glpat-${atom('[A-Za-z0-9_\\-]{10,512}')}${atom(`(?:\\.${atom('[A-Za-z0-9_\\-]{1,64}')}){0,4}`)}`],
  [`${NOT_WORD}(?:npm|hf)_(?=${atom('[a-z]{0,512}')}[A-Z0-9])${atom('[A-Za-z0-9]{20,512}')}`],
  [`${NOT_WORD}whsec_${atom('[A-Za-z0-9+/=_\\-]{16,512}')}`],
  [`${NOT_WORD}sbp_(?:[a-z0-9]{1,8}_)?(?=${atom('[A-Za-z]{0,512}')}[0-9])${atom('[A-Za-z0-9]{20,512}')}`],
  [`${NOT_WORD}GOCSPX-${atom('[A-Za-z0-9_\\-]{10,512}')}`],
  [`${NOT_WORD}ya29\\.(?:[A-Za-z0-9_\\-]{1,8}\\.){0,3}${atom('[A-Za-z0-9_\\-]{16,2048}')}`],
];
const BEARER = new RegExp(`(?<![${W}])bearer${atom('[ \\t\\r\\n]{1,8}')}${atom('\\S{1,512}')}`, 'giu');
const [SK, ...OTHER] = KEYS.map(([src, end = '']) => new RegExp(src + end, 'gu'));
/** `REDACTION_SHAPES`, in its order: a block goes before each key that can stand inside base64. */
const SHAPES = [SK, new RegExp(PEM_BLOCK, 'gu'), new RegExp(SSH2_BLOCK, 'gu'), ...OTHER, PASSWORD_VALUE];
const BREAK_SHAPES = [...KEYS.map(([src]) => new RegExp(src, 'gu')), PASSWORD_VALUE];
const BREAK_HINT = /[spr]k[-_]|(?:gsk|xai|pplx|csk)[-_]|gh[pousr]_|_pat_|xox|cc_|msbx_|m(?:bt|lc|dl|ul)_|a[ks]ia|aiza|eyj|1000\.|glpat-|npm_|hf_|whsec_|sbp_|gocspx-|ya29\.|passw/iu;
const BARE_TOKEN = new RegExp(`(?<![A-Za-z0-9_\\-])(?=(?:${atom('[a-z0-9_\\-]{0,43}')}[A-Z]){5})(?=${atom('[A-Z0-9_\\-]{0,43}')}[a-z])(?=${atom('[A-Za-z_\\-]{0,43}')}[0-9])[A-Za-z0-9_\\-]{43}(?![A-Za-z0-9_\\-])`, 'gu');

// ---- A pair with a secret name ----

const PAIR_HEAD = new RegExp(`${NOT_WORD}(?<key>[A-Za-z_]${atom('[A-Za-z0-9_.\\-]{0,127}')})${atom(`(?:${atom('\\\\{0,8}')}["'])?`)}${atom('[ \\t]{0,8}')}(?<sep>=>|[:=])${atom('[ \\t]{0,8}')}`, 'gu');
const PAIR_VALUE = new RegExp(`${atom(`(?:(?:[Bb][Aa][Ss][Ii][Cc]|[Bb][Ee][Aa][Rr][Ee][Rr]|[Tt][Oo][Kk][Ee][Nn])${atom('[ \\t]{1,8}')}(?=\\S))?`)}`
  + `(?:(?<quote>"${atom('(?:[^"\\\\\\r\\n]|\\\\[^\\n]){0,1024}')}"?|'${atom("(?:[^'\\\\\\r\\n]|\\\\[^\\n]){0,1024}")}'?)|(?<bare>[^\\s"']${atom('\\S{0,2047}')}))`, 'yu');
const PAIR_MARKER = new RegExp(ANY_MARKER + VALUE_END, 'yu');
const PAIR_WORDS = ['token', 'secret', 'password', 'passwd', 'passphrase', 'apikey', 'credential', 'authorization', 'pwd'];
const KEY_KINDS = new Set(['encryption', 'encrypt', 'signing', 'sign', 'master', 'cipher', 'crypto', 'hmac', 'jwt', 'auth', 'service', 'role', 'session', 'ssh', 'deploy', 'license', 'account', 'storage', 'app']);
const FIELD_NAMES = ['api_key', 'apikey', 'password', 'passwd', 'client_secret', 'access_token', 'refresh_token', 'private_key', 'secret_key', 'auth_token', 'bearer_token', 'api_secret', 'app_secret', 'webhook_secret', 'signing_secret', 'consumer_secret', 'access_key', 'api_token'];
const PLACE = /(?:_(?:prod|production|dev|development|stage|staging|test|testing|live|qa|uat|sandbox|local|old|new|current|previous|next|main|backup|primary|secondary|eu|us|v?\d{1,4})){1,3}$/;
const NO_VALUE = new RegExp(`^(?:\\$\\{[A-Za-z_][${W}]{0,99}\\}|\\$[A-Z_][A-Z0-9_]{0,99}|\\$env:[${W}]{1,99}|\\$\\{\\{[^\\n]*|%[${W}]{1,99}%|[*\u2022.\u2026]*|=[^\\n]*|[A-Za-z_][${W}.]{0,99}[(\\[][^\\n]*[)\\]])$`, 'u');
const COUNT = /^(?:\p{Nd}{1,5}[kKmM%]?|\p{Nd}{1,3}(?:[,.]\p{Nd}{1,3}){1,3}[kKmM%]?)$/u;
const PLAIN_VALUE = /^[A-Za-z]{1,19}(?:[-/'][A-Za-z]{1,19}){0,5}$/;
const CODE_WORDS = new Set(['none', 'null', 'true', 'false', 'undefined', 'await', 'new']);
const DESIGN_VALUE = /^[a-z]{2,19}(?:-(?:[a-z]{2,19}|\d{1,4})){1,5}$/;
const JOINED_MIN = 12;
const JOINED_LINES = 8;

const snake = (/** @type {string} */ name) => name.replace(/(?<=[a-z0-9])(?=[A-Z])/g, '_').toLowerCase().replace(/[-.]/g, '_');

/** `_is_pair_name`: is the value of this name a secret? @param {string} name */
export function isPairName(name) {
  const full = snake(name).replace(/^_+|_+$/g, '').replace(PLACE, '');
  if (PAIR_WORDS.some((w) => full.replace(/s$/, '').endsWith(w))) return true;
  const field = `_${snake(name).split('_').filter(Boolean).join('_')}_`;
  if (FIELD_NAMES.some((n) => field.includes(`_${n}_`))) return true;
  const at = full.lastIndexOf('_');
  if (at <= 0) return false;
  const last = full.slice(at + 1);
  return last === 'pass' || (last === 'key' && KEY_KINDS.has(full.slice(0, at).split('_').at(-1) ?? ''));
}

/** `_is_plain`: the value of a secret name is ordinary text. @param {string} value @param {boolean} quoted @param {string} sep @param {string} name @param {boolean} design */
function isPlain(value, quoted, sep, name, design) {
  if (quoted) value = value.length > 1 && value.at(-1) === value[0] ? value.slice(1, -1) : value.slice(1);
  const core = trimOf(value, '`"\'.,;:!?)]}', true);
  const bare = trimOf(value, '.,;', false);
  if (!core || NO_VALUE.test(bare) || (bare[0] === '$' && /^\p{L}+$/u.test(bare.slice(1)) && isPairName(bare.slice(1)))) return true;
  if (quoted) return false;
  if (COUNT.test(core) || (name.toLowerCase().endsWith('tokens') && /^\p{Nd}+$/u.test(core))) return true;
  if (sep === ':') return PLAIN_VALUE.test(core) || (design && DESIGN_VALUE.test(core));
  return CODE_WORDS.has(core.toLowerCase());
}
/** `strip` and `rstrip` of Python. A regex with `+$` would read a long run again and again. @param {string} t @param {string} chars @param {boolean} both */
function trimOf(t, chars, both) {
  let a = 0; let b = t.length;
  while (b > a && chars.includes(t[b - 1])) b -= 1;
  while (both && a < b && chars.includes(t[a])) a += 1;
  return t.slice(a, b);
}

/** @typedef {[number, number]} Span */

/** `_pairs`: the values of secret names. With `cut`, only a pair that goes over that place. @param {string} text @param {number} [cut] @returns {Span[]} */
function pairs(text, cut = 0) {
  /** @type {Span[]} */
  const found = [];
  let at = 0;
  for (;;) {
    PAIR_HEAD.lastIndex = at;
    const head = PAIR_HEAD.exec(text);
    if (!head) return found;
    at = head.index + head[0].length;
    const { key, sep } = /** @type {Record<string,string>} */ (head.groups);
    if (cut && head.index >= cut) return found;
    if (!isPairName(key)) continue;
    PAIR_VALUE.lastIndex = at; PAIR_MARKER.lastIndex = at;
    const value = PAIR_VALUE.exec(text);
    if (!value || PAIR_MARKER.test(text)) continue;
    const quoted = value.groups?.quote !== undefined;
    const end = value.index + value[0].length;
    const start = end - String(value.groups?.quote ?? value.groups?.bare).length;
    const design = text.slice(Math.max(0, head.index - 8), at).toLowerCase().includes('design');
    if (isPlain(text.slice(start, end), quoted, sep, key, design)) continue;
    if (cut) {
      const first = text.slice(start, cut);
      if (end <= cut || (first && isPlain(first, quoted, sep, key, design) && end - start < JOINED_MIN)) continue;
    }
    found.push([value.index, end]);
    at = end;
  }
}

/** @param {RegExp} rx @param {string} text @returns {Span[]} */
const spansOf = (rx, text) => [...text.matchAll(rx)].map((m) => [m.index, m.index + m[0].length]);

/** `_broken`, and the bare token too: the secrets that a line break cuts. @param {string} text @returns {Span[]} */
function broken(text) {
  const lines = spansOf(/[^\s](?:[^\r\n]*[^\s])?/gu, text);
  const runs = lines.map(([a, b]) => { let e = a; while (e < b && !/\s/.test(text[e])) e += 1; return /** @type {Span} */ ([a, e]); });
  const near = lines.map(([a], i) => i > 0 && text.slice(lines[i - 1][1], a).replace(/\r\n?/g, '\n').split('\n').length === 2);
  /** @type {Span[]} */
  const found = [];
  for (let i = 0; i < lines.length - 1; i += 1) {
    const [start, end] = lines[i];
    /** @type {Span[]} */
    const parts = [[start, end]];
    for (let j = i + 1; j < Math.min(i + 1 + JOINED_LINES, lines.length); j += 1) {
      if (!near[j]) break;
      parts.push(runs[j]);
      if (runs[j][1] !== lines[j][1]) break;
    }
    if (parts.length === 1) continue;
    // ⚠️ Stricter than `_broken`, which does not look for BARE_TOKEN. Its length is fixed, so each number of glued runs is read:
    // one run too many would hide it. 44 characters of the line hold each start that reaches over the break.
    let joined = text.slice(Math.max(start, end - 44), end);
    const head = joined.length;
    for (const [begin, stop] of parts.slice(1)) {
      const before = joined.length;
      if (before > head + 43) break;
      joined += text.slice(begin, stop);
      for (const [a, b] of spansOf(BARE_TOKEN, joined)) if (a < head && b > before) found.push([end - head + a, begin + b - before]);
    }
    const glued = parts.map(([a, b]) => text.slice(a, b)).join('');
    const cut = end - start;
    const spans = BREAK_HINT.test(glued) ? BREAK_SHAPES.flatMap((rx) => spansOf(rx, glued)) : [];
    for (const [a, b] of [...spans.filter((s) => s[0] < cut && cut < s[1]), ...pairs(glued, cut)]) {
      let done = 0;
      for (const [begin, stop] of parts) {
        if (b <= done + stop - begin) { found.push([Math.min(start + a, end), begin + b - done]); break; }
        done += stop - begin;
      }
    }
  }
  return found;
}

/** `mask_secrets`: each rule reads the text as it came, and the spans join. @param {string} text */
function maskSecrets(text) {
  const spans = [...[BEARER, ...SHAPES, BARE_TOKEN].flatMap((rx) => spansOf(rx, text)), ...pairs(text), ...broken(text)];
  let out = ''; let at = 0; let any = false;
  for (const [start, end] of spans.sort((x, y) => x[0] - y[0] || x[1] - y[1])) {
    if (start > at || !any) { out += text.slice(at, start) + SECRET; any = true; }
    at = Math.max(at, end);
  }
  return out + text.slice(at);
}

// ---- Code blocks, values of the environment, links, addresses and paths ----

/** Each fenced block goes. One with no end goes to the end of the text, and so does one that begins in the middle of a line. @param {string} text */
function withoutCode(text) {
  const out = [];
  /** @type {RegExp|null} */
  let end = null;
  for (let line of text.split(/\r\n|\n|\r/)) {
    if (end) { if (end.test(line)) end = null; continue; }
    line = line.replace(/(?<!`)(`{3,})(?!`)[^`]*(?<!`)\1(?!`)/g, CODE); // one line holds the whole block
    const open = /`{3,}|^[ \t>]*(?:(?:[-*+]|\d{1,3}[.)])[ \t]+)?~{3,}/.exec(line);
    if (!open) { out.push(line); continue; }
    const fence = /`+$|~+$/.exec(open[0])?.[0] ?? '```';
    end = new RegExp(`^[ \\t>]*${fence[0]}{${fence.length},}[ \\t]*$`);
    out.push(line.slice(0, open.index) + CODE);
  }
  return out.join('\n');
}

/** The value of each variable with a secret name, the longest first. @param {string} text @param {NodeJS.ProcessEnv} env */
function withoutEnv(text, env) {
  const values = new Set(Object.entries(env).filter(([k, v]) => v && isPairName(k)).map(([, v]) => seen(String(v)).trim()).filter((v) => [...v].length >= ENV_MIN));
  for (const v of [...values].sort((a, b) => b.length - a.length)) text = text.split(v).join(SECRET);
  return text;
}

const MARKED = '<(?:secret|link|address) removed>';
/** A link that holds a value of the environment goes whole. */
const MARKED_LINK = new RegExp(`(?<![A-Za-z0-9+.\\-])${atom('[A-Za-z0-9+.\\-]+')}://(?:<secret removed>|\\S)+`, 'gu');
const EMAIL = new RegExp(`(?<![A-Za-z0-9._%+\\-])(?:${atom('[A-Za-z0-9._%+\\-]+')}@(?:${atom('[A-Za-z0-9\\-]*')}\\.)+[A-Za-z]{2,})+`, 'gu');
const LAST = `(?:${MARKED}|[^\\s"'\`<>|])*`;
/** The marks of bold, slanted or struck text before a path. They begin a word, so `a*b/c` and `src/**` stay. */
const MARKS = `(?<=(?<![^\\s"'\`([{,;:=|>])(?:[*_]|~~){1,6})`;
/** The start of an absolute path: a slash or two, a drive or a share. */
const ROOT = `(?:/+(?=[${W}.@~<\\-])|[A-Za-z]:[\\\\/]|\\\\\\\\(?=[^\\s\\\\]))`;
/** A path between two equal quotes goes whole, because a space in it is no end there. It is read before the patterns below. */
const QUOTED_PATH = new RegExp(`(?<=(["'\`]))${ROOT}(?:(?!\\1)[^\\r\\n])*(?=\\1)`, 'gu');
/** A drive or a share. A name of a folder can hold a space, so a part with a separator after it goes too. */
const WINDOWS_PATH = new RegExp(`(?:(?:(?<![${W}])|${MARKS})[A-Za-z]:[\\\\/]|(?:(?<![\\\\${W}])|${MARKS})\\\\\\\\(?=[^\\s\\\\]))(?:(?:${MARKED}|[^\\\\/:*?"<>|\\r\\n]){0,60}[\\\\/]){0,40}${LAST}`, 'gu');
const POSIX_PATH = new RegExp(`(?:(?<![${W}.~/\\\\<\\-)\\]}*$%])|${MARKS}(?!/\\d{1,3}(?![^\\s*_])))/+(?=[${W}.@~<\\-])(?:\\\\ |${MARKED}|[^\\s"'\`<>|])*`, 'gu');
/** `_PATH` of the server, with more first folders. It also finds one that is glued to a word, as in `-I/usr/include`. */
const ROOT_PATH = new RegExp(`(?:/(?:opt|home|srv|var|Users|etc|usr|tmp|root|mnt|private|Volumes)/|(?<![${W}])[A-Za-z]:\\\\)\\S*`, 'gu');

/** A pattern for one real folder, with each separator and each form of its drive. Null for a root. @param {string} folder @param {string} tail */
function folderForm(folder, tail) {
  const drive = /^([A-Za-z]):[\\/]/.exec(folder);
  const parts = folder.slice(drive ? 2 : 0).split(/[\\/]+/).filter(Boolean).map((p) => p.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&').replace(/-/g, '\\x2d'));
  if (!parts.length) return null;
  const sep = '[\\\\/]+';
  const head = drive ? `(?:\\\\\\\\\\?\\\\)?(?:${drive[1]}:|/${drive[1]})${sep}` : /^[\\/]{2}/.test(folder) ? '[\\\\/]{2,4}' : '/+';
  return new RegExp(`(?<![${W}\\\\/])${head}${parts.join(sep)}${tail}`, process.platform === 'linux' && !drive ? 'gu' : 'giu');
}
const SEP_OR_END = '(?:[\\\\/]+(?!\\.\\.)|(?![^\\s"\'`<>|,;:)\\].]))';

/** A path in the project becomes relative, and each other absolute path goes. @param {string} text @param {string|undefined} folder @param {string|undefined} home */
function withoutPaths(text, folder, home) {
  const own = folder ? folderForm(folder, SEP_OR_END) : null;
  if (own) text = text.replace(own, (m) => (/[\\/]$/.test(m) ? '' : '.'));
  const user = home && /\s/.test(home) ? folderForm(home, '') : null; // a home with a space in its name
  if (user) text = text.replace(user, '/home/~');
  return text.replace(QUOTED_PATH, PATH).replace(WINDOWS_PATH, PATH).replace(POSIX_PATH, PATH).replace(ROOT_PATH, PATH);
}

/**
 * The line that may leave this machine for a text that the agent said, or null when nothing
 * may: the text is over 64 KB, nothing is left, or a step failed.
 * @param {unknown} said
 * @param {{env?:NodeJS.ProcessEnv,folder?:string,home?:string}} [o] `env` is the environment of the child, and `folder` is where it works
 * @returns {string|null}
 */
export function maskSaid(said, { env = {}, folder, home = os.homedir() } = {}) {
  try {
    if (typeof said !== 'string' || Buffer.byteLength(said) > TEXT_MAX_BYTES) return null;
    let text = withoutEnv(withoutCode(seen(said)), env);
    text = maskSecrets(text.replace(MARKED_LINK, '<link removed>')); // a link goes first, as in `scrub_text`
    for (const rx of [BEARER, ...SHAPES]) text = text.replace(rx, SECRET);
    text = withoutPaths(text.replace(EMAIL, '<address removed>'), folder, home);
    const line = text.split(/\s+/u).filter(Boolean).join(' ');
    const points = [...line]; // code points, as `len` of Python counts them
    return (points.length > SAID_MAX ? `${points.slice(0, SAID_MAX - 1).join('').trimEnd()}\u2026` : line) || null;
  } catch { return null; }
}
