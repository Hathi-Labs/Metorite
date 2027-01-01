// APP-3a (task 7339, metorite_forge.md §22.3): what the buttons of the Foreman app run. The page only asks. The app shows
// a system dialog, and then it runs a command of this file. Every home is a sandbox, and Metorite is a fake.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { newToken, PERSON, world } from './forge-helpers.mjs';
import { allowedFolders, bindings, commandFolders, commandsAllowed, saveCopy } from '../src/store.mjs';
import { freeLabel } from '../src/bindings.mjs';
import { connectClipboard } from '../src/clipboard.mjs';
import { connectCode } from '../src/connect.mjs';
import { connectionFile, connectionInfo, hasRunner, saveConnection, savedProject } from '../src/connection.mjs';
import { setupSteps } from '../src/screen/steps.mjs';

const ORG = '11111111-2222-4333-8444-555555555555';
const P1 = '0aaaaaaa-2222-4333-8444-555555555555';
const P2 = '0bbbbbbb-2222-4333-8444-555555555555';
const at = (name, body) => world(name, {}, async (f) => { f.set({ who: { organization_id: ORG } }); await body(f); });
/** The connection with a saved project, as `connect --code` leaves it. */
const withProject = async (f, project = P1) => {
  const runner = newToken();
  f.set({ runnerToken: runner, who: { organization_id: ORG } });
  await connectCode({ readSecret: async () => `${f.token}.${runner}${project ? `.${project}` : ''}` });
};
const folder = (f, name) => { const d = path.join(f.root, name); fs.mkdirSync(d); return fs.realpathSync.native(d); };
const plan = (f, d, env = PERSON) => f.run(['allow', '--project', 'saved', '--plan', '--json', '--', d], { env });
const yes = (f, p, right) => f.run(['allow', `--project=${p.project.id}`, `--label=${p.label}`, '--exact', right, '--json', '--', p.folder], { env: PERSON });

at('the setup code leaves its project, and a new sign-in replaces it', async (f) => {
  await withProject(f);
  assert.equal(savedProject(), P1);
  await withProject(f, null);
  assert.equal(savedProject(), null);
  await withProject(f);
  saveConnection({ token: f.token, email: 'me@example.invalid', machine: 'My PC', organizationId: ORG });
  assert.equal(savedProject(), null);
});

at('the plan names the real folder and the project, and it changes nothing', async (f) => {
  await withProject(f);
  f.set({ projectName: 'Web\u202esite\nnow' });
  const d = folder(f, '-shop');
  const r = plan(f, d);
  assert.equal(r.code, 0, r.out + r.err);
  assert.deepEqual([r.json.folder, r.json.label, r.json.project.id, r.json.commands], [d, '-shop', P1, false]);
  assert.doesNotMatch(r.json.project.name, /[\p{C}]/u, 'the name can change no other word of the dialog');
  assert.deepEqual(bindings(), []);
  assert.deepEqual(f.run(['allow', '--list', '--json']).json.allowed.includes(d), false);
});

at('after a yes, the folder gets the right that the person chose, and files only takes the old one away', async (f) => {
  await withProject(f);
  const d = folder(f, '-shop');
  const p = plan(f, d).json;
  assert.equal(yes(f, p, '--commands').json.commands, true);
  assert.deepEqual(commandFolders(), [d]);
  assert.equal(plan(f, d).json.commands, true);
  assert.equal(yes(f, plan(f, d).json, '--files-only').json.commands, false);
  assert.deepEqual(commandFolders(), []);
  assert.deepEqual(bindings().map((b) => [b.folder, b.label, b.projectId]), [[d, '-shop', P1]]);
  const both = f.run(['allow', d, '--project', P1, '--label', 'x', '--commands', '--files-only', '--json'], { env: PERSON });
  assert.match(both.json.error, /not both/);
});

at('with no saved project, one project of the folders is enough, and two are not', async (f) => {
  await withProject(f, null);
  const [a, b, c] = ['a', 'b', 'c'].map((n) => folder(f, n));
  assert.match(plan(f, a).json.error, /does not know which project/);
  f.run(['allow', a, '--project', P1, '--label', 'a'], { env: PERSON });
  assert.equal(plan(f, c).json.project.id, P1);
  f.run(['allow', b, '--project', P2, '--label', 'b'], { env: PERSON });
  assert.match(plan(f, c).json.error, /does not know which project/);
});

at('a folder that has a project keeps it, also when the setup code names another one', async (f) => {
  await withProject(f);
  const [a, c] = ['a', 'c'].map((n) => folder(f, n));
  f.run(['allow', a, '--project', P2, '--label', 'mine'], { env: PERSON });
  assert.deepEqual([plan(f, a).json.project.id, plan(f, a).json.label], [P2, 'mine']);
  yes(f, plan(f, a).json, '--files-only');
  assert.equal(bindings()[0].projectId, P2);
  assert.equal(plan(f, c).json.project.id, P1, 'a new folder takes the project of the setup code');
});

