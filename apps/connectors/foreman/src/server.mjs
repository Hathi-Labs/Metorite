// @ts-check
/**
 * `foreman server add | allow | set | list | status`: put Foreman on a server with no screen, from the PC of a person
 * (SRV-1a and SRV-1b, metorite_forge.md §23.2).
 *
 * This half runs on the PC. It uses the `ssh` program and the keys of that PC. The texts that run on the server are in
 * serverscript.mjs. Foreman looks at the server first, and the look says which steps are left. So a stop in the middle
 * needs no memory: the same command looks again and goes on.
 *
 * Two kinds of a call:
 *   read()   Foreman reads the output, cleans it and shows it. A password of `sudo` goes from the terminal to `ssh`,
 *            and never through this program.
 *   hand()   The terminal belongs to `ssh` alone. The setup code, the sign-in to Claude Code and the question of ssh
 *            about the key of a git host go this way. This program waits with `spawnSync`, so it reads no key at that time.
 */
import crypto from 'node:crypto';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { StringDecoder } from 'node:string_decoder';
import { Stopped, readLine, shown } from './connect.mjs';
import { APP_URL, connectionInfo, metoriteUrl, savedOrganization } from './connection.mjs';
import { findProgram, launchable } from './resolve.mjs';
import { inAgent, withoutTokens } from './safety.mjs';
import { CLAUDE_FROM, NODE, command, scripts, sources } from './serverscript.mjs';
import { SETTINGS, homeDir, readJson, withLock, writeJson } from './store.mjs';

// ---- What a person gives ----

/** `host` or `user@host`. A port or a key goes into the ssh configuration of the PC, under a host name of its own. */
const TARGET = /^(?:[A-Za-z_][A-Za-z0-9._-]{0,63}@)?[A-Za-z0-9][A-Za-z0-9._-]{0,252}$/;
const USER = /^[a-z_][a-z0-9_-]{0,31}$/;
const NAME = /^[a-z0-9][a-z0-9-]{0,39}$/;
const REPO = /^https:\/\/[A-Za-z0-9.-]+(?::\d{1,5})?(?:\/[A-Za-z0-9._~%+-]+)+\/?$/;
/** A private repository. The one user is `git`, no part starts with a dash, and no character is a sign of a shell. Text 1 of §23.2. */
const HOST = '[A-Za-z0-9][A-Za-z0-9.-]{0,252}';
const PART = '[A-Za-z0-9_~.][A-Za-z0-9._~+-]*';
const PRIVATE = [new RegExp(`^git@${HOST}:/?${PART}(?:/${PART})*$`), new RegExp(`^ssh://git@${HOST}(?::\\d{1,5})?(?:/${PART})+$`)];
const HIDDEN = /[\p{C}\p{Zl}\p{Zp}]/u;
const isTarget = (/** @type {unknown} */ t) => typeof t === 'string' && TARGET.test(t);
const PASTED = 'That holds a setup code or a token, and this terminal shows it now. Foreman did nothing with it. Revoke that machine in Metorite, under Integrations, AI agents. Give a code only at the hidden prompt of the server.';
const noCode = (/** @type {unknown} */ t) => { if (/mbt_/i.test(String(t))) throw new Error(PASTED); };

const ADDRESS = 'the https address of a public repository, such as https://example.com/team/app.git, or the ssh address of a private one, such as git@example.com:team/app.git';
/**
 * The project of a server: the address of a repository, or a folder that is there. The form of the address says if the
 * repository is private.
 * @param {string} text @returns {{kind:'repo'|'private'|'folder',value:string,name:string}}
 */
export function projectOf(text) {
  noCode(text);
  const t = text.trim();
  if (/^[a-z][a-z0-9+.-]*:|^[^/~\s]+@/i.test(t)) {
    const kind = PRIVATE.some((p) => p.test(t)) ? 'private' : 'repo';
    const name = t.replace(/\/$/, '').split(/[/:]/).pop()?.replace(/\.git$/, '') ?? '';
    if (t.length > 500 || !(kind === 'private' || REPO.test(t)) || /(?:^|[/:])\.\.?(?:\/|$)/.test(t) || !/^[A-Za-z0-9_][A-Za-z0-9._-]{0,99}$/.test(name)) throw new Error(`Give ${ADDRESS}. Put no password in it. In an ssh address, the user is always git.`);
    return { kind, value: t, name };
  }
  if (Buffer.byteLength(t) > 1000 || HIDDEN.test(t) || !/^(?:\/|~\/)./.test(t)) throw new Error('Give the full path of a folder on the server, such as /srv/app or ~/app, or the address of a repository.');
  return { kind: 'folder', value: t, name: 'none' };
}

// ---- What the PC keeps ----

const serversFile = () => path.join(homeDir(), 'servers.json');
/**
 * `seat` is there only when a person said yes to a server of another person or organization than the sign-in of this PC.
 * `made`: the server said that Foreman made the user.
 * @typedef {{name:string,target:string,user:string,complete:boolean,made?:true,seat?:{email:string,org:string}}} Server
 */
const ORG = /^[0-9a-f-]{36}$/;
const EMAIL = /^[^\s@\p{C}]{1,64}@[^\s@\p{C}]{1,250}$/u;
/** The servers that this PC knows. A row that a person changed to something else counts for nothing. @returns {Server[]} */
export function servers() {
  const list = readJson(serversFile(), []);
  return (Array.isArray(list) ? list : []).filter((s) => s && NAME.test(String(s.name)) && isTarget(s.target) && USER.test(String(s.user)))
    .map((s) => ({ name: s.name, target: s.target, user: s.user, complete: s.complete === true, ...(s.made === true ? { made: /** @type {true} */ (true) } : {}), ...(EMAIL.test(String(s.seat?.email)) && ORG.test(String(s.seat?.org)) ? { seat: { email: s.seat.email, org: s.seat.org } } : {}) }));
}
const same = (/** @type {{target:string,user:string}} */ a, /** @type {{target:string,user:string}} */ b) => a.target === b.target && a.user === b.user;
/** Save a server. `made: false` takes the mark away, and no word about it leaves it as it is. @param {Omit<Server,'made'>&{made?:boolean}} s */
function keep(s) {
  const next = (/** @type {Server|undefined} */ was) => { const { made, ...x } = { ...was, ...s }; return /** @type {Server} */ (made ? { ...x, made } : x); };
  const old = servers().find((x) => same(x, s));
  if (old && old.complete === s.complete && !s.seat && (s.made === undefined || s.made === (old.made === true))) return; // a second run writes nothing
  withLock(() => {
    const all = servers();
    const at = all.findIndex((x) => same(x, s));
    writeJson(serversFile(), at < 0 ? [...all, next(undefined)] : all.map((x, i) => (i === at ? next(x) : x)));
  });
}

