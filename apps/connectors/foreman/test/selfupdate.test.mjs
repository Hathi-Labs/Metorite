// APP-4a (task 7340, metorite_forge.md §21.5): the signed check of an update. It is pure, so it needs no network and no disk.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import { UPDATE_KEYS } from '../src/selfupdate/keys.mjs';
import { MAX_MANIFEST_BYTES, checkFiles, checkUpdate, compareVersions, readKeys } from '../src/selfupdate/check.mjs';

const pair = () => { const k = crypto.generateKeyPairSync('ed25519'); return { secret: k.privateKey, hex: k.publicKey.export({ format: 'der', type: 'spki' }).subarray(-32).toString('hex') }; };
const [main, spare, stranger] = [pair(), pair(), pair()];
const keys = readKeys([main.hex, spare.hex]);
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const PROGRAM = { 'foreman.mjs': Buffer.from('// new'), 'package.json': Buffer.from('{"version":"0.2.0"}'), 'src/a.mjs': Buffer.from('') };
const entry = (path, bytes, platform = 'any') => ({ platform, path, size: bytes.length, sha256: sha(bytes) });
const body = (o = {}) => ({ product: 'foreman', version: '0.2.0', date: '2027-01-05T10:00:00Z', node: 20, files: Object.entries(PROGRAM).map(([p, b]) => entry(p, b)), ...o });
const here = { keys, current: '0.1.0', platform: 'win32-x64', node: '22.4.1' };
const check = (b, o = {}, by = main) => { const bytes = Buffer.isBuffer(b) ? b : Buffer.from(JSON.stringify(b)); return checkUpdate(bytes, crypto.sign(null, bytes, by.secret), { ...here, ...o }); };
const refuses = (reason, act, note) => assert.throws(act, (e) => e.reason === reason, note || reason);
const withFile = (o) => body({ files: [...body().files, { ...entry('src/b.mjs', Buffer.from('b')), ...o }] });

test('no key is pinned, so updates are off. A bad key refuses the whole list', () => {
  assert.equal(readKeys(UPDATE_KEYS), null);
  assert.equal(readKeys([main.hex]).length, 1);
  for (const list of [[''], ['zz'], [main.hex.toUpperCase()], [main.hex, 'x'], [main.hex, spare.hex, stranger.hex], [main.hex, main.hex], [main.hex.slice(2)], 'x', null]) refuses('bad_key', () => readKeys(list), JSON.stringify(list));
});

test('a key that lets anyone sign refuses the whole list, and no key refuses each file', () => {
  const low = ['00'.repeat(32), `01${'00'.repeat(31)}`, ...['ec', 'ed', 'ee'].map((b) => `${b}${'ff'.repeat(30)}7f`), '26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05', 'c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a'];
  for (const k of low) for (const sign of [0, 0x80]) { const b = Buffer.from(k, 'hex'); b[31] |= sign; refuses('bad_key', () => readKeys([main.hex, b.toString('hex')]), k); }
  for (const none of [null, undefined, []]) refuses('bad_key', () => check(body(), { keys: none }));
});

test('each of the two pinned keys signs, and no other key does', () => {
  assert.equal(check(body()).version, '0.2.0');
  assert.equal(check(body(), {}, spare).version, '0.2.0');
  refuses('bad_signature', () => check(body(), {}, stranger));
});

test('the signature holds over the exact bytes, and it comes before all other checks', () => {
  const bytes = Buffer.from(JSON.stringify(body())); const sig = crypto.sign(null, bytes, main.secret);
  assert.ok(checkUpdate(bytes, sig, here));
  refuses('bad_signature', () => checkUpdate(Buffer.concat([bytes, Buffer.from(' ')]), sig, here));
  refuses('bad_signature', () => checkUpdate(bytes, sig.subarray(1), here));
  refuses('bad_signature', () => checkUpdate(bytes, Buffer.alloc(0), here));
  refuses('bad_signature', () => checkUpdate(bytes, Buffer.from(sig.toString('hex')), here), 'hex text is no signature');
  refuses('bad_signature', () => checkUpdate(Buffer.from('not json'), sig, here), 'an unsigned file is never read');
  const long = (n) => Buffer.from(JSON.stringify(body()).padEnd(n));
  assert.ok(check(long(MAX_MANIFEST_BYTES)));
  refuses('bad_manifest', () => check(long(MAX_MANIFEST_BYTES + 1)));
});

