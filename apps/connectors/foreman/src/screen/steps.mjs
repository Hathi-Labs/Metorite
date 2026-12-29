// @ts-check
/**
 * The set-up list of the screen (FORGE-8g, task 7149): what a new machine still needs before an agent can start on it.
 *
 * The screen only READS. Each step names one command that a person types in their own terminal. No button here
 * connects, allows a folder or gives the right to run commands: a program that can reach the screen could press it.
 * This file uses no network and no file.
 */

/**
 * @typedef {{id:string,title:string,done:boolean,note?:string,command?:string,link?:{text:string,url:string}}} Step
 * @param {{claude:{found:boolean,signedIn:string},connected:boolean,runner:boolean,folder:boolean,on:boolean,watching:boolean,agentsUrl:string}} f
 * @returns {Step[]}
 */
export function setupSteps(f) {
  /** @type {(id:string,title:string,done:boolean,left:Omit<Step,'id'|'title'|'done'>)=>Step} */
  const step = (id, title, done, left) => (done ? { id, title, done } : { id, title, done, ...left });
  return [
    step('claude', 'Claude Code is on this machine and signed in', f.claude.found && f.claude.signedIn !== 'no', f.claude.found
      ? { note: 'Run this command, and sign in.', command: 'claude' }
      : { note: 'Install Claude Code, open a new terminal, and sign in.' }),
    step('metorite', 'This machine is connected to Metorite', f.connected, {
      note: 'In Metorite, open Integrations, then AI agents, and set up this machine. You get one command to run and one code to paste.',
      link: { text: 'Open AI agents in Metorite', url: f.agentsUrl },
    }),
    step('folder', 'Agents have a folder to work in', f.folder, f.runner
      ? {
        note: 'Put your folder, the project id and a short name in this command. The project id is the long id with 4 dashes in the address of the project in Metorite. Add --commands at the end if agents may run commands there, such as tests.',
        command: 'foreman allow "<folder>" --project <project id> --label "<short name>"',
      }
      : { note: 'Put the folder of your project in this command. Add --commands at the end if agents may run commands there, such as tests.', command: 'foreman allow "<folder>"' }),
    step('watch', 'New agents can start here', f.on && f.watching, !f.on
      ? { note: 'New agents are turned off on this machine. To allow them, run this command.', command: 'foreman watch --on' }
      : f.runner
        ? { note: 'Run this command one time. It then starts by itself each time that you sign in.', command: 'foreman service install' }
        : { note: 'Run this command, and keep its window open.', command: 'foreman watch' }),
  ];
}