// ---- ssh ----

/**
 * The world of one call. A test gives the parts.
 * @typedef {{env?:NodeJS.ProcessEnv,tty?:boolean,line?:(prompt:string)=>Promise<string|null>,say?:(text:string)=>void,write?:(text:string)=>void,waitS?:number}} World
 * @param {World} o
 */
function context(o) {
  const env = o.env || process.env;
  return {
    env,
    tty: o.tty ?? Boolean(process.stdin.isTTY),
    line: o.line || readLine,
    say: o.say || ((/** @type {string} */ t) => console.error(t)),
    write: o.write || ((/** @type {string} */ t) => { process.stderr.write(t); }),
    waitS: o.waitS ?? 100,
  };
}
/** @typedef {ReturnType<typeof context>} Ctx */

/**
 * The words of `ssh`. The target stands after `--`, so it is never an option. No option here is about the host key: ssh
 * checks it, as the person set it up. `-a` and `-x`: the server gets no use of the keys and the display of the PC.
 * `-e none`: no key that a person types is a command for ssh itself.
 * @param {string} target @param {string} text @param {boolean} tty
 */
export function sshArgs(target, text, tty) {
  if (!isTarget(target)) throw new Error('Give the server as host or user@host, such as root@203.0.113.7. For a port or a key, use a host name of your ssh configuration.');
  return [tty ? '-t' : '-T', '-a', '-x', '-e', 'none', '-o', 'ConnectTimeout=30', '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=8', '-o', 'ClearAllForwardings=yes', '-o', 'RemoteCommand=none', '--', target, text];
}

/** @param {Ctx} c */
function sshProgram(c) {
  const found = findProgram('ssh', c.env);
  if (!found) throw new Error('Foreman did not find the program "ssh" on this PC. Install the OpenSSH client, open a new terminal, then run the command again.');
  return launchable(found);
}

/** One line of the server that is safe to show: no control character, no colour, no token. @param {string} s */
const clean = (s) => shown(s.replace(/\u001b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\u0007\u001b]*(?:\u0007|\u001b\\)?|.)/g, ''), 400);
const MOST = 4 * 1024 * 1024;

/**
 * Take the output of a server apart: the facts of our script, and lines to show. A question with no line end, such as the
 * one of `sudo`, shows after a short wait. A half fact and a half token never do.
 * @param {(text:string)=>void} write @param {(name:string,value:string)=>void} [told] it gets each fact at once, because the connection can end next
 */
export function reader(write, told = () => {}) {
  /** @type {Map<string,string>} */ const facts = new Map();
  const text = new StringDecoder('utf8');
  let buf = '';
  let size = 0;
  let open = false; // a question stands there with no line end
  let rest = false; // the start of this line is gone already, so what follows is no fact
  /** @type {any} */ let timer = null;
  const line = (/** @type {string} */ l) => {
    const m = rest ? null : /^FM1 ([a-z_]{1,16}) ([A-Za-z0-9+/=]*)$/.exec(l);
    rest = false;
    if (m) { const v = Buffer.from(m[2], 'base64').toString('utf8'); facts.set(m[1], v); told(m[1], v); return; }
    const t = clean(l);
    // ssh says that each session on a terminal ended. That is no news here.
    if (/^Connection to \S+ closed\.$/.test(t)) return;
    if (t || open) write(`${t}\n`);
    open = false;
  };
  const idle = () => {
    // Only the end can hold a half token, and a part of a token is shorter than this. The whole text would take a long time.
    if (!buf || (!rest && (buf.startsWith('FM1 ') || 'FM1 '.startsWith(buf))) || /(?:m|mb|mbt|mbt_[\w-]*)$/i.test(buf.slice(-100))) return;
    const t = clean(buf);
    buf = '';
    rest = true;
    if (t) { write(`${t} `); open = true; }
  };
  return {
    facts,
    /** False when a server sends more than any script of ours. @param {Buffer} d */
    add(d) {
      size += d.length;
      if (size > MOST) return false;
      buf += text.write(d);
      const parts = buf.split(/\r\n|\n|\r(?!$)/);
      buf = /** @type {string} */ (parts.pop());
      for (const p of parts) line(p);
      clearTimeout(timer);
      if (buf) timer = setTimeout(idle, 300);
      return true;
    },
    end() { clearTimeout(timer); if (buf) line(buf.replace(/\r$/, '')); buf = ''; },
  };
}

/**
 * Run a script there, and read its answer. The key of a fact of the ordinary user starts with `u_`.
 * A script waits 15 minutes at most for the lock. So 20 minutes here, and no change comes after Foreman said that it stopped.
 * @param {Ctx} c @param {string} target @param {string} script @param {string[]} words @param {{tty?:boolean,minutes?:number,made?:()=>void}} [o]
 * @returns {Promise<{code:number|null,facts:Map<string,string>}>}
 */