test('a signed file of another product never passes', () => {
  for (const product of ['tally-bridge', 'Foreman', '', undefined, ['foreman']]) refuses('other_product', () => check(body({ product })), String(product));
});

test('the version only moves forward', () => {
  assert.equal(check(body()).why, null);
  assert.equal(check(body(), { current: '0.2.0' }).why, 'same');
  refuses('downgrade', () => check(body(), { current: '0.10.0' }), 'numbers, not text');
  refuses('replay', () => check(body(), { floor: '0.2.1' }));
  assert.ok(check(body(), { floor: '0.2.0' }), 'the verified version itself may still come');
  assert.equal(check(body(), { refused: ['0.2.0'] }).why, 'refused_version');
  assert.equal(check(body(), { refused: ['0.1.9'] }).why, null);
  assert.ok(compareVersions('1.0.0', '0.99.99') > 0 && compareVersions('1.2.3', '1.2.3') === 0 && compareVersions('1.2.3', '1.3.0') < 0);
});

test('a program that needs a newer Node waits', () => {
  assert.equal(check(body({ node: 23 })).why, 'old_node');
  for (const node of ['22.4.1', 'v22.4.1']) assert.equal(check(body({ node: 22 }), { node }).why, null, node);
  for (const node of ['v18.19.0', '', undefined, null, 'abc', '22']) assert.equal(check(body({ node: 20 }), { node }).why, 'old_node', String(node));
});

test('a verified file gives its version and date also when this machine cannot take it, so an older one never comes back', () => {
  const seen = [check(body({ version: '0.3.0', node: 99 })), check(body({ version: '0.3.0' }), { refused: ['0.3.0'] }), check(body({ version: '0.3.0' }), { current: '0.3.0' })];
  for (const o of seen) {
    assert.deepEqual(o.files, [], 'there is nothing to download');
    refuses('bad_files', () => checkFiles({ ...o, files: check(body()).files }, new Map(Object.entries(PROGRAM))), 'a caller that forgets `why` stops here');
    assert.deepEqual([o.version, o.date], ['0.3.0', '2027-01-05T10:00:00Z']);
    refuses('replay', () => check(body(), { floor: o.version }));
  }
});

test('a signed file with a wrong shape changes nothing', () => {
  for (const o of [{ version: '1.0' }, { version: 'v0.2.0' }, { version: '0.2.0-beta' }, { version: '00.2.0' }, { version: 2 }, { date: '2027-01-05' }, { date: '2027-13-45T99:00:00Z' }, { date: null }, { node: '20' }, { node: 0 }, { node: undefined }, { files: null }, { files: [] }, { files: [null] }, { files: body().files.slice(1) }, { files: body().files.slice(0, 1) }, { files: body().files.map((f) => ({ ...f, platform: 'win32-x64' })) }, { files: [...body().files, ...Array.from({ length: 998 }, (_, n) => entry(`src/n${n}.mjs`, Buffer.from('')))] }, { files: [...body().files, ...['x', 'y', 'z'].map((p) => ({ ...entry(p, Buffer.from('')), size: 100 * 1024 * 1024 }))] }]) refuses('bad_manifest', () => check(body(o)), JSON.stringify(o).slice(0, 80));
  for (const b of ['[]', 'null', '1', '{', '"x"']) refuses('bad_manifest', () => check(Buffer.from(b)), b);
  refuses('bad_manifest', () => check(Buffer.from([0x7b, 0xff, 0x7d])));
});