at('two projects are no problem for a folder that has one', async (f) => {
  await withProject(f, null);
  const [a, b] = ['a', 'b'].map((n) => folder(f, n));
  f.run(['allow', a, '--project', P2, '--label', 'a'], { env: PERSON });
  f.run(['allow', b, '--project', P1, '--label', 'b'], { env: PERSON });
  assert.equal(plan(f, a).json.project.id, P2);
});

at('a folder that comes out of the list says which folder above still lets agents in', async (f) => {
  await withProject(f);
  const code = folder(f, 'code'); const shop = folder(f, path.join('code', 'shop'));
  const off = (...o) => f.run(['disallow', ...o, '--json', '--', shop], { env: PERSON }).json;
  f.run(['allow', code, '--commands'], { env: PERSON });
  assert.deepEqual(off('--plan'), { folder: shop, listed: false, above: { folder: code, commands: true }, inside: [] });
  f.run(['allow', shop], { env: PERSON });
  assert.equal(commandsAllowed(shop), false);
  assert.deepEqual(off('--plan'), { folder: shop, listed: true, above: { folder: code, commands: true }, inside: [] });
  assert.ok(allowedFolders().includes(shop), 'the plan changes nothing');
  assert.deepEqual(off('--exact'), { removed: true, folder: shop, above: { folder: code, commands: true }, inside: [] });
  assert.equal(plan(f, shop).json.commands, true, 'the plan says the right that counts now, also from a folder above');
  f.run(['disallow', code], { env: PERSON });
  assert.deepEqual(off('--plan'), { folder: shop, listed: false, above: null, inside: [] });
});

at('a folder that comes out of the list says which folders inside it stay', async (f) => {
  await withProject(f);
  const code = folder(f, 'code'); const [shop, site] = ['shop', 'site'].map((n) => folder(f, path.join('code', n)));
  folder(f, 'code2');
  f.run(['allow', code], { env: PERSON }); f.run(['allow', shop, '--commands'], { env: PERSON }); f.run(['allow', site], { env: PERSON }); f.run(['allow', path.join(f.root, 'code2')], { env: PERSON });
  const off = (...o) => f.run(['disallow', ...o, '--json', '--', code], { env: PERSON }).json;
  const inside = [{ folder: shop, commands: true }, { folder: site, commands: false }];
  assert.deepEqual(off('--plan'), { folder: code, listed: true, above: null, inside });
  assert.deepEqual((await plan(f, code)).json.inside, inside, 'the question to allow it names them too');
  assert.deepEqual(off('--exact').inside, inside);
  assert.equal(commandsAllowed(shop), true);
});

at('the name of a folder around it changes no other word of the question', async (f) => {
  await withProject(f);
  const code = folder(f, 'code'); const odd = folder(f, path.join('code', 'x\u202egnp\u2028Safe'));
  f.run(['allow', odd], { env: PERSON });
  const r = f.run(['disallow', '--plan', '--json', '--', code], { env: PERSON }).json;
  assert.deepEqual([r.listed, r.inside], [false, [{ folder: path.join(code, 'x?gnp?Safe'), commands: false }]]);
});

at('a copy that Foreman made is open because of its project', async (f) => {
  await withProject(f);
  const project = folder(f, 'proj'); const copy = folder(f, 'copy');
  f.run(['allow', project, '--commands'], { env: PERSON });
  saveCopy(copy, { repo: project, ready: true });
  assert.deepEqual(f.run(['disallow', '--plan', '--json', '--', copy], { env: PERSON }).json, { folder: copy, listed: false, above: { folder: project, commands: true }, inside: [] });
});

at('after the question, a link in place of the folder changes nothing', async (f) => {
  await withProject(f);
  const swap = folder(f, 'swap'); const victim = folder(f, 'victim');
  const p = plan(f, swap).json;
  fs.rmdirSync(swap); fs.symlinkSync(victim, swap, 'junction');
  assert.match(yes(f, p, '--commands').json.error, /another one now/);
  assert.deepEqual(bindings(), []);
  f.run(['allow', victim], { env: PERSON });
  assert.match(f.run(['disallow', '--exact', '--json', '--', swap], { env: PERSON }).json.error, /another one now/);
  assert.deepEqual(allowedFolders().includes(victim), true);
});

at('a folder with a hidden character gets no question', async (f) => {
  await withProject(f);
  for (const n of ['x\u202egnp', 'a\u2028b', 'a\u200bb', 'a\u00a0\u00a0\u00a0b']) {
    const d = folder(f, n);
    assert.match(plan(f, d).json.error, /hidden character/);
    assert.match(f.run(['disallow', '--plan', '--json', '--', d], { env: PERSON }).json.error, /hidden character/);
  }
});

