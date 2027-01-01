// @ts-check
/**
 * `foreman follow`: the one line between the Foreman app and this program (FORGE-APP, task 7337).
 *
 * The app starts it as a child. It writes one JSON line for each change of the tray. In an installed Foreman with no open
 * trial, the line holds `app`, the version of this program: an older app then starts itself again (§22.5 U26). With no
 * key for an update, no line holds it. It writes nothing else, and it reads one word in each line:
 *   open    a person asks: answer with an address that opens the screen one time, and with the `screen` that gave it
 *   start   the same, but the app asks by itself: after a stop since the start of this program, it starts no screen
 *   pause   start no new agent here
 *   resume  take new agents again
 *   quit    the app ends: start no new agent until the app opens again, say so, then end
 * Each `open` and each `start` gets one answer, in order: the app counts them.
 * The end of the input ends this program too, and that changes no setting: a crash of the app must not pause the PC.
 *
 * The app never gets the secret of the screen. Only a person at the tray sends a word: the page has no way to this input.
 */
import readline from 'node:readline';
import { openCode, stopScreen } from './desktop.mjs';
import { url } from './guard.mjs';
import { readTray, savedScreen, screenRests, stoppedAt, visit } from './server.mjs';
import { fileURLToPath } from 'node:url';
import { FOREMAN_VERSION } from '../forge.mjs';
import { pinnedKeys } from '../selfupdate/get.mjs';
import { versionIn } from '../selfupdate/guard.mjs';
import { readState } from '../selfupdate/state.mjs';
import { leaveProgram } from '../selfupdate/lock.mjs';
import { installedBase } from '../store.mjs';
import { isOff, quitPaused, turnOff, turnOn } from '../watch.mjs';

const PROGRAM = fileURLToPath(new URL('../..', import.meta.url));
/** Another version is in the folder of this program. The app then starts that one (§22.5 U25). */
const replaced = () => { const v = versionIn(PROGRAM); return v !== null && v !== FOREMAN_VERSION; };

/**
 * The version that the app should have, or null: no key and so no update, no proof yet, or a program that the install
 * command did not make.
 * @param {{base?:string|null,keys?:readonly string[]}} [o] for a test
 */
export const appVersion = ({ base = installedBase(), keys } = {}) => { const s = base === null || !pinnedKeys(keys) ? null : readState(base); return s && s.phase !== 'trial' ? FOREMAN_VERSION : null; };

/** The page asks more often while it is open. The tray needs less. */
export const FOLLOW_MS = 10000;

/**
 * @param {{input?:NodeJS.ReadableStream,write?:(line:string)=>void,everyMs?:number,old?:()=>boolean,app?:()=>string|null}} [o] `old` and `app` are for a test
 * @returns {Promise<number>}
 */
export async function follow({ input = process.stdin, write = (l) => { process.stdout.write(`${l}\n`); }, everyMs = FOLLOW_MS, old = replaced, app = () => appVersion() } = {}) {
  leaveProgram();
  let last = '';
  let cookie = /** @type {string|null} */ (null);
  let renewed = false;
  let ended = false;
  let first = true;
  /** The last stop of the screen that was there when the app started this. A newer one can be an install that writes the files now. */
  let began = stoppedAt();
  const say = (o) => write(JSON.stringify(o));
  const enter = async (/** @type {number|null} */ before) => { const c = await openCode(before); cookie = c ? await visit(c) : null; return cookie ? readTray(cookie) : null; };

  /** @param {number|null} before the last stop when this look began @returns {Promise<any>} The words of the tray, or the line that says why there are none. */
  const ask = async (before) => {
    let r = cookie ? await readTray(cookie) : null;
    if (!r || r.status === 403) {
      cookie = null;
      // A command stopped the screen, and an update can write the files now. The app start and a press of a person still start it.
      if (!first && !savedScreen() && screenRests()) return 'The Foreman screen was stopped. It starts again soon';
      r = await enter(before);
    }
    // The screen of an older Foreman still runs after an update. It does not know this question, so a new one takes its place, one time.
    if (r && r.status === 404 && !renewed) {
      if (await stopScreen() !== true) return 'An older Foreman screen still runs';
      renewed = true;
      began = stoppedAt(); // that stop was our own
      r = await enter(began);
    }
    return r && r.status === 200 && r.json ? r.json : 'The Foreman screen gives no answer';
  };

  const look = async () => {
    if (ended) return;
    if (!first && old()) { lines.close(); return; } // the app starts this command again, from the new folder
    let t;
    try { t = await ask(first ? began : stoppedAt()); } catch (e) { cookie = null; t = /^Another program/.test(String(e && /** @type {any} */ (e).message)) ? 'Another program uses the address of Foreman' : 'The Foreman screen gives no answer'; }
    first = false;
    if (ended) return;
    // `screen` changes when a new screen runs. The open window then needs a new address.
    const f = savedScreen();
    const version = app();
    const now = JSON.stringify({ type: 'tray', ...(typeof t === 'string' ? { tray: 'problem', line: t, paused: isOff(), running: 0 } : t), screen: f ? f.pid : 0, ...(version ? { app: version } : {}) });
    if (now !== last) { last = now; write(now); }
  };

  const lines = readline.createInterface({ input });
  // The person opened the app again, so the pause of the last Quit ends. A pause that the person chose stays.
  if (quitPaused()) turnOn({ fresh: false });

  // One thing at a time: a look and a word never cross.
  let chain = look();
  const then = (fn) => { chain = chain.then(fn).catch(() => {}); return chain; };
  let waits = false;
  const timer = setInterval(() => { if (waits) return; waits = true; then(look).then(() => { waits = false; }); }, everyMs);

  const open = async (/** @type {number|null} */ before) => {
    if (ended) return;
    let answer;
    try { const c = await openCode(before); if (!c) throw new Error('The screen gave no code.'); answer = { url: `${url()}?c=${c}`, screen: savedScreen()?.pid ?? 0 }; }
    catch (e) { answer = { error: String(e && /** @type {any} */ (e).message) }; }
    if (!ended) say({ type: 'open', ...answer });
  };
  /** Save what a word changes, at once and in order. A look can wait for a busy screen longer than the app waits for Quit. @param {string} word */
  const save = (word) => {
    if (word === 'pause') turnOff();
    else if (word === 'resume') turnOn();
    else if (word === 'quit') { if (!isOff()) turnOff('quit'); say({ type: 'quit' }); } // The app ends only after this line.
  };

  for await (const l of lines) {
    const word = l.trim();
    try { save(word); } catch { /* the disk: Quit gives no answer, and the app says so */ }
    if (word === 'quit') break;
    // A press counts from its own moment, so it starts the screen again after a stop. The app itself counts from its start.
    if (word === 'open') { const at = stoppedAt(); then(() => open(at)); } else if (word === 'start') then(() => open(began)); else if (word === 'pause' || word === 'resume') then(look);
  }
  ended = true;
  clearInterval(timer);
  await chain;
  lines.close();
  return 0;
}