function read(c, target, script, words, { tty = false, minutes = 20, made = () => {} } = {}) {
  if (tty && !c.tty) throw new Error('That server asks for a password for sudo, so run this command yourself, in your own terminal.');
  const { command: program, prefix } = sshProgram(c);
  const args = [...prefix, ...sshArgs(target, command(script, words), tty)];
  return new Promise((resolve, reject) => {
    const p = spawn(program, args, { env: withoutTokens(c.env), shell: false, stdio: [tty ? 'inherit' : 'ignore', 'pipe', 'pipe'] });
    /** @type {any} */ let bad = null;
    const out = reader(c.write, (k, v) => { if (k === 'made' && v === 'yes') { try { made(); } catch (e) { bad = e; } } });
    const err = reader(c.write); // ssh itself speaks here. No fact comes from it.
    let late = false;
    const timer = setTimeout(() => { late = true; p.kill(); }, minutes * 60000);
    p.stdout.on('data', (d) => { if (!out.add(d)) p.kill(); });
    p.stderr.on('data', (d) => { if (!err.add(d)) p.kill(); });
    p.on('error', () => { clearTimeout(timer); reject(new Error('Foreman could not start the program "ssh" on this PC.')); });
    p.on('close', (code) => {
      clearTimeout(timer);
      out.end(); err.end();
      if (bad) reject(bad);
      else if (late) reject(new Error('The server did not finish in time. Run the same command again, and Foreman goes on where it stopped.'));
      else resolve({ code, facts: out.facts });
    });
  });
}

/** Give the whole terminal to `ssh`. The state of the server then says if the step is done. @param {Ctx} c @param {string} target @param {string} script @param {string[]} words */
function hand(c, target, script, words) {
  const { command: program, prefix } = sshProgram(c);
  const r = spawnSync(program, [...prefix, ...sshArgs(target, command(script, words), true)], { env: withoutTokens(c.env), shell: false, stdio: 'inherit' });
  if (r.error || r.status === null || r.status === 255) throw new Error('The connection to the server ended. Run the same command again, and Foreman goes on where it stopped.');
  if (r.status === 3) throw new Error('The server stopped before that step. Run the same command again, and Foreman says why.');
}

// ---- What the server says ----

/** The closed list of the reasons to stop. @type {Record<string,string>} */
const STOPS = {
  word: 'The server did not understand Foreman. Run the command again.',
  os: 'Foreman sets up a server with Ubuntu 22.04, Ubuntu 24.04 or Debian 12 only. This server has another system.',
  arch: 'Foreman sets up a server with a 64-bit Intel, AMD or ARM processor only.',
  systemd: 'This server does not run systemd, and the service of Foreman needs it.',
  nosudo: 'This server has no sudo, and you do not sign in as root. Sign in as root, or as a user that can use sudo.',
  homeleft: 'The home folder of that user is there, but the user is not. Remove that folder, or give another name with --user.',
  usersystem: 'That name belongs to the system. Give another name with --user.',
  usergroup: 'That user is in one more group, and a group can give rights. Agents need a user of their own. Give another name with --user.',
  usersudo: 'That user can use sudo, so agents must not run as that user. Give another name with --user.',
  userhome: 'Foreman cannot use the home folder of that user. Give another name with --user.',
  useradd: 'The server did not make the user. Read the lines above.',
  busy: 'Another set-up of this server still runs. Wait for it, then run the same command again.',
  dpkg: 'An installation of packages on this server is not finished, and it can belong to another program. Foreman does not finish it, and it changed nothing. To see it, run there as root: dpkg --audit. To finish it, run there as root: dpkg --configure -a. Then run the same command again.',
  apt: 'The package source of the server did not install the programs. Read the lines above. Then run the same command again.',
  linger: 'The server did not let the programs of that user run with nobody signed in.',
  manager: 'The service manager of that user did not answer in 30 seconds. Restart the server, then run the same command again.',
  disk: 'Foreman could not write in the home folder of that user. Look at the free disk space of the server.',
  nodeget: 'The server could not download Node. Look at the network of the server, then run the same command again.',
  nodesum: 'The downloaded Node is not the one that Foreman expects, so Foreman did not install it. Run the same command again.',
  nodetaken: 'That user has a node, npm or npx in ~/.local/bin that Foreman did not put there, and Foreman replaces none. Remove it, or give another name with --user. Then run the same command again.',
  nodeslow: 'Node on the server gave no answer in 20 seconds, so the server is very busy. Delete nothing there. Try again later with the same command.',
  noderun: `Node does not run on this server. On the server, delete the folder ~/.local/lib/node-${NODE.version} of that user. Then run the same command again.`,
  claudeget: 'The installer of Claude Code did not finish. Read the lines above. Then run the same command again.',
  clone: 'The server could not clone the repository. The https address must be of a public repository. For a private one, give its ssh address, such as git@example.com:team/app.git. Check it, then run the same command again.',
  cloneprivate: 'The server could not clone the repository. Read the lines above. Check the address, then run the same command again.',
  nossh: 'The server has no Git or no ssh client, and a private repository needs both. Install the package openssh-client there. Then run the same command again.',
  homechars: 'The path of the home folder of that user holds a special character, and Foreman puts no deploy key there. Give another name with --user.',
  keymake: 'The server did not make the deploy key. Look at the free disk space of the server. Then run the same command again.',
  keybad: 'The deploy key on the server is not complete, and Foreman replaces none. On the server, look in ~/.metorite/foreman/keys of that user. Remove the folder of that key, then run the same command again.',
  hostkey: 'The server does not trust the key of the git host. You did not type yes, or that key changed. Ask the git host for the right fingerprint. Then run the same command again.',
  keydenied: 'The git host did not take the deploy key. Add the key to that one repository, with write access. Then run the same command again, and Foreman shows the same key.',
  noprogram: 'Foreman is not installed on that server. To go on with the set-up, run foreman server add again.',
  setread: 'Foreman could not read the setting again, so it does not know the value now. Run the same command again.',
  set: 'Foreman on the server did not take that value, and the setting is as before. Read the lines above.',
  repotaken: 'A folder with the name of the repository is there already, and it holds something else. Give that folder with --folder, or move it.',
  folder: 'That folder is not on the server, or the user of the agents may not write there.',
  folderwide: 'That folder is too wide. Give the folder of one project.',
  allow: 'Foreman on the server did not allow the folder. Read the lines above. Then run the same command again.',
  remote: 'Foreman allowed the folder, but it did not turn on the links to the Claude sessions. To turn them on, run on the server as that user: foreman config remoteControl on',
};
/** These steps use the network as the user of the agents, who gets no proxy setting. */
const DOWNLOADS = ['nodeget', 'claudeget', 'clone'];
const PROXY = ' This server uses a proxy, and Foreman cannot use one to set up a server. Give the server a direct way to the addresses above.';

