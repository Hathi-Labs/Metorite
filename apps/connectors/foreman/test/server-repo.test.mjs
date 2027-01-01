// SRV-1b (task 7392, metorite_forge.md §23.2, texts 1 to 10): a private repository with a deploy key, `allow` and `set`.
// The fake `ssh` of server-helpers.mjs plays the server. On Linux, the parts of the ordinary user also run in a real bash,
// with the real git and ssh-keygen, against a git host in a folder. Another fake `ssh` plays that host, so no test uses a
// network, a real server or the ~/.ssh of this machine. A run over a real sshd is a trial by hand in a container.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { FOREMAN, filesBelow } from './helpers.mjs';
import { filesWith } from './forge-helpers.mjs';
import { FULL, NEW, ORG, PUBLIC, REPO, SCRIPTS, SRC, YES, bash, cli, each, facts, inner, withTools, world } from './server-helpers.mjs';
import { saveConnection } from '../src/connection.mjs';
import { publicKey, servers } from '../src/server.mjs';
import { command } from '../src/serverscript.mjs';
import { SETTINGS } from '../src/store.mjs';

const ADDRESS = 'git@git.example.com:team/app.git';
const STEPS = ['setup', 'key', 'contact', 'clone', 'claude', 'install', 'allow'];
const DONE = { ...FULL, user: true, bound: ['/home/agents/code/app'] };
const noLinux = process.platform === 'linux' ? false : 'the texts for the server run on Linux only';
const addPrivate = (/** @type {any} */ w, /** @type {any} */ o = {}) => w.add({ repo: ADDRESS }, o);
/** The files of the PC: its Foreman home. @param {any} w */
const pcFiles = (w) => filesBelow(w.home).map((f) => fs.readFileSync(path.join(w.home, f), 'utf8')).join('\n');

// ---- The flow on the PC ----

each('a private repository: one command makes the key, shows it, and clones in scripts of their own', async (w) => {
  const r = await addPrivate(w);
  assert.deepEqual([r.code, r.data.complete, r.data.warning], [0, true, null]);
  assert.deepEqual(w.names(), ['look', 'setup', 'key', 'contact', 'clone', 'claude', 'look', 'install', 'look', 'allow']);
  const words = (/** @type {string} */ n) => w.calls().find((/** @type {any} */ c) => c.name === n).words;
  assert.deepEqual(words('setup'), ['agents', 'none', 'none', 'none', '0'], 'the setup clones nothing');
  assert.deepEqual([words('key'), words('contact'), words('clone')], [['agents', ADDRESS], ['agents', ADDRESS], ['agents', 'repo', ADDRESS, 'app', '0']]);
  assert.deepEqual(w.calls().filter((/** @type {any} */ c) => c.args[0] === '-t').map((/** @type {any} */ c) => c.name), ['contact', 'claude', 'install']);
  for (const c of w.calls()) assert.ok(!/HostKey|KnownHosts|BatchMode/i.test(c.args.join(' ')));
  const print = `SHA256:${crypto.createHash('sha256').update(Buffer.from(PUBLIC.split(' ')[1], 'base64')).digest('base64').replace(/=+$/, '')}`;
  for (const t of [`\n${PUBLIC}\n`, print, 'An agent with the right to run commands can read the private half of this key', 'write access', 'Compare it with the fingerprint that the git host publishes', `Make one deploy key for ${ADDRESS}`, `Clone ${ADDRESS} to ~/code/app.`]) assert.ok(w.shown.includes(t), t);
  assert.ok(w.asked.some((/** @type {string} */ q) => /Press Enter when the key is there/.test(q)));
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(w.home, 'servers.json'), 'utf8')), [{ name: 'vps', target: 'root@vps', user: 'agents', complete: true, made: true }], 'the PC keeps no key');
});

for (const when of ['before', 'after']) for (const step of STEPS) {
  each(`a private repository: a lost connection ${when} the step "${step}", then a second run, ends right`, async (w) => {
    w.set({ lose: `${when} ${step}` });
    await assert.rejects(addPrivate(w), /run the same command again/i);
    if (w.state().key) w.set({ newkey: 'never' }); // a key that is there stays
    const r = await addPrivate(w);
    assert.deepEqual([r.code, r.data.left], [0, null]);
    assert.deepEqual({ ...w.state(), newkey: PUBLIC }, { ...DONE, trusted: true, key: PUBLIC, starts: 1, made: true, commands: DONE.bound, remote: true }, 'the same end as with no stop');
  });
}

each('a stop of the key or of the clone is one sentence, and the next run shows the same key', async (w) => {
  for (const [step, code, text] of [['key', 'homechars', /special character/], ['key', 'nossh', /openssh-client/], ['key', 'keybad', /Foreman replaces none/], ['clone', 'hostkey', /does not trust the key of the git host/], ['clone', 'keydenied', /did not take the deploy key/], ['clone', 'cloneprivate', /could not clone/]]) {
    w.set({ later: { [step]: `u_${code}` } });
    await assert.rejects(addPrivate(w), text, code);
    assert.equal(servers()[0].complete, false);
  }
  w.set({ later: null, newkey: 'never' });
  await assert.rejects(addPrivate(w, { answers: { ...YES, 'Press Enter when the key': null } }), /run the same command again/);
  assert.equal((await addPrivate(w)).code, 0);
  assert.equal(new Set(w.shown.match(/ssh-ed25519 \S+/g)).size, 1);
});

