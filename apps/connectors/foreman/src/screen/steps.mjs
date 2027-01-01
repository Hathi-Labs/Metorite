// @ts-check
/**
 * The set-up list of the screen (FORGE-8g, task 7149): what a new machine still needs before an agent can start on it.
 *
 * The screen only READS. Each step names one command that a person types in their own terminal. A step with `ask` has a
 * button in the Foreman app. That button only asks: the app shows its own system dialog, and a person decides there.
 * This file uses no network and no file.
 */

/** How a person runs a line here. @param {string} platform */
const typeIt = (platform) => (platform === 'win32' ? 'open PowerShell from the Start menu, paste this line and press Enter.' : platform === 'darwin' ? 'open the Terminal app, paste this line and press Enter.' : 'open a terminal, paste this line and press Enter.');

/**
 * `refused`: Metorite does not take the sign-in of this machine. Only `revoked` needs a new code at once. `command`: what a person types for `foreman` here.
 * @typedef {{id:string,title:string,done:boolean,note?:string,command?:string,ask?:{name:string,text:string,note:string},link?:{text:string,url:string}}} Step
 * @param {{claude:{found:boolean,signedIn:string},connected:boolean,refused?:'revoked'|'later'|null,runner:boolean,folder:boolean,on:boolean,watching:boolean,agentsUrl:string,command?:string,platform?:string}} f
 * @returns {Step[]}
 */
export function setupSteps(f) {
  /** @type {(id:string,title:string,done:boolean,left:Omit<Step,'id'|'title'|'done'>)=>Step} */
  const step = (id, title, done, left) => (done ? { id, title, done } : { id, title, done, ...left });
  const me = f.command || 'foreman';
  const type = typeIt(f.platform || process.platform);
  const Type = type[0].toUpperCase() + type.slice(1);
  const ask = { name: 'connect', text: 'Connect this PC', note: 'Foreman opens Metorite, and you copy a setup code there. Foreman asks you before it saves the connection.' };
  const link = { text: 'Open AI agents in Metorite', url: f.agentsUrl };
  return [
    step('claude', 'Claude Code is on this machine and signed in', f.claude.found && f.claude.signedIn !== 'no', f.claude.found
      ? { note: `${Type} Then sign in.`, command: 'claude' }
      : { note: `Foreman did not find Claude Code. Install it, and sign in. If you have it already, ${type} Then run this in the same window: ${me} open`, command: `${me} screen --stop` }),
    step('metorite', 'This machine is connected to Metorite', f.connected && !f.refused, f.connected && f.refused !== 'revoked'
      ? { note: 'Metorite did not accept this machine at the last check, so no agent can start. Foreman tries again by itself. If this stays for an hour, look at this machine in Metorite, under Connected computers.', link }
      : f.connected ? { note: `A person revoked this machine in Metorite, so no agent can start. In Metorite, set up the machine again to get a new code. Then ${type} Paste the code when it asks.`, command: `${me} connect --code`, link, ask }
      : { note: `In Metorite, open Integrations, then AI agents, and press "Set up a machine" to get a setup code. Then ${type} Paste the code when it asks.`, command: `${me} connect --code`, link, ask }),
    step('folder', 'Agents have a folder to work in', f.folder, f.runner
      ? {
        note: `Put your folder, the project id and a short name in this line. The project id is the long id with 4 dashes in the address of the project in Metorite. Add --commands at the end if agents may run commands there, such as tests. Then ${type}`,
        command: `${me} allow "<folder>" --project <project id> --label "<short name>"`,
        ask: { name: 'folder', text: 'Choose a folder', note: 'Agents work only in the folders that you choose. Foreman asks you before it changes anything.' },
      }
      : { note: `Put the folder of your project in this line. Add --commands at the end if agents may run commands there, such as tests. Then ${type}`, command: `${me} allow "<folder>"` }),
    step('watch', 'New agents can start here', f.on && f.watching && !f.refused, !f.on
      ? { note: `New agents are turned off on this machine. To allow them, ${type}`, command: `${me} watch --on`, ask: { name: 'resume', text: 'Take new agents', note: 'New agents are turned off on this PC.' } }
      : f.runner
        ? { note: `${Type} You do this one time. Foreman then starts by itself each time that you sign in.`, command: `${me} service install`, ask: { name: 'service', text: 'Start Foreman at sign-in', note: 'You do this one time. Foreman then starts by itself each time that you sign in.' } }
        : { note: `${Type} Leave that window open. If you close it or restart the machine, do this again.`, command: `${me} watch` }),
  ];
}
