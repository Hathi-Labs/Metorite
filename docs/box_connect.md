# Connect a headless box with a box token

## Fresh box

**BUILT 2026-12-01 (BOX-ON-0 and BOX-ON-1, task 4779).** A fresh box needs no checkout of this repo. The **Connect a box** dialog shows five steps, and each command has a copy button. Below the steps, the dialog says when the box connects.

1. Sign in to the box as the user who runs the agents: `ssh you@your-box`.
2. If Claude Code is missing, install it: `curl -fsSL https://claude.ai/install.sh | bash`. The script also offers to do this (see below). Check Python 3: `python3 --version`. The identity proof needs Python 3.6 or later.
3. Run the connect command:

   ```
   bash <(curl -fsSL https://app.metorite.com/connect-box.sh)
   ```

   Add `--replace` if this box signed in before.
4. Paste the token at the hidden prompt. Nothing shows while you paste.
5. The script ends with `Connected as <your email> on <box name>`. The dialog shows **Connected, seen just now**. The box shows on the Agents map under its name when its first agent starts work.

Keep these facts:

- **One download.** The app serves the script at `/connect-box.sh`. The header helper is inline. A signed-out caller can read this one path.
- **One source.** `next build` makes the script from `scripts/box_connect.sh` and `scripts/metorite_box_headers.sh` (`workbench/control_plane/src/lib/connectBoxBuild.mjs`). It fills the build slots, drops each comment line and puts the body in one function. It adds no command.
- **No request value.** The host and the product name come from the build brand. The route is static.
- **The token comes from the terminal only.** The served script reads `/dev/tty`. With no terminal it stops, also when a pipe holds a token.
- **A cut download runs nothing.** The last line calls the function in braces.
- **No `claude` call gets the terminal.** Each call has `</dev/null`. Before 2026-12-01, a run on a terminal stopped here. `claude mcp get` did nothing for 60 seconds, and the script ended with exit code 7 (Claude Code 2.1.333). `timeout` puts its child outside the foreground group of the terminal.
- **The tools.** The box needs bash 4.1 or later, GNU coreutils, `python3` and Claude Code. The script names a missing one before it asks for the token. A claude in `~/.local/bin` that is not on the `PATH` yet is found. Nobody tested the command on macOS. A stock macOS has neither the bash nor `timeout`.
- **The machine name.** The server takes the box name from the token and records it as the machine of each agent run (`agent_coordination.md` §3.12.3). The box sends no name.
- **Another brand.** The brand table (`lib/brand.ts`) holds no MCP host. The app knows one MCP address, and that address is ours.
  - A build of another brand serves 404 at this path, and its dialog shows no command.
  - When a brand gets an MCP host, `boxMcpUrl()` in `integrations/lib/box.ts` must learn it.
  - The script of that brand then uses the brand key in three places. These are the MCP entry, the folder `~/.config/<key>/` and the line `<KEY>_BOX_TOKEN`.
- **The dialog says when the box connects (BOX-ON-1).** After the token is made, the panel shows **Waiting for the box...**. It turns into **Connected, seen just now** at the first call with the token.
  - **What the server records.** The edge stamps `last_used_at` of the connection at each call with a live box token (`agent_edge/bearer.py`, `touch_box_use`). A new connection has no stamp, so the first call sets it at once. After that the stamp moves at most once a minute. A call with the token is not an agent run.
  - **What the dialog reads.** It reads your own list, `GET /api/agent-access/connections`, and finds the row of the new token by its `connection_id`. It adds no route and no field. The script ends with `claude mcp list`, which calls the server with the token, so the stamp usually moves when the script succeeds. With `--no-verify` it moves at the first agent call.
  - **The poll.** One request every 5 seconds, one at a time. It makes no request while the tab is hidden. It stops at the first connected answer, when you close the dialog, and after 10 minutes. Then it says **Still waiting. You can close this dialog. The box shows in the list when it connects.** A 401, a 403 or a 404 stops it with a plain line. A network fault or a 5xx only waits for the next try.
  - **A rotation.** The row has a stamp already. The dialog takes the stamp of its first read as the reference, and it reacts when the stamp moves past it.
    - **Rotate now:** the server revokes the old token at once. A call is then a call with the new token, so the panel says **Connected, seen just now**.
    - **Rotate (keep):** the old token works for up to 24 hours, and a call with it also moves the stamp. The panel says only **The box called the server**, in the quiet style. It adds that the call can come from the old token, and that the new token is in use after you run the connect command again.
  - **The token.** The poll gets the `connection_id` and never the token. The token stays in the state of the panel.
