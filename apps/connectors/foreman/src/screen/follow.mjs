// @ts-check
/**
 * `foreman follow`: the one line between the Foreman app and this program (FORGE-APP, task 7337).
 *
 * The app starts it as a child. It writes one JSON line for each change of the tray, and it reads one word in each line:
 *   open    answer with an address that opens the screen one time
 *   pause   start no new agent here
 *   resume  take new agents again
 *   quit    the app ends: start no new agent until the app opens again, then end
 * The end of the input ends this program too, and that changes no setting: a crash of the app must not pause the PC.
 *
 * The app never gets the secret of the screen. Only a person at the tray sends a word: the page has no way to this input.
 */
import readline from 'node:readline';
import { openScreen, stopScreen } from './desktop.mjs';
import { url } from './guard.mjs';
import { launchCode, readTray, savedScreen, visit } from './server.mjs';
import { isOff, quitPaused, turnOff, turnOn } from '../watch.mjs';

/** The page asks more often while it is open. The tray needs less. */
export const FOLLOW_MS = 10000;

/**
 * @param {{input?:NodeJS.ReadableStream,write?:(line:string)=>void,everyMs?:number}} [o]
 * @returns {Promise<number>}
 */
export async function follow({ input = process.stdin, write = (l) => { process.stdout.write(`${l}\n`); }, everyMs = FOLLOW_MS } = {}) {
  let last = '';
  let cookie = /** @type {string|null} */ (null);
  let renewed = false;
  let ended = false;
  const say = (o) => write(JSON.stringify(o));
  const code = async () => { await openScreen({ show: false }); const f = savedScreen(); return f ? launchCode(f) : null; };

  const look = async () => {
    let t = null;
    try {
      if (!cookie) { const c = await code(); cookie = c ? await visit(c) : null; }
      let r = cookie ? await readTray(cookie) : null;
      if (r && r.status === 403) { cookie = null; const c = await code(); cookie = c ? await visit(c) : null; r = cookie ? await readTray(cookie) : null; }
      // The screen of an older Foreman still runs after an update. It does not know this question, so a new one takes its place, one time.
      if (r && r.status === 404 && !renewed) { renewed = true; cookie = null; await stopScreen(); return look(); }
      if (r && r.status === 200) t = r.json; else cookie = null;
    } catch { cookie = null; }
    if (ended) return;
    const now = JSON.stringify(t ? { type: 'tray', ...t } : { type: 'tray', tray: 'problem', line: 'The Foreman screen gives no answer', paused: isOff(), running: 0 });
    if (now !== last) { last = now; write(now); }
  };

  // The person opened the app again, so the pause of the last Quit ends. A pause that the person chose stays.
  if (quitPaused()) turnOn();

  // One thing at a time: a look and a word never cross.
  let chain = look();
  const then = (fn) => { chain = chain.then(fn).catch(() => {}); return chain; };
  const timer = setInterval(() => { then(look); }, everyMs);

  const act = async (word) => {
    if (word === 'open') {
      try { const c = await code(); if (!c) throw new Error('The screen gave no code.'); say({ type: 'open', url: `${url()}?c=${c}` }); }
      catch (e) { say({ type: 'open', error: String(e && /** @type {any} */ (e).message) }); }
    } else if (word === 'pause') { turnOff(); await look(); }
    else if (word === 'resume') { turnOn(); await look(); }
    else if (word === 'quit') { if (!isOff()) turnOff('quit'); }
  };

  const lines = readline.createInterface({ input });
  for await (const l of lines) {
    const word = l.trim();
    const done = then(() => act(word));
    if (word === 'quit') { await done; break; }
  }
  ended = true;
  clearInterval(timer);
  await chain;
  lines.close();
  return 0;
}