each('a clone that cannot push gives a warning with the key and the step, also at the end', async (w) => {
  w.set({ readonly: true });
  const r = await addPrivate(w);
  assert.equal(r.code, 0);
  assert.match(r.text, /^WARNING: The server cannot push to git@git\.example\.com:team\/app\.git.*add it again with write access:\nssh-ed25519 /);
  assert.equal(r.data.warning.split('\n')[1], PUBLIC);
  // A stop right after the clone does not lose the warning.
  w.set({ ...NEW, clone: false, lose: 'after clone', readonly: true });
  await assert.rejects(addPrivate(w), /run the same command again/i);
  assert.match((await addPrivate(w)).text, /^WARNING/);
});

each('a clone that is there already gets no new key and no contact', async (w) => {
  const r = await addPrivate(w);
  assert.equal(r.code, 0);
  assert.ok(!w.names().includes('key') && !w.names().includes('contact') && w.names().includes('clone'));
}, { ...NEW, user: true, home: '700', clone: true });

each('only one plain ssh-ed25519 line with no comment counts as a public key', async (w) => {
  const blob = PUBLIC.split(' ')[1];
  assert.equal(publicKey(PUBLIC)?.line, PUBLIC);
  for (const t of [undefined, '', `${PUBLIC} MARKER`, `${PUBLIC}\n`, `${PUBLIC}\nMARKER`, ` ${PUBLIC}`, `ssh-rsa ${blob}`, `ssh-ed25519 ${'A'.repeat(68)}`, `ssh-ed25519 ${blob.slice(4)}`, ['-----BEGIN OPENSSH', 'PRIVATE KEY-----'].join(' ')]) {
    assert.equal(publicKey(t), null, String(t));
    w.set({ ...NEW, key: '', newkey: t ?? '' });
    await assert.rejects(addPrivate(w), /gave no right public key/);
  }
  assert.ok(!/MARKER|BEGIN|ssh-/.test(w.shown), 'a wrong answer is not shown');
  assert.ok(!w.names().includes('contact'));
});

each('no address with a password, another user or a shell sign reaches ssh', async (w) => {
  for (const repo of ['git:pw@git.example.com:a/b', 'ssh://git:pw@git.example.com/a', 'me@git.example.com:a/b', 'https://me:pw@git.example.com/a', 'git@-oProxyCommand=x:a', 'git@git.example.com:-x', 'git@git.example.com:-x/a', 'git@git.example.com:a;ls', 'git@git.example.com:$(ls)']) await assert.rejects(w.add({ repo }), /Put no password in it\. In an ssh address, the user is always git/, repo);
  await assert.rejects(w.add({ folder: ADDRESS }), /after --folder/);
  assert.deepEqual(w.calls(), []);
});

// ---- The mark of the user, and a sign-out with no program ----

each('the mark that Foreman made the user comes from the server, also when a later step stops', async (w) => {
  w.set({ die: { setup: 'busy' } });
  await assert.rejects(w.add(), /still runs/);
  assert.deepEqual(servers()[0], { name: 'vps', target: 'root@vps', user: 'agents', complete: false }, 'nothing was made');
  w.set({ die: null, later: { setup: 'u_nodeget' } });
  await assert.rejects(w.add(), /could not download Node/);
  assert.equal(servers()[0].made, true);
  // That user went away, and the set-up stops before it makes one: the old mark is gone too.
  w.set({ ...NEW, later: null, die: { setup: 'busy' } });
  await assert.rejects(w.add(), /still runs/);
  assert.equal(servers()[0].made, undefined);
});

each('with no program on the server, the sign-out names the two files', async (w) => {
  const me = { token: `mbt_${'C'.repeat(43)}`, machine: 'pc', email: 'me@example.com' };
  saveConnection({ ...me, organizationId: ORG });
  assert.equal((await w.add()).code, 0);
  saveConnection({ ...me, organizationId: ORG.replace(/9/g, '8') });
  await assert.rejects(w.add(), /as "agents": foreman disconnect\./);
  w.set({ installed: false });
  await assert.rejects(w.add(), (/** @type {any} */ e) => e.message.includes('delete these two files of "agents" on the server: ~/.metorite/foreman/connection.json and ~/.metorite/foreman/connection-runner.json.') && !e.message.includes('foreman disconnect'));
});

// ---- allow ----

