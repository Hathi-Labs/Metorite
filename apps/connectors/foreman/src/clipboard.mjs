// @ts-check
/**
 * `foreman connect --clipboard` (APP-3b, metorite_forge.md §22.3, B17 to B22): the Foreman app connects this PC with the
 * setup code that a person copied in Metorite. The app never gets the code. It asks for a plan, it shows the plan to the
 * person, and after a yes it gives the check of that plan back. Nothing is saved without a check that still holds.
 *
 * The clipboard can hold any private text. So no error, no answer and no log of this file repeats a word of it.
 */
import crypto from 'node:crypto';
import { boundFolders, projectName } from './bindings.mjs';
import { checkAgent, checkRunner, newCode, readCode, shown } from './connect.mjs';
import { connectionInfo, loadToken, powershell, savePair, savedOrganization, seatStamp } from './connection.mjs';
import { MetoriteError, createReader } from './metorite.mjs';
import { HIDDEN, inAgent } from './safety.mjs';
import { works } from './selfupdate/swap.mjs';
import { allowedFolders, bindings, testOn, withLock } from './store.mjs';

/** A whole setup code: two tokens and a project. PowerShell and this file use the same text. */
const FORM = 'mbt_[A-Za-z0-9_-]{43}\\.mbt_[A-Za-z0-9_-]{43}\\.[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}';
const WHOLE = new RegExp(`^${FORM}$`);

// Both texts are fixed, and they hold no cmdlet: the module log of PowerShell can record the parameters of one
// (see connection.mjs). The code comes out on stdout and goes in on stdin.
const PS_HEAD = "$ErrorActionPreference='Stop';[void][Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms');";
/** It writes the clipboard only when all of it is a setup code. So another text of the person never leaves it. */
export const PS_READ = `${PS_HEAD}$c=[Windows.Forms.Clipboard]::GetText('UnicodeText').Trim();if([regex]::IsMatch($c,'\\A${FORM}\\z')){[Console]::Out.Write($c)}`;
/** It compares and empties in one step. An answer is `emptied` or `other`, and no answer is a failure. */
export const PS_CLEAR = `${PS_HEAD}$t=[Console]::In.ReadLine();$c=[Windows.Forms.Clipboard]::GetText('UnicodeText').Trim();if([String]::Equals($c,$t,[StringComparison]::Ordinal)){[Windows.Forms.Clipboard]::Clear();[Console]::Out.Write('emptied')}else{[Console]::Out.Write('other')}`;

/**
 * `read` gives a setup code or null. `clear` empties the clipboard when it still holds the code, and it is true when the
 * code is not there any more.
 * @typedef {{read:()=>string|null,clear:(code:string)=>boolean}} Clipboard
 */

/** The clipboard of Windows. A test never gets it. @param {(script:string,input:string)=>string|null} [run] @returns {Clipboard} */
export function windowsClipboard(run) {
  if (!run && testOn()) throw new Error('A test must give its own clipboard.');
  const ps = run ?? powershell;
  return { read: () => ps(PS_READ, ''), clear: (code) => ['emptied', 'other'].includes(ps(PS_CLEAR, code) ?? '') };
}

const NO_CODE = 'Foreman found no setup code on the clipboard. In Metorite, press Copy beside the code, then try again. Nothing changed.';
const LATER = 'Foreman got no clear answer from Metorite, so nothing changed. Try again in some minutes.';
const LIVE = 'This PC is connected to Metorite already, so nothing changed. To connect it again, first open PowerShell and run: foreman disconnect';
const BUSY = 'An agent or an update still works on this PC, so nothing changed. Wait for its end, then try again.';
const CHANGED = 'The setup code or this PC changed after the question, so Foreman saved nothing. Try again.';

/** The setup code of the clipboard, or null. @param {Clipboard} clip */
function codeOf(clip) {
  let text = '';
  try { text = (clip.read() ?? '').trim(); } catch { /* an error can hold words of the clipboard */ }
  const code = WHOLE.test(text) ? readCode(text) : null;
  return code && code.projectId ? { text, agent: code.agent, runner: code.runner, projectId: code.projectId } : null;
}

/** An agent of now must never get the sign-in of another organization. */
function idle() { if (works()) throw new Error(BUSY); }

