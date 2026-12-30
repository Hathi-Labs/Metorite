// APP-3a (task 7339, metorite_forge.md §21.3): what the buttons of the Foreman app run. The page only asks. The app shows
// a system dialog, and then it runs a command of this file. Every home is a sandbox, and Metorite is a fake.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { newToken, PERSON, world } from './forge-helpers.mjs';
import { bindings, commandFolders } from '../src/store.mjs';
import { connectCode } from '../src/connect.mjs';
import { saveConnection, savedProject } from '../src/connection.mjs';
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
const yes = (f, p, right) => f.run(['allow', `--project=${p.project.id}`, `--label=${p.label}`, right, '--json', '--', p.folder], { env: PERSON });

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
  for (const s of asks) assert.ok(s.command);
  assert.equal(steps({ runner: false }).find((s) => s.id === 'folder').ask, undefined, 'a folder with no project has no dialog yet');
});
