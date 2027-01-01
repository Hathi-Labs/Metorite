// @ts-check
/**
 * The safety rules of the Foreman. Pure functions, no state.
 * Rule 2: no flag that skips permissions. Rule 3: start only in an allowed
 * folder. Rule 5: scrub the environment of a child.
 */
import fs from 'node:fs';
import path from 'node:path';

const WIN = process.platform === 'win32';

/** A flag name that skips a permission check, whatever the vendor calls it. */
const UNSAFE_FLAG = /^-{1,2}(?:dangerously[\w-]*|yolo|y|full-auto|bypass[\w-]*|allow-all(?:-tools|-paths|-urls)?|skip-permissions?[\w-]*|no-sandbox|always-proceed|trust-all[\w-]*|auto-approve[\w-]*|approve-all[\w-]*|no-confirm[\w-]*|force|assume-yes|trust-all[\w-]*)$/i;
/** A value that turns a safe flag into an unsafe one. */
const UNSAFE_VALUE = /^(?:bypassPermissions|bypass|danger-full-access|yolo|dangerously[\w-]*|always-proceed|full-access|allow-all)$/i;
/** A flag whose value, when "never", turns off the approval step. */
const APPROVAL_FLAG = /approv|ask-for|confirm|permission-?prompt|^-a$/i;
/** A flag whose value, when "*", allows every tool. */
const ALLOW_FLAG = /allow|tools?$|trust|permit/i;

/**
 * Find the first argument that skips a permission check.
 * Handles `--flag`, `--flag=value` and `--flag value`.
 * @param {Array<string|{if?:string,args:string[]}>} template
 * @returns {string|null} the offending token, or null
 */
export function findUnsafeArg(template) {
  const flat = [];
  for (const item of template || []) {
    if (typeof item === 'string') flat.push(item);
    else if (item && Array.isArray(item.args)) flat.push(...item.args.map(String));
  }
  for (let i = 0; i < flat.length; i++) {
    const raw = flat[i];
    const prev = i > 0 ? flat[i - 1] : '';
    if (/^never$/i.test(raw) && prev.startsWith('-') && APPROVAL_FLAG.test(prev)) return `${prev} ${raw}`;
    if (raw === '*' && prev.startsWith('-') && ALLOW_FLAG.test(prev)) return `${prev} ${raw}`;
    const eq = raw.indexOf('=');
    const name = eq > 0 && raw.startsWith('-') ? raw.slice(0, eq) : raw;
    const value = eq > 0 && raw.startsWith('-') ? raw.slice(eq + 1) : null;
    if (raw.startsWith('-') && UNSAFE_FLAG.test(name)) return raw;
    if (value !== null && UNSAFE_VALUE.test(value)) return raw;
    if (value !== null && /^never$/i.test(value) && APPROVAL_FLAG.test(name)) return raw;
    if (value === '*' && ALLOW_FLAG.test(name)) return raw;
    if (!raw.startsWith('-') && UNSAFE_VALUE.test(raw)) return raw;
  }
  return null;
}

/**
 * Remove the markers that tell a child it runs inside another agent session.
 * Never prints a value. Returns a new object.
 * @param {NodeJS.ProcessEnv} env
 */
export function scrubEnv(env) {
  const out = { ...env };
  for (const key of Object.keys(out)) {
    const up = key.toUpperCase();
    if (up === 'CLAUDECODE' || up === 'CLAUDE_CODE_ENTRYPOINT') delete out[key];
  }
  return out;
}

/**
 * The environment with no value that holds a token of Metorite. A job never
 * needs one there, so one that another program left does not go into a job.
 * @param {NodeJS.ProcessEnv} env
 */
export function withoutTokens(env) {
  return Object.fromEntries(Object.entries(env).filter(([, v]) => !/mbt_[A-Za-z0-9_-]{43}/.test(v || '')));
}

/** Only a person gives a right. An agent that a CLI runs has one of these in its environment. @param {NodeJS.ProcessEnv} [env] */
export const inAgent = (env = process.env) => ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI'].some((k) => env[k]);

/** The one sentence of a job that may run commands, on a machine where the agent did not start in that mode. */
export const MODE_ERROR = 'The agent could not start in the mode that checks each command, so the job ended: run "foreman allow <folder>" without --commands, or turn on auto mode in Claude Code.';

const norm = (p) => (WIN ? p.toLowerCase() : p);

/**
 * True when `child` is `parent` or lies inside it. Both must be real paths.
 * @param {string} parent
 * @param {string} child
 */
export function isInside(parent, child) {
  const rel = path.relative(norm(parent), norm(child));
  return rel === '' || (!rel.startsWith('..') && !path.isAbsolute(rel));
}

/** A character that a question to a person must not show: it could change the words around it. A long row of spaces could too. */
export const HIDDEN = /[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Zl}\p{Zp}]|\p{Zs}{3,}/gu;

/** True when one of two folders holds the other, or they are the same. Both must be real paths. @param {string} a @param {string} b */
export const overlaps = (a, b) => isInside(a, b) || isInside(b, a);

/**
 * Resolve a folder to its real path (links followed). Throws one sentence.
 * @param {string} folder
 */
export function realFolder(folder) {
  let real;
  try {
    real = fs.realpathSync.native(path.resolve(folder));
  } catch {
    throw new Error(`The folder "${folder}" does not exist. Give the path of a folder that exists.`);
  }
  if (!fs.statSync(real).isDirectory()) {
    throw new Error(`"${folder}" is not a folder. Give the path of a folder.`);
  }
  return real;
}

/**
 * Check that a folder lies inside an allowed folder, after links are followed.
 * @param {string} folder
 * @param {string[]} allowed real paths
 * @returns {string} the real path to run in
 */
export function requireAllowed(folder, allowed) {
  const real = realFolder(folder);
  if (!allowed.some((a) => isInside(a, real))) {
    throw new Error(`The folder "${folder}" is not allowed. Run: foreman allow "${folder}"`);
  }
  return real;
}

/**
 * A value for --model or --name must not look like a flag.
 * @param {string} label
 * @param {string|undefined} value
 */
export function requirePlainValue(label, value) {
  if (value === undefined) return;
  if (typeof value !== 'string' || value.startsWith('-') || /[\r\n\0]/.test(value)) {
    throw new Error(`The ${label} value is not valid. Give a plain name that does not start with "-".`);
  }
}

/** A session id from a CLI or a file. It must not be able to read as an option. */
export const SESSION_ID = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
/** @param {unknown} v */
export const validSessionId = (v) => typeof v === 'string' && SESSION_ID.test(v);
