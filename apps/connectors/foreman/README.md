# Metorite Foreman

<!-- ste-tier: strict -->

The Foreman is a small program for one PC. It lets a coding session start other coding agents.
The agents can be of any kind. You can then list them, read them, message them, wait for them and stop them.

FORGE-1 (task 5930, epic 5929) built the local jobs. FORGE-W2 (task 5945) built `foreman connect` and `foreman watch`, which start a job when you press **Ask an agent** in Metorite.

## What you need

- Node 20 or newer, Claude Code and Git.
- No other dependency.

## Install it

In Metorite, open **Integrations**, then **AI agents**, and press **Set up a machine**. It gives you the command and the setup code.

Run the command in your own terminal, as an ordinary user.

- Linux and macOS: `bash <(curl --proto '=https' -fsSL https://app.metorite.com/foreman/install.sh)`
- Windows, in PowerShell: `irm https://app.metorite.com/foreman/install.ps1 | iex`

1. The command downloads Foreman and checks it. A file that is not complete installs nothing.
2. It asks for the setup code from Metorite at a hidden prompt. The code holds both tokens and your project. Two separate tokens work too: paste the token of the agents, then the runner token.
3. It asks for the folder where agents may work, and if they may run commands there. Press Enter for no. Without a folder, the command prints the line that allows one later.
4. It starts `foreman watch`, now and at each sign-in.
5. On Linux, it offers to keep the agents after you log out.
6. On a PC with a display, it offers to add **Metorite Foreman** to the Start menu and the desktop. Press Enter for yes. It keeps a no, so it asks one time. To add it later, run `foreman app install`. That command also starts the page at each sign-in. On a server it does not ask.

To see your agents and machines, open **Metorite Foreman** from the Start menu or your applications, or run `foreman open`.

On a server that has root only, the command installs nothing. It prints the steps that make an ordinary user.

- To update Foreman, run the same command again. Press Enter to keep your sign-in.
- The service can also look for a signed update of Foreman. This version pins no key, so it makes no such request and changes nothing. With a key, Foreman waits until no agent works. Then the new version takes the place of the old one, and it must reach Metorite in some minutes. When it does not, the old version comes back by itself. No agent starts in that time. The page then says what happens, under Settings, and it has a button to look for a new version at once. To keep updates off, run `foreman config autoUpdate off`.
- To remove it, run `foreman uninstall`. It removes the service, the desktop entries, both tokens and the program. Your copies of projects, your settings and the records of jobs stay.
- If you installed with another `FOREMAN_HOME`, set it again before `foreman uninstall`. Foreman refuses when the service uses another home, and it names that home.
- `foreman uninstall` refuses while an agent works. Run `foreman stop --all` first. That command also closes the sessions that are still open.
- The program is in `~/.local/share/metorite-foreman/app`. On Windows it is in `%LOCALAPPDATA%\MetoriteForeman\app`. No agent may work there, or in the folder that holds it.
- When your terminal does not find `foreman`, use the full path that the installer prints.
- We tested the Windows and macOS parts with a pretend system only.

### Set up a server from your PC

`foreman server add <user@host>` sets up Foreman on a server with no screen. Run it in your own terminal on your PC. It uses the `ssh` program and the keys of that PC.

- The server needs Ubuntu 22.04, Ubuntu 24.04 or Debian 12, with systemd. Sign in as root, or as a user that can use `sudo`.
- For a port or a key file, make a host name in your ssh configuration. Then give that name as the target.

```
foreman server add root@203.0.113.7 --repo https://example.com/team/app.git
```

1. Foreman looks at the server. Then it shows each change and each download address, and asks you one time. A no changes nothing.
2. It asks if you may open the Claude sessions of that server from your other devices. Press Enter for no.
3. It makes the Linux user `agents`, with a closed home folder and no `sudo`. It installs Git, Node and Claude Code, and it clones the repository.
4. Claude Code opens on the server. Sign in, answer the question about trust, and type `/exit`.
5. The installer asks for the setup code at a hidden prompt of the server. Paste it there. At the question about a folder, press Enter. At its end, the installer says that one step is left. Foreman does that step next.
6. Foreman asks if agents may run commands in the folder. Press Enter for no.
7. It waits for a good sync with Metorite. If a step is left, it names that step.