const json = (/** @type {string|undefined} */ t) => { try { const v = JSON.parse(t || ''); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; } catch { return {}; } };
const count = (/** @type {unknown} */ n) => (Number.isInteger(n) && /** @type {number} */ (n) >= 0 && /** @type {number} */ (n) < 100000 ? /** @type {number} */ (n) : 0);
const folderOk = (/** @type {unknown} */ f) => typeof f === 'string' && f.length < 4096 && f.startsWith('/') && !HIDDEN.test(f);

/** One picture of a server, from its facts. Each value is checked, because the server can say anything. @param {Map<string,string>} f */
function picture(f) {
  const is = (/** @type {string} */ k, v = 'yes') => f.get(k) === v;
  const status = json(f.get('u_status'));
  const list = json(f.get('u_allowed'));
  const org = ORG.test(f.get('u_org') || '') ? /** @type {string} */ (f.get('u_org')) : null;
  const allowed = Array.isArray(list.allowed) ? list.allowed.filter(folderOk) : [];
  const bound = (Array.isArray(list.bindings) ? list.bindings : []).filter((/** @type {any} */ b) => b && allowed.includes(b.folder) && (org === null || b.organizationId === org)).map((/** @type {any} */ b) => /** @type {string} */ (b.folder));
  const missing = (f.get('missing') || '').split(' ').filter((x) => ['git', 'curl', 'ca-certificates'].includes(x));
  const node = Number(/^v(\d{1,3})\.\d+\.\d+$/.exec(f.get('u_node') || '')?.[1] || 0);
  return {
    arch: is('arch', 'arm64') ? 'arm64' : 'x64', user: is('user', 'there'), home: is('home', '700'), missing, linger: is('linger'), manager: is('manager'),
    node: node >= 20, claude: is('u_claude'), signedIn: is('u_signedin'),
    signin: is('u_signin'), email: EMAIL.test(f.get('u_email') || '') ? /** @type {string} */ (f.get('u_email')) : '', org,
    version: /^\d{1,5}\.\d{1,5}\.\d{1,5}$/.test(f.get('u_version') || '') ? /** @type {string} */ (f.get('u_version')) : null,
    commands: Array.isArray(list.commands) ? list.commands.filter(folderOk) : [],
    installed: status.connected === true && status.sync === true && json(f.get('u_service')).installed === true,
    on: status.on !== false, sync: status.on === true && status.watching === true && status.state === 'All is well.',
    remote: is('u_remote', 'on') ? 'on' : is('u_remote', 'off') ? 'off' : null, says: typeof status.state === 'string' ? clean(status.state) : '',
    running: count(status.running), maxRunning: count(status.maxRunning), bound, folder: folderOk(f.get('u_folder')) ? /** @type {string} */ (f.get('u_folder')) : null,
  };
}
/** @typedef {ReturnType<typeof picture>} Picture */
/** @typedef {{kind:string,value:string,name:string}} Project */
const NONE = Object.freeze({ kind: 'none', value: 'none', name: 'none' });

/** The kind of a project for the server. A private repository is a repository there too. @param {Project} project */
const words = (project) => [project.kind === 'private' ? 'repo' : project.kind, project.value, project.name];

/** The step that is left, or null for a server that is complete. @param {Picture} p @returns {string|null} */
export function stepLeft(p) {
  if (!p.user || !p.home) return 'the Linux user for the agents';
  if (p.missing.length || !p.node || !p.claude) return 'Git, Node and Claude Code';
  if (!p.linger || !p.manager) return 'the service manager of the Linux user';
  if (!p.signedIn) return 'the sign-in to Claude Code';
  if (!p.installed) return 'the installation of Foreman with the setup code of Metorite';
  if (!p.bound.length) return 'a folder where agents may work';
  if (!p.on) return 'to turn watching on. On the server, run as that user: foreman watch --on';
  if (!p.sync) return `a good sync with Metorite.${p.says ? ` The server says: ${p.says}` : ' The service of Foreman does not answer yet.'}`;
  return null;
}

/** Turn a call into a picture, or into one sentence. @param {{code:number|null,facts:Map<string,string>}} r */
function answer(r) {
  const stop = r.facts.get('stop') ?? r.facts.get('u_stop');
  if (stop !== undefined) throw new Error(Object.hasOwn(STOPS, stop) ? STOPS[stop] + (DOWNLOADS.includes(stop) && r.facts.get('proxy') === 'yes' ? PROXY : '') : 'The server gave an answer that Foreman does not know.');
  if (r.code === 255) throw new Error('ssh did not reach the server, or the connection ended. Read the lines above. Then run the same command again.');
  if (r.code !== 0) throw new Error(r.facts.has('sudo') || r.facts.has('os') ? 'Foreman could not finish on the server. Sign in as root, or as a user that can use sudo. Then run the same command again.' : 'The server did not run the look of Foreman. Read the lines above.');
  return r.facts;
}

/**
 * Look at the server. It changes nothing.
 * @param {Ctx} c @param {string} target @param {string} user @param {Project} project @param {{ask:boolean}} memo it keeps that `sudo` asks here
 * @param {number} [waitS]
 */
async function look(c, target, user, project, memo, waitS = 0) {
  const all = [user, ...words(project), String(waitS)];
  if (!memo.ask) {
    const f = answer(await read(c, target, scripts().look, all));
    if (f.get('sudo') !== 'password') return whole(f);
    memo.ask = true;
  }
  return whole(answer(await read(c, target, scripts().lookAsk, all, { tty: true })));
}
/** A look that has no word about the user is no look. @param {Map<string,string>} f */
function whole(f) {
  if (!['new', 'there'].includes(f.get('user') || '')) throw new Error('The server gave an answer that Foreman does not know.');
  return picture(f);
}

// ---- The commands ----

