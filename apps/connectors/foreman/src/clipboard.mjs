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
import { connectionInfo, hasRunner, loadRunner, loadToken, powershell, savePair, savedOrganization, seatStamp } from './connection.mjs';
import { MetoriteError, createReader } from './metorite.mjs';
import { noOtherSession } from './reach.mjs';
import { HIDDEN, inAgent } from './safety.mjs';
import { works } from './selfupdate/swap.mjs';
import { allowedFolders, bindings, testOn, withLock } from './store.mjs';

/** A whole setup code: two tokens and a project. PowerShell and this file use the same text. */
const FORM = 'mbt_[A-Za-z0-9_-]{43}\\.mbt_[A-Za-z0-9_-]{43}\\.[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}';
const WHOLE = new RegExp(`^${FORM}$`);

// Both texts are fixed, and they hold no cmdlet: the module log of PowerShell can record the parameters of one
// (see connection.mjs). The code comes out on stdout and goes in on stdin.
const PS_HEAD = "$ErrorActionPreference='Stop';[void][Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms');";
/** It writes the clipboard only when all of it is a setup code, else `none`. So another text of the person never leaves it. */
export const PS_READ = `${PS_HEAD}$c=[Windows.Forms.Clipboard]::GetText('UnicodeText').Trim();if([regex]::IsMatch($c,'\\A${FORM}\\z')){[Console]::Out.Write($c)}else{[Console]::Out.Write('none')}`;
/** It compares and empties in one step. An answer is `emptied` or `other`. No answer is a failure, and an empty read is one too. */
export const PS_CLEAR = `${PS_HEAD}$t=[Console]::In.ReadLine();$c=[Windows.Forms.Clipboard]::GetText('UnicodeText').Trim();if([String]::Equals($c,$t,[StringComparison]::Ordinal)){[Windows.Forms.Clipboard]::Clear();[Console]::Out.Write('emptied')}elseif($c.Length -gt 0){[Console]::Out.Write('other')}`;
/** How long one of them may take. The app counts on it (`SAVE_LIMIT` of asks.rs). */
export const CLIP_MS = 10000;

/**
 * `read` gives a setup code, or another text when there is none. Null means that nobody could read the clipboard. `clear` empties the clipboard when it still holds the code, and it is true when the
 * code is not there any more.
 * @typedef {{read:()=>string|null,clear:(code:string)=>boolean}} Clipboard
 */

/** The clipboard of Windows. A test never gets it. @param {(script:string,input:string,timeout:number)=>string|null|undefined} [run] @returns {Clipboard} */
export function windowsClipboard(run) {
  if (!run && testOn()) throw new Error('A test must give its own clipboard.');
  const ps = run ?? powershell;
  return { read: () => ps(PS_READ, '', CLIP_MS) ?? null, clear: (code) => ['emptied', 'other'].includes(ps(PS_CLEAR, code, CLIP_MS) ?? '') };
}

const NO_CODE = 'Foreman found no setup code on the clipboard. In Metorite, press Copy beside the code, then try again. Nothing changed.';
const UNREAD = 'Foreman could not read the clipboard. Try again, or run: foreman connect --code';
const LATER = 'Foreman got no clear answer from Metorite, so nothing changed. Try again in some minutes.';
const SLOW = 'Windows did not open the saved sign-in of this PC in time, so nothing changed. Try again in some minutes.';
const NO_PROJECT = 'Metorite does not let you open the project of this setup code, so nothing changed. In Metorite, set up this machine again with a project that you can open.';
const LIVE = 'This PC is connected to Metorite already, so nothing changed. To connect it again, first open PowerShell and run: foreman disconnect. The setup code can still be on the clipboard. Copy another text to remove it.';
const BUSY = 'An agent or an update still works on this PC, so nothing changed. Wait for its end, then try again.';
const CHANGED = 'The setup code or this PC changed after the question, so Foreman saved nothing. Try again.';