- A public repository has an `https` address. For a private one, see below.
- After a stop or a lost connection, run the same command again. Foreman looks again and goes on. On a complete server it changes nothing.
- The setup code goes from your terminal to `ssh`. No program of Foreman on the PC reads it.
- For a folder that is on the server, use `--folder <path>` in place of `--repo`. The user `agents` must be able to write there.
- For a Linux user that is there already, agents get all its files. Each person who can sign in as that user can read your sign-ins. Foreman closes the home folder of that user, so a web server that reads it stops working.
- One Linux user belongs to one person in one organization. For another user, give `--user`, such as `--user agents-acme`.
- When that user is signed in to Metorite as another person or organization than your PC, Foreman shows both and asks one time. After a no, run `foreman disconnect` on the server as that user. With no program there, Foreman names the two files to delete.
- The end of each run names the email and the organization id of the server, and says if the links to its Claude sessions are on. Read that line when you have one email in two organizations.
- The PC keeps five facts of each server in `servers.json`: the name, the ssh target, the Linux user, if Foreman made that user, and if the server is complete. After a yes to another sign-in, it also keeps the email and the organization id of that sign-in. It keeps no key, no password and no code.
- With a `sudo` that needs a password, the server asks for it again at each step. A sign-in as root asks less often.
- A coding agent cannot run `foreman server add`, `allow` or `set`. An agent that may run commands on your PC can still run `ssh` itself, with your keys.
- During the sign-in and the installer, `ssh` has your whole terminal. Foreman cannot clean the text of the server at that time.
- When packages wait for an installation that is not finished, Foreman stops and names the command. It installs with `--no-remove`, so it removes no package.
- Foreman cannot use a proxy to set up a server.
- A stop at the hidden prompt can leave a folder `/tmp/metorite-foreman-*` on the server. It holds no code, and you can delete it.

#### A private repository

Give the ssh address, such as `git@example.com:team/app.git` or `ssh://git@example.com:2222/team/app.git`. The user is always `git`, and Foreman refuses an address with a password.

```
foreman server add root@203.0.113.7 --repo git@example.com:team/app.git
```

1. The server makes one deploy key for that repository. Foreman shows the public half and its fingerprint.
2. At the git host, add that key to that one repository. Give it write access. Then press Enter.
3. `ssh` on the server asks about the key of the git host, if it does not know that host. Compare the fingerprint with the one that the git host publishes. Then type `yes`.
4. Foreman clones the repository. Then it asks the git host if the key may push, and it pushes nothing. If the key may not push, Foreman gives a warning and the step to do.

- **WARNING: An agent that may run commands in the folder can read the private half of the key.** So give the key to one repository only. At the git host, protect the main branch.
- The private half stays on the server, in `~/.metorite/foreman/keys` of the Linux user. No script prints it, copies it or sends it.
- Each repository has a key of its own. A second run uses the key that is there.
- `ssh` uses this key with no settings of `~/.ssh/config`. So give the real name of the git host, and not a short name of your own.
- To end a key, delete it at the git host.

**To make a new key after one leaked,** do these steps in this order. `foreman server add` replaces no key, and the clone stays as it is.

1. At the git host, delete the old deploy key. From then on, it opens nothing.
2. Sign in to the server as the Linux user of the agents. Run these commands in the folder of the repository, such as `~/code/app`:

```
KEY=$(git config core.sshCommand | sed 's/.* -i \([^ ]*\) .*/\1/')
rm -f "$KEY" "$KEY.pub"
ssh-keygen -q -t ed25519 -N '' -C metorite-foreman -f "$KEY"
cat "$KEY.pub"
```

3. At the git host, add the line that shows as a deploy key of that one repository, with write access.
4. On the server, run `git push --dry-run origin HEAD:refs/heads/foreman-check`. It pushes nothing. With no error, the new key works.

If the set-up of the server was not complete yet, run `foreman server add` again after that.

#### One more folder, and one setting

- `foreman server allow <name> <folder>` lets agents work in one more folder of a complete server. Claude Code opens there for the question about trust. For a folder that is there already, Foreman shows the right to run commands, and Enter changes nothing.
- `foreman server set <name> <key> <value>` changes one setting of `foreman config` on the server. `remoteControl on` asks you first.

From a checkout, install it in its own place, so that no agent can change it. Run these two commands in this folder:

```
npm pack
npm install -g metorite-foreman-0.1.0.tgz
```

- State is in `~/.metorite/foreman`. Set `FOREMAN_HOME` to use another folder. Each file has mode 0600.

## Commands

Each command accepts `--json`.

