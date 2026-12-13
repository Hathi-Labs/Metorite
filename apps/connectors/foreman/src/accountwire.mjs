// @ts-check
/**
 * The account of this machine, as the sync report carries it (FORGE-W10, spec §4.2).
 *
 * The report key is `accounts`, the list that Metorite already takes (FLEET-8). It holds at most one
 * item here: the Claude account that the status command of the adapter shows. The item has no name, no
 * address and no token. Its `id` is 12 hex characters of a digest of the first letter and the domain of
 * the address, so one account keeps one id and the address cannot be read back from it.
 *
 * FORGE-W10b (task 6154): the item also holds `initial`, the first character of the address, in lower
 * case. It is one letter or digit, else null. It is not a name, and it holds no domain. The page of
 * Metorite draws "v…@…" from it. Only the person of the machine reads it, always: Metorite gives each
 * other reader null, with no flag. With AGENT_ACCOUNT_PRIVACY_ORGS on, each other reader also gets no
 * account list, no use, and no account name of a switch or a limit.
 *
 * The use in percent comes only from a private add-on (screen/addons.mjs). With no add-on, the item
 * leaves each percent null, and the page of Metorite draws "Not reported", never zero.
 */
import crypto from 'node:crypto';

const PLAN = /^[A-Za-z0-9 ._-]{1,40}$/;
const HEX12 = /^[0-9a-f]{12}$/;
const INITIAL = /^[a-z0-9]$/;

/**
 * The `initial` of an account: the first character of the name, in lower case, only when it is one
 * letter or digit of ASCII. Else null. Never more than one character, so no name or domain leaves.
 * @param {string|null|undefined} name
 */
export function accountInitial(name) {
  if (typeof name !== 'string') return null;
  const first = ([...name.trim()][0] ?? '').toLowerCase();
  return INITIAL.test(first) ? first : null;
}

/** The id of an account: 12 hex characters of a digest. @param {string|null} name */
export function accountId(name) {
  let key = 'claude|unknown';
  if (typeof name === 'string' && name.includes('@')) {
    const at = name.lastIndexOf('@');
    const first = [...name.slice(0, at).trim()][0] ?? '';
    key = `claude|${first.toLowerCase()}@${name.slice(at + 1).trim().toLowerCase()}`;
  }
  return crypto.createHash('sha256').update(key).digest('hex').slice(0, 12);
}

const pct = (v) => (typeof v === 'number' && Number.isFinite(v) ? Math.max(0, Math.min(100, Math.round(v * 10) / 10)) : null);

/** A reset time as an ISO text with a year of 4 digits (the rule of Metorite), or null. Only a text counts. */
const when = (v) => {
  const t = typeof v === 'string' ? Date.parse(v) : NaN;
  if (!Number.isFinite(t)) return null;
  const iso = new Date(t).toISOString();
  return /^\d{4}-/.test(iso) ? iso : null;
};

/**
 * The `accounts` value of one report.
 * Returns `null` when the Foreman does not know the account (the CLI is missing, or the answer is
 * unclear), so Metorite keeps the last list. Returns `[]` when the CLI says that nobody is signed in.
 * @param {{found?:boolean,signedIn?:string,name?:string|null,plan?:string|null,usage?:any}|null|undefined} a
 * @returns {Record<string,unknown>[]|null}
 */
export function accountsOf(a) {
  if (!a || a.found === false) return null;
  if (a.signedIn === 'no') return [];
  if (a.signedIn !== 'yes') return null;
  const u = a.usage && typeof a.usage === 'object' ? a.usage : {};
  const five = u.fiveHour && typeof u.fiveHour === 'object' ? u.fiveHour : {};
  const week = u.weekly && typeof u.weekly === 'object' ? u.weekly : {};
  const id = accountId(a.name ?? null);
  if (!HEX12.test(id)) return null;
  return [{
    id, provider: 'claude', plan: typeof a.plan === 'string' && PLAN.test(a.plan) ? a.plan : null, live: true,
    session_pct: pct(five.percent), session_resets_at: when(five.resetsAt),
    weekly_pct: pct(week.percent), weekly_resets_at: when(week.resetsAt), usage_error: null,
    initial: accountInitial(a.name),
  }];
}
