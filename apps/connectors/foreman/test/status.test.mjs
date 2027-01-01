// FORGE-APP APP-6 (task 7342): `foreman status`, `pause`, `resume` and `log`, for a server with no screen.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { installFake, sandbox, until } from './helpers.mjs';
import { forge, MACHINE, ME } from './forge-helpers.mjs';
import { MetoriteError } from '../src/metorite.mjs';
import { statusReport } from '../src/status.mjs';

const fx = JSON.parse(fs.readFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixtures', 'machines-map.json'), 'utf8'));
const map = (/** @type {(r:any)=>any} */ change) => async () => ({ map: { ...fx.map, runs: fx.map.runs.map(change) }, machines: fx.machines });
const nobodyAsks = map((r) => (r.state === 'awaiting' ? { ...r, state: 'working' } : r));
/** The file that the watcher writes at each look. */
const looked = (home, over = {}) => {
  fs.mkdirSync(path.join(home, 'watch'), { recursive: true });
  fs.writeFileSync(path.join(home, 'watch', 'status.json'), JSON.stringify({ at: Date.now() - 5000, state: 'All is well.', waitS: 30, loop: true, trouble: [], refused: null, ...over }));
};
const mine = (name, body) => test(name, { timeout: 120000 }, async () => { const sb = sandbox(); try { await body(sb); } finally { sb.cleanup(); } });
const connected = (name, body) => test(name, { timeout: 120000 }, async () => {
  const saved = { ...process.env };
  const f = await forge();
  Object.assign(process.env, f.env);
  try { await body(f); } finally { for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k]; Object.assign(process.env, saved); await f.cleanup(); }
});

connected('status: one look shows the link, each agent that runs and that nothing needs a person', async (f) => {
  looked(f.home);
  installFake(f.bin, 'claude', 'fake-claude.cjs'); // this one can hang
  const r = f.run(['start', '--agent', 'claude', '--folder', f.work, '--name', 'fix the door', '--job', 'HANG', '--json']);
  assert.equal(r.code, 0, r.out + r.err);
  await until(() => f.run(['jobs', '--json']).json.jobs.some((j) => j.status === 'running'));
  const s = await statusReport({ read: nobodyAsks });
  assert.deepEqual(s.out.needs, []);
  assert.equal(s.out.questions, 0);
  assert.deepEqual([s.out.running, s.out.jobs.map((j) => [j.id, j.agent, j.name, j.status])], [1, [[r.json.id, 'claude', 'fix the door', 'running']]]);
  const lines = s.text.split('\n');
  assert.match(lines[0], new RegExp(`^Metorite: ${ME} on ${MACHINE}\\. The last check was \\d+ seconds ago\\. All is well\\.$`));
  assert.equal(lines[1], 'New agents: on.');
  assert.equal(lines[2], 'Agents that run here: 1 of 4.');
  assert.ok(lines[3].startsWith(`  ${r.json.id}  running  claude "fix the door"  ${f.work}  started `), lines[3]);
  assert.equal(lines[4], 'Nothing needs a person.');
  assert.equal(lines.length, 5);
});

connected('status: a question, a task that no agent could take and a step of the set-up need a person', async (f) => {
  const task = '11111111-2222-4333-8444-555555555555';
  looked(f.home, { trouble: [{ task, reason: 'The folder is gone.', dead: true }] });
  const { out, text } = await statusReport({ read: map((r) => r) });
  assert.equal(out.questions, 1);
  assert.match(out.needs[0], /^1 agent waits for your answer\. https:\/\/app\.metorite\.com\/projects\?task=/);
  assert.ok(out.needs.some((n) => n.includes(task) && n.includes('The folder is gone.')), text);
  assert.match(text, /\nNeeds a person:\n {2}1 agent waits/);
  // The watcher ended.
  looked(f.home, { at: Date.now() - 3600000 });
  const late = await statusReport({ read: nobodyAsks });
  assert.match(late.text, /Foreman does not look for new work now\./);
  assert.deepEqual(late.out.needs, ['Not done yet: New agents can start here. Run: foreman watch']);
});

connected('status: no answer of Metorite never reads as "nothing needs a person"', async (f) => {
  looked(f.home);
  const r = await statusReport({ read: async () => { throw new MetoriteError('down'); } });
  assert.equal(r.out.questions, null);
  assert.ok(r.out.questionsProblem);
  assert.match(r.text, /\nNothing on this machine needs a person\.\nForeman does not know if an agent waits for your answer\. /);
  assert.doesNotMatch(r.text, /Nothing needs a person\./);
  const odd = await statusReport({ read: async () => { throw new TypeError('secret detail'); } });
  assert.doesNotMatch(odd.text, /secret detail/);
  // A machine that Metorite refuses says so, and it says what to do.
  looked(f.home, { refused: 'revoked' });
  const no = await statusReport({ read: async () => { throw new MetoriteError('revoked'); } });
  assert.match(no.text, /Metorite does not accept this machine now\./);
  assert.equal(no.out.needs.length, 1);
  assert.match(no.text, /\n {2}Not done yet: .*A person revoked this machine in Metorite.*Run: foreman connect --code\n/, 'the terminal shows the command too');
  // It refuses for now, and a watcher runs: no line asks for a second watcher or a new sign-in.
  looked(f.home, { refused: 'later' });
  const later = await statusReport({ read: async () => { throw new MetoriteError('signin'); } });
  assert.equal(later.out.needs.length, 1);
  assert.match(later.text, /Foreman tries again by itself.*under Connected computers\.\n/);
  assert.doesNotMatch(later.text, /foreman watch|foreman connect/);
});