| Command | What it does |
|---|---|
| `foreman agents` | Shows each known agent: found or not, path, version, signed in, what it can do, how it was installed and the date of the program. On Linux it also shows which versions of a native Claude Code still run. |
| `foreman agents update claude` | Runs the updater of a native Claude Code, then checks the new program. When a check fails, it installs the version before again. It stops no session. The updater can take 10 minutes. Exit code 0: updated, or no newer version. 1: refused or failed. |
| `foreman allow <folder>` | Allows agents to edit files in the folder and its sub-folders. |
| `foreman allow <folder> --commands` | Lets them run commands there too. Only a person can do this. |
| `foreman allow --list` | Lists the allowed folders. |
| `foreman allow <folder> --project <id> --label <name>` | Binds the folder to one project of Metorite, for the sync. Only a person can do this. |
| `foreman disallow <folder>` | Removes a folder and its project from the list. |
| `foreman start --agent <id> --folder <path> [--name n] [--model m] [--task n] --job "text"` | Starts a job and returns its id at once. The job text can come on stdin. |
| `foreman jobs [--all]` | Lists the running jobs, or all jobs. |
| `foreman read <id> [--tail N]` | Shows the last lines of the output and the result. |
| `foreman wait <id...> [--timeout s]` | Waits until each job ends. Exit code 0: all done. 1: one failed. 2: timeout. |
| `foreman tell <id> <text>` | Sends a follow-up turn into the same conversation. |
| `foreman stop <id>` or `--all` | Ends the job and all of its processes. |
| `foreman connect` | Signs this machine in to Metorite. It asks for the token at a hidden prompt. |
| `foreman connect --code` | Saves both tokens of the setup code. It asks at one hidden prompt, and it saves both or none. The installer uses it. |
| `foreman connect --clipboard` | The Foreman app runs this after a person said yes. It takes the setup code from the clipboard of Windows. |
| `foreman connect --runner` | Saves the runner token of this machine. It asks at a hidden prompt. `foreman watch` then uses the sync. |
| `foreman disconnect` | Deletes both saved tokens. |
| `foreman watch [--once] [--agent <id>] [--folder <path>]` | Starts an agent here when you press **Ask an agent** and pick this machine. |
| `foreman watch --status`, `--off` or `--on` | Shows the watcher, or stops or allows new agents here. |
| `foreman server add <user@host> [--name n] [--user u] [--repo <address> or --folder <path>]` | Sets up Foreman on a server over `ssh`, or goes on where it stopped. Exit code 0: complete. 1: a step is left. Only a person can do this. |
| `foreman server allow <name> <folder>` | Lets agents work in one more folder of a complete server, or changes their right to run commands there. Only a person can do this. |
| `foreman server set <name> <key> <value>` | Changes one setting of `foreman config` on a server. Only a person can do this. |
| `foreman server list` | Lists the servers that this PC knows, with the state of the last `server add`. It calls no server. |
| `foreman server status <name>` | Looks at one server: the state, the version, the jobs and the step that is left. It changes nothing. |
| `foreman uninstall` | Removes the service, the desktop entries, both tokens and the program. Only a person can do this. |
| `foreman service install`, `uninstall` or `status` | Starts `foreman watch` when you sign in, removes that start, or shows it. Only a person can install it. |
| `foreman config [key value]` | Shows or sets `maxRunning` (4), `maxLogBytes`, `maxLineBytes` and `agentsFolder` (beside the project). |
| `foreman config dailyCliUpdate on` or `off` | Turns the daily update of Claude Code on or off. The default is `off`. Only a person can turn it on. |
| `foreman config cliUpdates on` or `off` | Lets an admin of your organization ask for an update of Claude Code on this machine. The default is `off`. Only a person can turn it on. |
| `foreman config autoUpdate on` or `off` | Turns the look for a signed update of Foreman itself on or off. The default is `on`. Only a person can turn it on. |
| `foreman config workLog on` or `off` | Turns the work log of this machine on or off. The default is `on`. Anybody can turn it off, and only a person can turn it on. |

`signed in` is `unknown` unless the vendor documents a status command. Foreman reads only the yes or no of that command.

## Ask an agent starts an agent on this machine

### Set it up one time

1. In Metorite, open **Integrations**, then **AI agents**, and select **Connect a box**.
2. Make a token for Foreman alone, with its own short name, such as `My PC`. Keep the two choices for tasks on.
3. On this machine, run `foreman connect`. Use PowerShell or Windows Terminal on Windows.
4. Paste the token at the prompt, and press Enter. Nothing shows while you paste.
5. Run `foreman allow <folder>` for the folder where the agents may work. Add `--commands` if they may run commands.

### Use it

1. Run `foreman watch`, and keep that window open. With a runner token, you can run `foreman service install` one time instead.
2. In Metorite, open a task and press **Ask an agent**. Pick this machine, type what you want, and send it.
3. An agent starts here in less than a minute. Run `foreman jobs` to see it.

