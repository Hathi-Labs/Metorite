// @ts-check
/**
 * What the window says of an update, and the press of "Update now" (APP-4d, metorite_forge.md §22.5, U26).
 *
 * The window only reads. A press saves its time in a file of its own, and the watcher of the service does the rest: a
 * look with no wait, and one try of the swap with no wait. Each check stays, and no agent is stopped. With no key in this
 * program, the window says nothing of an update, and a press is refused.
 */
import fs from 'node:fs';
import { FOREMAN_VERSION, loopRuns } from '../forge.mjs';
import { serviceStatus } from '../service.mjs';
import { inAgent } from '../safety.mjs';
import { relTime } from '../screen/words.mjs';
import { settings, writeFileAtomic } from '../store.mjs';
import { compareVersions } from './check.mjs';
import { pinnedKeys } from './get.mjs';
import { versionIn } from './guard.mjs';
import { DAY_MS, places, readPress, readState } from './state.mjs';

const MIN = 60000;
/** A press that no watcher took for this time gives the button again. */
const PRESS_MS = 10 * MIN;
/** The longest look: two small files, the engine and the app. */
const LOOK_MS = 30 * MIN;
/** The window says that this Foreman is old, when the newest checked date is older (§22.2). */
const OLD_DAYS = 60;
/**
 * `text` is the line. `holds`: new agents wait now. `ask`: the button "Update now". `run`: a command for a terminal, or
 * `install` for the install command of Metorite.
 * @typedef {{text:string,holds:boolean,ask:boolean,run:string|null}} View
 */

/**
 * The line of the window, or null when nothing here updates itself. `working` is the number of agents that work now.
 * @param {{base:string|null,keys?:readonly string[],current?:string,now?:number,working?:number}} o `base` has no default: null is a program that the install command did not make
 * @returns {View|null}
 */
export function updateView({ base, keys, current = FOREMAN_VERSION, now = Date.now(), working = 0 }) {
  if (base === null || !pinnedKeys(keys)) return null;
  const view = (/** @type {string} */ text, /** @type {Partial<View>} */ o = {}) => ({ text, holds: false, ask: false, run: null, ...o });
  const s = readState(base);
  if (!s) return view('Foreman cannot read the file of its updates, so it takes none.', { run: 'install' });
  const t = s.trial;
  if (s.phase === 'trial') {
    return t?.outcome === 'back' ? view(`Foreman could not prove version ${t.version} here, so it goes back to version ${t.from}. New agents wait until then.`, { holds: true })
      : view(`Foreman checks its new version ${t?.version ?? ''} now. New agents wait some minutes.`, { holds: true });
  }
  if (t?.outcome === 'stays' && t.version === current) return view('The last update did not finish.', { run: 'install' });
  if (!settings().autoUpdate) return view('Updates are off.', { run: 'config autoUpdate on' });

  const press = readPress(base);
  const waits = press !== null && press !== s.pressed && Math.abs(now - press) < PRESS_MS;
  const [version, last] = [s.phase === 'ready' ? versionIn(places(base).next) : null, s.last ?? null];
  /** An update that waits for agents goes in later, also after a press. */
  const quiet = working ? `It goes in when no agent works. ${working === 1 ? '1 agent works' : `${working} agents work`} now.` : 'It goes in when no agent works.';
  if (waits) return view(`You asked for an update. Foreman looks for one in a minute.${working ? ' It stops no agent.' : ''}`);
  if (press !== null && press === s.pressed && last === null && s.lastLook !== null && Math.abs(now - s.lastLook) < LOOK_MS) return view('Foreman looks for a new version now.');
  if (version) {
    const next = s.swaps?.version === version && s.swaps.next > now && s.swaps.next - now <= DAY_MS && press === (s.pressUsed ?? null) ? ` The last try did not work, so Foreman tries again in ${span(s.swaps.next - now)}.` : '';
    // The press already skips the wait, so a second one says nothing new.
    return view(`Version ${version} is here. ${quiet}${next}`, { ask: press === null || press === s.pressUsed });
  }
  // A person can install the version of the last look by hand, or a later one. That look then says nothing about this program.
  const above = Boolean(last?.version) && compareVersions(last.version, current) > 0;
  const gave = t?.outcome === 'back' && t.version !== current && compareVersions(t.version, current) > 0;
  /** A press never takes a refused version, so the line of one has no button. */
  const never = gave && s.refused.includes(t.version);
  const ask = true;
  switch (last?.version && !above ? null : last?.why) {
    case 'refused_version': return view(`Version ${last.version} could not prove itself on this PC, so Foreman does not take it again. A later version comes by itself.`);
    case 'replay': case 'downgrade': return view('Metorite offers an older version than one that this PC knows, so Foreman does not take it.', { ask });
    case 'old_node': return view(`Version ${last.version} needs a newer Node than ${process.versions.node}. Install Node again, then press the button.`, { ask });
    case 'other_app': return view(`Version ${last.version} has no app for this PC.`, { ask });
    case 'failed': return view(`The last look for a new version did not work.${s.nextTry !== null && s.nextTry > now ? ` Foreman looks again in ${span(s.nextTry - now)}.` : ''}`, { ask });
  }
  const said = last?.why === 'same' && last.version === current ? `This is the newest version. Foreman looked ${relTime(s.lastLook, now, { ago: true }) ?? 'lately'}.` : 'Foreman looks for new versions by itself.';
  const went = !t?.why && t?.outcome === 'proven' && t.version === current ? ` It went in ${relTime(t.at, now, { ago: true }) ?? 'lately'}.` : '';
  const back = gave ? ` Foreman could not prove version ${t.version} here, so version ${current} came back. ${never ? 'It does not take that version again.' : 'It tries again later.'}` : '';
  if (s.date !== null && now - Date.parse(s.date) > OLD_DAYS * DAY_MS) return view(`This Foreman is old: the newest version that it knows is from ${relTime(s.date, now, { ago: true })}.${went}${back}`, { ask: !never });
  return view(back.trim() || `${said}${went}`, { ask: !never });
}