const complete = { ...DONE, settings: {} };
/** A PC that knows one complete server. @param {string} name @param {(w:any)=>any} body @param {any} [state] */
const withServer = (name, body, state = complete) => each(name, async (w) => {
  fs.writeFileSync(path.join(w.home, 'servers.json'), JSON.stringify([{ name: 'vps', target: 'root@vps', user: 'agents', complete: true }]));
  const was = pcFiles(w);
  await body(w);
  assert.equal(pcFiles(w), was, 'these commands change no file of the PC');
}, state);

withServer('allow adds one folder, and Enter gives no command right', async (w) => {
  const r = await w.run(['allow', 'vps', '/srv/two']);
  assert.deepEqual([r.code, r.data], [0, { name: 'vps', folder: '/srv/two', commands: false, changed: true, left: null }]);
  assert.deepEqual(w.names(), ['look', 'claude', 'allow']);
  assert.deepEqual(w.calls().at(-1).words, ['agents', 'folder', '/srv/two', 'none', '0', '/srv/two', 'no', 'keep']);
  assert.deepEqual(w.state(), { ...complete, bound: [...complete.bound, '/srv/two'] }, 'one folder more, and nothing else');
  assert.match(w.asked[0], /also its sign-ins and its deploy keys/);
  await w.run(['allow', 'vps', '/srv/three'], {}, { answers: { 'run commands': 'y' } });
  assert.deepEqual(w.state().commands, ['/srv/three']);
});

withServer('allow on a bound folder shows the right, and only a clear answer changes it', async (w) => {
  const folder = complete.bound[0];
  for (const a of ['', null, 'n', 'maybe']) assert.equal((await w.run(['allow', 'vps', folder], {}, { answers: { 'run commands': a } })).data.changed, false);
  assert.match(w.shown, /already\. They may not run commands there\./);
  assert.equal((await w.run(['allow', 'vps', folder], {}, { answers: { 'run commands': 'y' } })).data.commands, true);
  assert.deepEqual(w.state(), { ...complete, commands: [folder] });
  w.shown = '';
  for (const a of ['', 'y', 'maybe']) { const r = await w.run(['allow', 'vps', folder], {}, { answers: { 'run commands': a } }); assert.deepEqual([r.data.changed, r.data.commands], [false, true]); }
  assert.match(w.shown, /They may also run commands there\./);
  await w.run(['allow', 'vps', folder], {}, { answers: { 'run commands': 'n' } });
  assert.deepEqual(w.state(), complete);
  assert.ok(!w.names().includes('claude'));
  assert.equal(w.names().filter((/** @type {string} */ n) => n === 'allow').length, 2);
});

withServer('with a complete server, another repository is not cloned, and the sentence says how', async (w) => {
  assert.equal((await addPrivate(w)).code, 0);
  assert.deepEqual(w.names(), ['look']);
  assert.match(w.shown, /did not clone git@git\.example\.com:team\/app\.git, because this server is complete.*foreman server allow vps <folder>/);
}, { ...complete, clone: false });

withServer('allow needs a complete server, a folder, a terminal and the same person', async (w) => {
  await assert.rejects(w.run(['allow', 'vps', REPO]), /path of a folder on the server/);
  await assert.rejects(w.run(['allow', 'vps', 'srv']), /full path of a folder/);
  await assert.rejects(w.run(['allow', 'other', '/srv/a']), /knows no server/);
  await assert.rejects(w.run(['allow', 'vps', '/srv/a'], {}, { tty: false }), /in a terminal/);
  await assert.rejects(w.run(['allow', 'vps', '/srv/a'], { commands: true }), /does not take --commands/);
  assert.deepEqual(w.calls(), []);
  w.set({ signedin: false });
  await assert.rejects(w.run(['allow', 'vps', '/srv/a']), /is not complete\. One step is left: the sign-in to Claude Code\. Foreman changed nothing/);
  w.set({ signedin: true, die: { look: 'u_folder' } });
  await assert.rejects(w.run(['allow', 'vps', '/srv/a']), /That folder is not on the server/);
  assert.ok(w.names().every((/** @type {string} */ n) => n === 'look'));
});

// ---- set ----

withServer('set changes one setting of the closed list, and the typed command is the yes', async (w) => {
  const r = await w.run(['set', 'vps', 'maxRunning', '6']);
  assert.deepEqual([r.code, r.data, r.text], [0, { name: 'vps', key: 'maxRunning', value: '6' }, 'On the server "vps", maxRunning is 6 now.']);
  assert.deepEqual(w.asked, []);
  assert.deepEqual(w.state(), { ...complete, settings: { maxRunning: '6' } });
  assert.equal((await w.run(['set', 'vps', 'agentsFolder', '/srv/copies'])).data.value, '/srv/copies');
  const n = w.calls().length;
  for (const [k, v] of [['user', 'x'], ['toString', 'x'], ['-x', '1'], ['maxRunning', '-5'], ['agentsFolder', '--help'], ['agentsFolder', 'a\nb'], ['maxRunning', '']]) await assert.rejects(w.run(['set', 'vps', k, v]), /There is no setting|Give a plain value/, `${k} ${v}`);
  await assert.rejects(w.run(['set', 'other', 'maxRunning', '1']), /knows no server/);
  assert.equal(w.calls().length, n);
});