/** The setup code of the clipboard. @param {Clipboard} clip */
function codeOf(clip) {
  let read = null;
  try { read = clip.read(); } catch { /* an error can hold words of the clipboard */ }
  if (read === null) throw new Error(UNREAD);
  const text = read.trim();
  const code = WHOLE.test(text) ? readCode(text) : null;
  if (!code || !code.projectId) throw new Error(NO_CODE);
  return { text, agent: code.agent, runner: code.runner, projectId: code.projectId };
}

/** An agent of now must never get the sign-in of another organization. */
function idle() { if (works()) throw new Error(BUSY); }

/** True when Metorite refuses a token. Each other failure goes to the caller. @param {string} token */
async function refused(token) {
  try { await createReader(token).read('whoami'); } catch (e) {
    if (e instanceof MetoriteError && e.runner) return false; // a live runner token gets this answer
    if (e instanceof MetoriteError && (e.kind === 'signin' || e.kind === 'revoked')) return true;
    throw e;
  }
  return false;
}

/**
 * Stop when Metorite takes the saved sign-in. Only one that it refuses, or that does not open, gives its place to a new one.
 * A person can revoke the runner token alone. Then no agent starts here, and the page shows the button, so that counts too.
 * A time limit of Windows proves nothing, so the sign-in then stays. @param {() => string} open
 */
async function notLive(open) {
  if (connectionInfo() === null) return;
  let token;
  try { token = open(); } catch (e) { if (/** @type {any} */ (e).slow) throw new Error(SLOW); return; }
  if (await refused(token)) return;
  let runner = null;
  try { runner = hasRunner() ? loadRunner() : null; } catch { /* it does not open, and the sign-in is live */ }
  if (runner && await refused(runner)) return;
  throw new Error(LIVE);
}

/** The name of the project. A wait does not help when Metorite refuses the project itself. @param {string} token @param {string} id */
async function nameOf(token, id) {
  try { return show(await projectName(createReader(token), id), 80); } catch (e) {
    if (e instanceof MetoriteError && (e.answered || e.kind === 'refused')) throw new Error(NO_PROJECT);
    throw e;
  }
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
 * `open` reads the saved sign-in, and it is a parameter for a test only.
 * @param {{who?:string,clipboard?:Clipboard,platform?:string,open?:()=>string}} [o]
 */
export async function connectClipboard({ who, clipboard, platform = process.platform, open = loadToken } = {}) {
  if (inAgent()) throw new Error('A person must connect this PC, so Foreman did not read the clipboard. Nothing changed.');
  if (platform !== 'win32') throw new Error('Foreman reads the clipboard on Windows only. Nothing changed. Run: foreman connect --code');
  const clip = clipboard ?? windowsClipboard();
  idle();
  const seat = seatStamp();
  const code = codeOf(clip);
  try {
    await notLive(open);
    const c = await checkAgent(code.agent).catch(newCode);
    await checkRunner(code.runner).catch(newCode);
    const org = c.organizationId;
    const machine = show(c.machine, 120);
    if (!org || !machine) throw new Error(LATER);
    noOtherSession(org);
    const project = { id: code.projectId, name: await nameOf(code.agent, code.projectId) };
    // The hash of the whole code is in it, so another half of a code is another check. No token comes back from a hash.
    const sha = (/** @type {string} */ t) => crypto.createHash('sha256').update(t).digest('hex');
    const check = sha(JSON.stringify([c.email, c.machine, org, project.id, sha(code.text)]));
    const seen = { email: show(c.email, 320), machine, project };
    if (who === undefined) return { ...seen, otherOrganization: otherOrganization(org), check };
    if (who !== check) throw new Error(CHANGED);
    // The tokens are sealed first, because Windows can need many seconds for that. The last look and the write are one step.
    savePair({ token: code.agent, runner: code.runner, email: c.email, machine: c.machine, organizationId: org, projectId: project.id }, (write) => withLock(() => {
      idle();
      noOtherSession(org);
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
 * @param {string[]} argv @param {(data:any,text:string)=>void} out @param {{clipboard?:Clipboard,platform?:string,open?:()=>string}} [o] for a test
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
