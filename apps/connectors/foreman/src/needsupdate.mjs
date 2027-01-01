// @ts-check
/**
 * "Needs an update" (CLI-4b, metorite_forge.md §20.8): a job failed because its coding
 * CLI is too old. The supervisor of the job saves the version that the CLI needs, in the
 * record of the job. Each report reads those records. There is no second store, so the
 * mark is the same after a restart of Foreman.
 *
 * No text of an error leaves this file. A mark holds two version numbers, or `unknown`.
 */

// apps/services/gateway/gateway/routes/projects/forge_checks.py CLI_NEEDS_UPDATE_PATTERN. Pinned by tests/unit/test_foreman_wire.py.
export const NEEDS_UPDATE = /^(?:unknown|[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})$/;
/** A record from further in the future than this is of a clock that went back. It says nothing. */
const FUTURE_MS = 15 * 60 * 1000;

/**
 * `needs` is the version that the CLI needs, or `unknown`. `from` is the version that
 * failed, or null when the text does not say it.
 * @typedef {{needs:string,from:string|null}} TooOld
 */

/**
 * The four texts of Claude Code. `open`: the text can come with no `needs`, and then the
 * version is `unknown`. @type {{at:RegExp,open?:true}[]}
 */
const TEXTS = [
  { at: /Claude Code (?<from>\S{1,40}) does not support this model; version (?<needs>\S{1,40}) or newer is required/i },
  { at: /Claude Code (?<from>\S{1,40}) is older than the minimum version required by your organization['’]s policy/i, open: true },
  { at: /Claude Code (?<needs>\S{1,40}) or later is required for your organization/i },
  { at: /your version of Claude Code \((?<from>[^\s)]{1,40})\) needs an update(?:.{0,200}?\((?<needs>[^\s)]{1,40}) or higher\) is required to continue)?/i, open: true },
];

/** The three numbers of a version, or null. A mark such as `-beta.1` does not count. @param {unknown} v @returns {number[]|null} */
function numbers(v) {
  const m = typeof v === 'string' ? /^(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?![\d.])/.exec(v) : null;
  return m ? m.slice(1).map(Number) : null;
}

/** Is version `a` below version `b`? @param {number[]} a @param {number[]} b */
function below(a, b) {
  const i = a.findIndex((n, k) => n !== b[k]);
  return i >= 0 && a[i] < b[i];
}

/**
 * Look for the four texts. Null: none is there. `mark` is null when the text names no
 * version that Foreman can use, or one that is not higher than the version that failed.
 * `rest` is the input with no such text, so that a version such as `2.1.429` is no usage limit.
 * @param {string} input @returns {{mark:TooOld|null,rest:string}|null}
 */
export function readTooOld(input) {
  let rest = input.replace(/\s+/g, ' ');
  /** @type {TooOld|null} */
  let mark = null;
  let seen = false;
  for (const { at, open } of TEXTS) {
    const m = at.exec(rest);
    if (!m) continue;
    seen = true;
    rest = `${rest.slice(0, m.index)} ${rest.slice(m.index + m[0].length)}`;
    const { from, needs } = /** @type {Record<string,string|undefined>} */ (m.groups);
    const old = numbers(from);
    const wanted = numbers(needs);
    /** @type {TooOld|null} */
    let found = null;
    if (needs === undefined) found = open && old ? { needs: 'unknown', from: String(from) } : null;
    else if (NEEDS_UPDATE.test(needs) && wanted && !(old && !below(old, wanted))) found = { needs, from: old ? String(from) : null };
    // A text that names the version says more than one that does not.
    if (found && (!mark || (mark.needs === 'unknown' && found.needs !== 'unknown'))) mark = found;
  }
  return seen ? { mark, rest } : null;
}

/**
 * The mark of one CLI for the report, or null. The newest job that failed for this cause
 * decides. The mark goes when a later job of that CLI ends `done`, and when the installed
 * version is high enough. With `unknown`, it goes at any other version. A version that did
 * not read is no change.
 * @param {string} agent @param {string|null} version the installed version, as the report says it
 * @param {any[]} jobs every job of this machine @param {number} now @returns {string|null}
 */
export function needsUpdate(agent, version, jobs, now) {
  const mine = jobs.filter((j) => j.agent === agent);
  // A person can change a record, and Metorite refuses the whole report for one bad value.
  const last = mine.map((j) => j.tooOld)
    .filter((t) => t && typeof t.needs === 'string' && NEEDS_UPDATE.test(t.needs) && Date.parse(t.at) - now <= FUTURE_MS)
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))[0];
  if (!last) return null;
  const at = Date.parse(last.at);
  if (mine.some((j) => j.status === 'done' && Date.parse(j.turnStartedAt || j.startedAt) > at)) return null;
  if (version === null) return last.needs;
  if (last.needs === 'unknown') return version === last.from ? last.needs : null;
  const have = numbers(version);
  return have && !below(have, /** @type {number[]} */ (numbers(last.needs))) ? null : last.needs;
}