- **The script offers to install Claude Code (BOX-ON-1).** When `claude` is missing and a terminal exists, the script asks once at the terminal: `Claude Code is not installed. Install it now with the official installer (https://claude.ai/install.sh)? [y/N]`.
  - **Only `y` or `yes` installs.** An empty answer, `n` and any other text stop the script with the old message. The text of an answer is never run and never printed. With no terminal, the script does not ask.
  - **The answer is hidden.** It is read like the token, with nothing shown. On a box with no Claude Code this question comes first, so a member can paste the token at it. The script then prints "That looked like a token. It was not used. Run the command again after Claude Code is installed." and stops with exit code 4. Step 4 of the dialog says where to paste.
  - **A checkout asks on stdin only.** `box_connect.sh` in a checkout asks only when stdin is a terminal, because a pipe may hold the token there.
  - **The order.** The question comes before the token prompt. No secret exists yet. The installer gets no token variable. Its input, and the input of `curl`, is `/dev/null`.
  - **The download.** The script downloads the installer to a temp file with `curl -fsSL` and a limit of 20 MB (`--max-filesize`), then runs it with `bash`. A cut, empty or bigger download runs nothing, and the temp file goes. The dialog shows the one-line pipe `curl ... | bash`, which has the same address.
  - **After the install.** The script looks for `claude` in `~/.local/bin`. When it is still missing, the script stops with a plain message. The script installs no other tool. `python3` stays a message.
- **The last line names you and the box (BOX-ON-2, task 4895).** After `claude mcp list` says connected, the script calls `whoami` once. The last line is `Connected as <your email> on <box name>.`, and then the Agents map sentence.
  - **The one proof.** The call is `BOX_WHOAMI_PY` of the header helper, the same program as the proof of the org switch (section 7). The helper runs in a child, so the header stays there. The argv holds only paths. The token is never in argv, in an environment or on the terminal. The call follows no redirect.
  - **The box name.** `whoami` returns `connection_name` for a box token only: the name that you gave the token. The server and the script both drop each control and format character and keep at most 60 characters. A name with a token shape shows no name. The check reads the whole name before the cut. The start of a token, `mbt_` and 8 or more token characters, counts as a token too. A run of 24 or more letters, digits, `_` or `-` also shows no name, because it can be the body of a token. So `metorite-home-lane-1.aroh-dev-box-2` shows, and a name with 24 such characters in a row does not. Put a space or a dot in a long name. BOX-ON-3: the Agents map uses the same rule, and the check ignores invisible characters and marks, so they cannot split a token.
  - **When it fails.** With no box name, the line is `Connected as <your email>.`. The line before it says why: the name holds a run that can be a box token (BOX-ON-3). When the call fails, the script prints one plain line with the reason, and then `Connected.`. The exit code stays 0, because `claude mcp list` already proved the connection.

Fences: `tests/unit/test_whoami_box_name.py` fences the last line and `connection_name`. `tests/unit/test_box_connect_served.py` runs the command on a terminal, and it runs the install offer with a fake `curl` and a fake installer. `workbench/control_plane/src/app/integrations/lib/boxSeen.test.ts` fences the poll. `workbench/control_plane/src/lib/connectBoxScripts.test.ts` fences the route and the build. `src/proxy.test.ts` fences the open path.