const yes = (/** @type {string|null} */ t) => /^y(es)?$/i.test((t || '').trim());
const AGAIN = 'The server is not complete. To go on, run the same command again.';
const NOTHING = 'Foreman changed nothing.';
const LINKS = 'May you open each Claude session of that server from your other devices? Claude then makes a link for each session. Type y for yes, or press Enter for no: ';
/** @param {string} user */
const READS = (user) => `Such an agent can read each file of "${user}", also its sign-ins and its deploy keys.`;
/** @param {string} folder */
const sayClaude = (folder) => `\nClaude Code opens now on the server, in ${clean(folder)}.\n  1. Sign in, if it asks.\n  2. Answer the question about trust.\n  3. Type /exit to come back.\n`;

/** The changes that are left, for the person to read. @param {Picture} p @param {string} user @param {Project} project */
function changes(p, user, project) {
  const src = sources();
  const clone = ['repo', 'private'].includes(project.kind) && p.folder === null;
  return [
    ...(p.user ? [] : [`Make the Linux user "${user}" for the agents. It is in no other group, and it cannot use sudo.`]),
    ...(p.user && p.home ? [] : [`Close the home folder of "${user}" to all other users (mode 0700).${p.user ? ' A program of another user that reads files there, such as a web server, then stops working.' : ''}`]),
    ...(p.missing.length ? [`Install ${p.missing.join(', ')} from the package source of the server.`] : []),
    ...(p.node ? [] : [`Download Node ${NODE.version} from ${NODE.base}/node-${NODE.version}-linux-${p.arch}.tar.gz, and check its sha256.`]),
    ...(p.claude ? [] : [`Run the installer of Claude Code from ${src.claude}. It downloads Claude Code from ${CLAUDE_FROM}.`]),
    ...(p.linger ? [] : [`Let the programs of "${user}" run with nobody signed in (loginctl enable-linger).`]),
    ...(clone && project.kind === 'private' ? [`Make one deploy key for ${project.value} on the server, if it is not there yet. Its private half stays in ~/.metorite/foreman/keys of "${user}". You add the public half at the git host.`] : []),
    ...(clone ? [`Clone ${project.value} to ~/code/${project.name}.`] : []),
    ...(p.signedIn && p.bound.length ? [] : ['Open Claude Code there. You sign in, and you answer the question about trust.']),
    ...(p.installed ? [] : [`Run the installer of Foreman: ${src.install}\n     It downloads Foreman from ${APP_URL}/foreman/bundle.json. Foreman then calls ${new URL(metoriteUrl('mcp')).origin}.\n     ${p.signin ? '' : 'You paste the setup code of Metorite at the prompt of the server. '}It starts a service of "${user}".`]),
    ...(project.kind !== 'none' && !(p.folder && p.bound.includes(p.folder)) ? [`Let agents work in ${p.folder ?? (clone ? `~/code/${project.name}` : project.value)}.`] : []),
  ];
}

/** Whose server this is, in one line. A person with one email in two organizations sees only here that a code was a wrong one. @param {{signin:boolean,email:string,org:string|null}} p */
const seatLine = (p) => (p.signin ? `Signed in to Metorite as ${clean(p.email) || 'not known'}, organization ${p.org ? clean(p.org) : 'not known'}.` : 'Not signed in to Metorite.');
/** Can the sessions there be opened from other devices? A stop in the middle can leave this off after a yes. @param {'on'|'off'|null} state @param {string} user */
const linksLine = (state, user) => `Links that open its Claude sessions from your other devices: ${state ?? 'not known'}.${state ? ` To turn them ${state === 'on' ? 'off' : 'on'}, run on the server as "${user}": foreman config remoteControl ${state === 'on' ? 'off' : 'on'}` : ''}`;

/** What a person must know before the yes. @param {Picture} p @param {string} user @param {Project} project @param {boolean} made did Foreman make that user? */
const warnings = (p, user, project, made) => [
  ...(p.user && !made ? [`The user "${user}" is there already. Agents get all its files, and each person who can sign in as "${user}" can read your sign-ins.`] : []),
  ...(!p.user && project.kind === 'folder' ? [`The user "${user}" is new, so it has no right to ${project.value} yet. If that user may not write there, Foreman stops after it made the user.`] : []),
];

/**
 * May this PC go on with a user that is signed in there? One Linux user belongs to one person in one organization, and
 * that can be another one than the sign-in of this PC. For a server that this PC saved, the person decides one time. A
 * server that it did not save is refused. When a side is not known, only a saved server goes on. With no sign-in on this PC, the last yes counts in its place.
 * @param {Ctx} c @param {Picture} p @param {Omit<Server,'complete'>} server
 */
async function samePerson(c, p, server) {
  if (!p.signin) return;
  const old = servers().find((s) => s.target === server.target && s.user === server.user);
  const mine = connectionInfo();
  const org = savedOrganization();
  const here = mine?.email && org ? { email: mine.email, org } : null;
  const seat = p.email && p.org ? { email: p.email, org: p.org } : null;
  if (here && seat && here.email.toLowerCase() === seat.email.toLowerCase() && here.org === seat.org) return;
  if (!old) throw new Error(`Foreman runs as "${server.user}" on that server already, for another person or another organization, or this PC cannot see for whom. One Linux user belongs to one person in one organization. Give another name with --user, such as --user agents-2. ${NOTHING}`);
  if (!seat || (!here && !old.seat) || (old.seat?.email === seat.email && old.seat.org === seat.org)) return;
  c.say(`\nThe user "${server.user}" on that server is signed in to Metorite as another one than ${here ? 'this PC' : 'the one that you agreed to'}.\n  The server: ${clean(seat.email)}, organization ${clean(seat.org)}\n${here ? `  This PC:    ${clean(here.email)}, organization ${clean(here.org)}` : `  Before:     ${clean(old.seat?.email || '')}, organization ${clean(old.seat?.org || '')}`}`);
  if (yes(await c.line('Is the sign-in of the server right? Its agents work for that person and that organization. Type y for yes, or press Enter for no: '))) { keep({ ...old, seat }); return; }
  keep({ ...old, complete: false });
  // With no program, no command there can sign the user out. The two files are the whole sign-in.
  throw new Error(`The server is not complete. ${p.version === null
    ? `To sign that user out, delete these two files of "${server.user}" on the server: ~/.metorite/foreman/connection.json and ~/.metorite/foreman/connection-runner.json.`
    : `To sign that user out, run on the server as "${server.user}": foreman disconnect.`} Then run the same command again, and give the right setup code.`);
}

