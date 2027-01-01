// The mask of the work log (SRV-5b, §23.5 C). The shared cases are the ones that
// tests/unit/test_foreman_log_wire.py gives to the Python of the server.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { isPairName, maskSaid, SAID_MAX, TEXT_MAX_BYTES } from '../src/worklogmask.mjs';

const CASES = JSON.parse(fs.readFileSync(new URL('../../../../tests/fixtures/work_log_mask_cases.json', import.meta.url), 'utf8'));
const MODULE = new URL('../src/worklogmask.mjs', import.meta.url).href;
const WINDOWS = { folder: 'C:\\code\\my proj', home: 'C:\\Users\\J S' };
const POSIX = { folder: '/srv/code/proj', home: '/home/js' };

test('each shared case gives the same result here as in Python, and a second mask changes nothing', () => {
  assert.ok(CASES.masked.length > 80 && CASES.kept.length > 5);
  for (const c of CASES.masked) {
    const out = maskSaid(c.parts.join(''));
    assert.equal(out, c.out, c.id);
    for (const leak of c.leak) assert.ok(!out?.includes(leak), c.id);
    assert.equal(maskSaid(String(out)), out, c.id);
  }
  for (const c of CASES.kept) assert.equal(maskSaid(c.text), c.out);
});

test('the value of a variable with a secret name goes, and each other value stays', () => {
  const env = { DB_PASS: 'hunter2-hunter2', NPM_TOKEN: 'abc+def.ghi', SHORT_KEY: 'x1y2z3', EDITOR: 'notepad-plus' };
  assert.equal(maskSaid('I saw hunter2-hunter2, abc+def.ghi, x1y2z3 and notepad-plus.', { env }), 'I saw <secret removed>, <secret removed>, x1y2z3 and notepad-plus.');
  assert.ok(isPairName('DB_PASSWORD') && isPairName('npm_token') && !isPairName('PATH'));
});

test('each path outside the project goes, a path in the project is short, and code between fences goes', () => {
  for (const [text, out, o] of [
    ['I read C:\\code\\my proj\\src\\a.ts and C:/code/my proj/b.ts.', 'I read src\\a.ts and b.ts.', WINDOWS],
    ['Also /c/code/my proj/c.ts here', 'Also c.ts here', WINDOWS],
    ['see C:\\Users\\J S\\x.txt ok', 'see <path removed> ok', WINDOWS],
    ['C:\\code\\my proj2\\x ok', '<path removed> ok', WINDOWS],
    ['\\\\srv\\share\\f.txt ok', '<path removed> ok', WINDOWS],
    ['I read /srv/code/proj/src/a.ts and /etc/passwd now', 'I read src/a.ts and <path removed> now', POSIX],
    ['see /home/js/.ssh/id ok', 'see <path removed> ok', POSIX],
    ['and/or src/a.ts, 3 / 4', 'and/or src/a.ts, 3 / 4', POSIX],
    ['a\n```js\nconst x = 1;\n```\nb', 'a [code removed] b', POSIX],
    ['a\n~~~\nconst x = 1;', 'a [code removed]', POSIX],
  ]) assert.equal(maskSaid(text, o), out, text);
});

test('a path goes also behind a mark of bold text, with two slashes, and between quotes with its spaces', () => {
  for (const [text, out, o] of [
    ['see **/data/acme/secret-plan.md** ok', 'see **<path removed> ok', POSIX],
    ['see */workspace/acme/a.md* ok', 'see *<path removed> ok', POSIX],
    ['see _/data/acme/x_ ok', 'see _<path removed> ok', POSIX],
    ['(**_/data/acme/x_**)', '(**_<path removed>', POSIX],
    ['see //data/acme ok', 'see <path removed> ok', POSIX],
    ['see _D:\\acme\\x_ ok', 'see _<path removed> ok', WINDOWS],
    ['see "/home/vj/Client Acme/merger plan.docx" ok', 'see "<path removed>" ok', POSIX],
    ["see '/data/Client Acme/merger plan.docx', ok", "see '<path removed>', ok", POSIX],
    ['see `D:\\Data\\Acme merger.docx` ok', 'see `<path removed>` ok', WINDOWS],
    ['see `\\\\srv\\Client Acme\\merger plan.docx` ok', 'see `<path removed>` ok', WINDOWS],
    ['see "C:\\code\\my proj\\src\\a b.ts" ok', 'see "src\\a b.ts" ok', WINDOWS],
    ['from "/data/a b" to `/data/c d`.', 'from "<path removed>" to `<path removed>`.', POSIX],
  ]) assert.equal(maskSaid(text, o), out, text);
  for (const text of ['and/or, 3/4, a*b, a*b/c, snake_case and _so_', 'run `npm run a/b`', 'each */5 minutes', 'src/**/*.ts and **/*.ts', 'x = 1; // a note', '"/" and "a/b c"', "it's 1/2 of 'a b'"]) assert.equal(maskSaid(text, POSIX), text);
});

test('hidden characters go first, so they hide no secret', () => {
  const key = `sk-${'ant-'}${'Zq7Xw9Kd2Lm4Pv8RJ6sF1gY0'}`;
  for (const c of ['\u{200B}', '\u{2060}', '\u{E0041}', '\u{FE0F}', '\u{0}']) {
    const out = maskSaid(`key ${key.slice(0, 9)}${c}${key.slice(9)} ok`);
    assert.equal(out, 'key <secret removed> ok', JSON.stringify(c));
  }
  assert.equal(maskSaid('a\u{200B}b'), 'ab');
});

