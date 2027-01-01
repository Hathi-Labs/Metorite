#!/usr/bin/env node
// @ts-check
/**
 * Metorite Foreman: start, read, message, wait for and stop coding agents.
 * Run `foreman help` for the commands. Every command takes --json.
 */
import './src/selfupdate/first.mjs'; // first: it can bring the version before back when a module below fails (§22.5 U21)
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { connectCommand, whoIs } from './src/connect.mjs';
import { liveText } from './src/clis.mjs';
import { updateCli, updateText } from './src/cliupdate.mjs';
import { ORDER_ENV, saveOutcome } from './src/cliorder.mjs';
import { ATTEMPT_ENV, saveResult } from './src/dailyupdate.mjs';
import { loadToken, redact } from './src/connection.mjs';
import { bindFolder, checkBinding, folderToShow, freeLabel, oneProject, projectName } from './src/bindings.mjs';
import { createReader } from './src/metorite.mjs';
import { agentsReport, listJobs, readJob, startJob, stopAll, stopJob, tellJob, waitJobs } from './src/jobs.mjs';
import { inAgent } from './src/safety.mjs';
import { serverCommand } from './src/server.mjs';
import { noteService, serviceCommand } from './src/service.mjs';
import { uninstallCommand } from './src/setup.mjs';
import { allowFolder, allowedAround, allowedFolders, bindings, commandFolders, commandsAllowed, disallowFolder, installedBase, settings, setSetting } from './src/store.mjs';
import { log, watchCommand } from './src/watch.mjs';
import { addAddon, addonList, removeAddon } from './src/screen/addons.mjs';
import { appStatus, hasScreen, installApp, openScreen, runScreen, stopScreen, uninstallApp } from './src/screen/desktop.mjs';
import { updateCommand } from './src/screen/update.mjs';
import { offerApp } from './src/screen/offer.mjs';

const HELP = `foreman agents                          Show each known coding agent and what it can do.
foreman agents update claude            Update a native Claude Code with its own updater, check it, and go back when a check fails.
foreman allow <folder> [--commands] | --list
                                        Allow agents to work in a folder, or list the folders. --commands lets them run commands too.
foreman allow <folder> --project <id> --label <name> [--files-only]
                                        Bind the folder to one project of Metorite, with a short name that Metorite shows. The project
                                        "saved" is the one of the setup code, and then the label is free. --files-only takes the right to run commands away.
foreman disallow <folder>               Remove a folder and its project from the list. A folder above it can still let agents in, and Foreman then says so.
foreman start --agent <id> --folder <path> [--name n] [--model m] [--task n] (--job "text" | text on stdin)
foreman jobs [--all]                    List running jobs, or all jobs.
foreman read <id> [--tail N]            Show the last lines and the result of a job.
foreman wait <id...> [--timeout s]      Wait until each job ends.
foreman tell <id> <text>                Send a follow-up turn into the same conversation.
foreman stop <id> [--force] | --all     End a job and all its processes. --force frees the slot of a job that does not answer.
foreman config [key value]              Show or set maxRunning, maxLogBytes, maxLineBytes, agentsFolder, remoteControl (on or off), dailyCliUpdate (on or off), cliUpdates (on or off), autoUpdate (on or off), workLog (on or off).
                                        With dailyCliUpdate on, foreman watch updates a native Claude Code once a day.
                                        With cliUpdates on, an admin can ask for that update in Metorite.
                                        With autoUpdate on, the service looks for a signed update of Foreman itself.
                                        With workLog on, Metorite can get what an agent says and its steps, when your company turned that on.
foreman connect | disconnect            Sign this machine in to Metorite at a hidden prompt, or sign it out.
foreman connect --code                  Save both tokens of the setup code from Metorite, at one hidden prompt.
foreman connect --clipboard             The Foreman app runs this after a person said yes. It takes the setup code from the clipboard.
foreman connect --runner                Save the runner token of this machine at a hidden prompt. foreman watch then uses the sync.
foreman watch [--once] [--agent <id>] [--folder <path>]
                                        Start an agent here when you press "Ask an agent" in Metorite. With a runner token, also stop one from there.
foreman watch --status | --off | --on   Show the watcher, or stop or allow new agents here.
foreman service install | uninstall | status
                                        Start foreman watch when you sign in, and again after a crash. With no window.
foreman server add <user@host> [--name n] [--user u] [--repo <address> | --folder <path>]
                                        Set up Foreman on a server with no screen, over ssh. It shows each change and asks first. Run it again to go on.
                                        A public repository has an https address. A private one has git@host:path, and it gets a deploy key of its own.
foreman server allow <name> <folder>    Let agents work in one more folder of a server, or change their right to run commands there.
foreman server set <name> <key> <value> Change one setting of "foreman config" on a server.
foreman server list | status <name>     List the servers that this PC knows, or look at one of them.
foreman open                            Show the Foreman screen in your browser. On a PC with a screen, plain "foreman" does the same.
foreman help | --help | -h              Show this help.
foreman screen [--stop]                 Run the server of the screen with no window, or stop it.
foreman app install | uninstall | status
                                        Set up (or remove) the Start menu or desktop entry and the start at sign-in.
foreman follow                          The Foreman app runs this. It tells the tray icon what happens here.
foreman addon add <folder> | remove <id> | list
                                        Load a tab and its routes into the screen.
foreman update [--from <folder|.tgz>]   Install a new Foreman over this one.
foreman uninstall                       Remove the service, the desktop entries, both tokens and the program. Copies of projects stay.
Add --json to any command for machine output.`;