test('no file lands outside the program folder', () => {
  for (const path of ['../a', 'src/../../a', '/etc/a', 'C:/a', 'C:a', 'src\\a', 'src//a', './a', 'src/', '', '.git/a', 'src/a.', 'src/a ', 'a:b', 'nul', 'src/CON.mjs', 'aux/x.mjs', 'com1.txt', 'a\nb', 'é', 'x'.repeat(201), 7, null]) refuses('bad_manifest', () => check(withFile({ path })), JSON.stringify(path));
  refuses('bad_manifest', () => check(withFile({ path: 'SRC/A.mjs' })), 'Windows sees one file');
  refuses('bad_manifest', () => check(withFile({ path: 'src/a.mjs', platform: 'win32-x64' })), 'one platform may not replace a common file');
  refuses('bad_manifest', () => check(body({ files: [{ ...entry('src/a.mjs', Buffer.from('b')), platform: 'win32-x64' }, ...body().files] })), 'in any order');
  const both = (...more) => refuses('bad_manifest', () => check(body({ files: [...body().files, ...more.map(([p, platform]) => entry(p, Buffer.from('b'), platform))] })), JSON.stringify(more));
  both(['src/a.mjs/b']); both(['src']); both(['SRC']); both(['lib'], ['LIB/b']); both(['package.json/x']); both(['foreman.mjs/x', 'win32-x64']); both(['lib', 'win32-x64'], ['lib/b']); both(['lib/b/c', 'linux-x64'], ['lib', 'linux-x64']);
  assert.ok(check(body({ files: [...body().files, entry('lib', Buffer.from('b'), 'win32-x64'), entry('lib/b', Buffer.from('b'), 'linux-x64')] })), 'two platforms never meet');
  for (const o of [{ size: -1 }, { size: 1.5 }, { size: '1' }, { size: 2 ** 40 }, { sha256: 'x' }, { sha256: 'A'.repeat(64) }, { platform: 'win32' }, { platform: 'all' }, { platform: undefined }]) refuses('bad_manifest', () => check(withFile(o)), JSON.stringify(o));
});

test('a machine gets the common files and the files of its own platform', () => {
  const b = withFile({ path: 'app/foreman.exe', platform: 'win32-x64' });
  assert.equal(check(b).files.length, 4);
  assert.equal(check(b, { platform: 'linux-x64' }).files.length, 3);
  for (const platform of ['any', 'win32', 'sunos-x64', '', undefined]) refuses('bad_platform', () => check(b, { platform }), String(platform));
});

test('the files must be the files of the offer, each one and no other', () => {
  const offer = check(body()); const got = (o = {}) => new Map(Object.entries({ ...PROGRAM, ...o }).filter(([, v]) => v));
  checkFiles(offer, got());
  refuses('bad_files', () => checkFiles(offer, got({ 'src/a.mjs': null })), 'a file is not there');
  refuses('bad_files', () => checkFiles(offer, got({ 'src/more.mjs': Buffer.from('x') })), 'a file too many');
  refuses('bad_files', () => checkFiles(offer, got({ 'src/a.mjs': null, 'src/more.mjs': Buffer.from('') })), 'another name');
  refuses('bad_files', () => checkFiles(offer, got({ 'foreman.mjs': Buffer.from('// bad') })), 'the same size, another hash');
  refuses('bad_files', () => checkFiles(offer, got({ 'foreman.mjs': Buffer.from('// newer') })), 'another size');
});

test('the new program must say the version of the offer', () => {
  const old = Buffer.from('{"version":"0.1.0"}');
  const offer = check(body({ files: [entry('foreman.mjs', PROGRAM['foreman.mjs']), entry('package.json', old)] }));
  refuses('bad_files', () => checkFiles(offer, new Map([['foreman.mjs', PROGRAM['foreman.mjs']], ['package.json', old]])));
});

test('the check is pure: it imports crypto and nothing else, and it says no part of the file in an error', () => {
  const text = fs.readFileSync(new URL('../src/selfupdate/check.mjs', import.meta.url), 'utf8');
  assert.deepEqual([...text.matchAll(/^import .* from '(.+)';$/gm)].map((m) => m[1]), ['node:crypto']);
  assert.doesNotMatch(text, /Date\.now|new Date\(\)|process\.|import\(/);
  assert.throws(() => check(body({ product: 'secret-words' })), (e) => !e.message.includes('secret-words'));
});