withServer('set remoteControl on is a question of its own, and off is none', async (w) => {
  for (const a of ['', 'n', null]) await assert.rejects(w.run(['set', 'vps', 'remoteControl', 'on'], {}, { answers: { 'other devices': a } }), /did not agree\. Foreman changed nothing/);
  assert.ok(!w.names().includes('set'));
  await w.run(['set', 'vps', 'remoteControl', 'on'], {}, { answers: { 'other devices': 'y' } });
  const asked = w.asked.length;
  await w.run(['set', 'vps', 'remoteControl', 'off']);
  assert.equal(w.asked.length, asked);
  assert.deepEqual(w.calls().filter((/** @type {any} */ c) => c.name === 'set').map((/** @type {any} */ c) => c.words), [['agents', 'remoteControl', 'on'], ['agents', 'remoteControl', 'off']]);
});

withServer('a value that the server refuses, or does not show after it, is an error', async (w) => {
  w.set({ later: { set: 'u_set' } });
  await assert.rejects(w.run(['set', 'vps', 'maxRunning', 'many']), /did not take that value, and the setting is as before/);
  w.set({ later: { set: 'u_noprogram' } });
  await assert.rejects(w.run(['set', 'vps', 'maxRunning', '2']), /Foreman is not installed/);
  w.set({ later: { set: 'u_setread' } });
  await assert.rejects(w.run(['set', 'vps', 'maxRunning', '2']), (/** @type {any} */ e) => /could not read the setting again.*Run the same command again/.test(e.message) && !/as before/.test(e.message));
  w.set({ later: null });
  await assert.rejects(w.run(['set', 'vps', 'maxRunning', 'many']), /does not show that value now/);
  w.set({ installed: false });
  await assert.rejects(w.run(['set', 'vps', 'maxRunning', '2']), /Foreman is not installed/);
});

withServer('allow and set say whose server it is, before a question and before a change', async (w) => {
  const line = `Signed in to Metorite as you@example.com, organization ${ORG}.`;
  w.set({ email: 'you@example.com' }); // this PC has no sign-in, so it compares nothing
  for (const rest of [['allow', 'vps', '/srv/two'], ['allow', 'vps', complete.bound[0]], ['set', 'vps', 'remoteControl', 'on'], ['set', 'vps', 'maxRunning', '2']]) {
    let before = null;
    const asked = async () => { before ??= w.shown; return ''; };
    w.shown = '';
    w.set({ die: { set: 'busy' } });
    await w.run(rest, {}, { line: asked }).catch(() => {});
    assert.ok((before ?? w.shown).includes(line), rest.join(' '));
  }
});

each('a step of a person that the server stopped is an end, and not a step that is done', async (w) => {
  for (const step of ['contact', 'claude', 'install']) {
    w.set({ ...NEW, clone: false, exit: step });
    await assert.rejects(addPrivate(w), /The server stopped before that step\. Run the same command again, and Foreman says why/, step);
    assert.equal(w.names().at(-1), step);
  }
});

// ---- An agent ----

const CHANGES = [['add', 'root@vps'], ['allow', 'vps', '/srv/a'], ['set', 'vps', 'maxRunning', '2'], ['set', 'vps', 'remoteControl', 'off'], ['update', 'vps'], ['remove', 'vps']];
withServer('an agent causes no ssh call with a command that changes something', async (w) => {
  for (const k of ['CLAUDECODE', 'CODEX_SANDBOX', 'CODEX_THREAD_ID', 'GEMINI_CLI']) for (const rest of CHANGES) {
    await assert.rejects(w.run(rest, rest[0] === 'add' ? { repo: ADDRESS } : {}, { env: { ...w.env, [k]: '1' }, answers: YES }), /A person must set up a server, or change one/, `${k} ${rest}`);
  }
  assert.deepEqual([w.calls(), w.asked], [[], []]);
});
test('an agent is refused through the command line too', { skip: noLinux, timeout: 120000 }, () => world(async (w) => {
  for (const rest of CHANGES) assert.match(cli(w, rest, { CLAUDECODE: '1' }).stderr, /A person must set up a server, or change one/);
  assert.deepEqual(w.calls(), []);
}));

// ---- The texts for the server ----

