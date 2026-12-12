// FORGE-W10: the `accounts` list of the sync report. No name, address or token leaves the machine.
import test from 'node:test';
import assert from 'node:assert/strict';
import { accountId, accountsOf } from '../src/accountwire.mjs';

const KEYS = ['id', 'provider', 'plan', 'live', 'session_pct', 'session_resets_at', 'weekly_pct', 'weekly_resets_at', 'usage_error'];
const signed = (over = {}) => ({ found: true, signedIn: 'yes', name: 'vijay@example.com', plan: 'max', ...over });

test('a signed-in account gives one item with the keys of the wire and no name', () => {
  const l = accountsOf(signed());
  assert.equal(l.length, 1);
  assert.deepEqual(Object.keys(l[0]), KEYS);
  assert.match(l[0].id, /^[0-9a-f]{12}$/);
  assert.equal(l[0].provider, 'claude');
  assert.equal(l[0].live, true);
  assert.equal(l[0].plan, 'max');
  assert.equal(l[0].weekly_pct, null);
  assert.equal(JSON.stringify(l).includes('vijay'), false);
  assert.equal(JSON.stringify(l).includes('example.com'), false);
});

test('the id holds for one account and differs for another domain', () => {
  assert.equal(accountId('vijay@example.com'), accountId('Vera@Example.com'));
  assert.notEqual(accountId('vijay@example.com'), accountId('vijay@other.org'));
  assert.match(accountId(null), /^[0-9a-f]{12}$/);
});

test('the use comes from an add-on, and a bad value becomes null', () => {
  const l = accountsOf(signed({ usage: { fiveHour: { percent: 12.34, resetsAt: '2026-12-13T10:00:00Z' }, weekly: { percent: 'x', resetsAt: 'no' } } }));
  assert.equal(l[0].session_pct, 12.3);
  assert.equal(l[0].session_resets_at, '2026-12-13T10:00:00.000Z');
  assert.equal(l[0].weekly_pct, null);
  assert.equal(l[0].weekly_resets_at, null);
  assert.equal(accountsOf(signed({ usage: { weekly: { percent: 250 } } }))[0].weekly_pct, 100);
});

test('a plan with an address or a control character is dropped', () => {
  assert.equal(accountsOf(signed({ plan: 'a@b.c' }))[0].plan, null);
  assert.equal(accountsOf(signed({ plan: 'max\u0000' }))[0].plan, null);
  assert.equal(accountsOf(signed({ plan: null }))[0].plan, null);
});

test('signed out gives an empty list, and an unknown answer gives no list', () => {
  assert.deepEqual(accountsOf(signed({ signedIn: 'no' })), []);
  assert.equal(accountsOf(signed({ signedIn: 'unknown' })), null);
  assert.equal(accountsOf({ found: false, signedIn: 'unknown' }), null);
  assert.equal(accountsOf(null), null);
});

test('a reset time with a year of more than 4 digits, or a number, becomes null', () => {
  const l = accountsOf(signed({ usage: { fiveHour: { percent: 1, resetsAt: '+012000-01-01T00:00:00Z' }, weekly: { percent: 2, resetsAt: 1765620000 } } }));
  assert.equal(l[0].session_resets_at, null);
  assert.equal(l[0].weekly_resets_at, null);
});