**Status: BUILT 2026-11-07, dark. Fix round 1 on 2026-11-07. The header helper (EA-19g, task 1819) BUILT 2026-11-26.** The routes ship behind the flag `agent_box_tokens_enabled`, which is off. Until an owner turns it on, a box token gets 401. The design is `project-docs/specs/external_agent_access.md` §10.9 (D-EA-5, EA-19).

> ⚠️ **OWNER STEP on a box whose settings enable the project entry.** In a checkout of this repo, `.mcp.json` names `metorite` with no header. When `enabledMcpjsonServers` in the user settings holds `metorite`, that project entry wins over the user entry. Then the box token does NOTHING. Claude Code sends no bearer and starts OAuth, which is the path of the incident.

**An owner must close the project route first. Section 4 names the two ways. The script finds this case and stops with exit code 7.**

**The org switch (EA-19h, task 4034) BUILT 2026-11-26.** Section 7 holds the steps.

**Scripts:** `scripts/box_connect.sh`, the header helper `scripts/metorite_box_headers.sh` and the org switch `scripts/metorite_switch_org.sh`. **Fences:** `tests/unit/test_box_token_secret_rules.py`, `tests/unit/test_box_token_claude_client.py` and `tests/unit/test_metorite_switch_org.py`.

## Why a box token

On 2026-11-06 at 01:23 UTC, one session on `metorite-home` presented a spent refresh token. The server then revoked the connection for all nine sessions on the box. A box token has no refresh token, so no session on the box can sign out the others.

## What a box token is

- A box token is `mbt_` and 43 URL-safe characters. The `mbt_` prefix lets gitleaks and the log redactor find it.
- It acts as the member who made it, with the scopes that the member chose.
- It lives 90 days by default, and at most 365. Use does not extend it.
- Claude Code gets the `Authorization` header from a header helper, and sends it. Claude Code does not start OAuth when the server refuses it.

## 1. Make the token

1. In Metorite, open **Integrations**, then **AI agents**.
2. Select **Connect a box**. Give the box a name, choose the scopes and the days.
3. Copy the token. Metorite shows it one time only.
4. Do not paste the token into a chat, a ticket, a commit or a shell command line.

## 2. Run the command on the box

A fresh box uses the command of "Fresh box" above. These steps are for a box that already has a checkout of this repo.

1. Sign in to the box as the user who runs the agent lanes.
2. In a checkout of this repo, run this command:

   ```
   bash scripts/box_connect.sh
   ```

3. Paste the token at the prompt. The prompt does not show what you paste.
4. To give the token from a pipe, send it on stdin. Never give it as an argument, because `ps` shows the arguments.
5. Do not type `echo mbt_... | bash scripts/box_connect.sh`. The shell history keeps that line, and the token with it. Paste at the hidden prompt, or redirect stdin from a file of mode 0600 that you delete after.
6. If the lanes start `claude` in another folder, give that folder with `--project DIR`. The default is the current folder when its `.mcp.json` names `metorite`. Without one, the script checks from your home folder.

The script does these steps:

- It checks the shape of the token before it writes a file. A bad shape stops it with exit code 3.
- It writes `~/.config/metorite/box.env` with mode 0600. The file holds one line, `METORITE_BOX_TOKEN=<token>`.
- It installs the header helper as `~/.local/bin/mcp-box-headers`, with mode 0700. This path is outside the checkout, so a worktree removal does not break the lanes. The name holds no brand.
- For the name `metorite`, it also writes the same bytes as `~/.local/bin/metorite-box-headers`. The session hook and the answer watcher run that path. An entry from before BOX-ON-0 names it too.
- It writes the user-scope MCP entry `metorite`. The entry has `headersHelper` and no `headers`. The helper command is the helper path and the `box.env` path. The token is not in `.claude.json`.
- In the project folder, it runs `claude mcp get metorite`. The `Scope:` line must say `User config`. A `Project config` or `Local config` scope stops it with exit code 7, and it does not show `Connected`.
- `claude mcp get` does not show a `headersHelper`. So the script reads the entry from `.claude.json`. The entry must name the helper and hold no `headers`. Then the script runs the helper once, and discards what it prints.
- Then it runs `claude mcp list` in the same folder, and shows the result. Each command has 60 seconds. `claude` gets no `METORITE_BOX_TOKEN` in its environment.
- Then it calls `whoami` once, and ends with `Connected as <email> on <box name>`. A failed call prints a plain line and keeps exit code 0 (BOX-ON-2).