### Start the watcher at sign-in

Run `foreman service install` in your own terminal, one time. The watcher starts now, and at each sign-in. It has no window. After a crash it starts again 30 seconds later.

Before you install it, run `foreman connect` and `foreman connect --runner`. Foreman refuses the install without them, as root or an administrator, and inside a coding agent.

| System | What the install makes |
|---|---|
| Linux | The systemd user unit `metorite-foreman-watch.service` |
| macOS | The LaunchAgent `com.metorite.foreman.watch` |
| Windows | The scheduled task `Metorite Foreman watch (<your name>)`, and a hidden launcher in `%LOCALAPPDATA%\MetoriteForeman\service` |

- A stop or a restart of the service ends no job. `foreman service uninstall` ends the watcher and removes these files. Your sign-in, your jobs and your folders stay.
- **On Linux, a logout ends the watcher and its agents.** To keep them running, run `loginctl enable-linger`. On Windows and macOS, a sign-out always ends them.
- **Before `foreman disconnect`, run `foreman service uninstall`.** A disconnect leaves the service, which then starts no agent.
- Close each `foreman watch` in a terminal before the install. Foreman refuses the install while one runs the sync.
- Foreman leaves some folders out of the PATH of the service, and it names them. They are allowed folders, copies of projects, the Foreman home, and on Linux and macOS folders that each user can write. A link in such a folder stays out too, also when it leads to a safe place. So does a folder whose `claude`, `git` or `node` is a link to such a place. When only a `node` in such a place is there, Foreman refuses the install.
- The unit keeps the PATH of the terminal where you ran the install. Run the install again after you move `node`, `claude` or `git`. A new Node version of nvm moves `node`. An upgrade by Homebrew does not.
- The unit holds no token and no key. So sign in to Claude Code with its own login, and not with an environment value. An SSH agent of your terminal does not reach the service.
- After `foreman update`, the watcher that runs keeps the old program. To start the new one now, run `foreman service uninstall` and then `foreman service install`.
- `foreman watch --off` stops new agents, and the service stays.
- `foreman app install` is another thing: it starts the screen at sign-in, and not the watcher.
- We tested the Windows and macOS parts with a pretend system only.

### Where an agent works

In a git project, each task gets its own copy of the project, with its own branch `agent/<8 characters>`. The copy is in `<project>-agents`, beside the project. Your own files stay as they are. An answer goes on in the copy of the earlier session.

- Foreman never deletes a copy. `foreman watch --status` says how many there are. To remove one, run `git worktree remove <copy>`.
- A copy starts at the main branch of `origin`. Foreman runs no hook of the project when it makes one. A copy of a big project can take minutes.
- For short paths on Windows, run `foreman config agentsFolder <folder>`.
- A folder that is no git project holds one job at a time.

### What an agent may do

| | `foreman allow <folder>` | with `--commands` |
|---|---|---|
| Edit files | Yes | Yes |
| Run commands, delete files, commit, push | No, the agent gets no shell | Claude Code checks each command (its auto mode) |

- The rules of the project (`.claude/settings.json`) also apply. They cannot give a shell to a job with no `--commands`.
- With `--commands`, Claude Code lets an agent push to any branch of the project. So protect the main branch on the server.
- When Claude Code has no auto mode on this machine, the job ends and says so. It never goes on in a wider mode.
- The choice applies to Claude Code. Another agent keeps its own rules.

### What you agree to

- The hooks and the settings of the project run on this PC, as they do when you open the project yourself.
- An agent with `--commands` acts as you. It has your git and SSH sign-ins.
- A setting that it writes to `.git/config` stays there after the job.

### Open the session of a job

Run `foreman config remoteControl on`. The default is `off`.

With this setting, `foreman watch` starts each job as `claude --bg` with Remote Control, also a job of the sync. You can open the session in the Claude app, or run `claude attach <id>` on this machine.

- The session name is the task number and a short title.
- The watcher sends Metorite the session id, the link, the name and a masked account address, such as `v***@example.com`.
- The job ends when the turn ends. The session stays open, so you can write to it. `foreman stop <id>` closes it, and so does a new job for the same task.
- The watcher closes a session that nobody used for 12 hours. When `claude stop` fails, it tries again: 5 times soon, and then each hour. Until the session closes, no new job starts for its task, and `foreman watch --status` names it. When you know that the session is gone, run `foreman stop <id> --force`.
- Run `claude` in the folder one time and accept the trust question. Else the job starts without Remote Control, and `foreman read <id>` says so.
- Claude Code does not document the file that holds the link. When a later version removes it or names a new state, the job fails after 90 seconds and says so.
- A session that waits for a person for 10 minutes gives its slot back and stays open. A working session with no change for 3 hours is stopped.

