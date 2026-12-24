// @ts-check
/**
 * `foreman connect`, `foreman connect --runner` and `foreman disconnect`: the sign-in of this machine.
 * Each token comes from the hidden prompt of a terminal, and from nowhere else.
 */
import { TOKEN_RE, forgetConnection, redact, saveConnection, saveRunner } from './connection.mjs';
import { MetoriteError, createReader } from './metorite.mjs';

/** The string of a field, from its `untrusted_text` wrapper or a bare string, else null. @param {any} v */
export function plain(v) {
  let t = v;
  if (v && typeof v === 'object') t = v.untrusted_text;
  return typeof t === 'string' ? t : null;
}

/** A text from the server that is safe to show: one line, no control character, no token. @param {string} s */
export const shown = (s, max = 120) => redact(s.replace(/[\p{C}\p{Zl}\p{Zp}]/gu, ' ').trim().slice(0, max));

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
 * Read one line from a terminal with nothing shown.
 * @param {string} prompt
 * @param {any} [input] @param {any} [output]
 * @returns {Promise<string>}
 */
export function readHidden(prompt, input = process.stdin, output = process.stderr) {
  if (!input.isTTY || typeof input.setRawMode !== 'function') {
    throw new Error('Foreman reads the token at a hidden prompt only. Run this command in a terminal, and on Windows in PowerShell or Windows Terminal.');
  }
  return new Promise((resolve, reject) => {
    let text = '';
    const end = (fn, value) => {
      input.off('data', onData);
      input.off('end', onEnd);
      try { input.setRawMode(false); } catch { /* the terminal is gone */ }
      input.pause();
      output.write('\n');
      fn(value);
    };
    const stop = () => end(reject, new Error('You stopped the command. Foreman saved nothing.'));
    const onEnd = stop;
    const onData = (chunk) => {
      const clean = chunk.toString('utf8').replace(/\u001b\[[0-9;?]*[ -/]*[@-~]/g, ''); // arrow keys and paste marks
      for (const ch of clean) {
        if (ch === '\r' || ch === '\n') return end(resolve, text);
        if (ch === '\u0003' || ch === '\u0004') return stop();
        if (ch === '\u007f' || ch === '\b') text = text.slice(0, -1);
        else if (ch >= ' ' && text.length < 512) text += ch;
      }
    };
    input.setRawMode(true); // hidden first, and only then the prompt
    output.write(prompt);
    input.on('data', onData);
    input.on('end', onEnd);
    input.resume();
  });
}

/**
 * `foreman connect`. `readSecret` is a parameter for the tests of this program only.
 * @param {{readSecret?:(prompt:string)=>Promise<string>}} [o]
 * @returns {Promise<{email:string,machine:string}>}
 */
export async function connect({ readSecret = readHidden } = {}) {
  const token = (await readSecret('Paste the box token of this machine. Nothing shows while you paste. Then press Enter: ')).trim();
  if (!TOKEN_RE.test(token)) throw new Error('That is not a box token. In Metorite, open Integrations, AI agents, Connect a box, and copy the token. Foreman saved nothing.');
  const who = await whoIs(createReader(token));
  if (!who.machine) throw new Error('Metorite gave no name for this machine. Make a new box token with a short name, such as "My PC". Foreman saved nothing.');
  if (!who.scopes.includes('projects:read') || !who.scopes.includes('projects:write')) {
    throw new Error('This token may not read and change tasks, so an agent cannot work with it. Make a new box token with both choices on. Foreman saved nothing.');
  }
  saveConnection({ token, email: who.email, machine: who.machine });
  return { email: who.email, machine: who.machine };
}

/**
 * `foreman connect --runner` (FORGE-7a): save the second token of this seat. It starts nothing.
 *
 * Metorite answers a runner token on no read, so this command cannot prove whose token it is.
 * It proves two things with one `whoami`: the token is live, and it is a runner token.
 * @param {{readSecret?:(prompt:string)=>Promise<string>}} [o]
 */
export async function connectRunner({ readSecret = readHidden } = {}) {
  const token = (await readSecret('Paste the runner token of this machine. Nothing shows while you paste. Then press Enter: ')).trim();
  if (!TOKEN_RE.test(token)) throw new Error('That is not a box token. In Metorite, open Integrations, AI agents, Connect a box, turn on Machine reporter, and copy the token. Foreman saved nothing.');
  let runner = false;
  try {
    await createReader(token).read('whoami');
  } catch (e) {
    if (!(e instanceof MetoriteError) || !e.runner) throw e;
    runner = true;
  }
  if (!runner) throw new Error('This token can do more than the sync, so it is not a runner token. Make a new box token with Machine reporter on. Foreman saved nothing.');
  saveRunner(token);
}

/**
 * The three commands. The token is never an argument, so any other word is refused and not repeated.
 * @param {string} cmd @param {string[]} argv @param {(data:any,text:string)=>void} out
 */
export async function connectCommand(cmd, argv, out) {
  const runner = cmd === 'connect' && argv.includes('--runner');
  if (argv.some((a) => a !== cmd && a !== '--json' && !(runner && a === '--runner'))) {
    throw new Error(`Give nothing after "foreman ${cmd}${runner ? ' --runner' : ''}". If you typed a token, revoke it in Metorite, because this terminal keeps what you type.`);
  }
  if (cmd === 'disconnect') {
    const had = forgetConnection();
    out({ connected: false, had }, had ? 'This machine is signed out, and each token is deleted here. To end a token itself, revoke it in Metorite, under Integrations, AI agents.' : 'This machine was not connected.');
    return 0;
  }
  if (runner) {
    await connectRunner();
    out({ runner: true }, 'Saved the runner token. Foreman cannot check whose token it is, so use only one that you made for this machine.\nNothing uses it yet.');
    return 0;
  }
  const c = await connect();
  out({ connected: true, ...c }, `Connected as ${shown(c.email)} on ${shown(c.machine)}.\nTo let "Ask an agent" start work on this machine, run: foreman watch`);
  return 0;
}