The script never shows the token. Each message of the script goes through one mask, `redact`, which uses builtins only. So a token that you give by mistake as the value of `--url`, `--project`, `--home` or `--config-dir` shows as `mbt_[redacted]`. A path made from that value shows the same way (task 4832).

If a user-scope `metorite` entry exists, the script refuses and writes nothing. It also refuses for a local-scope entry of the project folder, because that entry wins over the user entry. To replace the entry, add `--replace`.

For an old entry, the script shows the type, the address and the kind of header, and never a header value. A token in the address shows as `mbt_[redacted]`. The new write can fail after the script removed the old entry. Then the script shows the old address and the kind of header again, so that you can restore the entry.

| Exit code | Meaning |
|---|---|
| 0 | Connected, or written with `--no-verify` |
| 2 | A bad argument, or a `HOME` path with a character that the helper command cannot hold |
| 3 | The token is empty or has the wrong shape |
| 4 | A tool is missing (bash 4.1, `timeout`, `claude` or `python3`), or the checkout has no header helper |
| 5 | A `metorite` entry exists, and `--replace` is not set |
| 6 | A write failed |
| 7 | In the project folder, the effective `metorite` entry is not the user entry with the header helper, the helper refuses `box.env`, or `claude mcp list` does not show it as connected |

## 3. A lane does not load the token

**Not needed since 2026-11-26 (task 1819).** A lane shell does not load `box.env`. Claude Code runs the header helper each time it connects the entry, when it connects again, and after a 401 or 403. The helper reads `box.env` and prints `{"Authorization":"Bearer <token>"}`.

The old entry used the header `Bearer ${METORITE_BOX_TOKEN}`. Claude Code expands that variable from its own environment. On the box, a long-lived `claude daemon` starts each `claude --bg` lane, and the daemon never loaded `box.env`. So the old header could go out with no token. To move a box from the old entry to the helper, run the script again with `--replace`.

The helper refuses `box.env` when the file does not exist, is a symlink, has a second hard link, is not mode 0600, or is not owned by you. It also refuses a token of the wrong shape. A refusal shows one line on stderr and never the token.

A refusal still prints an `Authorization` header with the bearer `box-token-helper-refused`, and exits 0. The server answers 401 to it, and Claude Code then starts no OAuth. Without that header, Claude Code starts OAuth discovery and registers a client (review of 2026-11-26). So a refused `box.env` shows as "Failed to connect", never as a sign-in prompt.

The session-start hook `.claude/hooks/session-handoff.mjs` also runs the helper when `METORITE_BOX_TOKEN` is not set. It reads the refusal bearer as no credential. To test the helper by hand, run `~/.local/bin/mcp-box-headers >/dev/null`. No line on stderr means that it reads the token. The exit code is 0 in both cases.

The helper takes the path of `box.env` from the entry only. No environment variable changes the path, because a project settings file can set a variable.

## 4. Verify

Do these steps in the folder where the lanes start `claude`. You do not load `box.env` first.

1. Run `claude mcp get metorite`. The line `Scope:` must say `User config`.
2. Read the user entry in `~/.claude.json`, under `mcpServers.metorite`. It must hold `headersHelper` with the helper path and the `box.env` path, and no `headers`. `claude mcp get` does not show the helper.
3. Run `claude mcp list`. The line for `metorite` must say `Connected`.

### The project entry of `.mcp.json` (OWNER STEP)

The repo file `.mcp.json` also names `metorite`, with the same address and no header. Claude Code 2.1.319 picks one entry in this order: a local-scope entry, then an approved project entry, then the user entry. A project entry is approved when `enabledMcpjsonServers` holds its name. On `metorite-home`, `~/.claude/settings.json` holds `enabledMcpjsonServers: [metorite, supabase, codegraph]`. So in a checkout on that box, the project entry wins, and the box token does nothing.