/** The public half of a deploy key: one plain line with no comment. The server can say anything, so each byte counts. @param {string|undefined} text @returns {{line:string,print:string}|null} */
export function publicKey(text) {
  const m = /^ssh-ed25519 ([A-Za-z0-9+/]{68})$/.exec(text ?? '');
  const blob = Buffer.from(m?.[1] ?? '', 'base64');
  if (!m || blob.length !== 51 || blob.subarray(0, 19).toString('latin1') !== '\0\0\0\u000bssh-ed25519\0\0\0 ') return null;
  return { line: m[0], print: `SHA256:${crypto.createHash('sha256').update(blob).digest('base64').replace(/=+$/, '')}` };
}

/**
 * The key, the first contact with the git host and the clone of a private repository (texts 3 to 7 of §23.2). Foreman reads
 * the public half only. ssh itself asks about the key of the git host, and the person answers there.
 * @param {Ctx} c @param {string} target @param {string} user @param {Project} project @param {{ask:boolean}} memo @param {boolean} there is the clone there?
 * @returns {Promise<{p:Picture,warning:string|null}>}
 */
async function repository(c, target, user, project, memo, there) {
  const where = [user, project.value];
  if (!there) {
    const key = publicKey(answer(await read(c, target, scripts().key, where, { tty: memo.ask })).get('u_key'));
    if (!key) throw new Error('The server gave no right public key, so Foreman shows none. Run the same command again.');
    c.say(`\nThis is the deploy key of ${project.value}:\n\n${key.line}\n\n  Fingerprint: ${key.print}\n  An agent with the right to run commands can read the private half of this key on the server.\n  1. At the git host, open the settings of that one repository, and add this deploy key.\n  2. Give it write access, so that agents can push their branches.\n`);
    if (await c.line('Press Enter when the key is there: ') === null) throw new Error(AGAIN);
    c.say('\nThe server connects to the git host now. If ssh does not know that host, it shows a fingerprint and asks you.\n  Compare it with the fingerprint that the git host publishes. Type yes only if both are the same.\n');
    hand(c, target, scripts().contact, where);
  }
  c.say(there ? 'Foreman looks if the deploy key may push.' : 'Foreman clones the repository now. This can take some minutes.');
  const f = answer(await read(c, target, scripts().clone, [user, ...words(project), '0'], { tty: memo.ask, minutes: 70 }));
  const p = whole(f);
  if (f.get('u_push') === 'yes') return { p, warning: null };
  const key = publicKey(f.get('u_key'));
  const warning = `WARNING: The server cannot push to ${project.value}, so agents cannot send their work. ${key
    ? `At the git host, remove the deploy key of that repository. Then add it again with write access:\n${key.line}`
    : `The folder ${clean(p.folder ?? '')} was not cloned by Foreman. Give its git sign-in the right to push.`}`;
  c.say(`\n${warning}\n`);
  return { p, warning };
}

