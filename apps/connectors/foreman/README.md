# Metorite Foreman

<!-- ste-tier: strict -->

The Foreman is a small program for one PC. It lets a coding session start other coding agents.
The agents can be of any kind. You can then list them, read them, message them, wait for them and stop them.

FORGE-1 (task 5930, epic 5929) built the local jobs. FORGE-W2 (task 5945) built `foreman connect` and `foreman watch`, which start a job when you press **Ask an agent** in Metorite.

## What you need

- Node 20 or newer.
- No install step and no dependency. Run `node foreman.mjs <command>`, or link the `foreman` bin.
- State is in `~/.metorite/foreman`. Set `FOREMAN_HOME` to use another folder. Each file has mode 0600.

## Commands

Each command accepts `--json`.

| Command | What it does |
|---|---|
| `foreman agents` | Shows each known agent: found or not, path, version, signed in, and what it can do. |
| `foreman allow <folder>` | Allows agents to work in the folder and its sub-folders. |
| `foreman allow --list` | Lists the allowed folders. |
| `foreman disallow <folder>` | Removes a folder from the list. |
| `foreman start --agent <id> --folder <path> [--name n] [--model m] [--task n] --job "text"` | Starts a job and returns its id at once. The job text can come on stdin. |
| `foreman jobs [--all]` | Lists the running jobs, or all jobs. |
| `foreman read <id> [--tail N]` | Shows the last lines of the output and the result. |
| `foreman wait <id...> [--timeout s]` | Waits until each job ends. Exit code 0: all done. 1: one failed. 2: timeout. |
| `foreman tell <id> <text>` | Sends a follow-up turn into the same conversation. |
| `foreman stop <id>` or `--all` | Ends the job and all of its processes. |
| `foreman connect` | Signs this machine in to Metorite. It asks for the token at a hidden prompt. |
| `foreman disconnect` | Deletes the saved token. |
| `foreman watch [--once] [--agent <id>] [--folder <path>]` | Starts an agent here when you press **Ask an agent** and pick this machine. |
| `foreman watch --status`, `--off` or `--on` | Shows the watcher, or stops or allows new agents here. |
| `foreman config [key value]` | Shows or sets `maxRunning` (4), `maxLogBytes` and `maxLineBytes`. |

`signed in` is `unknown` unless the vendor documents a status command. Foreman reads only the yes or no of that command.

## Ask an agent starts an agent on this machine

### Set it up one time

1. In Metorite, open **Integrations**, then **AI agents**, and select **Connect a box**.
2. Type a short name for this machine, such as `My PC`. Keep the two choices for tasks on, and make the token.
3. On this machine, run `foreman connect`. Use PowerShell or Windows Terminal on Windows.
4. Paste the token at the prompt, and press Enter. Nothing shows while you paste.
5. Run `foreman allow <folder>` for the folder where the agents may work.

### Use it

1. Run `foreman watch`, and keep that window open.
2. In Metorite, open a task and press **Ask an agent**. Pick this machine, type what you want, and send it.
3. An agent starts here in less than a minute. Run `foreman jobs` to see it.

Foreman does not start by itself when you sign in to the computer. That is a later slice.

### What starts a job

The watcher asks Metorite every 20 seconds which runs wait. It starts a job only when all of these are true:

- A person pressed **Ask an agent**, and no agent wrote on the run yet. Or a person answered the question of an agent, 2 minutes ago or more.
- The run is yours, and you pressed the button.
- The run names this machine. Metorite gives the name, from the token. A run that names no machine starts nothing.
- Foreman has room, at least 5000 MB of memory is free (or a quarter of the machine, if that is less), and the folder is allowed.

A press goes before an answer. A run with a live job on this machine starts no second one.

One press starts one session, and so does one answer. One file for each start, in `watch/attempts`, holds that rule over two watchers, a crash and a restart. The watcher only reads Metorite. The agent does the writing.

When Metorite does not answer, the watcher says so one time and tries again more slowly. `watch/watch.log` holds its lines, with no token and no text of a run.

### How the token is kept

- **Windows:** Foreman encrypts it with the data protection of your Windows user (DPAPI). A copy of the file does not open for another user or on another computer.
- **Linux and macOS:** the file has mode 0600. Foreman refuses a link, another owner or a looser mode.
- The file is `connection.json` in the Foreman home. Each program that runs as you can still read the token.
- A job gets an MCP file that names a command, and that command prints the header for Metorite. So the token is in no argument, no environment value, no job file and no log.

### Which agents can do this

Only Claude Code, today. Foreman starts it with `--mcp-config` and `--strict-mcp-config`, so it uses this machine's sign-in and no other. `foreman watch` refuses each other agent with one sentence.

Codex documents a header command (`http_headers_helper`), and nobody tried it here yet. The pages of Gemini CLI, Copilot CLI and OpenCode name only fixed headers or environment values.

## How a job runs

One detached supervisor process owns each job. The job outlives the caller, also when the caller's terminal closes.
The supervisor starts the agent with an argument list and never with a shell. It writes three things in `jobs/<id>/`:

- `job.json`: the state.
- `out.log`: the readable text of the agent. It stops at `maxLogBytes`.
- `result.json`: the short result, with the final text, the session id, an error, a limit and a question.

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
3. A job starts only inside an allowed folder. Foreman follows links first, so `..` and a symlink cannot escape. It refuses a folder that holds the Foreman home, such as your whole home folder, and a folder inside it.
4. At most 4 jobs run at once. Change it with `foreman config maxRunning <n>`.
5. Foreman never opens a login file and never prints an environment value. It removes `CLAUDECODE` and `CLAUDE_CODE_ENTRYPOINT` from the child.
6. Only `src/metorite.mjs` uses the network. It calls one address, follows no redirect and calls three read tools only.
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