`claude mcp get metorite` then says `Scope: Project config`, and the script stops with exit code 7. An owner must close the project route. The script prints one `python3` command that makes the move of way 1 in the user settings. It does not run it. There are two ways:

1. In the user settings, move `metorite` from `enabledMcpjsonServers` to `disabledMcpjsonServers`. Other files can also approve it, for example `.claude/settings.local.json` of the project. Look in each.
2. Change the repo's `.mcp.json`, so that it does not name `metorite` with no header. This changes every checkout, so it is an owner decision (`project-docs/specs/external_agent_access.md` §17, task 1842).

The script does not edit a settings file or `.mcp.json`. A local-scope entry wins the same way. Remove it with `claude mcp remove -s local metorite` in that folder, or run the script again with `--replace`.

## 5. Rotate

1. In **Integrations**, **AI agents**, select **Rotate** on the box row. Copy the new token.
2. On the box, run `bash scripts/box_connect.sh --replace`, and paste the new token.
3. The Claude Code docs say that Claude Code runs the helper again after a 401. So a lane reads the new `box.env` with no restart. No test in this repo proves that path. If a lane shows a failed `metorite` call, restart that lane.

**Rotate** keeps the old token for 24 hours. **Rotate now** stops the old token at once. Use **Rotate now** when the row shows the new-address mark.

## 6. Revoke

1. On the box, remove the entry first: `claude mcp remove -s user metorite`.
2. In **Integrations**, **AI agents**, select **Revoke** on the box row.
3. On the box, delete `~/.config/metorite/box.env`, `~/.local/bin/mcp-box-headers` and `~/.local/bin/metorite-box-headers`.

The revoke takes effect on the next call.

## 7. Switch the organization of a machine

A machine stays signed in. The only act that ends its sign-in is an org switch (owner directive, 2026-11-26). The script `scripts/metorite_switch_org.sh` does the switch, and it logs each one.

The user entry runs the header helper on each connect. So a switch only puts a new token into `box.env`, and then the sessions start again. The script runs no `claude mcp` command.

> ⚠️ **Run the switch from a plain shell, never from a Claude session.** With `--stop-lanes` it stops each live session, and a session that runs it stops itself. The script refuses when `CLAUDECODE` or a `CLAUDE_CODE_*` variable is set.

Keep one token for each organization:

1. Make a box token in each organization (§1).
2. For each organization, run `bash scripts/metorite_switch_org.sh add <label>`, and paste the token at the hidden prompt.
3. A label is 1 to 32 characters of `a-z`, `0-9` and `-`. It starts with a letter or a digit.
4. The script writes `~/.config/metorite/orgs/<label>.env`, mode 0600. To replace a file, add `--replace`.
5. To see the labels, run `bash scripts/metorite_switch_org.sh list`. A `*` marks the active one. It never shows a token.

Switch the machine:

1. Run `bash scripts/metorite_switch_org.sh to <label> --dry-run`. It shows the live sessions and changes nothing.
2. Run `bash scripts/metorite_switch_org.sh to <label> --stop-lanes`.
3. Start each stopped lane again as a fresh session, not as a resume (`docs/home_box.md` §3.3). The script prints the names.

The switch does these steps. Every check runs before a session stops or a file changes.