/** @param {Ctx} c @param {string} target @param {{name?:string,user?:string,repo?:string,folder?:string}} v */
async function add(c, target, v) {
  const user = v.user ?? 'agents';
  if (!isTarget(target)) sshArgs(target, '', false);
  if (!USER.test(user) || user === 'root') throw new Error('Give a plain name after --user: small letters, numbers, "-" and "_", such as agents-acme.');
  if (v.repo !== undefined && v.folder !== undefined) throw new Error('Give --repo or --folder, and not both.');
  /** @type {Project} */
  let project = v.repo !== undefined ? projectOf(v.repo) : v.folder !== undefined ? projectOf(v.folder) : NONE;
  if ((v.repo !== undefined && project.kind === 'folder') || (v.folder !== undefined && project.kind !== 'folder')) throw new Error('Give the address of a repository after --repo, and the path of a folder on the server after --folder.');
  const all = servers();
  const old = all.find((s) => s.target === target && s.user === user);
  const host = /** @type {string} */ (target.split('@').pop());
  const name = v.name ?? old?.name ?? (host.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+/, '').slice(0, 40).replace(/-+$/, '') || 'server');
  if (!NAME.test(name)) throw new Error('Give a plain name after --name: 1 to 40 small letters, numbers and "-".');
  if (old && old.name !== name) throw new Error(`This PC knows that server as "${old.name}" already. Leave out --name.`);
  if (all.some((s) => s.name === name && s !== old)) throw new Error(`This PC has another server with the name "${name}". Give another name with --name.`);
  if (!c.tty) throw new Error('Foreman asks questions here. Run this command in a terminal.');

  const server = { name, target, user };
  const memo = { ask: false };
  /** @type {string|null} */ let warning = null;
  /** @param {Picture} p @param {boolean} changed */
  const end = (p, changed) => {
    const left = stepLeft(p);
    if (changed || old || left === null) keep({ ...server, complete: left === null });
    return { ...server, complete: left === null, left, warning, signin: p.signin, email: p.email, org: p.org, remoteControl: p.installed ? p.remote : null, installed: p.installed };
  };
  c.say(`Foreman looks at ${target}. It changes nothing yet.`);
  let p = await look(c, target, user, project, memo);
  await samePerson(c, p, server);
  if (stepLeft(p) === null) {
    if (p.folder && !p.bound.includes(p.folder)) c.say(`Foreman did not add ${clean(p.folder)}, because this server is complete. To add a folder, run: foreman server allow ${name} <folder>`);
    else if (!p.folder && project.kind !== 'none') c.say(`Foreman did not clone ${project.value}, because this server is complete. Clone it on the server as "${user}". Then run: foreman server allow ${name} <folder>`);
    return end(p, false);
  }

  // Step 2. Each question comes before the first change.
  if (project.kind === 'none' && !p.bound.length) {
    const text = await c.line('Which project may agents work in there? Give the https address of a public repository, the ssh address of a private one, or a folder of the server: ');
    if (text === null || !text.trim()) throw new Error(`Foreman needs a project. ${NOTHING}`);
    project = projectOf(text);
    if (p.user) p = await look(c, target, user, project, memo); // a folder that is not there stops here
  }
  const plan = changes(p, user, project);
  if (plan.length) for (const t of warnings(p, user, project, old?.made === true)) c.say(`\nWARNING: ${t}`);
  c.say(plan.length ? `\nForeman changes this on ${target}:\n${plan.map((t, i) => `  ${i + 1}. ${t}`).join('\n')}\n` : '\nEach part is there. Foreman waits for a good sync.');
  if (plan.length && !yes(await c.line('Do you agree to all of this? Type y for yes, or press Enter for no: '))) throw new Error(`You did not agree. ${NOTHING}`);
  const allow = project.kind !== 'none' && !(p.folder && p.bound.includes(p.folder));
  const remote = !allow || p.bound.length ? 'keep' : yes(await c.line(LINKS)) ? 'yes' : 'no';
  keep({ ...server, complete: false, ...(p.user ? {} : { made: false }) }); // from here, the same command goes on

  // Steps 3 to 6.
  const hidden = project.kind === 'private';
  const there = p.folder !== null;
  if (!p.user || !p.home || p.missing.length || !p.node || !p.claude || !p.linger || !p.manager || (project.kind !== 'none' && !hidden && !p.folder)) {
    c.say('Foreman sets up the server now. This can take some minutes.');
    const r = await read(c, target, scripts().setup, [user, ...words(hidden ? NONE : project), '0'], { tty: memo.ask, minutes: 120, made: () => keep({ ...server, complete: false, made: true }) });
    p = whole(answer(r));
  }
  if (hidden && allow) ({ p, warning } = await repository(c, target, user, project, memo, there));
  const folder = p.folder ?? p.bound[0];
  if (!folder) throw new Error(`Foreman did not find the folder on the server. ${AGAIN}`);
  if (!p.signedIn || allow) {
    c.say(sayClaude(folder));
    hand(c, target, scripts().claude, [user, folder]);
    p = await look(c, target, user, project, memo);
    if (!p.signedIn) return end(p, true);
  }

  // Step 7. The code goes from the terminal to ssh, and this program does not run at that time.
  if (!p.installed) {
    c.say(`\nThe installer of Foreman runs now on the server.\n${p.signin
      ? '  1. That user is signed in to Metorite already. Press Enter to keep that sign-in.\n  2. At each other question, press Enter.'
      : '  1. In Metorite, open Integrations, AI agents, and press "Set up a machine". Copy the setup code.\n  2. Paste the code at the prompt of the server. Nothing shows while you paste.\n  3. At the question about a folder, press Enter.'}\n${allow ? 'At its end, the installer says that one step is left: choose a folder. Do not run that command. Foreman does that step here after it.\n' : ''}`);
    hand(c, target, scripts().install, [user]);
    p = await look(c, target, user, project, memo);
    c.say(`\n${seatLine(p)}`);
    await samePerson(c, p, server);
    if (!p.installed) return end(p, true);
  }

  // Steps 8 and 9.
  if (allow && !p.bound.includes(folder)) {
    const may = await c.line(`May agents also run commands in ${clean(folder)}, such as tests? ${READS(user)} Type y for yes, or press Enter for no: `);
    c.say('Foreman allows the folder, and waits for a good sync with Metorite.');
    p = whole(answer(await read(c, target, scripts().allow, [user, ...words(project), String(c.waitS), folder, yes(may) ? 'yes' : 'no', remote], { tty: memo.ask })));
  } else if (stepLeft(p) !== null) p = await look(c, target, user, project, memo, c.waitS);
  return end(p, true);
}

/**
 * A server that this PC saved, for a command that changes one thing there.
 * @param {Ctx} c @param {string} name @param {Project} project
 */
async function known(c, name, project) {
  const s = saved(name);
  if (!c.tty) throw new Error('Foreman asks questions here. Run this command in a terminal.');
  const memo = { ask: false };
  const p = await look(c, s.target, s.user, project, memo);
  await samePerson(c, p, s);
  c.say(seatLine(p)); // a PC with no sign-in compares nothing, so the person must see whose server it is
  return { s, memo, p };
}

/** One more folder for agents, or another command right for a folder that is there. @param {Ctx} c @param {string} name @param {string} text */
async function allowMore(c, name, text) {
  const project = projectOf(text);
  if (project.kind !== 'folder') throw new Error('Give the path of a folder on the server, such as /srv/app or ~/app. Foreman clones a repository only with foreman server add.');
  const { s, memo, p } = await known(c, name, project);
  const left = stepLeft(p);
  if (left !== null) throw new Error(`The server "${s.name}" is not complete. One step is left: ${left.replace(/\.$/, '')}. ${NOTHING}`);
  const folder = p.folder;
  if (!folder) throw new Error('The server gave an answer that Foreman does not know.');
  const had = p.bound.includes(folder) ? p.commands.includes(folder) : null;
  const done = (/** @type {boolean} */ commands, /** @type {boolean} */ changed, /** @type {string|null} */ step) => ({ name: s.name, folder, commands, changed, left: step });
  let commands;
  if (had !== null) {
    c.say(`Agents may work in ${clean(folder)} already. ${had ? 'They may also run commands there.' : 'They may not run commands there.'}`);
    const a = (await c.line(`May agents run commands there? ${READS(s.user)} Type y for yes, n for no, or press Enter to change nothing: `) ?? '').trim();
    commands = yes(a) ? true : /^no?$/i.test(a) ? false : had;
    if (commands === had) return done(had, false, null);
  } else {
    c.say(sayClaude(folder));
    hand(c, s.target, scripts().claude, [s.user, folder]);
    commands = yes(await c.line(`May agents also run commands in ${clean(folder)}, such as tests? ${READS(s.user)} Type y for yes, or press Enter for no: `));
  }
  c.say('Foreman allows the folder, and waits for a good sync with Metorite.');
  const after = whole(answer(await read(c, s.target, scripts().allow, [s.user, ...words(project), String(c.waitS), folder, commands ? 'yes' : 'no', 'keep'], { tty: memo.ask })));
  if (!after.bound.includes(folder) || after.commands.includes(folder) !== commands) throw new Error('The server does not show that right now. Run the same command again.');
  return done(commands, true, stepLeft(after));
}