at('a word that would do nothing is refused, and nothing changes', async (f) => {
  await withProject(f);
  const d = folder(f, 'shop');
  for (const o of [['--plan'], ['--exact'], ['--commands', '--files-only']]) assert.match(f.run(['allow', d, ...o, '--json'], { env: PERSON }).json.error, /only with --project/);
  assert.deepEqual([allowedFolders().includes(d), commandFolders()], [false, []]);
});

at('a mistyped folder gives a label and no error, so the installer can ask again', async (f) => {
  await withProject(f);
  const d = folder(f, 'shop');
  f.run(['allow', d, '--project', P1, '--label', 'shop'], { env: PERSON });
  assert.equal(freeLabel(path.join(f.root, 'typo')), 'typo');
});

at('with no answer or no name from Metorite, there is no question', async (f) => {
  await withProject(f);
  const d = folder(f, 'shop');
  f.set({ projectName: '' });
  assert.match(plan(f, d).json.error, /did not say the name/);
  f.set({ status: 500 });
  assert.equal(plan(f, d).code, 1);
  assert.deepEqual(bindings(), []);
});

at('an agent gets no plan, no folder, no add-on and no session for other devices', async (f) => {
  await withProject(f);
  const d = folder(f, 'shop');
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) {
    const env = { ...PERSON, [k]: '1' };
    assert.match(plan(f, d, env).json.error, /A person must bind a folder/);
    assert.match(f.run(['addon', 'add', d, '--json'], { env }).json.error, /A person must add/);
    assert.match(f.run(['config', 'remoteControl', 'on', '--json'], { env }).json.error, /A person must let/);
  }
  assert.equal(f.run(['config', 'remoteControl', 'off', '--json'], { env: { ...PERSON, CLAUDECODE: '1' } }).code, 0);
});

test('the steps ask for the closed list only, and each one keeps its command for a browser', () => {
  const steps = (o) => setupSteps({ claude: { found: true, signedIn: 'yes' }, connected: true, runner: true, folder: false, on: false, watching: false, agentsUrl: 'https://x.invalid', ...o });
  const asks = [...steps({}), ...steps({ on: true })].filter((s) => s.ask);
  assert.deepEqual([...new Set(asks.map((s) => s.ask.name))].sort(), ['folder', 'resume', 'service']);
  asks.push(steps({ connected: false }).find((s) => s.ask));
  assert.equal(asks.at(-1).ask.name, 'connect');
  for (const s of asks) assert.ok(s.command);
  assert.equal(steps({ runner: false }).find((s) => s.id === 'folder').ask, undefined, 'a folder with no project has no dialog yet');
});

test('B21 B23 the step to connect has the ask, the command and the link, and a live connection has no ask', () => {
  const all = (o) => setupSteps({ claude: { found: true, signedIn: 'yes' }, connected: true, runner: true, folder: false, on: false, watching: false, agentsUrl: 'https://x.invalid', ...o });
  const step = (o) => all(o).find((s) => s.id === 'metorite');
  for (const o of [{ connected: false, runner: false }, { refused: 'revoked' }]) {
    const s = step(o);
    assert.deepEqual([s.done, s.ask.name, s.command, s.link.url], [false, 'connect', 'foreman connect --code', 'https://x.invalid']);
  }
  assert.equal(step({}).ask, undefined, 'connected');
  assert.equal(step({ refused: 'later' }).ask, undefined, 'a refusal that can pass asks for no new code');
  assert.equal(all({ connected: false, claude: { found: true, signedIn: 'no' } }).find((s) => !s.done).id, 'claude', 'Claude Code comes first, with its command');
});

at('B20 from no connection to the service with no typed command: connect, choose a folder, and the next ask is the service', async (f) => {
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) delete process.env[k];
  fs.rmSync(connectionFile(), { force: true });
  const runner = newToken(); f.set({ runnerToken: runner });
  let text = `${f.token}.${runner}.${P1}`;
  const clipboard = { read: () => text, clear: (c) => { if (c === text) text = ''; return true; } };
  const next = (o) => setupSteps({ claude: { found: true, signedIn: 'yes' }, connected: connectionInfo() !== null, runner: hasRunner(), folder: bindings().length > 0, on: true, watching: false, agentsUrl: 'https://x.invalid', ...o }).find((s) => !s.done);
  assert.equal(next().ask.name, 'connect');
  const { check } = await connectClipboard({ clipboard, platform: 'win32' });
  await connectClipboard({ clipboard, platform: 'win32', who: check });
  assert.deepEqual([text, next().ask.name], ['', 'folder']);
  const p = plan(f, folder(f, 'shop')).json;
  assert.equal(p.project.id, P1);
  assert.equal(yes(f, p, '--files-only').code, 0);
  assert.equal(next().ask.name, 'service');
});