- It takes the lock `~/.config/metorite/.switch-org.lock`. A second `add` or `to` stops at once with exit code 12.
- It refuses a label with no org file. It runs the helper on the org file, and refuses when the helper refuses it.
- It refuses when the user entry does not name the helper and `box.env`. It takes the helper name `mcp-box-headers` and the old name `metorite-box-headers`. Then run `scripts/box_connect.sh` first.
- It refuses an address other than `https://mcp.metorite.com`, or `http` or `https` to `127.0.0.1` or `localhost`. It also refuses an address with a user name. This is the rule of `mcpUrl()` in `.claude/hooks/session-handoff.mjs`. No token goes to another host.
- It refuses a `box.env` or a `box.env.prev` that is a symlink or not a regular file. It refuses a `box.env` that is not mode 0600, is not yours, or has a second hard link.
- It refuses when `box.env` holds a token that no org file holds, because the switch would lose that token. Run `add <label>` with that token first.
- It counts the live sessions with `claude agents --json`. A session is live when it has a process. It refuses while a session is live, unless you add `--stop-lanes`. Then it runs `claude stop <id>` for each one, and waits until none is live.
- It copies `box.env` to `box.env.prev`, and writes the new token into `box.env`. Both files have mode 0600.
- It calls `initialize` and then `whoami` at the address of the entry, with the header of the helper. It follows no redirect. It shows the email and the organization id.
- If `whoami` fails, it puts `box.env.prev` back, and the active org does not change. A `SIGINT`, `SIGTERM` or `SIGHUP` before the proof passes does the same.
- It writes the label into `~/.config/metorite/active-org`. It adds one line to `~/.local/state/metorite/org-switch.log`. When `~/lanes/merge-queue.log` exists, it adds one `NOTE` line there too. When a log write fails, the script gives a warning, because the switch is complete.
- It reads the live sessions again after the proof. A session that started during the switch, for example a wake of the lane keeper, can hold the old org until a restart. The script names each one in its output and in the `NOTE` line: "Started during the switch: <names>. They hold the old org until a restart." Stop each one, and start it again.

| Exit code | Meaning |
|---|---|
| 0 | Switched, or `--dry-run` done |
| 2 | A bad argument, a bad label, or an address in the entry that the rule refuses |
| 3 | `add`: the token is empty or has the wrong shape |
| 4 | `python3`, `claude` or `flock` is not on the path, or the checkout has no header helper |
| 5 | `add`: the org file exists, and `--replace` is not set |
| 6 | A write failed |
| 7 | The user entry does not name the header helper, or the helper is not installed |
| 8 | The label has no org file, or the helper refuses the org file |
| 9 | A session is live and `--stop-lanes` is not set, the shell is a Claude session, or a read or a stop of the sessions failed |
| 10 | `whoami` failed with the new token, or a signal came before the proof. The script put `box.env` back |
| 11 | `box.env` or `box.env.prev` is not a safe file, or `box.env` holds a token that no org file holds |
| 12 | Another `add` or `to` holds the lock |

The script never shows, logs or passes a token in a command line.

## What a revoked token looks like

`claude mcp list` shows this line:

```
metorite: https://mcp.metorite.com/mcp (HTTP) - ✘ Failed to connect — Server rejected the Authorization header minted by the configured headersHelper (HTTP 401) ... OAuth fallback is disabled when the helper supplies Authorization
```

The script then stops with exit code 7. This is the correct result. No sign-in loop starts. Make a new token, then run the script again with `--replace`.

## One stamp for all lanes

All lanes on one box use one token, so they share one stamp, `mcp:box:<name>-<8 hex>`. When `agent_mcp_sessions_enabled` (SW-7) is on, each Claude Code process still gets its own session key. So `my_work` still tells the lanes apart. For a trail for each lane, make one token for each lane.

## Residual risks

- Each process of the box user can read `box.env`. Root can read it too. The token is not in the environment of a lane.
- A box token is a bearer secret. It has no proof of possession, so a thief with the token can use it from another address.
- The new-address mark compares the address at most once a minute. Calls between two compares are not seen.
- A script with a stolen session cookie can mint a token. The mint ticket and the same-origin check do not stop that thief.
- The log redactor covers the logs that go through `acb_common.configure_logging`. It walks the event, bytes and sets too, and it also masks the rendered line. A log that a service writes through its own handler does not get the mask.
- `acb-agent-edge` does not call `configure_logging`, so the redactor does not mask the edge logs. The uvicorn loggers do not reach the root handler either. Today the bearer check of the edge logs only the type name of an exception and the connection id, and no header. A new log line at the edge must keep to that.