/** One setting of `foreman config` there. The server checks the value, and Foreman reads it again. @param {Ctx} c @param {string} name @param {string} key @param {string} value */
async function setOne(c, name, key, value) {
  if (!SETTINGS.includes(key)) throw new Error(`There is no setting "${shown(key, 40)}". Use one of: ${SETTINGS.join(', ')}.`);
  if (!value.trim() || value.startsWith('-') || Buffer.byteLength(value) > 1000 || HIDDEN.test(value)) throw new Error(`Give a plain value for ${key}. It does not start with a dash. ${NOTHING}`);
  const { s, memo, p } = await known(c, name, NONE);
  if (p.version === null) throw new Error(STOPS.noprogram);
  if (key === 'remoteControl' && value === 'on' && !yes(await c.line(LINKS))) throw new Error(`You did not agree. ${NOTHING}`);
  const now = answer(await read(c, s.target, scripts().set, [s.user, key, value], { tty: memo.ask })).get('u_setting');
  const right = key !== 'agentsFolder' ? now === ({ on: 'true', off: 'false' }[value] ?? String(Number(value))) : value === 'default' ? now === 'null' : folderOk(now);
  if (!right) throw new Error('The server does not show that value now. Run the same command again.');
  return { name: s.name, key, value: clean(/** @type {string} */ (now)) };
}

/** @param {string} name */
function saved(name) {
  const s = servers().find((x) => x.name === name);
  if (!s) throw new Error('This PC knows no server with that name. Run: foreman server list');
  return s;
}

/** @param {{name:string,target:string,user:string,complete:boolean,left:string|null,warning:string|null}} r */
const ending = (r) => `${r.warning ? `${r.warning}\n` : ''}${seatLine(r)}\n${r.installed ? `${linksLine(r.remoteControl, r.user)}\n` : ''}${r.complete ? `The server "${r.name}" is complete. In Metorite, open a task and press "Ask an agent".` : `The server "${r.name}" is not complete. One step is left: ${r.left}${/[.!?]$/.test(r.left || '') ? '' : '.'}\nTo go on, run the same command again.`}`;

const OPTIONS = { add: ['name', 'user', 'repo', 'folder', 'json'], allow: ['json'], set: ['json'], list: ['json'], status: ['json'] };
/** How many words follow each command. */
const WORDS = { add: 1, allow: 2, set: 3, list: 0, status: 1 };
/** Only a person runs these. `env -i` hides the marks of an agent from the server, so this PC must look. `update` and `remove` (SRV-1c) are in the list before they exist. */
const PERSONS = ['add', 'allow', 'set', 'update', 'remove'];
const HOW = 'Run: foreman server add <user@host>, allow <name> <folder>, set <name> <key> <value>, list, or status <name>';

/**
 * `foreman server add | allow | set | list | status`. Returns the exit code.
 * @param {string[]} rest @param {any} values @param {(data:any,text:string)=>void} out @param {World} [o]
 */
export async function serverCommand(rest, values, out, o = {}) {
  const c = context(o);
  const [sub, arg, ...more] = rest;
  if (PERSONS.includes(sub) && inAgent(c.env)) throw new Error('A person must set up a server, or change one. Run this command yourself, in your own terminal.');
  for (const t of [...rest, ...Object.values(values)]) noCode(t);
  if (!Object.hasOwn(OPTIONS, sub ?? '')) throw new Error(HOW);
  const known = /** @type {keyof typeof OPTIONS} */ (sub);
  const other = Object.keys(values).find((k) => !OPTIONS[known].includes(k));
  if (other !== undefined) throw new Error(`"foreman server ${sub}" does not take ${other.length > 1 ? '--' : '-'}${shown(other, 30)}. ${NOTHING}`);
  for (const k of ['name', 'user', 'repo', 'folder']) if (values[k] !== undefined && typeof values[k] !== 'string') throw new Error(`Give a value after --${k}.`);
  if (rest.length - 1 !== WORDS[known]) throw new Error(sub === 'list' ? 'Give nothing after "foreman server list".' : HOW);

  if (sub === 'list') {
    const l = servers();
    out({ servers: l }, l.length ? l.map((s) => `${s.name}  ${s.target}  user ${s.user}  ${s.complete ? 'complete' : 'not complete'}`).join('\n') : 'This PC knows no server. Run: foreman server add <user@host>');
    return 0;
  }
  try {
    if (sub === 'add') {
      const r = await add(c, arg, values);
      out(r, ending(r));
      return r.complete ? 0 : 1;
    }
    if (sub === 'allow') {
      const r = await allowMore(c, arg, more[0]);
      out(r, `${r.changed ? 'Agents may now work in' : `${NOTHING} Agents may work in`} ${clean(r.folder)}, and they may ${r.commands ? 'also' : 'not'} run commands there.${r.left ? `\nOne step is left: ${r.left}` : ''}`);
      return 0;
    }
    if (sub === 'set') {
      const r = await setOne(c, arg, more[0], more[1]);
      out(r, `On the server "${r.name}", ${r.key} is ${r.value} now.`);
      return 0;
    }
  } catch (e) {
    if (e instanceof Stopped) throw new Error('You stopped the command. Run the same command again, and Foreman goes on where it stopped.');
    throw e;
  }
  const s = saved(arg);
  const p = await look(c, s.target, s.user, NONE, { ask: false });
  const left = stepLeft(p);
  out({ name: s.name, target: s.target, user: s.user, complete: left === null, version: p.version, running: p.running, maxRunning: p.maxRunning, left, email: p.email, org: p.org, remoteControl: p.installed ? p.remote : null }, [
    `${s.name}: ${left === null ? 'complete' : 'not complete'}`,
    `Server: ${s.target}, Linux user "${s.user}"`,
    `Foreman: ${p.version ?? 'not installed'}`,
    `Jobs: ${p.running} of ${p.maxRunning}`,
    seatLine(p),
    ...(p.installed ? [linksLine(p.remote, s.user)] : []),
    ...(left === null ? [] : [`One step is left: ${left}${/[.!?]$/.test(left) ? '' : '.'}`]),
  ].join('\n'));
  return 0;
}
