// FORGE-W10: the account of this machine for the report: the CLI, then the add-ons, then the wire item.
import test from 'node:test';
import assert from 'node:assert/strict';
import { forgetAddons, reportedAccounts } from '../src/accountreport.mjs';

const base = () => ({ found: true, signedIn: 'yes', name: 'vijay@example.com', plan: 'max' });
const load = (...addons) => async () => ({ addons });

test('an add-on adds the use in percent, and it loads once', async () => {
  forgetAddons();
  let loads = 0;
  const addon = { id: 'hub', account: async () => ({ usage: { weekly: { percent: 47, resetsAt: '2026-12-18T00:00:00Z' } } }) };
  const l = async () => { loads += 1; return { addons: [addon] }; };
  const a = await reportedAccounts({ account: base, load: l });
  const b = await reportedAccounts({ account: base, load: l });
  assert.equal(a[0].weekly_pct, 47);
  assert.equal(b[0].weekly_pct, 47);
  assert.equal(loads, 1);
});

test('a broken add-on, or one that fails to load, adds nothing and breaks nothing', async () => {
  forgetAddons();
  const bad = { id: 'bad', account: async () => { throw new Error('boom'); } };
  const l = await reportedAccounts({ account: base, load: load(bad, { id: 'none' }) });
  assert.equal(l[0].weekly_pct, null);
  forgetAddons();
  const l2 = await reportedAccounts({ account: base, load: async () => { throw new Error('no folder'); } });
  assert.equal(l2[0].plan, 'max');
  forgetAddons();
});

test('an unknown account gives no list, with or without an add-on', async () => {
  forgetAddons();
  assert.equal(await reportedAccounts({ account: () => ({ found: false, signedIn: 'unknown' }), load: load() }), null);
  forgetAddons();
});