test('a token of 43 characters with no prefix goes, also when a line break cuts it', () => {
  // Here and not in the shared cases: `_broken` of the server does not look for this form.
  const token = 'Zq7Xw9Kd2Lm4Pv8RJ6sF1gY0aEiO2' + 'uQ5tB5nC3hJ1mW';
  assert.equal(token.length, 43);
  assert.equal(maskSaid(`It is ${token} ok`), 'It is <secret removed> ok');
  for (const gap of ['\n', '\r\n', '  \n\t  ']) for (const at of [1, 8, 21, 42]) {
    const [a, b] = [token.slice(0, at), token.slice(at)];
    for (const [pre, post, out] of [['It is ', ' ok', 'It is <secret removed> ok'], ['', '', '<secret removed>'], ['', '\nNext line', '<secret removed> Next line'], [`${'w '.repeat(60)}(`, ').', null]]) {
      const got = maskSaid(pre + a + gap + b + post);
      if (out) assert.equal(got, out, JSON.stringify([gap, at, post]));
      assert.ok(!got?.includes(b.slice(0, 8)) || b.length < 8, String(got)); assert.ok(!got?.includes(a) || at < 8, String(got));
    }
  }
  assert.equal(maskSaid(`${token.slice(0, 14)}\n${token.slice(14, 28)}\n${token.slice(28)}\nDone`), '<secret removed> Done');
  for (const plain of ['I read the READMEfile1\nand ABCDE', `${token.slice(0, 20)}\n\n${token.slice(20)}`]) assert.equal(maskSaid(plain), plain.replace(/\n+/g, ' '), 'the control: no token, and an empty line ends a run');
});

test('the cut counts code points and splits no character, and a text over 64 KB gives nothing', () => {
  const out = maskSaid('\u{1F600}'.repeat(SAID_MAX + 100));
  assert.equal([...String(out)].length, SAID_MAX);
  assert.ok(String(out).endsWith('\u{2026}') && !/\p{Cs}/u.test(String(out)));
  assert.equal(maskSaid('a'.repeat(SAID_MAX)), 'a'.repeat(SAID_MAX));
  assert.equal(maskSaid('a'.repeat(TEXT_MAX_BYTES + 1)), null);
  for (const none of ['', ' \n ', '\u{200B}']) assert.equal(maskSaid(none), null);
});

test('a step that throws drops the text', () => {
  assert.equal(maskSaid('hello'), 'hello');
  assert.equal(maskSaid('hello', { env: { get MY_TOKEN() { throw new Error('x'); } } }), null);
  assert.equal(maskSaid(/** @type {any} */ ({ replace: () => 'x' })), null);
});

/** The first line of a private key, in two parts: the fence of test_foreman_release.py looks for the whole one. */
const HEAD = `-----BEGIN ${'PRIVATE KEY'}-----`;

/** The longest time of one text, from a child that ends from outside: a regex that hangs cannot stop itself. @param {string} body */
const worst = (body, timeout) => spawnSync(process.execPath, ['--input-type=module', '-e', body], { encoding: 'utf8', timeout, windowsHide: true });

test('no hostile text makes the mask slow', { timeout: 200000 }, () => {
  const stuck = worst(`const t=${JSON.stringify('a'.repeat(40) + '!')};/(a+)+$/.test(t);console.log(0)`, 1500);
  assert.equal(stuck.stdout, '', 'the limit finds a bad pattern');
  const pieces = ['s\n', 'sk-\n', 'token=', 'token:"', '1&token=x', 'a-', 'password: a\n', 'mbt_', 'mbt_a\n', 'aB3-', 'AAAA1', `${'a'.repeat(43)} `, 'AKIA\n',
    '**/a', '_/a', '*_/', '*', '_', '//', '"/a', "'/a ", '`/a b', '`D:\\a b', '"\\\\a ', '"/a\'/a`/a',
    '`', '```\n', '``` `', '~~~\n', '/', '/a', 'C:\\', 'C:\\a b', '\\\\a ', '\\', 'a@', 'a@b.', 'a.', 'a://', HEAD, '-----BEGIN A B C D ', '\\n', 'ya29.a.', 'eyJa.', 'password=\\"', "'", 'bearer ', '<secret removed>', 'C:/a b/', '\u{E9}', '\u{1D4B3}', ' ', '\t'];
  const r = worst(`const { maskSaid } = await import(${JSON.stringify(MODULE)});
    let most = [0, ''];
    for (const p of ${JSON.stringify(pieces)}) for (const pre of ['', 'password="', 'C:\\\\', ${JSON.stringify(`${HEAD}\n`)}]) {
      let t = pre + p.repeat(Math.ceil(65000 / p.length)); while (Buffer.byteLength(t) > 65500) t = t.slice(0, Math.floor(t.length * 0.9));
      const a = performance.now(); maskSaid(t + '!', { env: { MY_TOKEN: 'aaaaaaaa' }, folder: 'C:\\\\work\\\\a b', home: '/home/a' });
      const ms = performance.now() - a; if (ms > most[0]) most = [ms, pre + p];
    }
    console.log(JSON.stringify(most));`, 180000);
  assert.ok(r.stdout, `the mask hangs: ${r.stderr}`);
  const [ms, piece] = JSON.parse(r.stdout);
  assert.ok(ms < 5000, `${ms} ms for ${JSON.stringify(piece)}`);
});