connected('status: a list that Foreman cannot read, or only a part of it, is no "nobody asks"', async (f) => {
  looked(f.home);
  for (const m of [null, {}, { runs: 'x' }, { ...fx.map, runs: [], truncated: true }]) {
    const r = await statusReport({ read: async () => ({ map: m, machines: null }) });
    assert.equal(r.out.questions, null, JSON.stringify(m)?.slice(0, 40));
    assert.match(r.text, /Foreman does not know if an agent waits/);
  }
});

connected('status: a damaged sign-in says so, and it names the command', async (f) => {
  looked(f.home);
  fs.writeFileSync(path.join(f.home, 'connection.json'), '{bad');
  const r = await statusReport({ read: async () => assert.fail('no read without a sign-in') });
  assert.match(r.text, /^Metorite: The saved sign-in of this machine does not read\. Run: foreman connect\n/);
  assert.ok(r.out.needs.includes('The saved sign-in of this machine does not read. Run: foreman connect'));
});

connected('status: a long list stays in one screen, and --json holds all of it', async (f) => {
  looked(f.home, { trouble: [null, ...Array.from({ length: 40 }, () => ({ task: '11111111-2222-4333-8444-555555555555', reason: 'why '.repeat(90), dead: true }))] });
  const r = await statusReport({ read: nobodyAsks });
  assert.equal(r.out.needs.length, 40);
  assert.equal(r.text.match(/ \.\.\. .*To try again, run: foreman watch --on\n/g)?.length, 6, 'a long reason never hides the command');
  assert.match(r.text, /\n {2}and 34 more\. Run: foreman status --json/);
  assert.ok(r.text.split('\n').reduce((n, l) => n + Math.ceil(l.length / 120), 0) <= 24, r.text);
});

mine('status on a new machine names each step that is left, and it asks Metorite nothing', async (sb) => {
  const r = sb.run(['status', '--json']);
  assert.equal(r.code, 0, r.err);
  assert.equal(r.json.metorite.connected, false);
  assert.equal(r.json.questions, null);
  assert.ok(r.json.needs.some((n) => /^Not done yet: This machine is connected to Metorite\./.test(n)));
  assert.match(sb.run(['status']).out, /^Metorite: This machine is not connected to Metorite\. Run: foreman connect\n/);
});

mine('status with no Claude Code says to install it, and it names no command of the screen', async (sb) => {
  for (const n of fs.readdirSync(sb.bin)) if (n.startsWith('claude')) fs.rmSync(path.join(sb.bin, n));
  const empty = path.join(sb.root, 'empty'); fs.mkdirSync(empty);
  const r = sb.run(['status', '--json'], { env: { PATH: sb.bin, Path: sb.bin, HOME: empty, USERPROFILE: empty, LOCALAPPDATA: empty, APPDATA: empty } });
  assert.ok(r.json.needs.includes('Foreman did not find Claude Code. Install it, and sign in.'), r.out + r.err);
  assert.doesNotMatch(r.out, /foreman screen/);
});

mine('pause and resume use the switch of "foreman watch --off" and "--on"', async (sb) => {
  const off = path.join(sb.home, 'watch', 'off');
  const on = () => sb.run(['watch', '--status', '--json']).json.on;
  assert.deepEqual(sb.run(['pause', '--json']).json, { on: false });
  assert.equal(fs.readFileSync(off, 'utf8'), '', 'a pause of a person, and not of Quit in the app');
  assert.equal(on(), false);
  const s = sb.run(['status']).out;
  assert.match(s, /\nNew agents: paused\. To take them again, run: foreman resume\n/);
  assert.doesNotMatch(s, /New agents can start here/, 'a pause is no step that is left');
  assert.deepEqual(sb.run(['resume', '--json']).json, { on: true });
  assert.ok(!fs.existsSync(off));
  assert.equal(on(), true);
  sb.run(['watch', '--off']);
  assert.equal(sb.run(['status', '--json']).json.on, false);
});

mine('log shows the last lines of both loops, oldest first, also after the log started again', async (sb) => {
  assert.equal(sb.run(['log']).out.trim(), 'The watcher wrote no line yet. Run: foreman status');
  for (const d of ['watch', 'forge']) fs.mkdirSync(path.join(sb.home, d), { recursive: true });
  const at = (s) => `2027-01-01T10:00:${String(s).padStart(2, '0')}.000Z`;
  const put = (file, ...secs) => fs.writeFileSync(path.join(sb.home, file), secs.map((s) => `${at(s)} line ${s}\n`).join(''));
  put('forge/forge.log.1', 1, 2);
  put('forge/forge.log', 4, 6);
  put('watch/watch.log', 3, 5);
  const said = (...a) => sb.run(['log', '--json', ...a]).json.lines.map((l) => Number(l.split(' ').at(-1)));
  assert.deepEqual(said(), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(said('--tail', '4'), [3, 4, 5, 6]);
  // A line that is no line of the watcher never hides one, and no token and no control character comes out.
  fs.appendFileSync(path.join(sb.home, 'watch/watch.log'), `${at(7)} mbt_${'a'.repeat(43)} \u001b[31mred\njunk\njunk\n`);
  const last = sb.run(['log', '--json', '--tail', '1']).json.lines;
  assert.deepEqual(last, [`${at(7)} mbt_[redacted]  [31mred`]);
  for (const bad of ['0', 'x', '1.5']) assert.match(sb.run(['log', '--json', `--tail=${bad}`]).json.error, /whole number above 0/, bad);
});

mine('a word after the command changes nothing', async (sb) => {
  for (const c of ['status', 'pause', 'resume', 'log']) assert.match(sb.run([c, 'now', '--json']).json.error, new RegExp(`foreman ${c} takes no other words`));
  assert.ok(!fs.existsSync(path.join(sb.home, 'watch', 'off')));
});
