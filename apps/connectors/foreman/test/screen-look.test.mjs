// APP-2 (task 7338): the page has the approved look, and it only reads.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const web = (n) => fs.readFileSync(new URL(`../src/screen/web/${n}`, import.meta.url), 'utf8');

test('each id that the script asks for is in the page, one time', () => {
  const html = web('index.html');
  const ids = [...html.matchAll(/ id="([\w-]+)"/g)].map((m) => m[1]);
  assert.equal(new Set(ids).size, ids.length);
  for (const [, id] of web('screen.js').matchAll(/\$\('([\w-]+)'\)/g)) assert.ok(ids.includes(id), id);
});

test('the page changes nothing itself: a button only asks the app, by one word of a closed list', () => {
  const js = web('screen.js');
  assert.equal(js.match(/foreman-ask:/g).length, 1);
  assert.match(js, /if \(!IN_APP \|\| !ASKS\.includes\(name\)\) return null;/);
  const rust = fs.readFileSync(new URL('../../foreman_app/src/gate.rs', import.meta.url), 'utf8');
  const known = [...rust.matchAll(/"foreman-ask:([a-z-]+)" =>/g)].map((m) => m[1]).sort();
  assert.deepEqual(js.match(/const ASKS = \[([^\]]+)\]/)[1].match(/[a-z-]+/g).sort(), known, 'the page and the app know the same words');
  assert.ok(fs.readFileSync(new URL('../../foreman_app/src/main.rs', import.meta.url), 'utf8').includes(`.user_agent("${js.match(/IN_APP = navigator\.userAgent === '(\w+)'/)[1]}")`));
  assert.doesNotMatch(web('index.html') + web('screen.js'), /role', 'switch'|role="switch"|<(input|select|textarea)|el\('(input|select|textarea)'|createElement\('input'|method: 'POST'/);
});

test('a button rests for 3 seconds after its press, also when the page draws it again', () => {
  const code = web('screen.js').replace(/\r\n/g, '\n').match(/const IN_APP = [\s\S]*?function asker[\s\S]*?\n}\n/)[0];
  let now = 1000; const timers = []; const location = {};
  const asker = new Function('navigator', 'el', 'location', 'setTimeout', 'performance', `${code}; return asker;`)({ userAgent: 'MetoriteForeman' }, () => ({ dataset: {}, disabled: false }), location, (f, ms) => timers.push([f, ms]), { now: () => now });
  const first = asker('folder', 'x');
  assert.equal(first.disabled, false);
  first.onclick();
  assert.deepEqual([first.disabled, location.href, timers[0][1]], [true, 'foreman-ask:folder', 3000]);
  now += 1000;
  const again = asker('folder', 'x');
  assert.deepEqual([again.disabled, timers[1][1]], [true, 2000]);
  assert.equal(asker('resume', 'x').disabled, false, 'another button is free');
  timers[1][0](); now += 2000;
  assert.deepEqual([again.disabled, asker('folder', 'x').disabled], [false, false]);
});

test('the server of the page takes a POST at one route of its own, and it starts Claude Code only', () => {
  const own = fs.readFileSync(new URL('../src/screen/server.mjs', import.meta.url), 'utf8');
  assert.deepEqual(own.match(/method === 'POST' && u\.pathname === '[^']+'/g), ["method === 'POST' && u.pathname === '/api/launch'"]);
  // The route above, the two words of the add-on route, and the call to our own server. One more POST is a new route.
  assert.equal(own.match(/['"`]POST['"`]/g)?.length, 4);
});

test('each colour of the page is a token, and light holds each token of dark', () => {
  const css = web('screen.css');
  const [dark, light] = [...css.matchAll(/:root \{([^}]*)\}/g)].map((m) => new Set([...m[1].matchAll(/(--[\w-]+):\s*(?:#|rgb)/g)].map((x) => x[1])));
  assert.ok(dark.size > 10);
  assert.deepEqual([...dark].sort(), [...light].sort());
  const rest = css.replace(/:root \{[^}]*\}/g, '');
  assert.deepEqual([...new Set(rest.match(/#[0-9a-f]{3,6}\b(?=[;\s}])|hsl\(|rgb\(/gi) || [])], ['#fff'], 'white text on a filled button is the one fixed colour');
  for (const [, t] of rest.matchAll(/var\((--[\w-]+)\)/g)) assert.ok(css.includes(`${t}:`), t);
});

test('a new page with an old engine says so, and draws nothing from a state with no list of agents', () => {
  const js = web('screen.js').replace(/\r\n/g, '\n');
  assert.match(js, /if \(!s\.setup \|\| !s\.program \|\| !s\.here\) \{ \$\('stale'\)\.textContent = .*; setTimeout\(tick, next\); return; \}\n\s*window\.__state = s; render\(s\);/);
});
