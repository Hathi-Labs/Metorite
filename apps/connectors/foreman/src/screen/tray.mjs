// @ts-check
/**
 * What the tray icon of the Foreman app says (FORGE-APP, task 7337). It turns the state of the screen into one of four
 * icons and one line. This file is pure: it uses no file and no network.
 */

/** The four icons. The app has one picture for each. */
export const TRAYS = ['ready', 'ask', 'problem', 'paused'];

/**
 * A problem goes first, then a question, then a pause: the icon shows the one thing that a person can do now.
 * @param {any} s The object of `screenState`, with `machines`.
 * @returns {{tray:string,line:string,paused:boolean,running:number}}
 */
export function trayOf(s) {
  const paused = !s.watcher.on;
  const running = Number(s.running) || 0;
  const say = (tray, line) => ({ tray, line, paused, running });
  const view = s.machines && ['ok', 'old'].includes(s.machines.status) ? s.machines.view : null; // a question in an old list still waits
  const here = view && view.groups.find((g) => g.here);
  const n = here ? here.sessions.filter((x) => x.state !== 'Done').length + here.hidden : running; // the count of the page
  const works = n === 0 ? 'No agent works here now' : n === 1 ? '1 agent is on this PC' : `${n} agents are on this PC`;
  if (s.metorite.connected && s.watcher.refused) return say('problem', 'Metorite does not accept this PC now');
  const open = s.setup.find((x) => !x.done);
  if (open && open.id !== 'watch') return say('ask', `Finish the set-up: ${open.title}`);
  if (open && !paused) return say('problem', 'Foreman does not look for new work now');
  if (view && view.top.asks > 0) return say('ask', view.top.asksText);
  if (paused) return say('paused', `Paused. ${works}`);
  return say('ready', works);
}
