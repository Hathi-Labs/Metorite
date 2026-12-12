// @ts-check
/**
 * The account of this machine for the sync report (FORGE-W10): the status command of the adapter, then each
 * add-on that adds the use in percent (screen/addons.mjs), then the wire item (accountwire.mjs).
 *
 * The add-ons load once for the life of the process. A broken add-on never stops the report: it adds nothing.
 */
import { claudeAccount } from './screen/account.mjs';
import { loadAddons } from './screen/addons.mjs';
import { accountsOf } from './accountwire.mjs';

/** @type {Promise<any[]>|null} */
let loaded = null;
export const forgetAddons = () => { loaded = null; };

/**
 * @param {{account?:()=>any,load?:()=>Promise<{addons:any[]}>}} [o] a test replaces the two sources
 * @returns {Promise<Record<string,unknown>[]|null>}
 */
export async function reportedAccounts(o = {}) {
  let a = (o.account ?? claudeAccount)();
  loaded ??= (o.load ?? loadAddons)().then((r) => (Array.isArray(r.addons) ? r.addons : []), () => []);
  for (const ad of await loaded) {
    if (typeof ad.account !== 'function') continue;
    try {
      const extra = await ad.account({ ...a });
      if (extra && typeof extra === 'object') a = { ...a, ...extra };
    } catch { /* an add-on never breaks the report */ }
  }
  return accountsOf(a);
}
