// @ts-check
/**
 * `foreman connect`, `foreman connect --runner` and `foreman disconnect`: the sign-in of this machine.
 * Each token comes from the hidden prompt of a terminal. The one other way is `connect --clipboard` of the Foreman app
 * (clipboard.mjs), and it takes a whole setup code only.
 */
import fs from 'node:fs';
import readline from 'node:readline';
import { PassThrough } from 'node:stream';
import { TOKEN_RE, connectionInfo, forgetConnection, forgetRunner, hasRunner, redact, saveConnection, savePair, saveRunner, savedOrganization } from './connection.mjs';
import { noOtherSession } from './reach.mjs';
import { serviceFile, withLock } from './store.mjs';
import { MetoriteError, createReader } from './metorite.mjs';

/** The string of a field, from its `untrusted_text` wrapper or a bare string, else null. @param {any} v */
export function plain(v) {
  let t = v;
  if (v && typeof v === 'object') t = v.untrusted_text;
  return typeof t === 'string' ? t : null;
}

/** A text from the server that is safe to show: one line, no control character, no token. @param {string} s */
export const shown = (s, max = 120) => redact(s.replace(/[\p{C}\p{Zl}\p{Zp}]/gu, ' ').trim().slice(0, max));

/** The one sentence about what the sync needs on the side of Metorite. */
export const NEEDS_ORDERS = 'An agent starts here only when Metorite sends start orders for your organization (its flag FORGE_ORGS). While that is off, "Ask an agent" starts nothing on this machine.';

const ORG = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const EMAIL = /^[^\s@\p{C}]{1,64}@[^\s@\p{C}]{1,250}$/u;

/**
 * Who this token is, from the one `whoami` of the server.
 * @param {{read:(name:string,args?:any)=>Promise<any>}} reader
 * @returns {Promise<{email:string,machine:string|null,scopes:string[],organizationId:string|null}>}
 */
export async function whoIs(reader) {
  const who = await reader.read('whoami');
  if (typeof who.email !== 'string' || !EMAIL.test(who.email)) throw new Error('Metorite did not say who this token is. Run the command again.');
  const machine = plain(who.connection_name);
  return {
    email: who.email.toLowerCase(),
    machine: machine !== null && machine.trim() ? machine : null,
    scopes: Array.isArray(who.scopes) ? who.scopes.filter((x) => typeof x === 'string') : [],
    organizationId: typeof who.organization_id === 'string' && ORG.test(who.organization_id) ? who.organization_id.toLowerCase() : null,
  };
}

/**
 * Read a terminal for a moment, and drop what comes. True when one of the keys was Ctrl+C. The terminal is raw here.
 * With `most`, it goes on until `ms` pass with no key, and `most` is the longest time. So a slow paste ends too. The clock
 * is not the one of the day, because a new server can set that one back.
 * @param {any} input @param {number} ms @param {number} [most]
 */
async function dropTyped(input, ms, most = 0) {
  let stop = false;
  let last = performance.now();
  const start = last;
  const drop = (chunk) => { last = performance.now(); if (/[\u0003\u0004]/.test(chunk.toString('utf8'))) stop = true; };
  input.on('data', drop);
  input.resume();
  await new Promise((r) => { setTimeout(r, ms); });
  while (last + ms > performance.now() && start + most > performance.now()) await new Promise((r) => { setTimeout(r, 10); });
  input.off('data', drop);
  return stop;
}

/**
 * Give the terminal back after a question. First it drops the rest of a paste, so that no later prompt and no shell gets it.
 *
 * The order is the point. On Windows, a terminal that leaves the raw mode while a read runs starts a read of one whole
 * line in the console. A later raw mode cannot take that read back, so it eats the next answer. So the read ends first,
 * and Node ends it one turn after `pause`.
 * @param {any} input
 */
async function giveBack(input) {
  const stop = await dropTyped(input, 60, 1000);
  input.pause();
  await new Promise((r) => { setImmediate(r); });
  try { input.setRawMode(false); } catch { /* the terminal is gone */ }
  return stop;
}