### Keep Claude Code current each day

Run `foreman config dailyCliUpdate on`. The default is `off`.

With this setting, `foreman watch` runs `foreman agents update claude` one time in 24 hours. It runs with and without a runner token.

- A failed update uses the try of that day. The next try comes 24 hours later.
- While an update runs, a new Claude Code job waits. Jobs that run go on, and a stop from Metorite still arrives.
- When you press Ctrl+C, the watcher ends at once. The update finishes its checks by itself.
- `foreman watch --off` does not stop the daily update. To stop it, run `foreman config dailyCliUpdate off`.
- Foreman updates only the native install of Claude Code. On Windows, with an npm copy, or as an administrator, it starts no update and says why in one line.
- `foreman watch --status` shows the setting, the last time and the result. `watch/watch.log` has the same facts, with no output of Claude Code.

### Let Metorite ask for an update

Run `foreman config cliUpdates on`. The default is `off`.

With this setting and a runner token, an admin of your organization can ask for an update of Claude Code on this machine. `foreman watch` then runs `foreman agents update claude`. The server side of this is off until Metorite turns it on for your organization.

- An order names only the CLI. It holds no command, no version and no path.
- Metorite gets one word, such as `updated`, `unchanged`, `failed` or `busy`. The output of the updater stays on this machine. The new version is in the list of agents that Foreman already sends.
- Foreman runs each order one time, also after a restart.
- While the update runs, a new Claude Code job waits. Jobs that run go on.
- When you press Ctrl+C, the watcher ends at once. The update finishes its checks by itself.
- `foreman watch --off` does not stop these updates. To stop them, run `foreman config cliUpdates off`.
- `foreman watch --once` takes no update.
- `foreman uninstall` keeps this setting. When you connect this machine to another organization, turn it off first if you do not agree there.

### The work log

An admin of your organization can turn on the work log. People who can open a task then see the work of its agent there. Until then, Foreman sends no text.

With a yes of Metorite, Foreman sends two things from a job that Metorite started:

- Each text that Claude Code writes in its main session, of 1,000 characters at most.
- One line for each group of steps, such as "3 files changed" or "1 command, 1 failed".

Foreman never sends a prompt, a thought, a file, a command line, the output of a command or the text of a sub-agent.

- Foreman hides known forms of secrets before the text leaves this machine, and Metorite hides them again. It also removes links, email addresses and blocks of code. It removes each path outside the project. It cannot know each secret, and an agent can repeat a part of a file in its own words.
- A path with a space and no quotes can lose only its first part. The words after the space can then stay in the text.
- When an admin turns the log off and on again while Foreman is down, or between two calls, Foreman does not hear the no. Text from that time can then reach Metorite.
- To say no on this machine, run `foreman config workLog off`. Foreman then deletes the text that waits. When `settings.json` does not read, the log is off too.
- `foreman watch --status` and the page show "Work log: on" or "Work log: off". That is the word of this machine. The organization has its own switch.
- A new runner token ends the log of the jobs that run then. Their later text stays here.
- The log needs the sync, so it needs a runner token. `foreman watch --once` and a turn of `foreman tell` send nothing.
- A session that Claude Code keeps open in the background (`remoteControl`) sends nothing yet.
- The log never stops a job. When the disk is full or Metorite does not answer for a long time, some lines can be missing.

### When no agent could take a task

Foreman tries a press three times. Then `foreman watch --status` names the task and the reason. Run `foreman watch --on` to try again.

### What starts a job

The watcher asks Metorite every 20 seconds which runs wait. It starts a job only when all of these are true:

- A person pressed **Ask an agent**, and no agent wrote on the run yet. Or a person answered the question of an agent, 2 minutes ago or more.
- The run is yours, and you pressed the button.
- The run names this machine. Metorite gives the name, from the token. A run that names no machine starts nothing.
- Foreman has room, at least 5000 MB of memory is free (or a quarter of the machine, if that is less), and the folder is allowed. A Mac has no rule on memory.
- No other session of the same task runs here.

A press goes before an answer. A run with a live job on this machine starts no second one.

One press starts one session, and so does one answer. One file for each start, in `watch/attempts`, holds that rule over two watchers, a crash and a restart. The watcher reads Metorite, and the agent does the writing. The watcher writes one thing: the reach of a session that you can open (see below).

When Metorite does not answer, the watcher says so one time and tries again more slowly. `watch/watch.log` holds its lines, with no token and no text of a run.