test('each script that changes something takes the lock of the setup first, but not the three where a person types', () => {
  for (const [name, text] of Object.entries(SCRIPTS)) {
    const at = text.indexOf('exec 9>/run/metorite-foreman-setup.lock || die disk\nflock -w 900 9 || die busy\n');
    if (['setup', 'key', 'clone', 'set', 'allow'].includes(name)) assert.ok(at > 0 && at < text.search(/\n(if ! )?find_user( \|\||;)/) && at < text.search(/"\$BOOT" [A-Za-z0-9+/=]{100}/), name);
    else assert.equal(at, -1, name);
  }
  assert.match(SCRIPTS.setup, /useradd [^\n]*\n  fact made yes\n/);
  assert.match(fs.readFileSync(path.join(SRC, 'server.mjs'), 'utf8'), /\{ tty = false, minutes = 20, made/, 'the PC waits longer than the 900 seconds of the lock');
  assert.ok(!/BatchMode/.test(inner(SCRIPTS.contact)[0]), 'ssh may ask the person there');
  assert.ok(!/\btimeout\b/.test(inner(SCRIPTS.contact)[0].slice(inner(SCRIPTS.contact)[0].indexOf('has_key || exit 0'))), 'timeout would take the terminal away from ssh');
});

/** The git host: a folder with repositories, and the keys that may use each of them. */
const HOST = (/** @type {string} */ root) => `#!/bin/bash
H='${root}/host'
printf '%s\\n' "$*" >>"$H/ssh.log"
while :; do case "$1" in -i) K=$2; shift 2 ;; -o) [ "$2" != BatchMode=yes ] || Q=1; shift 2 ;; -F | -p) shift 2 ;; -*) shift ;; *) break ;; esac; done
[ "$1" = git@git.example.com ] || exit 255
shift
if [ ! -e "$H/known" ]; then [ -z "$Q" ] || { echo 'Host key verification failed.' >&2; exit 255; }; : >"$H/known"; fi
P=$(/usr/bin/ssh-keygen -y -P '' -f "$K" | cut -d' ' -f2)
R=$(printf '%s' "$*" | sed "s/^[^']*'\\/*\\(.*\\)'$/\\1/")
M=$(grep -F "$P $R " "$H/keys" | cut -d' ' -f3)
[ -n "$M" ] || { echo 'git@git.example.com: Permission denied (publickey).' >&2; exit 255; }
case "$M $1" in ro*receive-pack*) echo 'ERROR: The key has been marked as read only.' >&2; exit 1 ;; esac
cd "$H" && exec bash -c "$*"
`;
/** The functions of root of one script, with fake `setsid` and `runuser`, and a lock in `root`. @param {string} body @param {(r:any,root:string,ms:number)=>void} then */
function asRoot(body, then) {
  withTools({ setsid: 'shift; exec "$@"', runuser: 'shift 3; exec "$@"' }, (dir, root) => {
    fs.mkdirSync(path.join(root, 'home'));
    const s = SCRIPTS.key;
    const from = Date.now();
    const r = bash(`${s.slice(0, s.indexOf('export LC_ALL=C'))}${s.slice(s.indexOf('find_user() {'), s.indexOf('exec 9>'))}U=agents; N=1001; H='${root}/home'; TERM=dumb\nexec 9>'${root}/lock'; flock 9\n${body}`.replace(/\b72[03]0\b/g, '2'), { dir });
    then(r, root, Date.now() - from);
  });
}

test('no program of the ordinary user gets the lock', { skip: noLinux, timeout: 60000 }, () => {
  const look = `bash -c 'if [ -e /proc/self/fd/9 ]; then echo open; else echo closed; fi'`;
  asRoot(`[ -e /proc/self/fd/9 ] && echo root\nas_user ${look}\napart ${look}\n`, (r) => assert.equal(r.stdout, 'root\nclosed\nclosed\n', r.stderr));
  for (const [name, text] of Object.entries(SCRIPTS)) for (const call of text.split(/(?=runuser -u)/).slice(1)) assert.match(call.split(/\n(?!    )/)[0], /9>&-/, name);
});

test('a program that keeps the output open, or that never ends, does not keep the lock', { skip: noLinux, timeout: 60000 }, () => {
  const tail = SCRIPTS.key.slice(SCRIPTS.key.indexOf('set -o pipefail'));
  for (const [text, out] of [['sleep 25 & echo done', /done/], ['echo start; exec sleep 25', /start/]]) {
    asRoot(tail.replace(/"\$BOOT" \S+/, `'${text}'`), (r, root, ms) => {
      assert.match(r.stdout, out);
      assert.ok(ms < 15000, `root waited ${ms} ms`);
      assert.equal(bash(`flock -n '${root}/lock' true`).status, 0, 'the lock is free');
    });
  }
});

test('set tells a value that was not taken from one that it could not read again', { skip: noLinux, timeout: 60000 }, () => {
  for (const [node, stop] of [['[ "$3" != -- ]', 'set'], ['[ "$3" = -- ]', 'setread'], ['exit 124', 'setread']]) {
    withTools({ node, timeout: 'shift; exec "$@"' }, (dir, root) => {
      const app = path.join(root, '.local', 'share', 'metorite-foreman', 'app');
      fs.mkdirSync(app, { recursive: true });
      fs.writeFileSync(path.join(app, 'foreman.mjs'), '');
      assert.equal(facts(bash(command(inner(SCRIPTS.set)[0], ['maxRunning', '2']), { dir, home: root }).stdout).u_stop, stop, node);
    });
  }
});

const MARK = 'MARKER-of-the-private-half';
/** One home on the server, one git host, and a real bash, git and ssh-keygen. Each private half holds MARK. @param {string} name @param {(h:any)=>any} body @param {string} [homeName] */
const host = (name, body, homeName = 'agents') => test(name, { skip: noLinux, timeout: 120000 }, async () => {
  const root = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'foreman-host-')));
  try {
    const [bin, home] = [path.join(root, 'bin'), path.join(root, homeName)];
    for (const d of [bin, home, path.join(root, 'host')]) fs.mkdirSync(d);
    fs.writeFileSync(path.join(bin, 'ssh'), HOST(root), { mode: 0o755 });
    fs.writeFileSync(path.join(bin, 'ssh-keygen'), `#!/bin/bash\nfor a in "$@"; do [ "$P" != -C ] || a='${MARK}'; P=$a; set -- "$@" "$a"; shift; done\nexec /usr/bin/ssh-keygen "$@"\n`, { mode: 0o755 });
    fs.writeFileSync(path.join(root, 'host', 'keys'), '');
    const env = { HOME: home, PATH: `${bin}:/usr/bin:/bin`, GIT_CONFIG_NOSYSTEM: '1' };
    const h = {
      root, bin, home, keys: path.join(home, '.metorite', 'foreman', 'keys'), clone: path.join(home, 'code', 'app'),
      dir: (/** @type {string} */ address) => path.join(h.keys, crypto.createHash('sha256').update(address).digest('hex')),
      git: (/** @type {string} */ cwd, /** @type {string[]} */ ...args) => execFileSync('git', ['-c', 'user.name=T', '-c', 'user.email=t@example.invalid', ...args], { cwd, env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim(),
      repo(/** @type {string} */ name_, empty = false) {
        const at = path.join(root, 'host', name_);
        fs.mkdirSync(at, { recursive: true });
        h.git(at, 'init', '-q', '--bare', '-b', 'main');
        if (!empty) { const c = h.git(at, 'commit-tree', '-m', 'one', h.git(at, 'hash-object', '-w', '-t', 'tree', '/dev/null')); h.git(at, 'update-ref', 'refs/heads/main', c); }
      },
      add: (/** @type {string} */ line, name_ = 'team/app.git', right = 'rw') => fs.appendFileSync(path.join(root, 'host', 'keys'), `${line.split(' ')[1]} ${name_} ${right}\n`),
      said: '',
      /** The part of the ordinary user of one script. */
      run(/** @type {string} */ script, /** @type {string[]} */ ...words) {
        const r = bash(command(inner(SCRIPTS[/** @type {keyof typeof SCRIPTS} */ (script)])[0], words), { dir: bin, home });
        h.said += r.stdout + r.stderr;
        return { status: r.status, out: r.stdout + r.stderr, ...facts(r.stdout) };
      },
      key: (address = ADDRESS) => h.run('key', address),
      fetch: (address = ADDRESS) => h.run('clone', 'repo', address, 'app', '0'),
      log: () => fs.readFileSync(path.join(root, 'host', 'ssh.log'), 'utf8'),
    };
    await body(h);
    if (fs.existsSync(h.keys)) noPrivate(h.said, h.keys);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
});
/** No line of a private half, and not its mark, is in this text. @param {string} text @param {string} keys */
function noPrivate(text, keys) {
  assert.ok(!text.includes(MARK), 'the mark of the private half got out');
  for (const f of filesBelow(keys).filter((n) => n.endsWith('/key'))) for (const l of fs.readFileSync(path.join(keys, f), 'utf8').split('\n').filter(Boolean)) assert.ok(!text.includes(l), 'a line of the private half got out');
}

host('a private repository clones and pushes with its own key, and nothing of the private half reaches the PC', async (h) => {
  h.repo('team/app.git');
  await world(async (w) => {
    w.set({ real: { home: h.home, bin: h.bin } });
    const r = await w.run(['add', 'root@vps'], { repo: ADDRESS }, { line: async (/** @type {string} */ q) => { if (/Press Enter when the key/.test(q)) h.add(/^ssh-ed25519 .*$/m.exec(w.shown)?.[0]); return 'y'; } });
    assert.deepEqual([r.code, r.data.warning], [0, null], w.shown);
    assert.ok(filesWith(h.keys, 'PRIVATE KEY').length === 1);
    noPrivate([w.shown, r.text, JSON.stringify(r.data), JSON.stringify(w.calls()), pcFiles(w)].join('\n'), h.keys);
  });
  const S = `ssh -F /dev/null -i ${h.dir(ADDRESS)}/key -o IdentitiesOnly=yes -o BatchMode=yes`;
  assert.equal(h.git(h.clone, 'config', '--local', 'core.sshCommand'), S);
  // The clone and a worktree push with that key, with no help from Foreman.
  h.git(h.clone, 'push', '-q', 'origin', 'HEAD:refs/heads/one');
  h.git(h.clone, 'worktree', 'add', '-q', '-b', 'agent/x', path.join(h.home, 'copy'));
  h.git(path.join(h.home, 'copy'), 'push', '-q', 'origin', 'agent/x');
  const refs = h.git(path.join(h.root, 'host', 'team/app.git'), 'for-each-ref', '--format=%(refname)').split('\n');
  assert.deepEqual(refs, ['refs/heads/agent/x', 'refs/heads/main', 'refs/heads/one'], 'the proof of the push left no branch');
  for (const l of h.log().trim().split('\n')) assert.ok(l.startsWith(`-F /dev/null -i ${h.dir(ADDRESS)}/key -o IdentitiesOnly=yes`), l);
});

host('one key for each repository, in a closed folder, and a second run replaces none', (h) => {
  const a = h.key();
  const b = h.key('git@git.example.com:team/other.git');
  assert.equal(publicKey(a.u_key)?.line, a.u_key, a.out);
  assert.notEqual(a.u_key, b.u_key);
  assert.deepEqual(fs.readdirSync(h.keys).length, 2);
  const mode = (/** @type {string} */ p) => (fs.statSync(p).mode & 0o777).toString(8);
  assert.deepEqual([h.keys, h.dir(ADDRESS), path.join(h.dir(ADDRESS), 'key')].map(mode), ['700', '700', '600']);
  const file = path.join(h.dir(ADDRESS), 'key');
  const was = [fs.readFileSync(file, 'utf8'), fs.statSync(file).ino];
  assert.equal(h.key().u_key, a.u_key);
  assert.deepEqual([fs.readFileSync(file, 'utf8'), fs.statSync(file).ino], was);
  // A key that is broken stays, and Foreman says so.
  fs.writeFileSync(file, 'half');
  assert.equal(h.key().u_stop, 'keybad');
  assert.equal(fs.readFileSync(file, 'utf8'), 'half');
  assert.equal(h.fetch('git@git.example.com:team/none.git').u_stop, 'keybad', 'no key, no clone');
});

host('a stop before the rename leaves no key, and a half clone goes away', (h) => {
  h.repo('team/app.git');
  fs.writeFileSync(path.join(h.bin, 'mv'), '#!/bin/bash\nkill -9 $PPID\n', { mode: 0o755 });
  h.key();
  assert.ok(!fs.existsSync(h.dir(ADDRESS)) && fs.readdirSync(h.keys)[0].startsWith('.new-'));
  fs.rmSync(path.join(h.bin, 'mv'));
  h.add(h.key().u_key);
  assert.deepEqual(fs.readdirSync(h.keys), [path.basename(h.dir(ADDRESS))]);
  h.run('contact', ADDRESS);
  fs.writeFileSync(path.join(h.bin, 'mv'), '#!/bin/bash\nkill -9 $PPID\n', { mode: 0o755 });
  h.fetch();
  const part = path.join(h.home, 'code', '.part-app');
  assert.deepEqual(fs.readdirSync(path.dirname(part)), ['.part-app']);
  fs.writeFileSync(path.join(part, 'left.txt'), 'x');
  fs.rmSync(path.join(h.bin, 'mv'));
  const r = h.fetch();
  assert.deepEqual([r.u_push, r.u_folder], ['yes', h.clone], r.out);
  assert.deepEqual(fs.readdirSync(path.dirname(part)), ['app']);
  assert.ok(!fs.existsSync(path.join(h.clone, 'left.txt')));
  assert.equal(h.fetch().u_push, 'yes', 'a second run proves the right again');
});

host('the clone trusts no git host itself, and it says which step is left', (h) => {
  h.repo('team/app.git');
  const line = h.key().u_key;
  assert.equal(h.fetch().u_stop, 'hostkey', 'no person answered');
  assert.equal(h.run('contact', ADDRESS).status, 0);
  assert.equal(h.fetch().u_stop, 'keydenied');
  h.add(line, 'team/other.git');
  assert.equal(h.fetch().u_stop, 'keydenied', 'a key opens its own repository only');
  assert.ok(!fs.existsSync(h.clone) && !fs.existsSync(path.join(h.home, 'code', '.part-app')));
  h.add(line, 'team/app.git', 'ro');
  const r = h.fetch();
  assert.deepEqual([r.u_push, r.u_key], ['no', line], r.out);
  assert.match(r.out, /marked as read only/);
});

host('a repository with no commit can prove the right to push too', (h) => {
  h.repo('team/app.git', true);
  h.add(h.key().u_key);
  h.run('contact', ADDRESS);
  const r = h.fetch();
  assert.equal(r.u_push, 'yes', r.out);
  assert.equal(h.git(path.join(h.root, 'host', 'team/app.git'), 'for-each-ref'), '');
});

host('the proof of the push touches no submodule and signs nothing', (h) => {
  h.repo('team/app.git');
  h.repo('team/sub.git');
  const line = h.key().u_key;
  h.add(line);
  h.add(line, 'team/sub.git');
  h.run('contact', ADDRESS);
  assert.equal(h.fetch().u_push, 'yes');
  const S = h.git(h.clone, 'config', 'core.sshCommand');
  h.git(h.clone, '-c', `core.sshCommand=${S}`, '-c', 'protocol.ssh.allow=always', 'submodule', '--quiet', 'add', 'git@git.example.com:team/sub.git', 'sub');
  const sub = path.join(h.clone, 'sub');
  h.git(sub, 'config', 'core.sshCommand', S);
  h.git(sub, 'commit', '-q', '--allow-empty', '-m', 'two'); // the git host does not have this one
  h.git(h.clone, 'add', '.');
  h.git(h.clone, 'commit', '-q', '-m', 'sub');
  const mark = path.join(h.root, 'hook-ran');
  const hooks = h.git(sub, 'rev-parse', '--path-format=absolute', '--git-path', 'hooks');
  fs.mkdirSync(hooks, { recursive: true });
  fs.writeFileSync(path.join(hooks, 'pre-push'), `#!/bin/bash\n: >'${mark}'\n`, { mode: 0o755 });
  h.git(h.clone, 'config', 'push.recurseSubmodules', 'on-demand');
  h.git(h.clone, 'config', 'push.gpgSign', 'true');
  fs.writeFileSync(path.join(h.root, 'host', 'ssh.log'), '');
  const r = h.fetch();
  assert.equal(r.u_push, 'yes', r.out);
  assert.ok(!fs.existsSync(mark), 'the hook of the submodule ran');
  assert.doesNotMatch(h.log(), /sub\.git/);
});

host('the steps of the README for a key that leaked make a new key that works', (h) => {
  h.repo('team/app.git');
  const old = h.key().u_key;
  h.add(old);
  h.run('contact', ADDRESS);
  h.fetch();
  const steps = /KEY=\$\(git config[\s\S]*?(?=\n```)/.exec(fs.readFileSync(path.join(path.dirname(FOREMAN), 'README.md'), 'utf8'))?.[0];
  assert.ok(steps);
  const r = bash(`cd '${h.clone}' && ${steps.replaceAll('\r', '')}`, { dir: h.bin, home: h.home });
  const fresh = h.key().u_key;
  assert.ok(fresh && fresh !== old && r.stdout.startsWith(fresh), r.stdout + r.stderr);
  fs.writeFileSync(path.join(h.root, 'host', 'keys'), '');
  assert.throws(() => h.git(h.clone, 'push', '--dry-run', 'origin', 'HEAD:refs/heads/foreman-check'));
  h.add(fresh);
  h.git(h.clone, 'push', '--dry-run', 'origin', 'HEAD:refs/heads/foreman-check');
  assert.equal(h.fetch().u_push, 'yes');
});

for (const bad of ['a b', 'a$(touch x)', "a'b", 'a;b']) {
  host(`a home "${bad}" gets no key and no clone, because git gives the path to a shell`, (h) => {
    for (const r of [h.key(), h.fetch()]) assert.equal(r.u_stop, 'homechars');
    const c = h.run('contact', ADDRESS);
    assert.deepEqual([c.status, c.out], [3, ''], 'a terminal shows no fact');
    assert.deepEqual(fs.readdirSync(h.home), []);
  }, bad);
}

test('set on the server: the real Foreman checks the value, and one setting changes', { skip: noLinux, timeout: 120000 }, () => withTools({ node: `exec '${process.execPath}' "$@"` }, (dir, root) => {
  const share = path.join(root, '.local', 'share', 'metorite-foreman');
  const run = (/** @type {string} */ k, /** @type {string} */ v) => { const r = bash(command(inner(SCRIPTS.set)[0], [k, v]), { dir, home: root }); return { out: r.stdout + r.stderr, ...facts(r.stdout) }; };
  assert.equal(run('maxRunning', '3').u_stop, 'noprogram');
  fs.mkdirSync(share, { recursive: true });
  fs.symlinkSync(path.dirname(FOREMAN), path.join(share, 'app'));
  const file = path.join(root, '.metorite', 'foreman', 'settings.json');
  const read = () => JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.equal(run('maxRunning', '3').u_setting, '3');
  assert.deepEqual(read(), { maxRunning: 3 });
  assert.equal(run('remoteControl', 'on').u_setting, 'true');
  assert.deepEqual(read(), { maxRunning: 3, remoteControl: true });
  assert.deepEqual(filesBelow(path.join(root, '.metorite', 'foreman')), ['settings.json'], 'no other file');
  for (const [k, v] of [['maxRunning', 'many'], ['remoteControl', 'yes'], ['agentsFolder', '/none'], ['autoUpdate', '--help'], ['none', '1']]) { const r = run(k, v); assert.equal(r.u_stop, 'set', `${k} ${v}: ${r.out}`); }
  assert.match(run('maxRunning', 'many').out, /must be a whole number above 0/);
  assert.equal(run('max;ls', '1').u_stop, 'word');
  assert.deepEqual(read(), { maxRunning: 3, remoteControl: true });
  for (const k of SETTINGS) assert.ok(run(k, k === 'agentsFolder' ? 'default' : /^max/.test(k) ? '5' : 'off').u_setting !== undefined, k);
}));