/**
 * Read one line from a terminal with nothing shown.
 * @param {string} prompt
 * @param {any} [input] @param {any} [output]
 * @returns {Promise<string>}
 */
export function readHidden(prompt, input = process.stdin, output = process.stderr) {
  if (!input.isTTY || typeof input.setRawMode !== 'function') {
    throw new Error('Foreman reads the token at a hidden prompt only. Run this command in a terminal, and on Windows in PowerShell or Windows Terminal.');
  }
  if (input.readableEnded || input.destroyed) return Promise.reject(new Error('You stopped the command. Foreman saved nothing.'));
  return new Promise((resolve, reject) => {
    let text = '';
    /** @param {boolean} stopped */
    const end = async (stopped) => {
      input.off('data', onData);
      input.off('end', stop);
      output.write('\n');
      if (await giveBack(input) || stopped) reject(new Error('You stopped the command. Foreman saved nothing.'));
      else resolve(text);
    };
    const stop = () => { end(true); };
    const onData = (chunk) => {
      const clean = chunk.toString('utf8').replace(/\u001b\[[0-9;?]*[ -/]*[@-~]/g, ''); // arrow keys and paste marks
      for (const ch of clean) {
        if (ch === '\r' || ch === '\n') { end(false); return; }
        if (ch === '\u0003' || ch === '\u0004') { stop(); return; }
        if (ch === '\u007f' || ch === '\b') text = text.slice(0, -1);
        else if (ch >= ' ' && text.length < 512) text += ch;
      }
    };
    input.setRawMode(true); // hidden first, and only then the prompt
    output.write(prompt);
    input.on('data', onData);
    input.on('end', stop);
    input.resume();
  });
}

/** A person pressed Ctrl+C at a visible question of the installer. */
export class Stopped extends Error {
  constructor() { super('You stopped the installation before its end. To finish it, run the install command again, type n, and paste the same code again.'); }
}

/** One question of `readline`. @param {string} prompt @param {any} input @param {any} output @param {boolean} terminal @returns {Promise<string|null>} */
const question = (prompt, input, output, terminal) => new Promise((resolve, reject) => {
  const rl = readline.createInterface({ input, output, terminal });
  rl.once('close', () => resolve(null));
  rl.on('SIGTSTP', () => {}); // Ctrl+Z does nothing. Else the process sleeps, and the shell gets a raw terminal.
  rl.once('SIGINT', () => { output.write('\n'); reject(new Stopped()); rl.close(); });
  rl.question(prompt, (text) => { resolve(text); rl.close(); });
});

/**
 * Read one line that a person sees, or null when the terminal closes. Ctrl+C throws `Stopped`. Never for a token.
 *
 * It first drops the keys from before the question, such as a second Enter after the hidden prompt. Else that Enter
 * answers a question that the person did not see yet. `readline` gets the keys, and not the terminal: it would leave the
 * raw mode at a wrong time (`giveBack`).
 * @param {string} prompt @param {any} [input] @param {any} [output] @returns {Promise<string|null>}
 */
export async function readLine(prompt, input = process.stdin, output = process.stderr) {
  if (input.readableEnded || input.destroyed) return null; // no key can come any more
  if (!input.isTTY) return question(prompt, input, output, false);
  const keys = new PassThrough();
  const give = (/** @type {any} */ chunk) => { keys.write(chunk); };
  const end = () => { keys.end(); };
  input.once('end', end);
  let stopped = false;
  let answer = null;
  try {
    input.setRawMode(true); // no echo of the dropped keys
    if (await dropTyped(input, 150)) throw new Stopped();
    input.on('data', give);
    answer = await question(prompt, keys, output, true);
  } finally {
    input.off('data', give);
    input.off('end', end);
    stopped = await giveBack(input);
  }
  if (stopped) throw new Stopped();
  return answer;
}

/**
 * The setup code of FORGE-8f: the agent token, the runner token and the project, with a dot between them.
 * The dialog of Metorite makes it (`setupCode` of `lib/runAgents.ts`). The project can be absent.
 * @param {string} text @returns {{agent:string,runner:string,projectId:string|null}|null}
 */
export function readCode(text) {
  const [agent, runner, project, ...more] = text.split('.');
  if (more.length || !TOKEN_RE.test(agent) || !TOKEN_RE.test(runner || '') || agent === runner) return null;
  if (project !== undefined && !ORG.test(project)) return null;
  return { agent, runner, projectId: project === undefined ? null : project.toLowerCase() };
}

/**
 * `foreman connect`. `readSecret` is a parameter for the tests of this program only.
 *
 * The runner token stays only when this token is of the same person and the same
 * organization as the one before. Else the sync could send the folder names of
 * one organization with the token of another one. What is not known is not the same.
 * @param {{readSecret?:(prompt:string)=>Promise<string>}} [o]
 * @returns {Promise<{email:string,machine:string,runnerForgotten?:true}>}
 */
export async function connect({ readSecret = readHidden } = {}) {
  const token = (await readSecret('Paste the box token of this machine. Nothing shows while you paste. Then press Enter: ')).trim();
  if (!TOKEN_RE.test(token)) throw new Error('That is not a box token. In Metorite, open Integrations, AI agents, Connect a box, and copy the token. Foreman saved nothing.');
  const who = await checkAgent(token);
  const same = who.organizationId !== null && savedOrganization() === who.organizationId && connectionInfo()?.email === who.email;
  const drop = hasRunner() && !same;
  if (drop) forgetRunner(); // first, so the two never stand side by side
  saveConnection({ token, email: who.email, machine: who.machine, organizationId: who.organizationId });
  return { email: who.email, machine: who.machine, ...(drop ? { runnerForgotten: true } : {}) };
}

/** Prove the first token with one `whoami`. It saves nothing. @param {string} token */
export async function checkAgent(token) {
  const who = await whoIs(createReader(token));
  if (!who.machine) throw new Error('Metorite gave no name for this machine. Make a new box token with a short name, such as "My PC". Foreman saved nothing.');
  if (!who.scopes.includes('projects:read') || !who.scopes.includes('projects:write')) {
    throw new Error('This token may not read and change tasks, so an agent cannot work with it. Make a new box token with both choices on. Foreman saved nothing.');
  }
  return { ...who, machine: who.machine };
}

/**
 * `foreman connect --runner` (FORGE-7a): save the second token of this seat. `foreman watch` then uses the sync (FORGE-7b).
 *
 * Metorite answers a runner token on no read, so this command cannot prove whose token it is.
 * It proves two things with one `whoami`: the token is live, and it is a runner token.
 * @param {{readSecret?:(prompt:string)=>Promise<string>}} [o]
 */
export async function connectRunner({ readSecret = readHidden } = {}) {
  const token = await askRunner(readSecret);
  await checkRunner(token);
  saveRunner(token);
}

/** @param {(prompt:string)=>Promise<string>} readSecret */
async function askRunner(readSecret) {
  const token = (await readSecret('Paste the runner token of this machine. Nothing shows while you paste. Then press Enter: ')).trim();
  if (!TOKEN_RE.test(token)) throw new Error('That is not a box token. In Metorite, open Integrations, AI agents, Connect a box, turn on Machine reporter, and copy the token. Foreman saved nothing.');
  return token;
}

/** Prove that a token is live, and that it is a runner token. It saves nothing. @param {string} token */
export async function checkRunner(token) {
  let runner = false;
  try {
    await createReader(token).read('whoami');
  } catch (e) {
    if (e instanceof MetoriteError && (e.kind === 'signin' || e.kind === 'refused')) throw new MetoriteError(e.kind, undefined, true);
    if (!(e instanceof MetoriteError) || !e.runner) throw e;
    runner = true;
  }
  if (!runner) throw new Error('This token can do more than the sync, so it is not a runner token. Make a new box token with Machine reporter on. Foreman saved nothing.');
}

/** A refused half of a code. The usual sentence names `foreman connect`, and that takes no code and can make a mixed pair. @param {unknown} e @returns {never} */
export function newCode(e) {
  if (e instanceof MetoriteError && ['signin', 'revoked', 'refused'].includes(e.kind)) {
    throw new Error('Metorite did not accept what you pasted. In Metorite, set up this machine again and copy the new code. Foreman saved nothing.');
  }
  throw e;
}

/**
 * `foreman connect --code` (FORGE-8f): both tokens and the project from ONE paste. It saves both tokens or none.
 *
 * An older dialog gives two tokens. The first one at this prompt works too, and then the second prompt comes.
 * @param {{readSecret?:(prompt:string)=>Promise<string>}} [o]
 * @returns {Promise<{email:string,machine:string,projectId:string|null}>}
 */
export async function connectCode({ readSecret = readHidden } = {}) {
  const text = (await readSecret('Paste the setup code from Metorite. Nothing shows while you paste. Then press Enter: ')).trim();
  const alone = TOKEN_RE.test(text);
  const code = alone ? { agent: text, runner: '', projectId: null } : readCode(text);
  if (!code) throw new Error('That is not a complete setup code. In Metorite, press Copy beside the code, then run this command again. Foreman saved nothing.');
  const who = await checkAgent(code.agent).catch(newCode);
  const runner = alone ? await askRunner(readSecret) : code.runner;
  await checkRunner(runner).catch(newCode);
  savePair({ token: code.agent, runner, email: who.email, machine: who.machine, organizationId: who.organizationId, projectId: code.projectId }, (write) => withLock(() => { noOtherSession(who.organizationId); write(); }));
  return { email: who.email, machine: who.machine, projectId: code.projectId };
}

/**
 * The commands of the sign-in. The token is never an argument, so any other word is refused and not repeated.
 * @param {string} cmd @param {string[]} argv @param {(data:any,text:string)=>void} out
 */
export async function connectCommand(cmd, argv, out) {
  // Loaded here only, because its modules import this file.
  if (cmd === 'connect' && argv.includes('--clipboard')) return (await import('./clipboard.mjs')).clipboardCommand(argv, out);
  const runner = cmd === 'connect' && argv.includes('--runner');
  const code = cmd === 'connect' && !runner && argv.includes('--code');
  if (argv.some((a) => a !== cmd && a !== '--json' && !(runner && a === '--runner') && !(code && a === '--code'))) {
    throw new Error(`Give nothing after "foreman ${cmd}${runner ? ' --runner' : code ? ' --code' : ''}". If you typed a token, revoke it in Metorite, because this terminal keeps what you type.`);
  }
  if (cmd === 'disconnect') {
    const had = forgetConnection();
    const service = fs.existsSync(serviceFile());
    out({ connected: false, had, ...(service ? { service } : {}) }, `${had ? 'This machine is signed out, and each token is deleted here. To end a token itself, revoke it in Metorite, under Integrations, AI agents.' : 'This machine was not connected.'}${service ? '\nThe service stays, and it starts no agent. To remove it, run: foreman service uninstall' : ''}`);
    return 0;
  }
  if (runner) {
    await connectRunner();
    out({ runner: true }, `Saved the runner token. Foreman cannot check whose token it is, so use only one that you made for this machine.\nforeman watch now gets its work from the sync, in place of the look every 20 seconds. ${NEEDS_ORDERS}`);
    return 0;
  }
  if (code) {
    const c = await connectCode();
    out({ connected: true, runner: true, ...c }, `Connected as ${shown(c.email)} on ${shown(c.machine)}.${c.projectId ? `\nProject: ${c.projectId}` : ''}`);
    return 0;
  }
  const c = await connect();
  out({ connected: true, ...c }, `Connected as ${shown(c.email)} on ${shown(c.machine)}.${c.runnerForgotten ? '\nForeman deleted the saved runner token, because it could not see that both tokens are of the same person and organization. Run: foreman connect --runner' : ''}\nTo let "Ask an agent" start work on this machine, run: foreman watch`);
  return 0;
}