const span = (/** @type {number} */ ms) => (ms < 90 * MIN ? `${Math.max(1, Math.round(ms / MIN))} min` : `${Math.round(ms / (60 * MIN))} h`);

/**
 * Who works for this Foreman home: the service, a `foreman watch` of a terminal, or nobody. Only the service takes an update.
 * @param {Parameters<typeof serviceStatus>[0]} [o] @returns {'service'|'terminal'|null}
 */
export const loopOf = (o) => (!loopRuns() ? null : serviceStatus(o).running ? 'service' : 'terminal');

/**
 * `foreman update --now`: the press of a person. It asks the watcher, and it installs nothing itself.
 * @param {(data:any,text:string)=>void} out @param {{base:string|null,keys?:readonly string[],env?:NodeJS.ProcessEnv,runs?:()=>'service'|'terminal'|null}} o
 */
export function updateNow(out, { base, keys, env = process.env, runs = loopOf }) {
  if (inAgent(env)) throw new Error('A person must ask for an update. Run this command yourself, in your own terminal.');
  if (base === null || !pinnedKeys(keys)) throw new Error('This Foreman does not update itself. Run the install command of Metorite again.');
  if (!settings().autoUpdate) throw new Error('Updates are off. Run: foreman config autoUpdate on');
  const s = readState(base);
  if (!s) throw new Error('Foreman cannot read the file of its updates. Run the install command of Metorite again.');
  if (s.phase === 'trial') throw new Error('Foreman checks its new version now. Wait some minutes, then look at the window.');
  const by = runs();
  if (by === 'terminal') throw new Error('Only the Foreman service takes an update, and here "foreman watch" runs in a terminal. Close it, then run: foreman service install');
  if (!by) throw new Error('The Foreman service does not run, so nothing can update Foreman. Run: foreman service install');
  fs.mkdirSync(places(base).dir, { recursive: true, mode: 0o700 });
  writeFileAtomic(places(base).press, `${JSON.stringify({ v: 1, at: Date.now() })}\n`);
  out({ asked: true }, 'Foreman looks for a new version in a minute. A new version goes in when no agent works.');
  return 0;
}