/** One plain sentence for any error. A file error names the file. */
function sentence(e) {
  if (e && typeof e.code === 'string' && /^E[A-Z]+$/.test(e.code)) {
    return e.path ? `Foreman could not use the file "${e.path}". Check that file, or remove it, then run the command again.` : 'Foreman could not use a file. Check the Foreman home folder, then run the command again.';
  }
  return redact(String(e && e.message ? e.message : e).split('\n')[0]);
}

/** @param {string[]} argv */
export async function main(argv) {
  const { values, positionals } = parseArgs({
    args: argv, allowPositionals: true, strict: false,
    options: {
      json: { type: 'boolean' }, force: { type: 'boolean' }, all: { type: 'boolean' }, list: { type: 'boolean' }, agent: { type: 'string' }, folder: { type: 'string' },
      name: { type: 'string' }, model: { type: 'string' }, task: { type: 'string' }, job: { type: 'string' }, tail: { type: 'string' }, timeout: { type: 'string' },
      help: { type: 'boolean' }, h: { type: 'boolean', short: 'h' }, app: { type: 'boolean' }, once: { type: 'boolean' }, status: { type: 'boolean' }, off: { type: 'boolean' }, on: { type: 'boolean' }, commands: { type: 'boolean' }, 'files-only': { type: 'boolean' }, plan: { type: 'boolean' }, exact: { type: 'boolean' }, project: { type: 'string' }, label: { type: 'string' }, runner: { type: 'boolean' }, code: { type: 'boolean' }, from: { type: 'string' }, now: { type: 'boolean' }, stop: { type: 'boolean' }, user: { type: 'string' }, repo: { type: 'string' },
    },
  });
  const [cmd, ...rest] = positionals;
  const out = (data, text) => console.log(values.json ? JSON.stringify(data) : text);
  const line = (j) => `${j.id}  ${String(j.status).padEnd(8)} ${j.agent}${j.name ? ` "${j.name}"` : ''}${j.task ? ` task ${j.task}` : ''}  ${j.folder}`;

  // `--help` and `-h` print the help, also on a PC with a screen (FORGE-W12). Nothing else runs.
  if (values.help === true || values.h === true) { console.log(HELP); return 0; }

  switch (cmd) {
    case undefined: if (hasScreen()) { await offerApp({ json: values.json === true }); const r = await openScreen(); out(r, `The screen is at ${r.url}`); return 0; } console.log(HELP); return 0;
    case 'help': console.log(HELP); return 0;
    case 'open': { await offerApp({ json: values.json === true }); const r = await openScreen({ app: values.app === true }); out(r, `The screen is at ${r.url}`); return 0; }
    case 'screen': {
      if (values.stop) { const s = await stopScreen(); if (s === null) throw new Error('The Foreman screen gives no answer, so Foreman could not stop it. Wait a moment, then run the command again.'); out({ stopped: s }, s ? 'The screen is stopped.' : 'No screen runs.'); return 0; }
      return runScreen({ log: (t) => { if (!values.json) console.log(t); } });
    }
    case 'follow': if (rest.length || process.stdin.isTTY) throw new Error('The Foreman app runs this command. To open the screen, run: foreman open'); return (await import('./src/screen/follow.mjs')).follow();
    case 'app': {
      const sub = rest[0];
      if (sub === 'install') { const r = installApp(); out(r, `Set up: ${r.files.join('\n')}\nForeman now starts at sign-in, and a Start menu or desktop entry opens the screen.`); return 0; }
      if (sub === 'uninstall') { const r = uninstallApp(); out(r, r.removed.length ? `Removed:\n${r.removed.join('\n')}` : 'Nothing was set up.'); return 0; }
      if (sub === 'status') { const r = appStatus(); out(r, r.installed ? `Set up:\n${r.files.join('\n')}` : 'Not set up. Run: foreman app install'); return 0; }
      throw new Error('Run: foreman app install, uninstall or status');
    }
    case 'addon': {
      const [sub, arg] = rest;
      if (sub === 'add' && inAgent()) throw new Error('A person must add an add-on, because its code runs in the Foreman screen. Run this command yourself, in your own terminal.');
      if (sub === 'add' && arg) { const id = await addAddon(arg); out({ id }, `Added the add-on "${id}". It shows in the screen at the next start. Run: foreman screen --stop, then foreman open`); return 0; }
      if (sub === 'remove' && arg) { const had = removeAddon(arg); out({ removed: had }, had ? `Removed the add-on "${arg}".` : `No add-on "${arg}".`); return 0; }
      if (sub === 'list') { const l = addonList(); out({ addons: l }, l.length ? l.map((a) => `${a.id}  ${a.folder}`).join('\n') : 'No add-on.'); return 0; }
      throw new Error('Run: foreman addon add <folder>, remove <id> or list');
    }
    case 'update': return values.now === true ? (await import('./src/selfupdate/window.mjs')).updateNow(out, { base: installedBase() }) : updateCommand(values, out);
    case 'agents': {
      if (rest[0] === 'update') {
        if (rest.length > 2) throw new Error('Give one agent. Run: foreman agents update claude');
        const attempt = process.env[ATTEMPT_ENV];
        const order = process.env[ORDER_ENV];
        delete process.env[ATTEMPT_ENV];
        delete process.env[ORDER_ENV];
        /** The daily check or an order of Metorite started this command, and it wants the result, also of a refusal. */
        const told = (r) => {
          if (attempt) { try { log(saveResult(attempt, r)); } catch { /* disk */ } }
          if (order) { try { saveOutcome(order, r); } catch { /* disk: the sync reads `lost` */ } }
        };
        const u = await updateCli(rest[1], { say: (t) => { if (!values.json) console.log(t); } }).catch((e) => { told(e); throw e; });
        told(u);
        out(u, updateText(u, liveText));
        return u.result === 'failed' ? 1 : 0;
      }
      const r = agentsReport();
      out(r, r.agents.map((a) => `${a.id.padEnd(12)} ${a.found ? 'found' : 'not found'}${a.version ? `  ${a.version}` : ''}  signed in: ${a.signedIn}  start: ${a.can.start ? 'yes' : 'no'} message: ${a.can.message ? 'yes' : 'no'}  proof: start ${a.proof.start}, resume ${a.proof.resume}, read ${a.proof.parse}${a.path ? `\n             ${a.path}` : ''}${a.found ? `\n             install: ${a.install}, program date: ${a.date || 'unknown'}${a.live ? `, running: ${liveText(a.live)}` : ''}` : ''}`).concat(r.problems.map((p) => `PROBLEM: ${p}`)).join('\n'));
      return 0;
    }
    case 'allow': case 'disallow': {
      const bind = cmd === 'allow' && (values.project !== undefined || values.label !== undefined);
      if (bind && inAgent()) throw new Error('A person must bind a folder to a project. Run this command yourself, in your own terminal.');
      if (bind && !rest[0]) throw new Error('Give the folder, the project and the label. Run: foreman allow <folder> --project <id> --label <name>');
      if (cmd === 'allow' && !bind && (values.list || !rest[0])) { const l = allowedFolders(); const c = commandFolders(); const b = bindings().filter((x) => l.includes(x.folder)); out({ allowed: l, commands: l.filter((f) => c.includes(f)), ...(b.length ? { bindings: b } : {}) }, l.length ? l.map((f) => `${f}${c.includes(f) ? '  (files and commands)' : '  (files only)'}${b.filter((x) => x.folder === f).map((x) => `  "${x.label}", project ${x.projectId}`).join('')}`).join('\n') : 'No folder is allowed. Run: foreman allow <folder>'); return 0; }
      if (!rest[0]) throw new Error('Give the folder after the command.');
      // A word that this call would not use must not read as if it did something.
      if (!bind && (values['files-only'] || (cmd === 'allow' && (values.plan || values.exact)))) throw new Error('Use --files-only, --plan and --exact only with --project. Foreman changed nothing.');
      if (cmd === 'allow') {
        const commands = values.commands === true;
        if (commands && inAgent()) throw new Error('A person must allow commands. Run this command yourself, in your own terminal.');
        if (bind) {
          const filesOnly = values['files-only'] === true;
          if (commands && filesOnly) throw new Error('Give --commands or --files-only, and not both.');
          // Each check comes before the network. With the saved project, the folder keeps its label, or gets a free one.
          const saved = values.project === 'saved';
          const want = checkBinding(rest[0], { project: saved ? oneProject(rest[0]) : values.project, label: values.label ?? (saved ? freeLabel(rest[0]) : undefined) });
          const reader = createReader(loadToken());
          if (values.plan) {
            const folder = folderToShow(rest[0]);
            const name = await projectName(reader, want.projectId);
            out({ folder, label: want.label, project: { id: want.projectId, name }, commands: commandsAllowed(folder), inside: allowedAround(folder).inside }, `Foreman would allow ${folder} for the project "${name}". Nothing changed.`);
            return 0;
          }
          const { organizationId } = await whoIs(reader);
          if (!organizationId) throw new Error('Metorite did not say which organization this machine is in, so Foreman saved nothing. Run the command again.');
          const b = bindFolder(rest[0], { ...want, organizationId, commands: commands ? true : filesOnly ? false : undefined, exact: values.exact === true });
          out({ allowed: b.folder, commands: b.commands, label: b.label, project: b.projectId }, `Allowed: ${b.folder}\nIts name in Metorite is "${b.label}", for project ${b.projectId}. Foreman did not check that you can open that project.\n${b.commands ? 'Agents may edit files and run commands there.' : 'Agents may edit files there, and they may not run commands.'}`);
          return 0;
        }
        const f = allowFolder(rest[0], { commands });
        out({ allowed: f, commands }, `Allowed: ${f}\n${commands
          ? `Agents may edit files and run commands there, and the agent program checks each command. For files only, run: foreman allow "${f}"`
          : `Agents may edit files there, and they may not run commands. To let them, run: foreman allow "${f}" --commands`}`);
      }
      else {
        const still = (r) => (r.above ? `\nAgents can still work there, because "${r.above.folder}" is in the list${r.above.commands ? ', and they may run commands' : ''}.` : '')
          + r.inside.map((x) => `\nAgents can still work in "${x.folder}"${x.commands ? ', and they may run commands there' : ''}.`).join('');
        if (values.plan) {
          const folder = folderToShow(rest[0]); const listed = allowedFolders().includes(folder); const around = allowedAround(folder);
          out({ folder, listed, ...around }, `${listed ? 'Foreman would remove' : 'That folder is not in the list'}: ${folder}. Nothing changed.${still(around)}`);
          return 0;
        }
        const r = disallowFolder(rest[0], { exact: values.exact === true });
        out(r, `${r.removed ? 'Removed' : 'That folder was not in the list'}: ${r.folder}${still(r)}`);
      }
      return 0;
    }
    case 'start': {
      if (!values.agent || !values.folder) throw new Error('Give --agent <id> and --folder <path>. Run: foreman agents');
      let text = values.job;
      if (text === undefined && !process.stdin.isTTY) text = fs.readFileSync(0, 'utf8');
      const j = startJob({ agent: values.agent, folder: values.folder, job: text || '', name: values.name, model: values.model, task: values.task });
      out(j, `Started job ${j.id}. Run: foreman wait ${j.id}`);
      return 0;
    }
    case 'jobs': { const l = listJobs({ all: values.all }); out({ jobs: l }, l.length ? l.map(line).join('\n') : 'No jobs.'); return 0; }
    case 'read': {
      if (!rest[0]) throw new Error('Give the job id. Run: foreman jobs --all');
      const r = readJob(rest[0], values.tail ? Number(values.tail) : 40);
      out(r, [...r.lines, '', line(r.job), ...(r.result ? [`result: ${r.result.status}${r.result.error ? ` - ${r.result.error}` : ''}${r.result.question ? ` - question: ${r.result.question}` : ''}`] : [])].join('\n'));
      return 0;
    }
    case 'wait': {
      if (!rest.length) throw new Error('Give one or more job ids. Run: foreman jobs');
      const r = await waitJobs(rest, values.timeout ? Number(values.timeout) : 600);
      out(r, r.jobs.map(line).join('\n') + (r.timedOut ? '\nThe wait timed out. The jobs keep running.' : ''));
      return r.timedOut ? 2 : r.jobs.every((j) => j.status === 'done') ? 0 : 1;
    }
    case 'tell': {
      if (rest.length < 2) throw new Error('Give the job id and the text. Run: foreman tell <id> "text"');
      const j = tellJob(rest[0], rest.slice(1).join(' '));
      out(j, `Sent turn ${j.turn} to job ${j.id}. Run: foreman wait ${j.id}${j.note ? `\n${j.note}` : ''}`);
      return 0;
    }
    case 'stop': {
      if (values.all) { const l = await stopAll(); out({ stopped: l }, l.length ? l.map(line).join('\n') : 'No job is running.'); return 0; }
      if (!rest[0]) throw new Error('Give the job id, or use --all.');
      const j = await stopJob(rest[0], { force: values.force });
      out(j, line(j) + (j.note ? `\n${j.note}` : ''));
      return 0;
    }
    case 'config': {
      if (rest[0] === 'dailyCliUpdate' && rest[1] === 'on' && inAgent()) throw new Error('A person must turn on the daily check. Run this command yourself, in your own terminal.');
      if (rest[0] === 'cliUpdates' && rest[1] === 'on' && inAgent()) throw new Error('A person must let Metorite update a CLI here. Run this command yourself, in your own terminal.');
      if (rest[0] === 'autoUpdate' && rest[1] === 'on' && inAgent()) throw new Error('A person must turn on the updates of Foreman. Run this command yourself, in your own terminal.');
      if (rest[0] === 'workLog' && rest[1] === 'on' && inAgent()) throw new Error('A person must turn on the work log. Run this command yourself, in your own terminal.');
      if (rest[0] === 'remoteControl' && rest[1] === 'on' && inAgent()) throw new Error('A person must let sessions open from other devices. Run this command yourself, in your own terminal.');
      if (rest.length >= 2) setSetting(rest[0], rest[1]);
      const s = settings();
      out(s, Object.entries(s).map(([k, v]) => `${k} ${v}`).join('\n'));
      return 0;
    }
    case 'connect': case 'disconnect': return connectCommand(cmd, argv, out);
    case 'service': return serviceCommand(rest, out);
    case 'server': return serverCommand(rest, values, out);
    case 'uninstall': if (rest.length || argv.some((a) => a !== 'uninstall' && a !== '--json')) throw new Error('Give nothing but --json with "foreman uninstall". Foreman removed nothing.'); return uninstallCommand(out);
    case 'watch': noteService(); return watchCommand(values, rest, out);
    default: throw new Error(`There is no command "${cmd}". Run: foreman help`);
  }
}

const isMain = () => { try { return fs.realpathSync(process.argv[1]) === fs.realpathSync(fileURLToPath(import.meta.url)); } catch { return false; } };
if (isMain()) {
  main(process.argv.slice(2)).then((c) => { process.exitCode = c; }, (e) => {
    const msg = sentence(e);
    if (process.argv.includes('--json')) console.log(JSON.stringify({ error: msg })); else console.error(msg);
    process.exitCode = 1;
  });
}
