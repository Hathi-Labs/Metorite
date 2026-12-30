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

test('the page has no control that looks as if it changes a setting', () => {
  // APP-3 adds the buttons, each with a dialog of the app (metorite_forge.md 21.3).
  assert.doesNotMatch(web('index.html') + web('screen.js'), /role', 'switch'|role="switch"|<(input|select|textarea)|el\('(input|select|textarea)'|createElement\('input'|method: 'POST'|foreman-ask:/);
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