### How the token is kept

- **Windows:** Foreman encrypts it with the data protection of your Windows user (DPAPI). A copy of the file does not open for another user or on another computer.
- **Linux and macOS:** the file has mode 0600. Foreman refuses a link, another owner or a looser mode.
- The file is `connection.json` in the Foreman home. Each program that runs as you can still read the token.
- A job gets an MCP file that names a command, and that command prints the header for Metorite. So the token is in no argument, no environment value, no job file and no log.

### The sync with Metorite (FORGE-7)

With a runner token, `foreman watch` sends one report each minute, and the start and stop orders of Metorite come down in the answer. The sync takes the place of the look every 20 seconds. Without a runner token, nothing changes.

**An agent starts only when Metorite sends start orders for your organization (its flag `FORGE_ORGS`).** While that is off, a machine with a runner token starts nothing. `foreman disconnect` and then `foreman connect` bring the look of every 20 seconds back.

1. In Metorite, open **Connect a box**, turn on **Machine reporter**, and copy the token. Make it as the same member as the first token.
2. Run `foreman connect --runner`, and paste the token at the prompt.
3. Run `foreman allow <folder> --project <id> --label <name>` for each folder.
4. Run `foreman watch`. A watcher that runs already notices the token by itself.
5. In **Ask an agent**, pick the machine with the name of the runner token.