/** Stop when Metorite takes the saved sign-in. Only one that it refuses, or that does not open, gives its place to a new one. */
async function notLive() {
  if (connectionInfo() === null) return;
  let token;
  try { token = loadToken(); } catch { return; }
  try { await createReader(token).read('whoami'); } catch (e) {
    if (e instanceof MetoriteError && (e.kind === 'signin' || e.kind === 'revoked')) return;
    throw e;
  }
  throw new Error(LIVE);
}

/** True when this PC worked for another organization before. After a disconnect, only its folders still say so. @param {string} org */
function otherOrganization(org) {
  const was = savedOrganization();
  return was !== null ? was !== org : bindings().some((b) => allowedFolders().includes(b.folder)) && !boundFolders(org).length;
}

/** A text of Metorite for the question: no hidden character, no row of spaces and no token. @param {string} s @param {number} max */
const show = (s, max) => shown(s, max).replace(HIDDEN, ' ').trim();

/**
 * With no `who`, it answers the plan and saves nothing. With `who`, it does each check again, and it saves both tokens
 * only when the check is the one of the question.
 * @param {{who?:string,clipboard?:Clipboard,platform?:string}} [o]
 */
export async function connectClipboard({ who, clipboard, platform = process.platform } = {}) {
  if (inAgent()) throw new Error('A person must connect this PC, so Foreman did not read the clipboard. Nothing changed.');
  if (platform !== 'win32') throw new Error('Foreman reads the clipboard on Windows only. Nothing changed. Run: foreman connect --code');
  const clip = clipboard ?? windowsClipboard();
  idle();
  const seat = seatStamp();
  const code = codeOf(clip);
  if (!code) throw new Error(NO_CODE);
  try {
    await notLive();
    const c = await checkAgent(code.agent).catch(newCode);
    await checkRunner(code.runner).catch(newCode);
    const org = c.organizationId;
    const machine = show(c.machine, 120);
    if (!org || !machine) throw new Error(LATER);
    const project = { id: code.projectId, name: show(await projectName(createReader(code.agent), code.projectId), 80) };
    const check = crypto.createHash('sha256').update(JSON.stringify([c.email, c.machine, org, project.id])).digest('hex');
    const seen = { email: show(c.email, 320), machine, project };
    if (who === undefined) return { ...seen, otherOrganization: otherOrganization(org), check };
    if (who !== check) throw new Error(CHANGED);
    // The tokens are sealed first, because Windows can need many seconds for that. The last look and the write are one step.
    savePair({ token: code.agent, runner: code.runner, email: c.email, machine: c.machine, organizationId: org, projectId: project.id }, (write) => withLock(() => {
      idle();
      if (seatStamp() !== seat) throw new Error(CHANGED);
      write();
    }));
    return { connected: true, ...seen, cleared: emptied(clip, code.text) };
  } catch (e) {
    throw e instanceof MetoriteError ? new Error(LATER) : e;
  }
}

/** The connection is saved here, so a failure is an answer and no error. @param {Clipboard} clip @param {string} text */
function emptied(clip, text) { try { return clip.clear(text) === true; } catch { return false; } }

/**
 * The two commands of the app: `--plan`, and `--who=<check>`. Each other word is refused, and it is not repeated.
 * @param {string[]} argv @param {(data:any,text:string)=>void} out @param {{clipboard?:Clipboard,platform?:string}} [o] for a test
 */
export async function clipboardCommand(argv, out, o = {}) {
  const words = argv.filter((a) => !['connect', '--clipboard', '--json'].includes(a));
  const who = /^--who=([0-9a-f]{64})$/.exec(words[0] ?? '')?.[1];
  if (words.length !== 1 || (!who && words[0] !== '--plan')) {
    throw new Error('The Foreman app runs "foreman connect --clipboard". In a terminal, run: foreman connect --code. If you typed a token, revoke it in Metorite, because this terminal keeps what you type.');
  }
  const r = await connectClipboard({ ...o, who });
  out(r, who ? `Connected as ${r.email} on ${r.machine}.` : `Foreman would connect this PC as ${r.email} on ${r.machine}, for the project "${r.project.name}". Nothing changed.`);
  return 0;
}