- The runner token is in `connection-runner.json`, with the same protection as `connection.json`. No job gets this file.
- Metorite answers no read of a runner token. So Foreman checks that the token is live and is a runner token. It cannot check whose token it is.
- A new `foreman connect` keeps the runner token only for the same person and the same organization. Else it deletes the token and says so.
- An order names its agent, its project and its folder label. Foreman refuses an order for a folder that you did not bind. `--agent` and `--folder` of `foreman watch` are then limits.
- `foreman watch --off` starts nothing, and a stop from Metorite still arrives.
- A folder that is no git project holds one job. An order for a busy folder, or for a machine with no room, waits and starts later. You do not press again.
- Foreman looks every 5 minutes which agents are here and signed in.
- Each report says for each agent if it can take a task here. It also says why the agent cannot start one more job now: `sign_in`, `account` or `room`. An order waits for `account` and for `room`.
- `account` means that a job of the agent hit a limit, with the account that this machine uses now. The agent is free again at the reset time that it named, or after 15 minutes. It is free sooner when you sign in to another account, or when you run one job with `foreman start` and it ends well.
- `foreman watch --status` shows the state of the sync and of the folders. `forge/forge.log` holds its lines, with no token.
- With `remoteControl` on, **Open session** in Metorite reaches a job of the sync. The first token of this machine sends the link, after the agent claimed the task. A run that ends in its first minute can show no link.
- A stop from Metorite closes the session too. A stop during the start of a session can take about 50 seconds.
- After the job ended, Metorite sends no stop. So its idle session stays open for up to 12 hours. Run `foreman stop <id>` to close it now.
- An answer on a run that started before you saved the runner token starts nothing. That run has no start order. Press **Ask an agent** again after that run ends.
- One sync runs on a machine. A second `foreman watch` ends at once.
- The label is a name of 1 to 80 characters with no `/` and no `\`. Metorite gets the label and the project id, and never the path.
- One label names one folder. Foreman binds 32 folders at most.
- The organization comes from the first token, so run `foreman connect` before you bind a folder.
- A folder that holds the right to run commands keeps it when you bind it. A plain `foreman allow <folder>` still takes that right away.
- A folder below it gets files only when you bind it. Give `--commands` if agents must run commands there.
- The sync sends a number for this machine. It is a hash of the number that the system gives and of the organization. Foreman never sends, saves or logs the number of the system.

### Which agents can do this

Only Claude Code, today. Foreman starts it with `--mcp-config` and `--strict-mcp-config`, so it uses this machine's sign-in and no other. `foreman watch` refuses each other agent with one sentence.

Codex documents a header command (`http_headers_helper`), and nobody tried it here yet. The pages of Gemini CLI, Copilot CLI and OpenCode name only fixed headers or environment values.

## How a job runs

One detached supervisor process owns each job. The job outlives the caller, also when the caller's terminal closes.
The supervisor starts the agent with an argument list and never with a shell. It writes three things in `jobs/<id>/`:

- `job.json`: the state. It holds a digest of the account and of its settings folder, and never an address or a token. The key of these digests is `login.key` in the Foreman home. Neither one leaves this machine.
- `out.log`: the readable text of the agent. It stops at `maxLogBytes`.
- `worklog/`: the masked lines of the work log that wait for Metorite. Foreman deletes each file when Metorite has it.
- `result.json`: the short result, with the final text, the session id, an error, a limit with its reset time and a question.

`foreman stop` writes a stop request file for the current turn of the job, in every state that has no final status. The supervisor of that turn sees it and ends its own child tree, with `taskkill /T /F` on Windows and the process group on Linux. A supervisor that wakes late still finds its request.

Foreman never signals a pid that it reads from a job record.
The supervisor refreshes a `heartbeat.<turn>` file. A reader works out the state in memory and never writes it. The states are:

- `running`: the heartbeat is fresh.
- `not answering`: the heartbeat is stale, for example after a PC sleep. The job holds its slot. A fresh heartbeat brings it back to `running`.
- `lost`: the heartbeat has been stale for more than 10 minutes. The job holds no slot. `foreman tell` writes the stop request of the old turn, then starts a new turn.

`foreman stop <id> --force` is for a job that does not answer. It writes the stop request, waits, and then marks the job `gone` in a file of that turn. The slot is free at once. Foreman signals no pid. A fresh heartbeat refuses `--force`. A supervisor that wakes later finds its stop request and ends, and it changes nothing of a newer turn.

A heartbeat that is ahead of the clock reads as stale. A job whose `job.json` cannot be read still holds its slot, and `stop` works from the turn files in the folder.

Only the supervisor of a job writes a final status (`done`, `failed` or `stopped`). A supervisor of an old turn writes nothing after a new turn began.

## The rules that Foreman enforces

1. No shell. The job text goes by stdin or as one argument. A Windows `.cmd` shim is resolved to the real `.exe` or `.js`.
2. No flag that skips permissions, such as `--yolo` or `--dangerously-*`. A custom entry that has one is refused unless it sets `"allowUnsafe": true`. The scanner is a help and not a wall. You own `agents.json`, so you can write a flag that the scanner does not know.
3. A job starts only inside an allowed folder. Foreman follows links first, so `..` and a symlink cannot escape. It refuses a folder that holds the Foreman home, such as your whole home folder, and a folder inside it. The folder of the program has the same rule.
4. At most 4 jobs run at once. Change it with `foreman config maxRunning <n>`.
5. Foreman never opens a login file and never prints an environment value. It removes `CLAUDECODE` and `CLAUDE_CODE_ENTRYPOINT` from the child.
6. Only `src/metorite.mjs` uses the network, and `git fetch` before a copy of a project. It calls one address, follows no redirect and calls four read tools, one report of a session and the sync only. A request for an update of Foreman holds no token. `foreman server` starts the `ssh` program of the PC, and that program makes its own connection.
7. Each error is one sentence that says what to do.

The fences are in `test/`. Run them with `node --test test/*.test.mjs`.

## The agents

`src/adapters.mjs` holds one table entry for each agent. An entry holds the programs to look for, the start and resume arguments, and the reader of the output lines.
Each entry names its source page and its proof for start, resume and read. `foreman agents` shows the proof.

| Proof | Meaning |
|---|---|
| live | We ran it on this PC. |
| docs | The vendor page states it. We did not run it. |
| help | The installed `--help` lists it. We did not run it. |
| untested | We could not confirm it. Treat it as a guess. |

Add your own agent in `~/.metorite/foreman/agents.json`:

```json
{ "agents": { "mycli": { "program": "mycli", "args": ["--run", "{job}", { "if": "model", "args": ["--model", "{model}"] }] } } }
```

A placeholder (`{job}`, `{folder}`, `{model}`, `{session}`) must be a whole argument. Foreman always starts the `{job}` argument with the line `Task:`, so a CLI never reads the job text as an option. A session id must match `[A-Za-z0-9][A-Za-z0-9._:-]*`. Set `"stdin": true` to send the job text on stdin.
Add `"resume": [...]` to let `foreman tell` continue a conversation. A custom agent output is read as plain text lines.

## Agent Client Protocol (ACP)

Several of these CLIs can run as an ACP server (`copilot --acp`, and others). One ACP adapter could then cover many CLIs.
ACP keeps one process alive for each conversation and asks the client to answer permission requests.
That is more than this slice needs, so the table uses each CLI's own headless mode. A later slice can add ACP.

## The screen (FORGE-W9)

On a PC with a display, `foreman` opens one page in your default browser. On a server, `foreman` prints the help, and `foreman watch` is the program. `foreman --help` and `foreman -h` print the help on any machine.

The window opens on **This PC**. It shows the agents that work here, one place for each, and the steps of the set-up that are left. **Machines** shows all your machines. **Settings** holds the folders, the link to Metorite, the Claude account, the version and the last jobs. **Accounts** is the private add-on page, and it shows only when an add-on gives it.

| Command | What it does |
|---|---|
| `foreman open` | Starts the screen server if it does not run. Then it shows the page in your default browser. |
| `foreman follow` | The Foreman app runs this. It writes what the tray icon shows, and it reads `open`, `pause`, `resume` and `quit`. |
| `foreman open --app` | Shows the page in an app window (Edge or Chrome with no address bar) when one is on this PC. The desktop entry uses it. |
| `foreman screen` | Runs the server with no window. `foreman screen --stop` ends it. It waits up to 20 seconds for a busy screen. |
| `foreman app install` | Sets up the Start menu or desktop entry, and the start at sign-in. No console window shows. |
| `foreman app uninstall` | Removes both. |
| `foreman addon add <folder>`, `remove <id>`, `list` | Loads a tab and its routes into the screen. |
| `foreman update --now` | Not in use yet. This version pins no key, so the command refuses and changes nothing. To update Foreman, run the install command again. |
| `foreman update --from <folder or .tgz>` | Installs a new Foreman over this one. Later runs need no argument. A Foreman of the install command refuses it: run that command again. |

### Set up this machine (FORGE-8g)

While a step is left, the page shows a list of four steps. They are Claude Code, the link to Metorite, a folder, and the start of new agents. The first open step shows its one command with a **Copy** button. The list goes when all steps are done. It comes back when Metorite does not accept the machine any more, for example after a person revoked it.

- The screen changes nothing on this machine. A person types each command. Another program that reaches the page can then not allow a folder or a command.
- The rules are in `src/screen/steps.mjs`.

### The Machines view (FORGE-W12)

- **The line below the title** says where the orchestrator is ("metorite-78 on This PC leads 2 agents"). It also says how many agents wait for you ("1 agent waits for your answer"). The **Answer** button on **This PC** opens that task in Metorite.
- **One group for each machine** shows its name and kind (`your PC`, `cloud server`, `home server`). It shows the Claude account, the use of the week, the free memory and the room for more jobs. **This PC** is the machine of this Foreman, and it is first.
- **One row for each session** shows its name, its role and `#number`. The task title is a link to the task in Metorite. The state is in words: Working, Waits on CI, Asks you, Done or Stopped at the limit. The row also says "Leads N agents, on A and B" and "Led by X on Y". The view draws no line and no graph.
- Sessions group by the machine name, so one shared server is one group. Two machines with the same name read as one group, because the map holds no machine id.
- A session of this PC with no task shows as one quiet line. The line comes from the jobs of Foreman itself.
- **The data** is ONE read: `GET /foreman/map` on the host of the sync, with the token of this machine. Foreman reads it at most once in 15 seconds. The page shows the last good answer with "Updated N min ago". After 2 minutes the list reads as old.
- Metorite can answer 404 (the read is not on for your organization yet). Foreman can be not connected, or the call can fail. In each case the tab shows one calm line, and the rest of the screen works.
- Metorite decides which sessions a member sees. Foreman shows what it gets and nothing more.
- **No full address** shows on the screen. An address shows as its first letter, "...", and its domain (`a...@example.com`).
- Dates are short: "12 min", "2 min ago", "resets 18 Dec".

### The first start (task 6153)

- The bare address `http://127.0.0.1:47821/` opened with no cookie shows a small page. The page says how to open Foreman. The status stays 403, and the cookie guard is as before.
- The first `foreman open` (or plain `foreman`) on a PC with no desktop entry asks once in the terminal. The question is "Add Metorite Foreman to the Start menu and the desktop? (y/N)". A yes sets up the entry only.
- "Start Foreman when you sign in? (y/N)" is a separate question with its own yes. A no is kept in the Foreman home folder (`app-offer.json`), so Foreman asks once.
- With `--json`, with no terminal, and on a server, Foreman never asks. `foreman app install` still sets up both.

### Other facts of the screen

- The page is at `http://127.0.0.1:47821`. Set `FOREMAN_SCREEN_PORT` to use another port. Only this machine reaches it, and a web page of another site cannot call it.
- The account comes from the status command of the coding program. Foreman opens no login file and reads no token. The screen shows the account name and whether a job hit a limit. It does not show the use in percent. A private add-on may add it.
- Set `FOREMAN_SCREEN=0` to keep a machine headless, and `FOREMAN_SCREEN=1` to force the screen.
- To look at the view with fixture data and no network, run `node test/fixtures/serve-machines.mjs [port] [--empty|--404]` from a checkout. It uses a sandbox home.
